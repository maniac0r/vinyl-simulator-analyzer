"""Evaluation of a change of the setup (EXTRA): all improvements and deteriorations together, not quantity by quantity.

After a single change (azimuth, VTA, tracking force, anti-skating, arm geometry…) some quantities improve and others get worse. This module:
  1. groups the quantities into groups according to what affects what (azimuth/crosstalk, VTA/IMD, arm geometry, groove tracking, response, …),
  2. from the size of the change relative to the measurement noise and from the closeness to the limits of “within the norm” makes a group score (−1 … +1),
  3. from the weighted sum determines whether the change proved good overall (keep), made things worse (revert) or is mixed,
  4. according to the known relations between the parameters (VTA ⇄ azimuth, geometry ⇄ anti-skating, tracking force ⇄ response …) explains why something got worse and proposes the next step.

What was changed is taken from what the user entered (selection in the comparison window, the measurement note, a change of geometry in the Setup); if nothing was entered,
it is estimated from which group moved the most (and it is stated that this is an estimate).
The rules of the relations are general knowledge about turntables, not a proof from the measurement - they are worded as “probably” and “check”."""
from .i18n import tl, lang, src, PERIOD
import math
import re

import numpy as np

from . import quantities
from .analyzers.common import num

# ---------------------------------------------------------------- groups of quantities
GROUPS = [
    # id, name, weight, the parameter by which it is tuned, quantities
    ("azimut", tl("Azimuth and crosstalk"), 1.0, tl("azimuth (Track 2, 3 and 14)"), ["xtalk_db", "azim_deg_abs", "azim_diff_db", "cancel_db", "phase_vert_deg"]),
    ("vta", tl("VTA / SRA (IMD amplitude component)"), 1.0, tl("VTA - arm height (Track 9)"), ["imd_am_pct", "imd_pct", "imd_worst_pct", "vert_60", "vert_4"]),
    ("geometria", tl("Tonearm geometry (tangential error)"), 1.0, tl("geometry - cartridge rotation / micrometer (Track 9 + Track 1)"), ["tae_dev_deg"]),
    ("sledovanie", tl("Groove tracking (tracking force, anti-skating)"), 1.0, tl("tracking force and anti-skating (Track 11 and the tracking tracks)"),
     ["onset_diff_abs", "bad_frac_pct", "bad_frac_L", "bad_frac_R", "thdn_top_L", "thdn_top_R"]),
    ("odozva", tl("Frequency response and load"), 0.7, tl("cartridge load (R, C) and cable (Track 5, 6, 7)"),
     ["dev_max_db", "bal_spread_db", "sep_mid_db", "hf_peak_db", "res_peak_db", "cmp_err_abs"]),
    ("rezonancia", tl("Tonearm resonance (needle drop)"), 0.3, tl("arm mass, cartridge compliance, damping (needle drop)"), ["nd_q", "nd_decay20_s", "nd_settle_s", "nd_bounces"]),
    ("tony", tl("Tone distortion"), 0.6, tl("VTA, tracking force, stylus cleanliness (Track 1, 4, 8)"), ["thd_pct", "thdn_pct"]),
    ("balans", tl("Channel balance and square wave"), 0.5, tl("balance on the preamp/ADC; load (Track 1, Ortofon square wave)"),
     ["balance_abs", "phase_deg", "sq_corr", "sq_delay_us", "sq_over_L", "sq_over_R", "sq_rise_L", "sq_rise_R"]),
    ("rychlost", tl("Speed and speed variation"), 0.4, tl("speed, belt, motor (Track 10)"), ["speed_err_pct", "wrms_pct", "wrms_masked_pct", "wf_unw_pct", "wow_pct", "flutter_pct"]),
    ("sum", tl("Noise and LP faults"), 0.15, tl("condition of the LP, cleanliness, grounding"), ["purity_db", "rms_L", "rms_R", "rms_Lateral", "rms_Vertical", "hum_n", "nd_hum_excess_db", "ecc_pct", "ecc_mm", "warp_ver_dbfs"]),
]
GROUP_BY_ID = {g[0]: g for g in GROUPS}
# groups that are tuned by the cartridge and the arm; the others (resonance = needle drop, speed = motor/belt, noise = condition of the LP) do not decide whether the change of the setup was good
# (since 0.9.11: their change between two measurements is mostly the placing of the LP / a hand / noise, not a consequence of the intervention - earlier it “mixed” the verdict)
SETUP_GROUPS = ("azimut", "vta", "geometria", "sledovanie", "odozva", "tony", "balans")
KEY_GROUP = {k: g[0] for g in GROUPS for k in g[4]}

