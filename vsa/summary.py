"""Summary report of the analysis of a whole LP side (sides): the map of the recording, the overview of tracks, the most important findings, LP defects."""
from .i18n import tl, is_note
import os
import numpy as np

from . import __version__, APP_NAME
from .catalog import get_lp
from .report import Flow, LEVEL_STYLE, PAGE_W, PAGE_H, MARGIN_X, _mmss
from .analyzers.common import num, style_ax
from .sides import FRAME_S
from . import crosscheck, history, cmptable, geometry, assess, priority
import re

STATUS_COL = {"ok": "#2a9d57", "warn": "#d98200", "bad": "#d1342f", "missing": "#aaaaaa", "error": "#d1342f"}


def entry_level(e):
    """ok | warn | bad | missing | error."""
    if e.status != "ok" or e.result is None:
        return e.status
    lv = "ok"
    for f in e.result.findings:
        if f.level == "bad":
            return "bad"
        if f.level == "warn":
            lv = "warn"
    for lvl, _ in e.result.notes:
        if lvl == "bad":
            return "bad"
    return lv


def _primary_text(res):
    if res and res.primary:
        k, label, unit, _ = res.primary
        v = res.key.get(k)
        if v is not None:
            return "%s: %s %s" % (label, num(float(v), 2), unit)
    return ""


def _first_sentence(t, maxlen=150):
    t = " ".join(str(t).split())
    cut = t.find(". ")
    if 0 < cut < maxlen:
        return t[:cut + 1]
    return t if len(t) <= maxlen else t[:maxlen - 1].rstrip() + "…"


def _rng(v):
    a, b = min(v), max(v)
    return num(a, 2) if num(a, 2) == num(b, 2) else "%s-%s" % (num(a, 2), num(b, 2))


def _side_name(lp_id, side):
    return (tl("side %s (%s)") % (side, "1" if side == "A" else "2")) if lp_id == "ap" else tl("side %s") % side


def _draw_map(ax, label, scan, segments, entries):
    t = scan.t
    ax.plot(t, np.maximum(scan.lvl2, -100.0), color="#444444", lw=0.5)
    lo = float(np.percentile(scan.lvl2, 1)) - 3
    ax.set_ylim(max(lo, -110), float(np.max(scan.lvl2)) + 14)
    ymax = ax.get_ylim()[1]
    used = set()
    for e in entries:
        m = e.match
        if m is None or m.seg is None:
            continue
        z = m.seg
        lv = entry_level(e)
        ax.axvspan(z.a * FRAME_S, z.b * FRAME_S, color=STATUS_COL.get(lv, "#888888"), alpha=0.22, lw=0)
        used.add(id(z))
        ax.text(0.5 * (z.a + z.b) * FRAME_S, ymax - 1.0, "%s%s" % (e.side if len(set(x.side for x in entries)) > 1 else "", "↓" if e.track.no == 0 else e.track.no),
                ha="center", va="top", fontsize=6.5, color=STATUS_COL.get(lv, "#444"), fontweight="bold")
    for z in segments:
        if id(z) not in used:
            ax.axvspan(z.a * FRAME_S, z.b * FRAME_S, color="#bbbbbb", alpha=0.25, lw=0)
    ax.set_xlim(0, t[-1])
    style_ax(ax, tl("Time in the file [s]"), tl("Level [dBFS]"))


# texts replaced by the connection between tracks (otherwise the same would be repeated at every track)
SUPERSEDED = {
    "speed": (tl("Rotation speed"),),
    "balance": (tl("Channel imbalance"),),
}
SUPERSEDED_ACTIONS = {"speed": (tl("Fine-tune the turntable speed"),), "balance": (tl("Equalise the balance"),)}


ECC_PROCEDURES = [
    tl("Dependence on the radius (done automatically if there are at least 4 measurements at different radii): an off-centre LP gives "
       "Δv/v = e/r - the amplitude grows towards the centre of the record; a component from the drive (motor, belt, bearing) is the same "
       "at all radii."),
    tl("Rotating the LP by 90° on the platter (the tool “Eccentricity: comparison of two measurements” in the main window or the command "
       "eccentricity): the component bound to the LP rotates with it, the component bound to the platter/spindle stays in place."),
    tl("Another LP (a regular record with a well-centred hole): if the eccentricity disappears, it was a fault of the original LP; if it stays the same, it is in the turntable."),
    tl("The same LP after cleaning the spindle/clamp disc and checking that the LP sits on the spindle without play (poor seating produces the same symptom as an off-centre hole)."),
    tl("Speed 45 rpm: a component from the belt/motor pulley has a different frequency than the rotation frequency; the eccentricity (both LP and platter) is always exactly at the rotation frequency."),
]


