"""Graphical interface (Tkinter): selection of the LP / side / track, analysis of a whole side from one file (WAV/FLAC), automatic PDF report."""
from .i18n import tl, dec, PERIOD, fit_geometry
import datetime
import os
import queue
import subprocess
import sys
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import __version__, APP_NAME
from . import history, theme, geometry, guide, appicon
from .audioio import FILETYPES, AudioSource
from .catalog import LPS, drop_track, tracks_with_drop
from .model import Setup, load_setup, save_setup, config_dir
from .analyzers.common import AnalysisError, num
from .wavio import WavError

LEVEL_SYM = {"ok": "✓", "warn": "⚠", "bad": "✗", "info": "ℹ", "error": "✗", "missing": "-"}
SIDE_OF_AP = {"1": "A", "2": "B"}


LIGHT_WIN = "#ececec"


def _prefs_path():
    return config_dir() / "gui.json"


def load_prefs():
    try:
        import json
        return json.loads(_prefs_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_prefs(d):
    try:
        import json
        _prefs_path().write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _f(s, default=0.0):
    s = str(s).strip().replace(",", ".")
    if not s:
        return default
    return float(s)


def open_path(path):
    """Opens a file/folder in the default application of the system (macOS / Windows / Linux)."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
        elif os.name == "nt":
            os.startfile(path)            # noqa
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


def single_pdf_path(audio_path, track):
    stem = os.path.splitext(os.path.basename(audio_path))[0]
    name = "%s_report_%s%d_%s.pdf" % (stem, track.lp, track.no, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    d = os.path.dirname(os.path.abspath(audio_path))
    if not os.access(d, os.W_OK):
        d = os.path.join(os.path.expanduser("~"), "Documents", "VinylSetupAnalyzer")
        os.makedirs(d, exist_ok=True)
    return os.path.join(d, name)


class App(tk.Tk):
    def __init__(self):
        appicon.prepare_process()
        super().__init__()
        appicon.apply(self)                 # application icon instead of the Python icon (window, taskbar, Dock)
        self.title("%s %s" % (APP_NAME, __version__))
        fit_geometry(self, 1240, 760)
        self.minsize(900, 600)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.setup = load_setup()
        self.q = queue.Queue()
        self.busy = False
        self.nodes = {}            # iid -> ("lp", lp) | ("side", lp, "A") | ("track", track)
        self.last_pdf = ""
        self.dark = None
        self.pal = theme.palette(False)
        self.guide_lp = tk.StringVar(value="ap")        # the LP for which the “Parameter” menu offers tracks (follows the selection on the left)
        self.guide_ctx = None                           # (parameter, Rel): from which menu we got to the track - shown in the description of the track
        self._param_subs = []
        self._restart = False
        self._build_menu()
        self._build_langbar()
        self._build_ui()
        self.apply_theme(theme.os_is_dark(self))
        self.after(2000, self._watch_theme)
        self.bind("<<ThemeChanged>>", lambda e: self._watch_theme(once=True))

    # ------------------------------------------------------------------ language
    def _build_langbar(self):
        """Bar above the main window with the flag of the chosen language; on a click it offers all languages (flag + name)."""
        from . import i18n
        self._flags = {}
        for l in i18n.LANGS:
            try:
                self._flags[l.code] = tk.PhotoImage(master=self, file=str(i18n.flag_path(l.code)))
            except Exception:
                self._flags[l.code] = None
        bar = ttk.Frame(self, padding=(8, 3, 8, 0))
        bar.pack(side="top", fill="x")
        cur = i18n.info
        kw = {"image": self._flags[cur.code], "compound": "left"} if self._flags.get(cur.code) else {}
        self.lang_btn = ttk.Menubutton(bar, text=cur.name, **kw)
        menu = tk.Menu(self.lang_btn, tearoff=0)
        for l in i18n.LANGS:
            kw = {"image": self._flags[l.code], "compound": "left"} if self._flags.get(l.code) else {}
            menu.add_command(label="  " + l.name, command=lambda c=l.code: self.change_lang(c), **kw)
        self.lang_btn["menu"] = menu
        self.lang_btn.pack(side="right")
        ttk.Label(bar, text=tl("Language:"), style="Dim.TLabel").pack(side="right", padx=(0, 6))

    def change_lang(self, code):
        """Saves the new language and the program starts again (texts in tables and in module constants therefore do not have to be redrawn at run time)."""
        from . import i18n
        if code == i18n.lang:
            return
        if self.busy:
            messagebox.showinfo(tl("Language"), tl("Wait for the running analysis to finish and change the language afterwards."), parent=self)
            return
        if not messagebox.askyesno(tl("Language"), tl("Changing the language restarts the program (open windows are closed; the settings and the history stay). Continue?"), parent=self):
            return
        try:
            i18n.save_lang(code)
        except Exception as e:
            messagebox.showerror(tl("Language"), tl("The language could not be saved: %s") % e, parent=self)
            return
        self._restart = True
        self._on_close()

    # ------------------------------------------------------------------ UI
    def _build_menu(self):
        mb = tk.Menu(self)
        m1 = tk.Menu(mb, tearoff=0)
        m1.add_command(label=tl("Turntable and cartridge setup…"), command=self.open_setup)
        m1.add_separator()
        m1.add_command(label=tl("Quit"), command=self.destroy)
        mb.add_cascade(label=tl("File"), menu=m1)
        m3 = tk.Menu(mb, tearoff=0)
        m3.add_command(label=tl("Eccentricity: comparison of two measurements (LP rotated on the platter)…"), command=self.open_ecc)
        m3.add_command(label=tl("Compare two measurements from the history (table of quantities)…"), command=self.open_compare)
        m3.add_command(label=tl("Measurement history: notes and printing to PDF…"), command=self.open_history)
        m3.add_command(label=tl("Setup progress over time (tables and graphs)…"), command=self.open_evolution)
        m3.add_command(label=tl("Recording module and live analysis…"), command=self.open_recorder)
        m3.add_command(label=tl("Generate the ideal Test LP (reference recording FLAC)…"), command=self.open_synth)
        mb.add_cascade(label=tl("Tools"), menu=m3)
        self.m_param = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label=tl("Parameter"), menu=self.m_param)
        self._fill_param_menu()
        m2 = tk.Menu(mb, tearoff=0)
        m2.add_command(label=tl("Help / description of the analyses"), command=self.open_help)
        m2.add_command(label=tl("About"), command=lambda: messagebox.showinfo(
            tl("About"), tl("%s %s\n\nEvaluation of the turntable and cartridge setup from recordings of test LPs.\nSetup and history: %s") % (APP_NAME, __version__, config_dir())))
        mb.add_cascade(label=tl("Help"), menu=m2)
        self.config(menu=mb)

    # ------------------------------------------------------------------ the “Parameter” menu (the logic is in guide.py)
    def _fill_param_menu(self):
        """Menu Parameter ▸ [VTA, Azimuth, Tracking force, Anti-skating…] ▸ tracks suitable for setting it (for the LP chosen on the left)."""
        m = self.m_param
        for sm in self._param_subs:
            try:
                sm.destroy()
            except Exception:
                pass
        self._param_subs = []
        m.delete(0, "end")
        lp_id = self.guide_lp.get()
        from .catalog import get_lp
        m.add_command(label=tl("Tracks for: %s") % get_lp(lp_id).short, state="disabled")
        m.add_separator()
        for i, p in enumerate(guide.PARAMS):
            sm = tk.Menu(m, tearoff=0)
            self._param_subs.append(sm)
            rows = guide.tracks_for(p.id, lp_id)
            for tr, rel in rows:
                sm.add_command(label=tl("Track %d - %s  [%s]") % (tr.no, tr.label, rel.role),
                               command=lambda n=tr.no, pid=p.id, r=rel: self.goto_track(lp_id, n, ctx=(pid, r)))
            if not rows:
                sm.add_command(label=tl("This LP has no track for this parameter"), state="disabled")
            sm.add_separator()
            sm.add_command(label=tl("Description, couplings and what to measure again…"), command=lambda pid=p.id: self.open_guide(pid))
            label = "%d. %s" % (i + 1, p.short) if p.id in guide.TUNING_ORDER else p.short
            if not guide.covered(p.id, lp_id):
                label += tl("  (the LP does not measure it)")
            m.add_cascade(label=label, menu=sm)
        m.add_separator()
        m.add_command(label=tl("What to measure again after changing the setup…"), command=lambda: self.open_guide(None))
        m.add_separator()
        for lp in LPS:
            m.add_radiobutton(label=tl("Show tracks for: %s") % lp.short, value=lp.id, variable=self.guide_lp, command=self._fill_param_menu)

    def goto_track(self, lp_id, no, ctx=None):
        """Marks the track in the list on the left (expands its side) and shows its description; ctx = (parameter, Rel), so that it is visible why we got to it."""
        for iid, n in self.nodes.items():
            if n[0] == "track" and n[1].lp == lp_id and n[1].no == no:
                self.guide_ctx = ctx
                self._ctx_iid = iid
                parent = self.tree.parent(iid)
                while parent:
                    self.tree.item(parent, open=True)
                    parent = self.tree.parent(parent)
                self.tree.selection_set(iid)
                self.tree.focus(iid)
                self.tree.see(iid)
                self.on_select()
                return True
        return False

    def open_guide(self, param=None):
        from .guidegui import GuideDialog
        GuideDialog(self, self.guide_lp.get(), param)

    def use_plan(self, lp_id, plan):
        """Plan “what to measure again” → the field “Recording contains only tracks” and the choice of the LP on the left (the user then clicks the button of the side)."""
        for iid, n in self.nodes.items():
            if n[0] == "lp" and n[1].id == lp_id:
                self.tree.selection_set(iid)
                self.tree.focus(iid)
                self.on_select()
                break
        self.only_var.set(guide.format_tracks(plan.numbers()))
        by = plan.by_side()
        if lp_id == "ap" and len(by) > 1:
            msg = tl("Side A: %s; side B: %s. Record each side separately and use “Both sides - two files…” (or “Both sides - one file…”).") % (
                guide.format_tracks([i.no for i in by.get("A", [])]), guide.format_tracks([i.no for i in by.get("B", [])]))
        elif lp_id == "ap":
            side = next(iter(by))
            msg = tl("Record tracks %s and use the button “Side %s…”.") % (guide.format_tracks(plan.numbers()), side)
        else:
            msg = tl("Record tracks %s and use the button “Side A…”.") % guide.format_tracks(plan.numbers())
        self.status.set(tl("The field “Recording contains only tracks” is filled in (%s). %s") % (guide.format_tracks(plan.numbers()), msg))

    def _build_ui(self):
        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ttk.Frame(paned, padding=6)
        right = ttk.Frame(paned, padding=8)
        paned.add(left, weight=1)
        paned.add(right, weight=2)

        ttk.Label(left, text=tl("Select an LP, a side or a track"), font=("TkDefaultFont", 11, "bold")).pack(anchor="w", pady=(0, 4))
        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.column("#0", width=470, stretch=True, minwidth=470)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        first = None
        for lp in LPS:
            lid = self.tree.insert("", "end", text=lp.name, open=True)
            self.nodes[lid] = ("lp", lp)
            if first is None:
                first = lid
            if lp.id == "ap":
                groups = [("A", tl("Side A (1)"), [t for t in lp.tracks if SIDE_OF_AP.get(t.side[:1]) == "A"]),
                          ("B", tl("Side B (2)"), [t for t in lp.tracks if SIDE_OF_AP.get(t.side[:1]) == "B"])]
                for sd, label, trs in groups:
                    sid = self.tree.insert(lid, "end", text=tl("%s - tracks %d-%d") % (label, trs[0].no, trs[-1].no), open=(sd == "A"))
                    self.nodes[sid] = ("side", lp, sd)
                    self._add_track(sid, drop_track(lp.id))
                    for t in trs:
                        self._add_track(sid, t)
            else:
                self._add_track(lid, drop_track(lp.id))
                for t in lp.tracks:
                    self._add_track(lid, t)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        self.lbl_title = ttk.Label(right, text="", font=("TkDefaultFont", 12, "bold"), wraplength=640, justify="left")
        self.lbl_title.pack(anchor="w")
        frm = ttk.Frame(right)
        frm.pack(fill="both", expand=True, pady=6)
        self.txt = tk.Text(frm, wrap="word", height=7, relief="flat", padx=6, pady=4, state="disabled", font="TkDefaultFont",
                           highlightthickness=1)
        sb2 = ttk.Scrollbar(frm, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb2.set)
        self.txt.pack(side="left", fill="both", expand=True)
        sb2.pack(side="left", fill="y")
        self.txt.tag_configure("h", font=("TkDefaultFont", 10, "bold"), spacing1=6)
        self.txt.tag_configure("extra", font=("TkDefaultFont", 10, "bold"))

        rowv = ttk.Frame(right)
        rowv.pack(fill="x", pady=(2, 4))
        rv = ttk.Frame(rowv)
        rv.pack(fill="x")
        ttk.Label(rv, text=tl("Turntable speed during recording:")).pack(side="left")
        self.speed_var = tk.StringVar(value="45" if self.setup.stretch != 1.0 else "33.333")
        for txt, val in ((tl("33⅓ rpm (default)"), "33.333"), (tl("45 rpm - evaluate as at 33⅓"), "45")):
            ttk.Radiobutton(rv, text=txt, value=val, variable=self.speed_var, command=self._on_speed).pack(side="left", padx=(10, 0))
        self.lbl_speed = ttk.Label(rowv, text="", style="Dim.TLabel", wraplength=640, justify="left")
        self._sync_speed()

        row = ttk.Frame(right)
        row.pack(fill="x", pady=(4, 0))
        self.note_row = row
        ttk.Label(row, text=tl("Measurement note (e.g. 'VTA +0.5 mm'):")).pack(side="left")
        self.note = tk.StringVar()
        ttk.Entry(row, textvariable=self.note).pack(side="left", fill="x", expand=True, padx=6)

        # buttons for a track
        self.fr_track = ttk.Frame(right)
        self.btn_track = ttk.Button(self.fr_track, text=tl("Select WAV/FLAC and analyse a track…"), command=self.start_track)
        self.btn_track.pack(side="left")
        # buttons for an LP / a side
        self.fr_lp = ttk.Frame(right)
        ttk.Label(self.fr_lp, text=tl("Analyse the whole side from the recording (the tracks are found automatically):")).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 3))
        self.btn_a = ttk.Button(self.fr_lp, text=tl("Side A…"), command=lambda: self.start_side("A"))
        self.btn_b = ttk.Button(self.fr_lp, text=tl("Side B…"), command=lambda: self.start_side("B"))
        self.btn_ab1 = ttk.Button(self.fr_lp, text=tl("Both sides - one file…"), command=lambda: self.start_side("AB1"))
        self.btn_ab2 = ttk.Button(self.fr_lp, text=tl("Both sides - two files…"), command=lambda: self.start_side("AB2"))
        for i, b in enumerate((self.btn_a, self.btn_b, self.btn_ab1, self.btn_ab2)):
            b.grid(row=1, column=i, padx=(0, 6), sticky="w")
        self.lp_buttons = (self.btn_a, self.btn_b, self.btn_ab1, self.btn_ab2)
        self.review_on = tk.BooleanVar(value=bool(load_prefs().get("review_tracks", True)))
        ttk.Checkbutton(self.fr_lp, text=tl("Before the analysis check and possibly adjust the assignment of tracks manually"), variable=self.review_on,
                        command=lambda: save_prefs(dict(load_prefs(), review_tracks=bool(self.review_on.get())))).grid(
            row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))

        fo = ttk.Frame(self.fr_lp)
        fo.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Label(fo, text=tl("Recording contains only tracks (optional, e.g. 4, 5 or 11-12):")).pack(side="left")
        self.only_var = tk.StringVar(value="")
        ttk.Entry(fo, textvariable=self.only_var, width=16).pack(side="left", padx=6)
        ttk.Button(fo, text=tl("Clear"), command=lambda: self.only_var.set("")).pack(side="left")
        ttk.Label(self.fr_lp, text=tl("If after changing the setup you recorded only a few tracks (see the Parameter menu), write their numbers - tracks with the same "
                                      "content (e.g. Ortofon 5 and 7) cannot be told apart otherwise. Empty = the recording contains the whole side."),
                  style="Dim.TLabel", wraplength=600, justify="left").grid(row=4, column=0, columnspan=4, sticky="w", pady=(2, 0))
        self.btn_reedit = ttk.Button(self.fr_lp, text=tl("Edit the tracks of the last analysis…"), command=self.start_reedit)
        self.btn_reedit.grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.lbl_reedit = ttk.Label(self.fr_lp, text="", style="Dim.TLabel", wraplength=600, justify="left")
        self.lbl_reedit.grid(row=6, column=0, columnspan=4, sticky="w", pady=(2, 0))
        self.sessions = []
        from . import parallel
        wf = ttk.Frame(self.fr_lp)
        wf.grid(row=7, column=0, columnspan=4, sticky="w", pady=(10, 0))
        ttk.Label(wf, text=tl("Parallel analysis - number of processes:")).pack(side="left")
        self.workers_var = tk.StringVar(value=str(load_prefs().get("workers", "Auto")))
        cbw = ttk.Combobox(wf, textvariable=self.workers_var, values=["Auto", "1", "2", "3", "4", "6", "8"], width=6, state="readonly")
        cbw.pack(side="left", padx=6)
        cbw.bind("<<ComboboxSelected>>", lambda e: save_prefs(dict(load_prefs(), workers=self.workers_var.get())))
        ttk.Label(wf, text=tl("(Auto = according to cores and memory; this computer: %d cores)") % parallel.cpu_count(), style="Dim.TLabel").pack(side="left")

        row3 = ttk.Frame(right)
        row3.pack(fill="x", pady=(8, 2))
        ttk.Button(row3, text=tl("Settings…"), command=self.open_setup).pack(side="left")
        ttk.Button(row3, text=tl("Help"), command=self.open_help).pack(side="left", padx=8)
        self.btn_ecc = ttk.Button(row3, text=tl("Eccentricity (rotated LP)…"), command=self.open_ecc)
        self.btn_ecc.pack(side="left", padx=(0, 8))
        self.btn_cmp = ttk.Button(row3, text=tl("Compare measurements…"), command=self.open_compare)
        self.btn_cmp.pack(side="left", padx=(0, 8))
        self.btn_synth = ttk.Button(row3, text=tl("Ideal Test LP…"), command=self.open_synth)
        self.btn_synth.pack(side="left", padx=(0, 8))
        row3c = ttk.Frame(right)
        row3c.pack(fill="x", pady=(2, 2))
        self.btn_hist = ttk.Button(row3c, text=tl("History and notes…"), command=self.open_history)
        self.btn_hist.pack(side="left", padx=(0, 8))
        self.btn_evo = ttk.Button(row3c, text=tl("Setup progress…"), command=self.open_evolution)
        self.btn_evo.pack(side="left", padx=(0, 8))
        row3b = ttk.Frame(right)
        row3b.pack(fill="x", pady=(2, 2))
        self.auto_open = tk.BooleanVar(value=True)
        ttk.Checkbutton(row3b, text=tl("Open the PDF when done"), variable=self.auto_open).pack(side="left")
        self.btn_pdf = ttk.Button(row3b, text=tl("Open PDF"), command=lambda: self.last_pdf and open_path(self.last_pdf), state="disabled")
        self.btn_pdf.pack(side="right")
        self.btn_dir = ttk.Button(row3b, text=tl("Open folder"), command=lambda: self.last_pdf and open_path(os.path.dirname(self.last_pdf)), state="disabled")
        self.btn_dir.pack(side="right", padx=6)
        self.pb = ttk.Progressbar(right, mode="determinate")
        self.pb.pack(fill="x", pady=(4, 0))
        self.status = tk.StringVar(value=tl("Select an LP, a side or a track on the left."))
        self.lbl_status = ttk.Label(right, textvariable=self.status, style="Dim.TLabel", wraplength=640)
        self.lbl_status.pack(anchor="w", pady=(4, 0))
        self.fr_track.pack(fill="x", pady=(8, 0), before=self.note_row)       # predvolene; on_select prepne
        self.fr_lp.pack_forget()
        if first:
            self.tree.selection_set(first)
            self.tree.focus(first)

    def _on_speed(self):
        """Switch 33⅓ / 45 rpm in the main window: it is saved into the setup (the same field as in the Setup dialog)."""
        self.setup.rpm = 45.0 if self.speed_var.get() == "45" else 33.333
        try:
            save_setup(self.setup)
        except Exception:
            pass
        self._sync_speed()

    def _sync_speed(self):
        """Display of the switch according to self.setup (after a change in the Setup dialog or in the switch)."""
        st = self.setup.stretch
        self.speed_var.set("45" if st != 1.0 else "33.333")
        if st != 1.0:
            self.lbl_speed.config(text=tl("A recording from 45 rpm is stretched ×%s during the analysis (frequencies, track lengths and detection are evaluated as at 33⅓) "
                                          "and the level is adjusted (stylus velocity, RIAA).") % dec("%.2f" % st))
            self.lbl_speed.pack(anchor="w", pady=(2, 0))
        else:
            self.lbl_speed.pack_forget()

    def _add_track(self, parent, t):
        iid = self.tree.insert(parent, "end", text="%d - %s" % (t.no, t.label))
        self.nodes[iid] = ("track", t)

    def current(self):
        sel = self.tree.selection()
        return self.nodes.get(sel[0]) if sel else None

    def current_track(self):
        n = self.current()
        return n[1] if n and n[0] == "track" else None

    # ------------------------------------------------------------------ dark / light mode
    def _watch_theme(self, once=False):
        """Follows the OS setting (macOS: Appearance Light/Dark/Auto) and switches the colours without restarting the application."""
        try:
            d = theme.os_is_dark(self)
            if d != self.dark:
                self.apply_theme(d)
        finally:
            if not once:
                self.after(2000, self._watch_theme)

    def apply_theme(self, dark):
        self.dark = dark
        pal = self.pal = theme.palette(dark)
        style = ttk.Style(self)
        native = self.tk.call("tk", "windowingsystem") == "aqua"
        if not native:
            # on Windows/Linux the ttk themes do not know a dark mode - we set the colours by hand (with the 'clam' theme)
            if dark or style.theme_use() == "clam":
                try:
                    style.theme_use("clam")
                except tk.TclError:
                    pass
            if dark:
                style.configure(".", background=pal["win"], foreground=pal["fg"], fieldbackground=pal["field"], bordercolor=pal["border"],
                                lightcolor=pal["win"], darkcolor=pal["win"], troughcolor=pal["field"], insertcolor=pal["fg"])
                style.map(".", background=[("disabled", pal["win"]), ("active", pal["button"])], foreground=[("disabled", pal["dim"])])
                style.configure("TButton", background=pal["button"], foreground=pal["fg"])
                style.map("TButton", background=[("active", "#505050"), ("disabled", pal["win"])])
                style.configure("Treeview", background=pal["field"], fieldbackground=pal["field"], foreground=pal["fg"])
                style.map("Treeview", background=[("selected", pal["sel_bg"])], foreground=[("selected", pal["sel_fg"])])
                style.configure("TEntry", fieldbackground=pal["field"], foreground=pal["fg"])
                style.configure("TCombobox", fieldbackground=pal["field"], foreground=pal["fg"], background=pal["button"])
                style.map("TCombobox", fieldbackground=[("readonly", pal["field"]), ("disabled", pal["win"])], foreground=[("readonly", pal["fg"]), ("disabled", pal["dim"])],
                          selectbackground=[("readonly", pal["field"])], selectforeground=[("readonly", pal["fg"])])
                style.configure("TNotebook", background=pal["win"])
                style.configure("TNotebook.Tab", background=pal["button"], foreground=pal["fg"])
                style.map("TNotebook.Tab", background=[("selected", pal["field"])], foreground=[("selected", pal["fg"])])
                style.configure("TLabelframe", background=pal["win"])
                style.configure("TLabelframe.Label", background=pal["win"], foreground=pal["fg"])
                self.option_add("*TCombobox*Listbox.background", pal["field"])
                self.option_add("*TCombobox*Listbox.foreground", pal["fg"])
                self.option_add("*TCombobox*Listbox.selectBackground", pal["sel_bg"])
                self.option_add("*TCombobox*Listbox.selectForeground", pal["sel_fg"])
                self.configure(background=pal["win"])
            else:
                style.configure(".", background=style.lookup("TFrame", "background") or LIGHT_WIN, foreground="#000000")
                self.configure(background=style.lookup("TFrame", "background") or LIGHT_WIN)
        style.configure("Dim.TLabel", foreground=pal["dim"])
        style.configure("Accent.TLabel", foreground=pal["info"])
        self.style_text(self.txt)
        for w in getattr(self, "_extra_texts", []):
            try:
                self.style_text(w)
            except tk.TclError:
                pass

    def style_text(self, w):
        """Colours of the Text widget according to the current theme (explicitly, so that the text is not white on a white background)."""
        pal = self.pal
        w.configure(background=pal["bg"], foreground=pal["fg"], insertbackground=pal["fg"], selectbackground=pal["sel_bg"],
                    selectforeground=pal["sel_fg"], highlightbackground=pal["border"], highlightcolor=pal["border"])
        for tag in ("ok", "warn", "bad", "info", "dim", "extra"):
            w.tag_configure(tag, foreground=pal[tag])

    # ------------------------------------------------------------------ selection in the tree
    def _put(self, s, tag=None):
        self.txt.insert("end", s, tag) if tag else self.txt.insert("end", s)

    def on_select(self, _e=None):
        n = self.current()
        sel = self.tree.selection()
        if self.guide_ctx is not None and (not sel or sel[0] != getattr(self, "_ctx_iid", None)):
            self.guide_ctx = None
        if n is not None:
            lid = n[1].id if n[0] in ("lp", "side") else n[1].lp
            if lid != self.guide_lp.get():
                self.guide_lp.set(lid)
                self._fill_param_menu()
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        if n is None:
            self.lbl_title.config(text=tl("Select an LP, a side or a track"))
            self.txt.configure(state="disabled")
            return
        if n[0] == "track":
            self.fr_lp.pack_forget()
            self.fr_track.pack(fill="x", pady=(0, 6), before=self.note_row)
            self._show_track(n[1])
        else:
            self.fr_track.pack_forget()
            self.fr_lp.pack(fill="x", pady=(0, 6), before=self.note_row)
            self._show_lp(n[1], n[2] if n[0] == "side" else None)
        self.txt.configure(state="disabled")

    def _show_track(self, t):
        self.lbl_title.config(text=t.title)
        self._put(tl("What the track is for\n"), "h")
        self._put(t.purpose + "\n")
        self._put(tl("What we evaluate\n"), "h")
        self._put(t.does + "\n")
        if t.partner:
            self._put(tl("Supplementary file\n"), "h")
            self._put(t.partner[1] + (tl(" - REQUIRED") if t.partner[2] else tl(" - optional")) + "\n")
        if t.extras:
            self._put(tl("EXTRA - not in the LP instructions\n"), "extra")
            for e in t.extras:
                self._put("• " + e + "\n")
        ps = guide.params_for_track(t.lp, t.no)
        if ps or self.guide_ctx:
            self._put(tl("\nWhich parameter is set according to this track\n"), "h")
            if self.guide_ctx and self.guide_ctx[1] is not None:
                pid, rel = self.guide_ctx
                self._put(tl("You came to this track from the menu Parameter ▸ %s: [%s] %s\n") % (guide.PARAM_BY_ID[pid].short, rel.role, rel.why), "extra")
            if ps:
                self._put(tl("Main/indirect track for: %s. After changing these parameters also measure the check tracks again (menu Parameter ▸ … ▸ Description, couplings and what to measure again).\n") %
                          ", ".join(guide.PARAM_BY_ID[p].short for p in ps))
        self._put(tl("\nLast measurement\n"), "h")
        recs = history.load()
        if t.lp == "ortofon":
            # the same track is on both sides of the LP - we show each side separately
            shown = False
            for sd in ("A", "B"):
                r = history.last_for_track(t.key, side=sd, recs=recs)
                if r:
                    shown = True
                    self._put(tl("Side %s: ") % sd, "dim")
                    self._put(history.describe_record(r, with_metrics=False, header=False) + "\n\n")
            if not shown:
                r = history.last_for_track(t.key, recs=recs)
                self._put(history.describe_record(r) + "\n")
        else:
            self._put(history.describe_record(history.last_for_track(t.key, recs=recs)) + "\n")

    def _refresh_reedit(self):
        """Enables the button for returning to the editing of tracks if a saved previous analysis of the chosen LP (side) exists."""
        n = self.current()
        self.sessions = []
        txt = tl("After the analysis you can return to the recording: correct the starts and ends of the tracks (also with the mouse in the graph) without loading the WAV again. Only the changed tracks are recalculated.")
        if n is not None and n[0] in ("lp", "side"):
            from . import session
            self.sessions = session.list_sessions(n[1].id, [n[2]] if n[0] == "side" else None)
            if self.sessions:
                x = self.sessions[0]
                names = ", ".join(os.path.basename(f) for f in x.get("files", []))
                txt = tl("Last analysis: %s (%s, sides %s)%s.") % (names, x.get("created", "?"), ", ".join(x.get("sides", [])),
                                                                   (tl(" - further saved: %d") % (len(self.sessions) - 1)) if len(self.sessions) > 1 else "")
        self.lbl_reedit.config(text=txt)
        self.btn_reedit.state(["!disabled"] if (self.sessions and not self.busy) else ["disabled"])

    def _show_lp(self, lp, side):
        self._refresh_reedit()
        if side:
            self.lbl_title.config(text=tl("%s - side %s") % (lp.name, side))
        else:
            self.lbl_title.config(text=lp.name)
        self._put(tl("Analysis of the whole side\n"), "h")
        self._put(tl("Record the whole side of the LP (or both sides) into a single WAV or FLAC file - you do not have to cut the recording. The "
                     "program finds the individual tracks itself, analyses each with the appropriate analysis and when finished saves a summary PDF "
                     "report (the summary on the first page, then the details for each track) next to the recording. If the tracks cannot be found, the "
                     "program says so.\nLP eccentricity and warp are recognised and subtracted from the result when measuring the speed variation.\n"))
        self._put(tl("Last measurements\n"), "h")
        recs = history.load()
        by = history.last_by_track(lp.id, side=(side if lp.id == "ortofon" else None), recs=recs)
        tracks = tracks_with_drop(lp, side)
        latest = ""
        for t in tracks:
            r = by.get(t.no)
            if r is None:
                self._put(tl("  %2d  - not measured yet\n") % t.no, "dim")
                continue
            ts = r.get("ts", "?")
            latest = max(latest, ts)
            worst = r.get("worst", "")
            pr = r.get("primary")
            val = ""
            if pr and pr[0] in r.get("key", {}):
                val = "  %s: %s %s" % (tl(pr[1]), num(r["key"][pr[0]], 2), pr[2])
            self._put("  %2d  %s  " % (t.no, ts))
            self._put(LEVEL_SYM.get(worst, " "), worst if worst in ("ok", "warn", "bad") else None)
            self._put(val + "\n")
        if latest:
            self._put(tl("\nLatest measurement in this overview: %s\n") % latest, "dim")

    # ------------------------------------------------------------------ starting
    def _set_busy(self, on):
        self.busy = on
        st = ["disabled"] if on else ["!disabled"]
        self.btn_track.state(st)
        if hasattr(self, "btn_ecc"):
            self.btn_ecc.state(st)
        if hasattr(self, "btn_synth"):
            self.btn_synth.state(st)
        for b in self.lp_buttons:
            b.state(st)
        if hasattr(self, "btn_reedit"):
            self.btn_reedit.state(["disabled"] if (on or not self.sessions) else ["!disabled"])
        if on:
            self.pb.configure(mode="indeterminate")
            self.pb.start(12)
            self.btn_pdf.state(["disabled"])
            self.btn_dir.state(["disabled"])
        else:
            self.pb.stop()
            self.pb.configure(mode="determinate", value=0)

    def _ask_file(self, title):
        return filedialog.askopenfilename(title=title, filetypes=FILETYPES)

    def start_track(self):
        if self.busy:
            return
        t = self.current_track()
        if t is None:
            messagebox.showinfo(tl("Select a track"), tl("First select a track on the left."))
            return
        path = self._ask_file(tl("Select WAV/FLAC for: ") + t.title)
        if not path:
            return
        try:
            with AudioSource(path, self.setup.stretch) as src:
                dur = src.duration
        except WavError as e:
            messagebox.showerror(tl("The file cannot be loaded"), str(e))
            return
        if dur > 150:
            if not messagebox.askyesno(tl("Long file"), tl("The file lasts %.1f min - it looks like a recording of a whole side of an LP.\n\nTo analyse the whole side click the name of the LP "
                                                            "or the side on the left.\n\nDo you want to analyse the file as a single track anyway (%s)?") % (dur / 60.0, t.title)):
                return
        partner = None
        if t.partner:
            want = messagebox.askyesno(
                tl("Supplementary file"),
                tl("For a complete evaluation select the file %s:\n\n%s\n\nDo you want to select it now?") % (tl("is REQUIRED") if t.partner[2] else tl("is suitable"), t.partner[1]))
            if want:
                partner = self._ask_file(tl("Supplementary file: ") + t.partner[1]) or None
        self._run_track(path, t, partner)

    def _run_track(self, path, t, partner=None):
        """Analysis of a single track from the file `path` (in a thread) + PDF report; common to the choice of a file and to a recording from the recording module."""
        note = self.note.get().strip()
        setup = self.setup
        self._set_busy(True)

        def work():
            try:
                from .core import run_analysis
                from .report import build_report, save_pdf
                res = run_analysis(path, t, setup, partner_path=partner, note=note,
                                   progress=lambda m: self.q.put(("progress", m)))
                self.q.put(("progress", tl("Creating the report…")))
                figs = build_report(res, setup)
                out = single_pdf_path(path, t)
                save_pdf(figs, out, res)
                self.q.put(("done_track", (res, out)))
            except (AnalysisError, WavError) as e:
                self.q.put(("error", str(e)))
            except Exception as e:
                self.q.put(("crash", self._log_crash(e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(100, self.poll)

    def start_side(self, mode):
        if self.busy:
            return
        n = self.current()
        if n is None or n[0] == "track":
            messagebox.showinfo(tl("Select an LP"), tl("First select an LP or its side on the left."))
            return
        lp = n[1]
        if mode == "A":
            p = self._ask_file(tl("Recording of side A - %s") % lp.short)
            jobs = [(p, ["A"])] if p else None
        elif mode == "B":
            p = self._ask_file(tl("Recording of side B - %s") % lp.short)
            jobs = [(p, ["B"])] if p else None
        elif mode == "AB1":
            p = self._ask_file(tl("Recording of both sides (A and B in one file) - %s") % lp.short)
            jobs = [(p, ["A", "B"])] if p else None
        else:
            pa = self._ask_file(tl("Recording of side A - %s") % lp.short)
            jobs = None
            if pa:
                pb = self._ask_file(tl("Recording of side B - %s") % lp.short)
                if pb:
                    jobs = [(pa, ["A"]), (pb, ["B"])]
        if not jobs:
            return
        try:
            only = guide.parse_tracks(self.only_var.get(), lp.id)
        except ValueError as e:
            messagebox.showerror(tl("Track list"), str(e))
            return
        from .sidejob import default_pdf_path
        sides = [s for _, ss in jobs for s in ss]
        out = default_pdf_path(jobs[0][0], sides)
        note = self.note.get().strip()
        setup = self.setup
        use_review = bool(self.review_on.get())
        workers = self._workers()
        self._set_busy(True)
        self.status.set(tl("Starting the analysis…"))

        def work():
            try:
                from .sidejob import run_side_job
                run = run_side_job(jobs, lp.id, setup, out, progress=lambda m: self.q.put(("progress", m)), note=note,
                                   review=(lambda *a: self._review_cb(lp.id, *a)) if use_review else None, workers=workers, only=only)
                self.q.put(("done_side", run))
            except (AnalysisError, WavError) as e:
                self.q.put(("error", str(e)))
            except Exception as e:
                from .sides import DetectionError
                from .sidejob import UserCancelled
                if isinstance(e, DetectionError):
                    self.q.put(("error", str(e)))
                elif isinstance(e, UserCancelled):
                    self.q.put(("cancel", None))
                else:
                    self.q.put(("crash", self._log_crash(e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(100, self.poll)

    def _on_close(self):
        """Closing the window during an analysis: stops the worker processes (otherwise the program would wait until the started tracks are calculated)."""
        try:
            from . import parallel
            parallel.abort_all()
        except Exception:
            pass
        self.destroy()

    def _workers(self):
        """Number of processes for the parallel analysis from the list in the window (None = automatic)."""
        from . import parallel
        return parallel.requested_workers(self.workers_var.get())

    def start_reedit(self):
        """Return to an already analysed recording: opens the check of the tracks again (with the saved manual edits) without a new detection and without a new
        choice of a file and recalculates only the tracks whose start or end has changed."""
        if self.busy:
            return
        n = self.current()
        if n is None or n[0] == "track":
            return
        from . import session
        lp = n[1]
        found = session.list_sessions(lp.id, [n[2]] if n[0] == "side" else None)
        if not found:
            messagebox.showinfo(tl("Editing tracks"), tl("No analysis of the whole side has been saved for this LP yet to return to."))
            return
        info = found[0] if len(found) == 1 else SessionPicker(self, found).pick()
        if info is None:
            return
        try:
            prior = session.load_prior(info)
        except Exception as e:
            messagebox.showerror(tl("Editing tracks"), tl("The saved analysis could not be loaded:\n%s") % e)
            return
        jobs = []
        for pj in prior.jobs:
            path = pj.path
            if not os.path.isfile(path):
                path = self._ask_file(tl("The recording was not found (%s) - select it") % os.path.basename(pj.path))
                if not path:
                    return
            jobs.append((path, list(pj.sides)))
        from .sidejob import default_pdf_path
        out = default_pdf_path(jobs[0][0], [s_ for _, ss in jobs for s_ in ss], outdir=os.path.dirname(prior.pdf) if prior.pdf else None)
        setup = self.setup
        workers = self._workers()
        self._set_busy(True)
        self.status.set(tl("Loading the saved analysis…"))

        def work():
            try:
                from .sidejob import run_side_job
                run = run_side_job(jobs, lp.id, setup, out, progress=lambda m: self.q.put(("progress", m)), note=prior.note,
                                   review=lambda *a: self._review_cb(lp.id, *a), prior=prior, workers=workers)
                self.q.put(("done_side", run))
            except (AnalysisError, WavError) as e:
                self.q.put(("error", str(e)))
            except Exception as e:
                from .sides import DetectionError
                from .sidejob import UserCancelled, NothingChanged
                if isinstance(e, DetectionError):
                    self.q.put(("error", str(e)))
                elif isinstance(e, UserCancelled):
                    self.q.put(("cancel", None))
                elif isinstance(e, NothingChanged):
                    self.q.put(("nochange", str(e)))
                else:
                    self.q.put(("crash", self._log_crash(e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(100, self.poll)

    def _review_cb(self, lp_id, name, fs, nsamples, det, sides):
        """Called from the analysis thread: the dialog of the check of the track assignment is shown in the main thread and the thread waits for the answer."""
        from .sidejob import UserCancelled
        box, ev = {}, threading.Event()
        self.q.put(("review", (lp_id, name, fs, nsamples, det, sides, box, ev)))
        ev.wait()
        if box.get("det") is None:
            raise UserCancelled()
        return box["det"]

    def _show_review(self, payload):
        from .reviewgui import ReviewDialog
        lp_id, name, fs, nsamples, det, sides, box, ev = payload
        try:
            dlg = ReviewDialog(self, name, fs, nsamples, det, sides, lp_id)
            self.wait_window(dlg)
            box["det"] = dlg.result
        except Exception as e:                 # an error of the dialog must not block the analysis thread
            self._log_crash(e)
            box["det"] = det
        finally:
            ev.set()

    @staticmethod
    def _log_crash(e):
        tb = traceback.format_exc()
        try:
            (config_dir() / "error.log").write_text(tb, encoding="utf-8")
        except Exception:
            pass
        return "%s: %s" % (type(e).__name__, e)

    def poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "progress":
                    self.status.set(payload)
                    continue
                if kind == "review":
                    self._show_review(payload)
                    continue
                self._set_busy(False)
                if kind == "done_ecc":
                    self._finish_ecc(*payload)
                elif kind == "done_synth":
                    self._finish_synth(payload)
                elif kind == "done_track":
                    self._finish_track(*payload)
                elif kind == "done_side":
                    self._finish_side(payload)
                elif kind == "cancel":
                    self.status.set(tl("The analysis was cancelled."))
                elif kind == "nochange":
                    self.status.set(payload)
                    messagebox.showinfo(tl("No change"), payload)
                elif kind == "error":
                    self.status.set(tl("The analysis failed: %s") % payload)
                    messagebox.showerror(tl("The analysis could not be completed"), payload)
                else:
                    self.status.set(tl("Unexpected error."))
                    messagebox.showerror(tl("Unexpected error"), tl("%s\n\nDetails: %s") % (payload, config_dir() / "error.log"))
                return
        except queue.Empty:
            pass
        if self.busy:
            self.after(100, self.poll)

    # ------------------------------------------------------------------ results
    def _result_pane(self, title):
        self.lbl_title.config(text=title)
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")

    def _pdf_ready(self, path):
        self.last_pdf = path
        self.btn_pdf.state(["!disabled"])
        self.btn_dir.state(["!disabled"])
        if self.auto_open.get():
            open_path(path)

    def _finish_track(self, res, pdf):
        self._result_pane(tl("Result: %s") % res.track.title)
        self._put(tl("Summary\n"), "h")
        for f in res.findings:
            self._put("%s " % LEVEL_SYM.get(f.level, " "), f.level)
            self._put(f.text + "\n")
        self._put(tl("\nWhat to fine-tune and how\n"), "h")
        if res.actions:
            for i, a in enumerate(res.actions, 1):
                self._put("%d. %s\n" % (i, a))
        else:
            self._put(tl("No intervention is needed.\n"))
        if getattr(res, "recheck", None):
            self._put(tl("\nWhat to measure again after the adjustment (without recording the whole LP)\n"), "h")
            for t_ in res.recheck:
                self._put("• %s\n" % t_)
        labs = [e.label for e in getattr(res, "edits", []) if e.label]
        if labs:
            self._put(tl("\nSignal adjustments before the analysis: %s (details are in the PDF)\n") % " · ".join(labs), "dim")
        self._put(tl("\nPDF report: %s\n") % pdf, "dim")
        self.txt.configure(state="disabled")
        self.status.set(tl("Done, report saved: %s") % pdf)
        self._pdf_ready(pdf)

    def open_ecc(self):
        if self.busy:
            return
        EccDialog(self)

    def open_compare(self):
        """Comparison of any two measurements from the history (reads only the history, so it can also be opened during an analysis)."""
        CompareDialog(self)

    def open_history(self, lp_id=None):
        """History of measurements: editing of notes and printing to PDF (reads and changes only the history, so it can also be opened during an analysis)."""
        from .histgui import HistoryDialog
        HistoryDialog(self, lp_id)

    def open_evolution(self, lp_id=None):
        """Development of the setup over time: tables and graphs of the quantities from the history."""
        from .histgui import EvolutionDialog
        EvolutionDialog(self, lp_id)

    def open_file(self, path):
        """Opens a file in the default application (separately, so that it can be replaced in tests or in another interface)."""
        open_path(path)

    def open_recorder(self):
        """Recording module and live analysis (since 0.10.0): one window at a time."""
        w = getattr(self, "_rec_win", None)
        try:
            if w is not None and w.winfo_exists():
                w.deiconify()
                w.lift()
                return
        except tk.TclError:
            pass
        from .rec.gui import RecorderWindow
        self._rec_win = RecorderWindow(self)

    def analyze_recording(self, path, lp_id, track_no):
        """A recording from the recording module → analysis in the main window (as a single track if one is selected; otherwise it only offers the file)."""
        if self.busy:
            messagebox.showinfo(tl("Analysis running"), tl("Wait for the running analysis to finish."))
            return
        from .catalog import get_track, DROP_NO
        if track_no is None:
            messagebox.showinfo(tl("Recording saved"), tl("The file is saved:\n\n%s\n\nTo analyse the whole side use it in the main window: select an LP or a side on the left and choose "
                                                           "“Analyse the whole side”.") % path)
            return
        self._run_track(path, get_track(lp_id, track_no))

    def open_synth(self):
        if self.busy:
            return
        SynthDialog(self)

    def start_synth(self, lp_ids, fs, bits, outdir, labels):
        from . import synth
        self._set_busy(True)
        self.status.set(tl("Generating the ideal Test LP…"))

        def work():
            try:
                out = []
                names = {lp.id: lp.short for lp in LPS}
                for k, lid in enumerate(lp_ids):
                    path = os.path.join(outdir, synth.default_filename(lid, fs, bits))

                    def prog(fr, msg, lid=lid, k=k):
                        self.q.put(("progress", tl("Generating %s (%d/%d): %d %% - %s") % (names[lid], k + 1, len(lp_ids), int(fr * 100), msg)))
                    out.append(synth.synth_lp(lid, path, fs=fs, bits=bits, progress=prog, labels=labels))
                    out[-1]["lp"] = lid
                self.q.put(("done_synth", out))
            except Exception as e:
                self.q.put(("crash", self._log_crash(e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(100, self.poll)

    def _finish_synth(self, results):
        self._result_pane(tl("Ideal Test LP - reference recordings generated"))
        names = {lp.id: lp.name for lp in LPS}
        self._put(tl("Created files\n"), "h")
        for r in results:
            m, sec = divmod(int(round(r["duration_s"])), 60)
            self._put("✓ ", "ok")
            self._put("%s\n" % names[r["lp"]])
            self._put("    %s\n" % r["path"], "dim")
            self._put(tl("    %d:%02d min, %g kHz / %d bit, %s MB, tracks: %d\n") % (m, sec, r["fs"] / 1000.0, r["bits"], num(r["size"] / 1e6, 0), len(r["tracks"])), "dim")
            if r.get("labels"):
                self._put(tl("    track markers (Audacity): %s\n") % os.path.basename(r["labels"]), "dim")
        self._put(tl("\nHow to use it\n"), "h")
        self._put(tl("• Open the file in Audacity (or another editor) next to your own recording and compare the shape of the waveforms and "
                     "spectrograms; the marker file is imported in Audacity via File → Import → Labels.\n"))
        self._put(tl("• You can also analyse the file in this application (Analyse the whole side) - it shows what the report looks like with a perfect "
                     "recording (everything fine, deviations 0 dB, crosstalk at the level of numerical noise).\n"))
        self._put(tl("• Levels: the 1 kHz reference tone = −21 dBFS RMS per active channel (as in your recordings), the AP “−20 dBu” tracks 24 dB "
                     "lower. A real recording differs in level according to the gain of the preamp; the shape and the level ratios are the same.\n"))
        self.txt.configure(state="disabled")
        self.status.set(tl("Done: %s") % ", ".join(os.path.basename(r["path"]) for r in results))
        self.last_pdf = results[0]["path"]
        self.btn_dir.state(["!disabled"])

    def start_ecc(self, files, angles, lp_id, track_no, side, ccw):
        setup = self.setup
        stem = os.path.splitext(files[0])[0]
        out = "%s_excentricita_%s%d_%s.pdf" % (stem, lp_id, track_no, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        if not os.access(os.path.dirname(os.path.abspath(out)), os.W_OK):
            d = os.path.join(os.path.expanduser("~"), "Documents", "VinylSetupAnalyzer")
            os.makedirs(d, exist_ok=True)
            out = os.path.join(d, os.path.basename(out))
        self._set_busy(True)
        self.status.set(tl("Measuring the eccentricity…"))

        def work():
            try:
                from .eccrot import run_compare
                cmp, meta, path = run_compare(files, angles, lp_id, track_no, side, setup, ccw=ccw, out_pdf=out,
                                              progress=lambda m: self.q.put(("progress", m)))
                self.q.put(("done_ecc", (cmp, meta, path)))
            except (AnalysisError, WavError) as e:
                self.q.put(("error", str(e)))
            except Exception as e:
                self.q.put(("crash", self._log_crash(e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(100, self.poll)

    def _finish_ecc(self, cmp, meta, path):
        self._result_pane(tl("Eccentricity: comparison of measurements - %s") % meta["track_title"])
        lv = {"lp": "info", "device": "warn", "mixed": "warn", "unsure": "warn", "none": "ok"}.get(cmp["verdict"], "info")
        names = {"lp": tl("Cause: off-centre LP"), "device": tl("Cause: turntable (platter/spindle/bearing)"), "mixed": tl("Cause: a mix of the LP and the turntable"),
                 "unsure": tl("The cause could not be determined reliably"), "none": tl("The eccentricity is negligible")}
        self._put(tl("Result\n"), "h")
        self._put("%s " % LEVEL_SYM.get(lv, " "), lv)
        self._put(names.get(cmp["verdict"], "") + "\n")
        self._put(cmp["text"] + "\n")
        conf = {"high": tl("high", "f."), "medium": tl("medium", "f."), "low": tl("low", "f.")}.get(cmp.get("confidence"), "")
        if conf:
            self._put(tl("\nCertainty of the result: %s%s\n") % (conf, (" - " + "; ".join(cmp.get("reasons", []))) if cmp.get("reasons") else ""), "dim")
        for k, (m, a) in enumerate(zip(cmp["meas"], cmp["angles"]), 1):
            self._put(tl("Measurement %d (rotation %s°): amplitude %s %%, phase %s°\n") % (k, num(a - cmp["angles"][0], 0), num(m["amp"], 3), num(m["phase_deg"], 0)), "dim")
        self._put(tl("\nPDF report: %s\n") % path, "dim")
        self.txt.configure(state="disabled")
        self.status.set(tl("Done, report saved: %s") % path)
        self._pdf_ready(path)

    def _finish_side(self, run):
        from .summary import entry_level
        self._result_pane(tl("Analysis result - %s") % ", ".join(tl("side %s") % s for s in run.sides))
        n = {"ok": 0, "warn": 0, "bad": 0, "missing": 0}
        for e in run.entries:
            lv = entry_level(e)
            lv = "bad" if lv == "error" else lv
            n[lv] = n.get(lv, 0) + 1
        self._put(tl("Tracks: %d - OK %d, with a warning %d, with a problem %d, not found %d\n") % (
            len(run.entries), n["ok"], n["warn"], n["bad"], n["missing"]), "h")
        for lv, t in run.messages:
            self._put("%s " % LEVEL_SYM.get(lv, " "), lv)
            self._put(t + "\n")
        try:
            from . import priority
            fi = priority.focus_items(priority.values_from_entries(run.entries))
        except Exception:
            fi = []
        if len(fi) >= 3:
            self._put(tl("\nWhat to focus on (influence of the quantities on the sound)\n"), "h")
            for it in fi:
                self._put("%s " % LEVEL_SYM.get(it["level"], " "), it["level"])
                self._put(it["text"] + "\n")
        self._put(tl("\nTrack overview\n"), "h")
        multi = len(set(e.side for e in run.entries)) > 1
        for e in run.entries:
            lv = entry_level(e)
            self._put("%s " % LEVEL_SYM.get(lv, " "), lv if lv in ("ok", "warn", "bad") else "dim")
            head = ("%s: " % e.side if multi else "") + e.track.title
            if e.status == "missing":
                self._put(tl("%s - not found\n") % head)
            elif e.status == "error":
                self._put(tl("%s - error: %s\n") % (head, e.error))
            else:
                top = next((f.text for f in e.result.findings if f.level in ("bad", "warn")), tl("OK"))
                self._put("%s - %s\n" % (head, top.split(". ")[0].strip()))
        self._put(tl("\nPDF report (summary on the first page): %s\n") % run.pdf_path, "dim")
        for d in getattr(run, "debug_files", []):
            self._put(tl("Detection tuning file (no audio, small - it can be sent for tuning the track recognition): %s\n") % d, "dim")
        self._put(tl("Analysis duration: %d s\n") % run.seconds, "dim")
        if run.session_id:
            self._put(tl("\nIf a track does not have the correct start or end: click “Edit the tracks of the last analysis…” - the track check opens with "
                         "your edits (without loading the WAV again, the starts/ends can be dragged with the mouse) and only the changed tracks are "
                         "recalculated.\n"), "dim")
        self.txt.configure(state="disabled")
        self.status.set(tl("Done, report saved: %s") % run.pdf_path)
        self._refresh_reedit()
        self._pdf_ready(run.pdf_path)

    # ------------------------------------------------------------------ dialogs
    def open_setup(self):
        SetupDialog(self)

    def open_help(self):
        from .helptext import build_help
        w = tk.Toplevel(self)
        w.title(tl("Help - description of the analyses"))
        fit_geometry(w, 900, 700)
        fr = ttk.Frame(w)
        fr.pack(fill="both", expand=True)
        t = tk.Text(fr, wrap="word", font=("Menlo", 10) if sys.platform == "darwin" else ("Courier", 10), padx=8, pady=8)
        sb = ttk.Scrollbar(fr, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        t.insert("1.0", build_help())
        self.style_text(t)
        t.configure(state="disabled")
        self._extra_texts = [x for x in getattr(self, "_extra_texts", []) if x.winfo_exists()] + [t]


class SetupDialog(tk.Toplevel):
    FIELDS = [
        ("rpm", tl("Rotation speed during recording [rpm]  (45 = the audio is evaluated as at 33⅓)"), "combo", ["33.333", "45"]),
        ("mains_hz", tl("Mains frequency [Hz]"), "combo", ["50", "60"]),
        ("arm_name", tl("Arm - name"), "text", None),
        ("arm_eff_length_mm", tl("Arm - effective length [mm]  (used for the geometry check from the LP)"), "num", None),
        ("arm_eff_mass_g", tl("Arm - effective mass [g]"), "num", None),
        ("cart_name", tl("Cartridge - name"), "text", None),
        ("cart_type", tl("Cartridge - type"), "combo", ["MM", "MI", "MC"]),
        ("cart_mass_g", tl("Cartridge - mass [g]"), "num", None),
        ("hardware_mass_g", tl("Extra screws/headshell/adapter [g]"), "num", None),
        ("compliance_cu", tl("Cartridge compliance [10⁻⁶ cm/dyn = µm/mN]"), "num", None),
        ("compliance_at_hz", tl("Compliance specified at [Hz]"), "combo", ["10", "100"]),
        ("vtf_rec_g", tl("Recommended tracking force VTF [g]"), "num", None),
        ("vtf_set_g", tl("Set tracking force VTF [g]"), "num", None),
        ("trackability_um", tl("Specified ability to track @315 Hz [µm]"), "num", None),
        ("load_r_kohm", tl("Load - resistance [kΩ]  (so far only for the report)"), "num", None),
        ("load_c_pf", tl("Load - capacitance [pF]  (so far only for the report)"), "num", None),
        ("phono_eq", tl("Phono preamp correction (RIAA = standard)"), "combo", [tl("RIAA"), tl("none")]),
        (None, tl("Tonearm geometry - from it the cartridge angle and the pivot-to-spindle distance are verified electrically from Track 9 (Baerwald/Löfgren/Stevenson)"), "head", None),
        ("align_preset", tl("What the arm is set up to"), "preset", None),
        ("arm_pivot_dist_mm", tl("Custom: pivot-to-spindle distance [mm]  (= length − overhang)"), "num", None),
        ("arm_offset_deg", tl("Custom: cartridge offset angle β [°]"), "num", None),
        ("geom_slide_mm", tl("Arm base shift with the micrometer relative to this setup [mm]  (+ = away from the spindle)"), "num", None),
        ("geom_shift_mm", tl("Cartridge shift in the headshell relative to this setup [mm]  (+ = stylus forward)"), "num", None),
        ("geom_rot_deg", tl("Cartridge rotation relative to this setup [°]  (+ = clockwise)"), "num", None),
        (None, tl("Platter mat, puck and stand - recorded in the reports and the history; the 3D simulation (sim3d) derives the arm height above the record from them and draws them"), "head", None),
        ("mat_name", tl("Platter mat - name (e.g. Hexmat Eclipse)"), "text", None),
        ("mat_mm", tl("Platter mat - thickness [mm]  (0 = the original mat of the turntable)"), "num", None),
        ("puck_name", tl("Puck / clamp - name"), "text", None),
        ("puck_g", tl("Puck / clamp - mass [g]"), "num", None),
        ("rack_name", tl("Stand under the turntable - name (e.g. IsoHertz T1)"), "text", None),
    ]
    PRESET_NAMES = [(k, v[0]) for k, v in geometry.PRESETS.items()] + [("custom", tl("Custom (I enter the distance and the angle)"))]

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title(tl("Turntable and cartridge setup"))
        self.transient(app)
        self.configure(background=app.pal["win"] if app.tk.call("tk", "windowingsystem") != "aqua" else self.cget("background"))
        self.vars = {}
        fr = ttk.Frame(self, padding=12)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text=tl("The data are saved and used in the analyses and in the report. Leave optional fields empty or 0."),
                  wraplength=520).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        for i, (key, label, kind, opts) in enumerate(self.FIELDS, start=1):
            if kind == "head":
                ttk.Label(fr, text=label, style="Accent.TLabel", wraplength=560).grid(row=i, column=0, columnspan=2, sticky="w", pady=(10, 2))
                continue
            ttk.Label(fr, text=label).grid(row=i, column=0, sticky="w", pady=2, padx=(0, 10))
            if key == "phono_eq":
                init = tl("RIAA") if getattr(app.setup, key) == "riaa" else tl("none")
            elif kind == "preset":
                init = dict(self.PRESET_NAMES).get(getattr(app.setup, key), self.PRESET_NAMES[0][1])
            else:
                init = self._fmt(getattr(app.setup, key))
            v = tk.StringVar(value=init)
            self.vars[key] = v
            if kind == "combo":
                w = ttk.Combobox(fr, textvariable=v, values=opts, width=16)
            elif kind == "preset":
                w = ttk.Combobox(fr, textvariable=v, values=[n for _, n in self.PRESET_NAMES], width=34, state="readonly")
            else:
                w = ttk.Entry(fr, textvariable=v, width=18)
            w.grid(row=i, column=1, sticky="w", pady=2)
            v.trace_add("write", lambda *a: self.update_res())
        self.lbl = ttk.Label(fr, text="", style="Accent.TLabel")
        self.lbl.grid(row=len(self.FIELDS) + 1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        bt = ttk.Frame(fr)
        bt.grid(row=len(self.FIELDS) + 2, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(bt, text=tl("Save"), command=self.save).pack(side="left", padx=4)
        ttk.Button(bt, text=tl("Cancel"), command=self.destroy).pack(side="left")
        self.update_res()
        self.grab_set()

    @staticmethod
    def _fmt(v):
        if isinstance(v, float):
            return ("%g" % v) if v else ""
        return str(v)

    def _collect(self):
        s = Setup()
        for key, label, kind, opts in self.FIELDS:
            if kind == "head":
                continue
            raw = self.vars[key].get()
            if kind == "preset":
                setattr(s, key, next((k for k, n in self.PRESET_NAMES if n == raw), "baerwald"))
            elif kind == "text":
                setattr(s, key, raw.strip())
            elif key == "cart_type":
                setattr(s, key, raw.strip().upper() or "MM")
            elif key == "phono_eq":
                setattr(s, key, "riaa" if raw.strip().lower().startswith("r") or not raw.strip() else "none")
            elif key == "compliance_at_hz":
                setattr(s, key, 100 if _f(raw, 10) >= 50 else 10)
            elif key == "rpm":
                setattr(s, key, 45.0 if _f(raw, 33.333) > 40 else 33.333)
            elif key == "mains_hz":
                setattr(s, key, 60.0 if _f(raw, 50) > 55 else 50.0)
            else:
                setattr(s, key, _f(raw, 0.0))
        return s

    def update_res(self):
        try:
            s = self._collect()
            r = s.resonance_hz()
            txt = ((tl("Calculated arm/cartridge resonance: %.1f Hz (recommended ~8-12 Hz)") % r) if r else
                   tl("To calculate the resonance enter the masses and the compliance."))
            gg = s.geometry()
            if gg is not None:
                L1, d1, b1, d0, b0 = gg
                nr = geometry.null_radii(L1, d1, b1)
                txt += tl("\nGeometry after the changes: effective length %.2f mm, overhang %.2f mm, angle β %.2f°%s.") % (
                    L1, L1 - d1, b1, (tl(", null points %.1f and %.1f mm") % nr) if nr else "")
            elif s.arm_eff_length_mm > 0 and s.align_preset == "custom":
                txt += tl("\nFor a custom setup enter both the pivot-to-spindle distance and the angle β.")
            self.lbl.config(text=txt, wraplength=560, justify="left")
        except ValueError:
            self.lbl.config(text=tl("Invalid number in one of the fields."))

    def save(self):
        try:
            s = self._collect()
        except ValueError:
            messagebox.showerror(tl("Invalid number"), tl("Check the numeric fields."), parent=self)
            return
        save_setup(s)
        self.app.setup = s
        try:
            self.app._sync_speed()
        except Exception:
            pass
        self.destroy()


class SessionPicker(tk.Toplevel):
    """Selection from the saved analyses of a whole side (when there are several)."""

    def __init__(self, app, sessions):
        super().__init__(app)
        self.app = app
        self.sessions = sessions
        self.chosen = None
        self.title(tl("Which analysis to adjust?"))
        self.transient(app)
        if app.tk.call("tk", "windowingsystem") != "aqua":
            self.configure(background=app.pal["win"])
        fr = ttk.Frame(self, padding=12)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text=tl("Select an analysis (the newest is at the top). The track check is opened again from the selected one.")).pack(anchor="w")
        self.tv = ttk.Treeview(fr, columns=("when", "sides", "file"), show="headings", selectmode="browse", height=min(len(sessions), 10))
        for c, t, w in (("when", tl("Analysis"), 140), ("sides", tl("Sides"), 60), ("file", tl("Recording"), 420)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="w")
        for k, x in enumerate(sessions):
            self.tv.insert("", "end", iid=str(k), values=(x.get("created", "?"), ", ".join(x.get("sides", [])),
                                                            ", ".join(os.path.basename(f) for f in x.get("files", []))))
        self.tv.pack(fill="both", expand=True, pady=8)
        self.tv.selection_set("0")
        self.tv.bind("<Double-1>", lambda e: self.ok())
        bt = ttk.Frame(fr)
        bt.pack(fill="x")
        ttk.Button(bt, text=tl("Edit tracks"), command=self.ok).pack(side="right")
        ttk.Button(bt, text=tl("Cancel"), command=self.destroy).pack(side="right", padx=8)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def ok(self):
        sel = self.tv.selection()
        if sel:
            self.chosen = self.sessions[int(sel[0])]
        self.destroy()

    def pick(self):
        self.wait_window(self)
        return self.chosen


class EccDialog(tk.Toplevel):
    """Eccentricity: comparison of 2-4 measurements of the same track with the LP rotated differently on the platter."""
    NMEAS = 3

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title(tl("Eccentricity: comparison of measurements (LP rotated on the platter)"))
        self.transient(app)
        if app.tk.call("tk", "windowingsystem") != "aqua":
            self.configure(background=app.pal["win"])
        fr = ttk.Frame(self, padding=12)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, wraplength=640, justify="left", text=(
            tl("Distinguishing an off-centre LP from a turntable fault (platter, spindle, bearing): measure the same long tone track (e.g. AP "
               "Track 1 - 1 kHz) several times; rotate the LP on the platter for each measurement. Best by 180° (the direction of rotation does "
               "not matter), 90° is also possible. A recording of the whole side of the LP is enough (the track is found automatically), or a "
               "file with only this track. The speed-variation component that rotates with the LP belongs to the LP; the component that stays "
               "belongs to the turntable."))).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        self.lp_var = tk.StringVar()
        self.lps = {lp.short: lp for lp in LPS}
        cur = app.current()
        default_lp = cur[1] if cur and cur[0] in ("lp", "side") else LPS[0]
        ttk.Label(fr, text=tl("Test LP:")).grid(row=1, column=0, sticky="w")
        self.cb_lp = ttk.Combobox(fr, textvariable=self.lp_var, values=list(self.lps), state="readonly", width=34)
        self.cb_lp.grid(row=1, column=1, columnspan=3, sticky="w", pady=2)
        self.lp_var.set(default_lp.short)
        ttk.Label(fr, text=tl("Track (long tone):")).grid(row=2, column=0, sticky="w")
        self.trk_var = tk.StringVar()
        self.cb_trk = ttk.Combobox(fr, textvariable=self.trk_var, state="readonly", width=60)
        self.cb_trk.grid(row=2, column=1, columnspan=3, sticky="w", pady=2)
        ttk.Label(fr, text=tl("Side of the LP with the track:")).grid(row=3, column=0, sticky="w", padx=(0, 10))
        self.side_var = tk.StringVar(value="A")
        self.cb_side = ttk.Combobox(fr, textvariable=self.side_var, values=["A", "B"], state="readonly", width=4)
        self.cb_side.grid(row=3, column=1, sticky="w", pady=2)
        self.cb_lp.bind("<<ComboboxSelected>>", lambda e: self._fill_tracks())
        ttk.Label(fr, text=tl("Measurement")).grid(row=4, column=0, sticky="w", pady=(10, 2))
        ttk.Label(fr, text=tl("Recording (WAV/FLAC)")).grid(row=4, column=1, sticky="w", pady=(10, 2))
        ttk.Label(fr, text=tl("Rotation of the LP [°]")).grid(row=4, column=3, sticky="w", pady=(10, 2))
        self.files, self.angles = [], []
        for k in range(self.NMEAS):
            ttk.Label(fr, text=(tl("%d. (default)") % (k + 1)) if k == 0 else ("%d.%s" % (k + 1, tl(" (optional)") if k > 1 else ""))).grid(row=5 + k, column=0, sticky="w")
            fv = tk.StringVar()
            av = tk.StringVar(value="0" if k == 0 else ("180" if k == 1 else ""))
            e = ttk.Entry(fr, textvariable=fv, width=54)
            e.grid(row=5 + k, column=1, sticky="we", pady=2)
            ttk.Button(fr, text="…", width=3, command=lambda v=fv: self._browse(v)).grid(row=5 + k, column=2, padx=4)
            ae = ttk.Entry(fr, textvariable=av, width=7)
            ae.grid(row=5 + k, column=3, sticky="w")
            if k == 0:
                ae.state(["disabled"])
            self.files.append(fv)
            self.angles.append(av)
        ttk.Label(fr, text=tl("Direction of LP rotation (seen from above):")).grid(row=9, column=0, sticky="w", pady=(8, 0))
        self.dir_var = tk.StringVar(value=tl("don't know / doesn't matter (180°)"))
        self.dir_cb = ttk.Combobox(fr, textvariable=self.dir_var, state="readonly", width=54,
                                   values=[tl("don't know / doesn't matter (180°)"), tl("counter-clockwise (seen from above)", "short"), tl("clockwise (seen from above)", "short")])
        self.dir_cb.grid(row=9, column=1, columnspan=3, sticky="w", pady=(8, 0))
        bt = ttk.Frame(fr)
        bt.grid(row=10, column=0, columnspan=4, sticky="e", pady=(12, 0))
        ttk.Button(bt, text=tl("Evaluate"), command=self.go).pack(side="left", padx=4)
        ttk.Button(bt, text=tl("Close"), command=self.destroy).pack(side="left")
        fr.columnconfigure(1, weight=1)
        self._fill_tracks()

    def _fill_tracks(self):
        lp = self.lps[self.lp_var.get()]
        tr = [t for t in lp.tracks if t.analyzer in ("tone", "wowflutter") and t.params.get("f0") and t.params.get("mode", "mono") == "mono"]
        self.tracks = {tl("Track %d - %s") % (t.no, t.label): t for t in tr}
        self.cb_trk.configure(values=list(self.tracks))
        pick = next((k for k, t in self.tracks.items() if lp.id == "ap" and t.no == 1), None) or (list(self.tracks)[0] if self.tracks else "")
        self.trk_var.set(pick)

    def _browse(self, var):
        p = filedialog.askopenfilename(title=tl("Recording of a track / side of the LP"), filetypes=FILETYPES, parent=self)
        if p:
            var.set(p)

    def go(self):
        files, angles = [], []
        for k in range(self.NMEAS):
            f = self.files[k].get().strip()
            if not f:
                continue
            try:
                a = float(self.angles[k].get().replace(",", ".") or ("0" if k == 0 else "nan"))
            except ValueError:
                messagebox.showerror(tl("Invalid angle"), tl("The rotation angle must be a number (in degrees)."), parent=self)
                return
            if a != a:
                messagebox.showerror(tl("The angle is missing"), tl("Enter the rotation angle of the LP for measurement no. %d.") % (k + 1), parent=self)
                return
            files.append(f)
            angles.append(a)
        if len(files) < 2:
            messagebox.showinfo(tl("Few measurements"), tl("Select at least two recordings (before and after rotating the LP)."), parent=self)
            return
        t = self.tracks.get(self.trk_var.get())
        if t is None:
            messagebox.showinfo(tl("Track"), tl("Select a track."), parent=self)
            return
        d = self.dir_var.get()
        ccw = {1: True, 2: False}.get(self.dir_cb.current())          # 0 = I don't know / it doesn't matter (180°)
        lp = self.lps[self.lp_var.get()]
        self.destroy()
        self.app.start_ecc(files, angles, lp.id, t.no, self.side_var.get(), ccw)


class CompareDialog(tk.Toplevel):
    """Comparison of any two measurements from the history: a table of quantities A (older) → B (newer), green = better, red = worse."""
    ALL = tl("All tracks")

    def __init__(self, app):
        super().__init__(app)
        from . import cmptable
        self.app, self.ct = app, cmptable
        self.title(tl("Comparison of two measurements from the history"))
        self.transient(app)
        fit_geometry(self, 920, 640)
        self.minsize(720, 420)
        if app.tk.call("tk", "windowingsystem") != "aqua":
            self.configure(background=app.pal["win"])
        fr = ttk.Frame(self, padding=10)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, wraplength=860, justify="left", style="Dim.TLabel", text=(
            tl("Select two measurements of the same test LP (e.g. before and after changing the VTA, azimuth or anti-skating). A measurement = "
               "one analysis of a side of an LP or of a track. The table shows each quantity from both measurements; the change of B relative to "
               "A is green if it is better, red if it is worse, grey within the measurement noise."))).pack(anchor="w")
        top = ttk.Frame(fr)
        top.pack(fill="x", pady=(8, 2))
        top.columnconfigure(1, weight=1)
        self.lps = {lp.short: lp for lp in LPS}
        cur = app.current()
        lp0 = LPS[0]
        if cur:
            obj = cur[1]
            lp0 = obj if hasattr(obj, "short") else next((l for l in LPS if l.id == getattr(obj, "lp", "")), LPS[0])
        self.lp_var, self.trk_var, self.a_var, self.b_var = tk.StringVar(value=lp0.short), tk.StringVar(value=self.ALL), tk.StringVar(), tk.StringVar()
        ttk.Label(top, text=tl("Test LP:")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        cb = ttk.Combobox(top, textvariable=self.lp_var, values=list(self.lps), state="readonly", width=34)
        cb.grid(row=0, column=1, sticky="w", pady=2)
        cb.bind("<<ComboboxSelected>>", lambda e: self._load())
        ttk.Label(top, text=tl("Track:")).grid(row=1, column=0, sticky="w", padx=(0, 8))
        self.cb_trk = ttk.Combobox(top, textvariable=self.trk_var, state="readonly", width=60)
        self.cb_trk.grid(row=1, column=1, sticky="we", pady=2)
        self.cb_trk.bind("<<ComboboxSelected>>", lambda e: self._on_track())
        ttk.Label(top, text=tl("Measurement A (older):")).grid(row=2, column=0, sticky="w", padx=(0, 8))
        self.cb_a = ttk.Combobox(top, textvariable=self.a_var, state="readonly")
        self.cb_a.grid(row=2, column=1, sticky="we", pady=2)
        self.cb_a.bind("<<ComboboxSelected>>", lambda e: self._show())
        ttk.Label(top, text=tl("Measurement B (newer):")).grid(row=3, column=0, sticky="w", padx=(0, 8))
        self.cb_b = ttk.Combobox(top, textvariable=self.b_var, state="readonly")
        self.cb_b.grid(row=3, column=1, sticky="we", pady=2)
        self.cb_b.bind("<<ComboboxSelected>>", lambda e: self._show())
        ttk.Button(top, text=tl("⇅ Swap"), command=self._swap).grid(row=2, column=2, rowspan=2, padx=(8, 0))
        self.lbl = tk.StringVar()
        ttk.Label(fr, textvariable=self.lbl, wraplength=860, justify="left").pack(anchor="w", pady=(6, 4))
        tf = ttk.Frame(fr)
        tf.pack(fill="both", expand=True)
        cols = ("unit", "a", "b", "d", "v")
        self.tv = ttk.Treeview(tf, columns=cols, show="tree headings", selectmode="browse")
        self.tv.heading("#0", text=tl("Quantity"))
        self.tv.column("#0", width=330, anchor="w", stretch=True)
        for c, t, w, an in (("unit", tl("Unit"), 60, "w"), ("a", tl("A (older)"), 110, "e"), ("b", tl("B (newer)"), 110, "e"), ("d", tl("Change"), 110, "e"), ("v", tl("Evaluation"), 150, "center")):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor=an, stretch=False)
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self._tags()
        af = ttk.Frame(fr)
        af.pack(fill="x", pady=(8, 0))
        ttk.Label(af, text=tl("What you changed between A and B:")).pack(side="left", padx=(0, 8))
        self.chg_names = [(tl("According to the note and the set geometry (automatic)"), "auto"), (tl("I don't know - estimate from what moved"), "none"), (tl("Azimuth"), "azimut"),
                          (tl("VTA / arm height"), "vta"), (tl("Tracking force (VTF)"), "vtf"), (tl("Anti-skating"), "antiskate"), (tl("Tonearm geometry (rotation, micrometer)"), "geometria"),
                          (tl("Cartridge load"), "zataz")]
        self.chg_var = tk.StringVar(value=self.chg_names[0][0])
        cbc = ttk.Combobox(af, textvariable=self.chg_var, values=[n for n, _ in self.chg_names], state="readonly", width=52)
        cbc.pack(side="left")
        cbc.bind("<<ComboboxSelected>>", lambda e: self._assess())
        ttk.Label(fr, text=tl("Evaluation of the change - all improvements and deteriorations together:"), style="Dim.TLabel").pack(anchor="w", pady=(6, 0))
        xf = ttk.Frame(fr)
        xf.pack(fill="x")
        self.txt = tk.Text(xf, height=9, wrap="word", relief="flat", borderwidth=1)
        xs = ttk.Scrollbar(xf, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=xs.set, state="disabled", background=self.app.pal["win"] if hasattr(self.app, "pal") else "white",
                           foreground=self.app.pal.get("fg", "black") if hasattr(self.app, "pal") else "black")
        self.txt.pack(side="left", fill="x", expand=True)
        xs.pack(side="right", fill="y")
        self.assessment = None
        bt = ttk.Frame(fr)
        bt.pack(fill="x", pady=(8, 0))
        self.btn_pdf = ttk.Button(bt, text=tl("Save as PDF…"), command=self.save_pdf)
        self.btn_pdf.pack(side="left")
        ttk.Button(bt, text=tl("Close"), command=self.destroy).pack(side="right")
        self.groups, self.blocks = [], []
        self._load()

    def _tags(self):
        pal = self.app.pal
        dark = bool(self.app.dark)
        self.tv.tag_configure("better", foreground=pal["ok"], background="#1f3a2a" if dark else "#dcf1e3")
        self.tv.tag_configure("worse", foreground=pal["bad"], background="#4a2523" if dark else "#fbdedb")
        self.tv.tag_configure("same", foreground=pal["dim"])
        self.tv.tag_configure("group", foreground=pal["info"], font=("TkDefaultFont", 10, "bold"))

    def _lp(self):
        return self.lps[self.lp_var.get()]

    def _load(self):
        """Loads the history of the chosen LP, groups it into measurements and fills in the selection."""
        lp = self._lp()
        self.all_groups = self.ct.group_records(history.load(), lp.id)
        nos = sorted(set(self.ct.track_no(k) for g in self.all_groups for k in g["recs"]))
        self.trk_names = {self.ALL: None}
        for no in nos:
            self.trk_names[self.ct.track_title(lp.id, no)] = no
        self.cb_trk.configure(values=list(self.trk_names))
        self.trk_var.set(self.ALL)
        self._on_track(first=True)

    def _on_track(self, first=False):
        no = self.trk_names.get(self.trk_var.get())
        self.groups = [g for g in self.all_groups if no is None or ("%s:%d" % (self._lp().id, no)) in g["recs"]]
        labels = [self.ct.group_label(g) for g in self.groups]
        self.cb_a.configure(values=labels)
        self.cb_b.configure(values=labels)
        if len(self.groups) >= 2:
            # B = the newest measurement, A = the nearest older one with a common track: first of the same kind (side ↔ side, both sides ↔ both sides),
            # never its own side
            b = self.groups[0]
            own = [id(p) for p in b.get("parts", [])]
            older = [i for i in range(1, len(self.groups)) if id(self.groups[i]) not in own and self.groups[i]["start"] <= b["start"]
                     and not any(p is b for p in self.groups[i].get("parts", [])) and self.ct.common_tracks(self.groups[i], b)]
            same = [i for i in older if bool(self.groups[i].get("combined")) == bool(b.get("combined"))]
            ia = (same or older or [1])[0]
            self.cb_b.current(0)
            self.cb_a.current(ia)
        elif self.groups:
            self.cb_a.current(0)
            self.cb_b.current(0)
        else:
            self.a_var.set("")
            self.b_var.set("")
        self._show()

    def _swap(self):
        ia, ib = self.cb_a.current(), self.cb_b.current()
        if ia >= 0 and ib >= 0:
            self.cb_a.current(ib)
            self.cb_b.current(ia)
            self._show()

    def _show(self):
        self.tv.delete(*self.tv.get_children())
        self.blocks = []
        ia, ib = self.cb_a.current(), self.cb_b.current()
        self.btn_pdf.state(["disabled"])
        if not self.groups:
            self.lbl.set(tl("There are no measurements of this LP (and track) in the history yet. The history is created by every analysis."))
            return
        if ia < 0 or ib < 0:
            return
        ga, gb = self.groups[ia], self.groups[ib]
        if ga is gb:
            self.lbl.set(tl("Select two different measurements."))
            return
        if ga["start"] > gb["start"]:
            ga, gb = gb, ga                      # A is always older, B newer - the change is calculated in the direction of time
            self.lbl.set(tl("(The measurements are sorted by time: A = older, B = newer.)  "))
        else:
            self.lbl.set("")
        no = self.trk_names.get(self.trk_var.get())
        self.blocks = self.ct.blocks_compare(ga, gb, only_no=no)
        self.cur_pair = (ga, gb)
        if not self.blocks:
            self.lbl.set(self.lbl.get() + tl("The selected measurements have no track in common, there is nothing to compare."))
            return
        b, w, s = self.ct.total_counts(self.blocks)
        self.lbl.set(self.lbl.get() + tl("Common tracks: %d.   Better: %d   Worse: %d   Unchanged: %d") % (len(self.blocks), b, w, s))
        VT = {"better": tl("better"), "worse": tl("worse"), "same": tl("unchanged"), "info": "", None: ""}
        for i, blk in enumerate(self.blocks):
            nb, nw, ns = blk["n"]
            gid = self.tv.insert("", "end", text=blk["title"], open=True, tags=("group",),
                                 values=("", "", "", "", (tl("better %d · worse %d") % (nb, nw)) if (nb or nw) else ""))
            for r in blk["rows"]:
                self.tv.insert(gid, "end", text=r["label"], values=(r["unit"], r["prev_txt"], r["cur_txt"], r["delta_txt"], VT.get(r["verdict"], "")),
                               tags=(r["verdict"] or "same",))
        self.btn_pdf.state(["!disabled"])
        self._assess()

    def _assess(self):
        """Evaluation of the change (assess) for the displayed blocks; what was changed is taken from the selection or automatically from the note and the geometry."""
        from . import assess
        self.assessment = None
        txt = tl("Select two measurements with a common track.")
        if self.blocks:
            sel = next((v for n, v in self.chg_names if n == self.chg_var.get()), "auto")
            ga, gb = self.cur_pair
            why = []
            if sel == "auto":
                tags, why = self.ct.changes_compare(ga, gb, only_no=self.trk_names.get(self.trk_var.get()))
            elif sel == "none":
                tags = []
            else:
                tags, why = [sel], [tl("entered by the user")]
            self.assessment = assess.evaluate(self.blocks, tags, why, lp_id=self._lp().id)
            txt = assess.text(self.assessment)
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", txt)
        self.txt.configure(state="disabled")

    def save_pdf(self):
        if not self.blocks:
            return
        ga, gb = self.cur_pair
        base = os.path.dirname(gb.get("file", "")) or str(config_dir())
        if not os.path.isdir(base):
            base = str(config_dir())
        name = "measurement_comparison_%s.pdf" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        p = filedialog.asksaveasfilename(parent=self, title=tl("Save the comparison as PDF"), initialdir=base, initialfile=name,
                                         defaultextension=".pdf", filetypes=[(tl("PDF"), "*.pdf")])
        if not p:
            return
        try:
            from . import report
            report.save_pdf(self.ct.compare_figures(ga, gb, self.blocks, self._lp().id, self.assessment), p)
        except Exception as ex:
            messagebox.showerror(tl("The PDF could not be saved"), str(ex), parent=self)
            return
        open_path(p)


class SynthDialog(tk.Toplevel):
    """Generating the ideal Test LP: one FLAC for each LP (AP: both sides, Ortofon: side A)."""

    def __init__(self, app):
        super().__init__(app)
        from . import synth
        self.app = app
        self.synth = synth
        self.title(tl("Ideal Test LP - reference recording"))
        self.transient(app)
        if app.tk.call("tk", "windowingsystem") != "aqua":
            self.configure(background=app.pal["win"])
        fr = ttk.Frame(self, padding=12)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, wraplength=560, justify="left", text=(
            tl("Creates an “ideal” recording of the test LP - how the waveforms should look with a perfect turntable, cartridge and preamp (clean "
               "signals without distortion, crosstalk, speed variation and resonances; layout and lengths of the tracks according to the real "
               "recordings). For each LP one FLAC file is created: Analogue Productions - both sides (A and B), Ortofon - side A only (side B is "
               "a copy of it)."))
                  ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        self.vars = {}
        for i, lp in enumerate(LPS):
            v = tk.BooleanVar(value=True)
            self.vars[lp.id] = v
            ttk.Checkbutton(fr, text=lp.name, variable=v, command=self._upd).grid(row=1 + i, column=0, columnspan=3, sticky="w")
        r = 1 + len(LPS)
        ttk.Label(fr, text=tl("Sample rate:")).grid(row=r, column=0, sticky="w", pady=(10, 2))
        self.fs_var = tk.StringVar(value="%d Hz" % synth.DEFAULT_RATE)
        cb = ttk.Combobox(fr, textvariable=self.fs_var, state="readonly", width=12, values=["%d Hz" % x for x in synth.SUPPORTED_RATES])
        cb.grid(row=r, column=1, sticky="w", pady=(10, 2))
        cb.bind("<<ComboboxSelected>>", lambda e: self._upd())
        ttk.Label(fr, text=tl("Resolution:")).grid(row=r + 1, column=0, sticky="w", pady=2)
        self.bits_var = tk.StringVar(value=tl("%d bit") % synth.DEFAULT_BITS)
        cb2 = ttk.Combobox(fr, textvariable=self.bits_var, state="readonly", width=12, values=[tl("%d bit") % x for x in synth.SUPPORTED_BITS])
        cb2.grid(row=r + 1, column=1, sticky="w", pady=2)
        cb2.bind("<<ComboboxSelected>>", lambda e: self._upd())
        ttk.Label(fr, text=tl("Save to folder:")).grid(row=r + 2, column=0, sticky="w", pady=2)
        d0 = load_prefs().get("synth_dir") or os.path.join(os.path.expanduser("~"), "Documents", "VinylSetupAnalyzer", "Ideal_Test_LP")
        self.dir_var = tk.StringVar(value=d0)
        ttk.Entry(fr, textvariable=self.dir_var, width=52).grid(row=r + 2, column=1, sticky="we", pady=2)
        ttk.Button(fr, text="…", width=3, command=self._browse).grid(row=r + 2, column=2, padx=4)
        self.lab_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(fr, text=tl("Also save the track markers for Audacity (text file)"), variable=self.lab_var).grid(row=r + 3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.lbl_est = ttk.Label(fr, text="", style="Dim.TLabel", wraplength=560, justify="left")
        self.lbl_est.grid(row=r + 4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        bt = ttk.Frame(fr)
        bt.grid(row=r + 5, column=0, columnspan=3, sticky="e", pady=(12, 0))
        ttk.Button(bt, text=tl("Generate"), command=self.go).pack(side="left", padx=4)
        ttk.Button(bt, text=tl("Close"), command=self.destroy).pack(side="left")
        fr.columnconfigure(1, weight=1)
        self._upd()

    def _fs_bits(self):
        return int(self.fs_var.get().split()[0]), int(self.bits_var.get().split()[0])

    def _upd(self):
        fs, bits = self._fs_bits()
        parts = []
        for lp in LPS:
            if self.vars[lp.id].get():
                e = self.synth.estimate(lp.id, fs, bits)
                m, s = divmod(int(round(e["duration_s"])), 60)
                parts.append(tl("%s: %d:%02d min, ≈ %s MB") % (lp.short, m, s, num(e["flac_bytes"] / 1e6, 0)))
        txt = tl("Estimate: ") + ("; ".join(parts) if parts else tl("nothing is selected")) + PERIOD
        if fs < 96000:
            txt += tl(" At a lower sample rate the Ortofon sweeps (up to 50 kHz) stop at ≈ 0.46 × the sample rate.")
        self.lbl_est.config(text=txt)

    def _browse(self):
        p = filedialog.askdirectory(title=tl("Folder for the ideal Test LP"), parent=self, initialdir=self.dir_var.get() if os.path.isdir(self.dir_var.get()) else None)
        if p:
            self.dir_var.set(p)

    def go(self):
        ids = [lp.id for lp in LPS if self.vars[lp.id].get()]
        if not ids:
            messagebox.showinfo(tl("Selection"), tl("Select at least one test LP."), parent=self)
            return
        fs, bits = self._fs_bits()
        d = self.dir_var.get().strip()
        if not d:
            messagebox.showinfo(tl("Folder"), tl("Enter the folder where the files will be saved."), parent=self)
            return
        try:
            os.makedirs(d, exist_ok=True)
        except OSError as e:
            messagebox.showerror(tl("Folder"), tl("The folder could not be created: %s") % e, parent=self)
            return
        ex = [self.synth.default_filename(i, fs, bits) for i in ids if os.path.exists(os.path.join(d, self.synth.default_filename(i, fs, bits)))]
        if ex and not messagebox.askyesno(tl("The file already exists"), tl("Already exists in the folder:\n%s\n\nOverwrite?") % "\n".join(ex), parent=self):
            return
        save_prefs(dict(load_prefs(), synth_dir=d))
        lab = bool(self.lab_var.get())
        self.destroy()
        self.app.start_synth(ids, fs, bits, d, lab)


def _restart_process():
    """A new start of the program after a change of the language (with the same command with which this process was started)."""
    from . import i18n
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"          # packaged application (PyInstaller 6.9+): the new process unpacks its own environment
    try:
        subprocess.Popen(i18n.restart_command(), env=env, close_fds=(os.name != "nt"), cwd=os.getcwd())
    except Exception:
        pass


def run_gui():
    app = App()
    app.mainloop()
    if getattr(app, "_restart", False):
        _restart_process()
    return 0
