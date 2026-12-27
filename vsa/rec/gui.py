"""The window “Recording module / live analysis” (Tk)."""
from ..i18n import tl, localize_numbers as _ln
import datetime
import os
import queue
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox

import numpy as np

from .. import lpradius
from ..catalog import LPS, DROP_NO, tracks_with_drop, get_lp, get_track
from . import config, dsp, live
from .backend import (BackendError, FakeBackend, SoundDeviceBackend, FORMAT_LABEL, FORMATS, pair_label)
from .editor import EditorPanel
from .engine import Recorder
from .widgets import BigButton, VUMeter, WaveView, SpecView, SpectrumView, TaeView, TopView, NoisePanel, fmt_time

WAVE_SPANS = [(tl("Whole recording"), None), (tl("Last 120 s"), 120.0), (tl("Last 30 s"), 30.0), (tl("Last 10 s"), 10.0), (tl("Last 5 s"), 5.0),
              (tl("Last 1 s"), 1.0), (tl("Oscilloscope 200 ms"), 0.2), (tl("Oscilloscope 50 ms"), 0.05), (tl("Oscilloscope 10 ms"), 0.01)]
SPEC_SPANS = [(tl("Whole recording"), None), (tl("Last 120 s"), 120.0), (tl("Last 60 s"), 60.0), (tl("Last 30 s"), 30.0), (tl("Last 10 s"), 10.0)]
SPEC_BANDS = [("0 - 200 Hz", "low"), (tl("20 Hz - 20 kHz"), "main"), (tl("10 - 50 kHz"), "high")]
SPEC_CH = [("L + R", "sum"), ("L", "L"), ("R", "R"), (tl("L − R (vertical)"), "diff")]
Y_SCALES = [(tl("±1 (full scale)"), 1.0), (_ln("±0,3"), 0.3), (_ln("±0,1"), 0.1), (_ln("±0,03"), 0.03), (_ln("±0,01"), 0.01), (_ln("±0,003"), 0.003), (tl("automatic"), 0.0)]
FFT_NS = [4096, 16384, 65536, 262144]
FFT_MAX = [(tl("up to 24 kHz"), 24000.0), (tl("up to 48 kHz"), 48000.0), (tl("up to 96 kHz"), 96000.0)]
NO_TRACK = tl("Record only (without live analysis)")


def _default_dir():
    return os.path.join(os.path.expanduser("~"), "Documents", "VinylSetupAnalyzer", "Nahravky")


