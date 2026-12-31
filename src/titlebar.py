"""Barre de titre dessinée par la page (Windows).

La fenêtre garde son vrai cadre : déplacement, ancrage, redimensionnement, animations et Alt+Tab
restent ceux de Windows. Seule la bande de titre disparaît, sa place revient à la page.
Ailleurs que sous Windows, la barre du système reste en place.
"""
from __future__ import annotations

import ctypes
import logging
import sys

SUPPORTED = sys.platform == "win32"
_log = logging.getLogger(__name__)
_kept = []  # la fonction de rappel doit vivre autant que la fenêtre

if SUPPORTED:
    from ctypes import wintypes as w

    _LRESULT = ctypes.c_ssize_t
    _WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    # Une instance à nous : pywebview règle les types des fonctions de ctypes.windll pour son propre usage.
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32")
    _set_proc = getattr(_user32, "SetWindowLongPtrW", _user32.SetWindowLongW)  # 32 bits : pas de variante Ptr
    _set_proc.restype, _set_proc.argtypes = ctypes.c_void_p, (w.HWND, ctypes.c_int, _WNDPROC)
    _user32.CallWindowProcW.restype = _LRESULT
    _user32.CallWindowProcW.argtypes = (ctypes.c_void_p, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    _user32.PostMessageW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    _user32.SetWindowPos.argtypes = (w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT)
    _user32.IsZoomed.argtypes = _user32.GetDpiForWindow.argtypes = (w.HWND,)
    _user32.MonitorFromWindow.restype, _user32.MonitorFromWindow.argtypes = w.HMONITOR, (w.HWND, w.DWORD)

    class _MonitorInfo(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    class _WindowPos(ctypes.Structure):
        _fields_ = [("hwnd", w.HWND), ("after", w.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int),
                    ("cx", ctypes.c_int), ("cy", ctypes.c_int), ("flags", w.UINT)]

    class _AppBar(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("hwnd", w.HWND), ("message", w.UINT), ("edge", w.UINT),
                    ("rect", w.RECT), ("param", w.LPARAM)]

    _user32.GetMonitorInfoW.argtypes = (w.HMONITOR, ctypes.POINTER(_MonitorInfo))
    _shell32.SHAppBarMessage.restype = ctypes.c_size_t
    _shell32.SHAppBarMessage.argtypes = (w.DWORD, ctypes.POINTER(_AppBar))

WM_WINDOWPOSCHANGING, WM_WINDOWPOSCHANGED, WM_NCCALCSIZE, WM_SYSCOMMAND = 0x46, 0x47, 0x83, 0x112
COMMANDS = {"minimize": 0xF020, "maximize": 0xF030, "restore": 0xF120, "close": 0xF060}


def _fit_maximized(hwnd, rect) -> None:
    """Agrandie, la fenêtre déborde de l'écran de l'épaisseur du cadre : on la retire en haut.

    Une barre des tâches masquée automatiquement garde deux pixels, sinon elle ne pourrait plus réapparaître.
    """
    dpi = _user32.GetDpiForWindow(hwnd)
    rect.top += _user32.GetSystemMetricsForDpi(33, dpi) + _user32.GetSystemMetricsForDpi(92, dpi)
    info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    _user32.GetMonitorInfoW(_user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    for edge, side, gap in ((0, "left", 2), (1, "top", 2), (2, "right", -2), (3, "bottom", -2)):
        bar = _AppBar(size=ctypes.sizeof(_AppBar), edge=edge, rect=info.monitor)
        if _shell32.SHAppBarMessage(11, ctypes.byref(bar)):  # ABM_GETAUTOHIDEBAREX
            setattr(rect, side, getattr(rect, side) + gap)


def remove(hwnd: int) -> None:
    """Rend à la page la place de la bande de titre. À appeler depuis le fil de la fenêtre."""
    previous, settling = None, False

    @_WNDPROC
    def proc(hwnd, message, wparam, lparam):
        nonlocal settling
        if message == WM_WINDOWPOSCHANGED and not settling:
            settling = True
            try:
                return _user32.CallWindowProcW(previous, hwnd, message, wparam, lparam)
            finally:
                settling = False
        if message == WM_WINDOWPOSCHANGING and settling:
            # Windows vient de rétablir la fenêtre. WinForms veut y ajouter la hauteur d'une bande qui n'existe plus.
            _WindowPos.from_address(lparam).flags |= 0x3  # SWP_NOSIZE | SWP_NOMOVE
        if message != WM_NCCALCSIZE or not wparam:
            return _user32.CallWindowProcW(previous, hwnd, message, wparam, lparam)
        rect = w.RECT.from_address(lparam)
        top = rect.top
        _user32.CallWindowProcW(previous, hwnd, message, wparam, lparam)  # bords gauche, droit et bas
        rect.top = top
        if _user32.IsZoomed(hwnd):
            _fit_maximized(hwnd, rect)
        return 0

    _kept.append(proc)
    previous = _set_proc(hwnd, -4, proc)
    if not previous:
        raise ctypes.WinError(ctypes.get_last_error())
    _user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x37)  # recalcule le cadre, sans bouger ni prendre le focus


def command(hwnd: int, name: str) -> bool:
    """Réduire, agrandir, rétablir, fermer : la commande du menu système, donc l'animation de Windows."""
    return bool(_user32.PostMessageW(hwnd, WM_SYSCOMMAND, COMMANDS[name], 0))


def install(window) -> int:
    """Branche la barre sur une fenêtre pywebview, avant son affichage. 0 : la barre de Windows reste."""
    try:
        form = window.native
        view = form.browser.webview
        hwnd = form.Handle.ToInt64()

        def allow_regions(sender, args):
            if args.IsSuccess:  # « app-region: drag » : la page dit où l'on saisit la fenêtre
                sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True

        def tell(active):
            def handler(_sender, _args):
                if view.CoreWebView2 is not None:
                    view.CoreWebView2.ExecuteScriptAsync(f"window.__active&&__active({active})")
            return handler

        view.CoreWebView2InitializationCompleted += allow_regions
        form.Activated += tell("true")
        form.Deactivate += tell("false")
        remove(hwnd)
        return hwnd
    except Exception:  # noqa: BLE001 - une version de pywebview ou de WebView2 qui ne s'y prête pas
        _log.warning("barre de titre du système conservée", exc_info=True)
        return 0
