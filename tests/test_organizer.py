# Python 3.10+ | SHADOWSCAN unit tests — rangement (organizer)
import errno
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from src import organizer
from src.organizer import (
    ai_assign,
    apply_moves,
    build_plan,
    is_local_url,
    is_protected_root,
    latest_journal,
    list_files,
    list_models,
    sanitize_folder,
    undo_journal,
    unique_path,
)


class LocalUrlTests(unittest.TestCase):
    def test_local_urls_accepted(self):
        for url in (
            "http://localhost:11434",
            "http://LOCALHOST:11434",
            "http://localhost.:11434",
            "http://127.0.0.1:11434",
            "http://127.0.0.2:11434",
            "http://[::1]:11434",
            "http://0.0.0.0:11434",
        ):
            with self.subTest(url=url):
                self.assertTrue(is_local_url(url))

    def test_remote_urls_rejected(self):
        for url in (
            "http://192.168.1.10:11434",
            "http://10.0.0.5:11434",
            "http://ollama.example.com:11434",
            "http://example.com",
            "http://127.exemple.com:11434",
            "http://127.0.0.1.exemple.com:11434",
            "http://localhost.exemple.com",
            "http://localhost@exemple.com",
            "file://localhost/C:/secret.json",
            "http://localhost:port",
            "not a url",
            "",
        ):
            with self.subTest(url=url):
                self.assertFalse(is_local_url(url))

    def test_remote_url_never_contacts_server(self):
        # La garde doit lever avant toute requête réseau.
        with self.assertRaises(ValueError):
            list_models("http://192.168.1.10:11434")
        with self.assertRaises(ValueError):
            ai_assign([{"path": "a.txt", "name": "a.txt", "size_bytes": 1}],
                      {"a.txt": "Documents"}, "llama3",
                      base_url="http://ollama.example.com:11434")


class AiAssignThinkingTests(unittest.TestCase):
    RECORDS = [{"path": "cours.pdf", "name": "cours.pdf", "size_bytes": 1024}]
    DEFAULTS = {"cours.pdf": "Documents"}

    def _run(self, show_reply):
        payloads = []

        def fake_http(url, payload, timeout):
            if url.endswith("/api/show"):
                if isinstance(show_reply, Exception):
                    raise show_reply
                return show_reply
            payloads.append(payload)
            return {"message": {"content": '{"moves":[{"id":0,"folder":"Cours"}]}'}}

        with mock.patch.object(organizer, "_http_json", fake_http):
            assigned, warnings = ai_assign(self.RECORDS, self.DEFAULTS, "modele-test")
        self.assertEqual(assigned, {"cours.pdf": "Cours"})
        self.assertEqual(warnings, [])
        return payloads[0]

    def test_thinking_model_gets_think_disabled(self):
        # Forme récente d'Ollama (LFM3) et forme "capabilities".
        for show in ({"thinking": {"values": [True, False], "default": True}},
                     {"capabilities": ["completion", "thinking"]}):
            with self.subTest(show=show):
                self.assertIs(self._run(show).get("think"), False)

    def test_plain_model_payload_unchanged(self):
        payload = self._run({"capabilities": ["completion"]})
        self.assertNotIn("think", payload)
        self.assertEqual(payload["options"]["num_predict"], 2048)

    def test_show_failure_falls_back_without_think(self):
        payload = self._run(OSError("connexion refusée"))
        self.assertNotIn("think", payload)


class SanitizeTests(unittest.TestCase):
    def test_traversal_is_neutralized(self):
        self.assertEqual(sanitize_folder("../../Windows/System32"), "Windows/System32")
        self.assertEqual(sanitize_folder("C:\\Windows"), "C/Windows")
        self.assertIsNone(sanitize_folder(".."))
        self.assertIsNone(sanitize_folder(""))
        self.assertIsNone(sanitize_folder("   "))

    def test_reserved_names_and_length(self):
        self.assertEqual(sanitize_folder("CON"), "CON_")
        self.assertEqual(sanitize_folder("Photos/Voyage/Été/Plage"), "Photos/Voyage")
        self.assertEqual(len(sanitize_folder("x" * 100).split("/")[0]), 40)


