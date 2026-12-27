"""Tables of measured quantities with the change relative to the previous measurement:
  - after the summary of the PDF of an LP side (each track: before / now / change, green = better, red = worse),
  - comparison of any two historical measurements (the window “Compare measurements” and the PDF from it).

A measurement (session) = history records from one analysis of the same file and LP side (the tracks of one analysis have times within minutes of each other)."""
from .i18n import tl, tl_side
import datetime
import os

from . import __version__, APP_NAME, history, quantities, assess, xtalk, priority
from .catalog import get_lp, get_track
from .analyzers.common import num

GAP_MIN = 20.0                     # a larger gap between the times of records of the same recording = a new measurement
COMBINE_H = 12.0                   # sides of the same LP evaluated within this number of hours one after another are also offered as one measurement “both sides”
TS_FMT = "%Y-%m-%d %H:%M:%S"

# table columns: quantity, unit, before, now, change, evaluation (widths in inches; sum = 7.07 = page width without margins)
def columns(before=tl("Before"), now=tl("Now")):
    return [(tl("Quantity"), 2.62, "l"), (tl("Unit"), 0.55, "l"), (before, 0.95, "r"), (now, 0.95, "r"), (tl("Change"), 1.05, "r"), (tl("Evaluation"), 0.95, "c")]


def _parse(ts):
    try:
        return datetime.datetime.strptime(str(ts), TS_FMT)
    except Exception:
        return None


# ---------------------------------------------------------------- measurements (sessions) from the history
def group_records(recs, lp_id=None, gap_min=GAP_MIN, combine=True):
    """Groups the history records into measurements: [dict(lp, file, side, stretch, start, end, recs={track key: record})], the newest measurement first.

    A new measurement starts when the same track in a file/side appears again (a repeated analysis) or when the gap since the last record is > gap_min minutes.
    With `combine` the joint measurements “both sides” are added to the individual sides (see `combine_sessions`)."""
    items = []
    for r in recs:
        t = _parse(r.get("ts"))
        if t is None or not r.get("track") or (lp_id and r.get("lp") != lp_id):
            continue
        items.append((t, r))
    items.sort(key=lambda x: x[0])
    open_, groups = {}, []
    gap = datetime.timedelta(minutes=gap_min)
    for t, r in items:
        k = (r.get("lp"), r.get("file", ""), r.get("side", "") or "", round(float(r.get("stretch", 1.0)), 3))
        g = open_.get(k)
        if g is None or r["track"] in g["recs"] or t - g["end"] > gap:
            g = dict(lp=r.get("lp"), file=r.get("file", ""), side=r.get("side", "") or "", stretch=float(r.get("stretch", 1.0)), start=r["ts"], end=t, recs={})
            open_[k] = g
            groups.append(g)
        g["recs"][r["track"]] = r
        g["end"] = t
        g["end_ts"] = r["ts"]
    for g in groups:
        # 0.9.11: to older records the derived crosstalk keys are added (the in-phase component, the crosstalk at the ideal azimuth) - on copies, the history on disk stays unchanged
        try:
            g["recs"] = xtalk.enrich_group(g["recs"], g["lp"])
        except Exception:
            pass
    if combine:
        groups = groups + combine_sessions(groups)
    groups.sort(key=lambda g: (g["end"], len(g["recs"])), reverse=True)
    return groups


def combine_sessions(groups, window_h=COMBINE_H):
    """Joint measurements of the whole LP: sides of the same LP (same speed) that were evaluated one after another (gap ≤ window_h hours) and have no track in common
    (side A = tracks 1-10, side B = 11-16 with the Test LP from AP) are also offered as one measurement - so all tracks are compared at once.

    Returns only the new (joined) measurements; the individual sides stay in the list. A joined measurement has `parts` (list of sides) and `combined` = True."""
    by = {}
    for g in groups:
        by.setdefault((g["lp"], round(float(g["stretch"]), 3)), []).append(g)
    window = datetime.timedelta(hours=window_h)
    out = []

    def flush(cur):
        if cur is not None and len(cur) > 1:
            out.append(_merge(cur))

    for lst in by.values():
        lst.sort(key=lambda g: g["start"])
        cur = None
        for g in lst:
            t0 = _parse(g["start"])
            # the sides must differ (by the side description, with a missing description by the file) - otherwise it is a repeated analysis of the same side, not the other side
            if cur is not None and t0 is not None and set(r for p in cur for r in p["recs"]).isdisjoint(g["recs"]) \
                    and _ident(g) not in [_ident(p) for p in cur] and t0 - max(p["end"] for p in cur) <= window:
                cur.append(g)
            else:
                flush(cur)
                cur = [g]
        flush(cur)
    return out