class RecorderWindow(tk.Toplevel):
    def __init__(self, app, backend=None):
        super().__init__(app)
        self.app = app
        self.cfg = config.load()
        self.title(tl("Recording module and live analysis"))
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry("%dx%d+20+20" % (min(1560, sw - 60), min(960, sh - 90)))
        self.minsize(1100, 680)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.fake = bool(self.cfg.get("fake")) or os.environ.get("VSA_FAKE_ADC", "") not in ("", "0")
        self.backend = backend or self._make_backend()
        self.engine = Recorder(self.backend)
        self.uiq = queue.Queue()
        self.devices = []
        self.caps = {}                    # device key → Caps
        self.probing = set()
        self.sel_key = self.cfg.get("device", "")
        self.live = None
        self.noise = None
        self.rec_path = ""
        self.rec_meta = {}
        self.spectrum = None
        self.tae = None
        self.spin = 0.0
        self.last_result_t = None
        self._closing = False
        self._scan_err = ""
        self._stop_evt = threading.Event()
        self._pal_id = None
        self._n = 0
        self._build()
        self._apply_pal()
        self.engine.set_gain(self.cfg["master_db"], self.cfg["trim_l_db"], self.cfg["trim_r_db"])
        self._th = threading.Thread(target=self._scan_loop, daemon=True)
        self._th.start()
        self.after(50, self._tick)
        self.after(100, self._drain)

    def _make_backend(self):
        if self.fake:
            return FakeBackend(speed=1.0, lp_id=self.cfg.get("lp", "ap"), track_no=self.cfg.get("track") or 1, pre_s=5.0)
        return SoundDeviceBackend()

    # ============================================================================================ UI
    def _build(self):
        pal = self.app.pal
        root = ttk.Frame(self, padding=(8, 6))
        root.pack(fill="both", expand=True)
        # ------------------------------------------------ row 1: ADC
        r1 = ttk.Frame(root)
        r1.pack(fill="x")
        ttk.Label(r1, text=tl("ADC:")).pack(side="left")
        self.dev_frame = tk.Frame(r1, background=pal["border"], padx=2, pady=2)
        self.dev_frame.pack(side="left", padx=(4, 4))
        self.dev_var = tk.StringVar()
        self.cb_dev = ttk.Combobox(self.dev_frame, textvariable=self.dev_var, state="readonly", width=34, postcommand=lambda: self.after(15, self._green_popdown))
        self.cb_dev.pack()
        self.cb_dev.bind("<<ComboboxSelected>>", self._dev_chosen)
        self.lbl_ready = ttk.Label(r1, text=tl("looking for an ADC…"), width=30)
        self.lbl_ready.pack(side="left", padx=4)
        ttk.Label(r1, text=tl("Channels:")).pack(side="left", padx=(8, 2))
        self.pair_var = tk.StringVar()
        self.cb_pair = ttk.Combobox(r1, textvariable=self.pair_var, state="readonly", width=12)
        self.cb_pair.pack(side="left")
        self.cb_pair.bind("<<ComboboxSelected>>", lambda e: self._param_changed())
        ttk.Label(r1, text=tl("Sampling:")).pack(side="left", padx=(8, 2))
        self.fs_var = tk.StringVar()
        self.cb_fs = ttk.Combobox(r1, textvariable=self.fs_var, state="readonly", width=10)
        self.cb_fs.pack(side="left")
        self.cb_fs.bind("<<ComboboxSelected>>", lambda e: self._fs_changed())
        ttk.Label(r1, text=tl("Bit depth:")).pack(side="left", padx=(8, 2))
        self.fmt_var = tk.StringVar()
        self.cb_fmt = ttk.Combobox(r1, textvariable=self.fmt_var, state="readonly", width=15)
        self.cb_fmt.pack(side="left")
        self.cb_fmt.bind("<<ComboboxSelected>>", lambda e: self._param_changed())
        self.fake_var = tk.BooleanVar(value=self.fake)
        # ------------------------------------------------ row 2: track, output
        r2 = ttk.Frame(root)
        r2.pack(fill="x", pady=(4, 0))
        ttk.Label(r2, text=tl("Record:")).pack(side="left")
        self.lp_var = tk.StringVar()
        self.cb_lp = ttk.Combobox(r2, textvariable=self.lp_var, state="readonly", width=28, values=[lp.short for lp in LPS])
        self.cb_lp.pack(side="left", padx=4)
        self.cb_lp.bind("<<ComboboxSelected>>", lambda e: self._lp_changed())
        ttk.Label(r2, text=tl("Live analysis of the track:")).pack(side="left", padx=(8, 2))
        self.track_var = tk.StringVar()
        self.cb_track = ttk.Combobox(r2, textvariable=self.track_var, state="readonly", width=50)
        self.cb_track.pack(side="left")
        self.cb_track.bind("<<ComboboxSelected>>", lambda e: self._track_changed())
        self.btn_mark = ttk.Button(r2, text=tl("The track started now"), command=self._mark_now, state="disabled")
        self.btn_mark.pack(side="left", padx=6)
        r2b = ttk.Frame(root)
        r2b.pack(fill="x", pady=(4, 0))
        self.save_var = tk.BooleanVar(value=True)
        self.chk_save = ttk.Checkbutton(r2b, text=tl("Save to a file"), variable=self.save_var)
        self.chk_save.pack(side="left", padx=(0, 2))
        self.cont_var = tk.StringVar(value=self.cfg["container"].upper())
        ttk.Combobox(r2b, textvariable=self.cont_var, values=["WAV", "FLAC"], width=6, state="readonly").pack(side="left")
        ttk.Label(r2b, text=tl("to folder:")).pack(side="left", padx=(6, 2))
        self.dir_var = tk.StringVar(value=self.cfg.get("out_dir") or _default_dir())
        ttk.Entry(r2b, textvariable=self.dir_var, width=36).pack(side="left", fill="x", expand=True)
        ttk.Button(r2b, text="…", width=3, command=self._browse).pack(side="left", padx=2)
        self.lbl_purpose = ttk.Label(root, text="", style="Dim.TLabel", wraplength=1400, justify="left")
        self.lbl_purpose.pack(fill="x", pady=(2, 0))
        # ------------------------------------------------ row 3: controls
        r3 = ttk.Frame(root)
        r3.pack(fill="x", pady=(4, 4))
        bigf = tkfont.nametofont("TkDefaultFont").copy()
        bigf.configure(size=bigf.cget("size") + 5, weight="bold")
        self.big_font = bigf
        self.btn_rec = BigButton(r3, tl("●  Record"), self._record, font=bigf, width=12)
        self.btn_rec.pack(side="left", padx=(0, 6))
        self.btn_pause = ttk.Button(r3, text=tl("⏸  Pause"), command=self._pause, width=9)
        self.btn_pause.pack(side="left", padx=2, ipady=8)
        self.btn_stop = ttk.Button(r3, text=tl("■  STOP"), command=self._stop, width=9)
        self.btn_stop.pack(side="left", padx=2, ipady=8)
        self.btn_mon = ttk.Button(r3, text=tl("Level preview"), command=self._toggle_monitor, width=14)
        self.btn_mon.pack(side="left", padx=(14, 2), ipady=4)
        self.time_var = tk.StringVar(value="0:00")
        tf = tkfont.nametofont("TkDefaultFont").copy()
        tf.configure(size=tf.cget("size") + 10, weight="bold")
        ttk.Label(r3, textvariable=self.time_var, font=tf, width=9).pack(side="left", padx=(16, 4))
        self.state_var = tk.StringVar(value="")
        ttk.Label(r3, textvariable=self.state_var, style="Accent.TLabel").pack(side="left", padx=4)
        # views
        vf = ttk.Frame(r3)
        vf.pack(side="right")
        ttk.Label(vf, text=tl("Views:"), style="Dim.TLabel").pack(side="left", padx=4)
        self.show = {}
        for key, text in (("w1", tl("Waveform 1")), ("w2", tl("Waveform 2")), ("spec", tl("Spectrogram")), ("fft", tl("FFT"))):
            v = tk.BooleanVar(value=True)
            self.show[key] = v
            ttk.Checkbutton(vf, text=text, variable=v, command=self._layout_views).pack(side="left", padx=3)
        # ------------------------------------------------ body
        body = ttk.PanedWindow(root, orient="horizontal")
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body, width=250)
        center = ttk.Frame(body)
        right = ttk.Frame(body, width=520)
        body.add(left, weight=0)
        body.add(center, weight=3)
        body.add(right, weight=1)
        self._build_left(left)
        self._build_center(center)
        self._build_right(right)
        self.body = body
        self.after(120, self._place_sashes)
        self.status_var = tk.StringVar(value="")
        sb = ttk.Frame(root)
        sb.pack(fill="x", pady=(3, 0))
        ttk.Checkbutton(sb, text=tl("Simulated ADC (demo without hardware)"), variable=self.fake_var, command=self._toggle_fake).pack(side="right")
        ttk.Label(sb, textvariable=self.status_var, style="Dim.TLabel", wraplength=1100).pack(side="left", fill="x", expand=True)
        # initial values
        lp_id = self.cfg.get("lp", "ap")
        self.cb_lp.current([lp.id for lp in LPS].index(lp_id) if lp_id in [lp.id for lp in LPS] else 0)
        self._fill_tracks(select=self.cfg.get("track", 0))
        self._set_combo(self.cb_fs, ["%d Hz" % self.cfg["fs"]], 0)
        self._set_combo(self.cb_fmt, [FORMAT_LABEL.get(self.cfg["fmt"], "24 bit")], 0)
        self._set_combo(self.cb_pair, [pair_label(tuple(self.cfg["pair"]))], 0)
        self._buttons()

    def _place_sashes(self):
        """With a narrow window (1280 px laptops) the requested width of the columns would push the right column beyond the edge: the split is set according to the real width."""
        try:
            self.update_idletasks()
            w = self.body.winfo_width()
            if w < 200:
                self.after(150, self._place_sashes)
                return
            left_w = 268
            right_w = max(440, min(560, int(w * 0.36)))
            self.body.sashpos(0, left_w)
            self.body.sashpos(1, max(left_w + 300, w - right_w))
        except tk.TclError:
            pass

    @staticmethod
    def _set_combo(cb, values, idx):
        cb["values"] = values
        if values:
            cb.current(max(0, min(idx, len(values) - 1)))

    def _build_left(self, f):
        self.vu = VUMeter(f, self.app.pal, self.app.dark)
        self.vu.pack(fill="both", expand=True)
        self.vu.bind("<Button-1>", lambda e: self.engine.reset_peaks())
        g = ttk.LabelFrame(f, text=tl("Gain (digital)"), padding=4)
        g.pack(fill="x", pady=(4, 0))
        self.sl = {}
        for key, text, lo, hi, init in (("master", tl("Master (ADC)"), -24.0, 24.0, self.cfg["master_db"]), ("l", tl("Channel L"), -12.0, 12.0, self.cfg["trim_l_db"]),
                                        ("r", tl("Channel R"), -12.0, 12.0, self.cfg["trim_r_db"])):
            row = ttk.Frame(g)
            row.pack(fill="x")
            ttk.Label(row, text=text, width=12).pack(side="left")
            var = tk.DoubleVar(value=init)
            lab = ttk.Label(row, width=8, anchor="e")
            sc = ttk.Scale(row, from_=lo, to=hi, variable=var, command=lambda v, k=key: self._gain_changed(k))
            sc.pack(side="left", fill="x", expand=True, padx=4)
            lab.pack(side="left")
            sc.bind("<Double-Button-1>", lambda e, k=key: self._gain_reset(k))
            self.sl[key] = (var, lab)
            lab.configure(text="%+.1f dB" % init)
        ttk.Label(g, wraplength=235, justify="left", style="Dim.TLabel",
                  text=tl("The hardware gain of the ADC cannot be set from the program - set it on the device. The gain here is digital (before the meters, "
                          "the analysis and writing; at 0 dB the samples are unchanged). Double-click the slider = 0 dB.")).pack(fill="x", pady=(4, 0))

    def _section(self, parent, key, title):
        fr = ttk.LabelFrame(parent, text=title, padding=3)
        hdr = ttk.Frame(fr)
        hdr.pack(fill="x")
        return fr, hdr

    def _build_center(self, f):
        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True)
        self.nb = nb
        live_tab = ttk.Frame(nb)
        nb.add(live_tab, text=tl("Live views"))
        self.pane = ttk.PanedWindow(live_tab, orient="vertical")
        self.pane.pack(fill="both", expand=True)
        pal, dark = self.app.pal, self.app.dark
        # waveform 1 and 2
        self.frames = {}
        self.wv = {}
        for key, title, dspan, dscale in (("w1", tl("Waveform 1"), tl("Last 30 s"), _ln("±0,3")), ("w2", tl("Waveform 2"), tl("Oscilloscope 50 ms"), _ln("±0,3"))):
            fr, hdr = self._section(self.pane, key, title)
            sp = tk.StringVar(value=self.cfg.get("wave_view" if key == "w1" else "wave_views2") or dspan)
            if sp.get() not in [x[0] for x in WAVE_SPANS]:
                sp.set(dspan)
            ysc = tk.StringVar(value=[n for n, v in Y_SCALES if n.startswith(dscale)][0])
            ttk.Label(hdr, text=tl("Range:")).pack(side="left")
            ttk.Combobox(hdr, textvariable=sp, values=[x[0] for x in WAVE_SPANS], state="readonly", width=20).pack(side="left", padx=4)
            ttk.Label(hdr, text=tl("Amplitude:")).pack(side="left", padx=(8, 0))
            ttk.Combobox(hdr, textvariable=ysc, values=[x[0] for x in Y_SCALES], state="readonly", width=18).pack(side="left", padx=4)
            wv = WaveView(fr, pal, dark, height=130)
            wv.pack(fill="both", expand=True)
            self.frames[key] = fr
            self.wv[key] = (wv, sp, ysc)
        # spektrogram
        fr, hdr = self._section(self.pane, "spec", tl("Spectrogram"))
        self.spec_band = tk.StringVar(value=[n for n, v in SPEC_BANDS if v == self.cfg.get("spec_band")][0] if self.cfg.get("spec_band") in [v for _, v in SPEC_BANDS] else tl("20 Hz - 20 kHz"))
        self.spec_span = tk.StringVar(value=tl("Last 30 s"))
        self.spec_chv = tk.StringVar(value=SPEC_CH[0][0])
        ttk.Label(hdr, text=tl("Band:")).pack(side="left")
        ttk.Combobox(hdr, textvariable=self.spec_band, values=[x[0] for x in SPEC_BANDS], state="readonly", width=16).pack(side="left", padx=4)
        ttk.Label(hdr, text=tl("Range:")).pack(side="left", padx=(8, 0))
        ttk.Combobox(hdr, textvariable=self.spec_span, values=[x[0] for x in SPEC_SPANS], state="readonly", width=18).pack(side="left", padx=4)
        ttk.Label(hdr, text=tl("Channel:")).pack(side="left", padx=(8, 0))
        cbc = ttk.Combobox(hdr, textvariable=self.spec_chv, values=[x[0] for x in SPEC_CH], state="readonly", width=18)
        cbc.pack(side="left", padx=4)
        cbc.bind("<<ComboboxSelected>>", lambda e: self.engine.set_spec_channel(dict(SPEC_CH)[self.spec_chv.get()]))
        self.dmin, self.dmax = tk.DoubleVar(value=-120.0), tk.DoubleVar(value=-20.0)
        ttk.Label(hdr, text=tl("Colours from/to dB:")).pack(side="left", padx=(8, 0))
        ttk.Spinbox(hdr, from_=-150, to=-30, increment=5, textvariable=self.dmin, width=5).pack(side="left", padx=2)
        ttk.Spinbox(hdr, from_=-100, to=0, increment=5, textvariable=self.dmax, width=5).pack(side="left", padx=2)
        self.spec = SpecView(fr, pal, dark, height=170)
        self.spec.pack(fill="both", expand=True)
        self.frames["spec"] = fr
        # FFT
        fr, hdr = self._section(self.pane, "fft", tl("Live spectrum (FFT)"))
        self.fft_n = tk.StringVar(value="%d" % self.cfg.get("fft_n", 16384))
        self.fft_ch = tk.StringVar(value="L a R")
        self.fft_max = tk.StringVar(value=FFT_MAX[0][0])
        ttk.Label(hdr, text=tl("Window size:")).pack(side="left")
        cb = ttk.Combobox(hdr, textvariable=self.fft_n, values=["%d" % n for n in FFT_NS], state="readonly", width=8)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._fft_reset())
        ttk.Label(hdr, text=tl("Channels:")).pack(side="left", padx=(8, 0))
        cb2 = ttk.Combobox(hdr, textvariable=self.fft_ch, values=["L a R", "L + R"], state="readonly", width=8)
        cb2.pack(side="left", padx=4)
        cb2.bind("<<ComboboxSelected>>", lambda e: self._fft_reset())
        ttk.Label(hdr, text="Os:").pack(side="left", padx=(8, 0))
        ttk.Combobox(hdr, textvariable=self.fft_max, values=[x[0] for x in FFT_MAX], state="readonly", width=10).pack(side="left", padx=4)
        ttk.Button(hdr, text=tl("Reset peaks"), command=lambda: self.spectrum and self.spectrum.reset_peak()).pack(side="left", padx=8)
        self.fft = SpectrumView(fr, pal, dark, height=170)
        self.fft.pack(fill="both", expand=True)
        self.frames["fft"] = fr
        self._shown = []
        self._layout_views()
        # editing
        self.editor = EditorPanel(nb, self.app, on_analyze=self._analyze_recording, on_new=self._new_recording)
        nb.add(self.editor, text=tl("Recording (editing)"))

    def _layout_views(self):
        for k in self._shown:
            try:
                self.pane.forget(self.frames[k])
            except tk.TclError:
                pass
        self._shown = []
        for k in ("w1", "w2", "spec", "fft"):
            if self.show[k].get():
                self.pane.add(self.frames[k], weight=1)
                self._shown.append(k)

    def _build_right(self, f):
        pal, dark = self.app.pal, self.app.dark
        hd = ttk.Frame(f)
        hd.pack(fill="x")
        ttk.Label(hd, text=tl("Live analysis"), font=self.big_font).pack(side="left")
        self.lbl_live = ttk.Label(hd, text="", style="Dim.TLabel", wraplength=380, justify="left")
        self.lbl_live.pack(side="left", padx=8)
        cols = ("val", "lvl")
        tw = ttk.Frame(f)
        tw.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tw, columns=cols, show="tree headings", height=9, selectmode="browse")
        self.tree.heading("#0", text=tl("Quantity  (★ decides the sound, ▶ purpose of the track)"))
        self.tree.heading("val", text=tl("Value"))
        self.tree.heading("lvl", text=tl("State"))
        self.tree.column("#0", width=250, minwidth=150, anchor="w", stretch=True)
        self.tree.column("val", width=92, minwidth=70, anchor="e", stretch=False)
        self.tree.column("lvl", width=64, minwidth=50, anchor="w", stretch=False)
        sb = ttk.Scrollbar(tw, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self._tree_tags()
        self.txt = tk.Text(f, height=4, wrap="word", relief="flat", padx=4, pady=2)
        self.txt.pack(fill="x", pady=(3, 0))
        self.app.style_text(self.txt)
        self.txt.configure(state="disabled")
        mid = ttk.Frame(f)
        mid.pack(fill="x", pady=(4, 0))
        self.top = TopView(mid, pal, dark, width=210, height=200)
        self.top.pack(side="left")
        self.tae_view = TaeView(mid, pal, dark, height=200)
        self.tae_view.pack(side="left", fill="x", expand=True, padx=(4, 0))
        nf = ttk.LabelFrame(f, text=tl("Noise of the recording chain and the groove"), padding=4)
        nf.pack(fill="x", pady=(4, 0))
        self.noise_panel = NoisePanel(nf)
        self.noise_panel.pack(fill="x")

    def _tree_tags(self):
        p = self.app.pal
        st = ttk.Style(self)
        self.tree.tag_configure("prio2", background=p["sel_bg"], foreground=p["sel_fg"])
        self.tree.tag_configure("prio1", background="#fff3c4" if not self.app.dark else "#4a4220", foreground=p["fg"] if self.app.dark else "#000000")
        self.tree.tag_configure("ok", foreground=p["ok"])
        self.tree.tag_configure("warn", foreground=p["warn"])
        self.tree.tag_configure("bad", foreground=p["bad"])

    def _apply_pal(self):
        p, d = self.app.pal, self.app.dark
        self._pal_id = id(p)
        self.vu.set_pal(p, d)
        self.vu._build()
        for k, (wv, _, _) in self.wv.items():
            wv.set_pal(p, d)
        for w in (self.spec, self.fft, self.tae_view, self.top):
            w.set_pal(p, d)
        self.editor.set_pal(p, d)
        self._tree_tags()
        self.app.style_text(self.txt)
        self._paint_ready()

    # ============================================================================================ track
    def _lp(self):
        return LPS[self.cb_lp.current() if self.cb_lp.current() >= 0 else 0]

    def _fill_tracks(self, select=0):
        lp = self._lp()
        ts = tracks_with_drop(lp)
        self._tracks = [None] + ts
        vals = [NO_TRACK] + [t.title if t.no != DROP_NO else tl("Needle drop (the moment the cartridge is placed)") for t in ts]
        idx = 0
        for i, t in enumerate(self._tracks):
            if t is not None and t.no == select:
                idx = i
        self._set_combo(self.cb_track, vals, idx)

    def _sel_track(self):
        i = self.cb_track.current()
        return self._tracks[i] if 0 <= i < len(self._tracks) else None

    def _lp_changed(self):
        self._fill_tracks(0)
        self._track_changed()

    def _track_changed(self):
        t = self._sel_track()
        self.cfg["lp"] = self._lp().id
        self.cfg["track"] = 0 if t is None else t.no
        if t is None:
            self.lbl_purpose.configure(text=tl("Without live analysis: it only records (or monitors the level). The position on the record and the TAE curve are shown after selecting a track."))
            self.save_var.set(True)
            self.chk_save.state(["disabled"])
        else:
            purpose, params = live.track_purpose(t.lp, t.no)
            self.lbl_purpose.configure(text="%s%s" % (purpose, (tl("   ▶ being tuned: %s") % ", ".join(params)) if params else ""))
            self.chk_save.state(["!disabled"])
        if self.fake and isinstance(self.backend, FakeBackend):
            self.backend.lp_id, self.backend.track_no = self._lp().id, (t.no if t is not None and t.no != DROP_NO else (t.no if t else 1))
            if t is not None and t.no == DROP_NO:
                self.backend.track_no = 1
        self._buttons()
        self._draw_pos()

    def _mark_now(self):
        s = self.engine.session
        if s is not None:
            s.activity.mark_now()
            self.status_var.set(tl("The start of the track was marked at %s (after that it is no longer searched automatically).") % fmt_time(s.activity.forced_onset, True))

    # ============================================================================================ devices
    def _scan_loop(self):
        last_err = None
        while not self._stop_evt.is_set():
            t0 = time.monotonic()
            if self.engine.state == "idle":
                try:
                    devs = self.backend.refresh()
                    self.uiq.put(("devices", devs, None))
                    last_err = None
                except BackendError as e:
                    if str(e) != last_err:
                        self.uiq.put(("devices", [], str(e)))
                    last_err = str(e)
                except Exception as e:
                    if str(e) != last_err:
                        self.uiq.put(("devices", [], tl("Error while looking for an ADC: %s") % e))
                    last_err = str(e)
            wait = max(0.2, float(self.cfg.get("rescan_s", 1.0)) - (time.monotonic() - t0))
            self._stop_evt.wait(wait)

    def _probe_async(self, dev):
        if dev.key in self.caps or dev.key in self.probing:
            return
        self.probing.add(dev.key)

        def work():
            try:
                caps = self.backend.probe(dev)
                self.uiq.put(("caps", dev.key, caps, None))
            except Exception as e:
                self.uiq.put(("caps", dev.key, None, str(e)))
        threading.Thread(target=work, daemon=True).start()
        self.status_var.set(tl("Detecting the supported sample rates and bit depths of the ADC…"))

    def _drain(self):
        if self._closing:
            return
        try:
            while True:
                m = self.uiq.get_nowait()
                if m[0] == "devices":
                    self._apply_devices(m[1], m[2])
                elif m[0] == "caps":
                    self.probing.discard(m[1])
                    if m[2] is not None:
                        self.caps[m[1]] = m[2]
                        if m[1] == self._sel_dev_key():
                            self._apply_caps()
                    else:
                        self.status_var.set(tl("The ADC parameters could not be detected: %s") % m[3])
        except queue.Empty:
            pass
        self.after(100, self._drain)

    def _sel_dev(self):
        return self.backend.find(self.devices, self.sel_key)

    def _sel_dev_key(self):
        d = self._sel_dev()
        return d.key if d else None

    def _apply_devices(self, devs, err):
        if err:
            self._scan_err = err
            self.status_var.set(err)
        keys = [d.key for d in devs]
        if keys == [d.key for d in self.devices] and not err:
            self._paint_ready()
            return
        self.devices = devs
        show_api = len({d.hostapi for d in devs}) > 1
        sel = self._sel_dev()
        labels = []
        for d in devs:
            lab = d.label(show_api)
            labels.append(("● " + lab) if (sel is not None and d.key == sel.key) else lab)
        self._dev_labels = labels
        self.cb_dev["values"] = labels
        if sel is not None:
            self.cb_dev.current(devs.index(sel))
        elif self.sel_key:
            nm = self.sel_key.split("|")[0]
            self.dev_var.set(tl("%s  (not connected)") % nm)
        else:
            self.dev_var.set("")
        self._green_popdown()
        self._paint_ready()
        if sel is not None:
            self._pairs_for(sel)
            if sel.key in self.caps:
                self._apply_caps()
            else:
                self._probe_async(sel)
        self._buttons()

    def _green_popdown(self):
        """Green highlight of the last chosen ADC in the drop-down list (where the system allows it)."""
        try:
            pd = self.cb_dev.tk.eval("ttk::combobox::PopdownWindow %s" % self.cb_dev)
            lb = "%s.f.l" % pd
            sel = self._sel_dev()
            for i, d in enumerate(self.devices):
                good = sel is not None and d.key == sel.key
                self.cb_dev.tk.call(lb, "itemconfigure", i, "-foreground", "#1b8a3a" if good else self.app.pal["fg"],
                                    "-background", "#d6f5df" if good else self.app.pal["field"])
        except tk.TclError:
            pass

    def _paint_ready(self):
        p = self.app.pal
        sel = self._sel_dev()
        busy = self.engine.state != "idle"
        if sel is not None:
            self.dev_frame.configure(background="#2fbf5b")
            txt = tl("● ADC ready for recording") if not busy else tl("● ADC in use")
            self.lbl_ready.configure(text=txt, foreground="#1b8a3a" if not self.app.dark else "#5fd08c")
        elif self.sel_key:
            self.dev_frame.configure(background=p["bad"])
            self.lbl_ready.configure(text=tl("○ the last ADC is not connected"), foreground=p["bad"])
        else:
            self.dev_frame.configure(background=p["border"])
            self.lbl_ready.configure(text=tl("Select an ADC (%d found)") % len(self.devices) if self.devices else tl("No ADC found"), foreground=p["dim"])

    def _dev_chosen(self, e=None):
        i = self.cb_dev.current()
        if 0 <= i < len(self.devices):
            d = self.devices[i]
            self.sel_key = d.key
            self.cfg["device"] = d.key
            config.save(self.cfg)
            # rewrites the “●” mark in the list and highlights the selected device
            self._apply_devices(list(self.devices), None) if False else None
            show_api = len({x.hostapi for x in self.devices}) > 1
            self.cb_dev["values"] = [("● " if x.key == d.key else "") + x.label(show_api) for x in self.devices]
            self.cb_dev.current(i)
            self._green_popdown()
            self._pairs_for(d)
            if d.key in self.caps:
                self._apply_caps()
            else:
                self._probe_async(d)
            self._paint_ready()
            self._buttons()

    def _pairs_for(self, dev):
        pairs = dev.pairs()
        labs = [pair_label(p) for p in pairs]
        want = pair_label(tuple(self.cfg["pair"]))
        self._pairs = pairs
        self._set_combo(self.cb_pair, labs, labs.index(want) if want in labs else 0)

    def _apply_caps(self):
        d = self._sel_dev()
        if d is None or d.key not in self.caps:
            return
        caps = self.caps[d.key]
        fss = caps.fs_list()
        if not fss:
            self.status_var.set(tl("The ADC reports no supported combination of parameters - try another driver/interface."))
            return
        want = int(self.cfg["fs"])
        idx = fss.index(want) if want in fss else (fss.index(96000) if 96000 in fss else len(fss) - 1)
        self._set_combo(self.cb_fs, ["%d Hz" % f for f in fss], idx)
        self._fs_changed(save=False)
        self.status_var.set(tl("ADC %s: %s") % (d.name, ", ".join(tl("%g kHz") % (f / 1000.0) for f in fss)))
        self._buttons()

    def _cur_fs(self):
        try:
            return int(self.fs_var.get().split()[0])
        except (ValueError, IndexError):
            return int(self.cfg["fs"])

    def _cur_fmt(self):
        t = self.fmt_var.get()
        for k, v in FORMAT_LABEL.items():
            if v == t:
                return k
        return self.cfg["fmt"]

    def _cur_pair(self):
        i = self.cb_pair.current()
        pairs = getattr(self, "_pairs", None)
        if pairs and 0 <= i < len(pairs):
            return pairs[i]
        return tuple(self.cfg["pair"])

    def _fs_changed(self, save=True):
        d = self._sel_dev()
        fs = self._cur_fs()
        if d is not None and d.key in self.caps:
            fm = self.caps[d.key].formats(fs)
            want = self.cfg["fmt"]
            idx = fm.index(want) if want in fm else (fm.index("24") if "24" in fm else 0)
            self._set_combo(self.cb_fmt, [FORMAT_LABEL[f] for f in fm], idx)
        if save:
            self._param_changed()

    def _param_changed(self):
        self.cfg["fs"] = self._cur_fs()
        self.cfg["fmt"] = self._cur_fmt()
        self.cfg["pair"] = list(self._cur_pair())
        config.save(self.cfg)
        self._buttons()

    def _toggle_fake(self):
        if self.engine.state != "idle":
            self.fake_var.set(self.fake)
            messagebox.showinfo(tl("Simulated ADC"), tl("First stop the recording / preview."), parent=self)
            return
        self.fake = bool(self.fake_var.get())
        self.cfg["fake"] = self.fake
        self.backend = self._make_backend()
        self.engine = Recorder(self.backend)
        self.engine.set_gain(self.cfg["master_db"], self.cfg["trim_l_db"], self.cfg["trim_r_db"])
        self.devices, self.caps = [], {}
        self.cb_dev["values"] = []
        self._track_changed()
        config.save(self.cfg)

    def _browse(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.dir_var.get() if os.path.isdir(self.dir_var.get()) else os.path.expanduser("~"))
        if d:
            self.dir_var.set(d)

    # ============================================================================================ gain
    def _gain_changed(self, key):
        var, lab = self.sl[key]
        v = round(float(var.get()) * 2) / 2.0 if key == "master" else round(float(var.get()) * 10) / 10.0
        lab.configure(text="%+.1f dB" % v)
        self.engine.set_gain(**{key: v})
        self.cfg[{"master": "master_db", "l": "trim_l_db", "r": "trim_r_db"}[key]] = v

    def _gain_reset(self, key):
        self.sl[key][0].set(0.0)
        self._gain_changed(key)

    # ============================================================================================ controls
    def _buttons(self):
        st = self.engine.state
        dev_ok = self._sel_dev() is not None and (self._sel_dev().key in self.caps)
        idle = st == "idle"
        self.btn_rec.lit = (st == "recording")
        self.btn_rec.configure(state="normal" if ((idle and dev_ok) or st in ("monitor", "paused")) else "disabled",
                               text={"paused": tl("●  Resume"), "recording": tl("●  Recording")}.get(st, tl("●  Record")))
        self.btn_pause.state(["!disabled"] if st in ("recording", "paused") else ["disabled"])
        self.btn_pause.configure(text=tl("⏸  Pause") if st != "paused" else tl("▶  Resume"))
        self.btn_stop.state(["!disabled"] if st in ("recording", "paused", "monitor") else ["disabled"])
        self.btn_mon.state(["!disabled"] if ((idle and dev_ok) or st == "monitor") else ["disabled"])
        self.btn_mon.configure(text=tl("Level preview") if st != "monitor" else tl("Stop the preview"))
        self.btn_mark.state(["!disabled"] if (st in ("recording", "paused") and self._sel_track() is not None and self._sel_track().no != DROP_NO) else ["disabled"])
        for w in (self.cb_dev, self.cb_pair, self.cb_fs, self.cb_fmt):
            w.configure(state="readonly" if idle else "disabled")
        self.state_var.set({"idle": tl("ready"), "monitor": tl("level preview (nothing is being written)"), "recording": tl("RECORDING"), "paused": tl("paused")}.get(st, st))

    def _open_stream_args(self):
        d = self._sel_dev()
        if d is None:
            raise BackendError(tl("The ADC is not connected."))
        return d, self._cur_fs(), self._cur_fmt(), self._cur_pair()

    def _toggle_monitor(self):
        if self.engine.state == "monitor":
            self.engine.stop_monitor()
            self.spectrum = None
        elif self.engine.state == "idle":
            try:
                d, fs, fmt, pair = self._open_stream_args()
                self.engine.start_monitor(d, fs, fmt, pair)
            except BackendError as e:
                messagebox.showerror(tl("ADC"), str(e), parent=self)
                return
            self._fft_reset()
        self._buttons()
        self._paint_ready()

    def _new_path(self):
        t = self._sel_track()
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        if t is None:
            name = "Recording_%s" % stamp
        else:
            name = "%s_track%s_%s" % (self._lp().id, "dosadnutie" if t.no == DROP_NO else t.no, stamp)
        ext = ".flac" if self.cont_var.get() == "FLAC" else ".wav"
        return os.path.join(self.dir_var.get() or _default_dir(), name + ext)

    def _record(self):
        st = self.engine.state
        if st == "paused":
            self.engine.resume()
            self._buttons()
            return
        if st not in ("idle", "monitor"):
            return
        t = self._sel_track()
        path = self._new_path() if (self.save_var.get() or t is None) else None
        try:
            if st == "idle":
                d, fs, fmt, pair = self._open_stream_args()
                self.engine.start_recording(path, d, fs, fmt, pair, container=self.cont_var.get().lower())
                self._fft_reset()
            else:
                self.engine.start_recording(path, container=self.cont_var.get().lower())
        except (BackendError, OSError) as e:
            messagebox.showerror(tl("Recording did not start"), str(e), parent=self)
            return
        self.rec_path = path or ""
        self.rec_meta = dict(lp=self._lp().id, track=(t.no if t is not None else None), setup=self.app.setup.geometry_snapshot() if hasattr(self.app.setup, "geometry_snapshot") else {})
        self.cfg["out_dir"] = self.dir_var.get()
        self.cfg["container"] = self.cont_var.get().lower()
        config.save(self.cfg)
        if t is not None:
            self.live = live.LiveAnalyzer(self.engine, self.app.setup, self._lp().id, t.no)
            self.live.start()
            self.lbl_live.configure(text=t.title)
        else:
            self.live = None
            self.lbl_live.configure(text=tl("without live analysis"))
        self._clear_table()
        self.noise = live.NoiseMonitor(self.engine, mains=float(getattr(self.app.setup, "mains_hz", 50.0) or 50.0))
        self.noise.start()
        self.tae = live.tae_curves(self.app.setup)
        self.nb.select(0)
        self.status_var.set(tl("Recording to: %s") % (self.rec_path or tl("(without a file - live analysis only)")))
        self._buttons()
        self._paint_ready()

    def _pause(self):
        if self.engine.state == "recording":
            self.engine.pause()
        elif self.engine.state == "paused":
            self.engine.resume()
        self._buttons()

    def _stop(self):
        st = self.engine.state
        if st == "monitor":
            self._toggle_monitor()
            return
        if st not in ("recording", "paused"):
            return
        self._stop_helpers()
        info = self.engine.stop_recording(meta=self.rec_meta)
        self._buttons()
        self._paint_ready()
        if info is None:
            return
        self._show_recording(info)

    def _stop_helpers(self):
        for h in (self.live, self.noise):
            if h is not None:
                h.stop()
        self.live_final = self.live.get()[0] if self.live is not None else None
        self.noise_final = self.noise.get() if self.noise is not None else None
        self.live = None
        self.noise = None

    def _show_recording(self, info):
        sess = self.engine.last_session
        if not info.get("path"):
            self.status_var.set(tl("Live analysis ended (%s, without a file).") % fmt_time(info["duration"]))
            return
        env = sess.env if sess is not None and sess.container == "wav" else (sess.env if sess is not None else None)
        self.editor.load(info["path"], info, env=env)
        self.nb.select(1)
        self.status_var.set(tl("Recording saved: %s  (%s, %g kHz / %s)") % (info["path"], fmt_time(info["duration"]), info["fs"] / 1000.0, info.get("fmt_label", "")))

    def _new_recording(self):
        self.editor.close()
        self.nb.select(0)

    def _analyze_recording(self, ed):
        t = self._sel_track()
        path = ed.export_for_analysis()
        if not path:
            return
        if hasattr(self.app, "analyze_recording"):
            self.app.analyze_recording(path, self._lp().id, t.no if t is not None else None)
        else:
            messagebox.showinfo(tl("Analysis"), tl("The recording is saved: %s") % path, parent=self)

    # ============================================================================================ obnovovanie
    def _tick(self):
        if self._closing:
            return
        try:
            self._tick_inner()
        except tk.TclError:
            return
        except Exception as e:
            self.status_var.set(tl("Display error: %s") % e)
        self.after(50, self._tick)

    def _tick_inner(self):
        self._n += 1
        n = self._n
        eng = self.engine
        if self._pal_id != id(self.app.pal):
            self._apply_pal()
        for ts, lvl, txt in list(eng.events):
            eng.events.remove((ts, lvl, txt))
            self.status_var.set(txt)
            if lvl == "recording_aborted":
                self._stop_helpers()
                if eng.aborted:
                    self._show_recording(eng.aborted)
                messagebox.showwarning(tl("Recording interrupted"), txt, parent=self)
            elif lvl == "error":
                self._buttons()
                self._paint_ready()
        if eng.state == "idle" and getattr(self, "_last_state", None) not in (None, "idle"):
            self._buttons()
            self._paint_ready()
        self._last_state = eng.state
        snap = eng.snapshot()
        if "meter" in snap:
            self.vu.update_meter(snap["meter"])
        elif n % 10 == 0:
            self.vu.update_meter(dict(rms_db=np.full(2, -99.9), hold_db=np.full(2, -99.9), max_db=np.full(2, -99.9), clips=np.zeros(2), diff_db=0.0, peak_diff_db=0.0))
        if eng.state in ("recording", "paused", "monitor"):
            self.time_var.set(fmt_time(snap["seconds"] if eng.state != "monitor" else snap["monitor_s"]))
            if snap["xruns"] or snap["dropped"]:
                self.status_var.set(tl("Warning: audio stream dropouts %d, dropped blocks %d - the recording may have gaps.") % (snap["xruns"], snap["dropped"]))
        if n % 2 == 0:
            self._draw_waves()
        if n % 2 == 1 and "fft" in self._shown:
            self._draw_fft()
        if n % 8 == 3 and "spec" in self._shown:
            self._draw_spec()
        if n % 6 == 0:
            self._draw_pos()
        if n % 10 == 5:
            self._update_live()
            self._update_noise()

    def _draw_waves(self):
        eng = self.engine
        for key in ("w1", "w2"):
            if key not in self._shown:
                continue
            wv, sp, ysc = self.wv[key]
            span = dict(WAVE_SPANS)[sp.get()]
            self.cfg["wave_view" if key == "w1" else "wave_views2"] = sp.get()
            W = max(100, wv.wh()[0] - 10)
            data = eng.wave_view(span, W, trigger=(span is not None and span <= 0.2)) if eng.state != "idle" else None
            scale = dict(Y_SCALES)[ysc.get()]
            if scale == 0.0:
                scale = 1.0
                if data is not None and len(data["mn"]):
                    scale = max(0.001, float(max(np.abs(data["mn"]).max(), np.abs(data["mx"]).max())) * 1.1)
            wv.yscale = scale
            tnow = eng.time_now()
            if data is None:
                axis = (0.0, 1.0) if span is None else (0.0, span)
            elif data.get("rel"):
                axis = (0.0, span)
            elif span is None:
                axis = (0.0, max(tnow, 1.0))
            else:
                axis = (tnow - span, tnow)
            wv.title = sp.get()
            mk = []
            s = eng.session
            if s is not None and span is None or (s is not None and span and span >= 5):
                if s.noise.drop_time_s is not None:
                    mk.append((s.noise.drop_time_s, tl("needle drop", "short")))
                if s.activity.onset_s() is not None:
                    mk.append((s.activity.onset_s(), tl("start of the signal")))
            wv.draw(data, axis, markers=mk)

    def _draw_spec(self):
        eng = self.engine
        band = dict(SPEC_BANDS)[self.spec_band.get()]
        span = dict(SPEC_SPANS)[self.spec_span.get()]
        self.cfg["spec_band"] = band
        self.spec.dmin, self.spec.dmax = self._f(self.dmin, -120.0), self._f(self.dmax, -20.0)
        if self.spec.dmax <= self.spec.dmin + 5:
            self.spec.dmax = self.spec.dmin + 5
        W = max(100, self.spec.wh()[0] - self.spec.margin_l - 4)
        info = eng.spec_view(band, span, W) if eng.state in ("recording", "paused") else None
        self.spec.draw(info, span, title=dict((v, n) for n, v in SPEC_BANDS)[band])

    @staticmethod
    def _f(var, default):
        try:
            return float(var.get())
        except (tk.TclError, ValueError):
            return default

    def _fft_reset(self):
        eng = self.engine
        if eng.fs:
            n = int(self.fft_n.get())
            self.spectrum = dsp.Spectrum(eng.fs, n)
            self.cfg["fft_n"] = n

    def _draw_fft(self):
        eng = self.engine
        if eng.state == "idle" or eng.ring is None:
            self.fft.draw(None, None, None)
            return
        if self.spectrum is None or self.spectrum.fs != eng.fs:
            self._fft_reset()
        n = self.spectrum.n
        x = eng.spectrum_input(n)
        if x is None or len(x) < 256:
            return
        ch = "sum" if self.fft_ch.get() == "L + R" else "both"
        avg, peak = self.spectrum.update(x, ch)
        self.fft.fmax = dict(FFT_MAX)[self.fft_max.get()]
        self.fft.draw(self.spectrum.f, avg, peak)

    def _draw_pos(self):
        t = self._sel_track()
        lp_id = self._lp().id
        bands = lpradius.TABLES.get(lp_id)
        pos = self.live.position() if self.live is not None else None
        setup = self.app.setup
        if self.tae is None or self.engine.state == "idle":
            self.tae = live.tae_curves(setup)
        self.tae_view.draw(self.tae, pos, bands=bands, cur_track=(t.no if t is not None else None))
        st = live.stylus_xy(setup, pos["r_mm"]) if (pos and pos.get("r_mm") is not None) else None
        self.spin = (self.spin + 6.0) % 360.0 if self.engine.state == "recording" else self.spin
        self.top.draw(bands=bands, cur_track=(t.no if t is not None else None), pos=pos if t is not None else None, stylus=st, spin_deg=self.spin)

    def _clear_table(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        self.last_result_t = None
        self._set_text([])

    def _set_text(self, items):
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        for tag, s in items:
            self.txt.insert("end", s + "\n", tag)
        self.txt.configure(state="disabled")

    def _update_live(self):
        lv = self.live
        if lv is None:
            return
        res, status = lv.get()
        self.lbl_live.configure(text="%s  -  %s" % (lv.track.title, status))
        if res is None or res["t"] == self.last_result_t:
            return
        self.last_result_t = res["t"]
        for i in self.tree.get_children():
            self.tree.delete(i)
        for r in res["rows"]:
            mark = ("▶ " if r["prio"] else "  ") + (r["mark"] + " " if r["mark"] else "")
            tags = []
            if r["prio"] == 2:
                tags.append("prio2")
            elif r["prio"] == 1:
                tags.append("prio1")
            if r["level"]:
                tags.append(r["level"])
            lvl = {"ok": tl("within the norm"), "warn": tl("elevated"), "bad": tl("outside the norm")}.get(r["level"], "")
            self.tree.insert("", "end", text=mark + r["label"], values=("%s %s" % (r["text"], r["unit"]), lvl), tags=tags)
        items = [(lv_, ("✓ " if lv_ == "ok" else "⚠ " if lv_ == "warn" else "✗ " if lv_ == "bad" else "ℹ ") + t) for lv_, t in res["findings"][:8]]
        for lvl, n in res.get("notes", [])[:2]:
            items.append(("dim", "ℹ " + str(n)))
        self._set_text(items)

    def _update_noise(self):
        nm = self.noise
        eng = self.engine
        res = nm.get() if nm is not None else {"chain": None, "groove": None}
        lv = eng.noise_levels() if eng.session is not None else {}
        self.noise_panel.update_panel(res, lv, 50.0)

    # ============================================================================================ closing
    def close(self):
        if self.engine.state in ("recording", "paused"):
            if not messagebox.askyesno(tl("Recording in progress"), tl("Recording is in progress. Stop it, save and close the window?"), parent=self):
                return
            self._stop_helpers()
            self.engine.stop_recording(meta=self.rec_meta)
        self._closing = True
        self._stop_evt.set()
        for h in (self.live, self.noise):
            if h is not None:
                h.stop()
        try:
            self.engine.close()
        except Exception:
            pass
        self.editor.close()
        config.save(self.cfg)
        if getattr(self.app, "_rec_win", None) is self:
            self.app._rec_win = None
        self.destroy()
