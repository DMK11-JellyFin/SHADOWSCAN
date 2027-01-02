# Python 3.10+ | SHADOWSCAN - interface principale (page web locale dans une fenêtre pywebview).
# Ce module branche scanner/analyzer/organizer/reporter sur src/webui via le pont JS.
# Aucun serveur, aucun port : pywebview parle directement à cette classe.
from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path

from src import __version__, blank_window, i18n, organizer, shelves, system, titlebar, titlebar_qt, trash
from src.analyzer import DECEPTIVE_REASONS, analyze_files, deceptive_kind
from src.i18n import describe, mark, tr
from src.reporter import write_reports
from src.scanner import scan_directory
from src.system import (
    CAT_LABELS,
    LIBRARIES,
    available_memory,
    data_dir,
    default_folder,
    detect_system,
    journal_dirs,
    known_folders,
    load_prefs,
    load_settings,
    open_in_system,
    reveal,
    save_prefs,
    save_settings,
)

WEBUI = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "src" / "webui"
BUSY = mark("Une tâche est déjà en cours.")
PREVIEW = 5000  # fichiers regardés pendant que l'on écrit ses dossiers
NO_SCAN = mark("Analysez d'abord un dossier.")
ROWS_PER_CALL = 4000


def _error(text: str, **values) -> dict:
    return {"error": tr(text, **values)}


