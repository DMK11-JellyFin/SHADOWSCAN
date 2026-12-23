"""Tests du pont « le registre » (src/webapi.py), sans fenêtre pywebview."""
import tempfile
import unittest
from pathlib import Path

from src import webapi
from src.webapi import RegistreApi


class RegistreApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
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

    def tearDown(self):
        self.tmp.cleanup()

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
        self.api.recursive = True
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
        entries = self.api.journal_entries()
        self.assertTrue(any("Rapport exporté" in e for e in entries["entries"]))

    def test_plan_llm_guards(self):
        self.api._scan_sync(self.root)
        self.assertIn("error", self.api.plan("llm", model=""))
        self.api.url = "http://192.168.1.50:11434"
        self.assertIn("error", self.api.plan("llm", model="lfm3:1.7b"))

    def test_busy_released_before_emit(self):
        # La page enchaîne scan -> plan dès __scanDone : _busy doit déjà
        # être libéré quand l'émission part, sinon le plan est refusé.
        seen = {}
        self.api._emit = lambda fn, payload: seen.update(fn=fn, busy=self.api._busy)
        self.api._busy = True
        self.api._scan_worker(self.root)
        self.assertEqual(seen["fn"], "__scanDone")
        self.assertFalse(seen["busy"])

    def test_prefs_roundtrip_and_system_shape(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name}):
            self.assertEqual(webapi.load_prefs(), {"theme": "auto", "system_accent": True})
            self.api.set_prefs(theme="dark", system_accent=False)
            self.assertEqual(webapi.load_prefs(), {"theme": "dark", "system_accent": False})
            # valeur invalide ignorée
            self.api.set_prefs(theme="nimporte")
            self.assertEqual(webapi.load_prefs()["theme"], "dark")
        system = webapi.detect_system()
        self.assertEqual(set(system), {"theme", "accent", "desk"})
        self.assertIn(system["theme"], (None, "light", "dark"))

    def test_initial_and_settings(self):
        init = self.api.initial()
        self.assertEqual(init["folder"], str(self.root))
        changed = self.api.set_settings(url="http://localhost:9999", recursive=True)
        self.assertEqual(changed["url"], "http://localhost:9999")
        self.assertTrue(changed["recursive"])


if __name__ == "__main__":
    unittest.main()