def _ident(g):
    return tl_side(g["side"]) if g["side"] else (tl("file ") + g["file"])


def _merge(parts):
    recs = {}
    for p in parts:
        recs.update(p["recs"])
    files, sides = [], []
    for p in parts:
        f = os.path.basename(p["file"]) or "?"
        if f not in files:
            files.append(f)
        if p["side"] and tl_side(p["side"]) not in sides:
            sides.append(tl_side(p["side"]))
    last = max(parts, key=lambda p: p["end"])
    return dict(lp=parts[0]["lp"], file=" + ".join(files), side=(tl("both sides") if len(parts) == 2 else tl("%d sides") % len(parts)) + (" (%s)" % " + ".join(sides) if sides else ""),
                stretch=parts[0]["stretch"], start=min(p["start"] for p in parts), end=last["end"], end_ts=last["end_ts"], recs=recs, parts=list(parts), combined=True)


def group_label(g):
    """Text of one measurement for the selection: time, side, file, number of tracks, speed and note."""
    n = len(g["recs"])
    bits = [g["start"][:16]]
    if g["side"]:
        bits.append(tl_side(g["side"]))
    if g["stretch"] != 1.0:
        bits.append(tl("45 rpm"))
    bits.append(os.path.basename(g["file"]) or "?")
    bits.append(tl("%d track") % n if n == 1 else (tl("%d tracks", "few") % n if n < 5 else tl("%d tracks") % n))
    from . import histedit
    note = histedit.group_note(g)
    if note:
        bits.append("„%s“" % (note if len(note) <= 40 else note[:39] + "…"))
    return " · ".join(bits)


def track_no(key):
    try:
        return int(str(key).split(":")[1])
    except Exception:
        return 0


def common_tracks(ga, gb):
    """Numbers of the tracks that are in both measurements."""
    return sorted(track_no(k) for k in set(ga["recs"]) & set(gb["recs"]))


def track_title(lp_id, no):
    try:
        return get_track(lp_id, no).title
    except Exception:
        return tl("Track %d") % no


def _rec_line(r):
    return "%s · %s%s" % (r.get("ts", "?"), os.path.basename(r.get("file", "")) or "?", (tl(" · note: ") + r["note"]) if r.get("note") else "")


# ---------------------------------------------------------------- blocks (one block = one track)
def block_from(title, rows, sub=""):
    return dict(title=title, sub=sub, rows=rows, n=quantities.count(rows))


def blocks_compare(ga, gb, only_no=None):
    """Blocks of the comparison of two measurements: A = older (before), B = newer (now). Only the tracks that are in both measurements."""
    out = []
    for no in common_tracks(ga, gb):
        if only_no is not None and no != only_no:
            continue
        key = "%s:%d" % (gb["lp"], no)
        ra, rb = ga["recs"][key], gb["recs"][key]
        rows = quantities.compare_rows(rb.get("key", {}), ra.get("key", {}))
        sub = "A: %s   |   B: %s" % (_rec_line(ra), _rec_line(rb))
        if abs(float(ra.get("stretch", 1.0)) - float(rb.get("stretch", 1.0))) >= 1e-3:
            sub += tl("   |   WARNING: a different rotation speed, the values are not fully comparable")
        out.append(block_from(track_title(gb["lp"], no), rows, sub))
    return out


def _prev_of(res, recs):
    pk = res.primary[0] if res.primary else None
    return history.prev_record(recs, res.track.key, float(getattr(res.audio, "stretch", 1.0)), before_ts=res.created or None, need_key=pk,
                               analyzer=res.track.analyzer, side=res.side_label or "")


def blocks_for_entries(entries, recs, multi_side=False):
    """Blocks for the summary of an LP side: every successfully evaluated track with the values now and in the previous measurement (from the history `recs`)."""
    out = []
    for e in entries:
        res = e.result
        if e.status != "ok" or res is None:
            continue
        cur = quantities.clean(res.key)
        if not cur:
            continue
        prev = _prev_of(res, recs)
        rows = quantities.compare_rows(cur, prev.get("key", {}) if prev else None)
        if not rows:
            continue
        title = ("%s: " % e.side if multi_side and e.side else "") + res.track.title
        if prev:
            sub = tl("Previous measurement: ") + _rec_line(prev)
        else:
            sub = tl("The first measurement of this track in the history - there is nothing to compare with.")
        out.append(block_from(title, rows, sub))
    return out


