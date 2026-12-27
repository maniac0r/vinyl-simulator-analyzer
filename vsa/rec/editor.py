"""Editing the recording after stopping: the recording as a single “track”, selecting a section with the mouse, saving the selected part and cutting out the selected part (non-destructive, with Undo)."""
from ..i18n import tl
import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np

from . import dsp, spool
from .widgets import WaveView, fmt_time


class EditorPanel(ttk.Frame):
    def __init__(self, master, app, on_analyze=None, on_new=None):
        super().__init__(master)
        self.app = app
        self.on_analyze, self.on_new = on_analyze, on_new
        self.reader = None
        self.segs = None
        self.env = None
        self.info = {}
        self.path = ""
        self._busy = False
        self._view = (0.0, 1.0)             # displayed range in virtual seconds
        self.sel_frames = None
        self._build()

    # ------------------------------------------------------------------ UI
    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=6, pady=(6, 2))
        cols = ("name", "dur", "fmt", "size", "edit")
        self.tree = ttk.Treeview(top, columns=cols, show="headings", height=1, selectmode="browse")
        for c, t, wd in (("name", tl("Recording (a single track)"), 250), ("dur", tl("Length"), 60), ("fmt", tl("Format"), 150), ("size", tl("Size"), 70), ("edit", tl("Edits"), 110)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=wd, anchor="w", stretch=(c == "name"))
        self.tree.pack(fill="x")
        self.lbl = ttk.Label(self, text=tl("No recording yet. After you stop recording it appears here - mark a section with the mouse and save or cut it."), style="Dim.TLabel", wraplength=900, justify="left")
        self.lbl.pack(fill="x", padx=8, pady=2)
        self.wave = WaveView(self, self.app.pal, self.app.dark, selectable=True, on_select=self._on_select, on_wheel=self._wheel, title="", height=220)
        self.wave.pack(fill="both", expand=True, padx=6, pady=2)
        self.wave.bind("<Configure>", lambda e: self.redraw())
        self.hs = ttk.Scrollbar(self, orient="horizontal", command=self._scroll)
        self.hs.pack(fill="x", padx=6)
        row = ttk.Frame(self)
        row.pack(fill="x", padx=6, pady=(4, 2))
        ttk.Label(row, text=tl("Selection from")).pack(side="left")
        self.a_var, self.b_var = tk.StringVar(), tk.StringVar()
        ea = ttk.Entry(row, textvariable=self.a_var, width=9)
        ea.pack(side="left", padx=3)
        ttk.Label(row, text=tl("to")).pack(side="left")
        eb = ttk.Entry(row, textvariable=self.b_var, width=9)
        eb.pack(side="left", padx=3)
        for e in (ea, eb):
            e.bind("<Return>", lambda ev: self._entry_sel())
            e.bind("<FocusOut>", lambda ev: self._entry_sel())
        self.lbl_sel = ttk.Label(row, text="", style="Dim.TLabel")
        self.lbl_sel.pack(side="left", padx=8)
        zr = ttk.Frame(row)
        zr.pack(side="right")
        for t, cmd, wd in (("+", lambda: self.zoom(0.5), 3), ("−", lambda: self.zoom(2.0), 3), (tl("Whole"), self.zoom_all, 6), (tl("Selection", "to choose from"), self.zoom_sel, 9)):
            ttk.Button(zr, text=t, command=cmd, width=wd).pack(side="left", padx=2)
        r2 = ttk.Frame(self)
        r2.pack(fill="x", padx=6, pady=2)
        self.btn = {}
        for key, t, cmd in (("all", tl("Select all"), self.select_all), ("intro", tl("Select the lead-in"), self.select_intro),
                            ("outro", tl("Select the tail"), self.select_outro), ("none", tl("Clear the selection"), self.clear_sel)):
            self.btn[key] = ttk.Button(r2, text=t, command=cmd)
            self.btn[key].pack(side="left", padx=2)
        r3 = ttk.Frame(self)
        r3.pack(fill="x", padx=6, pady=(2, 2))
        for key, t, cmd in (("cut", tl("Cut out the selected"), self.cut), ("undo", tl("Undo"), self.undo), ("save_sel", tl("Save the selected…"), self.save_selection),
                            ("save_all", tl("Save the recording…"), self.save_all)):
            self.btn[key] = ttk.Button(r3, text=t, command=cmd)
            self.btn[key].pack(side="left", padx=2)
        r4 = ttk.Frame(self)
        r4.pack(fill="x", padx=6, pady=(2, 6))
        ttk.Label(r4, text=tl("Save format:")).pack(side="left")
        self.cont_var = tk.StringVar(value="WAV")
        ttk.Combobox(r4, textvariable=self.cont_var, values=["WAV", "FLAC"], width=6, state="readonly").pack(side="left", padx=(2, 10))
        ttk.Label(r4, text=tl("Amplitude:")).pack(side="left")
        self.y_var = tk.StringVar(value="±1")
        cby = ttk.Combobox(r4, textvariable=self.y_var, values=["±1", "±0,3", "±0,1", "±0,03", "±0,01"], width=6, state="readonly")
        cby.pack(side="left", padx=2)
        cby.bind("<<ComboboxSelected>>", lambda e: self._set_y())
        self.btn["new"] = ttk.Button(r4, text=tl("New recording"), command=lambda: self.on_new() if self.on_new else None)
        self.btn["new"].pack(side="right", padx=2)
        self.btn["analyze"] = ttk.Button(r4, text=tl("Analyse in the main window…"), command=self._analyze)
        self.btn["analyze"].pack(side="right", padx=2)
        self.bind_all("<Key-Delete>", self._key_delete, add="+")
        self._enable()

    def _set_y(self):
        self.wave.yscale = float(self.y_var.get().replace("±", "").replace(",", "."))
        self.redraw()

    def _key_delete(self, e):
        if self.winfo_viewable() and isinstance(self.focus_get(), (tk.Canvas, ttk.Treeview)):
            self.cut()

    def set_pal(self, pal, dark):
        self.wave.set_pal(pal, dark)
        self.redraw()

    # ------------------------------------------------------------------ loading
    def load(self, path, info=None, env=None):
        self.close()
        try:
            self.reader = spool.open_reader(path)
        except Exception as e:
            messagebox.showerror(tl("The file cannot be opened"), str(e), parent=self)
            return False
        self.path, self.info = path, dict(info or {})
        self.segs = spool.SegmentList(self.reader.frames)
        self.sel_frames = None
        self.env = env
        self._view = (0.0, max(self.total_s(), 1e-3))
        self.cont_var.set("FLAC" if path.lower().endswith(".flac") else "WAV")
        if env is None or env.frames < self.reader.frames - 4096:
            self.env = None
            self._build_env()
        self._refresh_row()
        self.redraw()
        self._enable()
        return True

    def close(self):
        if self.reader is not None:
            self.reader.close()
        self.reader = None

    def total_s(self):
        return 0.0 if self.segs is None else self.segs.total / float(self.reader.fs)

    def _build_env(self):
        """Waveform envelope of the whole file (in blocks, in a thread) - with a recording from the module it is already done and this is not called."""
        rd = self.reader
        env = dsp.Envelope(rd.fs, 512)
        self._busy = True
        self.lbl.configure(text=tl("Computing the course of the recording…"))
        done = {"v": False}

        def work():
            try:
                for i in range(0, rd.frames, 1 << 20):
                    x = rd.read(i, i + (1 << 20))
                    if x.shape[1] == 1:
                        x = np.repeat(x, 2, axis=1)
                    env.push(x[:, :2])
            finally:
                done["v"] = True

        threading.Thread(target=work, daemon=True).start()

        def poll():
            if not done["v"]:
                self.after(150, poll)
                return
            self.env = env
            self._busy = False
            self.lbl.configure(text=self._hint())
            self.redraw()
        self.after(150, poll)

    def _hint(self):
        return (tl("Mark a section with the mouse (dragging; Shift = adjust the edge of the selection), wheel = zoom. “Cut out the selected” removes "
                   "it from the recording (the edits are written to a new file, the original stays). Typically: the lead-in before the signal, the "
                   "end of the recording or the window when turning the LP."))

    def _refresh_row(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        if self.reader is None:
            return
        rd = self.reader
        size = os.path.getsize(self.path) / 1e6 if os.path.exists(self.path) else 0
        dur = self.total_s()
        self.tree.insert("", "end", values=(os.path.basename(self.path), fmt_time(dur), tl("%g kHz / %s bit%s") % (rd.fs / 1000.0, rd.bits, "" if rd.kind == "wav" else tl(" FLAC")),
                                            "%.1f MB" % size, tl("cut sections: %d") % (len(self.segs.ranges) - 1) if self.segs.edited() else tl("without edits")))
        self.lbl.configure(text=self._hint())

    # ------------------------------------------------------------------ view
    def _source_ranges_view(self, v0, v1):
        return self.segs.source_ranges(v0, v1)

    def _data(self, v0, v1, npix):
        """The envelope for the virtual samples [v0, v1) in `npix` columns (from the source sections after editing)."""
        rd = self.reader
        total = max(v1 - v0, 1)
        parts_mn, parts_mx = [], []
        for a, b in self.segs.source_ranges(v0, v1):
            npx = max(1, int(round(npix * (b - a) / total)))
            if (b - a) / float(npx) < 1024 or self.env is None:
                x = rd.read(a, b)
                if x.shape[1] == 1:
                    x = np.repeat(x, 2, axis=1)
                mn, mx = dsp.minmax_cols(x[:, :2], npx)
            else:
                mn, mx = self.env.get(a, b, npx)
            parts_mn.append(mn)
            parts_mx.append(mx)
        if not parts_mn:
            return None
        return dict(t0=v0 / float(rd.fs), t1=v1 / float(rd.fs), mn=np.concatenate(parts_mn), mx=np.concatenate(parts_mx))

    def redraw(self):
        if self.reader is None:
            self.wave.draw(None, (0, 1))
            return
        fs = self.reader.fs
        a0, a1 = self._view
        W = max(100, self.wave.wh()[0] - 10)
        data = self._data(int(a0 * fs), int(a1 * fs), W)
        seams = [s / float(fs) for s in self.segs.seam_positions()]
        marks = []
        info = self.info
        if not self.segs.edited():
            if info.get("onset_s") is not None:
                marks.append((info["onset_s"], tl("start of the signal")))
            if info.get("drop_s") is not None:
                marks.append((info["drop_s"], tl("needle drop", "short")))
        self.wave.sel = None if self.sel_frames is None else (self.sel_frames[0] / float(fs), self.sel_frames[1] / float(fs))
        self.wave.draw(data, self._view, seams=seams, markers=marks)
        tot = max(self.total_s(), 1e-9)
        self.hs.set(a0 / tot, a1 / tot)
        self._sel_text()

    def _scroll(self, *args):
        if self.reader is None:
            return
        tot = self.total_s()
        a0, a1 = self._view
        span = a1 - a0
        if args[0] == "moveto":
            a0 = float(args[1]) * tot
        elif args[0] == "scroll":
            a0 += int(args[1]) * span * (0.9 if args[2] == "pages" else 0.1)
        a0 = min(max(0.0, a0), max(0.0, tot - span))
        self._view = (a0, a0 + span)
        self.redraw()

    def zoom(self, factor, center=None):
        if self.reader is None:
            return
        tot = self.total_s()
        a0, a1 = self._view
        c = center if center is not None else 0.5 * (a0 + a1)
        span = min(tot, max(0.005, (a1 - a0) * factor))
        n0 = c - (c - a0) / (a1 - a0) * span
        n0 = min(max(0.0, n0), max(0.0, tot - span))
        self._view = (n0, n0 + span)
        self.redraw()

    def _wheel(self, direction, t):
        self.zoom(0.7 if direction > 0 else 1.0 / 0.7, t)

    def zoom_all(self):
        if self.reader is not None:
            self._view = (0.0, max(self.total_s(), 1e-3))
            self.redraw()

    def zoom_sel(self):
        if self.sel_frames is not None:
            fs = self.reader.fs
            a, b = self.sel_frames[0] / float(fs), self.sel_frames[1] / float(fs)
            pad = (b - a) * 0.05
            self._view = (max(0.0, a - pad), min(self.total_s(), b + pad))
            self.redraw()

    # ------------------------------------------------------------------ selection
    def _on_select(self, sel, final):
        if self.reader is None:
            return
        fs = self.reader.fs
        if sel is None:
            self.sel_frames = None
        else:
            a = int(round(max(0.0, sel[0]) * fs))
            b = int(round(min(self.total_s(), sel[1]) * fs))
            self.sel_frames = (a, b) if b > a else None
        self._sel_text()
        self._enable()

    def _sel_text(self):
        if self.sel_frames is None or self.reader is None:
            self.a_var.set("")
            self.b_var.set("")
            self.lbl_sel.configure(text=tl("nothing is selected", "marked"))
            return
        fs = float(self.reader.fs)
        a, b = self.sel_frames[0] / fs, self.sel_frames[1] / fs
        if str(self.focus_get()).endswith(("entry", "entry2")):
            pass
        self.a_var.set("%.3f" % a)
        self.b_var.set("%.3f" % b)
        self.lbl_sel.configure(text=tl("selected %s (%.2f s)") % (fmt_time(b - a, True), b - a))

    def _entry_sel(self):
        if self.reader is None:
            return
        try:
            a = float(self.a_var.get().replace(",", "."))
            b = float(self.b_var.get().replace(",", "."))
        except ValueError:
            return
        fs = self.reader.fs
        a, b = max(0.0, min(a, b)), min(self.total_s(), max(a, b))
        self.sel_frames = (int(round(a * fs)), int(round(b * fs))) if b > a else None
        self.redraw()
        self._enable()

    def select_all(self):
        if self.reader is not None:
            self.sel_frames = (0, self.segs.total)
            self.redraw()
            self._enable()

    def clear_sel(self):
        self.sel_frames = None
        self.redraw()
        self._enable()

    def select_intro(self):
        if self.reader is None:
            return
        fs = self.reader.fs
        t = self.info.get("onset_s")
        if t is None or self.segs.edited():
            messagebox.showinfo(tl("Lead-in"), tl("The start of the signal was not detected (or the recording has already been edited) - mark a section with the mouse."), parent=self)
            return
        b = int(max(0.0, t - 0.5) * fs)
        if b <= 0:
            messagebox.showinfo(tl("Lead-in"), tl("There is no section to remove before the signal."), parent=self)
            return
        self.sel_frames = (0, b)
        self.redraw()
        self._enable()

    def select_outro(self):
        if self.reader is None:
            return
        fs = self.reader.fs
        t = self.info.get("signal_end_s")
        if t is None or self.segs.edited():
            messagebox.showinfo(tl("Tail"), tl("The end of the signal was not detected (or the recording has already been edited) - mark a section with the mouse."), parent=self)
            return
        a = int(min(self.segs.total, (t + 0.5) * fs))
        if a >= self.segs.total - int(0.2 * fs):
            messagebox.showinfo(tl("Tail"), tl("There is no section to remove after the signal."), parent=self)
            return
        self.sel_frames = (a, self.segs.total)
        self.redraw()
        self._enable()

    # ------------------------------------------------------------------ cutting and saving
    def cut(self):
        if self.reader is None or self.sel_frames is None:
            return
        a, b = self.sel_frames
        n = self.segs.cut(a, b)
        self.sel_frames = None
        tot = self.total_s()
        self._view = (min(self._view[0], max(0.0, tot - 1e-3)), min(max(self._view[1], 0.01), tot) if tot else 1.0)
        if self._view[1] <= self._view[0]:
            self._view = (0.0, max(tot, 1e-3))
        self._refresh_row()
        self.redraw()
        self._enable()
        return n

    def undo(self):
        if self.reader is not None and self.segs.undo():
            self.sel_frames = None
            self.zoom_all()
            self._refresh_row()
            self._enable()

    def _ext(self):
        return ".flac" if self.cont_var.get() == "FLAC" else ".wav"

    def _save(self, ranges, suffix, title):
        base = os.path.splitext(self.path)[0]
        if base.endswith(".rec"):
            base = base[:-4]
        path = filedialog.asksaveasfilename(parent=self, title=title, initialdir=os.path.dirname(self.path), initialfile=os.path.basename(base) + suffix + self._ext(),
                                            defaultextension=self._ext(), filetypes=[(tl("Audio"), "*.wav *.flac")])
        if not path:
            return None
        cont = "flac" if path.lower().endswith(".flac") else "wav"
        self.lbl.configure(text=tl("Saving…"))
        self.update_idletasks()
        try:
            res = spool.export(self.reader, ranges, path, cont, self.reader.fmt)
        except Exception as e:
            messagebox.showerror(tl("Saving failed"), str(e), parent=self)
            self.lbl.configure(text=self._hint())
            return None
        self.lbl.configure(text=tl("Saved: %s (%s)") % (path, fmt_time(res["frames"] / float(res["fs"]), True)))
        return res

    def save_selection(self):
        if self.reader is None or self.sel_frames is None:
            return
        self._save(self.segs.source_ranges(*self.sel_frames), "_selection", tl("Save the selected section"))

    def save_all(self):
        if self.reader is None:
            return
        return self._save(self.segs.ranges, "_edited" if self.segs.edited() else "_copy", tl("Save the recording"))

    def export_for_analysis(self):
        """Path to the file with the current content (when edited it is written to `<name>_edited.wav` next to the recording)."""
        if self.reader is None:
            return None
        if not self.segs.edited():
            return self.path
        base = os.path.splitext(self.path)[0]
        out = base + "_edited.wav"
        spool.export(self.reader, self.segs.ranges, out, "wav", self.reader.fmt)
        return out

    def _analyze(self):
        if self.on_analyze and self.reader is not None:
            self.on_analyze(self)

    def _enable(self):
        has = self.reader is not None
        sel = has and self.sel_frames is not None
        st = lambda ok: "!disabled" if ok else "disabled"
        for k in ("all", "intro", "outro", "none", "analyze"):
            self.btn[k].state([st(has)])
        for k in ("cut", "save_sel"):
            self.btn[k].state([st(sel)])
        self.btn["undo"].state([st(has and self.segs is not None and bool(self.segs._undo))])
        self.btn["save_all"].state([st(has)])
