# Python 3.10+ | SHADOWSCAN « le registre » : interface web locale (pywebview).
# La logique (scanner/analyzer/organizer/reporter) est inchangée ; ce module ne
# fait que la brancher sur la maquette src/webui/registre.html via le pont JS.
# Aucun serveur, aucun port : pywebview parle directement à cette classe.
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from src import organizer
from src.analyzer import analyze_files, is_suspicious_filename
from src.reporter import write_reports
from src.scanner import scan_directory

CAT_LABELS = {"Documents": "Documents", "Images": "Images", "Videos": "Vidéos", "Audio": "Audio",
              "Archives": "Archives", "Executables": "Exécutables", "Code": "Code",
              "Spreadsheets": "Tableurs", "Other": "Autres"}


def _rgb_to_hex(value: str) -> str | None:
    try:
        r, g, b = (int(x) for x in value.split(",")[:3])
        return f"#{r:02x}{g:02x}{b:02x}"
    except (ValueError, AttributeError):
        return None


def _luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def detect_system() -> dict:
    """Thème et couleurs du système : {theme, accent, desk} (None si inconnu).

    KDE : ~/.config/kdeglobals ; GNOME : gsettings ; Windows : registre.
    Sert au mode « automatique » et à fondre l'interface dans le décor.
    """
    out = {"theme": None, "accent": None, "desk": None}
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                out["theme"] = "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM") as key:
                abgr = winreg.QueryValueEx(key, "AccentColor")[0]
                out["accent"] = f"#{abgr & 0xFF:02x}{(abgr >> 8) & 0xFF:02x}{(abgr >> 16) & 0xFF:02x}"
        except OSError:
            pass
        return out
    kde = Path.home() / ".config" / "kdeglobals"
    if kde.is_file():
        try:
            section, values = "", {}
            for line in kde.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line.startswith("["):
                    section = line.strip("[]")
                elif "=" in line and section in ("Colors:Window", "Colors:Selection", "General"):
                    k, v = line.split("=", 1)
                    values[(section, k.strip())] = v.strip()
            out["desk"] = _rgb_to_hex(values.get(("Colors:Window", "BackgroundNormal"), ""))
            out["accent"] = (_rgb_to_hex(values.get(("General", "AccentColor"), ""))
                             or _rgb_to_hex(values.get(("Colors:Selection", "BackgroundNormal"), "")))
            if out["desk"]:
                out["theme"] = "dark" if _luminance(out["desk"]) < 0.35 else "light"
            elif "dark" in values.get(("General", "ColorScheme"), "").lower():
                out["theme"] = "dark"
            return out
        except OSError:
            pass
    try:
        scheme = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                                capture_output=True, text=True, timeout=3).stdout
        if "dark" in scheme:
            out["theme"] = "dark"
        elif "light" in scheme or "default" in scheme:
            out["theme"] = "light"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return out


def _prefs_path() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home())) / "SHADOWSCAN"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "shadowscan"
    return base / "registre.json"


def load_prefs() -> dict:
    prefs = {"theme": "auto", "system_accent": True}
    try:
        data = json.loads(_prefs_path().read_text(encoding="utf-8"))
        if data.get("theme") in ("auto", "light", "dark"):
            prefs["theme"] = data["theme"]
        if isinstance(data.get("system_accent"), bool):
            prefs["system_accent"] = data["system_accent"]
    except (OSError, ValueError):
        pass
    return prefs


