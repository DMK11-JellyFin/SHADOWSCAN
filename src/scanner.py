from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import hashlib

CHUNK_SIZE = 1024 * 1024


class ScanCancelled(Exception):
    """Levée quand stop_event est posé pendant le hachage d'un fichier."""


def sha256_file(path: Path, stop_event=None) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK_SIZE):
            if stop_event is not None and stop_event.is_set():
                raise ScanCancelled(f"scan annulé pendant le hachage de {path}")
            digest.update(chunk)
    return digest.hexdigest()

def classify_file(path: Path) -> str:
    extension = path.suffix.lower()
    categories = {
        "Documents": {".pdf", ".doc", ".docx", ".txt", ".odt", ".rtf"},
        "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"},
        "Videos": {".mp4", ".mkv", ".avi", ".mov", ".webm"},
        "Audio": {".mp3", ".wav", ".flac", ".ogg", ".m4a"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
        "Executables": {".exe", ".msi", ".bat", ".cmd", ".ps1", ".scr"},
        "Code": {".py", ".cpp", ".c", ".h", ".hpp", ".js", ".ts", ".html", ".css", ".java"},
        "Spreadsheets": {".xlsx", ".xls", ".csv", ".ods"},
    }
    for category, extensions in categories.items():
        if extension in extensions:
            return category
    return "Other"

def scan_directory(root: Path, calculate_hash: bool = True, progress=None, stop_event=None):
    """progress(record_or_None, path) est appelé après chaque fichier (None = erreur).
    stop_event (threading.Event) permet d'annuler. Les deux sont optionnels (CLI inchangée).

    Le hachage est réservé aux fichiers dont la taille apparaît au moins deux fois :
    une taille unique ne peut pas être un doublon, il est inutile de lire le fichier.
    Les fichiers vides ne sont pas hachés (voir analyzer : ils ne forment pas un
    groupe de doublons). L'annulation est testée entre les fichiers et pendant le
    hachage d'un gros fichier ; un scan annulé renvoie les résultats partiels.
    """
    records = []
    errors = []
    root = root.resolve()

    # Passe 1 : inventaire (stat) + comptage des tailles, sans lire le contenu.
    candidates = []  # (path, stat)
    size_counts = Counter()
    for path in root.rglob("*"):
        if stop_event is not None and stop_event.is_set():
            return records, errors
        try:
            if path.is_symlink() or not path.is_file():
                continue
            stat = path.stat()
        except (OSError, PermissionError) as exc:
            errors.append({"path": str(path), "error": str(exc)})
            if progress:
                progress(None, str(path))
            continue
        candidates.append((path, stat))
        size_counts[stat.st_size] += 1

    # Passe 2 : hachage ciblé, puis enregistrement.
    for path, stat in candidates:
        if stop_event is not None and stop_event.is_set():
            break
        try:
            size = stat.st_size
            digest = ""
            if calculate_hash and size > 0 and size_counts[size] > 1:
                digest = sha256_file(path, stop_event)
            record = {
                "path": str(path.resolve()),
                "name": path.name,
                "extension": path.suffix.lower(),
                "size_bytes": size,
                "modified_utc": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "category": classify_file(path),
                "sha256": digest,
            }
            records.append(record)
            if progress:
                progress(record, str(path))
        except ScanCancelled:
            break
        except (OSError, PermissionError) as exc:
            errors.append({"path": str(path), "error": str(exc)})
            if progress:
                progress(None, str(path))
    return records, errors
