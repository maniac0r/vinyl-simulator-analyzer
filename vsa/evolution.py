"""Report of the development of the setup over time (since 0.9.0): the quantities of the measured measurements as tables and graphs by the time of the measurement.

The logic (collecting the data from the history, the overview first → best → last, changes) is separated from the drawing so that another interface can use it too:
  * `collect(recs, lp_id, …)` → `Evolution` (measurements numbered by time, series of quantities, geometry),
  * `Evolution.overview()` - first / best / last measurement of every quantity and the change,
  * `figures(evo, x_mode)` - PDF pages (header, list of measurements, overview, graphs by groups of quantities, tables by tracks),
  * `save_pdf(evo, path, x_mode)`.

Time = the time when the measurement was made (the time of the analysis of the recording in the history). The numbers at the points and in the table = the order of the measurement (the same in all graphs and tables).
A graph uses a single axis (never two scales) - every quantity has its own small graph.
"""
from .i18n import tl, tl_side, fill_text, wrap_text, fill_in, fit_size
import datetime
import os
from dataclasses import dataclass, field

from . import __version__, APP_NAME, cmptable, assess, quantities, histedit, scoring, priority
from .catalog import get_lp
from .analyzers.common import num

TS_FMT = "%Y-%m-%d %H:%M:%S"

# short names for table headers and graph titles
SHORT = {
    "balance_abs": tl("Balance |L−R|"), "phase_deg": tl("Phase R−L"), "speed_err_pct": tl("Speed dev."), "thd_pct": tl("THD"), "thdn_pct": tl("THD+N"), "thdn_top_L": tl("THD+N max L"),
    "thdn_top_R": tl("THD+N max R"), "imd_pct": tl("IMD mean"), "imd_worst_pct": tl("IMD worse channel"), "imd_am_pct": tl("IMD AM (VTA)"), "imd_pm_pct": tl("IMD PM (geom.)"),
    "tae_abs_deg": tl("TAE |δ|"), "tae_dev_deg": tl("TAE from setup"), "vert_60": tl("Vertical 60 Hz"), "vert_4": tl("Vertical 4 kHz"), "xtalk_db": tl("Crosstalk"), "azim_deg_abs": tl("Azimuth |θ|"),
    "azim_diff_db": tl("Crosstalk difference"), "azim_deg": tl("Azimuth θ (±)"), "xt_az_db": tl("Crosstalk - azimuth comp."), "xt_floor_db": tl("Crosstalk at θ = 0"),
    "imd_sum_pct": tl("IMD lateral (L+R)"), "imd_diff_pct": tl("IMD vertical (L−R)"), "cancel_db": tl("Suppression of L+R"), "phase_vert_deg": tl("Phase from 180°"), "cmp_err_abs": tl("Deviation vs 1 kHz"), "dev_max_db": tl("Max. response deviation"),
    "bal_spread_db": tl("Balance spread"), "sep_mid_db": tl("Separation 1-4 kHz"), "hf_peak_db": tl("Treble peak"), "hf_peak_hz": tl("Peak freq."), "res_peak_db": tl("Resonance - height"),
    "res_hz": tl("Resonance - Hz"), "onset_diff_abs": tl("Onset L vs R"), "bad_frac_pct": tl("Distortion (worse)"), "bad_frac_L": tl("Distortion L"), "bad_frac_R": tl("Distortion R"),
    "wrms_pct": tl("WRMS"), "wrms_masked_pct": tl("WRMS w/o eccentr."), "wf_unw_pct": tl("Unweighted variation"), "wow_pct": tl("Wow"), "flutter_pct": tl("Flutter"), "sq_corr": tl("L/R agreement"),
    "sq_delay_us": tl("Shift R vs L"), "sq_over_L": tl("Overshoot L"), "sq_over_R": tl("Overshoot R"), "sq_rise_L": tl("Rise L"), "sq_rise_R": tl("Rise R"), "purity_db": tl("Signal purity"),
    "tilt_db_oct": tl("Spectrum slope"), "rms_L": tl("Noise L"), "rms_R": tl("Noise R"), "rms_Lateral": tl("Noise lateral"), "rms_Vertical": tl("Noise vertical"), "hum_n": tl("Number of hum lines"),
    "ecc_pct": tl("Eccentricity"), "ecc_mm": tl("Off-centre"), "warp_ver_dbfs": tl("Subsonic vert."), "peak_dbfs": tl("Recording peak"),
    "nd_f0_hz": tl("Resonance f₀"), "nd_f0_vert_hz": tl("Vert. resonance"), "nd_q": tl("Damping Q"), "nd_decay20_s": tl("Decay −20 dB"), "nd_settle_s": tl("Decay below noise"),
    "nd_bounces": tl("Stylus bounces"), "nd_peak_diff_db": tl("Impact peak L−R"), "nd_rms_imp_diff_db": tl("Impact RMS L−R"), "nd_rms_ring_diff_db": tl("Decay RMS L−R"), "nd_sv_db": tl("Vert./lateral"),
    "nd_hum_dbfs": tl("Mains hum"), "nd_hum_hz": tl("Mains (Hz)"), "nd_noise_dbfs": tl("Chain noise"), "nd_noise_a_dbfs": tl("Chain noise (A)"), "nd_hum_excess_db": tl("Hum vs noise"),
}
OTHER = tl("Other quantities")
INK, DIM, GRID = "#1a3d6d", "#666666", "#e3e6ea"          # the same blue as the headings of the report; text stays in the text colours
OKBG, WARNBG = "#dcf1e3", "#fdeccb"                       # bands “within the norm” / “raised” (always also with a description in the graph, not just with colour)


def short(key):
    q = quantities.REGISTRY[key]
    return SHORT.get(key, q.label.split(" (")[0][:20])


def _dt(ts):
    try:
        return datetime.datetime.strptime(str(ts), TS_FMT)
    except Exception:
        return None


@dataclass
class Point:
    x: datetime.datetime
    idx: int
    v: float
    note: str = ""


