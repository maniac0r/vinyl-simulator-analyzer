"""Report of a historical measurement to PDF (since 0.9.0): from the records in the history it assembles a printable report of one measurement - notes, the geometry setup,
overview of the tracks, measured quantities and (if there is a previous measurement) the change relative to it with an evaluation.

The graphs and detailed texts of the original report are not stored in the history (only the numeric values, the state and the note) - they are in the PDF that was made when the recording was analysed
(next to the recording). This report is meant for printing/archiving the course of the tuning and can always be created again with the current notes.
"""
from .i18n import tl, tl_side, localize_numbers
import datetime
import os

from . import __version__, APP_NAME, cmptable, assess, quantities, histedit
from .catalog import get_lp
from .analyzers.common import num

STATE_TXT = {"ok": (tl("OK"), "#17703d"), "warn": (tl("warning"), "#9a5b00"), "bad": (tl("problem"), "#b3261e")}


def prev_group(g, groups):
    """The previous comparable measurement: the same LP, the same speed and the same kind (side / both sides / side with the same description), ended before
    the start of `g`, has a common track; the newest of them. None if there is none."""
    best = None
    own = {id(p) for p in g.get("parts", [])}
    for o in groups:
        if o is g or id(o) in own or o["lp"] != g["lp"] or abs(float(o["stretch"]) - float(g["stretch"])) >= 1e-3:
            continue
        if bool(o.get("combined")) != bool(g.get("combined")) or (not g.get("combined") and (o.get("side") or "") != (g.get("side") or "")):
            continue
        if any(p is g for p in o.get("parts", [])):
            continue
        if str(o["start"]) >= str(g["start"]) or not cmptable.common_tracks(o, g):
            continue
        if best is None or str(o["start"]) > str(best["start"]):
            best = o
    return best


def _geom_line(g):
    gm = next((r["geom"] for r in sorted(g["recs"].values(), key=lambda r: str(r.get("ts", ""))) if r.get("geom")), None)
    if not gm:
        return ""
    names = {"baerwald": tl("Baerwald"), "lofgren_b": tl("Löfgren B (Stevenson/IEC)"), "stevenson": tl("Stevenson"), "custom": tl("custom")}
    bits = [tl("arm %s mm") % num(gm.get("L", 0), 1), tl("base: %s") % names.get(gm.get("preset", ""), gm.get("preset", "?")),
            tl("cartridge rotation %s°") % num(gm.get("rot", 0), 2, True), tl("base shift %s mm") % num(gm.get("slide", 0), 2, True),
            tl("cartridge shift %s mm") % num(gm.get("shift", 0), 2, True)]
    return ", ".join(bits)


def _versions(g):
    return ", ".join(sorted({str(r.get("ver", "?")) for r in g["recs"].values()}))


def _prim_text(r):
    pr = r.get("primary")
    if pr and pr[0] in r.get("key", {}):
        return "%s: %s %s" % (tl(pr[1]), num(r["key"][pr[0]], 3), pr[2])
    return "-"


def track_rows(g):
    """Tracks of the measurement `g` in the order of numbers as a list of rows (for the PDF and the History window): dict(key, no, title, state, state_txt, color, primary, note, time)."""
    out = []
    for k in sorted(g["recs"], key=cmptable.track_no):
        r = g["recs"][k]
        st = STATE_TXT.get(r.get("worst", ""), ("-", "#444444"))
        out.append(dict(key=k, no=cmptable.track_no(k), title=cmptable.track_title(g["lp"], cmptable.track_no(k)), state=r.get("worst", ""), state_txt=st[0],
                        color=st[1], primary=_prim_text(r), note=r.get("note", "") or "", time=(r.get("ts", "") or "")[11:], ts=r.get("ts", "")))
    return out


def suggest_name(g):
    """Proposed name of the PDF: history_<lp>_<date>_<time>.pdf"""
    t = str(g.get("start", "")).replace("-", "").replace(":", "").replace(" ", "_")[:13]
    return "history_%s_%s.pdf" % (g.get("lp", "lp"), t or "measurement")