# thresholds “within the norm” / “raised” (the same numbers as in the analyzers): (ok, warn, kind) - kind: lower = a smaller value is better, higher, abs = |value|
QUALITY = {
    "xtalk_db": (-22.0, -15.0, "lower"), "azim_deg_abs": (1.0, 2.0, "lower"), "azim_diff_db": (6.0, 12.0, "lower"), "cancel_db": (-22.0, -15.0, "lower"),
    "phase_vert_deg": (3.0, 8.0, "abs"), "balance_abs": (1.2, 2.5, "lower"), "imd_pct": (2.0, 5.0, "lower"), "imd_worst_pct": (2.0, 5.0, "lower"),
    "imd_am_pct": (1.5, 4.0, "lower"), "tae_dev_deg": (0.3, 0.7, "lower"), "thd_pct": (2.0, 5.0, "lower"), "thdn_pct": (2.0, 5.0, "lower"),
    "speed_err_pct": (0.5, 1.5, "abs"), "wrms_pct": (0.15, 0.30, "lower"), "sep_mid_db": (22.0, 15.0, "higher"), "dev_max_db": (1.5, 3.0, "lower"),
    "cmp_err_abs": (1.0, 2.5, "lower"), "bad_frac_pct": (5.0, 20.0, "lower"), "onset_diff_abs": (1.5, 3.0, "lower"),
}
HEADROOM_OK = 0.35            # a change where both before and now are within the norm has only a small weight (practically nothing got worse or better)
SAT = 3.0                     # a change of 3 × the measurement noise = almost the full score of the quantity
THR_KEEP, THR_REVERT = 0.20, -0.20
THR_GROUP = 0.25              # a group has “improved / worsened” at a score ≥ +0.25 / ≤ −0.25
LEVEL_NAME = {"ok": tl("within the norm"), "warn": tl("elevated"), "bad": tl("outside the norm"), None: "-"}
LEVEL_COL = {"ok": ("#dcf1e3", "#17703d"), "warn": ("#fdeccb", "#9a5b00"), "bad": ("#fbdedb", "#b3261e"), None: (None, "#444444")}
TAGS = {"azimut": tl("azimuth"), "vta": tl("VTA / arm height"), "vtf": tl("tracking force (VTF)"), "antiskate": tl("anti-skating"), "geometria": tl("tonearm geometry"),
        "zataz": tl("cartridge load")}
TAG_GROUPS = {"azimut": ["azimut"], "vta": ["vta", "tony"], "vtf": ["sledovanie"], "antiskate": ["sledovanie"], "geometria": ["geometria"], "zataz": ["odozva"]}
GROUP_TAG = {"azimut": "azimut", "vta": "vta", "geometria": "geometria", "sledovanie": "vtf", "odozva": "zataz"}
# groups that a change of a parameter commonly also affects indirectly (coupling): a worsening there is expected and is solved by fine-tuning, not by reverting the change
COUPLED = {"vta": ["azimut"], "azimut": ["vta"], "vtf": ["odozva"], "antiskate": ["azimut"], "geometria": ["sledovanie", "azimut"]}


# ---------------------------------------------------------------- level relative to the thresholds
def level(key, v):
    """"ok" | "warn" | "bad" | None (the quantity has no thresholds)."""
    q = QUALITY.get(key)
    if q is None or v is None:
        return None
    ok, warn, kind = q
    x = abs(v) if kind == "abs" else v
    if kind == "higher":
        return "ok" if x >= ok else ("warn" if x >= warn else "bad")
    return "ok" if x <= ok else ("warn" if x <= warn else "bad")


def _headroom(key, prev, cur):
    lp, lc = level(key, prev), level(key, cur)
    if lp is None:
        return 1.0
    if lp == "ok" and lc == "ok":
        return HEADROOM_OK
    if "bad" in (lp, lc):
        return 1.3
    return 1.0