def changes_for_entries(entries, recs):
    """(tags of the changed parameters, where this is known from) for the summary of a side: from the measurement note and the change of the geometry relative to the previous measurement."""
    pairs = []
    for e in entries:
        res = e.result
        if e.status != "ok" or res is None:
            continue
        prev = _prev_of(res, recs)
        if prev:
            pairs.append((res.user_note, getattr(res, "geom", None), prev.get("geom")))
    return changes_from_pairs(pairs)


def changes_from_pairs(pairs):
    tags, why = [], []
    for note, gc, gp in pairs:
        t, w = assess.detect_change(note, gc, gp)
        for x, y in zip(t, w):
            if x not in tags:
                tags.append(x)
                why.append(y)
    return tags, why


def changes_compare(ga, gb, only_no=None):
    """The same for the comparison of two measurements from the history (A older, B newer)."""
    pairs = []
    for no in common_tracks(ga, gb):
        if only_no is not None and no != only_no:
            continue
        key = "%s:%d" % (gb["lp"], no)
        ra, rb = ga["recs"][key], gb["recs"][key]
        pairs.append((rb.get("note", ""), rb.get("geom"), ra.get("geom")))
    return changes_from_pairs(pairs)


# ---------------------------------------------------------------- rendering into a Flow (PDF)
def table_rows(blocks):
    """Rows for Flow.table: a grouping row with the name of the track and coloured rows of the quantities."""
    rows = []
    for b in blocks:
        nb, nw, ns = b["n"]
        sub = b["sub"]
        if nb or nw or ns:
            sub += tl("   -   better %d, worse %d, unchanged %d") % (nb, nw, ns)
        rows.append(dict(group=b["title"], sub=sub))
        for r in b["rows"]:
            bg, fg = quantities.VERDICT_COLORS.get(r["verdict"], (None, "#444444"))
            word = quantities.VERDICT_TEXT.get(r["verdict"], "")
            tr = priority.tier(r["key"])
            lab = dict(t=priority.mark(r["key"]) + r["label"], bold=(tr == 1), color="#777777" if tr == 3 else "#000000")
            rows.append([lab, r["unit"], dict(t=r["prev_txt"], color="#555555"), dict(t=r["cur_txt"], bold=True),
                         dict(t=r["delta_txt"], bg=bg, color=fg, bold=True), dict(t=word, bg=bg, color=fg, bold=r["verdict"] in ("better", "worse"))])
    return rows


LEGEND = (tl("Green = a change for the better, red = for the worse, grey = a change within the measurement noise. The arrow shows whether the "
             "value increased (▲) or decreased (▼); for quantities without direction (frequencies, recording level) only the difference is "
             "shown. Direction “better”: lower distortion, crosstalk (more negative dB), speed variation and deviations; higher channel "
             "separation and shape agreement; balance, phase and speed deviation closer to zero."))


def add_section(flow, blocks, heading=tl("Measured quantities and the change compared with the previous measurement"), before=tl("Before"), now=tl("Now"), empty_note=""):
    """Adds a heading, a legend and a table to the Flow. Without blocks only a short note."""
    flow.heading(heading)
    if not blocks:
        flow.para(empty_note or tl("No measured quantities are available."), size=9)
        return
    flow.para(LEGEND + " " + priority.legend(), size=7.8, color="#666666", gap=0.06)
    flow.table(columns(before, now), table_rows(blocks))


def compare_figures(ga, gb, blocks, lp_id, assessment=None):
    """PDF of the comparison of two measurements (list of Figures): a header with the description of measurements A and B, the evaluation of the change (if any) and a table."""
    from .report import Flow
    lp = get_lp(lp_id)
    flow = Flow(running=tl("Comparison of measurements - %s") % lp.short)
    flow.title(tl("%s - comparison of two measurements") % APP_NAME)
    flow.para(lp.name, size=12, bold=True, gap=0.08)
    flow.row(tl("Measurement A (older)"), group_label(ga))
    flow.row(tl("Measurement B (newer)"), group_label(gb))
    flow.row(tl("Created"), datetime.datetime.now().strftime(TS_FMT), "%s %s" % (APP_NAME, __version__))
    if assessment is not None:
        assess.add_section(flow, assessment)
    add_section(flow, blocks, heading=tl("Measured quantities: B versus A"), before=tl("A (older)"), now=tl("B (newer)"),
                empty_note=tl("The selected measurements have no track in common."))
    n = len(flow.figs)
    for i, f in enumerate(flow.figs, 1):
        f.text(0.5, 0.025, tl("%s %s · comparison of measurements, page %d/%d") % (APP_NAME, __version__, i, n), fontsize=7, color="#888888", ha="center")
    return flow.figs


def total_counts(blocks):
    b = w = s = 0
    for x in blocks:
        b += x["n"][0]
        w += x["n"][1]
        s += x["n"][2]
    return b, w, s
