# Python 3.10+ | SHADOWSCAN - export des rapports.
from __future__ import annotations

import csv
import errno
import json
from pathlib import Path

from src.i18n import tr

# Début de chaque rapport : reconnaît les nôtres, que l'on peut remplacer, d'un fichier de l'utilisateur.
_SIGNATURES = {"inventory.csv": "path,name,extension,", "duplicates.csv": "sha256,paths",
               "suspicious_files.csv": "path,name,extension,", "scan_errors.csv": "path,error",
               "summary.json": '{\n  "files_scanned"'}
INVENTORY_FIELDS = ["path", "name", "extension", "size_bytes", "modified_utc", "category", "sha256"]


def _safe_cell(value):
    """Un nom de fichier comme « =HYPERLINK(…) » serait exécuté par Excel à l'ouverture du CSV."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _write_csv(path: Path, fieldnames, rows):
    # surrogatepass n'existe pas en CSV lisible : les noms Linux mal encodés sont remplacés, pas fatals.
    with path.open("w", newline="", encoding="utf-8-sig", errors="replace") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({key: _safe_cell(row.get(key, "")) for key in fieldnames} for row in rows)


def _refuse_foreign_files(output: Path) -> None:
    for name, start in _SIGNATURES.items():
        path = output / name
        if path.exists():
            with path.open(encoding="utf-8-sig", errors="replace") as stream:
                if stream.read(len(start)) != start:
                    raise FileExistsError(errno.EEXIST, tr(
                        "un fichier « {name} » qui ne vient pas de SHADOWSCAN s'y trouve déjà. "
                        "Choisissez un autre dossier de rapports", name=name))


def write_reports(records, analysis, errors, output: Path):
    """Écrit les cinq rapports, en remplaçant les précédents mais jamais un autre fichier."""
    output.mkdir(parents=True, exist_ok=True)
    _refuse_foreign_files(output)
    _write_csv(output / "inventory.csv", INVENTORY_FIELDS, records)
    _write_csv(output / "duplicates.csv", ["sha256", "paths"],
               [{"sha256": group["sha256"], "paths": " | ".join(group["paths"])}
                for group in analysis["duplicate_groups"]])
    _write_csv(output / "suspicious_files.csv", INVENTORY_FIELDS, analysis["suspicious_files"])
    _write_csv(output / "scan_errors.csv", ["path", "error"], [{**e, "error": tr(e["error"])} for e in errors])

    summary = {
        "files_scanned": len(records),
        "total_size_bytes": analysis["total_size"],
        "category_sizes_bytes": analysis["category_sizes"],
        "duplicate_group_count": len(analysis["duplicate_groups"]),
        "duplicate_wasted_bytes": analysis.get("wasted_size", 0),
        "suspicious_file_count": len(analysis["suspicious_files"]),
        "scan_error_count": len(errors),
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
