"""The window “Parameter → tracks” (tkinter). All the logic is in `guide.py`; here is only the display, so when the UI is reworked it is enough to replace this file."""
from .i18n import tl, fit_geometry
import tkinter as tk
from tkinter import ttk

from . import guide, history
from .catalog import LPS, get_lp


class GuideDialog(tk.Toplevel):
    """Left column: parameters in the order of tuning. Right: description, tracks with the role (double click = go to the track in the main window). Bottom: the plan “what to measure again” after a change."""

    def __init__(self, app, lp_id="ap", param=None):
        super().__init__(app)
        self.app = app
        self.title(tl("Parameter → tracks and what to measure again"))
        fit_geometry(self, 980, 720)
        self.minsize(820, 560)
        self.transient(app)
        self.lp_names = {lp.name: lp.id for lp in LPS}
        self.lp_var = tk.StringVar(value=get_lp(lp_id).name)
        top = ttk.Frame(self, padding=(8, 8, 8, 0))
        top.pack(fill="x")
        ttk.Label(top, text=tl("Test LP:")).pack(side="left")
        cb = ttk.Combobox(top, textvariable=self.lp_var, values=list(self.lp_names), state="readonly", width=48)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._refresh())

        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, padx=8, pady=6)
        left = ttk.Frame(body)
        right = ttk.Frame(body)
        body.add(left, weight=1)
        body.add(right, weight=3)
        ttk.Label(left, text=tl("Parameter (tuning order)"), font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        self.lb = tk.Listbox(left, exportselection=False, height=12, activestyle="none")
        self.lb.pack(fill="both", expand=True, pady=(2, 0))
        self.lb.bind("<<ListboxSelect>>", lambda e: self._on_param())

        self.txt = tk.Text(right, wrap="word", height=11, relief="flat", padx=6, pady=4, state="disabled", highlightthickness=1)
        self.txt.pack(fill="both", expand=True)
        ttk.Label(right, text=tl("Tracks (double-click = go to the track in the main window)"), font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(6, 0))
        cols = ("no", "side", "role", "label")
        self.tv = ttk.Treeview(right, columns=cols, show="headings", height=7, selectmode="browse")
        for c, t, w in (("no", tl("Track"), 50), ("side", tl("Side"), 60), ("role", tl("Role"), 90), ("label", tl("Description"), 520)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, stretch=(c == "label"))
        self.tv.pack(fill="x")
        self.tv.bind("<Double-1>", lambda e: self._goto())
        bar = ttk.Frame(right)
        bar.pack(fill="x", pady=(4, 0))
        ttk.Button(bar, text=tl("Go to the selected track"), command=self._goto).pack(side="left")

        plan = ttk.LabelFrame(self, text=tl("What to measure again after the change (without recording the whole LP)"), padding=6)
        plan.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self.chk = {}
        row = ttk.Frame(plan)
        row.pack(fill="x")
        ttk.Label(row, text=tl("I changed:")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        for i, p in enumerate(guide.PARAMS):
            v = tk.BooleanVar(value=False)
            self.chk[p.id] = v
            ttk.Checkbutton(row, text=p.short, variable=v, command=self._plan).grid(row=i // 5, column=1 + i % 5, sticky="w", padx=(0, 10))
        opt = ttk.Frame(plan)
        opt.pack(fill="x", pady=(2, 0))
        self.v_ctl = tk.BooleanVar(value=True)
        self.v_hist = tk.BooleanVar(value=True)
        self.v_copy = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text=tl("also the check tracks for the linked parameters"), variable=self.v_ctl, command=self._plan).pack(side="left")
        ttk.Checkbutton(opt, text=tl("refine according to the history (tracking)"), variable=self.v_hist, command=self._plan).pack(side="left", padx=12)
        ttk.Checkbutton(opt, text=tl("Ortofon: use the repeats (tracks 3, 4, 7, 8 instead of 1, 2, 5, 6)"), variable=self.v_copy, command=self._plan).pack(side="left")
        self.plan_txt = tk.Text(plan, wrap="word", height=9, relief="flat", padx=6, pady=4, state="disabled", highlightthickness=1)
        self.plan_txt.pack(fill="both", expand=True, pady=(4, 0))
        b2 = ttk.Frame(plan)
        b2.pack(fill="x", pady=(4, 0))
        self.btn_use = ttk.Button(b2, text=tl("Use in the analysis (fills in the field “Recording contains only tracks”)"), command=self._use, state="disabled")
        self.btn_use.pack(side="left")
        ttk.Button(b2, text=tl("Copy the plan"), command=self._copy).pack(side="left", padx=8)
        ttk.Button(b2, text=tl("Close"), command=self.destroy).pack(side="right")
        for t in (self.txt, self.plan_txt):
            try:
                app.style_text(t)
            except Exception:
                pass
        self.plan_obj = None
        self._params = [p.id for p in guide.PARAMS]
        self._refresh(select=param)

    # ------------------------------------------------------------------ helpers
    def lp_id(self):
        return self.lp_names.get(self.lp_var.get(), "ap")

    def _set(self, w, text):
        w.configure(state="normal")
        w.delete("1.0", "end")
        w.insert("end", text)
        w.configure(state="disabled")

    def _refresh(self, select=None):
        lp = self.lp_id()
        self.lb.delete(0, "end")
        for i, pid in enumerate(self._params):
            p = guide.PARAM_BY_ID[pid]
            mark = "" if guide.covered(pid, lp) else tl("   (this LP does not measure it)")
            self.lb.insert("end", "%d. %s%s" % (i + 1, p.short, mark))
        cur = select or getattr(self, "_cur", None) or self._params[0]
        self._cur = cur
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(self._params.index(cur))
        self.lb.see(self._params.index(cur))
        self._on_param(keep=True)
        self._plan()

    def _on_param(self, keep=False):
        sel = self.lb.curselection()
        if sel:
            self._cur = self._params[sel[0]]
        lp = self.lp_id()
        self._set(self.txt, guide.param_menu_text(self._cur, lp))
        self.tv.delete(*self.tv.get_children())
        for tr, rel in guide.tracks_for(self._cur, lp):
            self.tv.insert("", "end", iid="t%d" % tr.no, values=(tr.no, guide._side(lp, tr.no), rel.role, tr.label))

    def _goto(self):
        sel = self.tv.selection()
        if not sel:
            return
        no = int(sel[0][1:])
        self.app.goto_track(self.lp_id(), no, ctx=(self._cur, next((r for t, r in guide.tracks_for(self._cur, self.lp_id()) if t.no == no), None)))

    def _plan(self):
        ps = [p for p, v in self.chk.items() if v.get()]
        lp = self.lp_id()
        if not ps:
            self.plan_obj = None
            self._set(self.plan_txt, tl("Tick the parameter (or more) that you changed - I will show only the tracks that need to be measured again, and the reason."))
            self.btn_use.state(["disabled"])
            return
        recs = None
        if self.v_hist.get():
            try:
                recs = history.load()
            except Exception:
                recs = None
        self.plan_obj = guide.recheck_after(ps, lp, history=recs, include_control=self.v_ctl.get(), copies=self.v_copy.get())
        self._set(self.plan_txt, "\n".join(self.plan_obj.lines()) or tl("For these parameters the LP has no suitable track."))
        self.btn_use.state(["!disabled"] if self.plan_obj.items else ["disabled"])

    def _use(self):
        if self.plan_obj is None or not self.plan_obj.items:
            return
        self.app.use_plan(self.lp_id(), self.plan_obj)

    def _copy(self):
        txt = self.plan_txt.get("1.0", "end").strip()
        if txt:
            self.clipboard_clear()
            self.clipboard_append(txt)
