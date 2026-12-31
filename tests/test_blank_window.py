"""Fenêtre vide sous Linux : un autre réglage graphique, sans jamais tourner en rond."""
import os
import unittest
from unittest import mock

from src import blank_window

GBM, FLAGS = "QTWEBENGINE_FORCE_USE_GBM", "QTWEBENGINE_CHROMIUM_FLAGS"


class BlankWindowTests(unittest.TestCase):
    def test_nothing_changes_until_a_window_stays_blank(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(blank_window.prepare(0), 0)
            self.assertEqual(dict(os.environ), {})
            self.assertEqual(blank_window.prepare(99), 0)  # réglages abîmés

    def test_each_step_keeps_what_the_person_chose(self):
        with mock.patch.dict(os.environ, {GBM: "1", FLAGS: "--mon-choix"}, clear=True):
            blank_window.prepare(1)
            self.assertEqual(os.environ[GBM], "1")
            blank_window.prepare(2)
            self.assertEqual(os.environ[FLAGS], "--mon-choix --disable-gpu-compositing")

    def test_relaunch_forgets_the_step_that_failed(self):
        with mock.patch.dict(os.environ, {FLAGS: "--mon-choix"}, clear=True), \
                mock.patch.object(blank_window.sys, "orig_argv", ["python3", "main.py", "--web", "--scan"]), \
                mock.patch.object(blank_window.os, "execv") as execv:
            blank_window.prepare(1)
            os.environ[FLAGS] += " --ajout-de-pywebview"
            blank_window.relaunch()
            self.assertEqual(dict(os.environ), {FLAGS: "--mon-choix"})
            self.assertEqual(execv.call_args.args[1][1:], ["main.py", "--web", "--scan"])


if __name__ == "__main__":
    unittest.main()