# ---------------------------------------------------------------- what was changed
# keywords from the measurement note - common to all interface languages (the note may be in any language)
_KW = [("azimut", r"azim|azym|азим|アジマス|方位"),
       ("vta", r"\bvta\b|\bsra\b|výšk|vysk|raise|lower|pilier|stĺpik|stlpik|height|höhe|hoehe|altura|hauteur|altezza|magass|wysoko|висот|visin|višin|височин|高さ|高度|тонарм.*(вниз|вверх)"),
       ("vtf", r"\bvtf\b|prítlak|pritlak|tracking force|auflagekraft|fuerza de apoyo|force d.appui|forza di appoggio|ráfekv|nacisk|притиск|pritisn|sila pritis|針圧|针压|\bg\b"),
       ("antiskate", r"anti|skat|скейт|アンチ|スケーティング|抗侧滑|抗側滑"),
       ("geometria", r"overhang|presah|mounting|ofset|offset|mikrometer|headshell|protraktor|protractor|überhang|voladizo|porte-à-faux|sbalzo|túllóg|zwis|prepust|prepušč|надвес|звис|овърханг|オーバーハング|悬伸"),
       ("zataz", r"záťaž|zataz|\bload\b|kohm|kω|\bpf\b|kábel|kabel|belast|carga|charge|carico|terhel|obciąż|obciaz|навантаж|opterec|obremen|натоварв|負荷|负载|\bohm\b")]


def _f(v):
    try:
        return float(v)
    except Exception:
        return 0.0


def geom_changes(gc, gp):
    """Changes of the geometry between two measurements (snapshots `Setup.geometry_snapshot`): [(text, value)] or []."""
    if not gc or not gp:
        return []
    out = []
    for k, nm, unit in (("rot", tl("cartridge rotation"), "°"), ("slide", tl("tonearm base shift (micrometer)"), " mm"), ("shift", tl("cartridge shift in the headshell"), " mm")):
        d = _f(gc.get(k)) - _f(gp.get(k))
        if abs(d) >= 0.005:
            out.append((nm, d, unit))
    return out


def detect_change(note="", geom_cur=None, geom_prev=None):
    """List of tags (`TAGS`) of the changed parameters and the text of where this is known from: ([tag, …], [text, …])."""
    tags, why = [], []
    ch = geom_changes(geom_cur, geom_prev)
    if ch:
        tags.append("geometria")
        why.append(tl("the geometry was changed in the Setup: ") + ", ".join("%s %s%s" % (nm, num(d, 2, True), u) for nm, d, u in ch))
    low = (note or "").lower()
    for tag, rx in _KW:
        if re.search(rx, low) and tag not in tags:
            tags.append(tag)
            why.append(tl("the measurement note mentions the parameter “%s”") % TAGS[tag])
    return tags, why


# ---------------------------------------------------------------- score
def _row_score(r):
    q = quantities.REGISTRY[r["key"]]
    if r["verdict"] in (None, "info") or r["cur"] is None or r["prev"] is None:
        return None
    tol = max(quantities.tolerance(q, r["prev"]), 1e-9)
    d_eff = (abs(r["cur"]) - abs(r["prev"])) if q.mode == "zero" else (-(r["cur"] - r["prev"]) if q.mode == "higher" else (r["cur"] - r["prev"]))
    if r["verdict"] == "same":
        return 0.0
    z = abs(d_eff) / tol
    s = math.tanh(z / SAT)
    return -s if d_eff > 0 else s


