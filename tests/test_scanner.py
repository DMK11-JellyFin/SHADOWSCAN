# Python 3.10+ | SHADOWSCAN unit tests
import csv
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from src import scanner
from src.analyzer import analyze_files, deceptive_kind, is_suspicious_filename, looks_like_copy, pick_original
from src.organizer import is_suspect
from src.reporter import write_reports
from src.scanner import ScanCancelled, classify_file, scan_directory, sha256_file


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

    def test_unreadable_folder_is_reported_not_silently_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "secret").mkdir()
            (root / "a.txt").write_text("a", encoding="utf-8")
            real = os.scandir

            def scandir(path):
                if Path(path).name == "secret":
                    raise PermissionError(13, "Accès refusé")
                return real(path)

            with mock.patch.object(scanner.os, "scandir", scandir):
                records, errors = scan_directory(root)
            self.assertEqual([r["name"] for r in records], ["a.txt"])
            self.assertEqual(errors, [{"path": str(root / "secret"), "error": "Accès refusé"}])

    def test_hard_links_are_not_reclaimable_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.bin").write_bytes(b"z" * 5000)
            os.link(root / "a.bin", root / "b.bin")
            self.assertEqual(analyze_files(scan_directory(root)[0])["duplicate_groups"], [])
            (root / "c.bin").write_bytes(b"z" * 5000)
            group = analyze_files(scan_directory(root)[0])["duplicate_groups"][0]
            self.assertEqual(len(group["paths"]), 2)
            self.assertEqual(group["wasted_bytes"], 5000)

    def test_large_files_are_compared_by_sample_first(self):
        size = 2 * scanner.SAMPLE_SIZE + 1000
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.bin").write_bytes(b"a" * size)
            (root / "b.bin").write_bytes(b"b" * size)
            with mock.patch.object(scanner, "sha256_file", side_effect=AssertionError("lu en entier")):
                scan_directory(root)
            # Même début et même fin, milieu différent : l'échantillon ne suffit pas à conclure.
            middle = bytearray(b"a" * size)
            middle[size // 2] = 0
            (root / "b.bin").write_bytes(middle)
            self.assertEqual(analyze_files(scan_directory(root)[0])["duplicate_groups"], [])
            (root / "b.bin").write_bytes(b"a" * size)
            self.assertEqual(len(analyze_files(scan_directory(root)[0])["duplicate_groups"]), 1)

    @unittest.skipUnless(os.name == "nt", "attributs de fichiers Windows")
    def test_online_only_files_are_never_read(self):
        import ctypes
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("a.txt", "b.txt"):
                (root / name).write_text("identique", encoding="utf-8")
                self.assertTrue(ctypes.windll.kernel32.SetFileAttributesW(str(root / name), 0x1000))
            with mock.patch.object(scanner, "sha256_file", side_effect=AssertionError("fichier téléchargé")):
                records, errors = scan_directory(root)
            self.assertEqual(([r.get("cloud") for r in records], errors), ([True, True], []))

    @unittest.skipUnless(os.name == "nt", "jonctions Windows")
    def test_junctions_are_not_followed(self):
        import _winapi
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "r"
            (root / "sub").mkdir(parents=True)
            (root / "a.txt").write_text("a", encoding="utf-8")
            _winapi.CreateJunction(str(root), str(root / "sub" / "boucle"))
            self.assertEqual([r["name"] for r in scan_directory(root)[0]], ["a.txt"])

    def test_excluded_folder_and_partial_results(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "reports").mkdir()
            (root / "reports" / "inventory.csv").write_text("x", encoding="utf-8")
            for i in range(5):
                (root / f"{i}.txt").write_text("x" * (i + 1), encoding="utf-8")
            self.assertEqual(len(scan_directory(root, exclude=[root / "reports"])[0]), 5)
            stop, seen = threading.Event(), []

            def progress(record, _path):
                seen.append(record)
                if len(seen) == 2:
                    stop.set()

            self.assertGreaterEqual(len(scan_directory(root, progress=progress, stop_event=stop)[0]), 2)


class DeceptiveNameTests(unittest.TestCase):
    def test_every_disguise_is_caught(self):
        for name, kind in {"facture.pdf.exe": "double", "facture.PDF.Js": "double", "film.mp4.exe": "double",
                           "photo.jpg.lnk": "double", "photo.jpg.hta": "double", "cv.pdf.msi": "double",
                           "facture.pdf          .exe": "espaces", "facture          .scr": "espaces",
                           "facture_\u202efdp.exe": "inverse", "mon outil .exe": None, ".exe": None}.items():
            with self.subTest(name=ascii(name)):
                self.assertEqual(deceptive_kind(name), kind)

    def test_honest_names(self):
        for name in ("facture.pdf", "setup.exe", "jquery.min.js", "archive.tar.gz", "v1.2.exe", "www.site.com",
                     "mon fichier.v2.pdf", ".gitignore", "\u0641\u0627\u062a\u0648\u0631\u0629.pdf"):
            with self.subTest(name=ascii(name)):
                self.assertIsNone(deceptive_kind(name))

    def test_scan_and_plan_agree(self):
        # Deux définitions divergentes laissaient « facture.pdf.js » signalé, mais rangé dans Code.
        for name in ("facture.pdf.js", "film.mp4.exe", "cv.pdf.msi"):
            self.assertEqual(is_suspicious_filename(name), is_suspect(name))


class DuplicateTests(unittest.TestCase):
    def test_original_is_the_one_not_named_copy(self):
        for name in ("a (1).pdf", "a - Copie.pdf", "a - Copie (2).pdf", "a_copy.pdf", "a copy 2.pdf",
                     "Copie de a.pdf"):
            self.assertTrue(looks_like_copy(name), name)
        for name in ("photocopie.pdf", "a.pdf", "IMG_4821.jpg", "copyright.txt"):
            self.assertFalse(looks_like_copy(name), name)
        old = {"name": "a (1).pdf", "path": "/a (1).pdf", "modified_utc": "2020"}
        new = {"name": "a.pdf", "path": "/a.pdf", "modified_utc": "2026"}
        self.assertIs(pick_original([old, new]), new)


class ReportTests(unittest.TestCase):
    def test_csv_formulas_and_broken_names_are_neutralised(self):
        record = {"path": "/x/=1+1.txt", "name": "=1+1.txt", "extension": ".txt", "size_bytes": 1,
                  "modified_utc": "", "category": "Documents", "sha256": "", "cloud": True}
        broken = {**record, "path": "/x/\udce9.txt", "name": "\udce9.txt"}
        with tempfile.TemporaryDirectory() as directory:
            write_reports([record, broken], analyze_files([record, broken]), [], Path(directory))
            with open(Path(directory) / "inventory.csv", encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
        self.assertEqual(rows[0]["name"], "'=1+1.txt")
        self.assertEqual(len(rows), 2)


class ReportFolderTests(unittest.TestCase):
    def test_reports_never_replace_a_file_of_the_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            empty = analyze_files([])
            write_reports([], empty, [], out)
            write_reports([], empty, [], out)  # les nôtres sont remplacés
            (out / "inventory.csv").write_text("article;prix\nchaise;40\n", encoding="utf-8")
            with self.assertRaisesRegex(OSError, "inventory.csv"):
                write_reports([], empty, [], out)
            self.assertIn("chaise", (out / "inventory.csv").read_text(encoding="utf-8"))

    def test_report_folder_above_the_scanned_folder_hides_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dossier"
            (root / "sous").mkdir(parents=True)
            (root / "sous" / "a.txt").write_text("x", encoding="utf-8")
            for output in (root, Path(tmp)):
                records, _ = scan_directory(root, exclude=[output])
                self.assertEqual([r["name"] for r in records], ["a.txt"])


if __name__ == "__main__":
    unittest.main()
