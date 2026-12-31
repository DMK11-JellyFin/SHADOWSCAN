# Python 3.10+ | SHADOWSCAN - doublons et noms trompeurs.
from __future__ import annotations

import os
import re
from collections import defaultdict
from pathlib import Path

from src.i18n import mark

# Ce que le nom prétend être…
SUSPICIOUS_INNER_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".xls", ".xlsx", ".csv", ".ppt", ".pptx",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".mp3", ".wav", ".mp4", ".mkv", ".avi", ".mov",
    ".zip", ".rar", ".7z",
}
# … et ce qu'il est vraiment : tout ce qu'un double-clic exécute sous Windows.
DANGEROUS_OUTER_EXTENSIONS = {
    ".exe", ".scr", ".com", ".pif", ".cpl", ".msi", ".msix", ".bat", ".cmd", ".ps1", ".vbs", ".vbe",
    ".js", ".jse", ".wsf", ".wsh", ".hta", ".lnk", ".url", ".jar", ".reg", ".application", ".gadget",
}
# Caractères qui inversent l'affichage : « facture_[U+202E]fdp.exe » s'affiche « facture_exe.pdf ».
_BIDI_OVERRIDES = re.compile("[\u202d\u202e]")

DECEPTIVE_REASONS = {
    "double": mark("Double extension : la dernière est la vraie, c'est un programme."),
    "espaces": mark("Des espaces repoussent la vraie extension hors de vue : c'est un programme."),
    "inverse": mark("Un caractère invisible inverse une partie du nom pour cacher la vraie extension."),
}


def deceptive_kind(filename: str) -> str | None:
    """« double », « espaces », « inverse », ou None si le nom est honnête."""
    if _BIDI_OVERRIDES.search(filename):
        return "inverse"
    head, _, extension = filename.rpartition(".")
    if not head or "." + extension.strip().lower() not in DANGEROUS_OUTER_EXTENSIONS:
        return None
    shown = head.rstrip()  # « facture.pdf          .exe » : la fin sort de l'écran
    if os.path.splitext(shown)[1].lower() in SUSPICIOUS_INNER_EXTENSIONS:
        return "double" if shown == head else "espaces"
    return "espaces" if len(head) - len(shown) >= 4 else None


def is_suspicious_filename(filename: str) -> bool:
    return deceptive_kind(filename) is not None


# « rapport (1).pdf », « rapport - Copie.pdf », « rapport_copy 2.pdf », « Copie de rapport.pdf » : probablement
# la copie. (?<![^\W\d_]) : pas précédé d'une lettre, pour ne pas prendre « photocopie » pour une copie.
_COPY_MARK = re.compile(r"\(\d+\)\s*$|(?<![^\W\d_])(copie|copy|copia|kopie)\)?[\s_-]*(\(?\d+\)?)?\s*$"
                        r"|^(copie de|copy of)\s", re.I)


def looks_like_copy(filename: str) -> bool:
    return bool(_COPY_MARK.search(Path(filename).stem))


def pick_original(records):
    """L'exemplaire à garder : pas nommé « copie », puis le plus ancien, puis le chemin le plus court."""
    return min(records, key=lambda r: (looks_like_copy(r["name"]), r.get("modified_utc", ""),
                                       len(r["path"]), r["path"]))


def analyze_files(records):
    category_sizes = defaultdict(int)
    duplicate_index = defaultdict(list)
    suspicious_files = []
    total_size = 0

    for record in records:
        size = record["size_bytes"]
        total_size += size
        category_sizes[record["category"]] += size

        digest = record.get("sha256")
        # Les fichiers vides partagent tous le même hash : les grouper n'apprend rien.
        if digest and size > 0:
            duplicate_index[digest].append(record)

        if is_suspicious_filename(record["name"]):
            suspicious_files.append(record)

    duplicate_groups = [
        {"sha256": digest, "paths": [r["path"] for r in group], "size_bytes": group[0]["size_bytes"],
         "wasted_bytes": group[0]["size_bytes"] * (len(group) - 1), "original": pick_original(group)["path"]}
        for digest, group in duplicate_index.items()
        if len(group) > 1
    ]
    duplicate_groups.sort(key=lambda g: (-g["wasted_bytes"], g["original"]))

    return {
        "total_size": total_size,
        "category_sizes": dict(sorted(category_sizes.items())),
        "duplicate_groups": duplicate_groups,
        "wasted_size": sum(g["wasted_bytes"] for g in duplicate_groups),
        "suspicious_files": suspicious_files,
    }
