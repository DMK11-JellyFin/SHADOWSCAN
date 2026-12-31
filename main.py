# Python 3.10+ | SHADOWSCAN - ligne de commande et lancement des interfaces.
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src import __version__, i18n
from src.i18n import describe, tr


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="SHADOWSCAN",
        description=tr("Inventaire et rangement de fichiers, en local. Sans option d'interface : "
                       "analyse un dossier et écrit les rapports (CSV et JSON)."))
    parser.add_argument("--folder", help=tr("dossier à analyser (par défaut : Téléchargements)"))
    parser.add_argument("--output", help=tr("dossier des rapports (par défaut : ./reports, "
                                            "ou Documents/SHADOWSCAN/reports avec une interface)"))
    parser.add_argument("--no-hash", action="store_true", help=tr("ne pas rechercher les doublons"))
    parser.add_argument("--web", action="store_true", help=tr("ouvrir l'interface (pywebview)"))
    parser.add_argument("--gui", action="store_true", help=tr("ouvrir l'ancienne interface (CustomTkinter)"))
    parser.add_argument("--scan", action="store_true", help=tr("avec --web ou --gui : lancer l'analyse aussitôt"))
    parser.add_argument("--lang", choices=[*i18n.LANGUAGES], help=tr("langue de cette ouverture"))
    parser.add_argument("--version", action="version", version=f"SHADOWSCAN {__version__}")
    return parser


def main(argv=None) -> int:
    # Une console Windows (cp1252) ne sait pas afficher tous les noms de fichiers : remplacer, ne pas planter.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    from src.system import data_dir, default_folder, load_prefs
    i18n.set_language(load_prefs()["language"])
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.lang:
        i18n.set_language(args.lang)

    if args.web:
        from src.webapi import launch_web
        return launch_web(args.folder, args.output, calculate_hash=False if args.no_hash else None, autoscan=args.scan)

    folder = args.folder or default_folder()
    if args.gui:
        try:
            from src.gui import launch_gui
        except ImportError as exc:
            from src.system import linux_install_command
            print(tr("Il manque le module Python « {name} ». Pour l'installer :", name=exc.name))
            print("    " + (linux_install_command(["tkinter"]) if exc.name in ("tkinter", "_tkinter") else
                            f"{sys.executable} -m pip install customtkinter"))
            return 1
        launch_gui(folder, args.output or str(data_dir() / "reports"), calculate_hash=not args.no_hash,
                   autoscan=args.scan)
        return 0

    from src.analyzer import analyze_files
    from src.reporter import write_reports
    from src.scanner import scan_directory
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        parser.error(tr("ce dossier n'existe pas : {path}", path=root))
    output = Path(args.output or "reports").expanduser().resolve()

    print(tr("Analyse de {path}", path=root))
    records, errors = scan_directory(root, calculate_hash=not args.no_hash, exclude=[output])
    analysis = analyze_files(records)
    try:
        write_reports(records, analysis, errors, output)
    except OSError as exc:
        print(tr("Impossible d'écrire les rapports : {reason}", reason=tr(describe(exc))), file=sys.stderr)
        return 1

    for label, value in (
            (tr("Fichiers"), len(records)),
            (tr("Taille totale"), tr("{n} octets", n=analysis["total_size"])),
            (tr("Groupes de doublons"), tr("{n} ({size} octets en trop)", n=len(analysis["duplicate_groups"]),
                                           size=analysis["wasted_size"])),
            (tr("Noms trompeurs"), len(analysis["suspicious_files"])),
            (tr("Illisibles"), len(errors))):
        print(f"  {label:<19} {value}")
    print(tr("Rapports : {path}", path=output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
