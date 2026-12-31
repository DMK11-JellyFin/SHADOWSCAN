# Python 3.10+ | SHADOWSCAN - inventaire des fichiers (lecture seule).
from __future__ import annotations

import hashlib
import os
import stat as stat_mod
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from src.i18n import describe

CHUNK_SIZE = 1024 * 1024
# Au-delà de cette taille, on compare d'abord le début et la fin des fichiers :
# deux vidéos de même taille mais différentes sont écartées sans tout lire.
SAMPLE_SIZE = 64 * 1024

CATEGORIES = {
    "Documents": (".pdf .doc .docx .docm .txt .odt .rtf .md .epub .tex .pages .ppt .pptx .pptm .odp .key .xps "
                  ".djvu .mobi .azw3 .one .eml .msg"),
    "Images": (".png .jpg .jpeg .jfif .gif .webp .bmp .svg .heic .heif .avif .tif .tiff .ico .psd .ai .xcf .raw "
               ".cr2 .nef .arw .dng"),
    "Videos": ".mp4 .mkv .avi .mov .webm .m4v .wmv .flv .mpg .mpeg .3gp .srt .vtt",
    "Audio": ".mp3 .wav .flac .ogg .m4a .aac .opus .wma .aiff .mid .midi",
    "Archives": ".zip .rar .7z .tar .gz .tgz .bz2 .xz .zst .cab .iso .img .vhd .vhdx .ova",
    "Executables": ".exe .msi .msix .appx .bat .cmd .ps1 .scr .com .apk .deb .rpm .appimage .dmg .pkg .jar",
    "Code": (".py .ipynb .cpp .cc .c .h .hpp .cs .js .jsx .ts .tsx .html .htm .css .scss .java .kt .go .rs .rb "
             ".php .sh .sql .json .xml .yaml .yml .toml .ini .vbs .lua .r .swift"),
    "Spreadsheets": ".xlsx .xls .xlsm .csv .tsv .ods .numbers",
}
_EXT_TO_CATEGORY = {ext: cat for cat, exts in CATEGORIES.items() for ext in exts.split()}

# Fichiers « en ligne uniquement » (OneDrive…) : les lire déclencherait leur téléchargement.
_CLOUD_ATTRS = 0x1000 | 0x40000 | 0x400000  # OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS
_MOUNT_POINT = getattr(stat_mod, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


class ScanCancelled(Exception):
    """Levée quand stop_event est posé pendant le hachage d'un fichier."""


def _stopped(stop_event) -> bool:
    return stop_event is not None and stop_event.is_set()


def sha256_file(path: Path, stop_event=None, on_read=None) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while chunk := stream.read(CHUNK_SIZE):
            if _stopped(stop_event):
                raise ScanCancelled(f"scan annulé pendant le hachage de {path}")
            digest.update(chunk)
            if on_read:
                on_read(len(chunk))
    return digest.hexdigest()


def _sample(path: str, size: int) -> bytes:
    """Empreinte du début et de la fin : suffit à écarter, jamais à conclure."""
    with open(path, "rb") as stream:
        head = stream.read(SAMPLE_SIZE)
        stream.seek(max(0, size - SAMPLE_SIZE))
        return hashlib.sha256(head + stream.read(SAMPLE_SIZE)).digest()


def classify_file(path: Path) -> str:
    return _EXT_TO_CATEGORY.get(Path(path).suffix.lower(), "Other")


def is_online_only(path) -> bool:
    try:
        return bool(getattr(os.lstat(path), "st_file_attributes", 0) & _CLOUD_ATTRS)
    except OSError:
        return False


def is_link(entry: os.DirEntry) -> bool:
    """Lien symbolique ou jonction Windows : ne jamais les suivre (boucles, fichiers d'ailleurs)."""
    if entry.is_symlink():
        return True
    if os.name != "nt":
        return False
    return getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) == _MOUNT_POINT


