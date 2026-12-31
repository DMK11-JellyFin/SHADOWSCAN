# Python 3.10+ | SHADOWSCAN - ce qui dépend de l'ordinateur : thème, dossiers connus, réglages, explorateur.
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from src.i18n import LANGUAGES, mark, tr

CAT_LABELS = {"Documents": mark("Documents"), "Images": mark("Images"), "Videos": mark("Vidéos"),
              "Audio": mark("Audio"), "Archives": mark("Archives"), "Executables": mark("Programmes"),
              "Code": mark("Code"), "Spreadsheets": mark("Tableurs"), "Other": mark("Autres")}

DEFAULT_PREFS = {"theme": "auto", "system_accent": False, "language": "auto"}
_IS_WINDOWS = sys.platform.startswith("win")


# ---------- Thème et couleurs ----------
def _rgb_to_hex(value: str) -> str | None:
    try:
        r, g, b = (int(x) for x in value.split(",")[:3])
        return f"#{r:02x}{g:02x}{b:02x}"
    except (ValueError, AttributeError):
        return None


def _luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _windows_theme() -> dict:
    import winreg

    def read(path, name):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                return winreg.QueryValueEx(key, name)[0]
        except OSError:
            return None

    light = read(r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme")
    abgr = read(r"Software\Microsoft\Windows\DWM", "AccentColor")
    accent = None
    if isinstance(abgr, int):
        accent = f"#{abgr & 0xFF:02x}{(abgr >> 8) & 0xFF:02x}{(abgr >> 16) & 0xFF:02x}"
    return {"theme": None if light is None else "light" if light else "dark", "accent": accent, "desk": None}


def _kde_theme(kdeglobals: Path) -> dict:
    section, values = "", {}
    for line in kdeglobals.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]")
        elif "=" in line and section in ("Colors:Window", "Colors:Selection", "General"):
            k, v = line.split("=", 1)
            values[(section, k.strip())] = v.strip()
    desk = _rgb_to_hex(values.get(("Colors:Window", "BackgroundNormal"), ""))
    accent = (_rgb_to_hex(values.get(("General", "AccentColor"), ""))
              or _rgb_to_hex(values.get(("Colors:Selection", "BackgroundNormal"), "")))
    theme = None
    if desk:
        theme = "dark" if _luminance(desk) < 0.35 else "light"
    elif "dark" in values.get(("General", "ColorScheme"), "").lower():
        theme = "dark"
    return {"theme": theme, "accent": accent, "desk": desk}


def detect_system() -> dict:
    """Thème et couleurs du système : {theme, accent, desk} (None si inconnu).

    KDE : ~/.config/kdeglobals ; GNOME : gsettings ; Windows : registre.
    """
    out = {"theme": None, "accent": None, "desk": None}
    if _IS_WINDOWS:
        return _windows_theme()
    kde = Path.home() / ".config" / "kdeglobals"
    if kde.is_file():
        try:
            return _kde_theme(kde)
        except OSError:
            pass
    try:
        scheme = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                                capture_output=True, text=True, timeout=3).stdout
        if "dark" in scheme:
            out["theme"] = "dark"
        elif "light" in scheme or "default" in scheme:
            out["theme"] = "light"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return out


# ---------- Dossiers ----------
_KNOWN_FOLDER_IDS = {
    "Téléchargements": "{374DE290-123F-4565-9164-39C4925E467B}",
    "Bureau": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "Images": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
    "Vidéos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
    "Musique": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
}
_XDG_KEYS = {"Téléchargements": ("XDG_DOWNLOAD_DIR", "Downloads"), "Bureau": ("XDG_DESKTOP_DIR", "Desktop"),
             "Documents": ("XDG_DOCUMENTS_DIR", "Documents"), "Images": ("XDG_PICTURES_DIR", "Pictures"),
             "Vidéos": ("XDG_VIDEOS_DIR", "Videos"), "Musique": ("XDG_MUSIC_DIR", "Music")}
PLACES = (mark("Téléchargements"), mark("Bureau"), "Documents", "Images")  # proposés à l'analyse
LIBRARIES = ("Documents", "Images", mark("Vidéos"), mark("Musique"))  # où ranger, au choix, hors du dossier analysé


def _windows_known_folder(guid: str) -> Path | None:
    import ctypes
    import uuid
    buffer = ctypes.c_wchar_p()
    raw = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(raw), 0, None, ctypes.byref(buffer)) != 0:
        return None
    try:
        return Path(buffer.value) if buffer.value else None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(buffer)


