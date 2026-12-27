"""Assembly of the report (A4, several pages) as a list of matplotlib Figure objects + saving to PDF."""
from .i18n import tl, tl_side, fill_text, wrap_text, setup_fonts, fit_lines, fill_in, fit_size
import os
import textwrap
import numpy as np
import matplotlib
matplotlib.rcParams['pdf.fonttype'] = 42     # TrueType in the PDF (it also embeds the symbols ✓ ✗ ⚠ correctly)
setup_fonts()                                 # font according to the language (for Chinese and Japanese with the bundled CJK font)
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from scipy import signal

from . import __version__, APP_NAME, edits as edits_mod
from .catalog import get_lp
from .dsp import decimate_to, db
from .analyzers.common import num, style_ax, logfreq_axis, COL_L, COL_R, COL_K

PAGE_W, PAGE_H = 8.27, 11.69
MARGIN_X = 0.6
TOP = 11.1
BOTTOM = 0.8
LEVEL_STYLE = {"ok": ("\u2713", "#2a9d57"), "warn": ("\u26a0", "#d98200"), "bad": ("\u2717", "#d1342f"), "info": ("\u2139", "#1f6fbf")}


class Flow:
    """A simple text layout with automatic wrapping of lines and pages."""

    def __init__(self, res=None, running=None):
        self.res = res
        self.running = running or ("%s - %s" % (res.track.title, os.path.basename(res.audio.path)))
        self.figs = []
        self.new_page()

    def new_page(self):
        fig = Figure(figsize=(PAGE_W, PAGE_H), dpi=100)
        FigureCanvasAgg(fig)
        self.figs.append(fig)
        self.fig = fig
        self.y = TOP
        if len(self.figs) > 1:
            self.fig.text(MARGIN_X / PAGE_W, (PAGE_H - 0.45) / PAGE_H, self.running, fontsize=8, color="#666666", va="top")
            self.y = TOP - 0.2

    def _need(self, h):
        if self.y - h < BOTTOM:
            self.new_page()

    def text(self, x, y, s, **kw):
        self.fig.text(x / PAGE_W, y / PAGE_H, s, **kw)

    def title(self, s, size=17):
        lines = fit_lines(s, PAGE_W - 2 * MARGIN_X, size, True)
        self._need(0.5 + (len(lines) - 1) * size * 1.25 / 72)
        for i, ln in enumerate(lines):
            self.text(MARGIN_X, self.y - i * size * 1.25 / 72, ln, fontsize=size, fontweight="bold", va="top")
        self.y -= size * 1.5 / 72 + (len(lines) - 1) * size * 1.25 / 72

    def heading(self, s):
        lines = fit_lines(s, PAGE_W - 2 * MARGIN_X, 11.5, True)
        extra = (len(lines) - 1) * 11.5 * 1.25 / 72
        self._need(0.6 + extra)
        self.y -= 0.12
        for i, ln in enumerate(lines):
            self.text(MARGIN_X, self.y - i * 11.5 * 1.25 / 72, ln, fontsize=11.5, fontweight="bold", va="top", color="#1a3d6d")
        self.y -= 0.24 + extra
        self.fig.add_artist(__import__("matplotlib.lines", fromlist=["Line2D"]).Line2D(
            [MARGIN_X / PAGE_W, (PAGE_W - MARGIN_X) / PAGE_W], [(self.y + 0.03) / PAGE_H] * 2, color="#1a3d6d", lw=0.6))
        self.y -= 0.06

    @staticmethod
    def wrap(s, width_in, size, bold=False):
        return fit_lines(s, width_in, size, bold)

    def para(self, s, size=9, indent=0.0, color="black", bullet=None, width=None, gap=0.04, bold=False):
        w = (width or (PAGE_W - 2 * MARGIN_X)) - indent
        lines = self.wrap(s, w - (0.22 if bullet else 0), size, bold)
        lh = size * 1.32 / 72
        self._need(lh * min(len(lines), 3) + gap)
        for i, ln in enumerate(lines):
            self._need(lh)
            x = MARGIN_X + indent
            if bullet and i == 0:
                self.text(x, self.y, bullet[0], fontsize=size, va="top", color=bullet[1], fontweight="bold")
            self.text(x + (0.22 if bullet else 0.0), self.y, ln, fontsize=size, va="top", color=color, fontweight="bold" if bold else "normal")
            self.y -= lh
        self.y -= gap

    def plot(self, height, draw, left=0.08, right=0.96):
        """Inserts a graph (matplotlib axes) of the height `height` inches at the current place of the page."""
        self._need(height + 0.3)
        ax = self.fig.add_axes([left, (self.y - height) / PAGE_H, right - left, height / PAGE_H])
        draw(ax)
        self.y -= height + 0.25
        return ax

    def row(self, name, value, note="", size=8.6):
        c1, c2 = 3.05, PAGE_W - 2 * MARGIN_X - 3.2
        l1 = self.wrap(name, c1, size)
        l2 = self.wrap(value, c2, size, True)
        ln = self.wrap(note, c2, size - 1.3) if note else []
        lh = size * 1.3 / 72
        h = max(len(l1) * lh, len(l2) * lh + len(ln) * (size - 1.3) * 1.3 / 72) + 0.05
        self._need(h)
        y0 = self.y
        for i, s in enumerate(l1):
            self.text(MARGIN_X, y0 - i * lh, s, fontsize=size, va="top")
        for i, s in enumerate(l2):
            self.text(MARGIN_X + 3.2, y0 - i * lh, s, fontsize=size, va="top", fontweight="bold")
        y1 = y0 - len(l2) * lh
        for i, s in enumerate(ln):
            self.text(MARGIN_X + 3.2, y1 - i * (size - 1.3) * 1.3 / 72, s, fontsize=size - 1.3, va="top", color="#777777")
        self.y -= h

    def table(self, cols, rows, size=8.2, header_bg="#e4ebf5", zebra="#f8f9fb"):
        """A table with a repeated header on every page.

        cols = [(heading, width in inches, alignment "l"|"r"|"c")]. a row = a list of cells or dict(group=text, sub=text) (a grouping row,
        it stays with its first rows). A cell = text or dict(t=text, color=, bg=, bold=). The sum of the widths should be at most the width of the page without margins."""
        from matplotlib.patches import Rectangle
        from matplotlib.lines import Line2D
        lh = size * 1.3 / 72
        pad = 0.035
        x0 = MARGIN_X
        xs = [x0]
        for _t, w, _a in cols:
            xs.append(xs[-1] + w)
        total = xs[-1] - x0

        def rect(x, y_top, w, h, color):
            self.fig.add_artist(Rectangle((x / PAGE_W, (y_top - h) / PAGE_H), w / PAGE_W, h / PAGE_H, transform=self.fig.transFigure,
                                          facecolor=color, edgecolor="none", zorder=0))

        def line(y, color="#d5d9e0", lw=0.4):
            self.fig.add_artist(Line2D([x0 / PAGE_W, (x0 + total) / PAGE_W], [y / PAGE_H] * 2, color=color, lw=lw))

        def put(i, txt, y_top, color="black", bold=False, sz=None):
            _t, w, al = cols[i]
            if al == "r":
                self.text(xs[i + 1] - 0.06, y_top, txt, fontsize=sz or size, va="top", ha="right", color=color, fontweight="bold" if bold else "normal")
            elif al == "c":
                self.text(0.5 * (xs[i] + xs[i + 1]), y_top, txt, fontsize=sz or size, va="top", ha="center", color=color, fontweight="bold" if bold else "normal")
            else:
                self.text(xs[i] + 0.06, y_top, txt, fontsize=sz or size, va="top", ha="left", color=color, fontweight="bold" if bold else "normal")

        def hsize(t, w_):
            """Font of the column header: the longest word must fit into the column (otherwise it is reduced)."""
            words = str(t).split() or [""]
            return min(fit_size(wd, w_ - 0.12, size, True, smallest=5.8) for wd in words)

        def head():
            hs = [hsize(t, w_) for t, w_, _a in cols]
            hw = [self.wrap(t, w_ - 0.12, hs[i], True) for i, (t, w_, _a) in enumerate(cols)]
            h = max(len(x) for x in hw) * lh + 2 * pad
            rect(x0, self.y, total, h, header_bg)
            for i, ls in enumerate(hw):
                for j, t in enumerate(ls):
                    put(i, t, self.y - pad - j * lh, bold=True, sz=hs[i])
            self.y -= h

        def need(h):
            fig = self.fig
            self._need(h)
            if self.fig is not fig:
                head()

        need(3 * (lh + 2 * pad) + (max(len(self.wrap(t, w_ - 0.12, hsize(t, w_), True)) for t, w_, _a in cols) - 1) * lh)
        head()
        for ri, row in enumerate(rows):
            if isinstance(row, dict):
                lines = self.wrap(row.get("group", ""), total - 0.2, size + 0.6, True)
                sub = self.wrap(row.get("sub", ""), total - 0.2, size - 0.8) if row.get("sub") else []
                h = len(lines) * (size + 0.6) * 1.3 / 72 + len(sub) * (size - 0.8) * 1.3 / 72 + 2 * pad + 0.04
                need(h + 2 * (lh + 2 * pad))
                self.y -= 0.04
                rect(x0, self.y, total, h - 0.04, "#eef1f6")
                yy = self.y - pad
                for t in lines:
                    self.text(x0 + 0.06, yy, t, fontsize=size + 0.6, va="top", fontweight="bold", color="#1a3d6d")
                    yy -= (size + 0.6) * 1.3 / 72
                for t in sub:
                    self.text(x0 + 0.06, yy, t, fontsize=size - 0.8, va="top", color="#666666")
                    yy -= (size - 0.8) * 1.3 / 72
                self.y -= h - 0.04
                continue
            cells = [c if isinstance(c, dict) else dict(t=str(c)) for c in row]
            wrapped = [self.wrap(c.get("t", ""), cols[i][1] - 0.12, size, bool(c.get("bold"))) for i, c in enumerate(cells)]
            h = max(len(w_) for w_ in wrapped) * lh + 2 * pad
            need(h)
            for i, c in enumerate(cells):
                if c.get("bg"):
                    rect(xs[i], self.y, xs[i + 1] - xs[i], h, c["bg"])
            for i, (c, w_) in enumerate(zip(cells, wrapped)):
                for j, t in enumerate(w_):
                    put(i, t, self.y - pad - j * lh, color=c.get("color", "black"), bold=bool(c.get("bold")))
            self.y -= h
            line(self.y)
        self.y -= 0.08


