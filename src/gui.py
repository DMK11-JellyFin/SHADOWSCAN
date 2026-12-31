# Python 3.10+ | SHADOWSCAN GUI (CustomTkinter). Scan en lecture seule ; le rangement (page « Rangement »)
# déplace seulement après validation, sans jamais supprimer ni écraser, et reste annulable.
# Dépendance : pip install customtkinter
from __future__ import annotations

import sys
import threading
import time
import tkinter as tk
from collections import defaultdict
from pathlib import Path
from tkinter import ttk

import customtkinter as ctk

from src import organizer
from src.analyzer import analyze_files
from src.i18n import describe, mark, tr
from src.reporter import write_reports
from src.scanner import scan_directory
from src.system import CAT_LABELS, data_dir, journal_dirs, open_in_system
from src.system import reveal as reveal_in_explorer

FONT = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
MONO = "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"
REPORT_FILES = ["inventory.csv", "duplicates.csv", "suspicious_files.csv", "scan_errors.csv", "summary.json"]
DONUT_COLORS = ["#4e79a7", "#f28e2b", "#59a14f", "#e15759", "#76b7b2", "#edc948", "#b07aa1", "#9c755f", "#bab0ac"]
SPINNER = "⠋⠙⠚⠞⠖⠦⠴⠲⠳⠏"  # animation discrète pendant les tâches de fond

# (clair, sombre)
PAL = {
    "bg": ("#f3f3f3", "#1f2023"),
    "side": ("#ebebeb", "#272a2e"),
    "card": ("#ffffff", "#2b2e33"),
    "card2": ("#eaeaea", "#363a40"),
    "border": ("#dcdcdc", "#41454c"),
    "text": ("#1f1f1f", "#e8e8e8"),
    "muted": ("#666666", "#a0a4ab"),
    "accent": ("#0067c0", "#0f78d4"),
    "accent_h": ("#005aa8", "#2b88dc"),
    "danger": ("#c42b1c", "#c9392c"),
    "danger_h": ("#a82418", "#b02e22"),
    "ok": ("#107c41", "#1e8a4c"),
    "warn": ("#9d5d00", "#d9a032"),
}


def col(name):
    return PAL[name]


def cur(name):
    return PAL[name][1 if ctk.get_appearance_mode() == "Dark" else 0]


# ---------- Logique pure (testable sans interface) ----------
def format_size(num: int) -> str:
    size = float(num)
    for unit in ("o", "Ko", "Mo", "Go", "To"):
        if size < 1024 or unit == "To":
            return f"{int(size)} {tr(unit)}" if unit == "o" else f"{size:.1f} {tr(unit)}"
        size /= 1024
    return f"{num} {tr('o')}"


def format_duration(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60:02d}:{s % 60:02d}"


def filter_records(records, query: str = "", category: str = "Toutes"):
    query = query.strip().lower()
    result = []
    for rec in records:
        if category not in ("Toutes", tr("Toutes")) and rec["category"] != category:
            continue
        if query and query not in rec["name"].lower() and query not in rec["path"].lower() \
                and query not in rec["sha256"].lower():
            continue
        result.append(rec)
    return result


def duplicate_waste(group, size_by_path) -> int:
    """Espace récupérable théorique : (n-1) copies."""
    sizes = [size_by_path.get(p, 0) for p in group["paths"]]
    return sum(sizes) - (max(sizes) if sizes else 0)


# ---------- Widgets ----------
class Card(ctk.CTkFrame):
    def __init__(self, master, **kw):
        kw.setdefault("fg_color", col("card"))
        kw.setdefault("corner_radius", 6)
        kw.setdefault("border_width", 1)
        kw.setdefault("border_color", col("border"))
        super().__init__(master, **kw)


class StatCard(Card):
    def __init__(self, master, title, color):
        super().__init__(master)
        self.var = tk.StringVar(value="—")
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(side="left", fill="both", expand=True, padx=14, pady=10)
        ctk.CTkLabel(box, text=title, font=ctk.CTkFont(size=12), text_color=col("muted")).pack(anchor="w")
        ctk.CTkLabel(box, textvariable=self.var, font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=col("text")).pack(anchor="w")


class TablePage(ctk.CTkFrame):
    """Page avec titre, barre d'outils optionnelle et tableau stylé."""

    def __init__(self, master, app, title, subtitle, columns, widths, path_col=None, multi=False,
                 filters=False, sortable=True, empty_text=None, on_select=None):
        super().__init__(master, fg_color="transparent")
        self.app, self.path_col, self.multi, self.empty_text = app, path_col, multi, (
            empty_text or tr("Aucune donnée. Lance un scan."))
        self.on_select_cb = on_select
        self._sort_state = {}
        self.search_var = tk.StringVar()
        self.category_var = tk.StringVar(value=tr("Toutes"))
        self.on_filter = None

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(head, text=title, font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w")
        self.subtitle = ctk.CTkLabel(head, text=subtitle, text_color=col("muted"), justify="left")
        self.subtitle.pack(anchor="w")

        if filters:
            bar = ctk.CTkFrame(self, fg_color="transparent")
            bar.pack(fill="x", pady=(0, 10))
            self.search = ctk.CTkEntry(bar, textvariable=self.search_var, width=360, height=36, corner_radius=5,
                                       placeholder_text=tr("Rechercher un nom, un chemin ou un SHA-256…"))
            self.search.pack(side="left")
            self.cat_menu = ctk.CTkOptionMenu(bar, variable=self.category_var, values=[tr("Toutes")], width=170,
                                              height=36, corner_radius=5, fg_color=col("card2"),
                                              button_color=col("card2"), button_hover_color=col("border"),
                                              text_color=col("text"),
                                              command=lambda _v: self.on_filter and self.on_filter())
            self.cat_menu.pack(side="left", padx=10)
            self.count_label = ctk.CTkLabel(bar, text="", text_color=col("muted"))
            self.count_label.pack(side="right")
            self._debounce = None
            self.search_var.trace_add("write", self._on_search)

        card = Card(self)
        card.pack(fill="both", expand=True)
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=6, pady=6)
        self.tree = ttk.Treeview(inner, columns=[c[0] for c in columns], show="headings", style="SS.Treeview")
        for (cid, head_text), width in zip(columns, widths, strict=True):
            self.tree.heading(cid, text=head_text, anchor="w",
                              command=(lambda c=cid: self._sort_by(c)) if sortable else None)
            self.tree.column(cid, width=width, anchor="w")
        vsb = ctk.CTkScrollbar(inner, command=self.tree.yview)
        hsb = ctk.CTkScrollbar(inner, orientation="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        inner.rowconfigure(0, weight=1)
        inner.columnconfigure(0, weight=1)
        self.empty_label = ctk.CTkLabel(inner, text=self.empty_text, text_color=col("muted"),
                                        font=ctk.CTkFont(size=14))
        self.empty_label.place(relx=0.5, rely=0.45, anchor="center")

        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label=tr("Afficher dans l'Explorateur"), command=self._reveal)
        self.menu.add_command(label=tr("Copier le chemin"), command=self._copy)
        self.tree.bind("<Button-3>", self._popup)
        self.tree.bind("<Double-1>", lambda _e: self._reveal())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.on_select_cb and self.on_select_cb(self))
        self.row_data = {}

    def _on_search(self, *_):
        if self._debounce:
            self.after_cancel(self._debounce)
        self._debounce = self.after(250, lambda: self.on_filter and self.on_filter())

    def clear(self):
        self.tree.delete(*self.tree.get_children())
        self.row_data = {}

    def add(self, values, data=None, tags=()):
        n = len(self.tree.get_children(""))
        iid = self.tree.insert("", "end", values=values, tags=("odd" if n % 2 else "even", *tags))
        if data is not None:
            self.row_data[iid] = data
        return iid

    def finish(self, empty_text=None):
        if self.tree.get_children(""):
            self.empty_label.place_forget()
        else:
            self.empty_label.configure(text=empty_text or self.empty_text)
            self.empty_label.place(relx=0.5, rely=0.45, anchor="center")

    def selected_paths(self):
        sel = self.tree.selection()
        if not sel or self.path_col is None:
            return []
        if self.multi:  # la liste d'origine, pas le texte affiché : un nom peut contenir « | »
            return list(self.row_data.get(sel[0], []))
        return [str(self.tree.item(sel[0], "values")[self.path_col])]

    def _popup(self, event):
        row = self.tree.identify_row(event.y)
        if row and self.path_col is not None:
            self.tree.selection_set(row)
            self.menu.tk_popup(event.x_root, event.y_root)

    def _reveal(self):
        p = self.selected_paths()
        if p:
            self.app.safe(lambda: reveal_in_explorer(Path(p[0])))

    def _copy(self):
        p = self.selected_paths()
        if p:
            self.clipboard_clear()
            self.clipboard_append("\n".join(p))
            self.app.toast(tr("Chemin copié"))

    def _sort_by(self, col_id):
        reverse = self._sort_state.get(col_id, False)
        rows = [(self.tree.set(k, col_id), k) for k in self.tree.get_children("")]

        def key(item):
            v = item[0]
            head = v.replace("…", "").split(" ")[0].replace(",", ".")
            try:
                mult = {tr(u): 1024 ** n for n, u in enumerate(("o", "Ko", "Mo", "Go", "To"))}.get(v.split(" ")[-1], 1)
                return (0, float(head) * mult, v.lower())
            except ValueError:
                return (1, 0, v.lower())

        rows.sort(key=key, reverse=reverse)
        for i, (_, k) in enumerate(rows):
            extra = [t for t in self.tree.item(k, "tags") if t not in ("odd", "even")]
            self.tree.move(k, "", i)
            self.tree.item(k, tags=("odd" if i % 2 else "even", *extra))
        self._sort_state[col_id] = not reverse