# Un chemin absolu sur chaque système : « C:/… » serait relatif sous Linux, donc dans le dépôt de ce projet.
HOMES = Path("C:/Users" if sys.platform.startswith("win") else "/home")


class ProtectedTests(unittest.TestCase):
    def test_protected_roots(self):
        self.assertIsNotNone(is_protected_root(Path("/")))
        self.assertIsNotNone(is_protected_root(Path("C:/Windows")))
        self.assertIsNotNone(is_protected_root(Path("C:/Program Files")))
        self.assertIsNone(is_protected_root(HOMES / "dupont/Documents"))

    @unittest.skipUnless(sys.platform.startswith("linux"), "chemins système Linux")
    def test_linux_system_roots(self):
        for path in ("/usr", "/usr/bin", "/etc", "/var/log", "/home", "/root"):
            self.assertIsNotNone(is_protected_root(Path(path)), path)
        for path in ("/home/dupont", "/home/dupont/Documents", "/home/dupont/dev"):
            self.assertIsNone(is_protected_root(Path(path)), path)

    def test_appdata_skipped_in_recursive_listing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "AppData" / "Local").mkdir(parents=True)
            (root / "AppData" / "Local" / "cache.bin").write_bytes(b"x")
            (root / "a.txt").write_text("a", encoding="utf-8")
            names = [r["name"] for r in list_files(root, recursive=True)]
            self.assertEqual(names, ["a.txt"])


class UniquePathTests(unittest.TestCase):
    def test_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "photo.jpg").write_text("original", encoding="utf-8")
            first = unique_path(folder, "photo.jpg")
            self.assertEqual(first.name, "photo (1).jpg")
            first.write_text("copie", encoding="utf-8")
            self.assertEqual(unique_path(folder, "photo.jpg").name, "photo (2).jpg")