@dataclass
class Series:
    track_key: str
    side: str
    qkey: str
    pts: list = field(default_factory=list)

    @property
    def q(self):
        return quantities.REGISTRY[self.qkey]

    @property
    def track_no(self):
        return cmptable.track_no(self.track_key)

    def name(self, lp_id):
        return "%s%s - %s%s" % (priority.mark(self.qkey), short(self.qkey), (tl("Track %d") % self.track_no) if self.track_no else tl("needle drop"), (" (%s)" % self.side) if self.side else "")


@dataclass
class Evolution:
    lp_id: str
    stretch: float = 1.0
    sessions: list = field(default_factory=list)     # [dict(idx, start, x, side, file, note, geom, n, tracks)] in time order
    series: list = field(default_factory=list)
    since: str = ""
    until: str = ""
    side: str = ""
    excluded: int = 0          # number of history records excluded by the user (not counted; History of measurements window), for information in the report only

    def groups(self):
        """Series of quantities grouped by the evaluation groups (assess): [(group id, name, [Series])] in the order of the groups."""
        by = {}
        for s in self.series:
            gid = assess.KEY_GROUP.get(s.qkey, "_other")
            by.setdefault(gid, []).append(s)
        out = []
        for g in assess.GROUPS:
            if g[0] in by:
                out.append((g[0], g[1], by.pop(g[0])))
        if by.get("_other"):
            out.append(("_other", OTHER, by["_other"]))
        return out

    def overview(self):
        """For every quantity with at least two measurements: dict(series, first, last, best, best_idx, delta, verdict) - first → last measurement."""
        out = []
        for s in self.series:
            if len(s.pts) < 2:
                continue
            q = s.q
            first, last = s.pts[0], s.pts[-1]
            best = None
            if q.mode == "lower":
                best = min(s.pts, key=lambda p: p.v)
            elif q.mode == "higher":
                best = max(s.pts, key=lambda p: p.v)
            elif q.mode == "zero":
                best = min(s.pts, key=lambda p: abs(p.v))
            d, v = quantities.judge(q, last.v, first.v)
            out.append(dict(series=s, first=first, last=last, best=best, delta=d, verdict=v))
        return out

    def counts(self):
        n = {"better": 0, "worse": 0, "same": 0}
        for o in self.overview():
            if o["verdict"] in n:
                n[o["verdict"]] += 1
        return n["better"], n["worse"], n["same"]


def available_speeds(recs, lp_id):
    """Speeds (stretch) at which the history contains measurements of this LP: [1.0, 1.35]…"""
    return sorted({round(float(r.get("stretch", 1.0)), 3) for r in recs if r.get("lp") == lp_id})


def _geom(g):
    gm = next((r["geom"] for r in sorted(g["recs"].values(), key=lambda r: str(r.get("ts", ""))) if r.get("geom")), None)
    if not gm:
        return None
    return dict(rot=float(gm.get("rot", 0.0)), slide=float(gm.get("slide", 0.0)), shift=float(gm.get("shift", 0.0)))


def collect(recs, lp_id, since="", until="", stretch=1.0, side=""):
    """Takes from the history the measurements of the LP: from `since` to `until` ("YYYY-MM-DD" or the whole time), of one speed and (optionally) one side ("A"/"B"/"")."""
    groups = cmptable.group_records(recs, lp_id, combine=False)
    keep = []
    for g in groups:
        if abs(float(g["stretch"]) - float(stretch)) >= 1e-3:
            continue
        if since and str(g["start"]) < since:
            continue
        if until and str(g["start"])[:len(until)] > until:
            continue
        if side and not str(g.get("side", "")).startswith("side %s" % side):
            continue
        keep.append(g)
    keep.sort(key=lambda g: str(g["start"]))
    evo = Evolution(lp_id=lp_id, stretch=float(stretch), since=since, until=until, side=side)
    # series are split by side only when there are at least two different SIDES in the history; measurements without a stated side (older records, standalone tracks)
    # are merged with a single side - otherwise the same quantity would have two graphs and two rows (“Track 5” and “Track 5 (side A)”)
    multi_side = lp_id == "ortofon" and len({g.get("side", "") for g in keep} - {""}) > 1
    by = {}
    for i, g in enumerate(keep, 1):
        evo.sessions.append(dict(idx=i, start=g["start"], x=_dt(g["start"]), side=g.get("side", ""), file=g.get("file", ""), note=histedit.group_note(g),
                                 notes_differ=histedit.notes_differ(g), geom=_geom(g), n=len(g["recs"]), tracks=sorted(cmptable.track_no(k) for k in g["recs"])))
        for tk, r in g["recs"].items():
            x = _dt(r.get("ts")) or _dt(g["start"])
            for k, v in quantities.clean(r.get("key", {})).items():
                if k not in quantities.REGISTRY:
                    continue
                sk = (tk, g.get("side", "") if multi_side else "", k)
                s = by.get(sk)
                if s is None:
                    s = by[sk] = Series(track_key=tk, side=sk[1], qkey=k)
                s.pts.append(Point(x=x, idx=i, v=v, note=r.get("note", "") or ""))
    order = {k: i for i, k in enumerate(quantities.ORDER)}
    for s in by.values():
        s.pts.sort(key=lambda p: (p.x, p.idx))
    evo.series = sorted(by.values(), key=lambda s: (order.get(s.qkey, 999), s.track_no, s.side))
    return evo


# ================================================================== drawing
def _geom_txt(gm):
    if not gm:
        return "-"
    return "%s° | %s | %s" % (num(gm["rot"], 2, True), num(gm["slide"], 2, True), num(gm["shift"], 2, True))


def _trunc(s, n):
    s = str(s or "")
    return s if len(s) <= n else s[:n - 1] + "…"


def _time_fmt(lo, hi):
    """Format of the time axis ticks according to the span: up to 2 days “day.month / time”, otherwise “day.month.” (without the large “offset” text of matplotlib)."""
    import matplotlib.dates as mdates
    f = "%d.%m.\n%H:%M" if hi - lo <= datetime.timedelta(days=2) else "%d.%m."
    return lambda v, _p=None: mdates.num2date(v).strftime(f)


