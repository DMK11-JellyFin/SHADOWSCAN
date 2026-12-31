# Python 3.10+ | SHADOWSCAN - ligne de commande et lancement des interfaces.
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="SHADOWSCAN",
        description="Inventaire et rangement de fichiers, en local. Sans option d'interface : "
                    "analyse un dossier et écrit les rapports (CSV et JSON).")
    parser.add_argument("--folder", help="dossier à analyser (par défaut : Téléchargements)")
    parser.add_argument("--output", help="dossier des rapports (par défaut : ./reports, "
                                         "ou Documents/SHADOWSCAN/reports avec une interface)")
    parser.add_argument("--no-hash", action="store_true", help="ne pas rechercher les doublons")
    parser.add_argument("--web", action="store_true", help="ouvrir l'interface (pywebview)")
    parser.add_argument("--gui", action="store_true", help="ouvrir l'ancienne interface (CustomTkinter)")
    parser.add_argument("--scan", action="store_true", help="avec --web ou --gui : lancer l'analyse aussitôt")
    parser.add_argument("--version", action="version", version=f"SHADOWSCAN {__version__}")
    return parser


def main(argv=None) -> int:
    # Une console Windows (cp1252) ne sait pas afficher tous les noms de fichiers : remplacer, ne pas planter.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.web:
        from src.webapi import launch_web
        return launch_web(args.folder, args.output, calculate_hash=False if args.no_hash else None, autoscan=args.scan)

    from src.system import data_dir, default_folder
    folder = args.folder or default_folder()
    if args.gui:
        from src.gui import launch_gui
        launch_gui(folder, args.output or str(data_dir() / "reports"), calculate_hash=not args.no_hash,
                   autoscan=args.scan)
        return 0

    from src.analyzer import analyze_files
    from src.reporter import write_reports
    from src.scanner import scan_directory
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        parser.error(f"ce dossier n'existe pas : {root}")
    output = Path(args.output or "reports").expanduser().resolve()

    print(f"Analyse de {root}")
    records, errors = scan_directory(root, calculate_hash=not args.no_hash, exclude=[output])
    analysis = analyze_files(records)
    try:
        write_reports(records, analysis, errors, output)
    except OSError as exc:
        print(f"Impossible d'écrire les rapports dans {output} : {exc.strerror or exc}", file=sys.stderr)
        return 1

    print(f"  Fichiers            {len(records)}")
    print(f"  Taille totale       {analysis['total_size']} octets")
    print(f"  Groupes de doublons {len(analysis['duplicate_groups'])} ({analysis['wasted_size']} octets en trop)")
    print(f"  Noms trompeurs      {len(analysis['suspicious_files'])}")
    print(f"  Illisibles          {len(errors)}")
    print(f"Rapports : {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