class RegistreApi:
    """Pont JS <-> Python. Seules les méthodes publiques sont appelables depuis la page.

    Tout l'état est privé (préfixe _) : pywebview expose récursivement les attributs
    publics, et un simple `root` public offrirait root.unlink() ou root.rename() au JS.

    Les tâches longues tournent en thread et rappellent la page via window.evaluate_js :
    __scanProgress/__scanDone, __planProgress/__planDone, __applyProgress/__applyDone, __trashProgress/__trashDone.
    Sans fenêtre (tests), les rappels sont ignorés et les méthodes *_sync font le travail.

    Un message passager arrive traduit. Ce qui reste affiché (types, raisons, erreurs de lecture) arrive en
    français, et la page le traduit : elle peut ainsi changer de langue sans refaire l'analyse.
    """

    def __init__(self, folder, output, calculate_hash=True, recursive=False, url=None, model="", source="rules",
                 autoscan=False, libraries=False, mine=()):
        self._folder = str(Path(folder).expanduser())
        self._output = str(Path(output).expanduser())
        self._calculate_hash = bool(calculate_hash)
        self._recursive = bool(recursive)
        self._url = url or organizer.DEFAULT_URL
        self._model, self._source = model, source
        self._autoscan = autoscan
        self._use_libraries = bool(libraries)
        self._libraries: dict[str, Path] = {}  # dossiers personnels utilisables depuis le dossier analysé
        self._mine = shelves.clean(list(mine))  # « Mes dossiers »
        self._shelves: shelves.Shelves | None = None  # les mêmes, vus depuis le dossier analysé
        self._bases: dict[str, Path] = {}  # d'où partent les destinations « :Documents/… »
        self._window = None
        self._bar = titlebar  # module qui commande la fenêtre quand la page dessine la barre de titre
        self._handle = None  # ce qu'il lui faut pour la retrouver ; vide, la barre du système est restée
        self._root: Path | None = None
        self._dirs: dict[str, str] = {}  # dossier absolu -> chemin affiché, relatif au dossier analysé
        self._records: list[dict] = []
        self._errors: list[dict] = []
        self._analysis: dict | None = None
        self._scan_stop = threading.Event()
        self._plan_stop = threading.Event()
        self._apply_stop = threading.Event()
        self._trash_stop = threading.Event()
        self._lock = threading.Lock()
        self._busy = False

    # --- tâches ---
    def _acquire(self) -> bool:
        with self._lock:
            if self._busy:
                return False
            self._busy = True
            return True

    def _run(self, done_event: str, work) -> None:
        """Exécute work() en thread puis émet done_event avec son résultat."""
        def worker():
            try:
                payload = work()
            except Exception as exc:  # noqa: BLE001 - l'erreur est montrée dans la page
                payload = {"error": tr(describe(exc))}
            # Libérer avant d'émettre : la page enchaîne aussitôt (scan -> plan),
            # sinon elle reçoit « une tâche est déjà en cours ».
            self._busy = False
            self._emit(done_event, payload)
        threading.Thread(target=worker, daemon=True).start()

    def _emit(self, fn: str, payload) -> None:
        if self._window is None:
            return
        try:
            # ensure_ascii : un nom Linux mal encodé (surrogate isolé) ne doit pas bloquer la page.
            self._window.evaluate_js(f"window.{fn}({json.dumps(payload)})")
        except Exception:  # noqa: BLE001 - fenêtre fermée pendant une tâche
            pass

    # --- état initial et réglages ---
    def initial(self):
        return {"folder": self._folder, "output": self._output, "hash": self._calculate_hash,
                "url": self._url, "recursive": self._recursive, "model": self._model, "source": self._source,
                "useLibraries": self._use_libraries, "titlebar": self._bar.KIND if self._handle else "",
                "autoscan": self._autoscan, "version": __version__, "places": known_folders(),
                "mine": self._mine, "spots": LIBRARIES, "cat": load_settings().get("cat", False),
                "prefs": load_prefs(), "system": detect_system(), "lang": i18n.language()}

    def window_command(self, name):
        """Barre de titre dessinée par la page : ses boutons et, sous Linux, ce que l'on saisit."""
        if not self._handle or name not in self._bar.COMMANDS:
            return
        if name.startswith(("move", "resize")):
            self._bar.command(self._handle, name)  # la souris est déjà en route
        else:
            # Un instant plus tard : la page doit recevoir la réponse avant que la fenêtre ne se ferme.
            threading.Timer(0.03, self._bar.command, (self._handle, name)).start()

    def set_prefs(self, theme=None, system_accent=None, language=None):
        prefs = load_prefs()
        if theme in ("auto", "light", "dark"):
            prefs["theme"] = theme
        if system_accent is not None:
            prefs["system_accent"] = bool(system_accent)
        if language in ("auto", *i18n.LANGUAGES):
            prefs["language"] = language
            i18n.set_language(language)
        save_prefs(prefs)
        return {**prefs, "lang": i18n.language()}

    def adopt(self):
        """La créature de l'accueil a été trouvée : elle reste, et n'a plus peur de la lampe."""
        save_settings(cat=True)

    def set_settings(self, url=None, output=None, calculate_hash=None, recursive=None, model=None, source=None,
                     libraries=None):
        if url is not None:
            url = url.strip() or organizer.DEFAULT_URL
            if not organizer.is_local_url(url):
                return _error("L'adresse d'Ollama doit rester sur cette machine (localhost ou 127.0.0.1) : "
                              "les noms de fichiers ne doivent pas la quitter.")
            self._url = url
        if output and output.strip():
            self._output = str(Path(output.strip()).expanduser())
        if calculate_hash is not None:
            self._calculate_hash = bool(calculate_hash)
        if recursive is not None:
            self._recursive = bool(recursive)
        if model is not None:
            self._model = str(model)
        if source in ("rules", "llm"):
            self._source = source
        if libraries is not None:
            self._use_libraries = bool(libraries)
        self._remember()
        return self.initial()

    def _remember(self):
        save_settings(url=self._url, output=self._output, folder=self._folder, model=self._model,
                      source=self._source, hash=self._calculate_hash, recursive=self._recursive,
                      libraries=self._use_libraries, mine=self._mine)

    def _pick_folder(self, start: str):
        if self._window is None:
            return None
        import webview
        kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        start = Path(start)
        while not start.is_dir() and start.parent != start:
            start = start.parent
        words = getattr(self._window, "localization", None)
        if isinstance(words, dict):  # titre de cette fenêtre sous Linux ; Windows écrit le sien
            words["linux.openFolder"] = tr("Choisir un dossier")
        result = self._window.create_file_dialog(kind, directory=str(start))
        return result[0] if result else None

    def choose_folder(self):
        return self._pick_folder(self._folder)

    def choose_output(self):
        return self._pick_folder(self._output)

    # --- scan ---
    def scan(self, folder=None):
        root = Path(folder or self._folder).expanduser()
        if not root.is_dir():
            return _error("Ce dossier n'existe pas ou n'est pas accessible : {path}", path=root)
        if not self._acquire():
            return _error(BUSY)
        self._folder = str(root)
        self._remember()
        self._scan_stop.clear()
        self._run("__scanDone", lambda: self._scan_work(root))
        return {"started": True}

    def cancel_scan(self):
        self._scan_stop.set()
        return {"ok": True}

    def _scan_work(self, root: Path):
        payload = self._scan_sync(root, progress=True)
        # Les lignes sont lues ensuite par rows(), par paquets : un dossier de 100 000
        # fichiers ferait sinon un seul message de 25 Mo qui fige la fenêtre.
        payload["count"] = len(payload.pop("files"))
        return payload

    def _scan_sync(self, root: Path, progress=False):
        self._root, self._dirs = Path(root).resolve(), {}
        self._libraries = organizer.usable_libraries(self._root, self._known())
        self._look_from_here()
        live = {"count": 0, "size": 0, "errors": 0, "last": 0.0}

        def flush(path, **extra):
            now = time.monotonic()
            if now - live["last"] < 0.12:
                return
            live["last"] = now
            self._emit("__scanProgress", {"count": live["count"], "size": live["size"], "errors": live["errors"],
                                          "path": path, **extra})

        def on_progress(rec, path):
            if rec is None:
                live["errors"] += 1
            else:
                live["count"] += 1
                live["size"] += rec["size_bytes"]
            flush(path)

        def on_hash(done, total, path):
            flush(path, hashing=done / total if total else 1)

        self._records, self._errors = scan_directory(
            self._root, calculate_hash=self._calculate_hash, progress=on_progress if progress else None,
            stop_event=self._scan_stop, exclude=self._own_folders(),
            hash_progress=on_hash if progress else None)
        self._analysis = analyze_files(self._records)
        return self._scan_payload(cancelled=self._scan_stop.is_set())

    # --- « Mes dossiers » ---
    def _look_from_here(self):
        """Situe les dossiers de la personne par rapport au dossier analysé."""
        self._shelves = shelves.Shelves(self._root, self._mine, self._known())
        self._bases = {**self._shelves.bases, **self._libraries}
        self._dirs = {}

    @staticmethod
    def _known() -> dict:
        return {f["label"]: f["path"] for f in known_folders(LIBRARIES)}

    def save_folders(self, folders):
        """Retient les dossiers de la personne et crée ceux qui manquent. En retirer un ne supprime rien."""
        if not self._acquire():
            return _error(BUSY)
        try:
            self._mine, made, errors = shelves.create(shelves.clean(folders), self._known())
            self._remember()
            if self._root:
                self._look_from_here()
        finally:
            self._busy = False
        return {"mine": self._mine, "made": made, "errors": errors, "folders": self._folders() if self._root else [],
                "bases": self._shown_bases(), "piles": self._piles()}

    def preview_folders(self, folders):
        """Pour chaque dossier en cours d'écriture : ce qu'il reconnaît seul, et les fichiers qu'il recevrait."""
        valid = {i: item[0] for i, raw in enumerate(folders) if (item := shelves.clean([raw]))}
        found: dict[str, list[str]] = {}
        view = shelves.Shelves(self._root or Path.home(), list(valid.values()), self._known())
        for rec in self._records[:PREVIEW] if self._root else ():
            if (self._recursive or Path(rec["path"]).parent == self._root) and not organizer.is_suspect(rec["name"]):
                dest = view.match(rec)
                if dest:
                    found.setdefault(dest, []).append(rec["name"])
        out = []
        for i, _raw in enumerate(folders):
            if i not in valid:
                out.append(None)
                continue
            names = found.get(view.dest_of(valid[i]), [])
            out.append({"knows": shelves.automatic(valid[i]["path"].rpartition("/")[2]), "count": len(names),
                        "names": names[:4]})
        return {"rows": out, "scanned": self._root is not None}

    def _piles(self) -> list[str]:
        """Les dossiers de la personne, tels qu'on les nomme dans le plan : chacun a son propre tas au sol."""
        return sorted(self._shelves.dests) if self._root else []

    def _shown_bases(self) -> dict:
        return {f":{label}": str(path) for label, path in self._bases.items()}

    def _own_folders(self) -> list[Path]:
        """Rapports et journaux de SHADOWSCAN : ni inventoriés, ni rangés."""
        return [Path(self._output), Path(self._output) / "journals", data_dir()]

    def _rel_dir(self, path: str) -> str:
        folder = os.path.dirname(path)
        if folder not in self._dirs:
            self._dirs[folder] = ""
            for prefix, base in (("", self._root), *((f":{label}", p) for label, p in self._bases.items())):
                try:
                    inner = Path(folder).relative_to(base).as_posix()
                except ValueError:
                    continue
                self._dirs[folder] = "/".join(part for part in (prefix, inner if inner != "." else "") if part)
                break
        return self._dirs[folder]

    def _scan_payload(self, cancelled=False):
        dup_of, hash_of, keep = {}, {}, set()
        for i, group in enumerate(self._analysis["duplicate_groups"]):
            letter = chr(65 + i) if i < 26 else f"{chr(65 + i % 26)}{i // 26}"
            dup_of.update(dict.fromkeys(group["paths"], letter))
            hash_of[letter] = group["sha256"][:8] + "…" + group["sha256"][-4:]
            keep.add(group["original"])
        locks: dict = {}
        files = []
        for i, r in enumerate(self._records):
            kind = deceptive_kind(r["name"])
            files.append({
                "id": i, "path": r["path"], "name": r["name"], "size": r["size_bytes"],
                "cat": CAT_LABELS.get(r["category"], r["category"]), "dir": self._rel_dir(r["path"]),
                "date": r["modified_utc"][:10], "dup": dup_of.get(r["path"], ""), "keep": r["path"] in keep,
                "bad": kind is not None, "why": DECEPTIVE_REASONS.get(kind, ""), "cloud": bool(r.get("cloud")),
                "lock": organizer.lock_reason(self._root, r["path"], locks) or "",
            })
        errors = [{"id": len(files) + i, "path": e["path"], "name": Path(e["path"]).name or e["path"],
                   "err": e["error"], "dir": self._rel_dir(e["path"])} for i, e in enumerate(self._errors)]
        self._files = files
        return {"root": str(self._root), "files": files, "errors": errors, "hashes": hash_of,
                "total": self._analysis["total_size"], "wasted": self._analysis["wasted_size"],
                "folders": self._folders(), "libraries": {f":{k}": str(p) for k, p in self._libraries.items()},
                "bases": self._shown_bases(), "piles": self._piles(), "cancelled": cancelled,
                "refused": organizer.is_protected_root(self._root)}

    def _folders(self) -> list[str]:
        """Dossiers où ranger : ceux de la personne, ceux du dossier analysé, puis les dossiers personnels."""
        out = [*self._shelves.present(), *organizer.existing_folders(self._root)]
        for label, path in self._libraries.items():
            out += [f":{label}", *(f":{label}/{d}" for d in organizer.existing_folders(path, 25) if "/" not in d)]
        return list(dict.fromkeys(out))

    def rows(self, start=0, count=ROWS_PER_CALL):
        """Lignes du dernier scan, par paquets."""
        start = max(0, int(start))
        return self._files[start:start + min(int(count), ROWS_PER_CALL)] if self._root else []

    # --- plan de rangement ---
    def plan(self, source="rules", model=""):
        if self._root is None:
            return _error(NO_SCAN)
        reason = organizer.is_protected_root(self._root)
        if reason:
            return {**_error(reason), "refused": True}
        if source == "llm":
            if not model:
                return _error("Aucun modèle Ollama sélectionné.")
            if not organizer.is_local_url(self._url):
                return _error("L'adresse d'Ollama doit rester sur cette machine (localhost ou 127.0.0.1) : "
                              "les noms de fichiers ne doivent pas la quitter.")
        if not self._acquire():
            return _error(BUSY)
        self._plan_stop.clear()
        self._run("__planDone", lambda: self._plan_work(source, model))
        return {"started": True}

    def cancel_plan(self):
        self._plan_stop.set()
        return {"ok": True}

    def _plan_work(self, source, model):
        payload = self._plan_sync(source, model, progress=True)
        ids = {r["path"]: i for i, r in enumerate(self._records)}
        payload["plan"] = [[ids[p], m["dest"], 1 if m["src"] == "modèle" else 0, 1 if m["on"] else 0]
                           for p, m in payload["plan"].items() if p in ids]
        return payload

    def _plan_sync(self, source="rules", model="", progress=False):
        records = organizer.list_files(self._root, self._recursive, exclude=self._own_folders())

        def on_progress(done, total):
            if progress:
                self._emit("__planProgress", {"done": done, "total": total})

        moves, warnings = organizer.build_plan(
            self._root, records, use_ai=(source == "llm"), model=model, base_url=self._url,
            stop_event=self._plan_stop, progress=on_progress,
            libraries=self._libraries if self._use_libraries else None, mine=self._shelves)
        # Un nom trompeur n'est jamais proposé au déplacement d'office :
        # la destination reste vide, à l'utilisateur de la choisir en connaissance de cause.
        plan = {}
        for m in moves:
            suspect = organizer.is_suspect(m["name"])
            plan[m["src"]] = {"dest": "" if suspect else m["folder"], "on": m["checked"] and not suspect,
                              "src": "modèle" if m["source"] == "IA" else "règle"}
        return {"plan": plan, "warnings": warnings, "total": len(records), "cancelled": self._plan_stop.is_set()}

    def models(self):
        try:
            loaded = organizer.loaded_models(self._url)
            return {"models": [{**m, "loaded": m["name"] in loaded} for m in organizer.installed_models(self._url)],
                    "memory": available_memory()}
        except Exception as exc:  # noqa: BLE001
            return {"models": [], "error": tr(describe(exc))}

    # --- application / annulation ---
    def apply(self, moves):
        """moves : [{"id": n, "dest": "Dossier"}]. Les chemins viennent du scan, jamais de la page."""
        if self._root is None:
            return _error(NO_SCAN)
        reason = organizer.is_protected_root(self._root)
        if reason:
            return _error(reason)
        if not self._acquire():
            return _error(BUSY)
        self._apply_stop.clear()
        self._run("__applyDone", lambda: self._apply_sync(moves, progress=True))
        return {"started": True}

    def cancel_apply(self):
        self._apply_stop.set()
        return {"ok": True}

    def _apply_sync(self, moves, progress=False):
        by_path = {r["path"]: i for i, r in enumerate(self._records)}
        todo = []
        for m in moves:
            index = m["id"] if "id" in m else by_path.get(m.get("path"), -1)
            if m.get("dest") and isinstance(index, int) and 0 <= index < len(self._records):
                todo.append({"src": self._records[index]["path"], "folder": m["dest"], "checked": True})
        last = [0.0]

        def on_progress(done, total):
            now = time.monotonic()
            if progress and (now - last[0] > 0.1 or done == total):
                last[0] = now
                self._emit("__applyProgress", {"done": done, "total": total})

        journal_dir = Path(self._output).expanduser().resolve() / "journals"
        result = organizer.apply_moves(self._root, todo, journal_dir, self._apply_stop, on_progress, self._bases)
        # L'inventaire suit les fichiers : un rapport exporté ensuite donne leur nouvelle place.
        changed = []
        for move in result["moves"]:
            i, new = by_path[move["from"]], Path(move["to"])
            self._records[i].update(path=str(new), name=new.name)
            changed.append({"id": i, "path": str(new), "name": new.name, "dir": self._rel_dir(str(new))})
        if changed:
            self._analysis = analyze_files(self._present())
        return {"moved": sorted(result["moved_paths"]), "changed": changed,
                "skipped": [{"path": p, "reason": r} for p, r in result["skipped"]],
                "journal": Path(result["journal"]).name, "file": result["journal"],
                "cancelled": self._apply_stop.is_set()}

    # --- copies à la Corbeille ---
    def trash(self, pairs):
        """pairs : [{"id": copie, "keep": exemplaire gardé}]. Les chemins viennent du scan, jamais de la page."""
        if self._root is None:
            return _error(NO_SCAN)
        reason = organizer.is_protected_root(self._root)
        if reason:
            return _error(reason)
        if not self._acquire():
            return _error(BUSY)
        self._trash_stop.clear()
        self._run("__trashDone", lambda: self._trash_sync(pairs, progress=True))
        return {"started": True}

    def cancel_trash(self):
        self._trash_stop.set()
        return {"ok": True}

    def _present(self) -> list[dict]:
        """Fichiers inventoriés, sans les copies parties à la Corbeille. Leur numéro reste pris : la page s'en sert."""
        return [r for r in self._records if not r.get("trashed")]

    def _trash_sync(self, pairs, progress=False):
        def known(index):
            return isinstance(index, int) and 0 <= index < len(self._records)

        todo = [(m["id"], m["keep"]) for m in pairs if known(m.get("id")) and known(m.get("keep"))]
        leaving = {copy for copy, _ in todo}  # un exemplaire gardé ne peut pas partir dans le même lot
        removed, skipped, locks, size, last = [], [], {}, 0, 0.0
        for done, (i, k) in enumerate(todo, 1):
            if self._trash_stop.is_set():
                break
            copy, kept = self._records[i], self._records[k]
            try:
                if i == k or k in leaving or not copy["sha256"] or copy["sha256"] != kept["sha256"]:
                    raise OSError(tr("ce n'est pas une copie"))
                home = next((base for base in (self._root, *self._libraries.values())
                             if base in Path(copy["path"]).parents), self._root)
                reason = organizer.lock_reason(home, copy["path"], locks)
                if reason:
                    raise OSError(tr("laissé en place ({reason})", reason=tr(reason)))
                trash.trash_copy(copy["path"], kept["path"], self._trash_stop)
                copy["trashed"] = True
                removed.append(i)
                size += copy["size_bytes"]
            except trash.Stopped:
                break
            except OSError as exc:
                skipped.append({"path": copy["path"], "reason": tr(describe(exc))})
            if progress and (time.monotonic() - last > 0.1 or done == len(todo)):
                last = time.monotonic()
                self._emit("__trashProgress", {"done": done, "total": len(todo)})
        if removed:
            self._analysis = analyze_files(self._present())
        return {"removed": removed, "size": size, "skipped": skipped, "cancelled": self._trash_stop.is_set()}

    def undo(self, file=None):
        """Annule un rangement (le dernier par défaut)."""
        dirs = journal_dirs(self._output)
        if file is None:
            path = organizer.latest_journal(dirs)
        else:  # la page ne peut désigner qu'un journal que history() lui a montré
            path = next((p for p in organizer._journal_files(dirs) if str(p) == file or str(p.resolve()) == file), None)
        if path is None:
            return _error("Aucun rangement à annuler.")
        if not self._acquire():
            return _error(BUSY)
        try:
            result = organizer.undo_journal(path)
        except (OSError, ValueError) as exc:
            return _error("Journal illisible : {reason}", reason=tr(describe(exc)))
        finally:
            self._busy = False
        return {"restored": result["restored"],
                "failed": [{"path": p, "reason": r} for p, r in result["failed"]]}

    def history(self):
        return {"entries": organizer.history(journal_dirs(self._output))}

    # --- rapports / divers ---
    def export_reports(self):
        if not self._analysis:
            return _error(NO_SCAN)
        out = Path(self._output).expanduser().resolve()
        try:
            write_reports(self._present(), self._analysis, self._errors, out)
        except OSError as exc:
            return _error("Impossible d'écrire les rapports : {reason}", reason=tr(describe(exc)))
        return {"output": str(out)}

    def reveal(self, path):
        target = Path(path)
        if not target.exists():
            target = target.parent
        if not target.is_dir() and not target.is_file():
            return _error("Ce fichier n'est plus là. Relancez l'analyse.")
        try:
            if target.is_dir():
                open_in_system(target)
            else:
                reveal(target)
        except OSError as exc:
            return _error("Impossible d'ouvrir le dossier : {reason}", reason=tr(describe(exc)))
        return {"ok": True}


