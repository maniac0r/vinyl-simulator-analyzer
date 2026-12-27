"""The windows “History of measurements” (editing notes, printing a measurement to PDF) and “Development of the setup” (tables and graphs over time) - tkinter.

All the logic is in `histedit.py`, `histreport.py` and `evolution.py`; here is only the display, so when the UI is reworked it is enough to replace this file.
"""
from .i18n import tl, tl_side, fit_geometry
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import history, cmptable, histedit, histreport, evolution, scoring, priority
from .catalog import LPS, get_lp
from .model import config_dir


def ask_note(parent, title, prompt, initial=""):
    """A small window with a single (wide) note line. Returns the text (also empty = the note is deleted), or None if the user cancelled."""
    dlg = NoteDialog(parent, title, prompt, initial)
    parent.wait_window(dlg)
    return dlg.result


class NoteDialog(tk.Toplevel):
    def __init__(self, parent, title, prompt, initial=""):
        super().__init__(parent)
        self.result = None
        self.title(title)
        self.transient(parent)
        self.resizable(True, False)
        fr = ttk.Frame(self, padding=12)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text=prompt, wraplength=640, justify="left").pack(anchor="w")
        self.var = tk.StringVar(value=initial or "")
        self.ent = ttk.Entry(fr, textvariable=self.var, width=90)
        self.ent.pack(fill="x", pady=(8, 2))
        ttk.Label(fr, style="Dim.TLabel", wraplength=640, justify="left",
                  text=tl("E.g. “VTA +0.5 mm”, “azimuth to the left”, “tracking force 1.9 g”, “new stylus”. From the note the program knows what you changed "
                          "(VTA, azimuth, tracking force, anti-skating, geometry, load) and uses it when evaluating the change between measurements. At most "
                          "%d characters.") % histedit.MAX_NOTE).pack(anchor="w")
        bt = ttk.Frame(fr)
        bt.pack(fill="x", pady=(10, 0))
        ttk.Button(bt, text=tl("Save"), command=self._ok).pack(side="left")
        ttk.Button(bt, text=tl("Delete the note"), command=self._clear).pack(side="left", padx=8)
        ttk.Button(bt, text=tl("Cancel"), command=self.destroy).pack(side="right")
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.ent.focus_set()
        self.ent.selection_range(0, "end")
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _ok(self):
        self.result = histedit.clean_note(self.var.get())
        self.destroy()

    def _clear(self):
        self.result = ""
        self.destroy()


def _tags(tv, app):
    pal, dark = app.pal, bool(app.dark)
    tv.tag_configure("better", foreground=pal["ok"], background="#1f3a2a" if dark else "#dcf1e3")
    tv.tag_configure("worse", foreground=pal["bad"], background="#4a2523" if dark else "#fbdedb")
    tv.tag_configure("same", foreground=pal["dim"])
    tv.tag_configure("group", foreground=pal["info"], font=("TkDefaultFont", 10, "bold"))
    tv.tag_configure("ok", foreground=pal["ok"])
    tv.tag_configure("warn", foreground=pal["warn"])
    tv.tag_configure("bad", foreground=pal["bad"])
    tv.tag_configure("edited", foreground=pal["info"])
    tv.tag_configure("excl", foreground=pal["dim"], font=("TkDefaultFont", 10, "italic"))


def _lp_from_app(app):
    cur = app.current()
    if cur:
        obj = cur[1]
        return obj if hasattr(obj, "short") else next((l for l in LPS if l.id == getattr(obj, "lp", "")), LPS[0])
    return LPS[0]


def _pdf_dir(file_path):
    base = os.path.dirname(file_path or "")
    return base if base and os.path.isdir(base) else str(config_dir())


