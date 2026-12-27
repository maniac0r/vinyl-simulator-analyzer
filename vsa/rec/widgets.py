"""Own widgets of the recording module (Tk Canvas): VU meters, waveform, spectrogram, FFT, the TAE curve, the view from above of the record and the noise panel."""
from ..i18n import tl
import math
import tkinter as tk
from tkinter import ttk
import tkinter.font as tkfont

import numpy as np

from . import dsp

CH_COL = {"L": "#3b8bd6", "R": "#e08a2c"}
CH_COL_DARK = {"L": "#5aa7f0", "R": "#f5a64a"}


def fmt_time(t, frac=False):
    t = max(0.0, float(t))
    h, r = divmod(int(t), 3600)
    m, s = divmod(r, 60)
    base = "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)
    return base + (".%d" % int((t - int(t)) * 10)) if frac else base


def nice_step(span, target=7):
    steps = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600]
    for s in steps:
        if span / s <= target:
            return s
    return steps[-1]


def tick_label(t, step):
    if step < 1:
        return "%.*f s" % (3 if step < 0.01 else 2 if step < 0.1 else 1, t)
    if step >= 60 or t >= 60:
        return fmt_time(t)
    return "%d s" % round(t)


def _col(pal, dark, ch):
    return (CH_COL_DARK if dark else CH_COL)[ch]


class Base(tk.Canvas):
    def __init__(self, master, pal, dark=False, **kw):
        kw.setdefault("highlightthickness", 1)
        super().__init__(master, **kw)
        self.pal, self.dark = pal, dark
        self.font = tkfont.nametofont("TkDefaultFont").copy()
        self.font.configure(size=max(8, self.font.cget("size") - 1))
        self.configure(background=pal["field"], highlightbackground=pal["border"])

    def set_pal(self, pal, dark):
        self.pal, self.dark = pal, dark
        self.configure(background=pal["field"], highlightbackground=pal["border"])

    def wh(self):
        return max(10, self.winfo_width()), max(10, self.winfo_height())


