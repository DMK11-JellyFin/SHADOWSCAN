"""Barre de titre dessinée par la page (Linux, fenêtre Qt de pywebview).

La fenêtre est créée sans cadre, et la page signale ce que l'on saisit : la bande du haut ou un bord.
Le déplacement et le redimensionnement restent l'affaire du gestionnaire de fenêtres, avec son ancrage
et ses écrans multiples, sous X11 comme sous Wayland.
"""
from __future__ import annotations

import logging

KIND = "qt"
_log = logging.getLogger(__name__)
_SIDES = {"n": "TopEdge", "s": "BottomEdge", "w": "LeftEdge", "e": "RightEdge"}
_EDGES = ("n", "s", "w", "e", "nw", "ne", "sw", "se")
FLOORS = {"light": "#efedf2", "dark": "#120b1c"}  # --floor dans registre.css
COMMANDS = {"minimize", "maximize", "restore", "close", "move", *(f"resize-{edge}" for edge in _EDGES), *FLOORS}


def command(bar, name: str) -> None:
    """Utilisable depuis n'importe quel fil : Qt exécute l'ordre dans celui de la fenêtre."""
    bar.order.emit(name)


def _keep_system_bar(window) -> None:
    """Rend son cadre à la fenêtre : sans lui ni les boutons de la page, on ne pourrait plus la déplacer."""
    try:
        from qtpy.QtCore import Qt
        window.native.setWindowFlag(Qt.WindowType.FramelessWindowHint, False)
    except Exception:  # noqa: BLE001 - pywebview s'est rabattu sur GTK
        try:
            window.native.set_decorated(True)
        except Exception:  # noqa: BLE001
            _log.warning("cadre du système introuvable", exc_info=True)


def install(window):
    """Branche la barre sur une fenêtre pywebview, avant son affichage. None : la barre du système reste."""
    try:
        from qtpy import QtCore, QtGui, QtWidgets
        native, view = window.native, window.native.webview
        qt = QtCore.Qt

        class Bar(QtCore.QObject):
            order = QtCore.Signal(str)

            def __init__(self):
                super().__init__(native)
                self.order.connect(self.run)
                native.installEventFilter(self)

            def run(self, name):
                if name == "close":
                    native.close()
                elif name == "minimize":
                    native.showMinimized()
                elif name == "maximize":
                    native.showMaximized()
                elif name == "restore":
                    native.showNormal()
                elif name in FLOORS:  # au bord, tant que la page n'a pas rattrapé la fenêtre que l'on agrandit
                    view.page().setBackgroundColor(QtGui.QColor(FLOORS[name]))
                # Bouton déjà relâché : la fenêtre resterait collée au pointeur jusqu'au clic suivant.
                elif QtWidgets.QApplication.mouseButtons() & qt.MouseButton.LeftButton:
                    if name == "move":
                        native.windowHandle().startSystemMove()
                    else:
                        edges = qt.Edge(0)
                        for side in name.removeprefix("resize-"):
                            edges |= getattr(qt.Edge, _SIDES[side])
                        native.windowHandle().startSystemResize(edges)

            def eventFilter(self, _object, event):  # nom imposé par Qt
                if event.type() == QtCore.QEvent.Type.WindowStateChange:
                    full = "true" if native.isMaximized() else "false"
                    view.page().runJavaScript(f"window.__full&&__full({full})")
                return False

        return Bar()
    except Exception:  # noqa: BLE001 - une version de pywebview ou de Qt qui ne s'y prête pas
        _log.warning("barre de titre du système conservée", exc_info=True)
        _keep_system_bar(window)
        return None
