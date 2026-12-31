"""Linux : une fenêtre restée vide se rouvre avec un autre réglage graphique.

Avec certains pilotes, Qt dessine la page mais n'en montre rien (QTBUG-139335), sans erreur que l'on puisse
intercepter. On regarde donc ce que la fenêtre affiche. Ces réglages ne se lisent qu'au démarrage de Qt :
il faut relancer le programme. Celui qui marche est retenu pour les fois suivantes.
"""
from __future__ import annotations

import contextlib
import os
import sys

# Du plus proche du réglage normal au plus prudent. La scène en trois dimensions marche avec tous.
_GBM, _FLAGS = "QTWEBENGINE_FORCE_USE_GBM", "QTWEBENGINE_CHROMIUM_FLAGS"
STEPS = ({}, {_GBM: "0"}, {_FLAGS: "--disable-gpu-compositing"})
_before = {}


def prepare(step: int) -> int:
    """Applique le réglage retenu, sans défaire ceux que la personne a choisis elle-même."""
    step = step if 0 <= step < len(STEPS) else 0
    _before.update({name: os.environ.get(name) for name in (_GBM, _FLAGS)})
    if _GBM in STEPS[step]:
        os.environ.setdefault(_GBM, STEPS[step][_GBM])
    if _FLAGS in STEPS[step]:
        os.environ[_FLAGS] = f"{os.environ.get(_FLAGS, '')} {STEPS[step][_FLAGS]}".strip()
    return step


def _shows_something(view) -> bool:
    image = view.grab().toImage().scaled(48, 30)
    first = image.pixel(0, 0)
    return any(image.pixel(x, y) != first for x in range(image.width()) for y in range(image.height()))


def watch(window, on_blank) -> None:
    """Prévient si rien ne s'affiche trois secondes après le chargement. À appeler depuis le fil de la fenêtre."""
    from qtpy.QtCore import QTimer
    native, looks = window.native, 5
    timer = QTimer(native)

    def look():
        nonlocal looks
        if not window.events.loaded.is_set() or native.isMinimized():
            return
        if _shows_something(native.webview):
            timer.stop()
            return
        looks -= 1
        if not looks:
            timer.stop()
            on_blank()

    timer.timeout.connect(look)
    timer.start(600)


def relaunch() -> None:
    """Remplace ce programme par lui-même, avec les mêmes arguments."""
    for name, value in _before.items():  # sans le réglage qui n'a pas suffi, ni ce que pywebview y ajoute
        os.environ.pop(name, None)
        if value is not None:
            os.environ[name] = value
    for entry in os.listdir("/proc/self/fd") if os.path.isdir("/proc/self/fd") else ():
        with contextlib.suppress(OSError):  # la connexion à l'écran, par exemple, garderait un fantôme de la fenêtre
            if int(entry) > 2:
                os.set_inheritable(int(entry), False)
    sys.stdout.flush()
    os.execv(sys.executable, [sys.executable, *(sys.argv if getattr(sys, "frozen", False) else sys.orig_argv)[1:]])