class FolderDialog(ctk.CTkToplevel):
    """Popup « Changer le dossier » dans le thème de l'app.

    Remplace tkinter.simpledialog (fenêtre blanche, hors thème).
    Entrée = valider, Échap = annuler. Le nom est validé dans la popup.
    ``result`` vaut le dossier nettoyé, ou None si annulé.
    """

    def __init__(self, parent, current: str, count: int):
        super().__init__(parent)
        self.title(tr("Changer le dossier"))
        self.resizable(False, False)
        self.result = None
        w, h = 430, 215
        try:
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            x, y = px + max((pw - w) // 2, 0), py + max((ph - h) // 2, 0)
        except tk.TclError:
            x, y = 100, 100
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.configure(fg_color=cur("card"))
        self.transient(parent)
        self.grab_set()

        ctk.CTkLabel(self, text=tr("Changer le dossier"), font=ctk.CTkFont(size=15, weight="bold")
                     ).pack(anchor="w", padx=20, pady=(18, 2))
        ctk.CTkLabel(self, text=tr("{n} fichier(s) sélectionné(s)", n=count), text_color=col("muted")
                     ).pack(anchor="w", padx=20)
        self.var = tk.StringVar(value=current)
        entry = ctk.CTkEntry(self, textvariable=self.var, height=36, corner_radius=5,
                             placeholder_text=tr("Nouveau dossier (ex. Cours/Réseaux)"))
        entry.pack(fill="x", padx=20, pady=(14, 4))
        entry.focus_set()
        entry.select_range(0, "end")
        self.error = ctk.CTkLabel(self, text="", text_color=col("danger"), font=ctk.CTkFont(size=12))
        self.error.pack(anchor="w", padx=20)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(10, 0))
        ctk.CTkButton(row, text=tr("Annuler"), width=100, height=34, corner_radius=5, fg_color=col("card2"),
                      hover_color=col("border"), text_color=col("text"), command=self._cancel
                      ).pack(side="right")
        ctk.CTkButton(row, text=tr("Valider"), width=100, height=34, corner_radius=5, fg_color=col("accent"),
                      hover_color=col("accent_h"), command=self._ok
                      ).pack(side="right", padx=(0, 8))
        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

    def _ok(self):
        folder = organizer.sanitize_folder(self.var.get())
        if not folder:
            self.error.configure(text=tr("Nom de dossier invalide."))
            return
        self.result = folder
        self.destroy()

    def _cancel(self):
        self.result = None
        self.destroy()