def evaluate(blocks, declared=None, declared_why=None, lp_id=None, history=None):
    """Evaluates a change from the comparison blocks (`cmptable` - rows with the values now and before).

    declared - list of tags of the changed parameters (None/[] = estimate from what moved). lp_id - the test LP (for the recommendation of which tracks to measure again; guide.py),
    history - history records (refinement of the tracking). Returns dict(verdict, score, groups, declared, inferred, lines, steps, recheck) or None if there is nothing to compare."""
    rows = []
    for b in blocks:
        # overall IMD = AM + PM: if the decomposition is available, the VTA is judged by the AM component (the PM belongs to the arm geometry and must not lead to “revert the VTA”)
        has_am = any(r["key"] == "imd_am_pct" and r["cur"] is not None and r["prev"] is not None for r in b["rows"])
        for r in b["rows"]:
            if has_am and r["key"] in ("imd_pct", "imd_worst_pct"):
                continue
            if r["key"] in KEY_GROUP and r["cur"] is not None and r["prev"] is not None:
                rows.append(dict(r, block=b["title"]))
    if not rows:
        return None
    # the same quantity from several tracks: the weight is divided so that one quantity does not outweigh the others
    cnt = {}
    for r in rows:
        cnt[r["key"]] = cnt.get(r["key"], 0) + 1
    gs = {}
    for r in rows:
        gid = KEY_GROUP[r["key"]]
        sc = _row_score(r)
        w = _headroom(r["key"], r["prev"], r["cur"]) / cnt[r["key"]]
        g = gs.setdefault(gid, dict(id=gid, rows=[], sw=0.0, sx=0.0, nb=0, nw=0, ns=0))
        if sc is None:
            continue
        wr = w * (0.5 if r["verdict"] == "same" else 1.0)
        g["rows"].append(dict(r, score=sc, w=w))
        g["sw"] += wr
        g["sx"] += wr * sc
        g["nb"] += r["verdict"] == "better"
        g["nw"] += r["verdict"] == "worse"
        g["ns"] += r["verdict"] == "same"
    groups = []
    for gid, g in gs.items():
        if g["sw"] <= 0:
            continue
        info = GROUP_BY_ID[gid]
        score = g["sx"] / g["sw"]
        lvs = [level(r["key"], r["cur"]) for r in g["rows"] if level(r["key"], r["cur"]) is not None]
        lv = "bad" if "bad" in lvs else ("warn" if "warn" in lvs else ("ok" if lvs else None))
        top = sorted(g["rows"], key=lambda r: -abs(r["score"]) * r["w"])
        groups.append(dict(id=gid, label=info[1], weight=info[2], param=info[3], score=float(score), level=lv, nb=g["nb"], nw=g["nw"], ns=g["ns"], top=top))
    groups.sort(key=lambda g: -GROUP_BY_ID[g["id"]][2] * abs(g["score"]))
    other = [g for g in groups if g["id"] not in SETUP_GROUPS]          # unrelated to an intervention in the cartridge/arm: informative only
    groups = [g for g in groups if g["id"] in SETUP_GROUPS]
    wsum = sum(g["weight"] for g in groups)
    total = sum(g["weight"] * g["score"] for g in groups) / max(wsum, 1e-9)
    G = {g["id"]: g["score"] for g in groups}
    moved = [g for g in groups if abs(g["score"]) >= 0.2 and g["nb"] + g["nw"] > 0]
    # what was changed
    inferred = False
    tags = list(declared or [])
    if not tags:
        cand = [g for g in groups if g["id"] in GROUP_TAG and abs(g["score"]) >= 0.4]
        if cand:
            best = max(cand, key=lambda g: g["weight"] * abs(g["score"]))
            tags = [GROUP_TAG[best["id"]]]
            inferred = True
    big_loss = [g for g in groups if g["score"] <= -0.35 and g["weight"] >= 0.7]
    # groups that the change should have affected (the target) and those connected with them (the expected side effect)
    tgt_ids = [i for t in tags for i in TAG_GROUPS.get(t, [])]
    tgt = [g for g in groups if g["id"] in tgt_ids]
    tscore = (sum(g["weight"] * g["score"] for g in tgt) / sum(g["weight"] for g in tgt)) if tgt else None
    coupled_ids = {i for t in tags for i in COUPLED.get(t, [])}
    coupled_loss = [g for g in big_loss if g["id"] in coupled_ids and g["id"] not in tgt_ids]
    # nothing got worse and something improved, only the improvement is “diluted” by the groups without a change → keep (since 0.9.11; “mixed” means something got worse)
    nothing_worse = not [g for g in groups if g["score"] <= -0.1 or g["nw"] > g["nb"]] and any(g["score"] >= 0.2 for g in groups) and total >= 0.05
    if not moved and abs(total) < 0.1:
        verdict = "neutral"
    elif tscore is not None and tscore <= -THR_GROUP:
        # the group you changed got worse → revert (exception: it is outweighed overall by a larger improvement elsewhere)
        verdict = "revert" if total < 0.15 else "mixed"
    elif tscore is not None and tscore >= THR_GROUP:
        if total <= THR_REVERT:
            verdict = "revert"                  # side damage outweighed the improvement
        elif total >= THR_KEEP and not big_loss:
            verdict = "keep"
        elif total >= THR_KEEP and big_loss and all(g in coupled_loss for g in big_loss):
            verdict = "mixed"                   # expected coupling: keep the change, fine-tune the connected parameter
        elif nothing_worse:
            verdict = "keep"
        else:
            verdict = "mixed"
    else:
        # the target group did not move (or is not known): the overall state decides
        if total <= THR_REVERT:
            verdict = "revert"
        elif total >= THR_KEEP and not big_loss:
            verdict = "keep"
        elif nothing_worse:
            verdict = "keep"
        elif big_loss or moved:
            verdict = "mixed"
        else:
            verdict = "neutral"
    lines, steps = [], []
    # --- summary justification
    imp = [g for g in groups if g["score"] >= THR_GROUP]
    wor = [g for g in groups if g["score"] <= -THR_GROUP]

    def _desc(g, n=2):
        parts = []
        for r in g["top"][:n]:
            if r["verdict"] in ("better", "worse"):
                q = quantities.REGISTRY[r["key"]]
                parts.append("%s %s → %s %s" % (_short(q.label), quantities.fmt(q, r["prev"]), quantities.fmt(q, r["cur"]), q.unit))
        return "; ".join(parts)
    if imp:
        lines.append(tl("Improved: ") + " | ".join("%s (%s)" % (g["label"], _desc(g)) for g in imp) + PERIOD)
    if wor:
        lines.append(tl("Worsened: ") + " | ".join("%s (%s)" % (g["label"], _desc(g)) for g in wor) + PERIOD)
    if not imp and not wor:
        lines.append(tl("No group of quantities related to the setup changed beyond the measurement noise (the changes are small or contradictory within the groups)."))
    oth = [g for g in other if abs(g["score"]) >= THR_GROUP]
    if oth:
        lines.append(tl("Outside the change evaluation (unrelated to intervention in the cartridge and arm - LP mounting, motor or noise): ") +
                     " | ".join("%s (%s)" % (g["label"], _desc(g) or (tl("score %s") % num(g["score"], 2, True))) for g in oth) + tl(". Do not chase them - their change was not counted into the verdict."))
    # --- couplings
    lines += _rules(tags, G, groups, inferred)
    lines += _scatter_lines(rows, tags)
    lines += _geometry_mismatch_lines(blocks)
    # --- next step
    steps += _next_steps(verdict, tags, groups, G, inferred)
    recheck = _recheck_lines(lp_id, tags, groups, verdict, history)
    return dict(verdict=verdict, score=float(total), groups=groups, other=other, declared=tags, inferred=inferred, why=list(declared_why or []), lines=lines, steps=steps,
                recheck=recheck)