class HistoryDialog(tk.Toplevel):
    """Measurements saved in the history: a list (newest first), its tracks, editing the note of the measurement or of a track and printing the measurement to PDF."""

    def __init__(self, app, lp_id=None):
        super().__init__(app)
        self.app = app
        self.title(tl("Measurement history: notes and printing to PDF"))
        fit_geometry(self, 1000, 680)
        self.minsize(780, 480)
        self.transient(app)
        if app.tk.call("tk", "windowingsystem") != "aqua":
            self.configure(background=app.pal["win"])
        self.lps = {lp.short: lp for lp in LPS}
        lp0 = get_lp(lp_id) if lp_id else _lp_from_app(app)
        self.lp_var = tk.StringVar(value=lp0.short)
        self.groups, self.recs = [], []
        fr = ttk.Frame(self, padding=10)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, wraplength=960, justify="left", style="Dim.TLabel", text=(
            tl("Every analysis is saved into the history. Here you can add or change a note to a measurement afterwards (what you set/changed) "
               "and print the measurement to PDF. The note is used in the next comparison of measurements - from it the program knows what you "
               "changed. Before the first edit a backup of the history is saved (history.json.bak). Failed or test measurements (e.g. an analysis "
               "of the synthetic ideal LP) you can EXCLUDE from comparisons and reports (reversible; grey in the list) or DELETE (irreversible, a "
               "separate backup is saved before deleting)."))).pack(anchor="w")
        top = ttk.Frame(fr)
        top.pack(fill="x", pady=(8, 4))
        ttk.Label(top, text=tl("Test LP:")).pack(side="left")
        cb = ttk.Combobox(top, textvariable=self.lp_var, values=list(self.lps), state="readonly", width=34)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._load())
        self.count = tk.StringVar()
        ttk.Label(top, textvariable=self.count, style="Dim.TLabel").pack(side="left", padx=10)

        body = ttk.PanedWindow(fr, orient="vertical")
        body.pack(fill="both", expand=True)
        f1, f2 = ttk.Frame(body), ttk.Frame(body)
        body.add(f1, weight=3)
        body.add(f2, weight=2)
        cols = ("time", "side", "file", "n", "note")
        self.tv = ttk.Treeview(f1, columns=cols, show="headings", selectmode="browse", height=9)
        for c, t, w, st in (("time", tl("Measurement time"), 200, False), ("side", tl("Side"), 110, False), ("file", tl("File"), 200, False), ("n", tl("Tracks"), 60, False),
                            ("note", tl("Measurement note"), 420, True)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, stretch=st, anchor="w")
        sb = ttk.Scrollbar(f1, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tv.bind("<<TreeviewSelect>>", lambda e: self._on_meas())
        self.tv.bind("<Double-1>", lambda e: self.edit_group_note())

        self.detail = tk.StringVar()
        ttk.Label(f2, textvariable=self.detail, wraplength=960, justify="left").pack(anchor="w", pady=(4, 2))
        tf = ttk.Frame(f2)
        tf.pack(fill="both", expand=True)
        tcols = ("state", "primary", "time", "note")
        self.tt = ttk.Treeview(tf, columns=tcols, show="tree headings", selectmode="browse", height=6)
        self.tt.heading("#0", text=tl("Track"))
        self.tt.column("#0", width=380, stretch=False, anchor="w")
        for c, t, w, st in (("state", tl("State"), 90, False), ("primary", tl("Main value"), 200, False), ("time", tl("Time"), 70, False), ("note", tl("Track note"), 300, True)):
            self.tt.heading(c, text=t)
            self.tt.column(c, width=w, stretch=st, anchor="w")
        sb2 = ttk.Scrollbar(tf, orient="vertical", command=self.tt.yview)
        self.tt.configure(yscrollcommand=sb2.set)
        self.tt.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")
        self.tt.bind("<Double-1>", lambda e: self.edit_track_note())
        _tags(self.tv, app)
        _tags(self.tt, app)

        bt = ttk.Frame(fr)
        bt.pack(fill="x", pady=(8, 0))
        self.b_gnote = ttk.Button(bt, text=tl("Measurement note…"), command=self.edit_group_note)
        self.b_gnote.pack(side="left")
        self.b_tnote = ttk.Button(bt, text=tl("Note of the selected track…"), command=self.edit_track_note)
        self.b_tnote.pack(side="left", padx=8)
        self.b_pdf = ttk.Button(bt, text=tl("Print the measurement to PDF…"), command=self.print_pdf)
        self.b_pdf.pack(side="left")
        ttk.Button(bt, text=tl("Setup progress…"), command=self.open_evolution).pack(side="left", padx=8)
        ttk.Button(bt, text=tl("Close"), command=self.destroy).pack(side="right")
        bt2 = ttk.Frame(fr)
        bt2.pack(fill="x", pady=(6, 0))
        ttk.Label(bt2, text=tl("Excluding and deleting:"), style="Dim.TLabel").pack(side="left", padx=(0, 8))
        self.b_gexcl = ttk.Button(bt2, text=tl("Exclude the measurement from comparisons"), command=self.toggle_group_excluded)
        self.b_gexcl.pack(side="left")
        self.b_texcl = ttk.Button(bt2, text=tl("Exclude the selected track"), command=self.toggle_track_excluded)
        self.b_texcl.pack(side="left", padx=8)
        self.b_gdel = ttk.Button(bt2, text=tl("Delete the measurement…"), command=self.delete_group)
        self.b_gdel.pack(side="left")
        self.b_tdel = ttk.Button(bt2, text=tl("Delete the selected track…"), command=self.delete_track)
        self.b_tdel.pack(side="left", padx=8)
        self.tt.bind("<<TreeviewSelect>>", lambda e: self._sync_buttons())
        self.msg = tk.StringVar()
        ttk.Label(fr, textvariable=self.msg, wraplength=960, justify="left", style="Dim.TLabel").pack(anchor="w", pady=(6, 0))
        self._load()

    # ------------------------------------------------------------------ helpers
    def lp(self):
        return self.lps[self.lp_var.get()]

    def ask_note(self, title, prompt, initial=""):
        """A separate method so that it can be replaced in tests / in another interface."""
        return ask_note(self, title, prompt, initial)

    def current_group(self):
        sel = self.tv.selection()
        return self.groups[int(sel[0])] if sel else None

    def current_track_key(self):
        sel = self.tt.selection()
        return sel[0] if sel else None

    # ------------------------------------------------------------------ list
    def _load(self, keep=None):
        """Loads the history of the chosen LP; `keep` = (start time, file, side) of the measurement that should be selected again."""
        self.recs = history.load(include_excluded=True)             # the window also shows the excluded measurements (grey), so that they can be included again or deleted
        self.groups = cmptable.group_records(self.recs, self.lp().id, combine=False)
        self.tv.delete(*self.tv.get_children())
        sel_iid = None
        n_ex = 0
        for i, g in enumerate(self.groups):
            n = len(g["recs"])
            note = histedit.group_note(g)
            if note and histedit.notes_differ(g):
                note += tl("  (the track notes differ)")
            iid = str(i)
            ex = histedit.group_excluded(g)
            n_ex += 1 if ex == "all" else 0
            if ex == "all":
                note = tl("[EXCLUDED from comparisons and reports]  ") + note
            elif ex == "some":
                note = tl("[part of the tracks excluded]  ") + note
            tags = ("excl",) if ex == "all" else (("edited",) if any(r.get("note_edited") for r in g["recs"].values()) else ())
            self.tv.insert("", "end", iid=iid, tags=tags, values=(g["start"][:16] + (tl("  45 rpm") if abs(g["stretch"] - 1.0) > 1e-3 else ""), tl_side(g["side"]) if g["side"] else "-",
                                                                   os.path.basename(g["file"]) or "?", n, note))
            if keep and (g["start"], g["file"], g["side"]) == keep:
                sel_iid = iid
        self.count.set(tl("%s in the history%s") % (tl("%d measurement") % len(self.groups) if len(self.groups) == 1 else (tl("%d measurements", "few") % len(self.groups) if len(self.groups) < 5 else tl("%d measurements") % len(self.groups)),
                                                (tl(", of which %d excluded") % n_ex) if n_ex else ""))
        if self.groups:
            sel_iid = sel_iid or "0"
            self.tv.selection_set(sel_iid)
            self.tv.focus(sel_iid)
            self.tv.see(sel_iid)
        self._on_meas()

    def _on_meas(self, keep_track=None):
        g = self.current_group()
        ident = self._identity(g) if g else None
        if keep_track is None and ident is not None and ident == getattr(self, "_shown", None):
            sel = self.tt.selection()                    # the same measurement (after editing the note / a repeated selection event): the selection of the track stays
            keep_track = sel[0] if sel else None
        self._shown = ident
        self.tt.delete(*self.tt.get_children())
        for b in (self.b_gnote, self.b_tnote, self.b_pdf, self.b_gexcl, self.b_gdel):
            b.state(["!disabled"] if g else ["disabled"])
        if g is None:
            self.b_texcl.state(["disabled"])
            self.b_tdel.state(["disabled"])
            self.b_gexcl.configure(text=tl("Exclude the measurement from comparisons"))
            self.detail.set(tl("There are no measurements of this LP in the history yet. The history is created by every analysis."))
            return
        gn = histedit.group_note(g)
        ed = [r.get("note_edited") for r in g["recs"].values() if r.get("note_edited")]
        self.detail.set(tl("Measurement %s · %s%s") % (g["start"][:16], (tl("note: “%s”") % gn) if gn else tl("without a note"),
                                             (tl("  · note edited afterwards %s") % max(ed)) if ed else ""))
        for t in histreport.track_rows(g):
            if histedit.rec_excluded(g["recs"][t["key"]]):
                self.tt.insert("", "end", iid=t["key"], text=t["title"], tags=("excl",), values=(tl("excluded"), t["primary"], t["time"], t["note"]))
            else:
                self.tt.insert("", "end", iid=t["key"], text=t["title"], tags=(t["state"] or "same",), values=(t["state_txt"], t["primary"], t["time"], t["note"]))
        if keep_track and self.tt.exists(keep_track):
            self.tt.selection_set(keep_track)
        self.b_tnote.state(["!disabled"] if self.tt.get_children() else ["disabled"])
        self._sync_buttons()

    def _sync_buttons(self):
        """Text and state of the exclude/delete buttons according to the selected measurement and track."""
        g = self.current_group()
        if g is None:
            return
        self.b_gexcl.configure(text=tl("Include the measurement again") if histedit.group_excluded(g) == "all" else tl("Exclude the measurement from comparisons"))
        k = self.current_track_key()
        ok = k is not None and k in g["recs"]
        for b in (self.b_texcl, self.b_tdel):
            b.state(["!disabled"] if ok else ["disabled"])
        self.b_texcl.configure(text=tl("Include the selected track again") if ok and histedit.rec_excluded(g["recs"][k]) else tl("Exclude the selected track"))

    # ------------------------------------------------------------------ edits
    def _identity(self, g):
        return (g["start"], g["file"], g["side"])

    def edit_group_note(self):
        g = self.current_group()
        if g is None:
            return
        txt = self.ask_note(tl("Measurement note"), tl("Note for the measurement %s - applies to all tracks of the measurement (%d).") % (g["start"][:16], len(g["recs"])), histedit.group_note(g))
        if txt is None:
            return
        try:
            n = histedit.set_group_note(g, txt)
        except Exception as ex:
            messagebox.showerror(tl("The note could not be saved"), str(ex), parent=self)
            return
        self._load(keep=self._identity(g))
        if not n:
            self.detail.set(self.detail.get() + tl("  (unchanged)"))

    def edit_track_note(self):
        g = self.current_group()
        k = self.current_track_key()
        if g is None or k is None or k not in g["recs"]:
            return
        r = g["recs"][k]
        txt = self.ask_note(tl("Track note"), tl("Note for the recording: %s (%s).") % (cmptable.track_title(g["lp"], cmptable.track_no(k)), r.get("ts", "")[:16]),
                            r.get("note", "") or "")
        if txt is None:
            return
        try:
            histedit.set_note(k, r.get("ts"), txt)
        except Exception as ex:
            messagebox.showerror(tl("The note could not be saved"), str(ex), parent=self)
            return
        ident = self._identity(g)
        self._load(keep=ident)
        self._on_meas(keep_track=k)

    # ------------------------------------------------------------------ excluding and deleting
    def confirm(self, title, text):
        """A separate method so that it can be replaced in tests / in another interface."""
        return messagebox.askyesno(title, text, parent=self, icon="warning", default="no")

    def _after_change(self, g, k=None):
        self._load(keep=self._identity(g))
        if k is not None:
            self._on_meas(keep_track=k)

    def toggle_group_excluded(self):
        g = self.current_group()
        if g is None:
            return
        flag = histedit.group_excluded(g) != "all"
        try:
            n = histedit.set_group_excluded(g, flag)
        except Exception as ex:
            messagebox.showerror(tl("The change could not be saved"), str(ex), parent=self)
            return
        self._after_change(g)
        self.msg.set((tl("The measurement %s is excluded from comparisons, setup progress and reports (%d recordings); you include it again with the same button.") % (g["start"][:16], n)) if flag
                     else tl("The measurement %s is included again (%d recordings).") % (g["start"][:16], n))

    def toggle_track_excluded(self):
        g = self.current_group()
        k = self.current_track_key()
        if g is None or k is None or k not in g["recs"]:
            return
        r = g["recs"][k]
        try:
            histedit.set_excluded([(k, r.get("ts"))], not histedit.rec_excluded(r))
        except Exception as ex:
            messagebox.showerror(tl("The change could not be saved"), str(ex), parent=self)
            return
        self._after_change(g, k)

    def delete_group(self):
        g = self.current_group()
        if g is None:
            return
        if not self.confirm(tl("Delete the measurement from the history?"), tl("Delete the measurement %s (%s, %d tracks) from the history?\n\nDeleting cannot be undone from the program; before it a backup of "
                                                                 "the whole history is saved (history.json.…before-deletion.bak). If you merely do not want it in the comparisons and reports, rather "
                                                                 "use “Exclude”.") % (
                                g["start"][:16], os.path.basename(g["file"]) or "?", len(g["recs"]))):
            return
        try:
            n, b = histedit.delete_group(g)
        except Exception as ex:
            messagebox.showerror(tl("The measurement could not be deleted"), str(ex), parent=self)
            return
        self._load()
        self.msg.set(tl("Deleted: %d recordings. Backup of the history before deleting: %s") % (n, b))

    def delete_track(self):
        g = self.current_group()
        k = self.current_track_key()
        if g is None or k is None or k not in g["recs"]:
            return
        r = g["recs"][k]
        title = cmptable.track_title(g["lp"], cmptable.track_no(k))
        if not self.confirm(tl("Delete the track record from the history?"), tl("Delete the record “%s” from the measurement %s?\n\nDeleting cannot be undone from the program; before it a backup of the whole history is saved.") % (
                title, g["start"][:16])):
            return
        try:
            n, b = histedit.delete_records([(k, r.get("ts"))])
        except Exception as ex:
            messagebox.showerror(tl("The record could not be deleted"), str(ex), parent=self)
            return
        self._load(keep=self._identity(g))
        self.msg.set(tl("Deleted: %d recordings. Backup of the history before deleting: %s") % (n, b))

    # ------------------------------------------------------------------ PDF
    def print_pdf(self):
        g = self.current_group()
        if g is None:
            return
        p = filedialog.asksaveasfilename(parent=self, title=tl("Save the historical measurement as PDF"), initialdir=_pdf_dir(g.get("file")),
                                         initialfile=histreport.suggest_name(g), defaultextension=".pdf", filetypes=[(tl("PDF"), "*.pdf")])
        if not p:
            return
        try:
            active = [dict(x, recs={k: r for k, r in x["recs"].items() if not histedit.rec_excluded(r)}) for x in self.groups]
            active = [x for x in active if x["recs"]]           # the previous measurement and the evaluation of the change are searched for only among the non-excluded
            histreport.save_pdf(g, p, groups=active, recs=history.load())
        except Exception as ex:
            messagebox.showerror(tl("The PDF could not be saved"), str(ex), parent=self)
            return
        self.detail.set(tl("PDF saved: %s") % p)
        try:
            self.app.open_file(p)
        except Exception:
            pass

    def open_evolution(self):
        EvolutionDialog(self.app, self.lp().id)


class EvolutionDialog(tk.Toplevel):
    """Development of the setup: an overview of all quantities first → best → last measurement and a PDF with graphs and tables over time."""
    ALL_SIDES = tl("All sides")

    def __init__(self, app, lp_id=None):
        super().__init__(app)
        self.app = app
        self.title(tl("Setup progress over time"))
        fit_geometry(self, 1000, 700)
        self.minsize(780, 480)
        self.transient(app)
        if app.tk.call("tk", "windowingsystem") != "aqua":
            self.configure(background=app.pal["win"])
        self.lps = {lp.short: lp for lp in LPS}
        lp0 = get_lp(lp_id) if lp_id else _lp_from_app(app)
        self.lp_var = tk.StringVar(value=lp0.short)
        self.speed_var = tk.StringVar()
        self.side_var = tk.StringVar(value=self.ALL_SIDES)
        self.since_var, self.until_var = tk.StringVar(), tk.StringVar()
        self.x_var = tk.StringVar(value="order")
        self.evo, self.recs, self.speeds = None, [], {}
        fr = ttk.Frame(self, padding=10)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, wraplength=960, justify="left", style="Dim.TLabel", text=(
            tl("Quantities from the history by the time when the measurement was made: an overview first → best → last measurement and a PDF with "
               "graphs and tables. The numbers in the list of measurements match the numbers at the points in the graphs. Green = the quantity "
               "has improved since the first measurement, red = worsened."))).pack(anchor="w")
        top = ttk.Frame(fr)
        top.pack(fill="x", pady=(8, 4))
        ttk.Label(top, text=tl("Test LP:")).grid(row=0, column=0, sticky="w", padx=(0, 6))
        cb = ttk.Combobox(top, textvariable=self.lp_var, values=list(self.lps), state="readonly", width=32)
        cb.grid(row=0, column=1, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self._load(reset=True))
        ttk.Label(top, text=tl("Speed:")).grid(row=0, column=2, sticky="w", padx=(14, 6))
        self.cb_speed = ttk.Combobox(top, textvariable=self.speed_var, state="readonly", width=14)
        self.cb_speed.grid(row=0, column=3, sticky="w")
        self.cb_speed.bind("<<ComboboxSelected>>", lambda e: self._refresh())
        ttk.Label(top, text=tl("Side:")).grid(row=0, column=4, sticky="w", padx=(14, 6))
        cs = ttk.Combobox(top, textvariable=self.side_var, values=[self.ALL_SIDES, "A", "B"], state="readonly", width=14)
        cs.grid(row=0, column=5, sticky="w")
        cs.bind("<<ComboboxSelected>>", lambda e: self._refresh())
        ttk.Label(top, text=tl("From date:")).grid(row=1, column=0, sticky="w", padx=(0, 6), pady=(6, 0))
        e1 = ttk.Entry(top, textvariable=self.since_var, width=14)
        e1.grid(row=1, column=1, sticky="w", pady=(6, 0))
        ttk.Label(top, text=tl("To date:")).grid(row=1, column=2, sticky="w", padx=(14, 6), pady=(6, 0))
        e2 = ttk.Entry(top, textvariable=self.until_var, width=14)
        e2.grid(row=1, column=3, sticky="w", pady=(6, 0))
        for e in (e1, e2):
            e.bind("<Return>", lambda ev: self._refresh())
            e.bind("<FocusOut>", lambda ev: self._refresh())
        ttk.Label(top, text=tl("Date e.g. 2026-11-28 or 28.11.2026; an empty field = no limit."), style="Dim.TLabel").grid(row=2, column=0, columnspan=6, sticky="w", pady=(2, 0))
        xr = ttk.Frame(fr)
        xr.pack(fill="x", pady=(2, 4))
        ttk.Label(xr, text=tl("X axis in the graphs (PDF):")).pack(side="left")
        ttk.Radiobutton(xr, text=tl("real measurement time"), variable=self.x_var, value="time").pack(side="left", padx=(8, 8))
        ttk.Radiobutton(xr, text=tl("order of measurements (equal spacing)"), variable=self.x_var, value="order").pack(side="left")
        self.info = tk.StringVar()
        ttk.Label(fr, textvariable=self.info, wraplength=960, justify="left").pack(anchor="w", pady=(2, 2))
        self.summ = tk.StringVar()
        ttk.Label(fr, textvariable=self.summ, wraplength=960, justify="left").pack(anchor="w", pady=(0, 4))

        body = ttk.PanedWindow(fr, orient="vertical")
        body.pack(fill="both", expand=True)
        f1, f2 = ttk.Frame(body), ttk.Frame(body)
        body.add(f1, weight=1)
        body.add(f2, weight=3)
        self.ts = ttk.Treeview(f1, columns=("time", "side", "file", "n", "geom", "note"), show="headings", selectmode="browse", height=5)
        for c, t, w, st in (("time", tl("Measurement time"), 170, False), ("side", tl("Side"), 100, False), ("file", tl("File"), 170, False), ("n", tl("Tr."), 40, False),
                            ("geom", tl("Geom. ° | mm | mm"), 170, False), ("note", tl("Note"), 300, True)):
            self.ts.heading(c, text=t)
            self.ts.column(c, width=w, stretch=st, anchor="w")
        self.ts.pack(side="left", fill="both", expand=True)
        s1 = ttk.Scrollbar(f1, orient="vertical", command=self.ts.yview)
        self.ts.configure(yscrollcommand=s1.set)
        s1.pack(side="right", fill="y")
        cols = ("unit", "first", "best", "last", "d", "v")
        self.tv = ttk.Treeview(f2, columns=cols, show="tree headings", selectmode="browse")
        self.tv.heading("#0", text=tl("Quantity"))
        self.tv.column("#0", width=300, stretch=True, anchor="w")
        for c, t, w in (("unit", tl("Unit"), 55), ("first", tl("First"), 90), ("best", tl("Best (#)"), 120), ("last", tl("Last"), 90), ("d", tl("Change"), 90), ("v", tl("Evaluation"), 110)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, stretch=False, anchor="e" if c not in ("unit", "v") else "w")
        self.tv.pack(side="left", fill="both", expand=True)
        s2 = ttk.Scrollbar(f2, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=s2.set)
        s2.pack(side="right", fill="y")
        _tags(self.tv, app)
        bt = ttk.Frame(fr)
        bt.pack(fill="x", pady=(8, 0))
        self.b_pdf = ttk.Button(bt, text=tl("Save the progress report to PDF…"), command=self.save_pdf)
        self.b_pdf.pack(side="left")
        ttk.Button(bt, text=tl("Close"), command=self.destroy).pack(side="right")
        self._load(reset=True)

    # ------------------------------------------------------------------
    def lp(self):
        return self.lps[self.lp_var.get()]

    @staticmethod
    def _speed_label(st):
        return tl("33⅓ rpm") if abs(st - 1.0) < 1e-3 else tl("45 rpm")

    def _load(self, reset=False):
        self.recs = history.load()
        sp = evolution.available_speeds(self.recs, self.lp().id) or [1.0]
        self.speeds = {self._speed_label(s): s for s in sp}
        self.cb_speed.configure(values=list(self.speeds))
        if reset or self.speed_var.get() not in self.speeds:
            self.speed_var.set(next(iter(self.speeds)))
        if reset:
            self.side_var.set(self.ALL_SIDES)
            self.since_var.set("")
            self.until_var.set("")
        self._refresh()

    def _set_info(self, txt):
        n = getattr(self, "n_excl", 0)
        self.info.set(txt + ((tl("  Excluded measurements are not counted (%d recordings; you can exclude/include in the Measurement history window).") % n) if n else ""))

    def _filters(self):
        side = self.side_var.get()
        return dict(since=evolution.parse_date(self.since_var.get()), until=evolution.parse_date(self.until_var.get()),
                    stretch=self.speeds.get(self.speed_var.get(), 1.0), side="" if side == self.ALL_SIDES else side)

    def _refresh(self):
        self.ts.delete(*self.ts.get_children())
        self.tv.delete(*self.tv.get_children())
        self.evo = None
        self.summ.set("")
        self.b_pdf.state(["disabled"])
        try:
            f = self._filters()
        except ValueError as ex:
            self._set_info(str(ex))
            return
        evo = evolution.collect(self.recs, self.lp().id, **f)
        self.evo = evo
        self.n_excl = evo.excluded = history.excluded_count(self.lp().id)
        for s in evo.sessions:
            self.ts.insert("", "end", values=("%d.  %s" % (s["idx"], s["start"][:16]), tl_side(s["side"]) if s["side"] else "-", os.path.basename(s["file"]) or "?", s["n"],
                                              evolution._geom_txt(s["geom"]), s["note"]))
        if not evo.sessions:
            self._set_info(tl("There are no measurements of this LP in the history with the selected filters."))
            return
        self.b_pdf.state(["!disabled"])
        rows = evolution.overview_rows(evo)
        if len(evo.sessions) < 2:
            self._set_info(tl("There is only one measurement - progress can be followed from two. The PDF will contain its values in the tables."))
        elif not rows:
            self._set_info(tl("%d measurements, but no quantity has at least two measurements.") % len(evo.sessions))
        else:
            b, w, s = evo.counts()
            self._set_info(tl("%d measurements from %s to %s. From the first to the last measurement: better %d, worse %d, without a significant change %d quantities.") %
                          (len(evo.sessions), evo.sessions[0]["start"][:16], evo.sessions[-1]["start"][:16], b, w, s))
        try:
            sc = scoring.compute(evo)
            lines = evolution.summary_lines(evo, sc)
            if lines and sc.dups:
                lines.append(tl("Identical measurements (the same recording analysed repeatedly): %s - they count as one; you can exclude them in the Measurement history window.") % evolution._dup_txt(sc))
            try:
                ol = priority.one_line(evolution._last_values(evo))
                if ol:
                    lines.append(ol)
            except Exception:
                pass
            self.summ.set("\n".join(lines))
        except Exception:
            self.summ.set("")
        cur, gid = None, None
        for r in rows:
            if r["gid"] != cur:
                cur = r["gid"]
                gid = self.tv.insert("", "end", text=r["gname"], open=True, tags=("group",))
            self.tv.insert(gid, "end", text=r["name"], values=(r["unit"], r["first"], r["best"], r["last"], r["delta"], r["verdict_txt"]), tags=(r["verdict"] or "same",))

    def save_pdf(self):
        if self.evo is None or not self.evo.sessions:
            return
        last = self.evo.sessions[-1]["file"]
        name = "vyvoj_nastaveni_%s_%s.pdf" % (self.lp().id, self.evo.sessions[-1]["start"][:10].replace("-", ""))
        p = filedialog.asksaveasfilename(parent=self, title=tl("Save the setup progress report as PDF"), initialdir=_pdf_dir(last), initialfile=name,
                                         defaultextension=".pdf", filetypes=[(tl("PDF"), "*.pdf")])
        if not p:
            return
        try:
            evolution.save_pdf(self.evo, p, x_mode=self.x_var.get())
        except Exception as ex:
            messagebox.showerror(tl("The PDF could not be saved"), str(ex), parent=self)
            return
        self.info.set(tl("PDF saved: %s") % p)
        try:
            self.app.open_file(p)
        except Exception:
            pass
