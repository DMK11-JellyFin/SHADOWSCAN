# Python 3.10+ | SHADOWSCAN unit tests
import tempfile
import threading
import unittest
from pathlib import Path

from src.scanner import ScanCancelled, scan_directory, classify_file, sha256_file
from src.analyzer import analyze_files, is_suspicious_filename

class ScannerTests(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(classify_file(Path("report.PDF")), "Documents")
        self.assertEqual(classify_file(Path("script.py")), "Code")
        self.assertEqual(classify_file(Path("unknown.xyz")), "Other")

    def test_scan_and_duplicate_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.txt").write_text("same content", encoding="utf-8")
            (root / "b.txt").write_text("same content", encoding="utf-8")
            records, errors = scan_directory(root)
            result = analyze_files(records)
            self.assertEqual(len(records), 2)
            self.assertEqual(errors, [])
            self.assertEqual(len(result["duplicate_groups"]), 1)

    def test_suspicious_double_extension(self):
        self.assertTrue(is_suspicious_filename("invoice.pdf.exe"))
        self.assertFalse(is_suspicious_filename("invoice.pdf"))

    def test_unique_size_files_are_not_hashed(self):
        # Une taille unique ne peut pas être un doublon : pas de lecture du contenu.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.txt").write_text("court", encoding="utf-8")
            (root / "b.txt").write_text("beaucoup plus long", encoding="utf-8")
            records, errors = scan_directory(root)
            self.assertEqual(errors, [])
            self.assertEqual({r["name"]: r["sha256"] for r in records},
                             {"a.txt": "", "b.txt": ""})

    def test_empty_files_are_not_grouped_as_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "empty1").touch()
            (root / "empty2").touch()
            (root / "x.txt").write_text("x", encoding="utf-8")
            records, errors = scan_directory(root)
            result = analyze_files(records)
            self.assertEqual(result["duplicate_groups"], [])

    def test_stop_event_before_scan_returns_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.txt").write_text("a", encoding="utf-8")
            stop = threading.Event()
            stop.set()
            records, errors = scan_directory(root, stop_event=stop)
            self.assertEqual(records, [])

    def test_sha256_file_honours_stop_event(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "big.bin"
            path.write_bytes(b"0" * (1024 * 1024))
            stop = threading.Event()
            stop.set()
            with self.assertRaises(ScanCancelled):
                sha256_file(path, stop)

if __name__ == "__main__":
    unittest.main()
