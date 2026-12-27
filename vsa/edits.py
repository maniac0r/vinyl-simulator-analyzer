"""Trace of the signal edits before the analysis (since 0.9.2): what was done to the raw recording before the numbers and graphs were calculated from it.

An analyzer that edits the signal records it via `res.edit(kind, label, text, spans=…, band=…)`. The report then:
  • in the part “Signal edits before the analysis” lists every edit in a full sentence (and if nothing was edited, says so too),
  • at every analysis graph shows with a small grey badge (top right above the graph) what processed data the graph was made from,
  • in the graphs of the waveform and the spectrogram (which are always raw) it lightly greys out the omitted parts and marks with a dashed line the band in which the analysis was done.

Kinds (kind):
  window    - selection of the analysed section (added automatically from `res.window`; edges without a signal and transients are not analysed)
  skip      - an omitted time section inside the window (e.g. the reverberation after an impact, the edges when measuring the speed variation)
  mask      - omitted individual places (isolated “teeth” in the response, crackles)
  band      - the signal was filtered into a band (band-pass/low-pass)
  subtract  - a component was subtracted from the result (groove noise with the THD, eccentricity with the speed variation)
  smooth    - the curves were smoothed (median, 1/6 octave)
  resample  - resampling (oversampling of the edges, decimation)
  flip      - inverted polarity of a channel
  stretch   - 45 rpm: time stretched and level adjusted
  scope     - (since 0.9.5) from which part of the recording a SEPARATE result was calculated (e.g. noise and hum from the silence before the impact); only in the sentence in the report, not in the badges of the graphs
"""
from .i18n import tl, dec
from .model import Edit

BADGE_MAX = 3
SUBTLE = "#8a8f98"
MARK = "#9aa0a6"


def to_dict(e):
    return dict(kind=e.kind, label=e.label, text=e.text, spans=[[float(a), float(b)] for a, b in e.spans], band=(list(e.band) if e.band else None))


def from_dict(d):
    return Edit(kind=d.get("kind", ""), label=d.get("label", ""), text=d.get("text", ""), spans=[tuple(map(float, s)) for s in d.get("spans", [])],
                band=(tuple(map(float, d["band"])) if d.get("band") else None))


def _num(v, nd=1):
    return dec("%.*f" % (nd, v))


def window_edit(res):
    """Selection of the analysed section from a cut: an Edit (kind="window") with the omitted edges, or None if the whole cut was analysed."""
    a = res.audio
    try:
        dur = float(a.duration)
    except Exception:
        return None
    w0, w1 = float(res.window[0]), float(res.window[1])
    if dur <= 0 or w1 <= w0:
        return None
    spans = [(s0, s1) for s0, s1 in ((0.0, w0), (w1, dur)) if s1 - s0 >= max(0.05, 0.004 * dur)]
    if not spans:
        return None
    return Edit("window", tl("edges omitted"),
                tl("Analysed section %s-%s s of the %s s clip; the rest (edges without signal, run-in and run-out, crackles at the stylus drop and lift) was not analysed.") % (
                    _num(w0), _num(w1), _num(dur)), spans=spans)


def all_edits(res):
    w = window_edit(res)
    return ([w] if w else []) + list(getattr(res, "edits", []))


def badge_text(res, raw=False):
    """Text of the badge at a graph: “raw signal” or “processed: …” (short names of the edits that change the signal); empty if nothing was edited."""
    if raw:
        return tl("raw signal")
    labels = []
    for e in getattr(res, "edits", []):
        if e.kind not in ("window", "scope") and e.label and e.label not in labels:
            labels.append(e.label)
    if not labels:
        return ""
    s = " · ".join(labels[:BADGE_MAX])
    return tl("processed: %s%s") % (s, " …" if len(labels) > BADGE_MAX else "")


def add_badge(ax, text, title_lines=1):
    """A small grey badge at the top right above the graph, one line above the heading (it does not interfere with the data or the heading)."""
    if text:
        ax.annotate(text, xy=(1.0, 1.0), xycoords="axes fraction", xytext=(0, 3.0 + 10.6 * max(1, int(title_lines))), textcoords="offset points",
                    ha="right", va="bottom", fontsize=5.6, color=SUBTLE, style="italic", annotation_clip=False)


def draw_spans(ax, res, dark=False):
    """Light grey bands in the waveform graph: omitted edges (window), omitted sections (skip) and places (mask). Other edits (band, …) have no time.
    `dark=True` for a dark background (spectrogram): white, very translucent bands."""
    col = "white" if dark else MARK
    for e in all_edits(res):
        for a, b in e.spans:
            if e.kind == "window":
                ax.axvspan(a, b, color=col, alpha=0.10 if dark else 0.16, lw=0, zorder=3 if dark else 0)
            else:
                ax.axvspan(a, b, facecolor="none", edgecolor=col, hatch="////", alpha=0.35 if dark else 0.55, lw=0, zorder=3 if dark else 0)


def draw_bands(ax, res, fmin, fmax):
    """Dashed lines on the spectrogram: the limits of the band in which the analysis was done (only if narrower than the displayed axis)."""
    seen = set()
    for e in getattr(res, "edits", []):
        if e.kind != "band" or not e.band:
            continue
        lo, hi = e.band
        for f in (lo, hi):
            if f is None or f <= fmin * 1.02 or f >= fmax * 0.98 or round(f, 3) in seen:
                continue
            seen.add(round(f, 3))
            ax.axhline(f, color="white", lw=0.5, ls=(0, (2, 3)), alpha=0.65)
        if lo and lo > fmin * 1.02:
            ax.text(0.005, lo, tl(" analysis band"), transform=ax.get_yaxis_transform(), fontsize=5, color="white", alpha=0.8, va="bottom")


def add_section(flow, res):
    """The part of the report “Signal edits before the analysis”."""
    eds = all_edits(res)
    flow.heading(tl("Signal adjustments before the analysis"))
    ed_real = [e for e in eds if e.kind != "window"]
    if ed_real:
        flow.para(tl("The graphs of the course and the spectrogram on the following pages show the RAW recording; grey bands in them mark the omitted "
                     "parts and dashed lines the band in which the analysis was done. In the analysis graphs a grey badge “processed: …” is at the top "
                     "right."), size=8.0, color="#666666", gap=0.03)
    else:
        flow.para(tl("Apart from the selection of the analysed section the signal was not modified (no filtering, no masking of crackles, no noise subtraction) - the numbers and graphs come from the raw recording."),
                  size=8.6, gap=0.04)
    for e in eds:
        flow.para(e.text, bullet=("◦", SUBTLE), size=8.4, color="#444444", gap=0.04)