def _ticks_for(evo, ax, x_mode, xs):
    import matplotlib.dates as mdates
    from matplotlib.ticker import FuncFormatter
    if x_mode == "order":
        n = len(evo.sessions)
        step = max(1, -(-n // 10))
        ticks = [s["idx"] for s in evo.sessions if (s["idx"] - 1) % step == 0]
        ax.set_xticks(ticks)
        ax.set_xticklabels([str(t) for t in ticks])
        ax.set_xlim(0.6, n + 0.4)
        ax.set_xlabel(tl("measurement order"), fontsize=6.5, color=DIM)
    else:
        lo, hi = min(xs), max(xs)
        pad = (hi - lo) * 0.06 if hi > lo else datetime.timedelta(minutes=5)
        ax.set_xlim(lo - pad, hi + pad)
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=2, maxticks=4))
        ax.xaxis.set_major_formatter(FuncFormatter(_time_fmt(lo, hi)))


def _number_points(ax, xs, ys, pts):
    """Numbers of the measurements at the points. Points that are close to each other in the graph get their numbers alternately above and below the point so that they do not overlap."""
    ax.figure.canvas.draw_idle()
    try:
        ax.autoscale_view()
        import matplotlib.dates as mdates
        pos = ax.transData.transform([(mdates.date2num(x) if isinstance(x, datetime.datetime) else x, y) for x, y in zip(xs, ys)])
    except Exception:
        pos = None
    flip = False
    for i, (x, y, p) in enumerate(zip(xs, ys, pts)):
        if pos is not None and i > 0 and abs(pos[i][0] - pos[i - 1][0]) < 14 and abs(pos[i][1] - pos[i - 1][1]) < 16:
            flip = not flip
        else:
            flip = False
        ax.annotate(str(p.idx), (x, y), xytext=(0, -10 if flip else 6), textcoords="offset points", ha="center", fontsize=5.8, color=DIM, zorder=7)


def draw_series(ax, evo, s, x_mode="order"):
    """One small graph: the course of a quantity over time with the bands “within the norm” / “raised” (if the quantity has thresholds) and the numbers of the measurements at the points."""
    q = s.q
    pts = s.pts
    xs = [p.x for p in pts] if x_mode == "time" else [p.idx for p in pts]
    ys = [p.v for p in pts]
    ax.plot(xs, ys, color=INK, lw=1.4, solid_capstyle="round", zorder=3)
    ax.plot(xs, ys, linestyle="none", marker="o", ms=4.6, mfc=INK, mec="white", mew=0.8, zorder=4)
    notes = [(x, y) for x, y, p in zip(xs, ys, pts) if p.note]
    if notes:
        ax.plot([a for a, _ in notes], [b for _, b in notes], linestyle="none", marker="D", ms=7.5, mfc="none", mec="#9a5b00", mew=1.0, zorder=5)
    ax.plot([xs[-1]], [ys[-1]], marker="o", ms=6.5, mfc=INK, mec="white", mew=1.0, zorder=6)
    qual = assess.QUALITY.get(s.qkey)
    if qual is not None:
        ok, warn, kind = qual
        for v in (ok, -ok if kind == "abs" else None):
            if v is not None:
                ax.axhline(v, color="#2a9d57", lw=0.6, ls=(0, (4, 3)), zorder=1)
        lo, hi = ax.get_ylim()
        ax.set_ylim(lo, hi)
        if kind == "lower":
            ax.axhspan(lo, ok, color=OKBG, zorder=0, lw=0)
            ax.axhspan(ok, warn, color=WARNBG, zorder=0, lw=0)
            ax.text(0.99, ok, tl("within the norm "), transform=ax.get_yaxis_transform(), ha="right", va="top", fontsize=5.6, color="#17703d")
        elif kind == "higher":
            ax.axhspan(ok, hi, color=OKBG, zorder=0, lw=0)
            ax.axhspan(warn, ok, color=WARNBG, zorder=0, lw=0)
            ax.text(0.99, ok, tl("within the norm "), transform=ax.get_yaxis_transform(), ha="right", va="bottom", fontsize=5.6, color="#17703d")
        else:
            ax.axhspan(-ok, ok, color=OKBG, zorder=0, lw=0)
            ax.text(0.99, ok, tl("within the norm "), transform=ax.get_yaxis_transform(), ha="right", va="bottom", fontsize=5.6, color="#17703d")
        ax.set_ylim(lo, hi)
    if q.mode == "zero":
        ax.axhline(0, color="#888888", lw=0.5, zorder=1)
    ax.margins(y=0.18)
    _ticks_for(evo, ax, x_mode, xs)
    if len(pts) <= 14:
        _number_points(ax, xs, ys, pts)
    ax.grid(True, color=GRID, lw=0.5)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#b7bcc4")
    ax.tick_params(labelsize=6.2, colors=DIM, length=2.5)
    ax.set_title(s.name(evo.lp_id), fontsize=7.6, loc="left", color="black", pad=4)
    ax.set_ylabel(q.unit, fontsize=6.5, color=DIM)