class MessageDialog(ctk.CTkToplevel):
    """Popup info / avertissement / erreur / confirmation dans le thème de l'app.

    Remplace tkinter.messagebox (fenêtre grise hors thème, surtout sous Linux).
    ``result`` vaut True si l'action est confirmée, False sinon.
    """

    KINDS = {
        "info": ("accent", "i"),
        "warning": ("warn", "!"),
        "error": ("danger", "✕"),
        "confirm": ("accent", "?"),
    }

    def __init__(self, parent, kind, message, confirm_text=None, danger=False):
        super().__init__(parent)
        self.title("SHADOWSCAN")
        self.resizable(False, False)
        self.result = False
        self.configure(fg_color=cur("card"))
        color_name, glyph = self.KINDS[kind]
        if danger:
            color_name = "danger"

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=20, pady=(18, 0))
        icon = tk.Canvas(body, width=40, height=40, highlightthickness=0, bg=cur("card"))
        icon.create_oval(2, 2, 38, 38, fill=cur(color_name), outline="")
        icon.create_text(20, 20, text=glyph, fill="white", font=(FONT, 17, "bold"))
        icon.pack(side="left", anchor="n")
        ctk.CTkLabel(body, text=message, justify="left", anchor="w", wraplength=370,
                     font=ctk.CTkFont(size=13)).pack(side="left", anchor="n", padx=(14, 0))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(16, 18))
        if kind == "confirm":
            ctk.CTkButton(row, text=tr("Annuler"), width=100, height=34, corner_radius=5,
                          fg_color=col("card2"), hover_color=col("border"),
                          text_color=col("text"), command=self._cancel).pack(side="right")
            ctk.CTkButton(row, text=confirm_text or tr("Oui"), width=140, height=34, corner_radius=5,
                          fg_color=col("danger" if danger else "accent"),
                          hover_color=col("danger_h" if danger else "accent_h"),
                          command=self._ok).pack(side="right", padx=(0, 8))
        else:
            ctk.CTkButton(row, text="OK", width=100, height=34, corner_radius=5,
                          fg_color=col("accent"), hover_color=col("accent_h"),
                          command=self._ok).pack(side="right")

        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.transient(parent)
        self._center(parent)
        self.grab_set()
        self.focus_set()

    def _center(self, parent):
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        try:
            x = parent.winfo_rootx() + max((parent.winfo_width() - w) // 2, 0)
            y = parent.winfo_rooty() + max((parent.winfo_height() - h) // 2, 0)
        except tk.TclError:
            x, y = 100, 100
        self.geometry(f"+{x}+{y}")

    def _ok(self):
        self.result = True
        self.destroy()

    def _cancel(self):
        self.result = False
        self.destroy()


def notify(parent, kind, message):
    """Affiche une popup thématisée (info / warning / error) et attend sa fermeture."""
    dlg = MessageDialog(parent, kind, message)
    parent.wait_window(dlg)


def confirm(parent, message, confirm_text=None, danger=False):
    """Popup de confirmation thématisée. True si l'action est confirmée."""
    dlg = MessageDialog(parent, "confirm", message, confirm_text=confirm_text, danger=danger)
    parent.wait_window(dlg)
    return dlg.result


class DirPickerDialog(ctk.CTkToplevel):
    """Sélecteur de dossier dans le thème de l'app.

    Remplace tkinter.filedialog.askdirectory (fenêtre grise hors thème).
    Clic sur un dossier = y entrer ; « Choisir ce dossier » valide le dossier
    affiché. ``result`` vaut le chemin choisi, ou None si annulé.
    """

    def __init__(self, parent, initial):
        super().__init__(parent)
        self.title(tr("Choisir un dossier"))
        self.result = None
        self.current = self._valid_dir(initial)
        self.show_hidden = tk.BooleanVar(value=False)
        w, h = 580, 540
        try:
            x = parent.winfo_rootx() + max((parent.winfo_width() - w) // 2, 0)
            y = parent.winfo_rooty() + max((parent.winfo_height() - h) // 2, 0)
        except tk.TclError:
            x, y = 100, 100
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(460, 420)
        self.configure(fg_color=cur("card"))
        self.transient(parent)
        self.grab_set()

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(14, 8))
        ghost = {"height": 34, "corner_radius": 5, "fg_color": col("card2"),
                 "hover_color": col("border"), "text_color": col("text")}
        ctk.CTkButton(top, text="↑", width=38, command=self._up, **ghost).pack(side="left")
        ctk.CTkButton(top, text=tr("Accueil"), width=84, command=lambda: self._go(Path.home()),
                      **ghost).pack(side="left", padx=(6, 0))
        self.path_var = tk.StringVar(value=str(self.current))
        entry = ctk.CTkEntry(top, textvariable=self.path_var, height=34, corner_radius=5,
                             font=ctk.CTkFont(family=MONO, size=12))
        entry.pack(side="left", fill="x", expand=True, padx=(6, 0))
        entry.bind("<Return>", lambda _e: self._go(Path(self.path_var.get()).expanduser()))

        self.list_frame = ctk.CTkScrollableFrame(
            self, fg_color=col("bg"), corner_radius=6, border_width=1, border_color=col("border"))
        self.list_frame.pack(fill="both", expand=True, padx=16)
        self.error = ctk.CTkLabel(self, text="", text_color=col("danger"),
                                  font=ctk.CTkFont(size=12))
        self.error.pack(anchor="w", padx=16, pady=(4, 0))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(6, 16))
        ctk.CTkCheckBox(row, text=tr("Dossiers cachés"), variable=self.show_hidden,
                        command=self._refresh, checkbox_width=18, checkbox_height=18,
                        font=ctk.CTkFont(size=12)).pack(side="left")
        ctk.CTkButton(row, text=tr("Annuler"), width=100, height=34, corner_radius=5,
                      fg_color=col("card2"), hover_color=col("border"),
                      text_color=col("text"), command=self._cancel).pack(side="right")
        ctk.CTkButton(row, text=tr("Choisir ce dossier"), width=160, height=34, corner_radius=5,
                      fg_color=col("accent"), hover_color=col("accent_h"),
                      command=self._ok).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self._refresh()

    @staticmethod
    def _valid_dir(initial) -> Path:
        path = Path(initial).expanduser() if initial else Path.home()
        while not path.is_dir() and path.parent != path:
            path = path.parent
        return path if path.is_dir() else Path.home()

    def _go(self, path: Path):
        if path.is_dir():
            self.current = path
            self.path_var.set(str(path))
            self._refresh()
        else:
            self.error.configure(text=tr("Dossier introuvable : {path}", path=path))

    def _up(self):
        if self.current.parent != self.current:
            self._go(self.current.parent)

    def _refresh(self):
        for child in self.list_frame.winfo_children():
            child.destroy()
        self.error.configure(text="")
        try:
            entries = [e for e in self.current.iterdir() if e.is_dir()]
        except OSError as exc:
            self.error.configure(text=tr("Dossier illisible : {reason}", reason=tr(describe(exc))))
            return
        if not self.show_hidden.get():
            entries = [e for e in entries if not e.name.startswith(".")]
        entries.sort(key=lambda e: e.name.lower())
        if not entries:
            ctk.CTkLabel(self.list_frame, text=tr("Aucun sous-dossier"), text_color=col("muted")
                         ).pack(pady=16)
            return
        for entry in entries:
            ctk.CTkButton(self.list_frame, text=entry.name, anchor="w", height=32,
                          corner_radius=4, fg_color="transparent", hover_color=col("card2"),
                          text_color=col("text"), font=ctk.CTkFont(size=13),
                          command=lambda p=entry: self._go(p)).pack(fill="x", padx=4, pady=1)

    def _ok(self):
        self.result = self.current
        self.destroy()

    def _cancel(self):
        self.result = None
        self.destroy()


def pick_directory(parent, initial) -> str:
    """Sélecteur de dossier thématisé. Chemin choisi, ou \"\" si annulé."""
    dlg = DirPickerDialog(parent, initial)
    parent.wait_window(dlg)
    return str(dlg.result) if dlg.result else ""


# ---------- Application ----------
class ShadowScanApp(ctk.CTk):
    PAGES = [("dashboard", mark("Tableau de bord")), ("files", mark("Fichiers")), ("dups", mark("Doublons")),
             ("sus", mark("Suspects")), ("errs", mark("Erreurs")), ("org", mark("Rangement")),
             ("reports", mark("Rapports"))]

    def __init__(self, folder, output, calculate_hash=True, autoscan=False):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        super().__init__(fg_color=col("bg"))
        self.title("SHADOWSCAN")
        self.geometry("1240x760")
        self.minsize(1020, 640)
        self._set_icon()

        self.folder_var = tk.StringVar(value=str(Path(folder).expanduser()))
        self.output_var = tk.StringVar(value=str(Path(output).expanduser()))
        self.hash_var = tk.BooleanVar(value=calculate_hash)

        self.records, self.errors, self.analysis = [], [], None
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.scanning = False
        self.result = None
        self.donut_progress = 1.0
        self._toast_job = None
        self.live = self._new_live()

        # rangement (IA locale)
        self.org_url_var = tk.StringVar(value=organizer.DEFAULT_URL)
        self.org_model_var = tk.StringVar(value="")
        self.org_ai_var = tk.BooleanVar(value=True)
        self.org_sub_var = tk.BooleanVar(value=False)
        self.org_moves, self.org_root, self.org_state = [], None, None
        self.org_stop = threading.Event()
        self.org_busy = False
        self._models_loaded = False
        self._spin_idx = 0

        self._style_tree()
        self._build_layout()
        self.show("dashboard")
        self.bind("<F5>", lambda _e: self.toggle_scan())
        self.bind("<Control-f>", lambda _e: (self.show("files"), self.files_page.search.focus_set()))
        if autoscan:
            self.after(300, self.start_scan)

    def _set_icon(self):
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        ico = base / "assets" / "shadowscan.ico"
        if sys.platform.startswith("win") and ico.is_file():
            # CustomTkinter remet son icône par défaut après ~200 ms : on pose la nôtre après.
            self.after(300, lambda: self.iconbitmap(str(ico)))

    # --- état ---
    @staticmethod
    def _new_live():
        return {"count": 0, "size": 0, "errors": 0, "cats": defaultdict(int), "path": "", "top": [],
                "start": time.monotonic()}

    # --- style des tableaux (ttk) ---
    def _style_tree(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("SS.Treeview", background=cur("card"), fieldbackground=cur("card"), foreground=cur("text"),
                     rowheight=30, borderwidth=0, font=(FONT, 10))
        st.map("SS.Treeview", background=[("selected", cur("accent"))], foreground=[("selected", "#ffffff")])
        st.configure("SS.Treeview.Heading", background=cur("card2"), foreground=cur("muted"), relief="flat",
                     font=(FONT, 9, "bold"), padding=(8, 8), borderwidth=0)
        st.map("SS.Treeview.Heading", background=[("active", cur("border"))])
        st.layout("SS.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    def _tag_trees(self):
        for page in (self.files_page, self.dups_page, self.sus_page, self.errs_page, self.org_page):
            page.tree.tag_configure("odd", background=cur("card"))
            page.tree.tag_configure("even", background=cur("card"))
            alt = "#30333a" if ctk.get_appearance_mode() == "Dark" else "#f6f6f6"
            page.tree.tag_configure("odd", background=alt)
            # Couleur de la source dans le tableau de rangement (ligne entière).
            page.tree.tag_configure("src-IA", foreground=cur("accent_h"))
            page.tree.tag_configure("src-Règle", foreground=cur("muted"))
            page.tree.tag_configure("src-Manuel", foreground=cur("ok"))

    # --- layout ---
    def _build_layout(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        side = ctk.CTkFrame(self, width=220, corner_radius=0, fg_color=col("side"))
        side.grid(row=0, column=0, sticky="nsw")
        side.grid_propagate(False)
        logo = ctk.CTkFrame(side, fg_color="transparent")
        logo.pack(fill="x", padx=20, pady=(26, 22))
        ctk.CTkLabel(logo, text="SHADOWSCAN", font=ctk.CTkFont(size=16, weight="bold")).pack(side="left")

        self.nav = {}
        for key, label in self.PAGES:
            btn = ctk.CTkButton(side, text=tr(label), anchor="w", height=36, corner_radius=5,
                                fg_color="transparent", hover_color=col("card2"), text_color=col("muted"),
                                font=ctk.CTkFont(size=13), command=lambda k=key: self.show(k))
            btn.pack(fill="x", padx=12, pady=2)
            self.nav[key] = btn

        bottom = ctk.CTkFrame(side, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", padx=20, pady=20)
        ctk.CTkLabel(bottom, text=tr("Aucun fichier n'est supprimé"), text_color=col("muted"),
                     font=ctk.CTkFont(size=11)).pack(anchor="w", pady=(0, 10))
        self.theme_switch = ctk.CTkSwitch(bottom, text=tr("Mode clair"), command=self._toggle_theme,
                                          progress_color=col("accent"))
        self.theme_switch.pack(anchor="w")

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=26, pady=22)
        self.content.rowconfigure(0, weight=1)
        self.content.columnconfigure(0, weight=1)

        self.pages = {}
        self._build_dashboard()
        self.files_page = TablePage(
            self.content, self, tr("Fichiers"), tr("Double-clic : afficher dans l'Explorateur."),
            [("name", tr("Nom")), ("cat", tr("Catégorie")), ("size", tr("Taille")), ("mod", tr("Modifié (UTC)")),
             ("path", tr("Chemin"))],
            [250, 110, 90, 150, 560], path_col=4, filters=True)
        self.files_page.on_filter = self.refresh_files
        self.dups_page = TablePage(
            self.content, self, tr("Doublons"),
            tr("Fichiers au contenu identique (SHA-256), triés par espace récupérable."),
            [("copies", tr("Copies")), ("waste", tr("Récupérable")), ("sha", "SHA-256"), ("paths", tr("Chemins"))],
            [70, 120, 160, 700], path_col=3, multi=True, empty_text=tr("Aucun doublon détecté."),
            on_select=self._show_dup_detail)
        self.sus_page = TablePage(
            self.content, self, tr("Fichiers suspects"),
            tr("Double extension trompeuse (ex. facture.pdf.exe). Ne les ouvre pas."),
            [("name", tr("Nom")), ("size", tr("Taille")), ("mod", tr("Modifié (UTC)")), ("path", tr("Chemin"))],
            [280, 90, 150, 600], path_col=3, empty_text=tr("Aucun nom suspect."))
        self.errs_page = TablePage(
            self.content, self, tr("Erreurs de scan"), tr("Fichiers illisibles (droits, fichiers verrouillés…)."),
            [("path", tr("Chemin")), ("error", tr("Erreur"))], [520, 520], empty_text=tr("Aucune erreur."))
        self._build_dup_detail()
        self._build_organizer()
        self._build_reports()
        for key, page in (("files", self.files_page), ("dups", self.dups_page), ("sus", self.sus_page),
                          ("errs", self.errs_page), ("org", self.org_page)):
            self.pages[key] = page
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")
        self._tag_trees()

        self.toast_label = ctk.CTkLabel(self, text="", fg_color=col("accent"), text_color="#ffffff",
                                        corner_radius=5, font=ctk.CTkFont(size=12, weight="bold"),
                                        padx=14, pady=6)

    def _build_dashboard(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self.pages["dashboard"] = page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(3, weight=1)

        head = ctk.CTkFrame(page, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        ctk.CTkLabel(head, text=tr("Tableau de bord"), font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w")
        self.dash_sub = ctk.CTkLabel(head, text=tr("Inventaire d'un dossier, doublons et noms suspects."),
                                     text_color=col("muted"))
        self.dash_sub.pack(anchor="w")

        # Zone de scan
        hero = Card(page)
        hero.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        r1 = ctk.CTkFrame(hero, fg_color="transparent")
        r1.pack(fill="x", padx=18, pady=(16, 6))
        self.folder_entry = ctk.CTkEntry(r1, textvariable=self.folder_var, height=40, corner_radius=5,
                                         placeholder_text=tr("Dossier à analyser"))
        self.folder_entry.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(r1, text=tr("Parcourir…"), width=110, height=40, corner_radius=5, fg_color=col("card2"),
                      hover_color=col("border"), text_color=col("text"), command=self._choose_folder
                      ).pack(side="left", padx=(10, 0))
        self.scan_btn = ctk.CTkButton(r1, text=tr("Lancer le scan"), width=170, height=40, corner_radius=5,
                                      font=ctk.CTkFont(size=14, weight="bold"), fg_color=col("accent"),
                                      hover_color=col("accent_h"), command=self.toggle_scan)
        self.scan_btn.pack(side="left", padx=(10, 0))

        r2 = ctk.CTkFrame(hero, fg_color="transparent")
        r2.pack(fill="x", padx=18, pady=(0, 8))
        ctk.CTkLabel(r2, text=tr("Accès rapide :"), text_color=col("muted")).pack(side="left", padx=(0, 8))
        for label, sub in ((tr("Téléchargements"), "Downloads"), ("Documents", "Documents"),
                           (tr("Bureau"), "Desktop"), (tr("Dossier personnel"), "")):
            ctk.CTkButton(r2, text=label, height=28, corner_radius=5, width=10, fg_color="transparent",
                          border_width=1, border_color=col("border"), hover_color=col("card2"),
                          text_color=col("text"), font=ctk.CTkFont(size=12),
                          command=lambda s=sub: self.folder_var.set(str(Path.home() / s) if s else str(Path.home()))
                          ).pack(side="left", padx=3)
        ctk.CTkCheckBox(r2, text=tr("Calculer SHA-256 (doublons)"), variable=self.hash_var, checkbox_height=20,
                        checkbox_width=20, fg_color=col("accent"), hover_color=col("accent_h")
                        ).pack(side="right")

        r3 = ctk.CTkFrame(hero, fg_color="transparent")
        r3.pack(fill="x", padx=18, pady=(2, 16))
        self.progress = ctk.CTkProgressBar(r3, height=6, progress_color=col("accent"), fg_color=col("card2"),
                                           mode="determinate")
        self.progress.set(0)
        self.progress.pack(fill="x")
        self.ticker = ctk.CTkLabel(r3, text=tr("Prêt. F5 pour lancer le scan."),
                                   text_color=col("muted"), anchor="w", font=ctk.CTkFont(size=12))
        self.ticker.pack(fill="x", pady=(6, 0))

        # Cartes
        cards = ctk.CTkFrame(page, fg_color="transparent")
        cards.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        self.stats = {}
        for i, (key, title, color) in enumerate([
                ("files", tr("Fichiers"), "#7c6cff"), ("size", tr("Taille totale"), "#22d3ee"),
                ("dups", tr("Groupes de doublons"), "#f59e0b"), ("sus", tr("Noms suspects"), "#ef4444"),
                ("errs", tr("Erreurs"), "#94a3b8")]):
            card = StatCard(cards, title, color)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))
            cards.columnconfigure(i, weight=1, uniform="stat")
            self.stats[key] = card

        # Graphiques
        charts = ctk.CTkFrame(page, fg_color="transparent")
        charts.grid(row=3, column=0, sticky="nsew")
        charts.columnconfigure(0, weight=3, uniform="ch")
        charts.columnconfigure(1, weight=2, uniform="ch")
        charts.rowconfigure(0, weight=1)
        c1 = Card(charts)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        ctk.CTkLabel(c1, text=tr("Répartition par catégorie"), font=ctk.CTkFont(size=14, weight="bold")
                     ).pack(anchor="w", padx=18, pady=(14, 0))
        self.donut = tk.Canvas(c1, highlightthickness=0, bg=cur("card"))
        self.donut.pack(fill="both", expand=True, padx=10, pady=8)
        self.donut.bind("<Configure>", lambda _e: self.draw_donut())
        c2 = Card(charts)
        c2.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        ctk.CTkLabel(c2, text=tr("Plus gros fichiers"), font=ctk.CTkFont(size=14, weight="bold")
                     ).pack(anchor="w", padx=18, pady=(14, 0))
        self.topc = tk.Canvas(c2, highlightthickness=0, bg=cur("card"))
        self.topc.pack(fill="both", expand=True, padx=10, pady=8)
        self.topc.bind("<Configure>", lambda _e: self.draw_top())

    def _build_dup_detail(self):
        # panneau de détail sous le tableau des doublons
        self.dups_page.pack_propagate(True)
        self.dup_detail = ctk.CTkTextbox(self.dups_page, height=110, corner_radius=5, fg_color=col("card"),
                                         border_width=1, border_color=col("border"), text_color=col("text"),
                                         font=ctk.CTkFont(family=MONO, size=12))
        self.dup_detail.pack(fill="x", pady=(10, 0))
        self.dup_detail.insert("1.0", tr("Sélectionne un groupe pour voir tous ses chemins."))
        self.dup_detail.configure(state="disabled")

    def _show_dup_detail(self, page):
        paths = page.selected_paths()
        self.dup_detail.configure(state="normal")
        self.dup_detail.delete("1.0", "end")
        self.dup_detail.insert("1.0", "\n".join(paths) if paths else "")
        self.dup_detail.configure(state="disabled")

    def _build_reports(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self.pages["reports"] = page
        ctk.CTkLabel(page, text=tr("Rapports"), font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(page, text=tr("Exportés automatiquement à la fin de chaque scan."), text_color=col("muted")
                     ).pack(anchor="w", pady=(0, 14))
        card = Card(page)
        card.pack(fill="x")
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=16)
        ctk.CTkEntry(row, textvariable=self.output_var, height=40, corner_radius=5).pack(side="left", fill="x",
                                                                                         expand=True)
        for text, cmd in ((tr("Parcourir…"), self._choose_output), (tr("Ouvrir le dossier"), self._open_report_dir),
                          (tr("Réexporter"), lambda: self.export_reports())):
            ctk.CTkButton(row, text=text, height=40, corner_radius=5, fg_color=col("card2"),
                          hover_color=col("border"), text_color=col("text"), command=cmd).pack(side="left",
                                                                                              padx=(10, 0))
        self.report_rows = {}
        lst = Card(page)
        lst.pack(fill="x", pady=(14, 0))
        for name in REPORT_FILES:
            r = ctk.CTkFrame(lst, fg_color="transparent")
            r.pack(fill="x", padx=18, pady=6)
            ctk.CTkLabel(r, text=name, font=ctk.CTkFont(size=13, weight="bold"), width=200, anchor="w"
                         ).pack(side="left")
            info = ctk.CTkLabel(r, text="—", text_color=col("muted"), anchor="w")
            info.pack(side="left", fill="x", expand=True)
            ctk.CTkButton(r, text=tr("Ouvrir"), width=90, height=30, corner_radius=5, fg_color=col("accent"),
                          hover_color=col("accent_h"), command=lambda n=name: self._open_report(n)
                          ).pack(side="right")
            self.report_rows[name] = info

    # --- navigation ---
    def show(self, key):
        self.pages[key].tkraise()
        for k, btn in self.nav.items():
            active = k == key
            btn.configure(fg_color=col("card2") if active else "transparent",
                          text_color=col("accent") if active else col("muted"))
        if key == "reports":
            self.refresh_report_rows()
        if key == "org" and not self._models_loaded:
            self.refresh_models()

    def _toggle_theme(self):
        ctk.set_appearance_mode("light" if self.theme_switch.get() else "dark")
        self._style_tree()
        self._tag_trees()
        self.donut.configure(bg=cur("card"))
        self.topc.configure(bg=cur("card"))
        self.draw_donut()
        self.draw_top()

    def toast(self, text, ms=2200):
        self.toast_label.configure(text=text)
        self.toast_label.place(relx=1.0, rely=1.0, x=-26, y=-22, anchor="se")
        if self._toast_job:
            self.after_cancel(self._toast_job)
        self._toast_job = self.after(ms, self.toast_label.place_forget)

    def safe(self, fn):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            notify(self, "error", tr(describe(exc)))

    # --- scan ---
    def _choose_folder(self):
        d = pick_directory(self, self.folder_var.get() or str(Path.home()))
        if d:
            self.folder_var.set(d)

    def _choose_output(self):
        d = pick_directory(self, self.output_var.get() or str(Path.cwd()))
        if d:
            self.output_var.set(d)

    def toggle_scan(self):
        if self.scanning:
            self.stop_event.set()
            self.scan_btn.configure(text=tr("Arrêt…"), state="disabled")
        else:
            self.start_scan()

    def start_scan(self):
        if self.scanning:
            return
        root = Path(self.folder_var.get()).expanduser()
        if not root.is_dir():
            notify(self, "error", tr("Dossier invalide : {path}", path=root))
            return
        self.show("dashboard")
        self.scanning = True
        self.result = None
        self.stop_event.clear()
        self.live = self._new_live()
        self.donut_progress = 1.0
        self.scan_btn.configure(text=tr("Annuler"), fg_color=col("danger"), hover_color=col("danger_h"))
        self.progress.configure(mode="indeterminate")
        self.progress.start()
        calc = self.hash_var.get()
        live = self.live

        def on_progress(rec, path):
            with self.lock:
                live["path"] = path
                if rec is None:
                    live["errors"] += 1
                    return
                live["count"] += 1
                live["size"] += rec["size_bytes"]
                live["cats"][rec["category"]] += rec["size_bytes"]
                top = live["top"]
                if len(top) < 8 or rec["size_bytes"] > top[-1][1]:
                    top.append((rec["name"], rec["size_bytes"], rec["path"]))
                    top.sort(key=lambda t: -t[1])
                    del top[8:]

        def on_hash(done, total, path):
            with self.lock:
                live["path"] = tr("Recherche des doublons, {n} %", n=100 * done // max(1, total)) + f" : {path}"

        exclude = [Path(self.output_var.get()).expanduser(), data_dir()]

        def worker():
            try:
                records, errors = scan_directory(root, calculate_hash=calc, progress=on_progress,
                                                 stop_event=self.stop_event, exclude=exclude, hash_progress=on_hash)
                self.result = ("ok", records, errors, analyze_files(records))
            except Exception as exc:  # noqa: BLE001
                self.result = ("err", tr(describe(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self._tick)

    def _tick(self):
        with self.lock:
            live = self.live
            count, size, errs, path = live["count"], live["size"], live["errors"], live["path"]
        elapsed = time.monotonic() - live["start"]
        self.stats["files"].var.set(f"{count:,}".replace(",", " "))
        self.stats["size"].var.set(format_size(size))
        self.stats["errs"].var.set(str(errs))
        short = path if len(path) < 95 else "…" + path[-92:]
        rate = count / elapsed if elapsed > 0 else 0
        pace = tr("{n} fichiers/s", n=f"{rate:,.0f}".replace(",", " "))
        self.ticker.configure(text=f"{short}\n{format_duration(elapsed)}  ·  {pace}")
        self.draw_donut()
        self.draw_top()
        if self.result is None:
            self.after(120, self._tick)
        else:
            self._finish_scan()

    def _finish_scan(self):
        self.progress.stop()
        self.progress.configure(mode="determinate")
        self.progress.set(1)
        self.scanning = False
        self.scan_btn.configure(text=tr("Lancer le scan"), state="normal", fg_color=col("accent"),
                                hover_color=col("accent_h"))
        if self.result[0] == "err":
            self.ticker.configure(text=tr("Échec du scan."))
            notify(self, "error", self.result[1])
            return
        _, self.records, self.errors, self.analysis = self.result
        cancelled = self.stop_event.is_set()
        a = self.analysis
        self.stats["files"].var.set(f"{len(self.records):,}".replace(",", " "))
        self.stats["size"].var.set(format_size(a["total_size"]))
        self.stats["dups"].var.set(str(len(a["duplicate_groups"])))
        self.stats["sus"].var.set(str(len(a["suspicious_files"])))
        self.stats["errs"].var.set(str(len(self.errors)))
        elapsed = time.monotonic() - self.live["start"]
        self.ticker.configure(text=(tr("Scan interrompu (résultats partiels)") if cancelled else tr("Scan terminé"))
                              + f" · {format_duration(elapsed)} · " + tr("{n} fichiers", n=len(self.records)))
        self.dash_sub.configure(text=tr("Dernier scan : {path}", path=self.folder_var.get()))
        self._refresh_tables()
        self.export_reports(silent=True)
        self._animate_donut(0.0)
        self.toast(tr("Scan interrompu") if cancelled else tr("Scan terminé · rapports exportés"))

    def _animate_donut(self, p):
        self.donut_progress = min(1.0, p)
        self.draw_donut()
        if p < 1.0:
            self.after(16, lambda: self._animate_donut(p + 0.045))

    # --- dessin ---
    def _cats(self):
        if self.scanning or self.analysis is None:
            with self.lock:
                return dict(self.live["cats"])
        return dict(self.analysis["category_sizes"])

    def draw_donut(self):
        c = self.donut
        c.delete("all")
        c.configure(bg=cur("card"))
        w, h = max(c.winfo_width(), 200), max(c.winfo_height(), 160)
        cats = sorted(self._cats().items(), key=lambda kv: -kv[1])
        total = sum(v for _, v in cats)
        size = min(h - 20, w * 0.48)
        t = max(18, size * 0.16)
        cx, cy = 20 + size / 2, h / 2
        box = (cx - size / 2 + t / 2, cy - size / 2 + t / 2, cx + size / 2 - t / 2, cy + size / 2 - t / 2)
        c.create_oval(*box, outline=cur("card2"), width=t)
        if total <= 0:
            c.create_text(cx, cy - 8, text=tr("Aucune donnée"), fill=cur("muted"), font=(FONT, 12, "bold"))
            c.create_text(cx, cy + 12, text=tr("Lance un scan"), fill=cur("muted"), font=(FONT, 10))
            return
        angle = 90.0
        for i, (_cat, sz) in enumerate(cats):
            ext = -360.0 * sz / total * self.donut_progress
            if abs(ext) > 0.3:
                c.create_arc(*box, start=angle, extent=max(ext, -359.9), style="arc", width=t,
                             outline=DONUT_COLORS[i % len(DONUT_COLORS)])
            angle += ext
        c.create_text(cx, cy - 10, text=format_size(total), fill=cur("text"), font=(FONT, 17, "bold"))
        c.create_text(cx, cy + 14, text=tr("analysés"), fill=cur("muted"), font=(FONT, 10))
        lx, y = cx + size / 2 + 36, max(14, cy - min(len(cats), 9) * 15)
        for i, (cat, sz) in enumerate(cats[:9]):
            colr = DONUT_COLORS[i % len(DONUT_COLORS)]
            c.create_oval(lx, y + 4, lx + 10, y + 14, fill=colr, outline=colr)
            c.create_text(lx + 18, y + 9, text=tr(CAT_LABELS.get(cat, cat)), anchor="w", fill=cur("text"),
                          font=(FONT, 10, "bold"))
            c.create_text(w - 12, y + 9, text=f"{format_size(sz)}  {100 * sz / total:.0f} %", anchor="e",
                          fill=cur("muted"), font=(FONT, 9))
            y += 30

    def draw_top(self):
        c = self.topc
        c.delete("all")
        c.configure(bg=cur("card"))
        w, h = max(c.winfo_width(), 200), max(c.winfo_height(), 160)
        if self.scanning or self.analysis is None:
            with self.lock:
                items = list(self.live["top"])
        else:
            items = sorted(((r["name"], r["size_bytes"], r["path"]) for r in self.records),
                           key=lambda t: -t[1])[:8]
        if not items:
            c.create_text(w / 2, h / 2, text=tr("Aucune donnée"), fill=cur("muted"), font=(FONT, 12, "bold"))
            return
        biggest = items[0][1] or 1
        y = 6
        for name, sz, _p in items:
            label = name if len(name) < 30 else name[:27] + "…"
            c.create_text(8, y + 8, text=label, anchor="w", fill=cur("text"), font=(FONT, 10))
            c.create_text(w - 8, y + 8, text=format_size(sz), anchor="e", fill=cur("muted"), font=(FONT, 9))
            c.create_rectangle(8, y + 20, w - 8, y + 25, fill=cur("card2"), width=0)
            c.create_rectangle(8, y + 20, 8 + max(3, (w - 16) * sz / biggest), y + 25, fill=cur("accent"), width=0)
            y += 38

    # --- tableaux ---
    def _refresh_tables(self):
        a = self.analysis
        cats = [tr("Toutes")] + sorted({r["category"] for r in self.records})
        self.files_page.cat_menu.configure(values=cats)
        self.files_page.category_var.set(tr("Toutes"))
        self.refresh_files()

        size_by_path = {r["path"]: r["size_bytes"] for r in self.records}
        self.dups_page.clear()
        for g in sorted(a["duplicate_groups"], key=lambda g: -duplicate_waste(g, size_by_path)):
            self.dups_page.add((len(g["paths"]), format_size(duplicate_waste(g, size_by_path)),
                                g["sha256"][:16] + "…", " | ".join(g["paths"])), data=g["paths"])
        empty = tr("Hachage désactivé : pas de détection de doublons.") if not self.hash_var.get() else None
        self.dups_page.finish(empty)
        self.sus_page.clear()
        for r in a["suspicious_files"]:
            self.sus_page.add((r["name"], format_size(r["size_bytes"]), r["modified_utc"][:19], r["path"]))
        self.sus_page.finish()
        self.errs_page.clear()
        for e in self.errors:
            self.errs_page.add((e["path"], tr(e["error"])))
        self.errs_page.finish()
        for key, n in (("dups", len(a["duplicate_groups"])), ("sus", len(a["suspicious_files"])),
                       ("errs", len(self.errors))):
            label = tr(dict(self.PAGES)[key])
            self.nav[key].configure(text=f"{label}   ({n})" if n else label)

    def refresh_files(self):
        p = self.files_page
        p.clear()
        shown = filter_records(self.records, p.search_var.get(), p.category_var.get())
        for r in shown[:20000]:
            p.add((r["name"], tr(CAT_LABELS.get(r["category"], r["category"])), format_size(r["size_bytes"]),
                   r["modified_utc"][:19], r["path"]))
        p.finish(tr("Aucun fichier ne correspond.") if self.records else None)
        extra = tr(" (affichage limité à 20 000)") if len(shown) > 20000 else ""
        p.count_label.configure(text=tr("{n} / {total} fichiers", n=len(shown), total=len(self.records)) + extra)

    # --- rangement (IA locale) ---
    def _build_organizer(self):
        p = TablePage(
            self.content, self, tr("Rangement"),
            tr("Classe les fichiers d'un dossier. Rien n'est déplacé avant ta validation."),
            [("sel", ""), ("name", tr("Fichier")), ("size", tr("Taille")), ("dest", tr("Dossier proposé")),
             ("src", tr("Source")), ("path", tr("Chemin"))],
            [36, 280, 90, 240, 80, 520], path_col=5,
            empty_text=tr("Aucun plan. Choisis un dossier puis clique sur « Générer le plan »."))
        self.org_page = p
        head = p.winfo_children()[0]

        ctrl = Card(p)
        ctrl.pack(fill="x", pady=(0, 10), after=head)
        r1 = ctk.CTkFrame(ctrl, fg_color="transparent")
        r1.pack(fill="x", padx=16, pady=(14, 6))
        ctk.CTkEntry(r1, textvariable=self.folder_var, height=36, corner_radius=5,
                     placeholder_text=tr("Dossier à ranger")).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(r1, text=tr("Parcourir…"), width=100, height=36, corner_radius=5, fg_color=col("card2"),
                      hover_color=col("border"), text_color=col("text"), command=self._choose_folder
                      ).pack(side="left", padx=(10, 0))

        r2 = ctk.CTkFrame(ctrl, fg_color="transparent")
        r2.pack(fill="x", padx=16, pady=(0, 6))
        ctk.CTkCheckBox(r2, text=tr("Classer avec Ollama (IA locale)"), variable=self.org_ai_var, checkbox_height=20,
                        checkbox_width=20, fg_color=col("accent"), hover_color=col("accent_h")
                        ).pack(side="left")
        self.model_menu = ctk.CTkOptionMenu(r2, variable=self.org_model_var, values=[tr("(aucun modèle)")], width=230,
                                            height=32, corner_radius=5, fg_color=col("card2"),
                                            button_color=col("card2"), button_hover_color=col("border"),
                                            text_color=col("text"))
        self.model_menu.pack(side="left", padx=(12, 0))
        ctk.CTkButton(r2, text=tr("Actualiser"), width=90, height=32, corner_radius=5, fg_color=col("card2"),
                      hover_color=col("border"), text_color=col("text"), command=self.refresh_models
                      ).pack(side="left", padx=(6, 0))
        ctk.CTkEntry(r2, textvariable=self.org_url_var, width=200, height=32, corner_radius=5
                     ).pack(side="left", padx=(10, 0))
        ctk.CTkCheckBox(r2, text=tr("Inclure les sous-dossiers"), variable=self.org_sub_var,
                        checkbox_height=20, checkbox_width=20, fg_color=col("accent"),
                        hover_color=col("accent_h")).pack(side="right")

        r3 = ctk.CTkFrame(ctrl, fg_color="transparent")
        r3.pack(fill="x", padx=16, pady=(0, 14))
        self.org_gen_btn = ctk.CTkButton(r3, text=tr("Générer le plan"), width=170, height=38, corner_radius=5,
                                         font=ctk.CTkFont(size=14, weight="bold"), fg_color=col("accent"),
                                         hover_color=col("accent_h"), command=self.toggle_plan)
        self.org_gen_btn.pack(side="left")
        box = ctk.CTkFrame(r3, fg_color="transparent")
        box.pack(side="left", fill="x", expand=True, padx=(14, 0))
        self.org_progress = ctk.CTkProgressBar(box, height=6, progress_color=col("accent"), fg_color=col("card2"))
        self.org_progress.set(0)
        self.org_progress.pack(fill="x", pady=(6, 0))
        self.org_status = ctk.CTkLabel(box,
                                       text=tr("Seuls les fichiers placés directement dans le dossier sont classés."),
                                       text_color=col("muted"), anchor="w", font=ctk.CTkFont(size=12))
        self.org_status.pack(fill="x", pady=(4, 0))

        bar = ctk.CTkFrame(p, fg_color="transparent")
        bar.pack(fill="x", pady=(10, 0))
        self.org_summary = ctk.CTkLabel(bar, text="", text_color=col("muted"))
        self.org_summary.pack(side="left")
        self.org_apply_btn = ctk.CTkButton(bar, text=tr("Appliquer le plan"), width=160, height=38, corner_radius=5,
                                           font=ctk.CTkFont(size=14, weight="bold"), fg_color=col("ok"),
                                           hover_color=col("ok"), state="disabled", command=self.apply_plan)
        self.org_apply_btn.pack(side="right")
        for text, width, cmd in ((tr("Annuler le rangement"), 170, self.undo_last),
                                 (tr("Changer le dossier…"), 150, self.change_folder),
                                 (tr("Tout décocher"), 110, lambda: self._org_set_all(False)),
                                 (tr("Tout cocher"), 100, lambda: self._org_set_all(True))):
            ctk.CTkButton(bar, text=text, width=width, height=38, corner_radius=5, fg_color=col("card2"),
                          hover_color=col("border"), text_color=col("text"), command=cmd
                          ).pack(side="right", padx=(0, 8))

        p.tree.bind("<Button-1>", self._org_click)
        p.tree.bind("<Double-1>", self._org_double_click)

    def _spin(self):
        self._spin_idx = (self._spin_idx + 1) % len(SPINNER)
        return SPINNER[self._spin_idx]

    def refresh_models(self):
        url = self.org_url_var.get().strip() or organizer.DEFAULT_URL
        self._models_loaded = True
        self.org_status.configure(text=tr("Recherche d'Ollama…"), text_color=col("muted"))
        out = {}

        def worker():
            try:
                out["models"] = organizer.list_models(url)
            except (OSError, ValueError) as exc:
                out["error"] = tr(describe(exc))

        def poll():
            if not out:
                self.after(100, poll)
                return
            if "models" in out and out["models"]:
                self.model_menu.configure(values=out["models"])
                if self.org_model_var.get() not in out["models"]:
                    self.org_model_var.set(out["models"][0])
                self.org_status.configure(text=tr("Ollama : {n} modèle(s) disponible(s).", n=len(out["models"])),
                                          text_color=col("ok"))
            elif "models" in out:
                self.model_menu.configure(values=[tr("(aucun modèle)")])
                self.org_model_var.set(tr("(aucun modèle)"))
                self.org_status.configure(text=tr("Ollama répond mais aucun modèle n'est installé (ollama pull …)."),
                                          text_color=col("warn"))
            else:
                self.org_status.configure(
                    text=tr("Ollama injoignable ({reason}). Lance-le, ou décoche l'IA pour utiliser les règles.",
                            reason=out["error"]),
                    text_color=col("warn"))

        threading.Thread(target=worker, daemon=True).start()
        poll()

    def toggle_plan(self):
        if self.org_busy:
            self.org_stop.set()
            self.org_gen_btn.configure(text=tr("Arrêt…"), state="disabled")
        else:
            self.generate_plan()

    def generate_plan(self):
        root = Path(self.folder_var.get()).expanduser()
        if not root.is_dir():
            notify(self, "error", tr("Dossier invalide : {path}", path=root))
            return
        reason = organizer.is_protected_root(root)
        if reason:
            notify(self, "error", tr("Rangement refusé : {reason}", reason=tr(reason)) + f"\n{root}")
            return
        use_ai = self.org_ai_var.get()
        model = self.org_model_var.get()
        if use_ai and model in ("", tr("(aucun modèle)")):
            notify(self, "info", tr("Aucun modèle Ollama sélectionné. Clique sur Actualiser ou décoche l'IA."))
            return
        recursive = self.org_sub_var.get()
        if recursive and not confirm(
                self, tr("Inclure les sous-dossiers va sortir les fichiers de leur arborescence "
                         "(projets, albums…) pour les ranger à la racine choisie."),
                confirm_text=tr("Continuer")):
            return
        url = self.org_url_var.get().strip() or organizer.DEFAULT_URL
        if use_ai and not organizer.is_local_url(url):
            notify(self, "error", tr("L'adresse d'Ollama doit rester sur cette machine (localhost ou 127.0.0.1) : "
                                     "les noms de fichiers ne doivent pas la quitter."))
            return
        self.org_root = root.resolve()
        self.org_busy = True
        self.org_stop.clear()
        self.org_state = {"done": 0, "total": 0, "result": None}
        state = self.org_state
        self.org_gen_btn.configure(text=tr("Annuler"), fg_color=col("danger"), hover_color=col("danger_h"))
        self.org_apply_btn.configure(state="disabled")
        self.org_progress.configure(mode="indeterminate")
        self.org_progress.start()
        self.org_status.configure(text=tr("Lecture du dossier…"), text_color=col("muted"))

        def on_progress(done, total):
            state["done"], state["total"] = done, total

        exclude = [Path(self.output_var.get()).expanduser(), data_dir()]  # variables Tk : lues hors du thread

        def worker():
            try:
                records = organizer.list_files(root, recursive, exclude=exclude)
                state["total"] = len(records)
                moves, warnings = organizer.build_plan(root, records, use_ai, model, url, self.org_stop, on_progress)
                state["result"] = ("ok", moves, warnings, len(records))
            except Exception as exc:  # noqa: BLE001
                state["result"] = ("err", tr(describe(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.after(150, self._poll_plan)

    def _poll_plan(self):
        st = self.org_state
        if st["result"] is None:
            spin = self._spin()
            if st["total"] and st["done"]:
                if str(self.org_progress.cget("mode")) != "determinate":
                    self.org_progress.stop()
                    self.org_progress.configure(mode="determinate")
                self.org_progress.set(st["done"] / st["total"])
                reading = tr("Le modèle local lit les noms : {n} sur {total}", n=st["done"], total=st["total"])
                self.org_status.configure(text=f"{spin} {reading}", text_color=col("muted"))
            else:
                self.org_status.configure(text=f"{spin} {tr('Lecture du dossier…')}", text_color=col("muted"))
            self.after(150, self._poll_plan)
            return
        self.org_progress.stop()
        self.org_progress.configure(mode="determinate")
        self.org_progress.set(1)
        self.org_busy = False
        self.org_gen_btn.configure(text=tr("Générer le plan"), state="normal", fg_color=col("accent"),
                                   hover_color=col("accent_h"))
        if st["result"][0] == "err":
            self.org_status.configure(text=tr("Échec de la génération du plan."), text_color=col("danger"))
            notify(self, "error", st["result"][1])
            return
        _, self.org_moves, warnings, n_files = st["result"]
        cancelled = self.org_stop.is_set()
        self._org_fill()
        if warnings:
            self.org_status.configure(text=warnings[0], text_color=col("warn"))
        else:
            ai = sum(1 for m in self.org_moves if m["source"] == "IA")
            self.org_status.configure(
                text=(tr("Plan interrompu (règles pour le reste).") if cancelled else tr("Plan prêt.")) + " "
                     + tr("{n} fichier(s) analysé(s), {ai} dossier(s) choisi(s) par l'IA.", n=n_files, ai=ai),
                text_color=col("ok"))

    def _org_fill(self):
        p = self.org_page
        p.clear()
        for m in self.org_moves:
            p.add(("✓" if m["checked"] else "", m["name"], format_size(m["size"]), m["folder"],
                   tr(m["source"]), m["src"]), data=m, tags=(f"src-{m['source']}",))
        p.finish(tr("Rien à ranger : tout est déjà à sa place.") if self.org_root else None)
        self._org_update_summary()

    def _org_update_summary(self):
        chosen = [m for m in self.org_moves if m["checked"]]
        folders = {m["folder"] for m in chosen}
        self.org_summary.configure(text=tr("{n} / {total} fichiers", n=len(chosen), total=len(self.org_moves)) + " · "
                                   + tr("{n} dossiers", n=len(folders)) if self.org_moves else "")
        self.org_apply_btn.configure(state="normal" if chosen and not self.org_busy else "disabled",
                                     text=tr("Appliquer ({n})", n=len(chosen)) if chosen else tr("Appliquer le plan"))

    def _org_set_row(self, iid):
        m = self.org_page.row_data[iid]
        tree = self.org_page.tree
        parity = "odd" if tree.index(iid) % 2 else "even"
        tree.item(iid, values=("✓" if m["checked"] else "", m["name"], format_size(m["size"]),
                               m["folder"], tr(m["source"]), m["src"]),
                  tags=(parity, f"src-{m['source']}"))

    def _org_set_all(self, value):
        for iid in self.org_page.tree.get_children(""):
            self.org_page.row_data[iid]["checked"] = value
            self._org_set_row(iid)
        self._org_update_summary()

    def _org_click(self, event):
        t = self.org_page.tree
        if t.identify_region(event.x, event.y) == "cell" and t.identify_column(event.x) == "#1":
            iid = t.identify_row(event.y)
            if iid in self.org_page.row_data:
                m = self.org_page.row_data[iid]
                m["checked"] = not m["checked"]
                self._org_set_row(iid)
                self._org_update_summary()
            return "break"
        return None

    def _org_double_click(self, event):
        if self.org_page.tree.identify_column(event.x) == "#1":
            return "break"
        self.org_page._reveal()
        return None

    def change_folder(self):
        sel = self.org_page.tree.selection()
        if not sel:
            self.toast(tr("Sélectionne d'abord des lignes"))
            return
        rows = [self.org_page.row_data[i] for i in sel if i in self.org_page.row_data]
        if not rows:
            return
        folders = {m["folder"] for m in rows}
        current = folders.pop() if len(folders) == 1 else ""
        dlg = FolderDialog(self, current, len(rows))
        self.wait_window(dlg)
        if dlg.result is None:
            return
        for m in rows:
            m["folder"], m["source"], m["checked"] = dlg.result, mark("Manuel"), True
        for iid in sel:
            if iid in self.org_page.row_data:
                self._org_set_row(iid)
        self._org_update_summary()

    def apply_plan(self):
        chosen = [m for m in self.org_moves if m["checked"]]
        if not chosen or self.org_busy or self.org_root is None:
            return
        n_dirs = len({m["folder"] for m in chosen})
        if not confirm(
                self, tr("Déplacer {n} fichier(s) vers {dirs} dossier(s) dans :", n=len(chosen), dirs=n_dirs)
                + f"\n{self.org_root}\n\n"
                + tr("Aucun fichier ne sera supprimé ni écrasé. Tu pourras annuler ensuite."),
                confirm_text=tr("Déplacer")):
            return
        self.org_busy = True
        self.org_stop.clear()
        self.org_state = {"done": 0, "total": len(chosen), "result": None}
        state, root = self.org_state, self.org_root
        journal_dir = Path(self.output_var.get()).expanduser().resolve() / "journals"
        self.org_apply_btn.configure(state="disabled")
        # Le bouton « Générer le plan » devient le bouton d'annulation du rangement
        # (toggle_plan pose org_stop quand org_busy est vrai).
        self.org_gen_btn.configure(text=tr("Annuler"), state="normal", fg_color=col("danger"),
                                   hover_color=col("danger_h"))
        self.org_status.configure(text=tr("Déplacement en cours…"), text_color=col("muted"))

        def on_progress(done, total):
            state["done"] = done

        def worker():
            try:
                state["result"] = ("ok", organizer.apply_moves(root, self.org_moves, journal_dir,
                                                               self.org_stop, on_progress))
            except Exception as exc:  # noqa: BLE001
                state["result"] = ("err", tr(describe(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.after(150, self._poll_apply)

    def _poll_apply(self):
        st = self.org_state
        if st["result"] is None:
            self.org_progress.set(st["done"] / max(1, st["total"]))
            self.org_status.configure(
                text=f"{self._spin()} {tr('Déplacement en cours…')} {st['done']} / {st['total']}",
                text_color=col("muted"))
            self.after(150, self._poll_apply)
            return
        self.org_busy = False
        self.org_gen_btn.configure(text=tr("Générer le plan"), state="normal", fg_color=col("accent"),
                                   hover_color=col("accent_h"))
        if st["result"][0] == "err":
            self.org_status.configure(text=tr("Échec du rangement."), text_color=col("danger"))
            notify(self, "error", st["result"][1])
            self._org_update_summary()
            return
        res = st["result"][1]
        self.org_progress.set(1)
        self.org_moves = [m for m in self.org_moves if m["src"] not in res["moved_paths"]]
        self._org_fill()
        self.org_status.configure(text=tr("{n} fichier(s) rangé(s).", n=res["moved"]) + f" {res['journal']}",
                                  text_color=col("ok"))
        self.toast(tr("{n} fichier(s) rangé(s).", n=res["moved"]))
        if res["skipped"]:
            lines = "\n".join(f"{Path(p).name} : {why}" for p, why in res["skipped"][:12])
            notify(self, "warning", tr("{n} fichier(s) non déplacé(s) :", n=len(res["skipped"])) + f"\n{lines}")

    def undo_last(self):
        if self.org_busy:
            return
        path = organizer.latest_journal(journal_dirs(self.output_var.get()))
        if path is None:
            notify(self, "info", tr("Aucun rangement à annuler."))
            return
        journal = organizer.read_journal(path)
        if not confirm(self, tr("Remettre {n} fichier(s) à leur place d'origine ?", n=len(journal["moves"]))
                       + f"\n{journal.get('root', path.name)}", confirm_text=tr("Remettre en place")):
            return

        def run():
            res = organizer.undo_journal(path)
            self.org_moves = []
            self._org_fill()
            done = tr("{n} fichier(s) remis en place.", n=res["restored"])
            self.org_status.configure(text=done, text_color=col("ok"))
            self.toast(done)
            if res["failed"]:
                lines = "\n".join(f"{Path(p).name} : {why}" for p, why in res["failed"][:12])
                notify(self, "warning", tr("{n} fichier(s) non remis en place :", n=len(res["failed"])) + f"\n{lines}")

        self.safe(run)

    # --- rapports ---
    def export_reports(self, silent=False):
        if not self.analysis:
            notify(self, "info", tr("Lance d'abord un scan."))
            return
        out = Path(self.output_var.get()).expanduser().resolve()
        try:
            write_reports(self.records, self.analysis, self.errors, out)
            self.refresh_report_rows()
            if not silent:
                self.toast(tr("Rapports exportés"))
        except OSError as exc:
            notify(self, "error", tr("Impossible d'écrire les rapports : {reason}", reason=tr(describe(exc))))

    def refresh_report_rows(self):
        out = Path(self.output_var.get()).expanduser().resolve()
        for name, label in self.report_rows.items():
            f = out / name
            label.configure(text=f"{format_size(f.stat().st_size)}  ·  {f}" if f.is_file()
                            else tr("pas encore généré"))

    def _open_report_dir(self):
        out = Path(self.output_var.get()).expanduser().resolve()
        if not out.is_dir():
            notify(self, "info", tr("Aucun rapport pour l'instant. Lance un scan."))
            return
        self.safe(lambda: open_in_system(out))

    def _open_report(self, name):
        p = Path(self.output_var.get()).expanduser().resolve() / name
        if not p.is_file():
            notify(self, "info", tr("{name} n'existe pas encore. Lance un scan.", name=name))
            return
        self.safe(lambda: open_in_system(p))


def launch_gui(folder: str, output: str, calculate_hash: bool = True, autoscan: bool = False) -> None:
    app = ShadowScanApp(folder, output, calculate_hash, autoscan)
    app.mainloop()