def save_prefs(prefs: dict) -> None:
    try:
        path = _prefs_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(prefs, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _open_in_system(path: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class RegistreApi:
    """Pont JS <-> Python. Les méthodes publiques sont appelables depuis la page.

    Les tâches longues (scan, plan IA, application) tournent en thread et
    rappellent la page via window.evaluate_js : __scanProgress/__scanDone,
    __planProgress/__planDone, __applyDone. Sans fenêtre (tests), les
    rappels sont simplement ignorés et les méthodes *_sync font le travail.
    """

    def __init__(self, folder, output, calculate_hash=True):
        self.folder = str(Path(folder).expanduser())
        self.output = str(Path(output).expanduser())
        self.calculate_hash = calculate_hash
        self.url = organizer.DEFAULT_URL
        self.recursive = False
        self._window = None
        self.root: Path | None = None
        self.records: list[dict] = []
        self.errors: list[dict] = []
        self.analysis: dict | None = None
        self.journal: list[str] = []
        self._scan_stop = threading.Event()
        self._plan_stop = threading.Event()
        self._busy = False

    # --- rappels vers la page ---
    def _emit(self, fn: str, payload) -> None:
        if self._window is None:
            return
        try:
            self._window.evaluate_js(f"window.{fn}({json.dumps(payload, ensure_ascii=False)})")
        except Exception:  # noqa: BLE001 - fenêtre fermée pendant une tâche
            pass

    # --- état initial ---
    def initial(self):
        return {"folder": self.folder, "output": self.output, "hash": self.calculate_hash,
                "url": self.url, "recursive": self.recursive,
                "prefs": load_prefs(), "system": detect_system()}

    def set_prefs(self, theme=None, system_accent=None):
        prefs = load_prefs()
        if theme in ("auto", "light", "dark"):
            prefs["theme"] = theme
        if system_accent is not None:
            prefs["system_accent"] = bool(system_accent)
        save_prefs(prefs)
        return prefs

    def set_settings(self, url=None, output=None, calculate_hash=None, recursive=None):
        if url:
            self.url = url.strip() or organizer.DEFAULT_URL
        if output:
            self.output = str(Path(output).expanduser())
        if calculate_hash is not None:
            self.calculate_hash = bool(calculate_hash)
        if recursive is not None:
            self.recursive = bool(recursive)
        return self.initial()

    def choose_folder(self):
        if self._window is None:
            return None
        import webview
        result = self._window.create_file_dialog(webview.FOLDER_DIALOG, directory=self.folder)
        if result:
            self.folder = result[0]
            return self.folder
        return None

    def choose_output(self):
        if self._window is None:
            return None
        import webview
        result = self._window.create_file_dialog(webview.FOLDER_DIALOG, directory=self.output)
        if result:
            self.output = result[0]
            return self.output
        return None

    # --- scan ---
    def scan(self, folder=None):
        if self._busy:
            return {"error": "Une tâche est déjà en cours."}
        root = Path(folder or self.folder).expanduser()
        if not root.is_dir():
            return {"error": f"Dossier invalide : {root}"}
        self.folder = str(root)
        self._busy = True
        self._scan_stop.clear()
        threading.Thread(target=self._scan_worker, args=(root,), daemon=True).start()
        return {"started": True}

    def cancel_scan(self):
        self._scan_stop.set()
        return {"ok": True}

    def _scan_worker(self, root: Path):
        try:
            payload = self._scan_sync(root, progress=True)
        except Exception as exc:  # noqa: BLE001
            payload = {"error": str(exc)}
        # Libérer avant d'émettre : la page enchaîne aussitôt (scan -> plan),
        # sinon elle reçoit « une tâche est déjà en cours ».
        self._busy = False
        self._emit("__scanDone", payload)

    def _scan_sync(self, root: Path, progress=False):
        self.root = root.resolve()
        live = {"count": 0, "size": 0, "errors": 0, "last": 0.0}

        def on_progress(rec, path):
            if rec is None:
                live["errors"] += 1
            else:
                live["count"] += 1
                live["size"] += rec["size_bytes"]
            now = time.monotonic()
            if progress and now - live["last"] > 0.12:
                live["last"] = now
                self._emit("__scanProgress", {"count": live["count"], "size": live["size"],
                                              "errors": live["errors"], "path": path})

        self.records, self.errors = scan_directory(
            self.root, calculate_hash=self.calculate_hash,
            progress=on_progress if progress else None, stop_event=self._scan_stop)
        self.analysis = analyze_files(self.records)
        return self._scan_payload(cancelled=self._scan_stop.is_set())

    def _scan_payload(self, cancelled=False):
        root = self.root
        size_by_path = {r["path"]: r["size_bytes"] for r in self.records}
        groups = sorted(self.analysis["duplicate_groups"],
                        key=lambda g: -(sum(size_by_path.get(p, 0) for p in g["paths"])
                                        - max((size_by_path.get(p, 0) for p in g["paths"]), default=0)))
        dup_of, hash_of = {}, {}
        for i, g in enumerate(groups):
            letter = chr(65 + i) if i < 26 else f"{chr(65 + i % 26)}{i // 26}"
            for p in g["paths"]:
                dup_of[p] = letter
            hash_of[letter] = g["sha256"][:8] + "…" + g["sha256"][-4:]

        def rel_dir(path: str) -> str:
            try:
                rel = Path(path).parent.relative_to(root)
            except ValueError:
                return ""
            return "" if str(rel) == "." else rel.as_posix()

        files = [{
            "id": i, "path": r["path"], "name": r["name"], "size": r["size_bytes"],
            "cat": CAT_LABELS.get(r["category"], r["category"]), "dir": rel_dir(r["path"]),
            "date": r["modified_utc"][:10], "dup": dup_of.get(r["path"], ""),
            "bad": is_suspicious_filename(r["name"]),
        } for i, r in enumerate(self.records)]
        errors = [{
            "id": len(files) + i, "path": e["path"], "name": Path(e["path"]).name,
            "err": e["error"], "dir": rel_dir(e["path"]),
        } for i, e in enumerate(self.errors)]
        return {"root": str(root), "files": files, "errors": errors, "hashes": hash_of,
                "total": self.analysis["total_size"], "cancelled": cancelled}

    # --- plan de rangement ---
    def plan(self, source="rules", model=""):
        if self._busy:
            return {"error": "Une tâche est déjà en cours."}
        if self.root is None:
            return {"error": "Lance d'abord un scan."}
        reason = organizer.is_protected_root(self.root)
        if reason:
            return {"error": f"Rangement refusé : {reason}"}
        if source == "llm":
            if not model or model == "(aucun modèle)":
                return {"error": "Aucun modèle Ollama sélectionné."}
            if not organizer.is_local_url(self.url):
                return {"error": "L'URL d'Ollama doit rester locale (localhost ou 127.0.0.1). "
                                 "Les noms de fichiers ne doivent pas quitter la machine."}
        self._busy = True
        self._plan_stop.clear()
        threading.Thread(target=self._plan_worker, args=(source, model), daemon=True).start()
        return {"started": True}

    def cancel_plan(self):
        self._plan_stop.set()
        return {"ok": True}

    def _plan_worker(self, source, model):
        try:
            payload = self._plan_sync(source, model, progress=True)
        except Exception as exc:  # noqa: BLE001
            payload = {"error": str(exc)}
        # Libérer avant d'émettre : la page enchaîne aussitôt (scan -> plan),
        # sinon elle reçoit « une tâche est déjà en cours ».
        self._busy = False
        self._emit("__planDone", payload)

    def _plan_sync(self, source="rules", model="", progress=False):
        out = Path(self.output).expanduser()
        records = organizer.list_files(self.root, self.recursive, exclude=[out])

        def on_progress(done, total):
            if progress:
                self._emit("__planProgress", {"done": done, "total": total})

        moves, warnings = organizer.build_plan(
            self.root, records, use_ai=(source == "llm"), model=model, base_url=self.url,
            stop_event=self._plan_stop, progress=on_progress)
        # Un nom trompeur n'est jamais proposé au déplacement d'office :
        # la destination reste vide, à l'utilisateur de la choisir en connaissance de cause.
        plan = {m["src"]: {"dest": "" if organizer.is_suspect(m["name"]) else m["folder"],
                           "src": "modèle" if m["source"] == "IA" else "règle"}
                for m in moves}
        return {"plan": plan, "warnings": warnings, "total": len(records),
                "cancelled": self._plan_stop.is_set()}

    def models(self):
        try:
            return {"models": organizer.list_models(self.url)}
        except Exception as exc:  # noqa: BLE001
            return {"models": [], "error": str(getattr(exc, "reason", exc))}

    # --- application / annulation ---
    def apply(self, moves):
        if self._busy:
            return {"error": "Une tâche est déjà en cours."}
        if self.root is None:
            return {"error": "Lance d'abord un scan."}
        self._busy = True
        threading.Thread(target=self._apply_worker, args=(moves,), daemon=True).start()
        return {"started": True}

    def _apply_worker(self, moves):
        try:
            payload = self._apply_sync(moves)
        except Exception as exc:  # noqa: BLE001
            payload = {"error": str(exc)}
        # Libérer avant d'émettre : la page enchaîne aussitôt (scan -> plan),
        # sinon elle reçoit « une tâche est déjà en cours ».
        self._busy = False
        self._emit("__applyDone", payload)

    def _apply_sync(self, moves):
        todo = [{"src": m["path"], "folder": m["dest"], "checked": True}
                for m in moves if m.get("dest")]
        journal_dir = Path(self.output).expanduser().resolve() / "journals"
        result = organizer.apply_moves(self.root, todo, journal_dir)
        self.journal.append(f"Rangement : {result['moved']} fichiers déplacés "
                            f"(journal {Path(result['journal']).name})")
        return {"moved": sorted(result["moved_paths"]),
                "skipped": [{"path": p, "reason": r} for p, r in result["skipped"]],
                "journal": Path(result["journal"]).name}

    def undo(self):
        journal_dir = Path(self.output).expanduser().resolve() / "journals"
        path = organizer.latest_journal(journal_dir) if journal_dir.is_dir() else None
        if path is None:
            return {"error": "Aucun rangement à annuler."}
        result = organizer.undo_journal(path)
        self.journal.append(f"Annulation : {result['restored']} fichiers remis en place")
        return {"restored": result["restored"],
                "failed": [{"path": p, "reason": r} for p, r in result["failed"]]}

    # --- rapports / journal / divers ---
    def export_reports(self):
        if not self.analysis:
            return {"error": "Lance d'abord un scan."}
        out = Path(self.output).expanduser().resolve()
        try:
            write_reports(self.records, self.analysis, self.errors, out)
        except OSError as exc:
            return {"error": f"Impossible d'écrire les rapports : {exc}"}
        self.journal.append(f"Rapport exporté dans {out}")
        return {"output": str(out)}

    def journal_entries(self):
        journal_dir = Path(self.output).expanduser().resolve() / "journals"
        latest = organizer.latest_journal(journal_dir) if journal_dir.is_dir() else None
        return {"entries": self.journal,
                "undoable": latest.name if latest else None}

    def reveal(self, path):
        p = Path(path)
        target = p.parent if p.is_file() else p
        if target.is_dir():
            _open_in_system(target)
            return {"ok": True}
        return {"error": "Dossier introuvable."}


def launch_web(folder, output, calculate_hash=True, autoscan=False):
    """Ouvre « le registre » dans une fenêtre pywebview. Renvoie un code de sortie."""
    try:
        import webview
    except ImportError:
        extra = "[qt]" if sys.platform.startswith("linux") else ""
        print("pywebview n'est pas installé. Installe-le avec :\n"
              f'    pip install "pywebview{extra}"\n'
              "L'interface classique reste disponible avec --gui.")
        return 1
    html = (Path(__file__).resolve().parent / "webui" / "registre.html").read_text(encoding="utf-8")
    api = RegistreApi(folder, output, calculate_hash)
    window = webview.create_window("SHADOWSCAN — le registre", html=html, js_api=api,
                                   width=1280, height=800, min_size=(900, 600))
    api._window = window
    if autoscan:
        def _autoscan():
            try:
                window.evaluate_js("window.__autoscan && window.__autoscan()")
            except Exception:  # noqa: BLE001 - le scan reste lançable à la main
                pass
        window.events.loaded += _autoscan
    webview.start()
    return 0