def walk_files(root: Path, skip_dir=None, on_error=None, stop_event=None):
    """Parcourt `root` et produit les os.DirEntry des fichiers, sans suivre aucun lien.

    skip_dir(entry) écarte un sous-dossier ; on_error(chemin, exc) reçoit les dossiers
    et fichiers illisibles (Path.rglob, lui, les ignore en silence).
    """
    stack = [str(root)]
    while stack:
        if _stopped(stop_event):
            return
        folder = stack.pop()
        try:
            with os.scandir(folder) as it:
                entries = sorted(it, key=lambda e: e.name.lower())
        except OSError as exc:
            if on_error:
                on_error(folder, exc)
            continue
        subdirs = []
        for entry in entries:
            try:
                if is_link(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if skip_dir is None or not skip_dir(entry):
                        subdirs.append(entry.path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
            except OSError as exc:
                if on_error:
                    on_error(entry.path, exc)
                continue
            yield entry
        stack.extend(reversed(subdirs))


def _is_inside(path: str, folders: list[str]) -> bool:
    low = os.path.normcase(path)
    return any(low == f or low.startswith(f.rstrip(os.sep) + os.sep) for f in folders)


def scan_directory(root: Path, calculate_hash: bool = True, progress=None, stop_event=None,
                   exclude=(), hash_progress=None):
    """Inventorie `root`. Renvoie (records, errors) ; un scan annulé renvoie les résultats partiels.

    progress(record_or_None, path) : après chaque fichier inventorié (None = illisible).
    hash_progress(octets_lus, octets_total, path) : pendant la recherche de doublons.
    exclude : dossiers ignorés (rapports et journaux de SHADOWSCAN).

    Rien n'est lu inutilement : seuls les fichiers dont la taille apparaît au moins deux
    fois sont comparés, d'abord sur un échantillon, puis en entier (SHA-256). Les fichiers
    vides, les fichiers « en ligne uniquement » et les liens physiques vers un même contenu
    ne sont pas des doublons à récupérer.
    """
    root = Path(root).resolve()
    records, errors = [], []
    # Un dossier de rapports qui contient root ne doit pas en masquer le contenu.
    excluded = [e for e in (os.path.normcase(str(Path(e).resolve())) for e in exclude)
                if not _is_inside(str(root), [e])]

    def on_error(path, exc):
        errors.append({"path": str(path), "error": describe(exc)})
        if progress:
            progress(None, str(path))

    # Passe 1 : inventaire (métadonnées uniquement).
    by_size = defaultdict(list)
    for entry in walk_files(root, skip_dir=(lambda e: _is_inside(e.path, excluded)) if excluded else None,
                            on_error=on_error, stop_event=stop_event):
        try:
            info = entry.stat(follow_symlinks=False)
            modified = datetime.fromtimestamp(info.st_mtime, tz=timezone.utc).isoformat()
        except (OSError, OverflowError, ValueError) as exc:
            on_error(entry.path, exc)
            continue
        extension = os.path.splitext(entry.name)[1].lower()
        record = {
            "path": entry.path,
            "name": entry.name,
            "extension": extension,
            "size_bytes": info.st_size,
            "modified_utc": modified,
            "category": _EXT_TO_CATEGORY.get(extension, "Other"),
            "sha256": "",
        }
        if getattr(info, "st_file_attributes", 0) & _CLOUD_ATTRS:
            record["cloud"] = True
        elif info.st_size > 0:
            by_size[info.st_size].append(record)
        records.append(record)
        if progress:
            progress(record, entry.path)
    if not calculate_hash or _stopped(stop_event):
        return records, errors

    # Passe 2 : recherche des contenus identiques parmi les tailles partagées.
    unreadable = _hash_candidates(by_size, on_error, stop_event, hash_progress)
    if unreadable:
        records = [r for r in records if r["path"] not in unreadable]
    return records, errors


def _hash_candidates(by_size, on_error, stop_event, hash_progress) -> set[str]:
    """Remplit record["sha256"] là où un doublon est possible. Renvoie les chemins illisibles."""
    groups = [(size, group) for size, group in by_size.items() if len(group) > 1]
    total = sum(size * len(group) for size, group in groups)
    done = 0
    unreadable: set[str] = set()

    def report(path):
        if hash_progress:
            hash_progress(min(done, total), total, path)

    for size, group in groups:
        # Deux noms du même contenu physique (lien physique) n'occupent la place qu'une fois.
        inodes, unique = {}, []
        for record in group:
            if _stopped(stop_event):
                return unreadable
            try:
                info = os.stat(record["path"])
            except OSError as exc:
                on_error(record["path"], exc)
                unreadable.add(record["path"])
                continue
            key = (info.st_dev, info.st_ino)
            if info.st_ino and key in inodes:
                record["hardlink_of"] = inodes[key]
                continue
            inodes[key] = record["path"]
            unique.append(record)
        buckets = {b"": unique}
        if size > 2 * SAMPLE_SIZE and len(unique) > 1:
            buckets = defaultdict(list)
            for record in unique:
                if _stopped(stop_event):
                    return unreadable
                try:
                    buckets[_sample(record["path"], size)].append(record)
                except OSError as exc:
                    on_error(record["path"], exc)
                    unreadable.add(record["path"])
        read = 0
        for bucket in buckets.values():
            if len(bucket) < 2:
                continue
            for record in bucket:
                def on_read(n, path=record["path"]):
                    nonlocal done, read
                    done += n
                    read += n
                    report(path)
                try:
                    record["sha256"] = sha256_file(record["path"], stop_event, on_read)
                except ScanCancelled:
                    return unreadable
                except OSError as exc:
                    on_error(record["path"], exc)
                    unreadable.add(record["path"])
        done += max(0, size * len(group) - read)  # ce qu'on a évité de lire compte comme fait
        report(group[-1]["path"])
    return unreadable
