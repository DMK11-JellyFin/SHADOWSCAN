# Python 3.10+ | SHADOWSCAN - mise à la Corbeille des copies.
# Rien n'est effacé pour de bon : une copie part à la Corbeille, d'où elle se restaure, et seulement si
# l'exemplaire gardé est là, avec le même contenu, vérifié octet par octet juste avant.
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from src.i18n import tr
from src.scanner import CHUNK_SIZE, is_online_only


class Stopped(Exception):
    """L'utilisateur a arrêté la comparaison en cours."""


def same_content(a: Path, b: Path, stop_event=None) -> bool:
    with open(a, "rb") as one, open(b, "rb") as two:
        while True:
            if stop_event is not None and stop_event.is_set():
                raise Stopped
            left, right = one.read(CHUNK_SIZE), two.read(CHUNK_SIZE)
            if left != right:
                return False
            if not left:
                return True


def trash_copy(copy: Path, original: Path, stop_event=None) -> None:
    """Met `copy` à la Corbeille si `original` a toujours le même contenu. Lève OSError sinon."""
    copy, original = Path(copy), Path(original)
    for path in (copy, original):
        if path.is_symlink() or not path.is_file():
            raise OSError(tr("« {name} » est introuvable", name=path.name))
    if is_online_only(copy) or is_online_only(original):
        raise OSError(tr("en ligne seulement : le comparer obligerait à le télécharger"))
    if os.path.samefile(copy, original):
        raise OSError(tr("c'est le même fichier sous deux noms, pas une copie"))
    if not same_content(copy, original, stop_event):
        raise OSError(tr("le contenu a changé depuis l'analyse : ce n'est plus une copie"))
    send_to_trash(copy)
    if os.path.lexists(copy):
        raise OSError(tr("la Corbeille l'a refusé"))


def send_to_trash(path: Path) -> None:
    """Corbeille du système. Lève OSError plutôt que d'effacer quand il n'y en a pas."""
    if sys.platform.startswith("win"):
        _windows(Path(os.path.abspath(path)))
    else:
        _freedesktop(Path(os.path.abspath(path)))


def _windows(path: Path) -> None:
    import ctypes
    from ctypes import wintypes as w

    _require_bin(path)

    class Operation(ctypes.Structure):  # SHFILEOPSTRUCTW
        _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8
        _fields_ = [("hwnd", w.HWND), ("func", w.UINT), ("source", ctypes.c_void_p), ("target", ctypes.c_void_p),
                    ("flags", ctypes.c_ushort), ("aborted", w.BOOL), ("mappings", ctypes.c_void_p),
                    ("title", w.LPCWSTR)]

    # Supprimer (3), sans question ni fenêtre, mais en gardant la possibilité d'annuler : c'est la Corbeille.
    # WANTNUKEWARNING : si Windows devait malgré tout effacer pour de bon, il demanderait d'abord.
    flags = 0x0040 | 0x0010 | 0x0004 | 0x4000
    source = ctypes.create_unicode_buffer(f"{path}\0")  # liste terminée par deux zéros
    operation = Operation(func=3, source=ctypes.cast(source, ctypes.c_void_p), flags=flags)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    if code or operation.aborted:
        raise OSError(tr("chemin trop long") if len(str(path)) >= 260 else tr("ouvert dans un autre programme")
                      if code == 32 else tr("la Corbeille l'a refusé"))


def _require_bin(path: Path) -> None:
    """Clé USB, disque réseau, Corbeille désactivée ou trop petite : Windows effacerait le fichier pour de bon."""
    import ctypes
    import winreg

    kernel = ctypes.windll.kernel32
    mount = ctypes.create_unicode_buffer(300)
    if not kernel.GetVolumePathNameW(str(path), mount, 300) or kernel.GetDriveTypeW(mount.value) != 3:  # disque fixe
        raise OSError(tr("ce disque n'a pas de Corbeille"))

    def read(hive, key, name):
        try:
            with winreg.OpenKey(hive, key) as handle:
                return winreg.QueryValueEx(handle, name)[0]
        except OSError:
            return None

    policies = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
    if any(read(hive, policies, "NoRecycleFiles") for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)):
        raise OSError(tr("la Corbeille est désactivée"))
    volume = ctypes.create_unicode_buffer(60)
    if not kernel.GetVolumeNameForVolumeMountPointW(mount.value, volume, 60):
        return
    guid = volume.value[volume.value.find("{"):].rstrip("\\")
    settings = rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{guid}"
    if read(winreg.HKEY_CURRENT_USER, settings, "NukeOnDelete"):
        raise OSError(tr("la Corbeille est désactivée"))
    capacity = read(winreg.HKEY_CURRENT_USER, settings, "MaxCapacity")  # en Mo
    if isinstance(capacity, int) and os.path.getsize(path) > capacity * 1024 * 1024:
        raise OSError(tr("trop gros pour la Corbeille"))


def _freedesktop(path: Path) -> None:
    try:
        done = subprocess.run(["gio", "trash", "--", str(path)], capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        raise OSError(tr("aucune Corbeille sur ce système (commande « gio » absente)")) from None
    except subprocess.TimeoutExpired:
        raise OSError(tr("délai dépassé")) from None
    if done.returncode:
        raise OSError(done.stderr.strip().rpartition(": ")[2] or tr("la Corbeille l'a refusé"))
