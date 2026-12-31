# Point d'entrée « logiciel » : double-clic sur SHADOWSCAN.exe (ou sur ce fichier) ouvre directement la fenêtre.
# Les rapports et journaux vont dans Documents\SHADOWSCAN (un .exe n'a pas toujours le droit d'écrire à côté de lui).
import sys
import traceback

from src import i18n
from src.system import data_dir, default_folder, load_prefs


def _show_error(text: str) -> None:
    if sys.stderr:  # absent d'un .exe sans console
        print(text, file=sys.stderr)
    try:
        from tkinter import messagebox
        messagebox.showerror("SHADOWSCAN", text)
    except Exception:  # noqa: BLE001 - dernier recours, déjà consigné dans le fichier
        pass


def main() -> int:
    try:
        i18n.set_language(load_prefs()["language"])
        if sys.platform.startswith("win"):
            import ctypes
            # Pour que la barre des tâches utilise l'icône de SHADOWSCAN et non celle de Python.
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DMK11.SHADOWSCAN")
        try:
            from src.webapi import launch_web
            code = launch_web()
        except Exception:  # noqa: BLE001 - WebView2 absent ou cassé : l'ancienne interface prend le relais
            _log(traceback.format_exc())
            code = 1
        if code:
            from src.gui import launch_gui
            launch_gui(default_folder(), str(data_dir() / "reports"), True, False)
        return 0
    except Exception:  # noqa: BLE001 - en mode fenêtré, sans ceci l'erreur serait invisible
        log = _log(traceback.format_exc())
        _show_error(i18n.tr("Erreur au démarrage. Détails :") + f"\n{log}")
        return 1


def _log(text: str):
    log = data_dir() / "erreur.log"
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(text, encoding="utf-8")
    except OSError:  # Documents protégé en écriture : l'erreur doit quand même s'afficher
        return text
    return log


if __name__ == "__main__":
    raise SystemExit(main())