def _recheck_lines(lp_id, tags, groups, verdict, history=None):
    """Which tracks to measure again (not the whole LP): after the change you made and after the next recommended step. Empty if the LP is not known."""
    if not lp_id:
        return []
    from . import guide
    out = []
    ps = [t for t in tags if guide.tag_to_param(t)]
    try:
        if ps:
            pl = guide.recheck_after(ps, lp_id, history=history)
            if pl.items:
                out.append(guide.plan_short(pl))
        w = _worst_group(groups)
        nxt = GROUP_TAG.get(w["id"]) if (w is not None and verdict != "revert") else None
        if nxt and nxt not in ps:
            pl = guide.recheck_after([nxt], lp_id, history=history)
            if pl.items:
                out.append(tl("Next tuning step: ") + guide.plan_short(pl))
    except Exception:
        return out
    return out


def _short(label):
    """Shortened name of a quantity (without the note in parentheses; the Slovak text also without the word "Odhad" = "estimate")."""
    s = label.split(" (")[0]
    if lang == "sk":
        return s.replace("Odhad ", "").replace("Zvyšok L+R voči L−R", "Potlačenie L+R")
    return tl("Suppression of L+R") if src(label) == "Residual L+R relative to L−R" else s


def _rules(tags, G, groups, inferred):
    out = []
    g = lambda i: G.get(i, 0.0)          # noqa: E731
    T = set(tags)
    if "vta" in T:
        out.append(tl("After every VTA change verify the azimuth (Track 2/3): the cartridge is not symmetric about the axis of rotation of the arm, so "
                      "changing the arm height also tilts the stylus sideways - VTA and azimuth influence each other (AnalogMagik/Mak: “Change the VTA, "
                      "change the azimuth”). Judge the VTA only after the azimuth has been set again."))
        if g("azimut") <= -THR_GROUP:
            out.append(tl("The azimuth worsened after the VTA change (score %s) - this is the expected coupling, not a VTA error: fine-tune the azimuth and measure the IMD again.") % num(g("azimut"), 2, True))
    if "azimut" in T and g("azimut") >= THR_GROUP and g("vta") <= -THR_GROUP:
        out.append(tl("The azimuth improved but the IMD (AM) worsened: the typical azimuth ⇄ VTA coupling. Fine-tune the VTA by a small step (≈ 0.3 mm) "
                      "and verify the azimuth again; 2-3 rounds usually give a common minimum."))
    if "azimut" in T and g("azimut") <= -THR_GROUP:
        out.append(tl("The azimuth worsened: you rotated the cartridge the wrong way or too much. Put it back and rotate the opposite way by half a step (the direction from Track 2/3 in this summary)."))
    if "vtf" in T and g("sledovanie") >= THR_GROUP and g("odozva") <= -THR_GROUP:
        out.append(tl("The tracking force improved the tracking but worsened the response: a higher tracking force changes the arm-cartridge resonance "
                      "and the SRA. Choose the lowest tracking force at which the tracking is still satisfactory (within the range given by the "
                      "manufacturer)."))
    if "vtf" in T and g("sledovanie") <= -THR_GROUP:
        out.append(tl("The tracking worsened: the tracking force is probably outside the optimum (too low or too high) - put it back and change it in steps of 0.05 g."))
    if "antiskate" in T and g("sledovanie") >= THR_GROUP and g("azimut") <= -THR_GROUP:
        out.append(tl("Anti-skating improved the tracking but worsened the crosstalk/azimuth: check that the cartridge or the arm did not move during the change, and repeat the azimuth."))
    if "geometria" in T and g("geometria") >= THR_GROUP and g("sledovanie") <= -THR_GROUP:
        out.append(tl("The geometry came closer to the setting but the tracking worsened: changing the angle of the cartridge also changes the centrifugal (skating) force - fine-tune the anti-skating (Track 11)."))
    if "geometria" in T and g("geometria") <= -THR_GROUP:
        out.append(tl("The deviation from the geometry setting increased - undo the last intervention (rotation / micrometer) or change only half a step."))
    if "geometria" in T and g("azimut") <= -THR_GROUP:
        out.append(tl("After the geometry change the azimuth worsened: when rotating the cartridge in the headshell it may also have rotated about its longitudinal axis - verify the azimuth (Track 2/3)."))
    tgt = set()
    for t in T:
        tgt.update(TAG_GROUPS.get(t, []))
    loss = [x for x in groups if x["score"] <= -0.35 and x["weight"] >= 0.7 and x["id"] not in tgt]
    if loss and tags and not out:
        out.append(tl("A group deteriorated that you should not have influenced by changing %s (%s). It may be a side effect (parameter coupling), drift "
                      "(warm-up, tension in the arm) or measurement noise - repeat the measurement of the same setup until the difference is confirmed.") % (", ".join(TAGS[t] for t in tags), ", ".join(x["label"] for x in loss)))
    if inferred and tags:
        out.insert(0, tl("You did not enter what you changed - an estimate based on which quantities moved: %s. For a more accurate evaluation enter it (Compare measurements window) or write it in the note.") %
                   TAGS[tags[0]])
    return out