# ---------- Page et fenêtre ----------
def load_page(own_titlebar=False) -> str:
    """Assemble registre.html, son CSS, son JS et ses polices en une seule page autonome.

    Une page d'un bloc évite tout serveur local. Le script porte un jeton à usage unique
    (CSP) : un nom de fichier piégé qui parviendrait à injecter du HTML n'exécuterait rien.
    """
    def read(name):
        return (WEBUI / name).read_text(encoding="utf-8")

    def font(match):
        data = base64.b64encode((WEBUI / match.group(1)).read_bytes()).decode("ascii")
        return f"url(data:font/woff2;base64,{data})"

    def script(value):  # « < » écrit autrement : aucun texte ne peut refermer la balise <script>
        return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")

    css = re.sub(r"url\((fonts/[\w.-]+)\)", font, read("registre.css"))
    page = read("registre.html").replace('lang="fr"', f'lang="{i18n.language()}"', 1)
    if not sys.platform.startswith("win"):
        page = page.replace("Ranger dans vos dossiers Windows", mark("Ranger dans vos dossiers personnels"))
    code = (read("registre.js")
            .replace("/*LANGUAGES*/{}", script({k: name for k, (name, _) in i18n.LANGUAGES.items()}))
            .replace("/*CATALOGS*/{}", script({k: i18n.catalog(k) for k in i18n.LANGUAGES})))
    if own_titlebar:
        page = page.replace('data-state="empty"', 'data-state="empty" data-titlebar', 1)
    return (page.replace("/*CSS*/", css)
            .replace("/*SCENE*/", read("scene.js")).replace("/*JS*/", code)
            .replace("{{nonce}}", secrets.token_urlsafe(16)))