class PlanTests(unittest.TestCase):
    def test_suspect_goes_to_verification_without_ai(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            recs = [
                {"path": str(root / "facture.pdf.exe"), "name": "facture.pdf.exe",
                 "extension": ".exe", "size_bytes": 10, "category": "Executables"},
                {"path": str(root / "cours.pdf"), "name": "cours.pdf",
                 "extension": ".pdf", "size_bytes": 10, "category": "Documents"},
            ]
            moves, _warnings = build_plan(root, recs, use_ai=False)
            by_name = {m["name"]: m for m in moves}
            self.assertEqual(by_name["facture.pdf.exe"]["folder"], "À vérifier")
            self.assertEqual(by_name["facture.pdf.exe"]["source"], "Règle")
            self.assertEqual(by_name["cours.pdf"]["folder"], "Cours")


class ApplyTests(unittest.TestCase):
    def _setup(self, directory):
        root = Path(directory) / "dossier"
        root.mkdir()
        (root / "a.txt").write_text("a", encoding="utf-8")
        (root / "b.txt").write_text("b", encoding="utf-8")
        journals = Path(directory) / "journals"
        moves = [
            {"src": str(root / "a.txt"), "name": "a.txt", "size": 1,
             "folder": "Documents", "source": "Règle", "checked": True},
            {"src": str(root / "b.txt"), "name": "b.txt", "size": 1,
             "folder": "Documents", "source": "Règle", "checked": True},
        ]
        return root, journals, moves

    def test_apply_moves_and_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            root, journals, moves = self._setup(directory)
            result = apply_moves(root, moves, journals)
            self.assertEqual(result["moved"], 2)
            self.assertEqual(result["skipped"], [])
            self.assertTrue((root / "Documents" / "a.txt").is_file())
            self.assertTrue((root / "Documents" / "b.txt").is_file())
            journal = json.loads(Path(result["journal"]).read_text(encoding="utf-8"))
            self.assertEqual(len(journal["moves"]), 2)
            self.assertFalse(journal["undone"])
            restored = undo_journal(Path(result["journal"]))
            self.assertEqual(restored["restored"], 2)
            self.assertEqual(restored["failed"], [])
            self.assertTrue((root / "a.txt").is_file())
            self.assertFalse((root / "Documents").exists())

    def test_journal_names_are_unique(self):
        with tempfile.TemporaryDirectory() as directory:
            root, journals, moves = self._setup(directory)
            first = apply_moves(root, moves, journals)
            second = apply_moves(root, [], journals)
            self.assertNotEqual(first["journal"], second["journal"])

    def test_journal_survives_interruption(self):
        # Le journal doit contenir le déplacement déjà fait même si le
        # rangement est interrompu juste après (crash simulé par stop_event).
        with tempfile.TemporaryDirectory() as directory:
            root, journals, moves = self._setup(directory)
            stop = threading.Event()

            def progress(done, _total):
                if done >= 1:
                    stop.set()

            result = apply_moves(root, moves, journals, stop_event=stop, progress=progress)
            self.assertEqual(result["moved"], 1)
            journal = json.loads(Path(result["journal"]).read_text(encoding="utf-8"))
            self.assertEqual(len(journal["moves"]), 1)
            self.assertEqual(journal["moves"][0]["to"],
                             str(root.resolve() / "Documents" / "a.txt"))

    def test_source_outside_root_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root, journals, _moves = self._setup(directory)
            outside = Path(directory) / "ailleurs.txt"
            outside.write_text("secret", encoding="utf-8")
            moves = [{"src": str(outside), "name": "ailleurs.txt", "size": 6,
                      "folder": "Documents", "source": "Règle", "checked": True}]
            result = apply_moves(root, moves, journals)
            self.assertEqual(result["moved"], 0)
            self.assertEqual(len(result["skipped"]), 1)
            self.assertTrue(outside.is_file())
            self.assertFalse((root / "Documents" / "ailleurs.txt").exists())

    def test_undo_fails_gracefully_when_origin_is_occupied(self):
        with tempfile.TemporaryDirectory() as directory:
            root, journals, moves = self._setup(directory)
            result = apply_moves(root, moves, journals)
            (root / "a.txt").write_text("nouveau fichier", encoding="utf-8")
            restored = undo_journal(Path(result["journal"]))
            self.assertEqual(restored["restored"], 1)  # b.txt seulement
            self.assertEqual(len(restored["failed"]), 1)
            self.assertTrue((root / "Documents" / "a.txt").is_file())

    def test_latest_journal_ignores_undone_ones(self):
        with tempfile.TemporaryDirectory() as directory:
            root, journals, moves = self._setup(directory)
            result = apply_moves(root, moves, journals)
            undo_journal(Path(result["journal"]))
            self.assertIsNone(latest_journal(journals))


class FakeOllama(http.server.BaseHTTPRequestHandler):
    """Vrai serveur HTTP local : les gardes réseau sont testées sans simulacre."""

    models: list = []
    show: dict = {}
    delay = 0.0
    received: list = []

    def _reply(self, data, status=200, headers=()):
        body = json.dumps(data).encode()
        self.send_response(status)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._reply({"models": self.models})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.received.append((self.path, payload))
        if self.path == "/api/show":
            return self._reply(self.show)
        if self.path == "/redirige":
            return self._reply({}, 302, [("Location", "http://exemple.com/vol")])
        if self.delay:
            time.sleep(self.delay)
            return None  # le client est parti entre-temps
        keys = payload["format"]["required"]
        return self._reply({"message": {"content": json.dumps(dict.fromkeys(keys, "Cours/Réseaux"))}})

    def log_message(self, *_args):
        pass


class OllamaServerTests(unittest.TestCase):
    RECORDS = [{"path": f"{i}.pdf", "name": f"tp{i}.pdf", "size_bytes": 1} for i in range(12)]
    DEFAULTS = {f"{i}.pdf": "Documents" for i in range(12)}

    def setUp(self):
        self.handler = type("Handler", (FakeOllama,), {"received": []})
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self.handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://localhost:{server.server_port}"

    def test_every_file_gets_an_answer_in_batches(self):
        progress = []
        assigned, warnings = ai_assign(self.RECORDS, self.DEFAULTS, "m", self.url,
                                       progress=lambda done, total: progress.append((done, total)))
        self.assertEqual(warnings, [])
        self.assertEqual(set(assigned.values()), {"Cours/Réseaux"})
        self.assertEqual(len(assigned), 12)
        self.assertEqual(progress, [(10, 24), (12, 24), (22, 24), (24, 24)])  # chaque nom est soumis deux fois
        chats = [p for path, p in self.handler.received if path == "/api/chat"]
        self.assertEqual(chats[0]["format"]["required"][3], "3 tp3.pdf")
        self.assertEqual([len(c["format"]["required"]) for c in chats], [10, 2, 10, 2])
        self.assertEqual(chats[2]["format"]["required"][0], "0 tp11.pdf")  # à l'envers la deuxième fois

    def test_answers_that_change_are_dropped(self):
        replies = iter([{"0 a.pdf": "Santé", "1 b.pdf": "Cours", "2 c.pdf": "Autre"},
                        {"0 b.pdf": "Cours", "1 a.pdf": "Voyages"}])
        records = [{"path": n, "name": n, "size_bytes": 1} for n in ("a.pdf", "b.pdf", "c.pdf")]

        def fake_http(url, _payload, *_args, **_kwargs):
            return {} if url.endswith("/api/show") else {"message": {"content": json.dumps(next(replies))}}

        with mock.patch.object(organizer, "_http_json", fake_http):
            assigned, _ = ai_assign(records, dict.fromkeys(("a.pdf", "b.pdf", "c.pdf"), "Documents"), "m")
        self.assertEqual(assigned, {"b.pdf": "Cours"})

    def test_model_can_only_pick_from_known_folders(self):
        ai_assign(self.RECORDS[:1], self.DEFAULTS, "m", self.url,
                  existing=["École", "Projet Alpha", "Pictures", "Archives", "Doublons"])
        payload = next(p for path, p in self.handler.received if path == "/api/chat")
        choices = payload["format"]["properties"]["0 tp0.pdf"]["enum"]
        self.assertIn("École", choices)  # le dossier déjà là remplace « Cours »
        self.assertNotIn("Cours", choices)
        self.assertIn("Projet Alpha", choices)
        # Images, archives… : l'extension suffit, le modèle ne doit pas pouvoir y mettre un document.
        self.assertFalse({"Pictures", "Archives", "Doublons"} & set(choices))
        self.assertIn('"École"', payload["messages"][2]["content"])  # les exemples emploient les mêmes noms

    def test_cloud_models_are_hidden_and_refused(self):
        # Ils répondent sur localhost, mais Ollama transmet la demande à ollama.com.
        self.handler.models = [{"name": "local:1b"}, {"name": "gros:cloud"}, {"name": "gros:120b-cloud"},
                               {"name": "alias", "remote_host": "https://ollama.com:443", "remote_model": "gros"}]
        self.assertEqual(list_models(self.url), ["local:1b"])
        self.handler.show = {"remote_host": "https://ollama.com:443"}
        for model in ("alias", "gros:cloud"):
            with self.assertRaisesRegex(ValueError, "cloud"):
                ai_assign(self.RECORDS, self.DEFAULTS, model, self.url)
        self.assertEqual([path for path, _ in self.handler.received if path == "/api/chat"], [])

    def test_system_proxy_and_redirects_are_ignored(self):
        with mock.patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"}):
            self.assertEqual(list_models(self.url), [])
        with self.assertRaisesRegex(OSError, "302"):
            organizer._http_json(self.url + "/redirige", {}, 5)

    def test_localhost_answers_without_the_ipv6_delay(self):
        start = time.perf_counter()
        list_models(self.url)
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_stop_interrupts_a_running_generation(self):
        self.handler.delay = 3
        stop = threading.Event()
        threading.Timer(0.3, stop.set).start()
        start = time.perf_counter()
        assigned, warnings = ai_assign(self.RECORDS, self.DEFAULTS, "m", self.url, stop_event=stop)
        self.assertLess(time.perf_counter() - start, 2)
        self.assertEqual((assigned, warnings), ({}, []))


class TopicTests(unittest.TestCase):
    def test_obvious_words(self):
        for name, topic in {"TP3_routage.pdf": "Cours", "facture-2026.pdf": "Factures",
                            "Mode d'emploi TV.pdf": "Livres", "titre_de_sejour.pdf": "Administratif",
                            "releve_notes_S3.xlsx": "Cours", "releve_compte.pdf": None,
                            "bail_appartement.pdf": "Administratif", "Reçu_loyer.pdf": "Factures",
                            "facture dentiste.pdf": None, "topologie.pkt": None, "stop.pdf": None}.items():
            with self.subTest(name=name):
                self.assertEqual(organizer.sure_topic(name), topic)

    def test_names_that_say_nothing(self):
        for name in ("scan_0042.pdf", "document(3).pdf", "Sans titre 2.docx", "2026-12-01.pdf"):
            self.assertTrue(organizer.says_nothing(name), name)
        self.assertFalse(organizer.says_nothing("topologie_reseau.pkt"))

    def test_only_unclear_documents_reach_the_model(self):
        names = ["video.mp4", "photo de cours.jpg", "facture.pdf", "scan_12.pdf", "police.ttf", "script.py",
                 "topologie_reseau.pkt", "bilan annuel.xlsx"]
        records = [{"path": f"C:/x/{n}", "name": n, "extension": Path(n).suffix, "size_bytes": 1,
                    "category": organizer.classify_file(n)} for n in names]
        asked = []

        def fake(targets, *_args, **_kwargs):
            asked.extend(r["name"] for r in targets)
            return {}, []

        with mock.patch.object(organizer, "ai_assign", fake):
            moves, _ = build_plan(Path("C:/x"), records, use_ai=True, model="m")
        self.assertEqual(asked, ["topologie_reseau.pkt", "bilan annuel.xlsx"])
        folders = {m["name"]: m["folder"] for m in moves}
        self.assertEqual((folders["video.mp4"], folders["photo de cours.jpg"]), ("Vidéos", "Images"))


class LibraryTests(unittest.TestCase):
    """Ranger dans les dossiers personnels (Images, Vidéos…), hors du dossier analysé."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "Downloads"
        self.libraries = {"Images": self.base / "Pictures", "Vidéos": self.base / "Videos",
                          "Documents": self.base / "Documents"}
        for folder in (self.root, *self.libraries.values(), self.libraries["Documents"] / "École"):
            folder.mkdir()
        for name in ("plage.jpg", "film.mp4", "chanson.mp3", "TP3.pdf", "liste.txt", "jeu.zip", "photo.jpg.exe"):
            (self.root / name).write_text(name, encoding="utf-8")

    def plan(self):
        return build_plan(self.root, list_files(self.root), use_ai=False, libraries=self.libraries)[0]

    def test_plan_sends_each_type_home(self):
        self.assertEqual({m["name"]: m["folder"] for m in self.plan()}, {
            "plage.jpg": ":Images", "film.mp4": ":Vidéos", "TP3.pdf": ":Documents/École", "liste.txt": ":Documents",
            "chanson.mp3": "Musique",  # pas de dossier Musique ici : rangé sur place
            "jeu.zip": "Archives", "photo.jpg.exe": "À vérifier"})

    def test_move_and_undo(self):
        (self.libraries["Images"] / "plage.jpg").write_text("déjà là", encoding="utf-8")
        result = apply_moves(self.root, self.plan(), self.base / "journaux", libraries=self.libraries)
        self.assertEqual((result["moved"], result["skipped"]), (7, []))
        self.assertEqual((self.libraries["Images"] / "plage.jpg").read_text(encoding="utf-8"), "déjà là")
        self.assertTrue((self.libraries["Images"] / "plage (1).jpg").is_file())
        self.assertTrue((self.libraries["Documents"] / "École" / "TP3.pdf").is_file())
        self.assertEqual(undo_journal(Path(result["journal"]))["restored"], 7)
        self.assertEqual(len([p for p in self.root.iterdir() if p.is_file()]), 7)
        self.assertTrue(self.libraries["Vidéos"].is_dir())  # vide, mais pas créé par nous

    def test_outside_folders_need_explicit_permission(self):
        moves = [{"src": str(self.root / "plage.jpg"), "folder": folder, "checked": True}
                 for folder in (":Images", ":Musique", ":Images/../../ailleurs", ":", ":/x")]
        self.assertEqual(apply_moves(self.root, moves, self.base / "j")["moved"], 0)
        result = apply_moves(self.root, moves[1:], self.base / "j", libraries=self.libraries)
        for moved in result["moves"]:
            self.assertIn(self.libraries["Images"], Path(moved["to"]).parents)

    def test_the_folder_being_tidied_is_not_a_destination(self):
        with mock.patch.object(organizer, "is_protected_root", return_value=None):
            usable = organizer.usable_libraries
            self.assertEqual(set(usable(self.root, self.libraries)), {"Images", "Vidéos", "Documents"})
            self.assertEqual(set(usable(self.libraries["Images"], self.libraries)), {"Vidéos", "Documents"})
            self.assertEqual(set(usable(self.libraries["Documents"] / "École", self.libraries)), {"Images", "Vidéos"})


class SafetyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root, self.journals = self.base / "dossier", self.base / "journals"
        self.root.mkdir()

    def file(self, relative, text="x"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def move(self, *paths, folder="Documents", **kwargs):
        return apply_moves(self.root, [{"src": str(p), "folder": folder, "checked": True} for p in paths],
                           self.journals, **kwargs)

    @staticmethod
    def header_only():
        """La coupure empêche d'écrire le journal final : seul reste ce qui était déjà sur le disque."""
        real = organizer._write_journal

        def write(path, journal):
            if path.exists():
                raise SystemExit
            real(path, journal)

        return write

    def test_crash_right_after_a_move_is_still_undoable(self):
        a = self.file("a.txt", "contenu")
        real_move = organizer._move_exclusive

        def power_cut(src, dst):
            real_move(src, dst)
            raise SystemExit  # le fichier est déplacé, rien d'autre n'a eu le temps d'être écrit

        with mock.patch.object(organizer, "_move_exclusive", power_cut), \
                mock.patch.object(organizer, "_write_journal", self.header_only()), self.assertRaises(SystemExit):
            self.move(a)
        self.assertFalse(a.exists())
        journal = latest_journal(self.journals)
        self.assertEqual(undo_journal(journal)["restored"], 1)
        self.assertEqual(a.read_text(encoding="utf-8"), "contenu")
        self.assertFalse((self.root / "Documents").exists())
        self.assertIsNone(latest_journal(self.journals))

    def test_destination_appearing_at_the_last_moment_is_not_overwritten(self):
        a = self.file("a.txt", "nouveau")
        rival = self.root / "Documents" / "a.txt"
        real, calls = organizer._move_exclusive, []

        def race(src, dst):
            if not calls:
                rival.write_text("arrivé avant", encoding="utf-8")
            calls.append(dst)
            real(src, dst)

        with mock.patch.object(organizer, "_move_exclusive", race):
            result = self.move(a)
        self.assertEqual(rival.read_text(encoding="utf-8"), "arrivé avant")
        self.assertEqual((self.root / "Documents" / "a (1).txt").read_text(encoding="utf-8"), "nouveau")
        self.assertEqual(result["moved"], 1)

    def other_disk(self):
        """Fait croire que le premier renommage traverse deux disques ; les suivants sont réels."""
        real, calls = organizer._rename_exclusive, []

        def rename(src, dst):
            calls.append(src)
            if not str(src).endswith(organizer.PART_SUFFIX):
                raise OSError(errno.EXDEV, "autre disque")
            real(src, dst)

        return mock.patch.object(organizer, "_rename_exclusive", rename)

    def test_move_to_another_disk(self):
        a, dst = self.file("a.txt", "précieux"), self.root / "b.txt"
        with self.other_disk():
            with mock.patch.object(organizer.shutil, "copy2", side_effect=OSError(28, "disque plein")), \
                    self.assertRaises(OSError):
                organizer._move_exclusive(a, dst)
            self.assertEqual([p.name for p in self.root.iterdir()], ["a.txt"])  # ni copie tronquée, ni reste
            organizer._move_exclusive(a, dst)
        self.assertEqual((a.exists(), dst.read_text(encoding="utf-8")), (False, "précieux"))

    def test_move_to_another_disk_when_the_source_is_locked(self):
        a, dst = self.file("a.txt", "précieux"), self.root / "b.txt"
        real = os.unlink

        def locked(path, *args, **kwargs):
            if Path(path) == a:
                raise PermissionError(13, "fichier ouvert dans une autre application")
            real(path, *args, **kwargs)

        with self.other_disk(), mock.patch.object(organizer.os, "unlink", locked), self.assertRaises(OSError):
            organizer._move_exclusive(a, dst)
        self.assertEqual([p.name for p in self.root.iterdir()], ["a.txt"])

    def test_move_to_another_disk_accepts_read_only_files(self):
        a, dst = self.file("a.txt", "précieux"), self.root / "b.txt"
        a.chmod(0o444)
        with self.other_disk():
            organizer._move_exclusive(a, dst)
        self.assertEqual((a.exists(), dst.read_text(encoding="utf-8")), (False, "précieux"))
        dst.chmod(0o666)

    def test_online_only_file_is_not_downloaded_to_change_disk(self):
        a = self.file("a.txt")
        with self.other_disk(), mock.patch.object(organizer, "is_online_only", return_value=True), \
                self.assertRaisesRegex(OSError, "télécharger"):
            organizer._move_exclusive(a, self.root / "b.txt")
        self.assertTrue(a.is_file())

    def test_power_cut_during_a_copy_leaves_no_truncated_file(self):
        a = self.file("film.mp4", "x" * 1000)

        def cut(_src, part):
            Path(part).write_text("x" * 10, encoding="utf-8")
            raise SystemExit

        with self.other_disk(), mock.patch.object(organizer.shutil, "copy2", cut), \
                mock.patch.object(organizer, "_unlink"), \
                mock.patch.object(organizer, "_write_journal", self.header_only()), self.assertRaises(SystemExit):
            self.move(a, folder="Vidéos")
        names = {p.name for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(names, {"film.mp4", "film.mp4" + organizer.PART_SUFFIX})
        self.move()  # le rangement suivant fait le ménage
        self.assertEqual({p.name for p in self.root.rglob("*") if p.is_file()}, {"film.mp4"})
        self.assertEqual(a.stat().st_size, 1000)

    def test_power_cut_between_the_two_names_of_a_file(self):
        # Sous Linux, un déplacement crée le nouveau nom puis retire l'ancien.
        a = self.file("a.txt", "contenu")
        with mock.patch.object(organizer, "_move_exclusive", side_effect=lambda s, d: (os.link(s, d), sys.exit())), \
                mock.patch.object(organizer, "_write_journal", self.header_only()), self.assertRaises(SystemExit):
            self.move(a)
        journal = latest_journal(self.journals)
        self.assertEqual(undo_journal(journal)["restored"], 1)
        self.assertEqual([p.name for p in self.root.iterdir()], ["a.txt"])

    def test_a_folder_that_leads_elsewhere_does_not_break_the_plan(self):
        self.file("notes.txt")
        self.file("photo.jpg")
        real = organizer._resolve_folder

        def resolve(root, folder, libraries=None):
            if folder == "Documents":
                raise OSError("destination hors du dossier choisi")
            return real(root, folder, libraries)

        with mock.patch.object(organizer, "_resolve_folder", resolve):
            moves, warnings = build_plan(self.root, list_files(self.root), use_ai=False)
        self.assertEqual([m["name"] for m in moves], ["photo.jpg"])
        self.assertIn("Documents", warnings[0])

    def test_subfolder_of_a_project_is_not_checked(self):
        self.file("package.json", "{}")
        self.file("src/logo.png")
        with mock.patch.object(organizer.Path, "home", return_value=self.base / "compte"):
            moves, _ = build_plan(self.root / "src", list_files(self.root / "src"), use_ai=False)
        self.assertEqual([m["checked"] for m in moves], [False])

    def test_projects_are_never_touched(self):
        source = self.file("monapp/src/main.py")
        self.file("monapp/package.json", "{}")
        head = self.file("depot/.git/HEAD")
        readme = self.file("depot/LISEZMOI.md")
        loose = self.file("cours/tp.pdf")
        self.assertEqual([r["name"] for r in list_files(self.root, recursive=True)], ["tp.pdf"])
        result = self.move(source, head, readme, loose)
        self.assertEqual((result["moved"], len(result["skipped"])), (1, 3))
        self.assertTrue(source.is_file() and head.is_file() and readme.is_file())

    def test_a_versioned_folder_is_refused_and_a_project_is_not_checked(self):
        home = self.base / "compte"
        with mock.patch.object(organizer.Path, "home", return_value=home):
            self.file("package.json", "{}")
            moves, warnings = build_plan(self.root, list_files(self.root), use_ai=False)
            self.assertEqual([m["checked"] for m in moves], [False])
            self.assertIn("projet", warnings[0])
            (self.root / ".git").mkdir()
            self.assertIsNotNone(is_protected_root(self.root))
            self.assertIsNotNone(is_protected_root(self.root / "sous-dossier"))

    def test_moving_a_file_where_it_already_is_does_nothing(self):
        a = self.file("Documents/a.txt")
        result = self.move(a)
        self.assertEqual((result["moved"], result["skipped"]), (0, []))
        self.assertTrue(a.is_file())

    def test_a_file_named_like_the_folder_is_reported(self):
        self.file("Documents", "un fichier sans extension")
        result = self.move(self.file("a.txt"))
        self.assertIn("Documents", result["skipped"][0][1])
        self.assertTrue((self.root / "a.txt").is_file())

    def test_empty_or_unusable_journals_do_not_block_older_ones(self):
        first = self.move(self.file("a.txt"))
        self.move()  # rien à déplacer
        (self.journals / "move_journal_99999999_corrompu.json").write_text("{", encoding="utf-8")
        gone = self.move(self.file("b.txt"), folder="Autre")
        (self.root / "Autre" / "b.txt").unlink()  # supprimé par l'utilisateur : plus rien à restaurer
        self.assertEqual(str(latest_journal(self.journals)), first["journal"])
        entries = organizer.history(self.journals)
        self.assertEqual([(e["file"], e["restorable"]) for e in entries], [(gone["journal"], 0), (first["journal"], 1)])

    def test_undo_can_be_resumed(self):
        a, b = self.file("a.txt"), self.file("b.txt")
        result = self.move(a, b)
        os.rename(self.root / "Documents" / "b.txt", b)  # une première annulation s'est arrêtée là
        self.assertEqual(undo_journal(Path(result["journal"])), {"restored": 2, "failed": []})

    def test_double_suffix_keeps_its_meaning(self):
        self.file("x.tar.gz")
        self.assertEqual(unique_path(self.root, "x.tar.gz").name, "x (1).tar.gz")

    def test_existing_folders_are_reused(self):
        for name in ("Videos", "Music", "images"):
            (self.root / name).mkdir()
        for name in ("f.mkv", "s.mp3", "p.png"):
            self.file(name)
        moves, _ = build_plan(self.root, list_files(self.root), use_ai=False)
        self.assertEqual({m["name"]: m["folder"] for m in moves},
                         {"f.mkv": "Videos", "s.mp3": "Music", "p.png": "images"})

    def test_dangerous_folder_names(self):
        self.assertIsNone(sanitize_folder(".git/hooks"))
        self.assertIsNone(sanitize_folder("node_modules"))
        self.assertEqual(sanitize_folder("con.txt"), "con_.txt")
        self.assertEqual(sanitize_folder("Fact\u202eures"), "Factures")
        self.assertEqual(sanitize_folder("a" * 39 + " bcd"), "a" * 39)  # pas d'espace finale : Windows la supprime
        self.assertIsNone(is_protected_root(HOMES / "dupont/Cours/Windows"))


if __name__ == "__main__":
    unittest.main()