SETTING_SCATTER_DEG = 0.25          # by how much the azimuth/zenith usually scatters with a repeated manual setting (tightening the screws, moving a shim)


def _scatter_lines(rows, tags):
    """A warning if the change of the angle is smaller than the scatter of a manual setting (0.9.11): such a change need not be an effect of the intervention, and so one “goes in circles”."""
    out = []
    T = set(tags)
    for key, tag, nm in (("azim_deg_abs", "azimut", tl("azimuth error |θ|")), ("tae_dev_deg", "geometria", tl("deviation of the tangential error"))):
        rs = [r for r in rows if r["key"] == key]
        if not rs or (T and tag not in T):
            continue
        d = max(abs(r["cur"] - r["prev"]) for r in rs)
        if 0 < d < SETTING_SCATTER_DEG:
            out.append(tl("The change of %s is only %s° - smaller than the spread with which the angle can be set again (≈ ±%s°, mainly when tightening "
                          "screws) and than the measurement noise (±0.1-0.15°). It need not be an effect of your intervention. Repeat the measurement "
                          "without changing the setup (Track 2 + 3 twice) or make a larger step (≥ 0.3°; with azimuth ≈ 0.1 mm shim) and judge only a "
                          "confirmed direction.") % (nm, num(d, 2), num(SETTING_SCATTER_DEG, 2)))
    return out


def _geometry_mismatch_lines(blocks):
    """The Geometry group has a low score although the measured tangential error is small: it differs only from the geometry entered in the Setup (0.9.11)."""
    cur = {}
    for b in blocks:
        for r in b["rows"]:
            if r["key"] in ("tae_dev_deg", "tae_abs_deg") and r["cur"] is not None:
                cur[r["key"]] = r["cur"]
    dev, ab = cur.get("tae_dev_deg"), cur.get("tae_abs_deg")
    if dev is None or ab is None or dev < 0.5 or ab > 0.6:
        return []
    return [tl("The tonearm geometry is “outside the norm” only because the measured tangential error (|δ| ≈ %s°) differs from the geometry "
               "entered in the Setup by ≈ %s°. The error itself is small and has little influence on the sound. If you physically rotated or "
               "moved the cartridge, record it in Setup → Tonearm geometry; then the score will match reality.") % (num(ab, 2), num(dev, 2))]