def draw_score(ax, evo, sc, which, title, x_mode="order"):
    """Graph of the score of the measurement over time (0-100, 100 = ideal): `which` = "general" | "weighted" | "setup". The best measurement is a green circle with a number; an empty point =
    an identical copy or an incomplete measurement (not counted in the ranking). Merged sides A and B of the same recording are one point with the number “75+76”."""
    sess = {s["idx"]: s for s in evo.sessions}
    rows = [r for r in sc.rows if getattr(r, which) is not None]
    xs = [sess[r.idx]["x"] if x_mode == "time" else r.idx for r in rows]
    ys = [getattr(r, which) for r in rows]
    ax.plot(xs, ys, color=INK, lw=1.4, solid_capstyle="round", zorder=3)
    full = [(x, y) for x, y, r in zip(xs, ys, rows) if r.dup_of is None and sc.is_complete(r, which)]
    hollow = [(x, y) for x, y, r in zip(xs, ys, rows) if r.dup_of is not None or not sc.is_complete(r, which)]
    ax.plot([a for a, _ in full], [b for _, b in full], linestyle="none", marker="o", ms=4.6, mfc=INK, mec="white", mew=0.8, zorder=4)
    if hollow:
        ax.plot([a for a, _ in hollow], [b for _, b in hollow], linestyle="none", marker="o", ms=4.6, mfc="white", mec=INK, mew=0.9, zorder=4)
    notes = [(x, y) for x, y, r in zip(xs, ys, rows) if any(sess[i]["note"] for i in r.members)]
    if notes:
        ax.plot([a for a, _ in notes], [b for _, b in notes], linestyle="none", marker="D", ms=7.5, mfc="none", mec="#9a5b00", mew=1.0, zorder=5)
    b = sc.best(which)
    if b is not None and getattr(b, which) is not None:
        bx = sess[b.idx]["x"] if x_mode == "time" else b.idx
        ax.plot([bx], [getattr(b, which)], marker="o", ms=10, mfc="none", mec="#2a9d57", mew=1.8, zorder=6)
        best_pt = (bx, getattr(b, which), tl("best no. %s - score %d") % (b.label, round(getattr(b, which))))
    ax.plot([xs[-1]], [ys[-1]], marker="o", ms=6.5, mfc=INK, mec="white", mew=1.0, zorder=6)
    ax.margins(y=0.22)
    lo, hi = ax.get_ylim()
    ax.set_ylim(max(0.0, lo), min(105.0, hi))
    _ticks_for(evo, ax, x_mode, xs)
    if len(rows) <= 14:
        _number_points(ax, xs, ys, [Point(x=x, idx=r.label, v=y) for x, y, r in zip(xs, ys, rows)])
    if b is not None and getattr(b, which) is not None:
        import matplotlib.dates as mdates
        x0, x1 = ax.get_xlim()
        bxn = mdates.date2num(best_pt[0]) if isinstance(best_pt[0], datetime.datetime) else best_pt[0]
        frac = (bxn - x0) / (x1 - x0) if x1 != x0 else 0.5
        ha, dx = ("right", 8) if frac > 0.65 else (("left", -8) if frac < 0.35 else ("center", 0))     # the label must not go beyond the edge of the graph
        ax.annotate(best_pt[2], (best_pt[0], best_pt[1]), xytext=(dx, 9), textcoords="offset points", ha=ha, fontsize=6.2, color="#17703d", zorder=7)
    ax.grid(True, color=GRID, lw=0.5)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#b7bcc4")
    ax.tick_params(labelsize=6.2, colors=DIM, length=2.5)
    ax.set_title(title, fontsize=7.6, loc="left", color="black", pad=4)
    ax.set_ylabel(tl("score (100 = ideal)"), fontsize=6.5, color=DIM)


def _draw_geom(ax, evo, key, label, unit, x_mode):
    xs = [s["x"] if x_mode == "time" else s["idx"] for s in evo.sessions if s["geom"]]
    ys = [s["geom"][key] for s in evo.sessions if s["geom"]]
    ax.step(xs, ys, where="post", color=INK, lw=1.4)
    ax.plot(xs, ys, linestyle="none", marker="o", ms=4.6, mfc=INK, mec="white", mew=0.8)
    ax.axhline(0, color="#888888", lw=0.5)
    ax.margins(y=0.3)
    _ticks_for(evo, ax, x_mode, xs)
    ax.grid(True, color=GRID, lw=0.5)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(labelsize=6.2, colors=DIM, length=2.5)
    ax.set_title(label, fontsize=7.6, loc="left", pad=4)
    ax.set_ylabel(unit, fontsize=6.5, color=DIM)


def _page(running, title, sub=""):
    import textwrap
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from .report import PAGE_W, PAGE_H, MARGIN_X
    fig = Figure(figsize=(PAGE_W, PAGE_H), dpi=100)
    FigureCanvasAgg(fig)
    fig.text(MARGIN_X / PAGE_W, (PAGE_H - 0.45) / PAGE_H, running, fontsize=8, color="#666666", va="top")
    fig.text(MARGIN_X / PAGE_W, (PAGE_H - 0.75) / PAGE_H, title, fontsize=fit_size(title, PAGE_W - 2 * MARGIN_X, 11.5, True), fontweight="bold", color=INK, va="top")
    if sub:
        fig.text(MARGIN_X / PAGE_W, (PAGE_H - 1.0) / PAGE_H, fill_in(sub, PAGE_W - 2 * MARGIN_X, 7.4), fontsize=7.4, color="#666666", va="top", linespacing=1.35)
    return fig


CW, CH, GAP_X, GAP_Y = 2.95, 2.0, 0.95, 0.62          # size of the graph and gaps [inches]
TOP = 1.65                                             # top margin of the grid from the top of the page [inches]
HEAD_H = 0.34                                          # height of the heading of a group of quantities


def _axes_at(fig, row_y, col):
    from .report import PAGE_W, PAGE_H, MARGIN_X
    x0 = MARGIN_X + 0.45 + col * (CW + GAP_X)
    y0 = PAGE_H - row_y - CH
    return fig.add_axes([x0 / PAGE_W, y0 / PAGE_H, CW / PAGE_W, CH / PAGE_H])


def _layout(items, running, legend):
    """Lays out the graphs on pages: a group heading starts a new row, there are two graphs in a row, groups follow one another (the page breaks when a row does not fit).
    items: [("head", text) | ("chart", function(ax))]."""
    from .report import PAGE_H
    pages, fig, y, col = [], None, TOP, 0
    bottom = PAGE_H - 0.75
    for kind, payload in items:
        if kind == "head":
            need = HEAD_H + CH + GAP_Y
            if fig is not None and col:
                y += CH + GAP_Y
            col = 0
            if fig is None or y + need > bottom:
                fig, y = _page(running, tl("Setup progress over time"), legend), TOP
                pages.append(fig)
            fig.text(0.075, (PAGE_H - y - 0.12) / PAGE_H, payload, fontsize=9.4, fontweight="bold", color=INK, va="center")
            y += HEAD_H
            continue
        if fig is None or (col == 0 and y + CH + GAP_Y > bottom):
            fig, y, col = _page(running, tl("Setup progress over time"), legend), TOP, 0
            pages.append(fig)
        payload(_axes_at(fig, y + 0.2, col))
        col += 1
        if col == 2:
            col = 0
            y += CH + GAP_Y
    return pages