def _norm(t):
    return re.sub(r"[+\-−]?\d+(?:[.,]\d+)?", "#", " ".join(str(t).split()))


def _group_texts(rows):
    """rows = [(order, track number, text)] → grouped by identical text (the numbers are ignored in the comparison):
    [(order, [track numbers], text of the first occurrence)]."""
    groups = {}
    order = []
    for pri, no, txt in rows:
        k = (pri, _norm(txt))
        if k not in groups:
            groups[k] = [pri, [], txt]
            order.append(k)
        if no not in groups[k][1]:
            groups[k][1].append(no)
    return [tuple(groups[k]) for k in order]


def _tracks_label(nos):
    nos = sorted(nos)
    return (tl("Track %s") if len(nos) == 1 else tl("Tracks %s")) % ", ".join(str(n) for n in nos)


def _draw_geometry(ax, data):
    """A δ(r) graph: the entered setup (target), the measured δ at the radius of the IMD track (with a sign according to the most probable determination and the alternative)
    and two possible causes of the deviation - a rotation of the cartridge, or the position of the arm base (both pass through the measured point and differ at the other radii)."""
    from .analyzers.common import COL_L, COL_R, COL_S, COL_K
    L, d, b = data["geom"]
    r = np.linspace(geometry.R_IN_MM - 6, geometry.R_OUT_MM + 2, 300)
    ax.axhline(0, color="#888888", lw=0.8)
    ax.axvspan(geometry.R_IN_MM, geometry.R_OUT_MM, color="#eeeeee", alpha=0.6, lw=0)
    ax.plot(r, geometry.tae_deg(r, L, d, b), color=COL_K, lw=1.6, label=tl("entered setup (goal)"))
    r0, sig = data["r_mm"], data["sig"]
    dsel = data.get("delta", data["pred"])
    ax.errorbar([r0], [dsel], yerr=[sig], xerr=[5.0], fmt="o", color=COL_R, capsize=3, ms=6, label=tl("measured from Track 9"), zorder=5)
    if not data.get("clear"):
        ax.errorbar([r0], [-dsel], yerr=[sig], xerr=[5.0], fmt="o", mfc="white", color=COL_R, capsize=3, ms=6, alpha=0.7, label=tl("measured - opposite sign"), zorder=4)
    opts = data.get("opts")
    if opts:
        dd = data["diff"]
        ax.plot(r, geometry.tae_deg(r, L, d, b) + dd, color=COL_L, lw=1.0, ls="--", label=tl("real state if it is a rotation of the cartridge"))
        sl = opts["slide_mm"]
        if np.isfinite(sl) and abs(sl) < 15:
            ax.plot(r, geometry.tae_deg(r, L, d - sl, b), color=COL_S, lw=1.0, ls=":", label=tl("real state if it is the position of the arm base"))
    ax.set_xlim(r[0], r[-1])
    lim = max(3.0, float(np.ceil(abs(dsel) + sig + 0.8)))
    ax.set_ylim(-lim, lim)
    ax.legend(fontsize=6.3, loc=("upper center" if dsel < 0.5 else "lower center"), ncol=2, framealpha=0.85)      # the legend away from the measured point
    style_ax(ax, tl("Groove radius [mm]  (grey band = groove of a 12\" LP)"), tl("Tangential error δ [°]"))


