# SHADOWSCAN

English | [Français](README.fr.md)

Tidies up a messy folder: SHADOWSCAN scans it, spots duplicates and misleading names, then suggests a destination for every file. You check, you move, and every move can be undone. In English or French.

Everything happens on your computer. Nothing is erased for good, nothing is overwritten, nothing is sent over the Internet.

![The welcome screen: the title in blocks, and a creature stepping out of its shadow](docs/en/home.png)

Every file is an object standing on the floor, and your mouse holds the light. [Watch the film](docs/en/film.mp4) (28 seconds).

![The suggested order: each folder in rows, the misleading name given away by its shadow](docs/en/tidied.png)

- The **height** of an object follows the file's size, its shape follows the file's type.
- Loose files lie in a **heap**. Files inside a folder stand in **rows**. When the suggestion arrives, the mess sorts itself out before your eyes, but nothing has moved on the disk yet.
- A **copy** floats and has no shadow.
- A **misleading name** looks like an ordinary file. Its shadow tells the truth.
- The **tab** in the top left corner has eyes. It follows the light, searches during a scan, squints at a misleading name and sleeps when you switch to another window.

## Install and run

**The easy way, on Windows:** download `SHADOWSCAN.exe` from the [latest release](https://github.com/DMK11-JellyFin/SHADOWSCAN/releases/latest) and double-click it. There is nothing to install. The program isn't signed, so SmartScreen may show a warning: click **More info**, then **Run anyway**.

**From the source code**, you need Python 3.10 or later, on Windows or Linux.

**On Windows:**

    pip install -r requirements-gui.txt
    python main.py --web

**On Ubuntu or Debian:**

    sudo apt install python3-venv python3-tk alsa-utils libnss3 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 \
        libxcb-shape0 libxkbcommon-x11-0 libxkbfile1
    python3 -m venv .venv
    .venv/bin/pip install -r requirements-gui.txt
    .venv/bin/python main.py --web

**On Fedora**, only the first line changes:

    sudo dnf install python3-tkinter alsa-lib nss xcb-util-cursor xcb-util-wm xcb-util-keysyms libxkbcommon-x11 libxkbfile

If a library is still missing, SHADOWSCAN names it and shows the command that installs it. In the commands below, write `.venv/bin/python` instead of `python`.

| To do this | Use this command |
|---|---|
| Open the interface | `python main.py --web` |
| Open it and scan right away | `python main.py --web --scan --folder <folder>` |
| Run without a console (Windows) | `pythonw shadowscan_app.py` |
| Write the reports only, no interface | `python main.py --folder <folder> --output <reports folder>` |
| Skip the search for duplicates | add `--no-hash` |
| Choose the language for this run | add `--lang en` or `--lang fr` |
| Open the old interface | `python main.py --gui` |

To get a standalone program on Windows, double-click `build_exe.bat`. The result is `SHADOWSCAN.exe`, in the same folder. It isn't signed, so Windows SmartScreen or an antivirus may warn you about it.

## Where files go

The menu at the bottom of the window offers two ways to tidy:

- **Tidy inside this folder** creates subfolders on the spot (Pictures, Videos, Invoices…).
- **Tidy into your Windows folders** ("your personal folders" on Linux) sends photos to your Pictures folder, videos to Videos, music to Music, and documents to Documents, sorted by subject. The confirmation shows the real path of each folder and points out the ones OneDrive uploads.

Existing folders are reused: if you already have a "Courses" folder, your coursework goes there.

## My folders

![The My folders window: Year 2 with one folder per class, and the number of files each one will get](docs/en/my-folders.png)

**My folders** makes the folders you want in Documents, Pictures, Videos or Music, up to four levels deep: "Year 2" with one folder per class, "Backups", "Travel"… Type a name and press `Enter` for the next one, or paste a list of classes, one per line. SHADOWSCAN creates the folders, then suggests them on every scan.

- A folder recognizes its own name and its initials: "Year 2" also finds `Y2`.
- Add the words your files really contain: "ospf, vlan" for Networks. The window shows how many files each folder will get as you type.
- A subject such as "classes" brings in the whole topic (homework, lectures, exams). The most precise folder wins, and a file that mentions two classes stays in the folder they share.
- With the local AI, `lab_pointers_malloc.pdf` can find "C programming" even though no word matches.
- A file already in one of these folders stays there, unless a folder inside it fits better. Removing a folder from the list deletes nothing.

## Copies

Click **Duplicates** to see only those, then **Move to Recycle Bin**. Each copy is shown next to the file that stays, and you untick the ones you want to keep. For a single copy, select it and press `Delete`. If SHADOWSCAN picked the wrong original, choose another one with **Keep as the original**.

Just before that, the two files are compared byte by byte: if either has changed since the scan, the copy stays where it is. You can restore a copy from the Recycle Bin (called Trash on Linux), and the space is freed when you empty it. Where there is no Recycle Bin (USB stick, network drive), SHADOWSCAN refuses rather than erase.

## Rules or local AI

**Rules** are instant. The extension decides for photos, videos, music, archives and programs. For a document, one unmistakable word is enough: "invoice", "resume", "homework", "prescription"…

**Local AI** adds an [Ollama](https://ollama.com) model for documents whose name takes some thought. It can't put a video in the wrong place, because it is never asked about videos. It chooses from a list of folders, first the subject, then one of [your folders](#my-folders), and sees each name twice, in a different order. If the two answers differ, SHADOWSCAN keeps the rule.

Recommended model: `lfm3:1.7b`, a 1.1 GB download, about 1.2 GB in memory, no graphics card needed.

    ollama pull lfm3:1.7b

SHADOWSCAN warns you if the chosen model needs more memory than you have left, and frees that memory one minute after use.

The model only receives file and folder names, never their content. An Ollama address that isn't on your own machine is refused, and so are "cloud" models, which Ollama runs on its own servers.

## What is guaranteed

- **Nothing is overwritten.** If a name is taken, the file becomes `name (1).ext`.
- **Nothing is erased for good.** Only identical copies can leave, to the Recycle Bin, and only when you ask.
- **Every move can be undone** from **History**, even after closing the app. Each move is written to disk before it happens, so a power cut in the middle can still be undone.
- **Misleading names are never moved by default.** `invoice.pdf.exe`, an extension pushed out of sight by spaces, or a character that reverses the name are all flagged.
- **Projects stay whole.** A folder that contains `.git`, `package.json`, `.sln`… is left alone.
- **System folders are refused**: Windows, Program Files, AppData, `/usr`, `/etc`, the root of a drive.
- **OneDrive "online-only" files are not downloaded** to look for duplicates.

By default, only files placed directly in the folder are tidied. You can include subfolders in **Settings**.

## Language

SHADOWSCAN opens in French on a French computer, and in English on any other. The **FR** or **EN** button in the top right corner switches language without scanning again, and your choice is remembered. To follow the computer again, go to **Settings**.

New folders follow the language: "Factures" becomes "Invoices". A folder already created in the other language is reused, and French file names are still recognised in English.

## A light scene

The scene is drawn by the graphics card, with no external library. Measured on a Ryzen 3 7320U with 27 and then 60,000 files: 60 frames per second, 2 to 4% of the processor at rest, about 500 MB of memory for the whole app (800 MB with 60,000 files), part of which Windows takes back when it runs short. The scene slows down when another window is active and stops after a minute without movement.

Without a usable graphics card, the list takes over and everything still works. If your system asks for less animation, objects change place without moving.

![The same view in the light theme](docs/en/light.png)

## Keyboard and mouse

`/` filter, `↑` `↓` browse, `Shift` extend the selection, `Space` tick, `Enter` change the destination, `Delete` move a copy to the Recycle Bin, `Ctrl+A` select all, `F5` scan again.

With the mouse, click a file's destination in the list, then a folder on the floor. You can also type the name of a new folder.

## Reports and logs

**Export** writes `inventory.csv`, `duplicates.csv`, `suspicious_files.csv`, `scan_errors.csv` and `summary.json`. With an interface, they go to `Documents\SHADOWSCAN\reports`, and the undo logs to its `journals` subfolder. If the app doesn't start, look at `Documents\SHADOWSCAN\erreur.log`.

## Develop

    python -X utf8 -m unittest discover -s tests
    ruff check .

    main.py              command line, starts the interfaces
    shadowscan_app.py    entry point of the program (.exe)
    src/scanner.py       inventory and SHA-256 fingerprints
    src/analyzer.py      duplicates and misleading names
    src/organizer.py     plan, local AI, moves, logs, undo
    src/shelves.py       "My folders": which file belongs in which one
    src/trash.py         sends copies to the Recycle Bin
    src/reporter.py      CSV and JSON reports
    src/i18n.py          choice of language
    src/lang_en.py       English texts, words and AI instructions
    src/system.py        personal folders, theme, memory, settings
    src/webapi.py        bridge between Python and the page
    src/titlebar*.py     title bar: Windows, then Linux (Qt)
    src/blank_window.py  reopens a window left blank by the graphics driver (Linux)
    src/webui/           the page: HTML, CSS, JavaScript, fonts
    src/webui/scene.js   the three-dimensional scene (WebGL 2)
    src/gui.py           old interface (CustomTkinter)

The French text written in the code is the key. To add a language, copy `src/lang_en.py`, translate it and register it in `LANGUAGES` in `src/i18n.py`: the tests report every text you missed.

The fonts [Atkinson Hyperlegible Next](src/webui/fonts/OFL.txt) and [Dela Gothic One](src/webui/fonts/OFL-dela-gothic.txt) are distributed under the SIL OFL 1.1 license. The first one is used for file names because it keeps `l`, `I`, `1`, `0` and `O` apart, which matters when a file name is trying to fool you.