def graph_pages(evo, x_mode="order"):
    """Pages with graphs: first the geometry over time (if it changed), then groups of quantities (two graphs per row, groups one after another). Quantities with a single measurement are not drawn."""
    running = tl("Setup progress - %s") % get_lp(evo.lp_id).short
    axis_txt = tl("X axis: measurement time (real)") if x_mode == "time" else tl("X axis: order of measurements (equal spacing)")
    legend = (tl("%s · numbers at the points = order of the measurement (see the list of measurements) · ◇ = measurement with a note · larger dot = "
                 "last measurement · green band = within the norm, yellow = elevated (thresholds as in the evaluation) · in the score graphs: green "
                 "ring = best measurement, empty dot = identical copy or incomplete measurement, the number “75+76” = sides A and B of the same "
                 "recording counted as one measurement") % axis_txt)
    items = []
    sc = scoring.compute(evo)
    if sc.rows and sc.best("general") is not None:
        items.append(("head", tl("Measurement score over time (100 = ideal)")))
        items.append(("chart", lambda ax: draw_score(ax, evo, sc, "general", tl("Closest to the ideal (all groups equally)"), x_mode)))
        items.append(("chart", lambda ax: draw_score(ax, evo, sc, "weighted", tl("Best weighted by importance"), x_mode)))
        if sc.best("setup") is not None:
            items.append(("chart", lambda ax: draw_score(ax, evo, sc, "setup", tl("Cartridge and arm setup only"), x_mode)))
    gm = [s for s in evo.sessions if s["geom"]]
    if len(gm) >= 2 and any(abs(s["geom"][k]) > 1e-9 for s in gm for k in ("rot", "slide", "shift")):
        items.append(("head", tl("Geometry setting over time (entered in the Setup for each measurement)")))
        for k, lab, unit in (("rot", tl("Cartridge rotation"), "°"), ("slide", tl("Arm base shift (micrometer)"), "mm"), ("shift", tl("Cartridge shift in the headshell"), "mm")):
            if not any(abs(s["geom"][k]) > 1e-9 for s in gm):
                continue                                         # a quantity that never changed would give only a flat line
            items.append(("chart", lambda ax, k=k, lab=lab, unit=unit: _draw_geom(ax, evo, k, lab, unit, x_mode)))
    for gid, gname, ser in evo.groups():
        ser = [s for s in ser if len(s.pts) >= 2]
        if not ser:
            continue
        items.append(("head", gname))
        for s in ser:
            items.append(("chart", lambda ax, s=s: draw_series(ax, evo, s, x_mode)))
    return _layout(items, running, legend)


def _flow_header(evo, running):
    from .report import Flow
    lp = get_lp(evo.lp_id)
    flow = Flow(running=running)
    flow.title(tl("%s - setup progress") % APP_NAME)
    flow.para(lp.name, size=12, bold=True, gap=0.08)
    ss = evo.sessions
    if ss:
        flow.row(tl("Period"), "%s - %s" % (ss[0]["start"][:16], ss[-1]["start"][:16]))
    flow.row(tl("Number of measurements"), "%d" % len(ss))
    if getattr(evo, "excluded", 0):
        flow.row(tl("Excluded measurements"), tl("%d recordings were not counted") % evo.excluded, tl("excluded by the user in the Measurement history window"))
    flow.row(tl("Rotation speed"), tl("33⅓ rpm") if abs(evo.stretch - 1.0) < 1e-3 else tl("45 rpm (evaluated as at 33⅓)"))
    if evo.side:
        flow.row(tl("Side"), evo.side)
    if evo.since or evo.until:
        flow.row(tl("Time filter"), "%s - %s" % (evo.since or "…", evo.until or "…"))
    flow.row(tl("Report created"), datetime.datetime.now().strftime(TS_FMT), "%s %s" % (APP_NAME, __version__))
    return flow


GEOM_LEGEND = (tl("Geom. = the change of geometry that you entered in the Setup relative to the basic setting: cartridge rotation (°) | arm base "
                  "shift (mm) | cartridge shift in the headshell (mm). “-” = the geometry was not entered for that measurement; “+0.00” = entered, "
                  "but unchanged from the base. The program does not measure the geometry - it only records what you enter. Tr. = number of tracks "
                  "(recordings) in the measurement."))


def _sessions_section(flow, evo):
    flow.heading(tl("List of measurements (number = order by measurement time)"))
    if not evo.sessions:
        flow.para(tl("There are no measurements of this LP in the history with the selected filters."), size=9)
        return
    rows = []
    for s in evo.sessions:
        rows.append([str(s["idx"]), s["start"][:16], _trunc(tl_side(s["side"]) if s["side"] else "-", 17), _trunc(os.path.basename(s["file"]) or "?", 26), str(s["n"]), _geom_txt(s["geom"])])
    flow.table([("#", 0.38, "r"), (tl("Measurement time"), 1.3, "l"), (tl("Side"), 1.3, "l"), (tl("File"), 2.0, "l"), (tl("Tr."), 0.4, "r"), (tl("Geom. ° | mm | mm"), 1.69, "r")],
               rows, size=7.8)
    flow.para(GEOM_LEGEND, size=7.2, color="#666666", gap=0.03)
    gm = [s for s in evo.sessions if s["geom"]]
    if len(gm) >= 2 and not any(abs(s["geom"][k]) > 1e-9 for s in gm for k in ("rot", "slide", "shift")):
        flow.para(tl("In all measurements with an entered geometry the change is zero - the history therefore knows no change of geometry. If you "
                     "physically adjusted the geometry, record the change in the Setup (Rotation / Shift) or at least in the measurement note."), size=7.2, color="#9a5b00", gap=0.03)
    noted = [s for s in evo.sessions if s["note"]]
    if noted:
        flow.para(tl("Notes on the measurements:"), size=8.8, bold=True, gap=0.03)
        for s in noted:
            flow.para("%d (%s): %s%s" % (s["idx"], s["start"][:16], s["note"], tl("  [the track notes differ]") if s["notes_differ"] else ""),
                      bullet=("•", INK), size=8.4, gap=0.03)


