"""Tests du pont « le registre » (src/webapi.py), sans fenêtre pywebview."""
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from src import i18n, organizer, system, webapi
from src.webapi import RegistreApi


class RegistreApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Isolement : jamais les réglages, ni surtout les journaux d'annulation, de la personne qui teste.
        prefs = str(Path(self.tmp.name) / "prefs")
        for patcher in (mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": prefs, "APPDATA": prefs}),
                        mock.patch.object(webapi, "journal_dirs", lambda out: [Path(out) / "journals"]),
                        mock.patch.object(webapi, "known_folders", self.fake_folders),
                        mock.patch.object(organizer, "is_protected_root", lambda _root: None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.root = Path(self.tmp.name) / "dossier"
        self.root.mkdir()
        self.out = Path(self.tmp.name) / "rapports"
        (self.root / "cours_reseaux.pdf").write_bytes(b"a" * 2048)
        (self.root / "cours_reseaux (copie).pdf").write_bytes(b"a" * 2048)
        (self.root / "photo.jpg").write_bytes(b"b" * 1024)
        (self.root / "facture.pdf.exe").write_bytes(b"c" * 512)
        sub = self.root / "vieux"
        sub.mkdir()
        (sub / "archive.zip").write_bytes(b"d" * 4096)
        self.api = RegistreApi(str(self.root), str(self.out))

    def fake_folders(self, labels=("Documents",)):
        """Jamais les vrais dossiers Images, Vidéos… de la personne qui lance les tests."""
        folders = [{"label": label, "path": str(Path(self.tmp.name) / "perso" / label)} for label in labels]
        for folder in folders:
            Path(folder["path"]).mkdir(parents=True, exist_ok=True)
        return folders

    def test_personal_folders_as_destination(self):
        self.assertIn("error", self.api.plan())
        self.api.set_settings(libraries=True)
        payload = self.api._scan_sync(self.root)
        self.assertEqual(set(payload["libraries"]), {":Documents", ":Images", ":Vidéos", ":Musique"})
        self.assertTrue({":Images", ":Documents"} <= set(payload["folders"]))
        plan = self.api._plan_sync("rules")["plan"]
        self.assertEqual({Path(p).name: m["dest"] for p, m in plan.items()},
                         {"photo.jpg": ":Images", "cours_reseaux.pdf": ":Documents/Cours",
                          "cours_reseaux (copie).pdf": ":Documents/Cours", "facture.pdf.exe": ""})
        ids = {f["name"]: f["id"] for f in payload["files"]}
        result = self.api._apply_sync([{"id": ids["photo.jpg"], "dest": ":Images"}])
        # La page range les lignes par dossier : elle doit savoir que le fichier est chez l'utilisateur.
        self.assertEqual(result["changed"][0]["dir"], ":Images")
        self.assertTrue((Path(self.tmp.name) / "perso" / "Images" / "photo.jpg").is_file())
        self.assertEqual(self.api.undo()["restored"], 1)
        self.assertTrue((self.root / "photo.jpg").is_file())

    def test_models_report_size_and_memory(self):
        with mock.patch.object(organizer, "loaded_models", return_value=["b"]), \
                mock.patch.object(organizer, "installed_models",
                                  return_value=[{"name": "a", "size": 5}, {"name": "b", "size": 7}]):
            reply = self.api.models()
        self.assertEqual([m["loaded"] for m in reply["models"]], [False, True])
        self.assertGreater(reply["memory"], 0)

    def test_scan_payload(self):
        payload = self.api._scan_sync(self.root)
        self.assertEqual(payload["root"], str(self.root.resolve()))
        names = {f["name"]: f for f in payload["files"]}
        self.assertEqual(len(names), 5)
        # doublons : même lettre, hash court présent
        self.assertTrue(names["cours_reseaux.pdf"]["dup"])
        self.assertEqual(names["cours_reseaux.pdf"]["dup"],
                         names["cours_reseaux (copie).pdf"]["dup"])
        self.assertIn(names["cours_reseaux.pdf"]["dup"], payload["hashes"])
        # suspect détecté, sous-dossier relatif correct
        self.assertTrue(names["facture.pdf.exe"]["bad"])
        self.assertEqual(names["archive.zip"]["dir"], "vieux")
        self.assertEqual(names["photo.jpg"]["cat"], "Images")

    def test_plan_rules_suspect_never_proposed(self):
        self.api._scan_sync(self.root)
        payload = self.api._plan_sync("rules")
        plan = payload["plan"]
        by_name = {Path(p).name: m for p, m in plan.items()}
        self.assertEqual(by_name["photo.jpg"]["dest"], "Images")
        self.assertEqual(by_name["photo.jpg"]["src"], "règle")
        # le nom trompeur n'a pas de destination proposée
        self.assertEqual(by_name["facture.pdf.exe"]["dest"], "")
        # non récursif : le fichier en sous-dossier n'est pas au plan
        self.assertNotIn("archive.zip", by_name)

    def test_plan_recursive(self):
        self.api._scan_sync(self.root)
        self.api.set_settings(recursive=True)
        payload = self.api._plan_sync("rules")
        by_name = {Path(p).name: m for p, m in payload["plan"].items()}
        self.assertIn("archive.zip", by_name)

    def test_apply_and_undo_roundtrip(self):
        self.api._scan_sync(self.root)
        plan = self.api._plan_sync("rules")["plan"]
        moves = [{"path": p, "dest": m["dest"]} for p, m in plan.items() if m["dest"]]
        result = self.api._apply_sync(moves)
        self.assertEqual(len(result["moved"]), len(moves))
        self.assertEqual(result["skipped"], [])
        self.assertTrue((self.root / "Images" / "photo.jpg").is_file())
        self.assertFalse((self.root / "photo.jpg").exists())
        # le suspect n'a pas bougé
        self.assertTrue((self.root / "facture.pdf.exe").is_file())
        undo = self.api.undo()
        self.assertEqual(undo["restored"], len(moves))
        self.assertTrue((self.root / "photo.jpg").is_file())

    def test_export_and_journal(self):
        self.assertIn("error", self.api.export_reports())
        self.api._scan_sync(self.root)
        result = self.api.export_reports()
        self.assertTrue((Path(result["output"]) / "inventory.csv").is_file())
        self.assertEqual(self.api.history(), {"entries": []})

    def test_plan_llm_guards(self):
        self.api._scan_sync(self.root)
        self.assertIn("error", self.api.plan("llm", model=""))
        self.api._url = "http://192.168.1.50:11434"
        self.assertIn("error", self.api.plan("llm", model="lfm3:1.7b"))

    def test_busy_released_before_emit(self):
        # La page enchaîne scan -> plan dès __scanDone : _busy doit déjà
        # être libéré quand l'émission part, sinon le plan est refusé.
        seen = {}
        done = threading.Event()

        def emit(fn, _payload):
            if fn == "__scanDone":
                seen.update(fn=fn, busy=self.api._busy)
                done.set()

        self.api._emit = emit
        self.assertEqual(self.api.scan(str(self.root)), {"started": True})
        self.assertTrue(done.wait(10))
        self.assertEqual(seen["fn"], "__scanDone")
        self.assertFalse(seen["busy"])

    def test_language_changes_without_a_new_scan(self):
        self.addCleanup(i18n.set_language, "fr")
        payload = self.api._scan_sync(self.root)
        bad = next(f for f in payload["files"] if f["bad"])
        self.assertIn(bad["why"], i18n.catalog("en"))  # la page traduit ce qui reste affiché
        self.assertEqual(self.api.set_prefs(language="en")["lang"], "en")
        self.assertEqual((self.api.initial()["lang"], webapi.load_prefs()["language"]), ("en", "en"))
        folders = {Path(p).name: m["dest"] for p, m in self.api._plan_sync("rules")["plan"].items()}
        self.assertEqual((folders["photo.jpg"], folders["cours_reseaux.pdf"]), ("Pictures", "School"))
        self.assertEqual(self.api.set_settings(url="http://exemple.com")["error"][:18], "The Ollama address")

    def fake_bin(self, path):
        """Une Corbeille de test : jamais celle de la personne qui lance les tests."""
        bin_dir = Path(self.tmp.name) / "corbeille"
        bin_dir.mkdir(exist_ok=True)
        Path(path).rename(bin_dir / Path(path).name)

    def test_only_true_copies_go_to_the_bin(self):
        payload = self.api._scan_sync(self.root)
        ids = {f["name"]: f["id"] for f in payload["files"]}
        kept, copy = ids["cours_reseaux.pdf"], ids["cours_reseaux (copie).pdf"]
        with mock.patch.object(webapi.trash, "send_to_trash", side_effect=self.fake_bin) as sent:
            for pair in ({"id": ids["photo.jpg"], "keep": kept}, {"id": kept, "keep": kept},
                         {"id": 99, "keep": kept}, {"id": copy, "keep": -1}, {"id": copy}, {"id": "0", "keep": kept}):
                self.assertEqual(self.api._trash_sync([pair])["removed"], [], pair)
            # Les deux exemplaires dans le même lot : aucun ne part.
            both = self.api._trash_sync([{"id": copy, "keep": kept}, {"id": kept, "keep": copy}])
            self.assertEqual((both["removed"], len(both["skipped"])), ([], 2))
            sent.assert_not_called()
            result = self.api._trash_sync([{"id": copy, "keep": kept}])
        self.assertEqual((result["removed"], result["size"], result["skipped"]), ([copy], 2048, []))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["cours_reseaux.pdf", "facture.pdf.exe", "photo.jpg", "vieux"])
        # Le numéro des autres fichiers n'a pas bougé, et le rapport ne cite plus la copie.
        moved = self.api._apply_sync([{"id": ids["photo.jpg"], "dest": "Images"}])
        self.assertTrue(moved["changed"][0]["path"].endswith("photo.jpg"))
        self.api.export_reports()
        self.assertNotIn("(copie)", (self.out / "inventory.csv").read_text(encoding="utf-8-sig"))
        self.assertEqual(json.loads((self.out / "summary.json").read_text(encoding="utf-8"))["files_scanned"], 4)

    def test_a_copy_in_a_project_stays(self):
        project = self.root / "appli"
        project.mkdir()
        (project / "package.json").write_text("{}", encoding="utf-8")
        (project / "logo.pdf").write_bytes(b"a" * 2048)
        payload = self.api._scan_sync(self.root)
        ids = {f["name"]: f["id"] for f in payload["files"]}
        with mock.patch.object(webapi.trash, "send_to_trash") as sent:
            result = self.api._trash_sync([{"id": ids["logo.pdf"], "keep": ids["cours_reseaux.pdf"]}])
        self.assertEqual((result["removed"], result["skipped"][0]["reason"]), ([], "laissé en place (projet)"))
        sent.assert_not_called()

    def test_prefs_roundtrip_and_system_shape(self):
        self.assertEqual(webapi.load_prefs(), {"theme": "auto", "system_accent": False, "language": "auto"})
        self.api.set_prefs(theme="dark", system_accent=True)
        self.assertEqual(webapi.load_prefs(), {"theme": "dark", "system_accent": True, "language": "auto"})
        # valeur invalide ignorée
        self.api.set_prefs(theme="nimporte", language="klingon")
        self.assertEqual(webapi.load_prefs(), {"theme": "dark", "system_accent": True, "language": "auto"})
        system = webapi.detect_system()
        self.assertEqual(set(system), {"theme", "accent", "desk"})
        self.assertIn(system["theme"], (None, "light", "dark"))

    def test_initial_and_settings(self):
        init = self.api.initial()
        self.assertEqual(init["folder"], str(self.root))
        changed = self.api.set_settings(url="http://localhost:9999", recursive=True)
        self.assertEqual(changed["url"], "http://localhost:9999")
        self.assertTrue(changed["recursive"])
        # retrouvés à la prochaine ouverture, sans effacer le thème
        self.api.set_prefs(theme="light")
        self.assertEqual(system.load_settings()["url"], "http://localhost:9999")
        self.assertEqual(webapi.load_prefs()["theme"], "light")

    def test_the_creature_stays_once_found(self):
        self.assertFalse(self.api.initial()["cat"])
        self.api.adopt()
        self.api.set_settings(recursive=True)  # enregistrer les réglages ne la fait pas repartir
        self.assertTrue(RegistreApi(str(self.root), str(self.out)).initial()["cat"])

    def test_remote_ollama_url_is_refused_in_settings(self):
        self.assertIn("error", self.api.set_settings(url="http://127.exemple.com:11434"))
        self.assertEqual(self.api.initial()["url"], organizer.DEFAULT_URL)

    def test_state_is_not_reachable_from_the_page(self):
        # pywebview expose récursivement les attributs publics : un Path public offrirait unlink() au JS.
        self.api._scan_sync(self.root)
        self.assertEqual([name for name in vars(self.api) if not name.startswith("_")], [])

    def test_apply_ignores_paths_that_were_not_scanned(self):
        self.api._scan_sync(self.root)
        stranger = Path(self.tmp.name) / "ailleurs.txt"
        stranger.write_text("x", encoding="utf-8")
        result = self.api._apply_sync([{"path": str(stranger), "dest": "Documents"}, {"id": 999, "dest": "X"},
                                       {"id": -1, "dest": "X"}])
        self.assertEqual(result["moved"], [])
        self.assertTrue(stranger.is_file())

    def test_reports_follow_moved_files(self):
        payload = self.api._scan_sync(self.root)
        photo = next(f for f in payload["files"] if f["name"] == "photo.jpg")
        changed = self.api._apply_sync([{"id": photo["id"], "dest": "Images"}])["changed"]
        self.assertEqual(changed[0]["dir"], "Images")
        out = Path(self.api.export_reports()["output"])
        self.assertIn(str(Path("Images") / "photo.jpg"), (out / "inventory.csv").read_text(encoding="utf-8-sig"))

    def test_history_restores_any_past_run_but_only_known_journals(self):
        payload = self.api._scan_sync(self.root)
        ids = {f["name"]: f["id"] for f in payload["files"]}
        self.api._apply_sync([{"id": ids["photo.jpg"], "dest": "Images"}])
        self.api._apply_sync([{"id": ids["cours_reseaux.pdf"], "dest": "Cours"}])
        newest, oldest = self.api.history()["entries"]
        self.assertEqual((newest["moved"], newest["restorable"], newest["undone"]), (1, 1, False))
        self.assertEqual(self.api.undo(oldest["file"])["restored"], 1)
        self.assertTrue((self.root / "photo.jpg").is_file())
        self.assertTrue((self.root / "Cours" / "cours_reseaux.pdf").is_file())
        forged = Path(self.tmp.name) / "move_journal_faux.json"
        forged.write_text(json.dumps({"moves": []}), encoding="utf-8")
        self.assertIn("error", self.api.undo(str(forged)))

    def test_rows_are_served_in_chunks(self):
        self.api._scan_sync(self.root)
        self.assertEqual(len(self.api.rows(0, 2)), 2)
        self.assertEqual([r["id"] for r in self.api.rows(3)], [3, 4])
        self.assertEqual(self.api.rows(99), [])

    def test_only_one_task_at_a_time(self):
        self.assertTrue(self.api._acquire())
        self.assertIn("error", self.api.scan(str(self.root)))


class LinuxLaunchTest(unittest.TestCase):
    """Sans ses bibliothèques, Qt interrompt le programme : il faut les vérifier avant et dire quoi installer."""

    def problem(self, display="", missing=(), tool="apt"):
        with mock.patch.dict(os.environ, {"DISPLAY": display, "WAYLAND_DISPLAY": ""}), \
                mock.patch.object(system, "missing_libraries", return_value=list(missing)), \
                mock.patch.object(system.shutil, "which", lambda name: name if name == tool else None):
            return webapi._linux_problem()

    def test_says_what_to_install(self):
        self.assertEqual(self.problem(":0"), "")
        self.assertIn("Aucun écran", self.problem())
        absent = ["libnss3.so", "libGL.so.1", "libEGL.so.1"]
        self.assertTrue(self.problem(":0", absent).endswith("sudo apt install libnss3 libgl1 libegl1"))
        self.assertTrue(self.problem(":0", absent, "dnf").endswith("sudo dnf install nss libglvnd-glx libglvnd-egl"))
        self.assertTrue(self.problem(":0", absent, "pacman").endswith("sudo pacman -S --needed nss libglvnd"))
        self.assertEqual(self.problem(":0", ["libnss3.so"], "inconnu").count("\n"), 0)

    def test_x11_libraries_are_not_required_on_wayland(self):
        with mock.patch("ctypes.CDLL", side_effect=OSError), mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "w"}):
            self.assertNotIn("libxcb-cursor.so.0", system.missing_libraries())

    def test_reports_go_to_the_real_documents_folder(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(system, "_IS_WINDOWS", False), \
                mock.patch.object(system.Path, "home", return_value=Path(tmp)), \
                mock.patch.object(system, "_xdg_dirs", return_value={"XDG_DOCUMENTS_DIR": f"{tmp}/Dokumente"}):
            self.assertEqual(system.data_dir(), Path(tmp) / "Documents" / "SHADOWSCAN")  # réglé, mais absent
            (Path(tmp) / "Dokumente").mkdir()
            self.assertEqual(system.data_dir(), Path(tmp) / "Dokumente" / "SHADOWSCAN")

    def test_reveal_falls_back_to_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(system, "_IS_WINDOWS", False), \
                mock.patch.object(system.sys, "platform", "linux"), \
                mock.patch.object(system, "open_in_system") as opened, \
                mock.patch.object(system.subprocess, "run") as run:
            file = Path(tmp) / "l'été.txt"
            file.write_text("x")
            run.return_value.returncode = 0
            system.reveal(file)
            opened.assert_not_called()
            self.assertIn("%27", next(a for a in run.call_args.args[0] if a.startswith("['file:")))
            run.return_value.returncode = 1
            system.reveal(file)
            opened.assert_called_once_with(file.parent)


class PageTest(unittest.TestCase):
    def setUp(self):
        self.page = webapi.load_page()

    def test_page_is_self_contained_and_locked_down(self):
        self.assertNotIn("/*CSS*/", self.page)
        self.assertNotIn("/*JS*/", self.page)
        self.assertNotIn("/*SCENE*/", self.page)
        self.assertNotIn("{{nonce}}", self.page)
        self.assertNotIn("url(fonts/", self.page)
        self.assertNotRegex(self.page, r"(?:src|href)\s*=\s*[\"']?https?:")
        self.assertRegex(self.page, r"script-src 'nonce-[\w-]{20,}'")
        self.assertNotRegex(self.page.split("<script")[0], r"\son\w+=")  # aucun gestionnaire en ligne
        self.assertNotEqual(self.page, webapi.load_page())  # jeton différent à chaque lancement
        self.assertLess(len(self.page), 1_500_000)  # WebView2 refuse une page de plus de 2 Mo

    def test_every_python_method_called_by_the_page_exists(self):
        called = set(re.findall(r"api\(\)\??\.(\w+)\(", self.page))
        self.assertGreater(len(called), 10)
        self.assertEqual({name for name in called if not callable(getattr(RegistreApi, name, None))}, set())

    def test_every_python_callback_exists_in_the_page(self):
        source = Path(webapi.__file__).read_text(encoding="utf-8")
        for name in set(re.findall(r'"(__\w+(?:Progress|Done))"', source)):
            self.assertIn(f"window.{name}=", self.page)

    def test_every_element_used_by_the_script_exists(self):
        html = (webapi.WEBUI / "registre.html").read_text(encoding="utf-8")
        script = (webapi.WEBUI / "registre.js").read_text(encoding="utf-8")
        ids = set(re.findall(r"""id="([\w-]+)"|pick\('([\w-]+)'""", html + script))
        ids = {name for pair in ids for name in pair if name}
        self.assertEqual(set(re.findall(r"\$\('#([\w-]+)'\)", script)) - ids, set())

    def test_script_does_not_overwrite_the_browser_bridge(self):
        # Une fonction globale nommée « chrome » remplace window.chrome : WebView2 ne peut plus parler à Python.
        script = "\n".join((webapi.WEBUI / f).read_text(encoding="utf-8") for f in ("scene.js", "registre.js"))
        names = set(re.findall(r"^(?:async )?function (\w+)|^(?:const|let|var) (\w+)", script, re.M))
        names = {name for pair in names for name in pair if name}
        self.assertLessEqual({"scene", "startScan"}, names)
        self.assertEqual(names & {"chrome", "webkit", "pywebview", "external", "qt", "history", "name", "status",
                                  "top", "parent", "self", "event", "location", "document"}, set())


if __name__ == "__main__":
    unittest.main()