def build_summary(run, setup):
    lp = get_lp(run.lp_id)
    running = tl("Summary - %s - %s") % (lp.short, ", ".join(_side_name(run.lp_id, s) for s in run.sides))
    flow = Flow(running=running)
    flow.title(tl("%s - summary report of the LP side") % APP_NAME)
    flow.para("%s - %s" % (lp.name, ", ".join(_side_name(run.lp_id, s) for s in run.sides)), size=12, bold=True, gap=0.1)
    for p in run.files:
        flow.row(tl("File"), os.path.basename(p), p)
    flow.row(tl("Date and time of the analysis"), run.created, tl("analysis duration %s s") % num(run.seconds, 0))
    flow.row(tl("Program version"), "%s %s" % (APP_NAME, __version__))
    s = setup
    parts = []
    if s.arm_name or s.arm_eff_length_mm:
        parts.append((tl("arm %s") % s.arm_name).strip())
    parts.append((tl("cartridge %s %s") % (s.cart_name, s.cart_type)).replace("  ", " ").strip())
    parts.append(tl("%s rpm%s") % (num(s.rpm, 2), tl(" (evaluated as at 33⅓)") if s.stretch != 1.0 else ""))
    if s.vtf_set_g:
        parts.append(tl("VTF %s g") % num(s.vtf_set_g, 2))
    acc = s.accessory_label() if hasattr(s, "accessory_label") else ""
    if acc:
        parts.append(acc)
    flow.row(tl("Setup (entered by the user)"), ", ".join(parts))

    n_ok = sum(1 for e in run.entries if entry_level(e) == "ok")
    n_warn = sum(1 for e in run.entries if entry_level(e) == "warn")
    n_bad = sum(1 for e in run.entries if entry_level(e) in ("bad", "error"))
    n_miss = sum(1 for e in run.entries if e.status == "missing")
    flow.heading(tl("Overall impression"))
    flow.para(tl("Tracks: %d (OK %d, with a warning %d, with a problem %d, not found %d).") %
              (len(run.entries), n_ok, n_warn, n_bad, n_miss), size=9.5, bold=True)
    for lv, t in run.messages:
        flow.para(t, bullet=LEVEL_STYLE.get(lv, LEVEL_STYLE["info"]), size=8.8, gap=0.04)

    try:
        items_f = priority.focus_items(priority.values_from_entries(run.entries))
    except Exception:
        items_f = []
    if len(items_f) >= 3:
        flow.heading(tl("What to focus on (influence of the quantities on the sound)"))
        for it in items_f:
            flow.para(it["text"], bullet=LEVEL_STYLE.get(it["level"], LEVEL_STYLE["info"]), size=8.8, bold=it["bold"], gap=0.04)

    flow.heading(tl("Map of the recording"))
    flow.para(tl("Green = OK, orange = warning, red = problem, grey = unassigned section. The numbers are track numbers, ↓ = needle drop."), size=8.0, color="#666666", gap=0.02)
    for label, scan, segs, ents, sd in run.maps:
        flow.para(label, size=8.3, color="#666666", gap=0.0)
        flow.plot(1.45, lambda ax, scan=scan, segs=segs, ents=ents, label=label: _draw_map(ax, label, scan, segs, ents), left=0.09)

    flow.heading(tl("Track overview"))
    for e in run.entries:
        lv = entry_level(e)
        sym = LEVEL_STYLE.get(lv, ("✗", "#888888"))
        pos = ""
        if e.match is not None and e.match.seg is not None:
            pos = " [%s-%s]" % (_mmss(e.match.i0 / max(e.fs, 1)), _mmss(e.match.i1 / max(e.fs, 1)))
        head = "%s%s" % ("%s: " % e.side if len(set(x.side for x in run.entries)) > 1 else "", e.track.title)
        if e.status == "missing":
            sk = getattr(e.match, "skip", None) if e.match is not None else None
            if sk:
                um = e.match.ex.get("um", 0)
                beyond = setup.trackability_um > 0 and um > setup.trackability_um
                scan_ = next((mp[1] for mp in run.maps if e in mp[3]), None)
                txt = (tl("%s - the stylus jumped out of the groove: in the place of the track there is only a short section of signal (%s s at %s), then silence. The cartridge does not track the level of %g µm%s.") % (
                    head, num(sk["dur_s"], 1), _mmss(sk["a"] * scan_.frame / max(e.fs, 1)) if scan_ is not None else "?", um,
                    tl(" (above the specified ability of %g µm - expected)") % setup.trackability_um if beyond else ""))
                flow.para(txt, bullet=(LEVEL_STYLE["info"] if beyond else LEVEL_STYLE["bad"]), size=8.6, gap=0.03)
                continue
            txt = tl("%s - not found in the recording.") % head
            flow.para(txt, bullet=("✗", "#999999"), size=8.6, gap=0.03)
            continue
        if e.status == "error":
            flow.para(tl("%s%s - the analysis failed: %s") % (head, pos, e.error), bullet=sym, size=8.6, gap=0.03)
            continue
        res = e.result
        top = next((f.text for f in res.findings if f.level in ("bad", "warn")), None) or next((f.text for f in res.findings if f.level == "ok"), "")
        if not top and res.key.get("beyond_spec_fail"):
            # tracking above the stated ability of the cartridge: the failure is expected, but it must not look like “everything is fine” - a neutral icon and an explanation
            top = tl("The level is above the specified ability of the cartridge (%g µm) - the failure is expected; details are on the track page.") % setup.trackability_um
            sym = LEVEL_STYLE["info"]
        pr = _primary_text(res)
        flow.para("%s%s - %s%s" % (head, pos, (pr + ". ") if pr else "", _first_sentence(top)), bullet=sym, size=8.6, gap=0.03)

    # connections between tracks
    items = crosscheck.cross_items(run, setup)
    topics = set(it.topic for it in items)
    flow.heading(tl("Relations between tracks (a check from several measurements)"))
    if not items:
        flow.para(tl("No check across the tracks could be made from the measured tracks (too few tone tracks)."), size=9)
    for it in items:
        flow.para("%s [%s]" % (it.text, _tracks_label(it.tracks)), bullet=LEVEL_STYLE.get(it.level, LEVEL_STYLE["info"]), size=8.6, gap=0.05)
        if it.topic == "geometry" and it.data.get("geom") and it.data.get("r_mm"):
            flow.plot(1.7, lambda ax, dt=it.data: _draw_geometry(ax, dt), left=0.09)

    # the most important findings (the same findings from several tracks are merged)
    sup = tuple(p for tp in topics for p in SUPERSEDED.get(tp, ()))
    rows = []
    for e in run.entries:
        if e.status != "ok" or e.result is None:
            continue
        for f in e.result.findings:
            if f.level in ("bad", "warn") and not (sup and f.text.startswith(sup)):
                rows.append((0 if f.level == "bad" else 1, e.track.no, f.text))
    flow.heading(tl("The most important findings"))
    grp = _group_texts(rows)
    if not grp:
        flow.para(tl("No problems or warnings were found."), size=9)
    for pri, nos, txt in sorted(grp, key=lambda z: (z[0], min(z[1])))[:30]:
        flow.para("%s: %s" % (_tracks_label(nos), txt), bullet=LEVEL_STYLE["bad" if pri == 0 else "warn"], size=8.6, gap=0.04)

    # recommendations
    flow.heading(tl("What to fine-tune and how (summary from all tracks)"))
    acts = []
    for it in items:
        for a_ in it.actions:
            acts.append((it.tracks, a_))
    supa = tuple(p for tp in topics for p in SUPERSEDED_ACTIONS.get(tp, ()))
    rows_a = []
    for e in run.entries:
        if e.status != "ok" or e.result is None:
            continue
        for a_ in e.result.actions:
            if is_note(a_) or (supa and a_.startswith(supa)):
                continue
            rows_a.append((0, e.track.no, a_))
    for _, nos, a_ in _group_texts(rows_a):
        acts.append((nos, a_))
    if not acts:
        flow.para(tl("No intervention is needed - the measured values are fine."), size=9)
    seen = set()
    k = 0
    for nos, a_ in acts:
        key = a_[:60]
        if key in seen:
            continue
        seen.add(key)
        k += 1
        if k > 25:
            break
        flow.para("(%s) %s" % (_tracks_label(nos), a_), bullet=("%d." % k, "#1a3d6d"), size=8.6, gap=0.04)
    # what to measure again after the adjustment: only the tracks needed for the parameters for which a warning was found (not the whole recording)
    try:
        from . import guide
        probs = guide.problem_params(run.entries)
        if probs:
            flow.para(tl("What to measure again after the adjustment (part of the LP is enough, not the whole recording; order according to the recommended tuning):"), size=8.8, bold=True, gap=0.03)
            for pid, nos in probs[:5]:
                pl = guide.recheck_after([pid], run.lp_id)
                if pl.items:
                    flow.para(tl("%s (found in %s): %s") % (guide.PARAM_BY_ID[pid].short, _tracks_label(nos), guide.plan_short(pl)), bullet=("▸", "#1a3d6d"), size=8.4, gap=0.03)
            if len(probs) > 1:
                pl = guide.recheck_after([p for p, _ in probs], run.lp_id)
                flow.para(tl("If you change all these parameters at once: %s") % guide.plan_short(pl), bullet=("▸", "#1a3d6d"), size=8.4, gap=0.03)
    except Exception:
        pass

    # LP errors
    ecc = [(e.track.no, e.result.key["ecc_pct"], e.result.key.get("ecc_mm", 0.0)) for e in run.entries
           if e.status == "ok" and e.result is not None and e.result.key.get("ecc_detected")]
    warp = [(e.track.no, e.result.key.get("warp_ver_dbfs", 0.0)) for e in run.entries
            if e.status == "ok" and e.result is not None and e.result.key.get("warp_detected")]
    per = [e.track.no for e in run.entries if e.status == "ok" and e.result is not None and e.result.key.get("bad_periodic")]
    flow.heading(tl("Faults of the test LP itself (not of the turntable setup)"))
    if not (ecc or warp or per):
        flow.para(tl("Eccentricity, warp and periodic tracking failures did not show up unambiguously in the measured tracks."), size=9)
    if ecc:
        flow.para(tl("Eccentricity (off-centre of the groove centre): detected in %d tracks, peak of the speed variation %s %% (≈ %s mm). In the W&F "
                     "this component was subtracted.") % (len(ecc), _rng([x[1] for x in ecc]), num(float(np.mean([x[2] for x in ecc])), 1)),
                  bullet=LEVEL_STYLE["info"], size=8.8)
        ecc_it = next((it for it in items if it.topic == "ecc"), None)
        flow.para(ecc_it.text if ecc_it else tl("The ratio of the amplitude to the radius could not be evaluated (too few tone tracks at different radii)."),
                  bullet=LEVEL_STYLE["info"], size=8.8)
        flow.para(tl("How to tell an off-centre LP from a turntable fault (platter/spindle/bearing/motor):"), size=8.6, bold=True, gap=0.02)
        for t in ECC_PROCEDURES:
            flow.para(t, bullet=("•", "#1a3d6d"), size=8.4, gap=0.02)
    if warp:
        flow.para(tl("LP warp: vertical oscillations with the period of the rotation detected in tracks %s.") % ", ".join(str(w[0]) for w in warp),
                  bullet=LEVEL_STYLE["info"], size=8.8)
    if per:
        flow.para(tl("Tracking failures repeat with the period of the rotation in tracks %s - it is a place of damage/warp on the circumference of the LP.") % ", ".join(str(p) for p in per),
                  bullet=LEVEL_STYLE["info"], size=8.8)
    # a table of measured quantities: now × before (the previous measurement of the same track from the history), green = better, red = worse
    try:
        recs = history.load()
        blocks = cmptable.blocks_for_entries(run.entries, recs, multi_side=len(set(x.side for x in run.entries)) > 1)
    except Exception:
        blocks = []
    tb, tw, ts_ = cmptable.total_counts(blocks)
    cmptable.add_section(flow, blocks, empty_note=tl("No numeric values could be obtained from any track."))
    if blocks and (tb or tw or ts_):
        flow.para(tl("In total compared with the previous measurements: better %d, worse %d, without a significant change %d.") % (tb, tw, ts_), size=8.8, bold=True, gap=0.05)
    if blocks and (tb or tw):
        try:
            tags, why = cmptable.changes_for_entries(run.entries, recs)
            assess.add_section(flow, assess.evaluate(blocks, tags, why, lp_id=run.lp_id, history=recs))
        except Exception:
            pass
    flow.para(tl("Details for each track are in the following parts of the report."), size=8.6, color="#666666")
    n = len(flow.figs)
    for i, f in enumerate(flow.figs, 1):
        f.text(0.5, 0.025, tl("%s %s · %s · summary, page %d/%d") % (APP_NAME, __version__, run.created, i, n), fontsize=7, color="#888888", ha="center")
    return flow.figs