def _dup_txt(sc):
    return "; ".join(" = ".join(sc.label(i) for i in g) for g in sc.dups)


def _best_sentence(sc, which, title, plain=False):
    """One sentence of the summary: “<name>: measurement no. N (time, file) - score X / 100.” (or the reason it cannot be determined); `plain` = without the introductory name."""
    b = sc.best(which)
    if b is None:
        return tl("%s: cannot be determined from the available measurements (evaluable quantities or complete measurements are missing).") % title
    same = sc.dup_members(b.idx)
    tail = (tl(", identical measurements: %s") % ", ".join(sc.label(i) for i in same)) if same else ""
    vals = (b.label, b.start[:16], _trunc(os.path.basename(b.file) or "?", 40), scoring.score_txt(getattr(b, which)), tail)
    if plain:
        return tl("Measurement no. %s (time %s, file “%s”) - score %s / 100%s.") % vals
    return tl("%s: measurement no. %s (time %s, file “%s”) - score %s / 100%s.") % ((title,) + vals)


def summary_lines(evo, sc=None):
    """The three main sentences of the summary (for the PDF and the window): [general, weighted, setup only]."""
    sc = sc or scoring.compute(evo)
    if not sc.rows:
        return []
    return [_best_sentence(sc, "general", tl("Closest to the ideal (all groups of quantities equally important)")),
            _best_sentence(sc, "weighted", tl("Best weighted by the importance of the quantities")),
            _best_sentence(sc, "setup", tl("Best by the setup only (without speed, eccentricity, LP noise, needle drop and clipped tracks)"))]


def _rank_txt(sc, which, idx):
    c = sorted(sc.candidates(which), key=lambda r: (-getattr(r, which), r.idx))
    for k, r in enumerate(c, 1):
        if r.idx == idx:
            return "%d. z %d" % (k, len(c))
    return None


def _last_values(evo):
    """The last known value of each series: [(key, value, name)]."""
    return [(s.qkey, s.pts[-1].v, s.name(evo.lp_id)) for s in evo.series if s.pts]


def geometry_hint(evo):
    """Text of a warning if the measured tangential error is small but differs from the ENTERED geometry (the Geometry group then has a low score even with good sound), otherwise ""."""
    last = {}
    for s in evo.series:
        if s.qkey in ("tae_dev_deg", "tae_abs_deg") and s.pts:
            last.setdefault(s.qkey, []).append(s.pts[-1].v)
    if "tae_dev_deg" not in last or "tae_abs_deg" not in last:
        return ""
    dev, ab = max(last["tae_dev_deg"]), min(last["tae_abs_deg"])
    if dev < 0.5 or ab > 0.6:
        return ""
    return (tl("The group “Tonearm geometry” has a low score because the measured tangential error (|δ| ≈ %s°) differs from the geometry ENTERED "
               "in the Setup by ≈ %s° - not because the error would be large. If you physically rotated or moved the cartridge, record it in "
               "Setup → Tonearm geometry (rotation by about the same value; the sign is given in the measurement report at the geometry); then "
               "the score will match reality. A tangential error up to ≈ 1° has little influence on the sound, so do not worry about this score.") % (num(ab, 2), num(dev, 2)))


def _focus_section(flow, evo):
    items = priority.focus_items(_last_values(evo), latest_note=tl(" The values are the last known from the history."))
    if len(items) < 3:
        return
    flow._need(3.0)
    flow.heading(tl("What to focus on (influence of the quantities on the sound)"))
    from .report import LEVEL_STYLE
    for it in items:
        flow.para(it["text"], bullet=LEVEL_STYLE.get(it["level"], LEVEL_STYLE["info"]), size=8.6, bold=it["bold"], gap=0.04)
    hint = geometry_hint(evo)
    if hint:
        flow.para(hint, bullet=LEVEL_STYLE["info"], size=8.4, gap=0.04)


