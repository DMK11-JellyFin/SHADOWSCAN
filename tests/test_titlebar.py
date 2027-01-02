"""La barre de titre dessinée par la page : le vrai cadre de Windows doit rester intact."""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import titlebar, titlebar_qt, webapi


class PageTests(unittest.TestCase):
    def test_page_draws_the_bar_only_when_asked(self):
        self.assertNotIn("data-titlebar>", webapi.load_page())
        self.assertIn('data-state="empty" data-titlebar>', webapi.load_page(True))

    def test_commands_need_the_window_and_a_known_name(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(webapi.threading, "Timer") as timer:
            api = webapi.RegistreApi(tmp, Path(tmp) / "sortie")
            self.assertEqual(api.initial()["titlebar"], "")
            api.window_command("close")  # barre du système : rien à commander
            api._handle = 42
            api.window_command("format-c")
            timer.assert_not_called()
            api.window_command("close")
            self.assertEqual(timer.call_args.args[2], (42, "close"))
            self.assertEqual(api.initial()["titlebar"], "win32")

    def test_grabbing_the_window_does_not_wait(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(webapi.threading, "Timer") as timer:
            api = webapi.RegistreApi(tmp, Path(tmp) / "sortie")
            api._handle, api._bar = mock.Mock(), titlebar_qt
            self.assertEqual(api.initial()["titlebar"], "qt")
            for name in ("move", "resize-ne"):
                api.window_command(name)
                api._handle.order.emit.assert_called_with(name)
            timer.assert_not_called()
            api._bar = titlebar  # sous Windows, le vrai cadre s'en charge
            api.window_command("move")
            timer.assert_not_called()

    def test_the_window_edge_has_the_colour_of_the_page(self):
        css = (webapi.WEBUI / "registre.css").read_text(encoding="utf-8")
        light, dark = re.findall(r"--floor:(#[0-9a-f]{6})", css)
        self.assertEqual(titlebar_qt.FLOORS, {"light": light, "dark": dark})
        self.assertLessEqual(set(titlebar_qt.FLOORS), titlebar_qt.COMMANDS)

    def test_every_button_has_its_command(self):
        page = (webapi.WEBUI / "registre.html").read_text(encoding="utf-8")
        for name in ("minimize", "maximize", "close"):
            self.assertIn(f'data-win="{name}"', page)
            self.assertIn(name, titlebar.COMMANDS)
            self.assertIn(name, titlebar_qt.COMMANDS)

    def test_a_window_that_does_not_cooperate_keeps_the_system_bar(self):
        with self.assertLogs("src.titlebar", "WARNING"):
            self.assertEqual(titlebar.install(object()), 0)
        with self.assertLogs("src.titlebar_qt", "WARNING"):
            self.assertIsNone(titlebar_qt.install(object()))

    def test_a_gtk_window_gets_its_frame_back(self):
        window = mock.Mock(native=mock.Mock(spec=["set_decorated"]))
        with self.assertLogs("src.titlebar_qt", "WARNING"):
            self.assertIsNone(titlebar_qt.install(window))
        window.native.set_decorated.assert_called_once_with(True)


@unittest.skipUnless(sys.platform == "win32", "Windows seulement")
class FrameTests(unittest.TestCase):
    def setUp(self):
        import ctypes
        from ctypes import wintypes
        self.rect, self.point, self.byref = wintypes.RECT, wintypes.POINT, ctypes.byref
        self.user32 = ctypes.WinDLL("user32")
        create = self.user32.CreateWindowExW
        create.restype = wintypes.HWND
        create.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
                           wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
        for name in ("GetWindowRect", "GetClientRect"):
            getattr(self.user32, name).argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        self.user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
        self.user32.DestroyWindow.argtypes = (wintypes.HWND,)
        # Fenêtre ordinaire (WS_OVERLAPPEDWINDOW), jamais affichée.
        self.hwnd = create(0, "STATIC", "essai", 0x00CF0000, 60, 60, 640, 480, None, None, None, None)
        self.addCleanup(self.user32.DestroyWindow, self.hwnd)

    def measure(self):
        outer, inner, origin = self.rect(), self.rect(), self.point(0, 0)
        self.user32.GetWindowRect(self.hwnd, self.byref(outer))
        self.user32.GetClientRect(self.hwnd, self.byref(inner))
        self.user32.ClientToScreen(self.hwnd, self.byref(origin))
        return ((outer.left, outer.top, outer.right, outer.bottom),
                (origin.x - outer.left, origin.y - outer.top, inner.right, inner.bottom))

    def test_only_the_caption_disappears(self):
        outer, (left, top, width, height) = self.measure()
        self.assertGreater(top, 20)
        titlebar.remove(self.hwnd)
        after, (left2, top2, width2, height2) = self.measure()
        self.assertEqual(after, outer)  # la fenêtre ne bouge pas
        self.assertEqual((left2, width2), (left, width))  # les bords qui servent à redimensionner restent
        self.assertEqual((top2, height2), (0, height + top))


if __name__ == "__main__":
    unittest.main()