def _mmss(sec):
    sec = max(0.0, float(sec))
    return "%d:%04.1f" % (int(sec // 60), sec % 60)


def _header(flow, res, setup):
    tr = res.track
    lp = get_lp(tr.lp)
    a = res.audio
    flow.title(tl("%s - analysis report") % APP_NAME)
    flow.para(tr.title, size=12, bold=True, gap=0.1)
    flow.row(tl("Audio file"), os.path.basename(a.path), a.path)
    flow.row(tl("Program version"), "%s %s" % (APP_NAME, __version__))
    flow.row(tl("Date and time of the analysis"), res.created)
    flow.row(tl("Test LP"), lp.name)
    flow.row(tl("Track"), tr.title, (tl("side %s") % tr.side) if tr.side else "")
    if a.stretch != 1.0:
        flow.row(tl("Format"), tl("%d Hz, %d bit %s, %d channels, %s s") % (round(a.fs_file), a.bits, a.fmt, a.channels, num(a.duration / a.stretch, 1)),
                 tl("after stretching ×%s (45 rpm → 33⅓): %s Hz, %s s") % (num(a.stretch, 2), num(a.fs, 0), num(a.duration, 1)))
    else:
        flow.row(tl("Format"), tl("%d Hz, %d bit %s, %d channels, %s s") % (a.fs, a.bits, a.fmt, a.channels, num(a.duration, 1)))
    if res.side_label or res.offset_s > 0:
        flow.row(tl("Section in the original file"), "%s - %s%s" % (_mmss(res.offset_s), _mmss(res.offset_s + a.duration), (" (" + tl_side(res.side_label) + ")") if res.side_label else ""),
                 res.detect_note or tl("track found automatically in the recording of the whole side"))
    flow.row(tl("Analysed section"), "%s s - %s s" % (num(res.window[0], 1), num(res.window[1], 1)),
             tl("the part of the recording with signal (edges without signal and transients are not analysed)"))
    if res.partner_path:
        flow.row(tl("Supplementary file"), os.path.basename(res.partner_path), res.partner_path)
    if res.user_note:
        flow.row(tl("Measurement note"), res.user_note)
    s = setup
    parts = []
    if s.arm_name or s.arm_eff_length_mm:
        parts.append((tl("arm %s") % s.arm_name).strip() + ((tl(" (eff. length %s mm)") % num(s.arm_eff_length_mm, 1)) if s.arm_eff_length_mm else ""))
    parts.append((tl("cartridge %s %s") % (s.cart_name, s.cart_type)).replace("  ", " ").strip())
    parts.append(tl("%s rpm%s") % (num(s.rpm, 2), tl(" (evaluated as at 33⅓)") if s.stretch != 1.0 else ""))
    if s.vtf_set_g:
        parts.append(tl("VTF %s g") % num(s.vtf_set_g, 2))
    if s.load_r_kohm or s.load_c_pf:
        parts.append(tl("load %s kΩ / %s pF") % (num(s.load_r_kohm, 0), num(s.load_c_pf, 0)))
    parts.append(tl("phono preamp: %s") % (tl("RIAA") if getattr(s, "phono_eq", "riaa") == "riaa" else tl("without correction")))
    acc = s.accessory_label() if hasattr(s, "accessory_label") else ""
    if acc:
        parts.append(acc)
    flow.row(tl("Setup (entered by the user)"), ", ".join(parts))


def build_pages_text(res, setup):
    flow = Flow(res)
    _header(flow, res, setup)

    flow.heading(tl("Summary"))
    if not res.findings:
        flow.para(tl("No findings."))
    for f in res.findings:
        flow.para(f.text, bullet=LEVEL_STYLE.get(f.level, LEVEL_STYLE["info"]), gap=0.07)

    flow.heading(tl("What to fine-tune and how"))
    if res.actions:
        for i, a in enumerate(res.actions, 1):
            flow.para(a, bullet=("%d." % i, "#1a3d6d"), gap=0.07)
    else:
        flow.para(tl("No intervention is needed - the measured values are fine."))
    if getattr(res, "recheck", None):
        flow.para(tl("What to measure again after the adjustment (part of the LP is enough, not the whole recording):"), size=9, bold=True, gap=0.03)
        for t in res.recheck:
            flow.para(t, bullet=("•", "#1a3d6d"), size=8.6, gap=0.04)

    flow.heading(tl("Measured quantities"))
    for m in res.metrics:
        flow.row(m.name, m.value, m.note)

    edits_mod.add_section(flow, res)

    if res.history_cmp:
        flow.heading(tl("Comparison with the previous measurements"))
        for line in res.history_cmp:
            flow.para(line, size=8.6, gap=0.03)

    if res.notes:
        flow.heading(tl("Notes on the recording and the analysis"))
        for lv, t in res.notes:
            flow.para(t, bullet=LEVEL_STYLE.get(lv, LEVEL_STYLE["info"]), size=8.6, gap=0.05)

    if res.extras:
        flow.heading(tl("Analyses beyond the original LP instructions"))
        flow.para(tl("The following evaluations are not part of the instructions of the test LP - they were added by the application:"), size=8.6)
        for e in res.extras:
            flow.para(e, bullet=("\u2022", "#555555"), size=8.6, gap=0.03)
    return flow.figs


# ------------------------------------------------------------------ charts
def _waveform_axes(ax, audio, ch, col, win, res=None):
    x = audio.x[:, ch]
    n = len(x)
    nb = 2500
    blk = max(1, n // nb)
    m = (n // blk) * blk
    r = x[:m].reshape(-1, blk)
    mn, mx = r.min(axis=1), r.max(axis=1)
    t = (np.arange(len(mn)) + 0.5) * blk / audio.fs
    ax.fill_between(t, mn, mx, color=col, lw=0.3)
    ax.axvspan(win[0], win[1], color="#2a9d57", alpha=0.08)
    if res is not None:
        edits_mod.draw_spans(ax, res)
    ax.set_xlim(0, n / audio.fs)
    lim = max(0.05, float(np.max(np.abs(x[:m]))) * 1.1)
    ax.set_ylim(-lim, lim)
    style_ax(ax, tl("Time [s]"), tl("Amplitude (FS = 1)"))


def _spectro_data(x1, fs, fmax, log):
    fmax = min(fmax, fs / 2.0 * 0.98)
    y, fsd = decimate_to(x1, fs, 2.2 * fmax)
    N = 8192 if log else 2048
    N = int(min(N, max(256, 1 << int(np.floor(np.log2(len(y) / 4))))))
    hop = int(min(N // 2, max(N // 8, len(y) // 900)))
    f, t, S = signal.spectrogram(y, fsd, window="hann", nperseg=N, noverlap=N - hop, scaling="spectrum", mode="psd")
    S = 10 * np.log10(np.maximum(S, 1e-20))
    sel = (f >= (20.0 if log else 0.0)) & (f <= fmax)
    return f[sel], t, S[sel], fmax


def _spectro_draw(ax, fig, data, n_s, log, vmax, res=None):
    f, t, S, fmax = data
    im = ax.pcolormesh(t, f, S, shading="auto", cmap="magma", vmin=vmax - 90, vmax=vmax, rasterized=True)
    if log:
        ax.set_yscale("log")
        logfreq_axis_y(ax, f[0], fmax)
    ax.set_xlim(0, n_s)
    style_ax(ax, tl("Time [s]"), tl("Frequency [Hz]"), grid=False)
    cb = fig.colorbar(im, ax=ax, pad=0.01, fraction=0.025)
    cb.ax.tick_params(labelsize=6)
    cb.set_label(tl("dBFS"), fontsize=6)
    if res is not None:
        edits_mod.draw_bands(ax, res, float(f[0]), float(fmax))
        edits_mod.draw_spans(ax, res, dark=True)


def logfreq_axis_y(ax, lo, hi):
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
    cand = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000]
    ticks = [t for t in cand if lo * 0.999 <= t <= hi * 1.001]
    ax.yaxis.set_major_locator(FixedLocator(ticks))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: ("%g k" % (v / 1000.0)) if v >= 1000 else "%g" % v))
    ax.set_ylim(lo, hi)


def _plot_page(res, title_suffix=""):
    fig = Figure(figsize=(PAGE_W, PAGE_H), dpi=100)
    FigureCanvasAgg(fig)
    fig.text(MARGIN_X / PAGE_W, (PAGE_H - 0.45) / PAGE_H, "%s - %s%s" % (res.track.title, os.path.basename(res.audio.path), title_suffix),
             fontsize=8, color="#666666", va="top")
    return fig


def _badge_for(res, sp):
    return edits_mod.badge_text(res) if (res is not None and getattr(sp, "signal", "processed") == "processed") else ""


def _plot_with_ideal(fig, cell, sp, badge=""):
    """A row of graphs: on the left the MEASURED graph, on the right the same graph from IDEAL data, below them an explanation (since 0.9.0)."""
    from matplotlib.gridspec import GridSpecFromSubplotSpec
    has_txt = bool(sp.explain)
    inner = GridSpecFromSubplotSpec(2 if has_txt else 1, 2, subplot_spec=cell, wspace=0.28, hspace=0.35,
                                    height_ratios=[1.0, 0.42] if has_txt else [1.0])
    for j, (fn, ttl) in enumerate(((sp.draw, sp.title), (sp.ideal, sp.ideal_title or tl("Ideal data")))):
        ax = fig.add_subplot(inner[0, j])
        try:
            fn(ax)
        except Exception as e:
            ax.text(0.5, 0.5, tl("The graph could not be drawn: %s") % e, ha="center", transform=ax.transAxes, fontsize=8)
        ax.set_title(fill_in(ttl, 3.05, 8.5), fontsize=8.5, loc="left")
        if j == 0:
            edits_mod.add_badge(ax, badge, len(fit_lines(ttl, 3.05, 8.5)))
    if has_txt:
        tx = fig.add_subplot(inner[1, :])
        tx.axis("off")
        tx.text(0.0, 1.0, fill_in(sp.explain, 6.75, 7.4), ha="left", va="top", fontsize=7.4, color="#333333", transform=tx.transAxes, linespacing=1.35)


def build_pages_plots(res):
    figs = []
    a = res.audio
    # --- waveform + spektrogram
    fig = _plot_page(res, tl(" - waveform and spectrogram"))
    gs = fig.add_gridspec(4, 1, left=0.10, right=0.93, top=0.93, bottom=0.09, hspace=0.6, height_ratios=[1, 1, 1.6, 1.6])
    for i, (ch, col, nm) in enumerate(((0, COL_L, tl("LEFT")), (1, COL_R, tl("RIGHT")))):
        ax = fig.add_subplot(gs[i])
        _waveform_axes(ax, a, ch, col, res.window, res)
        ax.set_title(tl("Signal waveform - %s channel (green band = analysed section)") % nm, fontsize=9, loc="left")
        edits_mod.add_badge(ax, edits_mod.badge_text(res, raw=True))
    fmax = res.spec_fmax or 20000.0
    datas = []
    for ch in (0, 1):
        try:
            datas.append(_spectro_data(a.x[:, ch], a.fs, fmax, res.spec_log))
        except Exception as e:     # a spectrogram must not bring down the whole report
            datas.append(e)
    good = [d for d in datas if not isinstance(d, Exception)]
    vmax = max(float(np.percentile(d[2], 99.9)) for d in good) if good else 0.0
    for i, nm in enumerate((tl("LEFT"), tl("RIGHT"))):
        ax = fig.add_subplot(gs[2 + i])
        if isinstance(datas[i], Exception):
            ax.text(0.5, 0.5, tl("The spectrogram could not be drawn: %s") % datas[i], ha="center", transform=ax.transAxes, fontsize=8)
        else:
            _spectro_draw(ax, fig, datas[i], a.duration, res.spec_log, vmax, res)
        ax.set_title(tl("Spectrogram - %s channel (the same colour scale for both channels)") % nm, fontsize=9, loc="left")
        edits_mod.add_badge(ax, edits_mod.badge_text(res, raw=True))
    figs.append(fig)
    # --- analysis graphs
    page, used = None, 0.0
    cap = 4.6
    for spec in res.plots:
        if page is None or used + spec.height > cap:
            page = _plot_page(res, tl(" - analysis graphs"))
            figs.append(page)
            page._axs = []
            page._heights = []
            used = 0.0
        page._axs.append(spec)
        used += spec.height
    for pg in figs[1:]:
        specs = pg._axs
        tot = sum(s.height for s in specs)
        n_l = len(fit_lines(specs[0].title, 6.8, 9))
        badge_gap = 0.013 if any(_badge_for(res, s) for s in specs) else 0.0        # a row with the badge “processed: …” above the heading of the first graph
        gs = pg.add_gridspec(len(specs), 1, left=0.11, right=0.94, top=0.93 - 0.014 * (n_l - 1) - badge_gap, bottom=0.09, hspace=0.62,
                             height_ratios=[s.height for s in specs])
        for i, sp in enumerate(specs):
            if sp.ideal is not None:
                _plot_with_ideal(pg, gs[i], sp, _badge_for(res, sp))
                continue
            ax = pg.add_subplot(gs[i])
            try:
                sp.draw(ax)
            except Exception as e:
                ax.text(0.5, 0.5, tl("The graph could not be drawn: %s") % e, ha="center", transform=ax.transAxes, fontsize=8)
            ax.set_title(fill_in(sp.title, 6.8, 9), fontsize=9, loc="left")
            edits_mod.add_badge(ax, _badge_for(res, sp), len(fit_lines(sp.title, 6.8, 9)))
    return figs


def build_report(res, setup):
    """Returns a list of Figures (the pages of the report)."""
    figs = build_pages_text(res, setup) + build_pages_plots(res)
    n = len(figs)
    for i, f in enumerate(figs, 1):
        f.text(0.5, 0.025, tl("%s %s · %s · page %d/%d") % (APP_NAME, __version__, res.created, i, n), fontsize=7, color="#888888", ha="center")
    return figs


def save_pdf(figs, path, res=None):
    with PdfPages(path, metadata={"Title": "%s - %s" % (APP_NAME, res.track.title if res else "report"),
                                  "Creator": "%s %s" % (APP_NAME, __version__)}) as pdf:
        for f in figs:
            pdf.savefig(f, dpi=150)