# ------------------------------------------------------------------------------------------------ VU metre
class VUMeter(Base):
    """Two vertical meters (L, R): an RMS bar (≈ 300 ms), the held peak, values in dB and the difference of the channels."""
    DB_LO, DB_HI = -72.0, 0.0
    ZONES = ((-72.0, -18.0, "ok"), (-18.0, -6.0, "warn"), (-6.0, 0.0, "bad"))

    def __init__(self, master, pal, dark=False, **kw):
        kw.setdefault("width", 230)
        kw.setdefault("height", 440)
        super().__init__(master, pal, dark, **kw)
        self.big = tkfont.nametofont("TkDefaultFont").copy()
        self.big.configure(size=self.big.cget("size") + 6, weight="bold")
        self.bind("<Configure>", lambda e: self._build())
        self._last = None
        self._ids = {}
        self._build()

    def _geom(self):
        w, h = self.wh()
        self.top, self.bot = 74, h - 74
        self.bar_w = max(30, min(56, (w - 90) // 3))
        gap = 26
        self.x0 = 34
        self.xs = [self.x0, self.x0 + self.bar_w + gap]

    def y_of(self, v):
        v = min(max(v, self.DB_LO), self.DB_HI)
        return self.bot - (v - self.DB_LO) / (self.DB_HI - self.DB_LO) * (self.bot - self.top)

    def _build(self):
        self.delete("all")
        self._geom()
        p = self.pal
        w, h = self.wh()
        for db in range(int(self.DB_LO), 1, 6):
            y = self.y_of(db)
            self.create_line(self.xs[1] + self.bar_w + 2, y, self.xs[1] + self.bar_w + 7, y, fill=p["dim"])
            self.create_text(self.xs[1] + self.bar_w + 10, y, text=str(db), anchor="w", fill=p["dim"], font=self.font)
            self.create_line(self.x0 - 4, y, self.x0 - 1, y, fill=p["dim"])
        for k, ch in enumerate("LR"):
            x = self.xs[k]
            self.create_rectangle(x, self.top, x + self.bar_w, self.bot, outline=p["border"], fill=p["field"])
            self._ids[("zone", ch)] = [self.create_rectangle(x + 1, self.bot, x + self.bar_w, self.bot, width=0, fill=p[c]) for _, _, c in self.ZONES]
            self._ids[("hold", ch)] = self.create_line(x, self.bot, x + self.bar_w, self.bot, fill=p["fg"], width=3)
            self.create_text(x + self.bar_w / 2, self.bot + 12, text=ch, fill=p["fg"], font=self.big)
            self._ids[("val", ch)] = self.create_text(x + self.bar_w / 2, 16, text="-", fill=p["fg"], font=self.big)
            self._ids[("pk", ch)] = self.create_text(x + self.bar_w / 2, 38, text="", fill=p["dim"], font=self.font)
            self._ids[("mx", ch)] = self.create_text(x + self.bar_w / 2, 54, text="", fill=p["dim"], font=self.font)
        self._ids["diff"] = self.create_text(w / 2, h - 36, text="L − R:  -", fill=p["fg"], font=self.big)
        self._ids["diff2"] = self.create_text(w / 2, h - 14, text="", fill=p["dim"], font=self.font)
        self._ids["clip"] = self.create_text(w - 8, 10, text="", anchor="ne", fill=p["bad"], font=self.font)
        self._last = None

    def update_meter(self, snap, adc_clips=None):
        if snap is None:
            return
        p = self.pal
        for k, ch in enumerate("LR"):
            x = self.xs[k]
            rms = float(snap["rms_db"][k])
            hold = float(snap["hold_db"][k])
            for (lo, hi, c), rid in zip(self.ZONES, self._ids[("zone", ch)]):
                top = min(rms, hi)
                if top > lo:
                    self.coords(rid, x + 1, self.y_of(top), x + self.bar_w, self.y_of(lo))
                else:
                    self.coords(rid, x + 1, self.bot, x + self.bar_w, self.bot)
            yh = self.y_of(hold)
            self.coords(self._ids[("hold", ch)], x, yh, x + self.bar_w, yh)
            self.itemconfigure(self._ids[("hold", ch)], fill=p["bad"] if hold > -1.0 else p["fg"])
            self.itemconfigure(self._ids[("val", ch)], text="%.1f" % max(rms, -99.9))
            self.itemconfigure(self._ids[("pk", ch)], text="pk %.1f" % max(hold, -99.9))
            self.itemconfigure(self._ids[("mx", ch)], text=tl("max %.1f") % max(float(snap["max_db"][k]), -99.9))
        d = snap["diff_db"]
        self.itemconfigure(self._ids["diff"], text="L − R:  %+.2f dB" % d if abs(d) < 99 else "L − R:  -")
        self.itemconfigure(self._ids["diff2"], text=tl("peaks: %+.2f dB") % snap["peak_diff_db"] if abs(snap["peak_diff_db"]) < 99 else "")
        n = int(np.sum(snap["clips"]))
        txt = ""
        if n:
            txt = tl("OVERLOAD ×%d (click = reset)") % n
        self.itemconfigure(self._ids["clip"], text=txt)


# ------------------------------------------------------------------------------------------------ waveform
class WaveView(Base):
    """Waveform of L (top) and R (bottom) as a min/max envelope. Optionally a selection with the mouse (editing), edit marks and zoom with the wheel."""

    def __init__(self, master, pal, dark=False, selectable=False, on_select=None, on_wheel=None, title="", **kw):
        kw.setdefault("height", 150)
        super().__init__(master, pal, dark, **kw)
        self.selectable, self.on_select, self.on_wheel = selectable, on_select, on_wheel
        self.title = title
        self.yscale = 1.0
        self.axis = (0.0, 1.0)
        self.sel = None
        self._drag = None
        self.margin_l, self.margin_b = 6, 18
        if selectable:
            self.bind("<ButtonPress-1>", self._press)
            self.bind("<B1-Motion>", self._move)
            self.bind("<ButtonRelease-1>", self._release)
        if on_wheel:
            self.bind("<MouseWheel>", lambda e: on_wheel(1 if e.delta > 0 else -1, self.t_of(e.x)))
            self.bind("<Button-4>", lambda e: on_wheel(1, self.t_of(e.x)))
            self.bind("<Button-5>", lambda e: on_wheel(-1, self.t_of(e.x)))

    def t_of(self, x):
        w, _ = self.wh()
        a0, a1 = self.axis
        W = w - self.margin_l - 2
        return a0 + (min(max(x - self.margin_l, 0), W) / float(max(W, 1))) * (a1 - a0)

    def x_of(self, t):
        w, _ = self.wh()
        a0, a1 = self.axis
        W = w - self.margin_l - 2
        return self.margin_l + (t - a0) / float(max(a1 - a0, 1e-9)) * W

    def _press(self, e):
        t = self.t_of(e.x)
        if e.state & 0x1 and self.sel:
            a, b = self.sel
            t0 = a if abs(t - a) > abs(t - b) else b
            self._drag = t0
        else:
            self._drag = t
        self.sel = (min(self._drag, t), max(self._drag, t))
        if self.on_select:
            self.on_select(self.sel, False)

    def _move(self, e):
        if self._drag is None:
            return
        t = self.t_of(e.x)
        self.sel = (min(self._drag, t), max(self._drag, t))
        if self.on_select:
            self.on_select(self.sel, False)

    def _release(self, e):
        if self._drag is None:
            return
        t = self.t_of(e.x)
        a, b = min(self._drag, t), max(self._drag, t)
        self._drag = None
        self.sel = (a, b) if (b - a) * (self.wh()[0]) / max(self.axis[1] - self.axis[0], 1e-9) > 3 else None
        if self.on_select:
            self.on_select(self.sel, True)

    def draw(self, data, axis, seams=(), markers=()):
        """data: dict(t0, t1, mn, mx) or None; axis = (a0, a1) displayed time range [s]; seams = times of the joints after editing."""
        self.axis = (float(axis[0]), float(max(axis[1], axis[0] + 1e-6)))
        self.delete("all")
        p = self.pal
        w, h = self.wh()
        top, bot = 4, h - self.margin_b
        lane = (bot - top) / 2.0
        a0, a1 = self.axis
        W = w - self.margin_l - 2
        # time grid
        step = nice_step(a1 - a0, max(3, W // 110))
        t = math.ceil(a0 / step) * step
        while t <= a1 + 1e-9:
            x = self.x_of(t)
            self.create_line(x, top, x, bot, fill=p["border"], dash=(1, 3))
            self.create_text(x + 2, h - 3, text=tick_label(t, step), anchor="sw", fill=p["dim"], font=self.font)
            t += step
        for k, ch in enumerate("LR"):
            yc = top + lane * (k + 0.5)
            amp = lane / 2.0 - 2
            self.create_line(self.margin_l, yc, w - 2, yc, fill=p["border"])
            self.create_text(w - 4, top + lane * k + 2, text=ch, anchor="ne", fill=p["dim"], font=self.font)
            if data is not None and len(data["mn"]):
                mn, mx = data["mn"][:, k], data["mx"][:, k]
                n = len(mn)
                if n == 1:
                    xs = np.array([self.x_of(0.5 * (data["t0"] + data["t1"]))])
                else:
                    xs = self.x_of(data["t0"] + (np.arange(n) + 0.5) / n * (data["t1"] - data["t0"]))
                ysu = yc - np.clip(mx / self.yscale, -1, 1) * amp
                ysl = yc - np.clip(mn / self.yscale, -1, 1) * amp
                col = _col(p, self.dark, ch)
                if n >= 2:
                    pts = np.empty(4 * n)
                    pts[0:2 * n:2] = xs
                    pts[1:2 * n:2] = ysu
                    pts[2 * n::2] = xs[::-1]
                    pts[2 * n + 1::2] = ysl[::-1]
                    self.create_polygon(*pts.tolist(), fill=col, outline=col)
                else:
                    self.create_line(xs[0], ysu[0], xs[0], ysl[0], fill=col)
                if np.max(np.abs(np.concatenate([mn, mx]))) >= 0.999:
                    self.create_text(w // 2, top + lane * k + 8, text=tl("OVERLOAD"), fill=p["bad"], font=self.font)
        self.create_text(self.margin_l + 4, top + 1, text=self.title, anchor="nw", fill=p["dim"], font=self.font)
        for ts in seams:
            x = self.x_of(ts)
            self.create_line(x, top, x, bot, fill=p["warn"], width=2, dash=(4, 3))
        for mi, (ts, txt) in enumerate(markers):
            if a0 <= ts <= a1:
                x = self.x_of(ts)
                self.create_line(x, top, x, bot, fill=p["info"], dash=(2, 2))
                self.create_text(x + 3, top + 12 + 13 * (mi % 2), text=txt, anchor="w", fill=p["info"], font=self.font)
        if self.sel:
            xa, xb = self.x_of(self.sel[0]), self.x_of(self.sel[1])
            self.create_rectangle(xa, top, xb, bot, fill=p["sel_bg"], stipple="gray50", outline=p["info"])
            self.create_text((xa + xb) / 2, bot - 4, text=fmt_time(self.sel[1] - self.sel[0], True), fill=p["fg"], font=self.font, anchor="s")


# ------------------------------------------------------------------------------------------------ spektrogram
def make_lut():
    stops = [(0.0, (0, 0, 8)), (0.15, (28, 12, 78)), (0.35, (110, 24, 120)), (0.55, (196, 52, 84)), (0.75, (240, 128, 28)), (0.9, (255, 214, 90)), (1.0, (255, 255, 235))]
    xs = np.array([s[0] for s in stops])
    lut = np.zeros((256, 3), dtype=np.uint8)
    t = np.linspace(0, 1, 256)
    for c in range(3):
        lut[:, c] = np.interp(t, xs, [s[1][c] for s in stops]).astype(np.uint8)
    return lut


LUT = make_lut()


class SpecView(Base):
    """Spectrogram of one band as an image (PhotoImage from numpy). A logarithmic frequency axis for the band 20 Hz-20 kHz."""

    def __init__(self, master, pal, dark=False, **kw):
        kw.setdefault("height", 200)
        super().__init__(master, pal, dark, **kw)
        self.dmin, self.dmax = -120.0, -20.0
        self._img = None
        self.margin_l, self.margin_b = 46, 16

    def _row_ticks(self, band, info):
        edges = info["edges"]
        rows = len(info["freqs"])
        out = []
        if band == "main":
            for f in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
                if edges[0] <= f <= edges[-1]:
                    r = math.log(f / edges[0]) / math.log(edges[-1] / edges[0]) * rows
                    out.append((r, ("%g k" % (f / 1000.0)) if f >= 1000 else "%d" % f))
        else:
            lo, hi = edges[0], edges[-1]
            step = 20 if band == "low" else 5000
            f = math.ceil(lo / step) * step
            while f <= hi + 1e-9:
                r = (f - lo) / (hi - lo) * rows
                out.append((r, ("%g k" % (f / 1000.0)) if f >= 1000 else "%d" % f))
                f += step
        return out

    def draw(self, info, span, title=""):
        """info = Recorder.spec_view(...) or None; span = displayed seconds (None = the whole recording)."""
        self.delete("all")
        p = self.pal
        w, h = self.wh()
        ml, mb = self.margin_l, self.margin_b
        W, H = max(10, w - ml - 2), max(10, h - mb - 2)
        if info is None or not info.get("available", True):
            msg = tl("The spectrogram appears after the recording starts.") if info is None else info.get("reason", "")
            self.create_text(w / 2, h / 2, text=msg, fill=p["dim"], font=self.font, width=w - 20)
            return
        img = info["img"]
        k = img.shape[0]
        t0, t1 = info["t0"], info["t1"]
        a1 = t1
        a0 = t1 - span if span is not None else t0
        if span is None:
            a0 = t0
        if k > 0:
            tbl = np.clip((dsp.from_u8(np.arange(256)) - self.dmin) / (self.dmax - self.dmin) * 255.0, 0, 255).astype(np.uint8)
            rows = img.shape[1]
            xs_t = a0 + (np.arange(W) + 0.5) / W * (a1 - a0)
            ci = np.floor((xs_t - t0) / max(t1 - t0, 1e-9) * k).astype(int)
            valid = (ci >= 0) & (ci < k)
            ci = np.clip(ci, 0, k - 1)
            yi = np.clip(((H - 1 - np.arange(H)) * rows / H).astype(int), 0, rows - 1)
            idx = tbl[img[ci][:, yi].T]
            rgb = LUT[idx]
            rgb[:, ~valid, :] = np.array([self._bg()], dtype=np.uint8)
            ppm = b"P6 %d %d 255\n" % (W, H) + rgb.tobytes()
            self._img = tk.PhotoImage(data=ppm, format=tl("PPM"))
            self.create_image(ml, 1, image=self._img, anchor="nw")
        self.create_rectangle(ml, 1, ml + W, 1 + H, outline=p["border"])
        for r, lab in self._row_ticks(info["band"], info):
            y = 1 + H - r / len(info["freqs"]) * H
            self.create_line(ml - 3, y, ml, y, fill=p["dim"])
            self.create_text(ml - 5, y, text=lab, anchor="e", fill=p["dim"], font=self.font)
        step = nice_step(a1 - a0, max(3, W // 110))
        t = math.ceil(a0 / step) * step
        while t <= a1 + 1e-9:
            x = ml + (t - a0) / max(a1 - a0, 1e-9) * W
            self.create_line(x, 1 + H, x, 1 + H + 3, fill=p["dim"])
            self.create_text(x, h - 1, text=tick_label(t, step), anchor="s", fill=p["dim"], font=self.font)
            t += step
        self.create_text(ml + 6, 5, text=(title or info["label"]), anchor="nw", fill="#ffffff", font=self.font)

    def _bg(self):
        h = self.pal["field"].lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ------------------------------------------------------------------------------------------------ FFT
class SpectrumView(Base):
    def __init__(self, master, pal, dark=False, **kw):
        kw.setdefault("height", 200)
        super().__init__(master, pal, dark, **kw)
        self.ymin, self.ymax = -140.0, 0.0
        self.fmin, self.fmax = 20.0, 48000.0
        self.margin_l, self.margin_b = 40, 16

    def draw(self, f, avg, peak, labels=("L", "R")):
        self.delete("all")
        p = self.pal
        w, h = self.wh()
        ml, mb = self.margin_l, self.margin_b
        W, H = max(10, w - ml - 4), max(10, h - mb - 4)
        fmax = min(self.fmax, f[-1] if f is not None and len(f) else self.fmax)
        lf0, lf1 = math.log10(self.fmin), math.log10(fmax)

        def X(fr):
            return ml + (math.log10(fr) - lf0) / (lf1 - lf0) * W

        def Y(db):
            return 2 + (1 - (min(max(db, self.ymin), self.ymax) - self.ymin) / (self.ymax - self.ymin)) * H
        for db in range(int(self.ymin), int(self.ymax) + 1, 20):
            y = Y(db)
            self.create_line(ml, y, ml + W, y, fill=p["border"], dash=(1, 3))
            self.create_text(ml - 4, y, text=str(db), anchor="e", fill=p["dim"], font=self.font)
        for dec in range(int(math.floor(lf0)), int(math.ceil(lf1)) + 1):
            for m in (1, 2, 5):
                fr = m * 10 ** dec
                if self.fmin <= fr <= fmax:
                    x = X(fr)
                    self.create_line(x, 2, x, 2 + H, fill=p["border"], dash=(1, 3))
                    self.create_text(x, h - 1, text=("%g k" % (fr / 1000.0)) if fr >= 1000 else "%d" % fr, anchor="s", fill=p["dim"], font=self.font)
        self.create_rectangle(ml, 2, ml + W, 2 + H, outline=p["border"])
        if f is None or avg is None:
            self.create_text(w / 2, h / 2, text=tl("Live spectrum - start the level preview or the recording."), fill=p["dim"], font=self.font)
            return
        npix = int(min(W, 900))
        for arr, dash, wd in ((peak, (2, 2), 1), (avg, None, 1)):
            if arr is None:
                continue
            fc, y = dsp.log_reduce(f, arr, self.fmin, fmax, npix)
            for c in range(arr.shape[1]):
                col = _col(p, self.dark, "LR"[c]) if arr.shape[1] == 2 else p["fg"]
                pts = []
                for xx, yy in zip(fc, y[:, c]):
                    pts += [X(xx), Y(yy)]
                if len(pts) >= 4:
                    self.create_line(*pts, fill=col, width=wd, dash=dash) if dash else self.create_line(*pts, fill=col, width=wd)
        pk = None
        if avg.shape[1] >= 1:
            j = int(np.argmax(avg[3:, :].max(axis=1))) + 3
            pk = (f[j], float(avg[j].max()))
        if pk and pk[1] > self.ymin + 20:
            self.create_text(ml + W - 4, 6, text=tl("peak %.1f Hz, %.1f dBFS") % pk, anchor="ne", fill=p["fg"], font=self.font)


# ------------------------------------------------------------------------------------------------ the TAE curve
class TaeView(Base):
    """Curve of the tangential error of the setup (current + starting) with the marked position of the stylus and the band of the track."""

    def __init__(self, master, pal, dark=False, **kw):
        kw.setdefault("height", 190)
        super().__init__(master, pal, dark, **kw)
        self.margin_l, self.margin_b = 40, 18

    def draw(self, curves, pos=None, span=None, bands=None, cur_track=None):
        from .. import geometry
        self.delete("all")
        p = self.pal
        w, h = self.wh()
        ml, mb = self.margin_l, self.margin_b
        W, H = max(10, w - ml - 8), max(10, h - mb - 18)
        r0, r1 = geometry.R_IN_MM, geometry.R_OUT_MM
        if curves is None:
            self.create_text(w / 2, h / 2, width=w - 24, fill=p["dim"], font=self.font, justify="center",
                             text=tl("The tangential error curve appears when you enter the effective arm length in the turntable Setup."))
            return
        ymax = max(2.0, math.ceil(float(np.max(np.abs(np.concatenate([curves["cur"], curves["ref"]])))) * 1.15))
        top = 16

        def X(r):
            return ml + (r - r0) / (r1 - r0) * W

        def Y(d):
            return top + (1 - (d + ymax) / (2 * ymax)) * H
        if bands:
            for no, (lo, hi) in bands.items():
                on = cur_track is not None and no == cur_track
                self.create_rectangle(X(max(lo, r0)), top, X(min(hi, r1)), top + H, fill=(p["sel_bg"] if on else p["win"]), outline="", stipple="" if on else "gray25")
        self.create_rectangle(ml, top, ml + W, top + H, outline=p["border"])
        step = 1 if ymax <= 4 else 2
        for d in range(-int(ymax), int(ymax) + 1, step):
            y = Y(d)
            self.create_line(ml, y, ml + W, y, fill=p["border"] if d else p["dim"], dash=() if d == 0 else (1, 3))
            self.create_text(ml - 4, y, text="%+d°" % d if d else "0°", anchor="e", fill=p["dim"], font=self.font)
        for r in range(70, 150, 10):
            if r0 <= r <= r1:
                self.create_text(X(r), h - 2, text="%d" % r, anchor="s", fill=p["dim"], font=self.font)
        self.create_text(ml + W, h - 2 - 11, text=tl("radius [mm]"), anchor="se", fill=p["dim"], font=self.font)
        for key, col, dash in (("ref", p["dim"], (4, 3)), ("cur", p["info"], None)):
            pts = []
            for r, d in zip(curves["r"], curves[key]):
                pts += [X(r), Y(d)]
            if dash:
                self.create_line(*pts, fill=col, width=1, dash=dash)
            else:
                self.create_line(*pts, fill=col, width=2)
        for nr in curves["nulls"]:
            if r0 <= nr <= r1:
                self.create_oval(X(nr) - 3, Y(0) - 3, X(nr) + 3, Y(0) + 3, outline=p["ok"], width=2)
        self.create_text(ml + 4, 2, text=tl("δ: solid = setup, dashed = starting point"), anchor="nw", fill=p["dim"], font=self.font)
        if pos and pos.get("r_mm") is not None and r0 <= pos["r_mm"] <= r1:
            x = X(pos["r_mm"])
            self.create_line(x, top, x, top + H, fill=p["bad"], width=2)
            if pos.get("tae") is not None:
                y = Y(pos["tae"])
                self.create_oval(x - 5, y - 5, x + 5, y + 5, fill=p["bad"], outline=p["fg"])
                self.create_text(min(x + 8, ml + W - 4), max(y - 10, top + 8), text="r = %.1f mm, δ = %+.2f°" % (pos["r_mm"], pos["tae"]), anchor="w" if x < ml + W - 130 else "e",
                                 fill=p["fg"], font=self.font)


# ------------------------------------------------------------------------------------------------ view from above
class TopView(Base):
    def __init__(self, master, pal, dark=False, **kw):
        kw.setdefault("height", 230)
        kw.setdefault("width", 230)
        super().__init__(master, pal, dark, **kw)

    def draw(self, bands=None, cur_track=None, pos=None, stylus=None, spin_deg=0.0):
        from .. import geometry
        self.delete("all")
        p = self.pal
        w, h = self.wh()
        R = geometry.R_OUT_MM
        x_lo, x_hi = -R, R
        if stylus is not None:
            x_hi = max(R, stylus["pivot"][0] + 12.0)
        sc = min((w - 8) / (x_hi - x_lo), (h - 8) / (2.0 * R))
        cx, cy = w / 2.0 - 0.5 * (x_hi + x_lo) * sc, h / 2.0
        self.create_oval(cx - R * sc, cy - R * sc, cx + R * sc, cy + R * sc, fill="#2a2a2e" if self.dark else "#3a3a3f", outline=p["border"])
        if bands:
            for no, (lo, hi) in bands.items():
                on = cur_track is not None and no == cur_track
                rm = 0.5 * (lo + hi)
                self.create_oval(cx - rm * sc, cy - rm * sc, cx + rm * sc, cy + rm * sc, outline="#ffd45a" if on else "#6a6a72", width=max(1, (hi - lo) * sc) if on else max(1, (hi - lo) * sc * 0.6))
        rl = geometry.R_IN_MM * 0.98
        self.create_oval(cx - rl * sc, cy - rl * sc, cx + rl * sc, cy + rl * sc, fill="#caa86a", outline="#8a7040")
        a = math.radians(spin_deg)
        self.create_line(cx, cy, cx + math.cos(a) * rl * sc, cy - math.sin(a) * rl * sc, fill="#7a5a28", width=2)
        self.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill="#222")
        if stylus is not None:
            px, py = cx + stylus["pivot"][0] * sc, cy + stylus["pivot"][1] * sc
            sx, sy = cx + stylus["x"] * sc, cy + stylus["y"] * sc
            self.create_line(px, py, sx, sy, fill=p["fg"], width=3)
            self.create_oval(px - 5, py - 5, px + 5, py + 5, fill=p["dim"], outline=p["fg"])
        elif pos and pos.get("r_mm") is not None:
            sx, sy = cx, cy - pos["r_mm"] * sc
        if pos and pos.get("r_mm") is not None:
            if stylus is None:
                sx, sy = cx, cy - pos["r_mm"] * sc
            self.create_oval(sx - 5, sy - 5, sx + 5, sy + 5, fill=p["bad"], outline="#ffffff", width=2)
            self.create_text(w - 4, h - 4, text="r = %.1f mm" % pos["r_mm"], anchor="se", fill=p["fg"], font=self.font)
        else:
            self.create_text(w - 4, h - 4, text=tl("stylus position: waiting for a track") if pos else tl("stylus position: select a track"), anchor="se", fill=p["dim"], font=self.font)


# ------------------------------------------------------------------------------------------------ noise

class BigButton(tk.Label):
    """A large coloured button (Record). tk.Button on macOS (Aqua) ignores the background colour, and white text would be unreadable on a grey button,
    so this is a label with its own behaviour: configure(state="normal"/"disabled", text=…), cget("state"), a click with the left button."""

    def __init__(self, master, text, command, font=None, bg="#c0392b", fg="#ffffff", hover="#e74c3c", dis_bg="#9a9a9a", dis_fg="#e6e6e6", width=12):
        super().__init__(master, text=text, font=font, bg=bg, fg=fg, relief="raised", bd=3, padx=12, pady=8, width=width, cursor="hand2")
        self._cmd, self._st = command, "normal"
        self._c = dict(bg=bg, fg=fg, hover=hover, dis_bg=dis_bg, dis_fg=dis_fg)
        self._down = False
        self.lit = False                      # True: in the disabled state it stays dark red (recording is in progress)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda e: self._paint(hover=True))
        self.bind("<Leave>", lambda e: (setattr(self, "_down", False), self._paint()))

    def _paint(self, hover=False):
        c = self._c
        if self._st == "disabled":
            tk.Label.configure(self, bg="#8e2a20" if self.lit else c["dis_bg"], fg="#ffffff" if self.lit else c["dis_fg"], relief="flat", cursor="")
        else:
            tk.Label.configure(self, bg=c["hover"] if hover else c["bg"], fg=c["fg"], relief="sunken" if self._down else "raised", cursor="hand2")

    def _press(self, _e):
        if self._st == "normal":
            self._down = True
            self._paint(hover=True)

    def _release(self, e):
        was = self._down
        self._down = False
        self._paint(hover=True)
        if was and self._st == "normal" and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self._cmd()

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = dict(cnf, **kw)
        st = kw.pop("state", None)
        if st is not None:
            self._st = "disabled" if str(st) == "disabled" else "normal"
        if kw:
            tk.Label.configure(self, **kw)
        self._paint()

    config = configure

    def cget(self, key):
        return self._st if key == "state" else tk.Label.cget(self, key)

    __getitem__ = cget


class NoisePanel(ttk.Frame):
    HEAD = ("", "L", "R")

    def __init__(self, master):
        super().__init__(master)
        self.vars = {}
        rows = [("chain", tl("Chain (stylus up)")), ("groove", tl("Groove (quietest)")), ("now", tl("Now (2 s)"))]
        ttk.Label(self, text=tl("Level (dBFS)"), style="Dim.TLabel").grid(row=0, column=1, columnspan=2)
        ttk.Label(self, text=tl("A-weighted, without hum"), style="Dim.TLabel").grid(row=0, column=3, columnspan=2)
        ttk.Label(self, text=tl("hum [dBFS]"), style="Dim.TLabel").grid(row=0, column=5)
        for i, h in enumerate(("L", "R", "L", "R")):
            ttk.Label(self, text=h, style="Dim.TLabel").grid(row=1, column=1 + i)
        for r, (k, txt) in enumerate(rows):
            ttk.Label(self, text=txt).grid(row=2 + r, column=0, sticky="w", padx=(0, 8))
            for c in range(5):
                v = tk.StringVar(value="-")
                self.vars[(k, c)] = v
                ttk.Label(self, textvariable=v, width=7 if c < 4 else 12, anchor="e").grid(row=2 + r, column=1 + c, sticky="e")
        self.note = tk.StringVar(value="")
        ttk.Label(self, textvariable=self.note, style="Dim.TLabel", wraplength=520, justify="left").grid(row=5, column=0, columnspan=6, sticky="w", pady=(4, 0))

    @staticmethod
    def _f(v):
        return "-" if v is None else "%.1f" % v

    def update_panel(self, res, lv, mains):
        chain, groove = res.get("chain"), res.get("groove")
        for k, d in (("chain", chain), ("groove", groove)):
            if d is None:
                for c in range(5):
                    self.vars[(k, c)].set("-")
                continue
            self.vars[(k, 0)].set(self._f(d["tot_db"][0]))
            self.vars[(k, 1)].set(self._f(d["tot_db"][1]))
            self.vars[(k, 2)].set(self._f(d["resa_db"][0]))
            self.vars[(k, 3)].set(self._f(d["resa_db"][1]))
            self.vars[(k, 4)].set("-" if d["hum_db"] is None else "%.0f Hz %.0f" % (d["hum_f"], max(d["hum_db"])))
        now = lv.get("now_db")
        if now:
            self.vars[("now", 0)].set(self._f(now[0]))
            self.vars[("now", 1)].set(self._f(now[1]))
        msg = []
        if lv.get("no_pre"):
            msg.append(tl("The recording started with the stylus in the groove - the chain noise cannot be measured (start recording with the stylus in the air)."))
        elif lv.get("drop_s") is None:
            msg.append(tl("Waiting for the needle drop - until then the chain noise (ADC + preamp + cartridge) is measured."))
        if chain is not None and groove is not None:
            msg.append(tl("The groove is noisier than the chain by %.1f dB (L) / %.1f dB (R).") % (groove["tot_db"][0] - chain["tot_db"][0], groove["tot_db"][1] - chain["tot_db"][1]))
        self.note.set(" ".join(msg))
