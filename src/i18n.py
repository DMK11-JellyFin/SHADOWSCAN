# Python 3.10+ | SHADOWSCAN - langue de l'interface.
#
# Les textes s'écrivent en français dans le code, et servent de clé. Chaque autre langue a son catalogue,
# src/lang_xx.py. Pour en ajouter une : copier lang_en.py, traduire, puis l'inscrire dans LANGUAGES.
# tests/test_i18n.py signale tout texte oublié.
from __future__ import annotations

import errno
import os
import sys

from src import lang_en

LANGUAGES = {"fr": ("Français", None), "en": ("English", lang_en)}
_current = "fr"
# « Recycle Bin » est le nom de Windows : partout ailleurs, l'anglais dit « Trash ».
_TEXTS = {code: {text: words if sys.platform.startswith("win") else words.replace("Recycle Bin", "Trash")
                 for text, words in module.TEXTS.items()} if module else {}
          for code, (_, module) in LANGUAGES.items()}


def system_language() -> str:
    """Langue de l'ordinateur si SHADOWSCAN la parle, sinon l'anglais."""
    code = ""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            import locale
            code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        except (OSError, AttributeError):
            pass
    else:
        code = next((os.environ[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(k)), "")
    code = code[:2].lower()
    return code if code in LANGUAGES else "en"


def set_language(choice: str = "auto") -> str:
    """« auto », « fr », « en »… Renvoie la langue retenue."""
    global _current
    _current = choice if choice in LANGUAGES else system_language()
    return _current


def language() -> str:
    return _current


def catalog(code: str | None = None) -> dict[str, str]:
    return _TEXTS[code or _current]


def local(name: str, french):
    """Donnée propre à une langue (mots reconnus, consignes de l'IA…), ou sa version française."""
    return getattr(LANGUAGES[_current][1], name, french)


def tr(text: str, **values) -> str:
    """Traduit un texte écrit en français. Les {mots} entre accolades sont remplacés par `values`."""
    text = catalog().get(text, text)
    return text.format(**values) if values else text


def mark(text: str) -> str:
    """Texte à traduire plus tard, au moment de l'afficher : l'utilisateur peut changer de langue entre-temps."""
    return text


def everywhere(text: str) -> set[str]:
    """Le texte et ses traductions : un dossier créé en français se reconnaît une fois passé à l'anglais."""
    return {text, *(catalog(code).get(text, text) for code in LANGUAGES)}


_WINDOWS_ERRORS = {32: mark("ouvert dans un autre programme"), 33: mark("ouvert dans un autre programme"),
                   206: mark("chemin trop long"), 10061: mark("connexion refusée")}
_ERRORS = {errno.EACCES: mark("accès refusé"), errno.EPERM: mark("accès refusé"),
           errno.ENOENT: mark("fichier introuvable"), errno.ENOSPC: mark("disque plein"),
           errno.EROFS: mark("disque en lecture seule"), errno.ENAMETOOLONG: mark("chemin trop long"),
           errno.ECONNREFUSED: mark("connexion refusée"), errno.ETIMEDOUT: mark("délai dépassé")}


def describe(exc: BaseException) -> str:
    """Raison d'un échec, à passer à tr(). Le système, lui, répond dans sa langue, pas dans celle choisie ici."""
    if isinstance(exc, TimeoutError):
        return mark("délai dépassé")
    known = _WINDOWS_ERRORS.get(getattr(exc, "winerror", None)) or _ERRORS.get(getattr(exc, "errno", None))
    return known or getattr(exc, "strerror", None) or str(exc) or type(exc).__name__