def _worst_group(groups):
    order = {"bad": 2, "warn": 1, "ok": 0, None: -1}
    cand = [g for g in groups if g["level"] in ("warn", "bad") and g["weight"] >= 0.5]
    if not cand:
        return None
    pri = {"geometria": 0, "sledovanie": 1, "vta": 2, "azimut": 3, "odozva": 4, "tony": 5, "balans": 6}
    return sorted(cand, key=lambda g: (-order[g["level"]], pri.get(g["id"], 9)))[0]


def _next_steps(verdict, tags, groups, G, inferred):
    out = []
    names = ", ".join(TAGS[t] for t in tags)
    cids = {i for t in tags for i in COUPLED.get(t, [])}
    tids = {i for t in tags for i in TAG_GROUPS.get(t, [])}
    coupled = sorted([g for g in groups if g["id"] in cids and g["id"] not in tids and g["score"] <= -0.35 and g["weight"] >= 0.7], key=lambda g: g["score"])
    if verdict == "keep":
        out.append(tl("Keep the change%s. Continue in the same direction with a small step until the improvement stops; then go back half a step (the minimum lies between the last better and the first worse measurement).") %
                   ((" (%s)" % names) if names else ""))
    elif verdict == "revert":
        out.append(tl("Revert the change%s to the previous value and try the opposite direction or half a step; only then change another parameter.") % ((" (%s)" % names) if names else ""))
    elif verdict == "mixed" and coupled:
        cg = coupled[0]
        out.append(tl("Do not revert the change%s yet - it improved its group and the deterioration of “%s” is linked to it (coupling, not an error). "
                      "Fine-tune %s and repeat the measurement; if both groups do not get within the norm even after 2-3 rounds, revert the change by "
                      "half a step.") %
                   (((" (%s)" % names) if names else ""), cg["label"], GROUP_BY_ID[cg["id"]][3]))
    elif verdict == "mixed":
        out.append(tl("The change is mixed - one group improved at the expense of another. First solve the one that is further outside the norm (the "
                      "state in the table), compensate the other with the coupled parameter (see the explanation above); do not revert the change until "
                      "this is confirmed by repetition."))
    else:
        out.append(tl("No significant change - the step was too small (or the change of the parameter does not show here). Repeat with a larger step or change another parameter."))
    w = _worst_group(groups)
    if w is not None and not (verdict == "revert") and not (coupled and w["id"] == coupled[0]["id"]):
        tg = GROUP_BY_ID[w["id"]][3]
        out.append(tl("The nearest parameter to tune according to the current state: %s - the group “%s” is still %s. Recommended tuning order: geometry "
                      "→ tracking force → anti-skating → VTA → azimuth → VTA and azimuth once more (coupling).") % (tg, w["label"], LEVEL_NAME[w["level"]]))
    elif w is None and verdict in ("keep", "neutral"):
        out.append(tl("All evaluated groups are within the norm - the setup is done. If you changed the VTA last, verify the azimuth once more."))
    return out


# ---------------------------------------------------------------- rendering
VERDICT_TXT = {"keep": (tl("THE CHANGE PROVED GOOD - keep it"), "#17703d"), "revert": (tl("THE CHANGE WORSENED THINGS OVERALL - revert it"), "#b3261e"),
               "mixed": (tl("THE CHANGE IS MIXED - judge by the explanation"), "#9a5b00"), "neutral": (tl("NO SIGNIFICANT CHANGE"), "#555555")}


def group_rows(res):
    """Rows for Flow.table: group | state now | better/worse/unchanged | score."""
    from . import priority            # only here: priority imports assess
    rows = []
    for g in res["groups"]:
        bg_l, fg_l = LEVEL_COL.get(g["level"], (None, "#444444"))
        sc = g["score"]
        col = ("#dcf1e3", "#17703d") if sc >= THR_GROUP else (("#fbdedb", "#b3261e") if sc <= -THR_GROUP else ("#eeeeee", "#555555"))
        rows.append([dict(t=priority.group_mark(g["id"]) + g["label"], bold=(priority.group_tier(g["id"]) == 1)), dict(t=LEVEL_NAME[g["level"]], bg=bg_l, color=fg_l),
                     "%d / %d / %d" % (g["nb"], g["nw"], g["ns"]), dict(t=num(sc, 2, True), bg=col[0], color=col[1], bold=True)])
    oth = res.get("other") or []
    if oth:
        rows.append(dict(group=tl("Outside the change evaluation (LP mounting, motor, noise) - not counted into the score"), sub=""))
        for g in oth:
            bg_l, fg_l = LEVEL_COL.get(g["level"], (None, "#444444"))
            rows.append([dict(t=g["label"], color="#777777"), dict(t=LEVEL_NAME[g["level"]], bg=bg_l, color=fg_l), dict(t="%d / %d / %d" % (g["nb"], g["nw"], g["ns"]), color="#777777"),
                         dict(t=num(g["score"], 2, True), color="#777777")])
    return rows