def _summary_section(flow, evo):
    flow._need(3.6)                                  # the heading with the main sentences of the summary must not be left alone at the end of a page
    flow.heading(tl("Summary: which measurement was the best"))
    sc = scoring.compute(evo)
    if not sc.rows:
        flow.para(tl("At least two measurements are needed to compare measurements - there are none yet."), size=9)
        return
    if sc.dups:
        flow.para(tl("Identical measurements (the same recording analysed repeatedly, identical values): %s. In the evaluation each such group counts "
                     "as one measurement (represented by the first). You can exclude repeated analyses of the same recording in the Measurement history "
                     "window - the graphs will then have no flat sections.") % _dup_txt(sc),
                  size=8.4, color="#9a5b00", gap=0.05)
    merged = [r for r in sc.rows if len(r.members) > 1]
    if merged:
        flow.para(tl("Sides A and B of the same recording (the same file and time) are counted in the score as one measurement with a common number "
                     "(e.g. 75+76): %s. Otherwise each side would have only part of the quantities (low coverage) and could not be “best”. In the "
                     "quantity graphs and in the track tables the measurements stay separate.") %
                  ", ".join(r.label for r in merged), size=8.4, color="#555555", gap=0.05)
    last = sc.rows[-1]
    for which, title in (("general", tl("1. Closest to the ideal - all groups of quantities equally important")), ("weighted", tl("2. Best weighted by the importance of the quantities")),
                         ("setup", tl("3. Best by the setup only - without speed, eccentricity, LP noise, needle drop and clipped tracks"))):
        flow.para(title, size=9.2, bold=True, gap=0.02)
        flow.para(_best_sentence(sc, which, tl("Best"), plain=True), size=8.8, bullet=("•", INK), gap=0.02)
        top = sc.top(which, 4)[1:]
        if top:
            flow.para(tl("Next in order: %s.") % ", ".join(tl("no. %s (score %s)") % (r.label, scoring.score_txt(getattr(r, which))) for r in top), size=8.4, bullet=("•", INK), gap=0.02)
        lr = last if last.dup_of is None else (sc.row(last.dup_of) or last)
        rk = _rank_txt(sc, which, lr.idx)
        flow.para(tl("Last measurement (no. %s): score %s / 100%s.") % (last.label, scoring.score_txt(getattr(last, which)), (tl(", order %s") % rk) if rk else ""),
                  size=8.4, bullet=("•", INK), gap=0.04)
    best = {w: sc.best(w) for w in ("general", "weighted", "setup")}
    flow.para(tl("Score of all measurements (0-100, 100 = ideal):"), size=8.6, bold=True, gap=0.03)
    rows = []
    for r in sc.rows:
        notes = []
        if r.dup_of is not None:
            notes.append(tl("identical to no. %s") % sc.label(r.dup_of))
        elif not r.complete:
            notes.append(tl("incomplete (only part of the groups)"))
        wins = [t for w, t in (("general", tl("general")), ("weighted", tl("weighted")), ("setup", tl("setup"))) if best[w] is not None and best[w].idx == r.idx]
        if wins:
            notes.append(tl("best (%s)") % ", ".join(wins))
        if r.clipped:
            notes.append(tl("clipped: track %s") % ", ".join(str(t) for t in r.clipped))
        hit = bool(wins) and r.dup_of is None and r.complete
        bg = "#dcf1e3" if hit else None
        rows.append([r.label, r.start[:16], dict(t=scoring.score_txt(r.general), bg=bg, bold=hit), dict(t=scoring.score_txt(r.weighted), bg=bg, bold=hit),
                     dict(t=scoring.score_txt(r.setup), bg=bg, bold=hit), "%d %%" % round(100 * r.coverage),
                     dict(t=_trunc("; ".join(notes), 52), color="#9a5b00" if (r.dup_of is not None or not r.complete) else "#17703d")])
    flow.table([("#", 0.55, "r"), (tl("Measurement time"), 1.1, "l"), (tl("General"), 0.8, "r"), (tl("Weighted"), 0.7, "r"), (tl("Setup"), 0.8, "r"), (tl("Coverage"), 0.6, "r"), (tl("Note"), 2.52, "l")],
               rows, size=7.8)
    grows = []
    for g in assess.GROUPS:
        if g[0] not in sc.group_best:
            continue
        b, pb = sc.group_best[g[0]]
        pl = last.groups.get(g[0])
        t_ = priority.group_tier(g[0])
        grows.append([dict(t=priority.group_mark(g[0]) + g[1], bold=(t_ == 1), color="#444444" if t_ == 3 else "#000000"), priority.TIER_SHORT[t_], num(g[2], 2), tl("no. %s") % b.label,
                      scoring.score_txt(100 * (1 - min(1.0, pb))), scoring.score_txt(None if pl is None else 100 * (1 - min(1.0, pl)))])
    if grows:
        flow.y -= 0.08
        flow.para(tl("Best measurement by groups of quantities (group score 0-100; weight = importance of the group in tuning in the second summary; "
                     "influence on the sound = how audible a deviation outside the norm is, %s marks the groups that decide the sound):") % priority.MARK, size=8.6, bold=True, gap=0.03)
        flow.table([(tl("Group of quantities"), 2.75, "l"), (tl("Influence on the sound"), 0.8, "c"), (tl("Weight"), 0.5, "r"), (tl("Best"), 0.75, "r"), (tl("Score of the best"), 1.17, "r"), (tl("Score of the last"), 1.1, "r")],
                   grows, size=7.8)
    flow.para(tl("How the score is calculated: every value of every evaluated quantity (track × quantity) gets a deviation from the ideal - 0 = "
                 "ideal, 1 = the limit “outside the norm” (thresholds as in the evaluation of the setup change; for quantities without thresholds "
                 "the ideal is the best value in this history and differences within the measurement noise are not enlarged). The deviations are "
                 "first averaged within the groups of quantities (azimuth, VTA, tracking, tones …). The general score = 100 × (1 − mean of the "
                 "groups), all groups equally important. The weighted score weights the groups by importance (azimuth, VTA, geometry and tracking "
                 "1.0 … load 0.7 … tones 0.6 … speed 0.4 … resonance 0.3 … LP noise 0.15), so changes of less important quantities have less "
                 "weight. The score “setup only” is a weighted score only from the groups that are tuned with the cartridge and arm (azimuth, VTA, "
                 "geometry, tracking, tones, balance, response): without speed (motor, belt), eccentricity and LP noise (the record, its seating), "
                 "the needle drop (the hand) and without the values from tracks clipped at 0 dBFS (a clipped signal gives meaningless numbers) - it "
                 "is the most reliable for deciding whether a setup change helped. A quantity that a measurement does not have (not all tracks were "
                 "measured) is replaced for it by the mean deviation of that quantity from the other measurements, so that a measurement does not "
                 "win just by omitting “difficult” tracks; Coverage = the share of actually measured quantities (by the weight of the group). If a "
                 "measurement has less than %d %% of the coverage of the best-covered measurement, it may be in the list but not “best”. Levels in "
                 "dBFS that depend on the input gain (%s) are not evaluated. The score is indicative - it compares the measurements of this LP with "
                 "each other, not different LPs or different setups.") % (round(100 * scoring.MIN_COVER), ", ".join(short(k) for k in sc.skipped) or tl("noise and subsonic in dBFS")),
              size=7.2, color="#666666", gap=0.03)