def _xdg_dirs() -> dict:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    try:
        lines = (base / "user-dirs.dirs").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    return {k.strip(): v.strip().strip('"').replace("$HOME", str(Path.home())) for k, v in pairs}


def known_folders(labels=PLACES) -> list[dict]:
    """Dossiers personnels existants, à leur vrai emplacement, même déplacé (OneDrive, autre disque)."""
    xdg = {} if _IS_WINDOWS else _xdg_dirs()
    out = []
    for label in labels:
        key, fallback = _XDG_KEYS[label]
        path = None
        if _IS_WINDOWS:
            try:
                path = _windows_known_folder(_KNOWN_FOLDER_IDS[label])
            except (OSError, AttributeError, ValueError):
                path = None
        elif key in xdg:
            path = Path(xdg[key])
        path = path or Path.home() / fallback
        if path.is_dir() and path != Path.home():
            out.append({"label": label, "path": str(path)})
    return out


def available_memory() -> int | None:
    """Mémoire vive disponible, en octets."""
    try:
        if _IS_WINDOWS:
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                            *((name, ctypes.c_ulonglong) for name in ("total", "available", "total_page", "free_page",
                                                                      "total_virtual", "free_virtual", "extended"))]
            status = Status(length=ctypes.sizeof(Status))
            return status.available if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None
        found = re.search(r"^MemAvailable:\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M)
        return int(found.group(1)) * 1024 if found else None
    except (OSError, AttributeError):
        return None


def default_folder() -> str:
    folders = known_folders()
    return folders[0]["path"] if folders else str(Path.home())


def data_dir() -> Path:
    """Rapports et journaux d'annulation : toujours au même endroit, d'où que l'on lance SHADOWSCAN."""
    documents = Path.home() / "Documents"
    if not _IS_WINDOWS:  # « Dokumente », « Documentos »… : ne pas créer un second dossier à côté
        documents = Path(_xdg_dirs().get("XDG_DOCUMENTS_DIR") or documents)
        if not documents.is_dir() or documents == Path.home():
            documents = Path.home() / "Documents"
    return documents / "SHADOWSCAN"


def journal_dirs(output) -> list[Path]:
    """Où chercher les journaux : dossier de rapports actuel, emplacement standard, et l'ancien ./reports."""
    out = []
    usual = Path.home() / "Documents" / "SHADOWSCAN" / "reports"
    for base in (Path(output).expanduser(), data_dir() / "reports", usual, Path("reports")):
        folder = base.resolve() / "journals"
        if folder.is_dir() and folder not in out:
            out.append(folder)
    return out


# ---------- Réglages ----------
def _prefs_path() -> Path:
    if _IS_WINDOWS:
        base = Path(os.environ.get("APPDATA") or Path.home()) / "SHADOWSCAN"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "shadowscan"
    return base / "registre.json"


def _read_prefs_file() -> dict:
    try:
        data = json.loads(_prefs_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_prefs() -> dict:
    prefs, data = dict(DEFAULT_PREFS), _read_prefs_file()
    if data.get("theme") in ("auto", "light", "dark"):
        prefs["theme"] = data["theme"]
    if isinstance(data.get("system_accent"), bool):
        prefs["system_accent"] = data["system_accent"]
    if data.get("language") in LANGUAGES:
        prefs["language"] = data["language"]
    return prefs


# Réglages mémorisés d'une ouverture à l'autre, avec leur type attendu.
_SETTINGS = {"url": str, "output": str, "folder": str, "model": str, "source": str, "hash": bool, "recursive": bool,
             "libraries": bool, "display": int, "mine": list, "cat": bool}


def load_settings() -> dict:
    data = _read_prefs_file().get("settings")
    if not isinstance(data, dict):
        return {}
    return {k: data[k] for k, kind in _SETTINGS.items() if isinstance(data.get(k), kind)}


def _save(update: dict) -> None:
    try:
        path = _prefs_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({**_read_prefs_file(), **update}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass  # un réglage non mémorisé n'empêche pas de travailler


def save_prefs(prefs: dict) -> None:
    _save({k: prefs[k] for k in DEFAULT_PREFS if k in prefs})


def save_settings(**values) -> None:
    _save({"settings": {**load_settings(), **{k: v for k, v in values.items() if k in _SETTINGS}}})


# ---------- Linux : ce que pip n'installe pas ----------
_LINUX_PACKAGES = {  # ce que Qt charge : paquet pour apt, dnf et pacman
    "libnss3.so": ("libnss3", "nss", "nss"),
    "libasound.so.2": ("alsa-utils", "alsa-lib", "alsa-lib"),  # apt : le nom de la bibliothèque dépend de la version
    "libxkbfile.so.1": ("libxkbfile1", "libxkbfile", "libxkbfile"),
    "libdbus-1.so.3": ("libdbus-1-3", "dbus-libs", "dbus"),
    "libGL.so.1": ("libgl1", "libglvnd-glx", "libglvnd"),
    "libEGL.so.1": ("libegl1", "libglvnd-egl", "libglvnd"),
    "libgbm.so.1": ("libgbm1", "mesa-libgbm", "mesa"),
    "libXcomposite.so.1": ("libxcomposite1", "libXcomposite", "libxcomposite"),
    "libXdamage.so.1": ("libxdamage1", "libXdamage", "libxdamage"),
    "libXrandr.so.2": ("libxrandr2", "libXrandr", "libxrandr"),
    "libXtst.so.6": ("libxtst6", "libXtst", "libxtst"),
    "tkinter": ("python3-tk", "python3-tkinter", "tk"),
}
_X11_PACKAGES = {
    "libX11-xcb.so.1": ("libx11-xcb1", "libX11-xcb", "libx11"),
    "libxcb-cursor.so.0": ("libxcb-cursor0", "xcb-util-cursor", "xcb-util-cursor"),
    "libxcb-icccm.so.4": ("libxcb-icccm4", "xcb-util-wm", "xcb-util-wm"),
    "libxcb-keysyms.so.1": ("libxcb-keysyms1", "xcb-util-keysyms", "xcb-util-keysyms"),
    "libxcb-shape.so.0": ("libxcb-shape0", "libxcb", "libxcb"),
    "libxkbcommon-x11.so.0": ("libxkbcommon-x11-0", "libxkbcommon-x11", "libxkbcommon-x11"),
}
_WAYLAND_PACKAGES = {
    "libwayland-cursor.so.0": ("libwayland-cursor0", "libwayland-cursor", "wayland"),
    "libwayland-egl.so.1": ("libwayland-egl1", "libwayland-egl", "wayland"),
}
_LINUX_INSTALL = {"apt": "sudo apt install", "dnf": "sudo dnf install", "pacman": "sudo pacman -S --needed"}


def missing_libraries() -> list[str]:
    """Bibliothèques absentes. Sans elles, Qt s'arrête net, sans rien que Python puisse intercepter."""
    import ctypes

    def absent(name):
        try:
            ctypes.CDLL(name)
        except OSError:
            return True
        return False

    screen = _WAYLAND_PACKAGES if os.environ.get("WAYLAND_DISPLAY") else _X11_PACKAGES
    return [name for name in {**_LINUX_PACKAGES, **screen} if name != "tkinter" and absent(name)]


def linux_install_command(names) -> str:
    """Commande qui installe ces bibliothèques sur ce système, ou une chaîne vide s'il nous est inconnu."""
    known = {**_LINUX_PACKAGES, **_X11_PACKAGES, **_WAYLAND_PACKAGES}
    for column, (tool, command) in enumerate(_LINUX_INSTALL.items()):
        if shutil.which(tool):
            return " ".join([command, *dict.fromkeys(known[name][column] for name in names)])
    return ""


# ---------- Explorateur ----------
def open_in_system(path: Path) -> None:
    if _IS_WINDOWS:
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        if not shutil.which("xdg-open"):
            raise OSError(tr("commande « xdg-open » absente (paquet xdg-utils)"))
        subprocess.Popen(["xdg-open", str(path)])


def _show_in_file_manager(path: Path) -> bool:
    """Linux : Fichiers, Dolphin, Nemo… savent sélectionner un fichier quand on le leur demande par D-Bus."""
    try:
        done = subprocess.run(["gdbus", "call", "--session", "--timeout", "4", "--dest", "org.freedesktop.FileManager1",
                               "--object-path", "/org/freedesktop/FileManager1",
                               "--method", "org.freedesktop.FileManager1.ShowItems", f"['{path.as_uri()}']", ""],
                              capture_output=True, timeout=6)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def reveal(path: Path) -> None:
    """Ouvre le dossier du fichier, fichier sélectionné quand le système le permet."""
    path = Path(path)
    if _IS_WINDOWS and path.exists():
        # explorer attend /select,"chemin" d'un seul tenant : la mise entre guillemets
        # automatique de subprocess casse les chemins contenant une virgule ou une espace.
        subprocess.Popen(f'explorer /select,"{path}"')
    elif sys.platform == "darwin" and path.exists():
        subprocess.Popen(["open", "-R", str(path)])
    elif not (path.is_file() and _show_in_file_manager(path)):
        open_in_system(path if path.is_dir() else path.parent)
