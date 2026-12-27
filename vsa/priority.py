"""Priority of the quantities according to their influence on the SOUND (since 0.9.11) - what to focus on when tuning and what not to chase.

The application measures dozens of quantities and when tuning it is easy to agonise over a quantity that is within the norm and practically has no influence on the sound (the difference in crosstalk
in dB, tenths of a degree of tangential error, speed variation of hundredths of a percent, eccentricity of the LP). The quantities are therefore divided into three tiers:

  1 - ★ Decides the sound: if it is outside the norm, it is audible (tonal balance, groove tracking, intermodulation distortion IMD/VTA).
  2 - Important, but within the norm there is no need to tune further: the stereo image (azimuth, crosstalk, balance), tangential error, distortion of tones. A further improvement
      by tenths within the norm is below the scatter of the measurement and below the threshold of audibility.
  3 - Informative - do not chase: quantities that cannot be influenced by the setup of the cartridge and the arm or whose impact on the sound is negligible (eccentricity and noise of the LP, speed,
      needle drop, the difference in crosstalk in dB).

The tiers are based on when a deviation is audible, not on how easy a quantity is to measure. The “within the norm” thresholds are the same as in the evaluation (`assess.QUALITY`)."""
from .i18n import tl
from . import assess, quantities

TIER_NAME = {1: tl("Decides the sound"), 2: tl("Important, but within the norm no further tuning is needed"), 3: tl("Informational - do not chase it")}
TIER_SHORT = {1: tl("high"), 2: tl("medium"), 3: tl("low")}
MARK = "★"

# tier by quantity group (assess.GROUPS)
GROUP_TIER = {"sledovanie": 1, "odozva": 1, "vta": 1,
              "tony": 2, "azimut": 2, "balans": 2, "geometria": 2,
              "rezonancia": 3, "rychlost": 3, "sum": 3}
# exceptions by quantity (key → tier)
KEY_TIER = {"azim_diff_db": 3, "sep_mid_db": 2, "bal_spread_db": 2, "hf_peak_hz": 3, "res_hz": 3, "peak_dbfs": 3,
            "speed_err_pct": 3, "wrms_pct": 2, "wow_pct": 2, "flutter_pct": 2, "wf_unw_pct": 3, "wrms_masked_pct": 3,
            "imd_pm_pct": 2, "tae_abs_deg": 3, "azim_deg": 2, "xt_az_db": 2, "xt_floor_db": 3,
            "imd_sum_pct": 2, "imd_diff_pct": 2}
# why the group belongs to this tier - one sentence for the user
GROUP_WHY = {
    "sledovanie": tl("if the stylus does not track the groove, it is audible as distortion and spitting in loud passages"),
    "odozva": tl("tonal balance - deviations above ≈ 1.5 dB are audible as colouration of the sound"),
    "vta": tl("intermodulation distortion (IMD) shows as roughness and impurity in complex music"),
    "tony": tl("distortion of the 1 kHz tone up to ≈ 1-2 % is common with vinyl and hard to hear"),
    "azimut": tl("crosstalk better than ≈ −25 dB and |θ| up to ≈ 1° is practically inaudible for the stereo image"),
    "balans": tl("a channel difference above ≈ 1 dB shifts the stereo image; it is equalised with the balance on the preamp"),
    "geometria": tl("a tangential error up to ≈ 1° is almost inaudible; changes below ±0.3° are below the measurement spread"),
    "rezonancia": tl("the result of the needle drop depends on the hand; an intervention makes sense only with very weak damping"),
    "rychlost": tl("a speed deviation up to ±0.5 % (≈ 9 cents) is inaudible to most listeners; speed variation below 0.15 % is within the norm"),
    "sum": tl("a property of the record (eccentricity, noise, warp) - it does not change with the cartridge and arm setup"),
}
LEVEL_RANK = {"ok": 0, "warn": 1, "bad": 2}


def tier(key):
    """Tier of a quantity 1 / 2 / 3 (an unknown quantity = 3)."""
    t = KEY_TIER.get(key)
    if t is not None:
        return t
    return GROUP_TIER.get(assess.KEY_GROUP.get(key), 3)


def group_tier(gid):
    return GROUP_TIER.get(gid, 3)


def mark(key):
    """Mark before the name of a quantity in a table: ★ for tier 1, otherwise empty."""
    return MARK + " " if tier(key) == 1 else ""


def group_mark(gid):
    return MARK + " " if group_tier(gid) == 1 else ""


def legend():
    """Explanation of the marks for the tables."""
    return (tl("%s = a quantity that decides the sound (when the deviation is outside the norm it is audible). The other quantities are "
               "fine-tuning: if they are within the norm, no further tuning is needed; a grey row = informational, it cannot be influenced by the "
               "setup and has little influence on the sound.") % MARK)


# ------------------------------------------------------------------ state of the groups from the measured values
def _ratio(key, v):
    """How far a value is from the “within the norm” limit (≥ 1 = above the limit)."""
    q = assess.QUALITY.get(key)
    if q is None or v is None:
        return None
    ok, _, kind = q
    x = abs(v) if kind == "abs" else v
    try:
        if kind == "higher":
            return ok / x if x > 0 else 99.0
        return x / ok if ok > 0 else (0.0 if x <= ok else 99.0)
    except ZeroDivisionError:
        return None