def figures(g, groups=None, recs=None, with_prev=True):
    """List of pages (matplotlib Figure) of the report of the historical measurement `g` (an element of `cmptable.group_records`).

    groups - all measurements of the same LP (for finding the previous one); without them the history is loaded."""
    from . import history
    from .report import Flow
    recs = history.load() if recs is None else recs
    lp = get_lp(g["lp"])
    if groups is None:
        groups = cmptable.group_records(recs, g["lp"])
    prev = prev_group(g, groups) if with_prev else None
    flow = Flow(running=tl("Historical measurement - %s") % lp.short)
    flow.title(tl("%s - historical measurement") % APP_NAME)
    flow.para(lp.name, size=12, bold=True, gap=0.08)
    flow.row(tl("Measurement"), cmptable.group_label(g))
    end = g.get("end_ts") or g["start"]
    flow.row(tl("Measurement time"), g["start"] if end == g["start"] else "%s - %s" % (g["start"], end[11:] if end[:10] == g["start"][:10] else end))
    flow.row(tl("File"), g["file"] or "?")
    if g.get("side"):
        flow.row(tl("Side of the LP"), tl_side(g["side"]))
    flow.row(tl("Rotation speed during recording"), tl("33⅓ rpm") if abs(g["stretch"] - 1.0) < 1e-3 else tl("45 rpm (evaluated as at 33⅓, ×%s)") % num(g["stretch"], 2))
    flow.row(tl("Program version at the analysis"), _versions(g))
    gl = _geom_line(g)
    if gl:
        flow.row(tl("Tonearm geometry at the measurement"), gl)
    flow.row(tl("Report created"), datetime.datetime.now().strftime(cmptable.TS_FMT), "%s %s" % (APP_NAME, __version__))

    flow.heading(tl("Measurement notes"))
    gn = histedit.group_note(g)
    if gn:
        flow.para(tl("Measurement note: %s") % gn, size=9.5, bold=True, gap=0.05)
    else:
        flow.para(tl("No note was entered for the measurement."), size=9, color="#666666")
    per = [(cmptable.track_no(k), r) for k, r in g["recs"].items() if (r.get("note", "") or "") and (r.get("note", "") or "") != gn]
    for no, r in sorted(per, key=lambda x: x[0]):
        flow.para("%s: %s" % ((tl("Track %d") % no) if no else tl("Needle drop"), r["note"]), bullet=("•", "#1a3d6d"), size=8.8, gap=0.03)
    ed = [r.get("note_edited") for r in g["recs"].values() if r.get("note_edited")]
    if ed:
        flow.para(tl("The note was edited afterwards (last %s).") % max(ed), size=7.8, color="#666666", gap=0.04)

    # overview of the tracks
    flow.heading(tl("Track overview"))
    rows = [[t["title"], dict(t=t["state_txt"], color=t["color"], bold=True), t["primary"], t["time"]] for t in track_rows(g)]
    flow.table([(tl("Track"), 3.1, "l"), (tl("State"), 0.95, "c"), (tl("Main value"), 2.3, "l"), (tl("Time"), 0.72, "r")], rows)

    # change relative to the previous measurement
    cur_blocks = []
    if prev is not None:
        blocks = cmptable.blocks_compare(prev, g)
        if blocks:
            try:
                tags, why = cmptable.changes_compare(prev, g)
                flow.para(tl("Previous measurement: %s") % cmptable.group_label(prev), size=8.6, color="#555555", gap=0.04)
                assessment = assess.evaluate(blocks, tags, why, lp_id=g["lp"], history=recs)
                assess.add_section(flow, assessment)
            except Exception:
                pass
            cmptable.add_section(flow, blocks, heading=tl("Measured quantities: this measurement versus the previous one"), before=tl("Previous"), now=tl("This measurement"))
            cur_blocks = blocks
    if not cur_blocks:
        blocks = []
        for k in sorted(g["recs"], key=cmptable.track_no):
            r = g["recs"][k]
            rr = quantities.compare_rows(r.get("key", {}), None)
            if rr:
                blocks.append(cmptable.block_from(cmptable.track_title(g["lp"], cmptable.track_no(k)), rr,
                                                  tl("There is no previous comparable measurement of this track in the history.") if prev is None else ""))
        flow.heading(tl("Measured quantities"))
        if blocks:
            flow.table([(tl("Quantity"), 4.6, "l"), (tl("Unit"), 0.9, "l"), (tl("Value"), 1.5, "r")], [_value_row(b) for blk in blocks for b in _flat(blk)])
        else:
            flow.para(tl("The records of this measurement contain no numeric quantities."), size=9)

    # stored text values from the report of the track
    any_m = any(r.get("metrics") for r in g["recs"].values())
    if any_m:
        flow.heading(tl("Saved values from the track reports"))
        for k in sorted(g["recs"], key=cmptable.track_no):
            r = g["recs"][k]
            if not r.get("metrics"):
                continue
            flow.para(cmptable.track_title(g["lp"], cmptable.track_no(k)), size=9, bold=True, gap=0.02)
            for nm, v in r["metrics"]:
                flow.row(tl(nm), localize_numbers(v), size=8.0)
    flow.para(tl("Note: the report is compiled from the data saved in the history (numeric values, state, note). The graphs and detailed texts are "
                 "in the original PDF report of the analysis (next to the recording)."), size=7.8, color="#666666")
    n = len(flow.figs)
    for i, f in enumerate(flow.figs, 1):
        f.text(0.5, 0.025, tl("%s %s · historical measurement, page %d/%d") % (APP_NAME, __version__, i, n), fontsize=7, color="#888888", ha="center")
    return flow.figs


def _flat(blk):
    yield dict(group=blk["title"], sub=blk["sub"])
    for r in blk["rows"]:
        yield r


def _value_row(b):
    if isinstance(b, dict) and "group" in b:
        return b
    return [b["label"], b["unit"], dict(t=b["cur_txt"], bold=True)]


def save_pdf(g, path, groups=None, recs=None):
    """Saves the report of the measurement `g` into the PDF `path`."""
    from .report import save_pdf as _save
    figs = figures(g, groups=groups, recs=recs)
    _save(figs, path)
    return len(figs)
