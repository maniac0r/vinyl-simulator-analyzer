"""Crosstalk as a complex quantity (since 0.9.11): an in-phase (azimuth) and a quadrature (residual) component.

When only the left channel is played (Track 2) the crosstalk is c₂ = R/L, when only the right (Track 3) c₃ = L/R - both are complex numbers (level and phase).
An azimuth error (a tilt of the cartridge around the longitudinal axis by δ) gives IN-PHASE crosstalk with the opposite sign in the two directions: c₂ = k − tan δ', c₃ = k + tan δ'
(the 45/45 model), hence θ = ½·(Re c₃ − Re c₂). The remainder - the common in-phase part k and the quadrature (imaginary) components Im c₂, Im c₃ (internal coupling of the cartridge,
the cables and the input, the mutual inductance of the coils) - does not change by rotating the cartridge.

Consequences that show up when tuning the azimuth:
  - The crosstalk in dB improves with the azimuth only down to the “floor” |k + j·Im c|, which is at the ideal azimuth (θ = 0). The application calculates it for both directions.
  - The difference of the crosstalks L→R − R→L in dB is NOT a good target: if the quadrature components differ in the two directions, the difference increases after the azimuth is improved.
    The right target is |θ| (the in-phase part).

The functions work either with complex ratios (directly from the analysis) or with the components that the history stores (`xt_re` = Re c and `xtalk_db` = 20·log₁₀|c|), so they can
be recalculated retroactively also for older measurements (the sign of Im is lost, but it does not enter the floor |k + j·Im c|)."""
import math

import numpy as np

DB_FLOOR = -90.0           # dB - lower bound for a zero component (log 0)


def _db(x):
    return DB_FLOOR if x <= 1e-12 else max(DB_FLOOR, 20.0 * math.log10(x))


def decompose_parts(re2, im2, re3, im3):
    """Decomposition from real and imaginary parts (im is taken in absolute value; only the magnitude matters).

    Returns a dict: theta_deg (θ = ½(Re c₃ − Re c₂) → arctan, sign as in tone._single), k (the common in-phase part), floor_lr_db / floor_rl_db (crosstalk at θ = 0),
    floor_db (the worse of the two), az_db (the level of the azimuth component 20·log₁₀|tan θ|), quad_lr_db / quad_rl_db (the quadrature component), meas_lr_db / meas_rl_db (the measured crosstalk),
    gain_db (by how many dB the worse direction would improve at the ideal azimuth)."""
    th = 0.5 * (re3 - re2)
    k = 0.5 * (re2 + re3)
    f2 = math.hypot(k, im2)
    f3 = math.hypot(k, im3)
    m2 = math.hypot(re2, im2)
    m3 = math.hypot(re3, im3)
    worst_meas = max(_db(m2), _db(m3))
    floor_db = max(_db(f2), _db(f3))
    return dict(theta_deg=float(math.degrees(math.atan(th))), k=float(k), floor_lr_db=_db(f2), floor_rl_db=_db(f3), floor_db=floor_db,
                az_db=_db(abs(th)), quad_lr_db=_db(abs(im2)), quad_rl_db=_db(abs(im3)), meas_lr_db=_db(m2), meas_rl_db=_db(m3),
                gain_db=float(worst_meas - floor_db))


def decompose(c2, c3):
    """From the complex ratios c₂ = R/L (only L plays) and c₃ = L/R (only R plays)."""
    c2, c3 = complex(c2), complex(c3)
    return decompose_parts(c2.real, c2.imag, c3.real, c3.imag)


def from_history(re2, db2, re3, db3):
    """From the values that the history stores for Track 2 and Track 3: Re c and 20·log₁₀|c| (dB). Returns the same dict as `decompose_parts`, or None if they are nonsense."""
    try:
        m2, m3 = 10.0 ** (float(db2) / 20.0), 10.0 ** (float(db3) / 20.0)
        re2, re3 = float(re2), float(re3)
    except (TypeError, ValueError):
        return None
    if not all(np.isfinite([m2, m3, re2, re3])):
        return None
    # a numerical error can give |Re| slightly above |c|
    im2 = math.sqrt(max(m2 * m2 - re2 * re2, 0.0))
    im3 = math.sqrt(max(m3 * m3 - re3 * re3, 0.0))
    return decompose_parts(re2, im2, re3, im3)


def keys(d):
    """Numeric keys for `res.key` / the history: xt_az_db, xt_floor_db (shown in the tables), xt_floor_lr_db, xt_floor_rl_db, xt_quad_lr_db, xt_quad_rl_db, xt_gain_db."""
    return {"xt_az_db": d["az_db"], "xt_floor_db": d["floor_db"], "xt_floor_lr_db": d["floor_lr_db"], "xt_floor_rl_db": d["floor_rl_db"],
            "xt_quad_lr_db": d["quad_lr_db"], "xt_quad_rl_db": d["quad_rl_db"], "xt_gain_db": d["gain_db"]}


# ------------------------------------------------------------------ completing older history records
def enrich_group(recs, lp_id):
    """Into the records of one measurement (`recs` = {track key: record}) it adds the derived crosstalk keys (see `keys`) if it contains both tracks of the L-only / R-only pair
    and the records do not have them yet. The records are NOT CHANGED in place - a new dict with shallow copies of the changed records is returned (the history on disk stays untouched)."""
    from .catalog import get_track
    out = dict(recs)
    done = set()
    for k, r in recs.items():
        if k in done:
            continue
        key = r.get("key") or {}
        if "xt_floor_db" in key or "xt_re" not in key or "xtalk_db" not in key:
            continue
        try:
            no = int(str(k).split(":")[1])
            tr = get_track(lp_id, no)
        except Exception:
            continue
        if tr.analyzer != "tone" or tr.params.get("mode") not in ("left", "right") or not tr.partner:
            continue
        pk = "%s:%d" % (str(k).split(":")[0], int(tr.partner[0]))
        pr = recs.get(pk)
        if pr is None or "xt_re" not in (pr.get("key") or {}) or "xtalk_db" not in pr["key"]:
            continue
        left, right = (r, pr) if tr.params.get("mode") == "left" else (pr, r)
        d = from_history(left["key"]["xt_re"], left["key"]["xtalk_db"], right["key"]["xt_re"], right["key"]["xtalk_db"])
        if d is None:
            continue
        add = keys(d)
        for kk, rr in ((k, r), (pk, pr)):
            nr = dict(rr)
            nr["key"] = dict(rr.get("key") or {}, **add)
            out[kk] = nr
            done.add(kk)
    return out