GROUP_COLS = [(tl("Group of quantities"), 3.0, "l"), (tl("State now"), 1.2, "c"), (tl("better / worse / unchanged"), 1.6, "c"), (tl("Score (−1…+1)"), 1.27, "r")]
LEGEND = (tl("Group score: +1 = all quantities clearly improved, −1 = clearly worsened; it takes into account the size of the change relative "
             "to the measurement noise and whether the values lie within the norm (changes within the norm have little weight). The overall "
             "score is a weighted mean of the groups that are tuned with the cartridge and arm (azimuth, VTA, geometry and tracking have full "
             "weight); speed, resonance and noise/LP faults are not counted into it. ★ = a group that decides the sound."))


def add_section(flow, res, heading=tl("Evaluation of the setup change (EXTRA - all improvements and deteriorations together)")):
    flow.heading(heading)
    if res is None:
        flow.para(tl("There is nothing to compare with (the previous measurement is missing)."), size=9)
        return
    txt, col = VERDICT_TXT[res["verdict"]]
    flow.para(tl("%s   (overall score %s)") % (txt, num(res["score"], 2, True)), size=10.5, bold=True, color=col, gap=0.04)
    if res["declared"]:
        flow.para(tl("Parameter changed: %s%s%s") % (", ".join(TAGS[t] for t in res["declared"]), tl(" (estimate from what moved)") if res["inferred"] else "",
                                                (" - " + "; ".join(res["why"])) if res["why"] else ""), size=8.6, color="#555555", gap=0.03)
    flow.para(LEGEND, size=7.6, color="#666666", gap=0.05)
    flow.table(GROUP_COLS, group_rows(res))
    for t in res["lines"]:
        flow.para(t, bullet=("•", "#1a3d6d"), size=8.6, gap=0.04)
    for i, t in enumerate(res["steps"], 1):
        flow.para(t, bullet=("%d." % i, "#1a3d6d"), size=8.6, gap=0.04, bold=(i == 1))
    if res.get("recheck"):
        flow.para(tl("What to measure again (part of the LP is enough, not the whole recording):"), size=8.8, bold=True, gap=0.03)
        for t in res["recheck"]:
            flow.para(t, bullet=("▸", "#1a3d6d"), size=8.6, gap=0.04)


def text(res):
    """Plain text (comparison window)."""
    if res is None:
        return tl("There is nothing to compare with.")
    from . import priority
    t, _ = VERDICT_TXT[res["verdict"]]
    out = [tl("%s (overall score %s)") % (t, num(res["score"], 2, True))]
    if res["declared"]:
        out.append(tl("Parameter changed: %s%s") % (", ".join(TAGS[x] for x in res["declared"]), tl(" (estimate)") if res["inferred"] else ""))
    out.append("")
    for g in res["groups"]:
        out.append(tl("  %-46s %-11s %s  (better %d / worse %d / unchanged %d)") % (priority.group_mark(g["id"]) + g["label"], LEVEL_NAME[g["level"]], num(g["score"], 2, True), g["nb"], g["nw"], g["ns"]))
    if res.get("other"):
        out.append(tl("  Outside the change evaluation (LP mounting, motor, noise) - not counted into the score:"))
        for g in res["other"]:
            out.append(tl("  %-46s %-11s %s  (better %d / worse %d / unchanged %d)") % (g["label"], LEVEL_NAME[g["level"]], num(g["score"], 2, True), g["nb"], g["nw"], g["ns"]))
    out.append("")
    out += ["• " + x for x in res["lines"]]
    out.append("")
    out += ["%d. %s" % (i, x) for i, x in enumerate(res["steps"], 1)]
    if res.get("recheck"):
        out += ["", tl("What to measure again (part of the LP is enough, not the whole recording):")] + ["  ▸ " + x for x in res["recheck"]]
    return "\n".join(out)
