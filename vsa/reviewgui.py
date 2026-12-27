"""Dialog for checking and manually editing the assignment of tracks to the sections of the recording (Tkinter)."""
from .i18n import tl, fit_geometry
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np

from .catalog import get_track
from .review import ReviewModel, fmt_t, parse_time
from .sides import FRAME_S

KIND_TXT = {"tone": tl("tone"), "sweep": tl("sweep"), "noise": tl("noise"), "silent": tl("silence"), "other": tl("other"), "manual": tl("manual")}
PADL, PADR, PADT, PADB = 46, 10, 8, 24


def _nice_step(span, target=8):
    raw = span / max(target, 1)
    for s in (0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600):
        if s >= raw:
            return s
    return 3600


class ReviewDialog(tk.Toplevel):
    """After `wait_window` the result is in `self.result` (the edited result of the detection) or None (cancelled)."""

    def __init__(self, app, name, fs, nsamples, det, sides, lp_id):
        super().__init__(app)
        self.app = app
        self.lp_id = lp_id
        self.result = None
        self.model = ReviewModel(det, fs, nsamples)
        self.multi = len(set(r.orig.side for r in self.model.rows)) > 1
        scan = det["scan"]
        self.T = float(scan.t[-1]) + FRAME_S
        self.v0, self.v1 = 0.0, self.T
        self.sel_row = None
        self.sel_seg = None
        self.click_t = None          # time of the last click in the graph [s] (a cut / start / end)
        self.reedit = det.get("prior_cuts") is not None      # a repeated edit of an already analysed recording
        self._drag = None            # a mouse drag in progress (the edge of a track or a new range)
        self.dur_file = nsamples / float(fs)
        self.title((tl("Edit tracks - %s") if self.reedit else tl("Check of the track assignment - %s")) % name)
        self.transient(app)
        fit_geometry(self, 1060, 760)
        self.minsize(820, 600)
        self.pal = app.pal
        if app.tk.call("tk", "windowingsystem") != "aqua":
            self.configure(background=self.pal["win"])
        self._build()
        self._fill_trees()
        self.redraw()
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        try:
            self.grab_set()
        except tk.TclError:          # the window is not yet visible (some window managers) - the dialog works also without a modal lock
            pass
        self.focus_set()

    # ---------------------------------------------------------------- UI
    def _build(self):
        fr = ttk.Frame(self, padding=10)
        fr.pack(fill="both", expand=True)
        intro = (tl("Check which section of the recording is which track. Green sections are assigned to tracks, grey ones are found but not assigned. "
                    "If something does not fit: select a track in the table, then click a section (in the graph or in the table of sections) and press "
                    "“Assign”, or enter the start and end time manually. If two tracks were glued into one section, select it and split it (“Split "
                    "section”)."))
        if self.reedit:
            intro = (tl("Re-editing an already analysed recording - your previous edits are shown. Only the tracks whose start or end you change are "
                        "recalculated (column “Analysis”); the others are taken over from the previous report. ")) + intro
        ttk.Label(fr, text=intro, wraplength=1000, justify="left").pack(anchor="w")
        ok = ttk.Frame(fr)
        ok.pack(side="bottom", fill="x", pady=(10, 0))
        tm = ttk.Frame(fr)
        tm.pack(side="bottom", fill="x", pady=(6, 0))
        sp = ttk.Frame(fr)
        sp.pack(side="bottom", fill="x", pady=(6, 0))
        bt = ttk.Frame(fr)
        bt.pack(side="bottom", fill="x", pady=(8, 0))
        self.cv = tk.Canvas(fr, height=200, highlightthickness=1, background=self.pal["bg"], highlightbackground=self.pal["border"])
        self.cv.pack(fill="x", pady=(8, 0))
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.cv.bind("<ButtonPress-1>", self._press)
        self.cv.bind("<B1-Motion>", self._motion)
        self.cv.bind("<ButtonRelease-1>", self._release)
        self.cv.bind("<Motion>", self._hover)
        self.cv.bind("<Leave>", lambda e: self.cv.configure(cursor=""))
        self.cv.bind("<Button-3>", self._context)
        self.cv.bind("<Control-Button-1>", self._context)
        if self.app.tk.call("tk", "windowingsystem") == "aqua":
            self.cv.bind("<Button-2>", self._context)
        self.cv.bind("<MouseWheel>", self._wheel)
        self.cv.bind("<Button-4>", lambda e: self._zoom(0.7, e.x))
        self.cv.bind("<Button-5>", lambda e: self._zoom(1 / 0.7, e.x))
        ttk.Label(fr, style="Dim.TLabel", wraplength=1000, justify="left",
                  text=tl("Mouse: the selected track has a frame in the graph - drag its left or right edge to change the start/end. The right mouse button "
                          "(on a Mac also Ctrl+click) opens a menu in the graph: split the section at the cursor, join, set the start/end of the selected "
                          "track. For a selected unassigned track you enter its range by dragging in the graph.")).pack(anchor="w", pady=(2, 0))
        zb = ttk.Frame(fr)
        zb.pack(fill="x")
        self.hs = ttk.Scrollbar(zb, orient="horizontal", command=self._xview)
        self.hs.pack(side="left", fill="x", expand=True)
        ttk.Button(zb, text=tl("Zoom in"), width=9, command=lambda: self._zoom(0.5, None)).pack(side="left", padx=(8, 2))
        ttk.Button(zb, text=tl("Zoom out"), width=9, command=lambda: self._zoom(2.0, None)).pack(side="left", padx=2)
        ttk.Button(zb, text=tl("Whole recording"), command=lambda: self._set_view(0.0, self.T)).pack(side="left", padx=2)
        ttk.Button(zb, text=tl("Show the selected track"), command=self._show_selected).pack(side="left", padx=2)

        mid = ttk.PanedWindow(fr, orient="horizontal")
        mid.pack(fill="both", expand=True, pady=(8, 0))
        lf = ttk.Frame(mid)
        rf = ttk.Frame(mid)
        mid.add(lf, weight=3)
        mid.add(rf, weight=2)
        ttk.Label(lf, text=tl("Tracks (what we expect)"), font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        cols = ("track", "start", "end", "state") + (("calc",) if self.reedit else ())
        self.tt = ttk.Treeview(lf, columns=cols, show="headings", selectmode="browse", height=8)
        for c, t, w, a in (("track", tl("Track"), 300, "w"), ("start", tl("Start"), 70, "e"), ("end", tl("End"), 70, "e"), ("state", tl("State"), 84, "w"),
                           ("calc", tl("Analysis"), 96, "w")):
            if c not in cols:
                continue
            self.tt.heading(c, text=t)
            self.tt.column(c, width=w, anchor=a, stretch=(c == "track"))
        sbl = ttk.Scrollbar(lf, orient="vertical", command=self.tt.yview)
        self.tt.configure(yscrollcommand=sbl.set)
        self.tt.pack(side="left", fill="both", expand=True)
        sbl.pack(side="left", fill="y")
        self.tt.bind("<<TreeviewSelect>>", self._on_row)
        ttk.Label(rf, text=tl("Sections found in the recording"), font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        self.st = ttk.Treeview(rf, columns=("n", "start", "end", "dur", "kind", "use"), show="headings", selectmode="browse", height=8)
        for c, t, w in (("n", "#", 36), ("start", tl("Start"), 66), ("end", tl("End"), 66), ("dur", tl("Duration"), 62), ("kind", tl("Type"), 54), ("use", tl("Assigned"), 70)):
            self.st.heading(c, text=t)
            self.st.column(c, width=w, anchor="w" if c in ("kind", "use") else "e", stretch=(c == "use"))
        sbr = ttk.Scrollbar(rf, orient="vertical", command=self.st.yview)
        self.st.configure(yscrollcommand=sbr.set)
        self.st.pack(side="left", fill="both", expand=True)
        sbr.pack(side="left", fill="y")
        self.st.bind("<<TreeviewSelect>>", self._on_seg)

        ttk.Button(bt, text=tl("Assign the selected section to the selected track"), command=self.assign_seg).pack(side="left")
        ttk.Button(bt, text=tl("The track is not in the recording"), command=self.clear_row).pack(side="left", padx=6)
        ttk.Button(bt, text=tl("Back to the automatic assignment"), command=self.reset).pack(side="left")
        ttk.Label(sp, text=tl("Splitting a section - cut at time:")).pack(side="left")
        self.ecut = tk.StringVar()
        ttk.Entry(sp, textvariable=self.ecut, width=9).pack(side="left", padx=4)
        ttk.Button(sp, text=tl("From the graph"), width=7, command=lambda: self._from_click(self.ecut)).pack(side="left")
        ttk.Button(sp, text=tl("Suggest a cut"), command=self.suggest_cut).pack(side="left", padx=(6, 2))
        ttk.Button(sp, text=tl("Split the section"), command=self.split_seg).pack(side="left", padx=2)
        ttk.Button(sp, text=tl("Join with the next"), command=self.merge_seg).pack(side="left", padx=2)
        ttk.Label(sp, text=tl("(select a section; enter the cut time or click in the graph and press “From the graph”)"), style="Dim.TLabel").pack(side="left", padx=6)
        ttk.Label(tm, text=tl("Manual time of the selected track - start:")).pack(side="left")
        self.e0 = tk.StringVar()
        self.e1 = tk.StringVar()
        ttk.Entry(tm, textvariable=self.e0, width=9).pack(side="left", padx=4)
        ttk.Button(tm, text=tl("From the graph"), width=7, command=lambda: self._from_click(self.e0)).pack(side="left")
        ttk.Label(tm, text=tl("end:")).pack(side="left", padx=(8, 0))
        ttk.Entry(tm, textvariable=self.e1, width=9).pack(side="left", padx=4)
        ttk.Button(tm, text=tl("From the graph"), width=7, command=lambda: self._from_click(self.e1)).pack(side="left")
        ttk.Button(tm, text=tl("Set the time"), command=self.assign_range).pack(side="left", padx=8)
        ttk.Label(tm, text=tl("(m:ss or seconds)"), style="Dim.TLabel").pack(side="left", padx=2)
        ttk.Button(ok, text=tl("Recalculate the changed tracks") if self.reedit else tl("Continue the analysis"), command=self.accept).pack(side="right")
        ttk.Button(ok, text=tl("Cancel") if self.reedit else tl("Cancel the analysis"), command=self.cancel).pack(side="right", padx=8)
        self.lbl = ttk.Label(ok, text="", style="Dim.TLabel")
        self.lbl.pack(side="left")

    # ---------------------------------------------------------------- tables
    def _row_name(self, i):
        r = self.model.rows[i]
        tr = get_track(self.lp_id, r.orig.ex["no"])
        return ("%s: " % r.orig.side if self.multi else "") + tr.title

    def _fill_trees(self, keep=True):
        sel_r, sel_s = self.sel_row, self.sel_seg
        self.tt.delete(*self.tt.get_children())
        dirty = set(self.model.changed_rows()) if self.reedit else set()
        for i, r in enumerate(self.model.rows):
            vals = (self._row_name(i), fmt_t(r.t0) if r.seg is not None else "-", fmt_t(r.t1) if r.seg is not None else "-", self.model.state_text(i))
            if self.reedit:
                vals += ((tl("will be recalculated") if r.seg is not None else tl("will be skipped")) if i in dirty else tl("unchanged"),)
            self.tt.insert("", "end", iid="r%d" % i, values=vals)
        self.n_dirty = len(dirty)
        self.st.delete(*self.st.get_children())
        for k, sg in enumerate(self.model.segments):
            users = self.model.segment_users(sg)
            use = ""
            if users:
                no = self.model.rows[users[0]].orig.ex["no"]
                use = ("%s%d" % (self.model.rows[users[0]].orig.side if self.multi else "", no))
            self.st.insert("", "end", iid="s%d" % k, values=("%d" % (k + 1), fmt_t(sg.a * FRAME_S), fmt_t(sg.b * FRAME_S),
                                                             "%.0f s" % ((sg.b - sg.a) * FRAME_S), KIND_TXT.get(sg.kind, sg.kind), use))
        if keep:
            if sel_r is not None and self.tt.exists("r%d" % sel_r):
                self.tt.selection_set("r%d" % sel_r)
            if sel_s is not None and self.st.exists("s%d" % sel_s):
                self.st.selection_set("s%d" % sel_s)
        n_found = sum(1 for r in self.model.rows if r.seg is not None)
        self.lbl.config(text=tl("Assigned tracks: %d of %d") % (n_found, len(self.model.rows)) +
                        ((tl(" · changed (will be recalculated): %d") % self.n_dirty) if self.reedit else ""))

    def _on_row(self, _e=None):
        s = self.tt.selection()
        self.sel_row = int(s[0][1:]) if s else None
        if self.sel_row is not None:
            r = self.model.rows[self.sel_row]
            self.e0.set(fmt_t(r.t0) if r.seg is not None else "")
            self.e1.set(fmt_t(r.t1) if r.seg is not None else "")
        self.redraw()

    def _on_seg(self, _e=None):
        s = self.st.selection()
        self.sel_seg = int(s[0][1:]) if s else None
        self.redraw()

    # ---------------------------------------------------------------- edits
    def assign_seg(self):
        if self.sel_row is None or self.sel_seg is None:
            messagebox.showinfo(tl("Assignment"), tl("Select a track in the left table and a section in the right table (or by clicking in the graph)."), parent=self)
            return
        self.model.assign_segment(self.sel_row, self.model.segments[self.sel_seg])
        self._fill_trees()
        self._on_row()

    def clear_row(self):
        if self.sel_row is None:
            return
        self.model.clear(self.sel_row)
        self._fill_trees()
        self._on_row()

    def assign_range(self):
        if self.sel_row is None:
            messagebox.showinfo(tl("Assignment"), tl("First select a track in the left table."), parent=self)
            return
        try:
            t0, t1 = parse_time(self.e0.get()), parse_time(self.e1.get())
            self.model.assign_range(self.sel_row, t0, t1)
        except ValueError as ex:
            messagebox.showerror(tl("Invalid time"), str(ex), parent=self)
            return
        self._fill_trees()
        self._on_row()

    def _from_click(self, var):
        if self.click_t is None:
            messagebox.showinfo(tl("Time from the graph"), tl("First click into the graph at the place whose time you want to use."), parent=self)
            return
        var.set(fmt_t(self.click_t))

    def _cur_seg(self):
        if self.sel_seg is None:
            messagebox.showinfo(tl("Section"), tl("Select a section in the right table (or by clicking in the graph)."), parent=self)
            return None
        return self.model.segments[self.sel_seg]

    def suggest_cut(self):
        sg = self._cur_seg()
        if sg is None:
            return
        t = self.model.suggest_cut(sg)
        if t is None:
            messagebox.showinfo(tl("Cut"), tl("The section is too short to split."), parent=self)
            return
        self.ecut.set(fmt_t(t))
        self.click_t = t
        self.redraw()

    def split_seg(self):
        sg = self._cur_seg()
        if sg is None:
            return
        try:
            t = parse_time(self.ecut.get())
            left, right = self.model.split_segment(sg, t, assign=True)
        except ValueError as ex:
            messagebox.showerror(tl("Cut"), str(ex), parent=self)
            return
        k = self.model.segments.index(left)
        self.sel_seg = k
        self._fill_trees()
        self.redraw()

    def merge_seg(self):
        sg = self._cur_seg()
        if sg is None:
            return
        new = self.model.merge_with_next(sg)
        if new is None:
            messagebox.showinfo(tl("Join"), tl("There is no nearby section after this one that it could be joined with."), parent=self)
            return
        self.sel_seg = self.model.segments.index(new)
        self._fill_trees()
        self.redraw()

    def reset(self):
        self.model.reset()
        self._fill_trees()
        self._on_row()

    def accept(self):
        if not any(r.seg is not None for r in self.model.rows):
            messagebox.showwarning(tl("No track"), tl("No track is assigned - there is nothing to analyse."), parent=self)
            return
        ov = self.model.overlaps()
        if ov:
            names = "; ".join("%s ↔ %s" % (self._row_name(a).split(" - ")[0], self._row_name(b).split(" - ")[0]) for a, b in ov[:6])
            if not messagebox.askyesno(tl("Overlapping sections"), tl("Some assigned sections overlap (%s). An assignment entered this way is probably wrong. Continue anyway?") % names, parent=self):
                return
        if self.reedit:
            dirty = self.model.changed_rows()
            if not dirty:
                messagebox.showinfo(tl("No change"), tl("The starts and ends of the tracks are the same as in the previous analysis - there is nothing to recalculate.\n\nEdit at least one "
                                                        "track, or close the window with the “Cancel” button."), parent=self)
                return
        self.result = self.model.apply()
        self.destroy()

    def cancel(self):
        self.result = None
        self.destroy()

    # ---------------------------------------------------------------- graf
    def _set_view(self, v0, v1):
        span = max(min(v1 - v0, self.T), 3.0)
        v0 = min(max(v0, 0.0), max(self.T - span, 0.0))
        self.v0, self.v1 = v0, v0 + span
        self.hs.set(self.v0 / self.T, self.v1 / self.T)
        self.redraw()

    def _xview(self, *a):
        span = self.v1 - self.v0
        if a[0] == "moveto":
            self._set_view(float(a[1]) * self.T, float(a[1]) * self.T + span)
        elif a[0] == "scroll":
            step = span * (0.9 if a[2] == "pages" else 0.1) * int(a[1])
            self._set_view(self.v0 + step, self.v0 + step + span)

    def _zoom(self, factor, x):
        c = self._t(x) if x is not None else 0.5 * (self.v0 + self.v1)
        span = (self.v1 - self.v0) * factor
        k = (c - self.v0) / max(self.v1 - self.v0, 1e-9)
        self._set_view(c - k * span, c - k * span + span)

    def _wheel(self, e):
        self._zoom(0.7 if e.delta > 0 else 1 / 0.7, e.x)

    def _show_selected(self):
        if self.sel_row is None:
            return
        r = self.model.rows[self.sel_row]
        if r.seg is None:
            return
        pad = max(5.0, 0.15 * (r.t1 - r.t0))
        self._set_view(r.t0 - pad, r.t1 + pad)

    def _t(self, x):
        w = max(self.cv.winfo_width(), 100) - PADL - PADR
        return self.v0 + (x - PADL) / w * (self.v1 - self.v0)

    def _x(self, t, w):
        return PADL + (t - self.v0) / (self.v1 - self.v0) * (w - PADL - PADR)

    EDGE_PX = 6

    def _tc(self, x):
        """Time under the x coordinate, clipped to the length of the file."""
        return min(max(self._t(x), 0.0), self.dur_file)

    def _sel_box(self):
        """(row, t0, t1) of the selected track with an assigned range (during dragging with the moved edge) or None."""
        i = self.sel_row
        if i is None:
            return None
        r = self.model.rows[i]
        if r.seg is None:
            return None
        t0, t1 = r.t0, r.t1
        d = self._drag
        if d and d["kind"] == "edge" and d["i"] == i:
            if d["edge"] == 0:
                t0 = min(d["t"], t1 - self.model.MIN_TRACK_S)
            else:
                t1 = max(d["t"], t0 + self.model.MIN_TRACK_S)
        return i, t0, t1

    def _hit_edge(self, x):
        """0 / 1 if the cursor is at the left / right edge of the frame of the selected track; otherwise None."""
        b = self._sel_box()
        if b is None:
            return None
        w = max(self.cv.winfo_width(), 200)
        xa, xb = self._x(b[1], w), self._x(b[2], w)
        da, db = abs(x - xa), abs(x - xb)
        if min(da, db) > self.EDGE_PX:
            return None
        return 0 if da <= db else 1

    def _hover(self, e):
        if self._drag:
            return
        self.cv.configure(cursor="sb_h_double_arrow" if self._hit_edge(e.x) is not None else "")

    def _press(self, e):
        self.cv.focus_set()
        hit = self._hit_edge(e.x)
        if hit is not None:
            b = self._sel_box()
            self._drag = dict(kind="edge", i=b[0], edge=hit, t=(b[1] if hit == 0 else b[2]), x0=e.x, moved=False)
            return
        i = self.sel_row
        if i is not None and self.model.rows[i].seg is None and self.model.row_at(self._tc(e.x)) is None:
            self._drag = dict(kind="new", i=i, t0=self._tc(e.x), t=self._tc(e.x), x0=e.x, moved=False)    # by dragging the range of a track that was not found is entered
            return
        self._click(e)

    def _motion(self, e):
        d = self._drag
        if not d:
            return
        if abs(e.x - d["x0"]) > 3:
            d["moved"] = True
        d["t"] = self._tc(e.x)
        if d["kind"] == "edge":
            self.cv.configure(cursor="sb_h_double_arrow")
        self.redraw()

    def _release(self, e):
        d, self._drag = self._drag, None
        if not d:
            return
        try:
            if d["kind"] == "edge":
                if d["moved"]:
                    self.model.set_edge(d["i"], d["edge"], d["t"])
                    self._fill_trees()
                    self._on_row()
                else:
                    self.redraw()
            else:
                if d["moved"] and abs(d["t"] - d["t0"]) >= 1.0:
                    self.model.new_range(d["i"], d["t0"], d["t"])
                    self._fill_trees()
                    self._on_row()
                else:
                    self._click(e)
        except ValueError as ex:
            self.lbl.config(text=str(ex))
            self.redraw()

    def _click(self, e):
        t = self._tc(e.x)
        self.click_t = t
        i = self.model.row_at(t)
        if i is not None:
            self.tt.selection_set("r%d" % i)
            self.tt.see("r%d" % i)
        for k, sg in enumerate(self.model.segments):
            if sg.a * FRAME_S <= t <= sg.b * FRAME_S:
                self.st.selection_set("s%d" % k)
                self.st.see("s%d" % k)
                break
        self.redraw()

    # ---------------------------------------------------------------- right-click menu
    def _context(self, e):
        t = self._tc(e.x)
        self.click_t = t
        m = self.model
        i = m.row_at(t)
        if i is not None:                       # we select what is under the cursor (the track and its section)
            self.sel_row = i
            self.tt.selection_set("r%d" % i)
            self.tt.see("r%d" % i)
        sg = m.rows[i].seg if (i is not None and m.rows[i].seg.kind != "manual") else m.segment_at(t)
        if sg is not None and sg in m.segments:
            self.sel_seg = m.segments.index(sg)
            self.st.selection_set("s%d" % self.sel_seg)
            self.st.see("s%d" % self.sel_seg)
        self.redraw()
        menu = tk.Menu(self, tearoff=0)
        tt = fmt_t(t)
        # splitting: the manually entered range of the track, otherwise the found section
        target = None
        if i is not None and m.rows[i].seg.kind == "manual":
            target, ta, tb = ("row", i), m.rows[i].t0, m.rows[i].t1
        elif sg is not None and sg in m.segments:
            target, ta, tb = ("seg", sg), sg.a * FRAME_S, sg.b * FRAME_S
        if target is not None:
            ok = ta + m.MIN_PART_S <= t <= tb - m.MIN_PART_S
            menu.add_command(label=(tl("Split here (%s)") % tt) if ok else tl("Split (the cursor is too close to the edge of the section)"), state="normal" if ok else "disabled",
                             command=lambda: self._do_split(target, t))
            if target[0] == "seg":
                menu.add_command(label=tl("Join with the next section"), command=lambda: self._do_merge(target[1]))
        else:
            menu.add_command(label=tl("Split (there is no section at this place)"), state="disabled")
        menu.add_separator()
        si = self.sel_row
        if si is not None:
            nm = self._row_name(si).split(" - ")[0]
            r = m.rows[si]
            has = r.seg is not None
            short = nm.replace(tl("Track "), "").replace(": ", "")
            menu.add_command(label=tl("Start of track %s here (%s)") % (short, tt), state="normal" if (has and t < r.t1 - m.MIN_TRACK_S) else "disabled",
                             command=lambda: self._do_edge(si, 0, t))
            menu.add_command(label=tl("End of track %s here (%s)") % (short, tt), state="normal" if (has and t > r.t0 + m.MIN_TRACK_S) else "disabled",
                             command=lambda: self._do_edge(si, 1, t))
            if sg is not None and sg in m.segments and r.seg is not sg:
                menu.add_command(label=tl("Assign this section to track %s") % short, command=lambda: self._do_assign(si, sg))
            if has:
                menu.add_command(label=tl("Track %s is not in the recording") % short, command=lambda: self._do_clear(si))
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _after_edit(self, sel_seg=None):
        if sel_seg is not None and sel_seg in self.model.segments:
            self.sel_seg = self.model.segments.index(sel_seg)
        self._fill_trees()
        self._on_row()

    def _do_split(self, target, t):
        try:
            if target[0] == "seg":
                left, _right = self.model.split_segment(target[1], t, assign=True)
                self._after_edit(left)
            else:
                self.model.split_row(target[1], t)
                self._after_edit()
        except ValueError as ex:
            messagebox.showerror(tl("Cut"), str(ex), parent=self)

    def _do_merge(self, sg):
        new = self.model.merge_with_next(sg)
        if new is None:
            messagebox.showinfo(tl("Join"), tl("There is no nearby section after this one that it could be joined with."), parent=self)
            return
        self._after_edit(new)

    def _do_edge(self, i, edge, t):
        try:
            self.model.set_edge(i, edge, t)
        except ValueError as ex:
            messagebox.showerror(tl("Time"), str(ex), parent=self)
            return
        self._after_edit()

    def _do_assign(self, i, sg):
        self.model.assign_segment(i, sg)
        self._after_edit()

    def _do_clear(self, i):
        self.model.clear(i)
        self._after_edit()

    def redraw(self):
        c = self.cv
        c.delete("all")
        w = max(c.winfo_width(), 200)
        h = int(c.cget("height"))
        pal = self.pal
        scan = self.model.scan
        dark = pal["bg"] != "#ffffff"
        col_seg = "#3c3c3c" if dark else "#dcdcdc"
        col_ok = "#2c4a34" if dark else "#c9e8d2"
        col_sel = "#6b5420" if dark else "#ffe3a1"
        y0, y1 = PADT, h - PADB
        lv = np.maximum(scan.lvl2, -120.0)
        lo = max(float(np.percentile(lv, 1)) - 3.0, -120.0)
        hi = float(np.max(lv)) + 3.0

        def yy(v):
            return y1 - (v - lo) / max(hi - lo, 1.0) * (y1 - y0)
        used = set(id(r.seg) for r in self.model.rows if r.seg is not None)
        for k, sg in enumerate(self.model.segments):                 # unassigned sections (under the frames of the tracks)
            if id(sg) in used:
                continue
            xa, xb = self._x(sg.a * FRAME_S, w), self._x(sg.b * FRAME_S, w)
            if xb < PADL or xa > w - PADR:
                continue
            xa, xb = max(xa, PADL), min(xb, w - PADR)
            c.create_rectangle(xa, y0, xb, y1, fill=col_seg, outline="")
            c.create_text(0.5 * (xa + xb), y0 + 2, anchor="n", text="#%d" % (k + 1), fill=pal["dim"], font=("TkDefaultFont", 8))
        for i, r in enumerate(self.model.rows):                      # frames of the assigned tracks
            if r.seg is None:
                continue
            t0_, t1_ = r.t0, r.t1
            if i == self.sel_row:
                b_ = self._sel_box()
                if b_ is not None:
                    t0_, t1_ = b_[1], b_[2]
            xa, xb = self._x(t0_, w), self._x(t1_, w)
            if xb < PADL or xa > w - PADR:
                continue
            xa, xb = max(xa, PADL), min(xb, w - PADR)
            c.create_rectangle(xa, y0, xb, y1, fill=col_sel if i == self.sel_row else col_ok, outline=pal["warn"] if i == self.sel_row else "")
            tr = get_track(self.lp_id, r.orig.ex["no"])
            c.create_text(0.5 * (xa + xb), y0 + 2, anchor="n", text=("%s%d" % (r.orig.side if self.multi else "", tr.no)), fill=pal["ok"], font=("TkDefaultFont", 9, "bold"))
        if self.sel_seg is not None and self.sel_seg < len(self.model.segments):
            sg = self.model.segments[self.sel_seg]
            xa, xb = self._x(sg.a * FRAME_S, w), self._x(sg.b * FRAME_S, w)
            if not (xb < PADL or xa > w - PADR):
                c.create_rectangle(max(xa, PADL), y0, min(xb, w - PADR), y1, outline=pal["info"], width=2)
        # level curve (the maximum in every column of pixels)
        npx = int(w - PADL - PADR)
        i0 = int(np.searchsorted(scan.t, self.v0))
        i1 = int(np.searchsorted(scan.t, self.v1))
        if i1 - i0 >= 2 and npx > 10:
            px = ((scan.t[i0:i1] - self.v0) / (self.v1 - self.v0) * (npx - 1)).astype(int)
            mx = np.full(npx, -np.inf)
            np.maximum.at(mx, np.clip(px, 0, npx - 1), lv[i0:i1])
            ok = np.isfinite(mx)
            xs = np.flatnonzero(ok)
            if len(xs) >= 2:
                coords = []
                for x_, v_ in zip(xs, mx[ok]):
                    coords += [PADL + x_, yy(v_)]
                c.create_line(*coords, fill=pal["fg"], width=1)
        # osi
        c.create_line(PADL, y1, w - PADR, y1, fill=pal["dim"])
        c.create_line(PADL, y0, PADL, y1, fill=pal["dim"])
        step = _nice_step(self.v1 - self.v0)
        t = np.ceil(self.v0 / step) * step
        while t <= self.v1:
            x = self._x(t, w)
            c.create_line(x, y1, x, y1 + 4, fill=pal["dim"])
            c.create_text(x, y1 + 5, anchor="n", text=fmt_t(t).replace(".0", ""), fill=pal["dim"], font=("TkDefaultFont", 8))
            t += step
        for v in range(int(np.ceil(lo / 20.0)) * 20, int(hi), 20):
            c.create_line(PADL - 4, yy(v), PADL, yy(v), fill=pal["dim"])
            c.create_text(PADL - 6, yy(v), anchor="e", text="%d" % v, fill=pal["dim"], font=("TkDefaultFont", 8))
        c.create_text(4, y0, anchor="nw", text=tl("dBFS"), fill=pal["dim"], font=("TkDefaultFont", 8))
        b = self._sel_box()
        if b is not None:                       # handles of the edges of the selected track (dragged with the mouse)
            for k, tt_ in ((0, b[1]), (1, b[2])):
                if self.v0 <= tt_ <= self.v1:
                    xe = self._x(tt_, w)
                    active = bool(self._drag and self._drag["kind"] == "edge" and self._drag["edge"] == k)
                    c.create_rectangle(xe - 2, y0, xe + 2, y1, fill=pal["warn"], outline="")
                    c.create_rectangle(xe - 4, 0.5 * (y0 + y1) - 9, xe + 4, 0.5 * (y0 + y1) + 9, fill=pal["warn"], outline=pal["fg"] if active else "")
                    if active:
                        c.create_text(xe + (9 if k == 0 else -9), y0 + 14, anchor="w" if k == 0 else "e", text=fmt_t(tt_), fill=pal["warn"],
                                      font=("TkDefaultFont", 9, "bold"))
        d = self._drag
        if d and d["kind"] == "new":
            xa, xb = sorted((self._x(d["t0"], w), self._x(d["t"], w)))
            c.create_rectangle(xa, y0, xb, y1, outline=pal["warn"], dash=(4, 3), width=2)
            c.create_text(0.5 * (xa + xb), y1 - 2, anchor="s", text="%s - %s" % tuple(fmt_t(v) for v in sorted((d["t0"], d["t"]))), fill=pal["warn"],
                          font=("TkDefaultFont", 9, "bold"))
        if self.click_t is not None and self.v0 <= self.click_t <= self.v1:
            xc = self._x(self.click_t, w)
            c.create_line(xc, y0, xc, y1, fill=pal["bad"], dash=(4, 3), width=1)
            c.create_text(min(xc + 4, w - 60), y1 - 2, anchor="sw", text=fmt_t(self.click_t), fill=pal["bad"], font=("TkDefaultFont", 8, "bold"))