def group_status(values):
    """values = an iterable of (key, value, description of the source) → dict gid → dict(level, key, value, src, ratio) - the worst value of the group with “within the norm” thresholds.

    Values without thresholds (assess.QUALITY) are skipped. With the same key from several tracks the worst is taken."""
    best = {}
    for key, v, src in values:
        gid = assess.KEY_GROUP.get(key)
        lv = assess.level(key, v)
        if gid is None or lv is None or v is None:
            continue
        if tier(key) > group_tier(gid):               # a less important quantity in the group (e.g. the difference in crosstalk in dB) does not decide the state of the group
            continue
        r = _ratio(key, v)
        cur = best.get(gid)
        if cur is None or (LEVEL_RANK[lv], r or 0.0) > (LEVEL_RANK[cur["level"]], cur["ratio"] or 0.0):
            best[gid] = dict(level=lv, key=key, value=float(v), src=src, ratio=r)
    return best


def _val_txt(d):
    q = quantities.REGISTRY.get(d["key"])
    if q is None:
        return ""
    lab = q.label.split(" (")[0]
    return "%s %s%s" % (lab, quantities.fmt(q, d["value"]), (" " + q.unit) if q.unit else "")


def focus_items(values, latest_note=""):
    """The paragraphs “What to focus on” as a list of dict(level, text, bold) for the PDF and the window.

    level: ok | warn | bad | info (the style of the bullet). The first element is an explanation, followed by the groups of tier 1 (in the order tracking, response, VTA), then
    the groups of tiers 2 and 3 that are outside the norm (with a note that they have little influence on the sound), and a conclusion."""
    st = group_status(list(values))
    out = [dict(level="info", bold=True, text=tl("Not all quantities influence the sound equally. %s marks what decides; the rest is fine-tuning that needs no further tuning when within the norm.") % MARK)]
    names = {g[0]: g[1] for g in assess.GROUPS}
    t1 = [g for g in ("sledovanie", "odozva", "vta") if g in st]
    bad1 = []
    for gid in t1:
        d = st[gid]
        verdict = {"ok": tl("within the norm"), "warn": tl("elevated"), "bad": tl("outside the norm")}[d["level"]]
        out.append(dict(level=d["level"], bold=False, text="%s %s - %s (%s). %s." % (MARK, names[gid], verdict, _val_txt(d), GROUP_WHY[gid][0].upper() + GROUP_WHY[gid][1:])))
        if d["level"] != "ok":
            bad1.append(gid)
    missing1 = [g for g in ("sledovanie", "odozva", "vta") if g not in st]
    if missing1:
        out.append(dict(level="info", bold=False, text=tl("Not measured in this recording: %s.") % ", ".join(names[g] for g in missing1)))
    low = [g for g in st if group_tier(g) > 1 and st[g]["level"] != "ok"]
    for gid in sorted(low, key=lambda g: (group_tier(g), -LEVEL_RANK[st[g]["level"]])):
        d = st[gid]
        verdict = {"ok": tl("within the norm"), "warn": tl("elevated"), "bad": tl("outside the norm")}[d["level"]]
        out.append(dict(level="info", bold=False, text=tl("%s - %s (%s). Influence on the sound: %s - %s.") % (
            names[gid], verdict, _val_txt(d), TIER_SHORT[group_tier(gid)], GROUP_WHY[gid])))
    if t1 and not bad1:
        out.append(dict(level="ok", bold=True, text=tl("Everything that decides the sound is within the norm. Further tuning will bring only a small improvement - do not be misled by "
                                                       "changes of tenths of a unit in the other quantities (azimuth, geometry, crosstalk in dB, speed, eccentricity).") + latest_note))
    elif bad1:
        out.append(dict(level="warn", bold=True, text=tl("Focus first on: %s. The other quantities are fine-tuning.") % ", ".join(names[g] for g in bad1)))
    return out


def one_line(values):
    """One sentence for the window: the state of the groups that decide the sound (or an empty text if there is nothing to say)."""
    st = group_status(list(values))
    names = {g[0]: g[1] for g in assess.GROUPS}
    bits = []
    for gid in ("sledovanie", "odozva", "vta"):
        if gid in st:
            bits.append("%s %s" % (names[gid].split(" (")[0], {"ok": tl("within the norm"), "warn": tl("elevated"), "bad": tl("OUTSIDE THE NORM")}[st[gid]["level"]]))
    if not bits:
        return ""
    return tl("%s Decides the sound: %s. The other quantities are fine-tuning.") % (MARK, "; ".join(bits))


def values_from_entries(entries):
    """(key, value, description) from all successfully evaluated tracks of the analysis of an LP side."""
    out = []
    for e in entries:
        res = getattr(e, "result", None)
        if getattr(e, "status", "") != "ok" or res is None:
            continue
        for k, v in quantities.clean(res.key).items():
            out.append((k, v, res.track.title))
    return out


def text_block(items):
    """Plain text (the program window): rows with a status icon."""
    sym = {"ok": "✓", "warn": "⚠", "bad": "✗", "info": "ℹ"}
    return "\n".join("%s %s" % (sym.get(i["level"], " "), i["text"]) for i in items)