def overview_rows(evo):
    """Overview first → best → last as a list of rows (for the PDF and for the window): dict(gid, gname, name, unit, first, best, last, delta, verdict, verdict_txt)."""
    gname = {g[0]: g[1] for g in assess.GROUPS}
    gname["_other"] = OTHER
    rows = []
    for o in evo.overview():
        s_, q = o["series"], o["series"].q
        gid = assess.KEY_GROUP.get(s_.qkey, "_other")
        rows.append(dict(gid=gid, gname=gname.get(gid, OTHER), name=s_.name(evo.lp_id), unit=q.unit, first=quantities.fmt(q, o["first"].v),
                         best=("%s (%d)" % (quantities.fmt(q, o["best"].v), o["best"].idx)) if o["best"] is not None else "-", last=quantities.fmt(q, o["last"].v),
                         delta=num(o["delta"], q.dec, True), verdict=o["verdict"], verdict_txt=quantities.VERDICT_TEXT.get(o["verdict"], "")))
    order = [g[0] for g in assess.GROUPS] + ["_other"]
    rows.sort(key=lambda r: order.index(r["gid"]) if r["gid"] in order else 999)      # stable: within a group the order of the quantities stays
    return rows


def parse_date(text):
    """Date from a filter field: "" → "", "2026-11-28" or "28.11.2026" → "2026-11-28". An invalid text raises ValueError."""
    t = str(text or "").strip()
    if not t:
        return ""
    for f in ("%Y-%m-%d", "%d.%m.%Y", "%d. %m. %Y", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(t, f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(tl("I did not recognise the date “%s” - enter e.g. 2026-11-28 or 28.11.2026.") % t)


def _overview_section(flow, evo):
    flow.heading(tl("Overall progress: first → last measurement"))
    rows_ = overview_rows(evo)
    if not rows_:
        flow.para(tl("At least two measurements of the same quantity are needed for the progress - there are none yet."), size=9)
        return
    b, w, s = evo.counts()
    flow.para(tl("From the first to the last measurement: better %d, worse %d, without a significant change %d quantities. “Best” = the best value over the whole period (the measurement number in brackets).") % (b, w, s),
              size=8.6, bold=True, gap=0.05)
    rows, cur = [], None
    for r in rows_:
        if r["gid"] != cur:
            cur = r["gid"]
            rows.append(dict(group=r["gname"], sub=""))
        bg, fg = quantities.VERDICT_COLORS.get(r["verdict"], (None, "#444444"))
        rows.append([r["name"], r["unit"], r["first"], r["best"], r["last"], dict(t=r["delta"], bg=bg, color=fg, bold=True),
                     dict(t=r["verdict_txt"], bg=bg, color=fg, bold=r["verdict"] in ("better", "worse"))])
    flow.table([(tl("Quantity"), 2.6, "l"), (tl("Unit"), 0.5, "l"), (tl("First"), 0.72, "r"), (tl("Best (#)"), 1.05, "r"), (tl("Last"), 0.75, "r"), (tl("Change"), 0.7, "r"), ("", 0.75, "c")], rows, size=7.8)


def _track_tables(flow, evo, per=5):
    flow.heading(tl("Tables of measured quantities over time (by tracks)"))
    if not evo.series:
        flow.para(tl("There are no numeric values in the history."), size=9)
        return
    flow.para(tl("Cell colour = change relative to the previous measurement in the same table: green better, red worse, grey unchanged (within the measurement noise). ") + priority.legend(),
              size=7.8, color="#666666", gap=0.05)
    tracks = {}
    for s in evo.series:
        tracks.setdefault((s.track_no, s.side), []).append(s)
    sess = {s["idx"]: s for s in evo.sessions}
    for (no, side), ser in sorted(tracks.items()):
        flow.para("%s%s" % (cmptable.track_title(evo.lp_id, no), (" - " + side) if side else ""), size=9.2, bold=True, gap=0.03)
        for k in range(0, len(ser), per):
            chunk = ser[k:k + per]
            idxs = sorted({p.idx for s in chunk for p in s.pts})
            w = (7.07 - 1.78) / len(chunk)
            cols = [("#", 0.38, "r"), (tl("Measurement time"), 1.4, "l")] + [("%s%s [%s]" % (priority.mark(s.qkey), short(s.qkey), s.q.unit) if s.q.unit else priority.mark(s.qkey) + short(s.qkey), w, "r") for s in chunk]
            rows = []
            prev = {}
            for i in idxs:
                row = [str(i), sess[i]["start"][:16]]
                for s in chunk:
                    p = next((p for p in s.pts if p.idx == i), None)
                    if p is None:
                        row.append("-")
                        continue
                    pv = prev.get(id(s))
                    cell = dict(t=quantities.fmt(s.q, p.v), bold=False)
                    if pv is not None:
                        _d, v = quantities.judge(s.q, p.v, pv)
                        bg, fg = quantities.VERDICT_COLORS.get(v, (None, "#444444"))
                        cell.update(bg=bg, color=fg)
                    prev[id(s)] = p.v
                    row.append(cell)
                rows.append(row)
            flow.table(cols, rows, size=7.4)
            flow.y -= 0.06


def figures(evo, x_mode="order"):
    """All pages of the report of the development (Figure): header and list of measurements, overview, graphs, tables by tracks. x_mode: "order" (order of the measurements, default) | "time" (real time)."""
    running = tl("Setup progress - %s") % get_lp(evo.lp_id).short
    flow = _flow_header(evo, running)
    _sessions_section(flow, evo)
    _focus_section(flow, evo)
    _summary_section(flow, evo)
    _overview_section(flow, evo)
    figs = list(flow.figs)
    if len(evo.sessions) >= 2:
        gp = graph_pages(evo, x_mode)
        figs += gp
        if not gp:
            flow.para(tl("Graphs: no quantity has at least two measurements."), size=8.6, color="#666666")
    from .report import Flow
    fl2 = Flow(running=running)                                 # tables start on a new page
    _track_tables(fl2, evo)
    figs += fl2.figs
    n = len(figs)
    for i, f in enumerate(figs, 1):
        f.text(0.5, 0.025, tl("%s %s · setup progress, page %d/%d") % (APP_NAME, __version__, i, n), fontsize=7, color="#888888", ha="center")
    return figs


def save_pdf(evo, path, x_mode="order"):
    from .report import save_pdf as _save
    figs = figures(evo, x_mode)
    _save(figs, path)
    return len(figs)
