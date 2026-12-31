"""Corbeille : une copie n'y part que si l'original est là, identique. La vraie Corbeille n'est jamais touchée ici."""
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from src import trash


class TrashCopyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.original, self.copy = self.root / "a.pdf", self.root / "a (1).pdf"
        self.original.write_bytes(b"x" * 3_000_000)
        self.copy.write_bytes(b"x" * 3_000_000)
        patcher = mock.patch.object(trash, "send_to_trash", side_effect=os.unlink)
        self.sent = patcher.start()
        self.addCleanup(patcher.stop)

    def refused(self, words, copy=None, original=None):
        with self.assertRaisesRegex(OSError, words):
            trash.trash_copy(copy or self.copy, original or self.original)
        self.sent.assert_not_called()

    def test_a_true_copy_goes(self):
        trash.trash_copy(self.copy, self.original)
        self.assertEqual((self.copy.exists(), self.original.exists()), (False, True))

    def test_one_byte_apart_stays(self):
        with open(self.copy, "r+b") as stream:  # même taille, dernier octet différent
            stream.seek(-1, os.SEEK_END)
            stream.write(b"y")
        self.refused("le contenu a changé")

    def test_the_kept_file_must_still_be_there(self):
        self.original.unlink()
        self.refused("introuvable")

    def test_two_names_of_one_file(self):
        self.copy.unlink()
        try:
            os.link(self.original, self.copy)
        except OSError:
            self.skipTest("liens physiques indisponibles")
        self.refused("deux noms")
        self.refused("deux noms", self.original, self.original)

    def test_online_only_is_not_read(self):
        with mock.patch.object(trash, "is_online_only", return_value=True), \
                mock.patch.object(trash, "same_content") as compared:
            self.refused("télécharger")
        compared.assert_not_called()

    def test_stopping_leaves_the_copy(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(trash.Stopped):
            trash.trash_copy(self.copy, self.original, stop)
        self.sent.assert_not_called()

    def test_a_silent_failure_is_reported(self):
        self.sent.side_effect = lambda _path: None  # la Corbeille dit oui mais ne fait rien
        with self.assertRaisesRegex(OSError, "refusé"):
            trash.trash_copy(self.copy, self.original)


class NoBinTest(unittest.TestCase):
    """Sans Corbeille, on refuse : jamais d'effacement définitif à la place."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "a.txt"
        self.file.write_text("précieux", encoding="utf-8")

    def tearDown(self):
        self.assertEqual(self.file.read_text(encoding="utf-8"), "précieux")

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_windows(self):
        import ctypes
        import winreg
        kernel, shell = mock.MagicMock(wraps=ctypes.windll.kernel32), mock.MagicMock()
        with mock.patch.object(ctypes, "windll", mock.Mock(kernel32=kernel, shell32=shell)):
            for kind in (2, 4, 6):  # clé USB, réseau, disque en mémoire
                kernel.GetDriveTypeW = mock.Mock(return_value=kind)
                with self.assertRaisesRegex(OSError, "pas de Corbeille"):
                    trash.send_to_trash(self.file)
            kernel.GetDriveTypeW = mock.Mock(return_value=3)
            for setting, value, words in (("NukeOnDelete", 1, "désactivée"), ("NoRecycleFiles", 1, "désactivée"),
                                          ("MaxCapacity", 0, "trop gros")):
                def read(_key, name, setting=setting, value=value):
                    if name == setting:
                        return value, 4
                    raise FileNotFoundError

                with mock.patch.object(winreg, "OpenKey"), mock.patch.object(winreg, "QueryValueEx", read), \
                        self.assertRaisesRegex(OSError, words):
                    trash.send_to_trash(self.file)
        shell.SHFileOperationW.assert_not_called()

    def test_linux(self):
        for effect, words in ((FileNotFoundError(), "aucune Corbeille"),
                              (subprocess.TimeoutExpired("gio", 1), "délai"),
                              ([subprocess.CompletedProcess([], 1, "", "gio: file:///a: Pas pris en charge\n")],
                               "Pas pris en charge")):
            with mock.patch.object(trash.sys, "platform", "linux"), \
                    mock.patch.object(trash.subprocess, "run", side_effect=effect), \
                    self.assertRaisesRegex(OSError, words):
                trash.send_to_trash(self.file)


if __name__ == "__main__":
    unittest.main()
