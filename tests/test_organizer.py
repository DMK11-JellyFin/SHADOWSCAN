# Python 3.10+ | SHADOWSCAN unit tests — rangement (organizer)
import json
import sys
import tempfile
import threading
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


class ProtectedTests(unittest.TestCase):
    def test_protected_roots(self):
        self.assertIsNotNone(is_protected_root(Path("/")))
        self.assertIsNotNone(is_protected_root(Path("C:/Windows")))
        self.assertIsNotNone(is_protected_root(Path("C:/Program Files")))
        self.assertIsNone(is_protected_root(Path("C:/Users/dupont/Documents")))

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
            self.assertEqual(by_name["cours.pdf"]["folder"], "Documents")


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
                             str(root / "Documents" / "a.txt"))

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


if __name__ == "__main__":
    unittest.main()