def launch_web(folder=None, output=None, calculate_hash=None, autoscan=False):
    """Ouvre SHADOWSCAN dans sa fenêtre. Renvoie un code de sortie.

    Les arguments absents reprennent les réglages de la dernière fois.
    """
    linux = sys.platform.startswith("linux")
    try:
        import webview
        from webview.errors import WebViewException
    except ImportError:
        print(tr("pywebview n'est pas installé. Installez-le avec :"),
              f'    {sys.executable} -m pip install "pywebview{"[qt]" if linux else ""}"',
              tr("L'ancienne interface reste disponible avec --gui."), sep="\n")
        return 1
    if linux:
        problem = _linux_problem()
        if problem:
            print(problem)
            return 1
    saved = load_settings()
    folder = folder or saved.get("folder")
    if not folder or not Path(folder).expanduser().is_dir():
        folder = default_folder()
    url = saved.get("url")
    api = RegistreApi(folder, output or saved.get("output") or data_dir() / "reports",
                      calculate_hash=saved.get("hash", True) if calculate_hash is None else calculate_hash,
                      recursive=saved.get("recursive", False),
                      url=url if url and organizer.is_local_url(url) else None,
                      model=saved.get("model", ""), source=saved.get("source", "rules"), autoscan=autoscan,
                      libraries=saved.get("libraries", False), mine=saved.get("mine", ()))
    prefs = load_prefs()
    theme = prefs["theme"] if prefs["theme"] != "auto" else detect_system()["theme"]
    # Sous Linux, pywebview essaierait GTK d'abord ; c'est Qt que requirements-gui.txt installe et que nous testons.
    qt = linux and any(importlib.util.find_spec(name) for name in ("PyQt6", "PySide6"))
    own_bar = qt or titlebar.SUPPORTED
    display = blank_window.prepare(saved.get("display", 0)) if qt else 0
    blank = False

    def on_blank():
        nonlocal blank
        blank = True
        window.native.close()

    window = webview.create_window("SHADOWSCAN", html=load_page(own_bar), js_api=api, width=1280, height=820,
                                   min_size=(900, 600),
                                   background_color=titlebar_qt.FLOORS["light" if theme == "light" else "dark"],
                                   frameless=qt, easy_drag=False)
    api._window = window
    if own_bar:
        api._bar = titlebar_qt if qt else titlebar

        def before_show():
            api._handle = api._bar.install(window)
            if qt:
                blank_window.watch(window, on_blank)

        window.events.before_show += before_show
    icon = WEBUI.parent.parent / "assets" / "shadowscan.ico"
    try:
        webview.start(gui="qt" if qt else None, icon=str(icon) if icon.is_file() else None)
    except WebViewException as exc:
        if not linux:  # shadowscan_app.py consigne l'erreur, puis ouvre l'ancienne interface
            raise
        print(tr("La fenêtre n'a pas pu s'ouvrir : {reason}", reason=exc))
        return 1
    if blank and display + 1 < len(blank_window.STEPS):
        save_settings(display=display + 1)
        blank_window.relaunch()
    elif blank:
        save_settings(display=0)
        print(tr("La fenêtre reste vide avec ce pilote graphique."),
              tr("L'ancienne interface reste disponible avec --gui."), sep="\n")
        return 1
    return 0


def _linux_problem() -> str:
    """Ce qui empêcherait la fenêtre de s'ouvrir, avec le remède. Vide si tout va bien."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return tr("Aucun écran ici. Sans --web, SHADOWSCAN écrit seulement les rapports.")
    missing = system.missing_libraries()
    if not missing:
        return ""
    command = system.linux_install_command(missing)
    lines = [tr("Il manque des bibliothèques du système : {names}", names=", ".join(missing))]
    return "\n".join([*lines, tr("Installez-les avec :"), f"    {command}"] if command else lines)
