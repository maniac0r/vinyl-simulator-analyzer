"""Relations between tracks when analysing a whole side (sides): from several measurements together more can be concluded than from a single track.

What is checked here:
  * rotation speed - the median over all tone tracks and the spread (the spread between tracks comes from the pressing of the LP, not from the turntable),
  * systematic channel imbalance (the same in all tracks = cartridge/preamp/ADC, not an LP defect),
  * azimuth: the direction of the tilt from the crosstalks (Track 2/3) and an independent check from the difference of the balance of the lateral (Track 1) and vertical (Track 14),
  * eccentricity: the dependence of the amplitude on the groove radius (Δv/v = e/r for an off-centre LP; constant for the drive/platter),
  * distortion pattern: even harmonics + IMD point to VTA/SRA, odd ones to groove tracking.
The functions return `Item`s; the report text is assembled by summary.py.
"""
from .i18n import tl, PERIOD
import sys
import traceback
from dataclasses import dataclass, field
import numpy as np

from .analyzers.common import num
from .analyzers import tone as _tone
from types import SimpleNamespace
from . import align, geoadvice, geometry, history, lpradius, riaa
from .catalog import DROP_NO

R_OUT_MM, R_IN_MM = 146.0, 70.0          # start and end of the groove for the TIME model of the track position (only for records without a `lpradius` table; AP test LP: a table from photographs)
K_DB = 20.0 / np.log(10.0)               # 8.686 dB per neper


@dataclass
class Item:
    level: str                   # ok | info | warn
    text: str
    topic: str                   # speed | balance | azimuth | ecc | distortion
    tracks: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    why: str = ""                # for ecc: lp | drive | mixed
    data: dict = field(default_factory=dict)   # supplementary data (e.g. for the geometry graph)


def _ents(run):
    return [e for e in run.entries if e.status == "ok" and e.result is not None]


def _tone_entries(run):
    return [e for e in _ents(run) if e.track.analyzer in ("tone", "wowflutter") and "speed_err_pct" in e.result.key]


# ------------------------------------------------------------------ speed
def _other_lp_speed(run, max_age_h=72.0, session_h=6.0):
    """The newest speed measurement from ANOTHER test LP (same turntable) in the history: (LP id, time, median %, count) or None.
    Tones on different LPs have a different tolerance of the cut/pressing, so the difference between LPs shows how much of the “speed error” is not from the turntable."""
    import datetime as dt
    from . import history
    try:
        recs = history.load()
    except Exception:
        return None
    try:
        ref = dt.datetime.strptime(run.created, "%Y-%m-%d %H:%M:%S")
    except Exception:
        ref = dt.datetime.now()
    by = {}
    for r in recs:
        lp = r.get("lp")
        v = (r.get("key") or {}).get("speed_err_pct")
        if not lp or lp == run.lp_id or v is None:
            continue
        try:
            t = dt.datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue
        if abs((ref - t).total_seconds()) > max_age_h * 3600:
            continue
        by.setdefault(lp, []).append((t, float(v)))
    best = None
    for lp, lst in by.items():
        lst.sort()
        t_last = lst[-1][0]
        grp = [v for t, v in lst if (t_last - t).total_seconds() <= session_h * 3600]
        if len(grp) >= 3 and (best is None or t_last > best[1]):
            best = (lp, t_last, float(np.median(grp)), len(grp))
    return best


def speed_item(run, setup):
    es = _tone_entries(run)
    if len(es) < 3:
        return None
    v = np.array([e.result.key["speed_err_pct"] for e in es], float)
    med = float(np.median(v))
    lo, hi = float(np.min(v)), float(np.max(v))
    lv = "ok" if abs(med) <= _tone.SPEED_OK else "warn"
    nos = [e.track.no for e in es]
    txt = (tl("Rotation speed (median of %d tone tracks): %s %% relative to nominal; individual tracks %s to %s %%.") % (
        len(es), num(med, 2, True), num(lo, 2, True), num(hi, 2, True)))
    acts = []
    oth = _other_lp_speed(run)
    if oth is not None and abs(oth[2] - med) > 0.25:
        # the same turntable, but another LP shows a different speed. The program does not know the reason: either the speed was adjusted between the measurements (the time in the history is the time
        # of the ANALYSIS, not of the recording, so we do not know the order of the measurements from it), or the difference comes from the tolerance of the cut/pressing of the LP.
        from .catalog import get_lp
        try:
            nm = get_lp(oth[0]).short
        except Exception:
            nm = oth[0]
        txt += (tl(" WARNING: a measurement from another LP (%s, analysed %s) shows %s %% - a difference of %s %%. It may be because you adjusted the "
                   "turntable speed between the measurements (then the later recorded measurement applies), or the cutting/pressing tolerance of one "
                   "of the LPs (then the real speed lies somewhere between these values).") % (nm, oth[1].strftime("%Y-%m-%d %H:%M"), num(oth[2], 2, True), num(abs(oth[2] - med), 2)))
        lv = "ok" if (abs(med) <= _tone.SPEED_OK and abs(oth[2]) <= _tone.SPEED_OK) else "warn"
        if lv == "warn":
            acts.append(tl("Do not adjust the turntable speed on the basis of a single LP (this LP shows %s %%, %s %s %%). After the last speed adjustment "
                           "repeat the measurement on at least two LPs (or verify with a strobe disc/an app with a reference tone); correct only when they "
                           "agree.") % (
                            num(med, 2, True), nm, num(oth[2], 2, True)))
    elif abs(med) <= _tone.SPEED_OK:
        txt += tl(" That is within the norm (≈ %s cents).") % num(abs(med) * 17.3, 0)
    else:
        txt += tl(" The speed of the turntable needs to be fine-tuned (pitch/motor control, belt).")
        acts.append(tl("Fine-tune the turntable speed by %s %% (median of all tone tracks; deviation %s %% = %s cents).") % (
            num(-med, 2, True), num(med, 2, True), num(abs(med) * 17.3, 0)))
    if hi - lo > 0.3:
        txt += (tl(" The differences between tracks (%s %%) do not come from the turntable - at a single rotation speed they would be equal; they "
                   "come from the tolerance of the tone frequencies on the LP itself (cut/pressing) and from eccentricity, which is why the median is "
                   "evaluated.") % num(hi - lo, 2))
    return Item(lv, txt, "speed", nos, acts)


# ------------------------------------------------------------------ balance
def balance_item(run, setup):
    es = [e for e in _ents(run) if e.track.analyzer == "tone" and "balance_db" in e.result.key and e.track.params.get("mode") == "mono"]
    if len(es) < 2:
        return None
    v = np.array([e.result.key["balance_db"] for e in es], float)
    med = float(np.median(v))
    spread = float(np.max(v) - np.min(v))
    nos = [e.track.no for e in es]
    side = tl("left") if med > 0 else tl("right")
    if abs(med) < 0.5:
        return Item("ok", tl("The channel balance is small in all measured tracks (median %s dB).") % num(med, 2, True), "balance", nos)
    lv = "info" if abs(med) <= _tone.BAL_OK else "warn"
    if spread < 0.4:
        txt = (tl("Systematic channel imbalance: the %s channel is louder in all %d mono tracks by %s dB (spread %s dB). The same value at all "
                  "frequencies and levels means that it is not an LP fault or the azimuth, but a different sensitivity of the cartridge channels, of "
                  "the preamp inputs or of the ADC.") % (
                   side, len(es), num(abs(med), 2), num(spread, 2)))
    else:
        txt = (tl("Channel imbalance: the %s channel is louder by %s dB (median), spread between tracks %s dB - the imbalance depends on "
                  "frequency/level (cartridge load, cable capacitance, RIAA).") % (side, num(abs(med), 2), num(spread, 2)))
    acts = []
    if abs(med) > 0.3:
        acts.append(tl("Equalise the balance on the preamp/ADC by %s dB (gain of the %s channel %s) - balanced channels are the basis of a correct stereo "
                       "image. After equalising repeat Track 1 (the difference should be below 0.3 dB).") % (
                        num(abs(med), 1), side, tl("lower one or raise the other")))
    return Item(lv, txt, "balance", nos, acts)


# ------------------------------------------------------------------ azimut a naklonenie
def tilt_from_balance(bal_lat_db, bal_vert_db):
    """Tilt δ [°] of the cartridge from the difference of the balance with the vertical and the lateral signal (the channel imbalance g itself is subtracted).

    Lateral: L/R = (1−t)/(1+t), vertical: L/R = (1+t)/(1−t) (t = tg δ), so dB_vert − dB_lat = 4·K·atanh(t). Returns θ = −δ [°]
    (the same sign as the estimate from the crosstalks in tone._single: θ > 0 ⇒ the top of the cartridge is tilted towards the edge of the record)."""
    t = np.tanh((bal_vert_db - bal_lat_db) / (4.0 * K_DB))
    return float(-np.degrees(np.arctan(t)))


def azimuth_item(run, setup):
    ents = _ents(run)
    th_x = [e.result.key["azim_deg"] for e in ents if "azim_deg" in e.result.key]
    th_x = float(np.mean(th_x)) if th_x else None
    nos_x = [e.track.no for e in ents if "azim_deg" in e.result.key]
    lat = [e.result.key["balance_db"] for e in ents if e.track.analyzer == "tone" and e.track.params.get("mode") == "mono"
           and e.track.params.get("f0") == 1000 and "balance_db" in e.result.key]
    ver = [e.result.key["balance_vert_db"] for e in ents if "balance_vert_db" in e.result.key]
    th_b = None
    if lat and ver:
        th_b = tilt_from_balance(float(np.median(lat)), float(np.median(ver)))
    if th_x is None and th_b is None:
        return None
    parts, acts, lv = [], [], "info"
    nos = list(nos_x)
    if th_x is not None:
        parts.append(tl("from the crosstalk (Track %s): %s° (%s)") % ("/".join(str(n) for n in sorted(set(nos_x))), num(abs(th_x), 2), _tone._lean_text(th_x, short=True)))
    if th_b is not None:
        parts.append(tl("from the difference of the balance of the vertical (Track 14) and lateral (Track 1) signal: %s° (%s)") % (num(abs(th_b), 2), _tone._lean_text(th_b, short=True)))
        nos += [e.track.no for e in ents if "balance_vert_db" in e.result.key]
    txt = (tl("Azimuth - two independent estimates of the cartridge tilt: ") if len(parts) == 2 else tl("Azimuth - estimate of the cartridge tilt ")) + "; ".join(parts) + PERIOD
    th = th_x if th_x is not None else th_b
    if th_x is not None and th_b is not None:
        agree = (np.sign(th_x) == np.sign(th_b)) and abs(th_x - th_b) <= max(0.35, 0.5 * max(abs(th_x), abs(th_b)))
        if abs(th_x) < 0.25 and abs(th_b) < 0.25:
            txt += tl(" Both estimates are small - the azimuth is very good.")
            lv = "ok"
        elif agree:
            th = 0.5 * (th_x + th_b)
            txt += tl(" The estimates agree in direction and size, so the recommendation of the direction is reliable (mean %s°).") % num(abs(th), 2)
        else:
            txt += tl(" The estimates do not agree, so the direction is less certain: change the azimuth only by a small step (≈ 0.3°) and verify by repeating Track 2/3.")
            lv = "warn" if max(abs(th_x), abs(th_b)) >= _tone.AZ_DEG_OK else "info"
    if lv != "ok" and abs(th) >= _tone.AZ_DEG_OK and lv == "info":
        lv = "warn"
    # the recommendation of the direction is with Track 2/3 (the same sign as here); here only a confirmation/warning
    return Item(lv, txt, "azimuth", sorted(set(nos)), acts)


# ------------------------------------------------------------------ excentricita
def side_radius_mm(run, e):
    """Groove radius in the middle of the track. For records with a table (`lpradius`, AP Test LP - measured from photographs, ±1.5 mm) directly from it; otherwise an estimate from the position of the track within
    the side (constant groove pitch ⇒ area linear with time; ±5 mm, more for inner tracks). Since 0.9.12."""
    r_tab = lpradius.track_radius_mm(e.track.lp, e.track.no)
    if r_tab is not None:
        return float(r_tab)
    same = [x for x in run.entries if x.side == e.side and x.track.no != DROP_NO and x.match is not None and x.match.seg is not None and x.fs]
    if len(same) < 3 or e.match is None or e.fs <= 0:
        return None
    t0 = min(x.match.i0 / x.fs for x in same)
    t1 = max(x.match.i1 / x.fs for x in same)
    if t1 - t0 < 60.0:
        return None
    tm = 0.5 * (e.match.i0 + e.match.i1) / e.fs
    u = float(np.clip((tm - t0) / (t1 - t0), 0.0, 1.0))
    return float(np.sqrt(R_OUT_MM ** 2 - u * (R_OUT_MM ** 2 - R_IN_MM ** 2)))


def ecc_points(run):
    pts = []
    for e in _ents(run):
        k = e.result.key
        if "ecc_pct" not in k:
            continue
        r = side_radius_mm(run, e)
        if r is None:
            continue
        pts.append((e.track.no, e.side, float(r), float(k["ecc_pct"]), bool(k.get("ecc_detected"))))
    return pts


def ecc_fit(points):
    """From pairs (radius [mm], amplitude [%]) determines whether the amplitude grows as 1/r (an off-centre LP) or is constant (drive/platter).

    Model A = c0 + c1·(R_OUT/r): c1 is the share of the “geometric” (LP) component, c0 the share of the component independent of the radius. Returns a dict or None."""
    if len(points) < 4:
        return None
    r = np.array([p[2] for p in points], float)
    a = np.array([p[3] for p in points], float)
    if r.max() / r.min() < 1.35 or a.max() < 0.04:
        return None
    X = np.column_stack([np.ones_like(r), R_OUT_MM / r])
    # non-negative least squares (two unknowns - it is enough to try the boundary cases)
    coef, *_ = np.linalg.lstsq(X, a, rcond=None)
    if coef[0] < 0:
        c1 = float(np.sum(a * X[:, 1]) / np.sum(X[:, 1] ** 2))
        coef = np.array([0.0, c1])
    elif coef[1] < 0:
        coef = np.array([float(np.mean(a)), 0.0])
    fit = X @ coef
    ss_res = float(np.sum((a - fit) ** 2))
    ss_tot = float(np.sum((a - a.mean()) ** 2)) + 1e-12
    r2 = 1.0 - ss_res / ss_tot
    # comparison of two simple models: only 1/r vs only a constant
    c1_only = float(np.sum(a * X[:, 1]) / np.sum(X[:, 1] ** 2))
    err_geo = float(np.sum((a - c1_only * X[:, 1]) ** 2))
    err_const = float(np.sum((a - a.mean()) ** 2))
    share_geo = float(coef[1] * np.mean(X[:, 1]) / max(np.mean(fit), 1e-9))
    corr = float(np.corrcoef(a, X[:, 1])[0, 1]) if np.std(a) > 0 else 0.0
    return dict(c0=float(coef[0]), c1=float(coef[1]), r2=r2, share_geo=share_geo, err_geo=err_geo, err_const=err_const, corr=corr,
                n=len(points), ratio=float(r.max() / r.min()), a_out=float(a[np.argmax(r)]), a_in=float(a[np.argmin(r)]),
                r_out=float(r.max()), r_in=float(r.min()))


def ecc_item(run, setup):
    pts = ecc_points(run)
    fit = ecc_fit(pts)
    if fit is None:
        return None
    e_mm = fit["c1"] / 100.0 * R_OUT_MM
    nos = sorted(set(p[0] for p in pts))
    base = (tl("Eccentricity by groove radius (%d measurements): %s %% at %s mm → %s %% at %s mm (radius ratio %s×, amplitude ratio %s×).") % (
        fit["n"], num(fit["a_out"], 2), num(fit["r_out"], 0), num(fit["a_in"], 2), num(fit["r_in"], 0), num(fit["ratio"], 1),
        num(fit["a_in"] / max(fit["a_out"], 1e-9), 1)))
    acts = []
    # decision: which of the models (1/r vs constant) fits better and how certain it is
    if fit["err_geo"] < 0.5 * fit["err_const"] and fit["corr"] > 0.6 and fit["share_geo"] > 0.7:
        txt = base + (tl(" The amplitude grows towards the centre of the record as 1/r - exactly how a geometric off-centre (Δv/v = e/r) with an off-centre "
                         "e ≈ %s mm behaves. This corresponds to an off-centre hole/centre of the LP or an inaccurate seating of the LP on the spindle; "
                         "this test found no component independent of the radius (drive, platter, bearing).") % num(e_mm, 2))
        why = "lp"
    elif fit["err_const"] < 0.5 * fit["err_geo"] and fit["share_geo"] < 0.3:
        txt = base + (tl(" The amplitude does not depend on the radius - this is not the behaviour of an off-centre LP (there it would grow towards the "
                         "centre as 1/r) but components from the drive (motor, belt, bearing/platter). Verify by rotating the LP by 90° (the tool "
                         "“Eccentricity: comparison of two measurements”)."))
        why = "drive"
        acts.append(tl("Eccentricity independent of the radius: the source is probably in the turntable (platter/spindle/bearing, motor). Verification: "
                       "repeat the measurement with the LP rotated by 90° on the platter (the tool “Eccentricity: comparison of two measurements”) - a "
                       "component that does not change when the LP is rotated belongs to the turntable."))
    else:
        txt = base + (tl(" The course is not unambiguous (share of the component ∝ 1/r about %s %%, the rest independent of the radius), so the cause can "
                         "only be determined by rotating the LP by 90° on the platter (the tool “Eccentricity: comparison of two measurements”).") % num(100 * min(max(fit["share_geo"], 0.0), 1.0), 0))
        why = "mixed"
        acts.append(tl("The source of the eccentricity is not unambiguous from a single measurement (a mix of the LP and the turntable): repeat the "
                       "measurement with the LP rotated by 90° on the platter and compare with the tool “Eccentricity: comparison of two measurements”."))
    return Item("info", txt, "ecc", nos, acts, why)


# ------------------------------------------------------------------ distortion
def distortion_item(run, setup):
    ents = _ents(run)
    thd = [e for e in ents if e.track.analyzer == "tone" and e.track.params.get("f0") == 1000 and "thd_dom_h" in e.result.key
           and e.result.key.get("thd_pct", 0) > 0]
    imd = [e for e in ents if e.track.analyzer == "imd" and "imd_pct" in e.result.key]
    if not thd and not imd:
        return None
    if not imd or not thd:
        return None
    imd_v = float(np.mean([e.result.key["imd_pct"] for e in imd]))
    hs = [int(e.result.key["thd_dom_h"]) for e in thd]
    even = sum(1 for h in hs if h % 2 == 0)
    odd = len(hs) - even
    if imd_v < 1.5:
        return Item("ok", tl("The IMD (%s %%) is low and the distortion of the 1 kHz tone shows no special pattern - VTA/SRA and groove tracking look good.") % num(imd_v, 2),
                    "distortion", [e.track.no for e in imd + thd])
    if even > odd:
        txt = (tl("Distortion: IMD %s %% and the 1 kHz tones are dominated by EVEN harmonics (H%s) - this is the typical sign of wrong VTA/SRA (or "
                  "of a different shape of the cut and the stylus). Odd harmonics (poor groove tracking, VTF/anti-skating) do not dominate here.") % (num(imd_v, 1), "/H".join(str(h) for h in sorted(set(hs)))))
        acts = [tl("The distortion points to VTA/SRA: change the arm height in steps of ≈ 0.5 mm and repeat Track 9 (IMD) after each step - you are looking for the minimum; write the height into the measurement note.")]
    else:
        txt = (tl("Distortion: IMD %s %% and the 1 kHz tones are dominated by ODD harmonics (H%s) - the typical sign of poor groove tracking "
                  "(tracking force VTF, anti-skating, worn/dirty stylus) rather than VTA.") % (num(imd_v, 1), "/H".join(str(h) for h in sorted(set(hs)))))
        acts = [tl("The distortion points to groove tracking: check the tracking force VTF (according to the manufacturer), the anti-skating (Track 11) and the cleanliness/wear of the stylus; then repeat Track 9 and the tracking tracks.")]
    return Item("warn" if imd_v > 3.0 else "info", txt, "distortion", [e.track.no for e in imd + thd], acts)


# ------------------------------------------------------------------ arm geometry (EXTRA): tangential error from the phase component of the IMD
PM_RPM = 33.333


def _t9_entries(run):
    return [e for e in _ents(run) if e.track.analyzer == "imd" and "pm_k" in e.result.key and e.result.key.get("b60_sum", 0) > 0]


def _cal_entry(run, e):
    """Reference Track 1 (1 kHz, 7 cm/s, mono) from the same side/recording as e: level calibration."""
    for x in _ents(run):
        if x.track.analyzer == "tone" and x.track.params.get("f0") == 1000 and x.track.params.get("mode") == "mono" and x.track.params.get("level_db", 0) == 0 \
                and x.track.no == 1 and x.side == e.side and x.result.key.get("amp_sum_pk", 0) > 0:
            return x
    return None


def tae_estimates(run, setup):
    """Estimates of the tangential error from the IMD track (T9): list of dict(e, r_mm, est (align.pm_tae) or None, cal (entry or None))."""
    out = []
    for e in _t9_entries(run):
        k = e.result.key
        r = side_radius_mm(run, e)
        cal = _cal_entry(run, e)
        est = None
        if r is not None and cal is not None and getattr(setup, "phono_eq", "riaa") == "riaa":
            est = align.pm_tae(k["pm_k"], k.get("pm_kq", 0.0), k.get("pm_sig", float("nan")), k["b60_sum"], k["f1_hz"], k["f2_hz"], r, PM_RPM,
                               cal.result.key["amp_sum_pk"], sig_r_mm=lpradius.sigma_mm(e.track.lp, e.track.no))
        out.append(dict(e=e, r_mm=r, est=est, cal=cal))
    return out


def geo_state(run, setup, t, recs=None):
    """State of the geometry for one IMD track (output of `tae_estimates`): the angle estimate, the expectation from the declared geometry, the sign (also from the differential measurement
    against the previous measurement in the history) and the deviation from the setting. Returns a dict or None if the angle cannot be estimated."""
    est, r, e = t["est"], t["r_mm"], t["e"]
    if est is None or r is None:
        return None
    dabs = abs(est["delta_deg"])
    sig = max(float(np.hypot(est["sig_deg"] if np.isfinite(est["sig_deg"]) else 0.0, est["rel_sys"] * dabs)), 0.05)
    st = dict(est=est, r=r, dabs=dabs, sig=sig, hat=est["delta_deg"], geom=None, pred=None, sc=None, dres=None, prev=None, delta=None, diff=None, clear=False)
    gg = setup.geometry()
    if gg is None:
        return st
    L, d, b = gg[0], gg[1], gg[2]
    pred = float(geometry.tae_deg(r, L, d, b))
    sc = align.sign_candidates(dabs, sig, pred)
    st.update(geom=(L, d, b), ref=(gg[3], gg[4]), pred=pred, sc=sc, delta=sc["delta"], diff=sc["diff"], clear=sc["clear"])
    try:
        prev = history.prev_record(history.load() if recs is None else recs, e.track.key, float(getattr(e.result.audio, "stretch", 1.0)),
                                   before_ts=e.result.created or None, need_key="tae_hat_deg", analyzer="imd", side=getattr(e.result, "side_label", "") or "")
    except Exception:
        prev = None
    dres = None
    if prev and prev.get("geom") and getattr(e.result, "geom", None):
        gp = prev["geom"]
        try:
            pred_prev = float(geometry.tae_deg(r, gp["Leff"], gp["d"], gp["beta"]))
            # the systematic uncertainty (level calibration, radius) is the same in both measurements and in the DIFFERENCE it only turns with the size of the change - therefore the threshold takes
            # the statistical uncertainty and ≈ 3 % of the value (difference of calibration from different whole sides), not the whole ≈ 10 %: otherwise at |δ| ≈ 2° (uncertainty 0.2°) no small step could be evaluated
            stat = est["sig_deg"] if np.isfinite(est["sig_deg"]) else 0.0
            sig_c = float(np.hypot(stat, 0.03 * dabs))
            sig_p = float(np.hypot(prev["key"].get("tae_sig_deg", 0.05), 0.03 * abs(prev["key"]["tae_hat_deg"])))
            dres = align.diff_resolve(est["delta_deg"], prev["key"]["tae_hat_deg"], pred, pred_prev, sig_c, sig_p)
        except Exception:
            dres = None
    st.update(dres=dres, prev=prev)
    if dres is not None:
        st.update(delta=dres["delta_cur"], diff=dres["diff"], clear=dres["clear"])
    return st


def enrich_records(run, setup, recs):
    """Adds the radius and the estimate of the tangential error for the IMD track to the history records (not yet saved) so that it can also be compared from the history.
    It writes the same values into the result key (`result.key`) from which the summary of the side takes the column “Now” - otherwise the rows
    about the geometry would show “-” there (since 0.8.2)."""
    try:
        ests = tae_estimates(run, setup)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return
    for t in ests:
        try:
            res = t["e"].result
            rec = next((r for r in recs if r.get("track") == res.track.key and r.get("ts") == res.created), None)
            if rec is None:
                continue
            add = {}
            if t["r_mm"] is not None:
                add["r_mm"] = float(t["r_mm"])
            st = geo_state(run, setup, t)
            if st is not None:
                add["tae_hat_deg"] = float(st["hat"])
                add["tae_sig_deg"] = float(t["est"]["sig_deg"])
                add["tae_abs_deg"] = float(st["dabs"])
                if st["diff"] is not None:
                    add["tae_dev_deg"] = abs(float(st["diff"]))
            rec["key"].update(add)
            res.key.update(add)
        except Exception:
            traceback.print_exc(file=sys.stderr)


def _geo_text_ref(g):
    L, d, b = g
    return tl("L = %s mm, pivot-to-spindle distance d = %s mm (overhang %s mm), cartridge offset angle β = %s°") % (num(L, 1), num(d, 1), num(L - d, 1), num(b, 2))


def _geo_head(no, am, pm, share):
    return (tl("Tonearm geometry (EXTRA - electronic verification, not in the LP instructions): the IMD from Track %d is decomposed into an "
               "amplitude component (AM) %s %% - VTA/tracking and a phase component (PM/FM) %s %% - tangential error of the arm; PM makes up %s "
               "%% of the IMD power.") % (no, num(am, 2), num(pm, 2), num(share, 0)))


def geometry_body(head, st, prov, am, pm, share):
    """Common text of the paragraph “Arm geometry” (side summary and standalone Track 9): from `st` (output of `geo_state`) assembles (level, text, interventions, data).
    `prov` = origin of the radius and the calibration in parentheses (otherwise for the whole side, otherwise for a standalone track from the history)."""
    est, r = st["est"], st["r"]
    dabs, sig = st["dabs"], st["sig"]
    txt = head + (tl(" From the phase component the tangential error |δ| = %s° ± %s° at a radius of ≈ %s mm (%s) is obtained.") % (num(dabs, 2), num(sig, 2), num(r, 0), prov))
    if np.isfinite(est["off_deg"]) and est["off_deg"] > 35.0 and dabs > 0.15:
        txt += (tl(" WARNING: the PM phase differs from the one expected for the TAE by %s° - part of the PM does not come from the tangential error "
                   "(e.g. speed variation at 60 Hz, nonlinearity); take the estimate as indicative only.") % num(est["off_deg"], 0))
    acts = []
    data = dict(am=am, pm=pm, share=share, r_mm=r, hat=est["delta_deg"], dabs=dabs, sig=sig, a60=est["a60_um"], geom=None)
    if st["geom"] is None:
        txt += tl(" To judge whether this matches the setup, enter the effective arm length and the geometry in the Setup (standard alignment or your own d and β).")
        return "info", txt, acts, data
    L, d, b = st["geom"]
    pred, sc, dres, prev = st["pred"], st["sc"], st["dres"], st["prev"]
    data.update(geom=(L, d, b), pred=pred, sign=sc, ref=st["ref"], dres=dres)
    txt += tl(" According to the entered setup (%s) δ(%s mm) should be %s°.") % (_geo_text_ref((L, d, b)), num(r, 0), num(pred, 2, True))
    if dres is not None:
        txt += (tl(" Differential verification: since the measurement %s the geometry has changed so that the expected change of δ is %s°; measured %s° (ratio %s). %s") % (
            prev["ts"], num(dres["step_pred"], 2, True), num(dres["step_meas"], 2, True), num(dres["ratio"], 2),
            tl("The polarity of the chain is unambiguous from this, so the sign of δ is determined too.") if dres["clear"] else tl("The polarity is not entirely unambiguous from this.")))
        if not (0.6 <= dres["ratio"] <= 1.5):
            txt += tl(" The ratio is outside 0.6-1.5: check the entered change of the geometry (micrometer/cartridge) or the radius of the track.")
    dsel, diff, clear = st["delta"], st["diff"], st["clear"]
    data.update(delta=dsel, diff=diff, clear=clear)
    tol = max(0.25, 2.0 * sig)
    if abs(diff) <= tol:
        txt += (tl(" The measured tangential error corresponds to the setup (difference %s° is within the uncertainty) - the geometry is fine.") % num(diff, 2, True))
        data["opts"] = None
        return "ok", txt, acts, data
    lv = "warn" if abs(diff) > max(0.5, 3 * sig) else "info"
    opts = geometry.correction_options(L, d, b, r, diff)
    data["opts"] = opts
    adv = geoadvice.advise(L, d, b, r, diff)
    data["advice"] = adv
    txt += tl(" The goal is not δ = 0 (no standard alignment has zero at all radii), but agreement with the setup: at this radius δ should be %s°.") % num(pred, 2, True)
    if clear:
        txt += (tl(" The measured angle is %s° %s than the entered setup predicts (sign %s).") % (
            num(abs(diff), 2), tl("larger - the cartridge is rotated that much less clockwise") if diff > 0 else tl("smaller - the cartridge is rotated that much more clockwise"),
            tl("determined from the differential measurement") if dres is not None else tl("determined by comparison with the setup - probable, not certain")))
        sure = dres is not None and dres["clear"]
        acts.extend(geoadvice.advice_lines(adv, pred, dsel, None if sure else sc["alt_diff"], _geo_text_ref((L, d, b))))
    else:
        alt = sc["alt_diff"]
        same_dir = diff * alt > 0
        txt += (tl(" The sign of δ from a single measurement is not unambiguous (polarity of the chain): the deviation from the setup is %s° (more likely) or %s°.%s") % (
            num(diff, 2, True), num(alt, 2, True),
            tl(" The direction of the intervention is the same in both cases, only the size differs.") if same_dir else tl(" The direction of the intervention also depends on the sign.")))
        acts.extend(geoadvice.unsure_lines(adv, pred, alt, _geo_text_ref((L, d, b))))
    return lv, txt, acts, data


def geometry_item(run, setup):
    ts = tae_estimates(run, setup)
    if not ts:
        return None
    t = ts[0]
    e, r, est, cal = t["e"], t["r_mm"], t["est"], t["cal"]
    k = e.result.key
    am, pm = k.get("imd_am_pct", 0.0), k.get("imd_pm_pct", 0.0)
    share = k.get("pm_share_pct", 0.0)
    tracks = [e.track.no] + ([cal.track.no] if cal is not None else [])
    head = _geo_head(e.track.no, am, pm, share)
    if r is None:
        return Item("info", head + tl(" The groove radius could not be estimated (at least 3 found tracks of the side are needed), so the angle is not calculated."), "geometry", tracks, [],
                    data=dict(am=am, pm=pm, share=share))
    if est is None:
        why = tl("the reference Track 1 (1 kHz, 7 cm/s) from the same side for level calibration is missing") if cal is None else tl("the phono preamp is not set to RIAA")
        return Item("info", head + tl(" The absolute angle is not calculated - %s. The PM component is nevertheless useful for comparing before/after a geometry adjustment.") % why, "geometry", tracks, [],
                    data=dict(am=am, pm=pm, share=share, r_mm=r))
    st = geo_state(run, setup, t)
    lv, txt, acts, data = geometry_body(head, st, tl("%s; level calibrated from Track %d") % (lpradius.sigma_text(cal.track.lp, t["e"].track.no), cal.track.no), am, pm, share)
    return Item(lv, txt, "geometry", tracks, acts, data=data)


# ------------------------------------------------------------------ tonearm geometry for Track 9 on its own (since 0.9.1)
def history_calibration(recs, lp_id, track_key, stretch=1.0, n_max=3):
    """Radius of the IMD track and level calibration from the history: from the last (at most `n_max`) measurements of a WHOLE side in which both Track 1 (1 kHz, 7 cm/s) and the IMD track
    were in one recording (thus with the same gain). From them the groove velocity of 60 Hz is taken (u60 - a property of the LP and the cartridge, independent of the gain) and the radius
    of the track (r_mm). A standalone Track 9 then does not need its own Track 1: its gain is calculated so that u60 comes out the same.
    Returns dict(u60, rel, r_mm, n, stamps) or None."""
    from . import cmptable
    from .catalog import get_lp
    try:
        lp = get_lp(lp_id)
    except Exception:
        return None
    t1 = next((t for t in lp.tracks if t.no == 1 and t.analyzer == "tone" and t.params.get("f0") == 1000 and t.params.get("mode") == "mono"
               and t.params.get("level_db", 0) == 0), None)
    if t1 is None:
        return None
    vals = []
    for g in cmptable.group_records(recs, lp_id=lp_id, combine=False):                # newest measurement first
        if not g.get("side") or abs(float(g.get("stretch", 1.0)) - float(stretch)) > 1e-3:
            continue
        r9, r1 = g["recs"].get(track_key), g["recs"].get(t1.key)
        if r9 is None or r1 is None:
            continue
        k9, k1 = r9.get("key", {}), r1.get("key", {})
        if not all(x in k9 for x in ("pm_k", "b60_sum", "f1_hz", "f2_hz", "r_mm")) or not (k1.get("amp_sum_pk", 0) > 0) or not (k9.get("b60_sum", 0) > 0):
            continue
        r9_mm = lpradius.track_radius_mm(lp_id, int(track_key.split(":")[-1])) if ":" in track_key else None
        r9_mm = float(k9["r_mm"]) if r9_mm is None else float(r9_mm)               # the table applies also to old records (the radius is a property of the record)
        try:
            est = align.pm_tae(k9["pm_k"], k9.get("pm_kq", 0.0), k9.get("pm_sig", float("nan")), k9["b60_sum"], k9["f1_hz"], k9["f2_hz"], r9_mm, PM_RPM, k1["amp_sum_pk"])
        except Exception:
            continue
        vals.append((est["u60"], r9_mm, r9.get("ts", "")))
        if len(vals) >= n_max:
            break
    if not vals:
        return None
    u = np.array([v[0] for v in vals])
    rr = np.array([v[1] for v in vals])
    um = float(np.median(u))
    spread = float((u.max() - u.min()) / um) if um > 0 else 0.0
    sg = lpradius.sigma_mm(lp_id, int(track_key.split(":")[-1])) if ":" in track_key else lpradius.SIGMA_TIME_MODEL_MM
    return dict(u60=um, rel=0.5 * spread, spread_db=float(20 * np.log10(u.max() / u.min())) if u.min() > 0 else 0.0, r_mm=float(np.median(rr)),
                r_spread=float(rr.max() - rr.min()), n=len(vals), stamps=[v[2] for v in vals], sig_mm=float(sg), lp=lp_id)


def single_track_geometry(res, setup, recs=None):
    """Tangential error from a STANDALONE Track 9 (a single track from a file). The radius and the calibration from the history (see `history_calibration`).
    Returns None (it is not an IMD track with a PM component, or it is an analysis of a whole side - that is handled by the summary), otherwise dict(status, …):
    status "ok" (st, cal, est), "no_cal" (the history does not contain a whole side with Track 1 and 9), "eq" (the phono preamp is not RIAA)."""
    k = res.key
    if res.track.analyzer != "imd" or "pm_k" not in k or not (k.get("b60_sum", 0) > 0) or getattr(res, "side_label", ""):
        return None
    if getattr(setup, "phono_eq", "riaa") != "riaa":
        return dict(status="eq")
    recs = history.load() if recs is None else recs
    stretch = float(getattr(res.audio, "stretch", 1.0))
    cal = history_calibration(recs, res.track.lp, res.track.key, stretch)
    if cal is None:
        return dict(status="no_cal")
    pg = float(riaa.playback_gain(k["f1_hz"]))
    b_ref = align.U_REF_MS * k["b60_sum"] / (pg * cal["u60"])               # gain at which 60 Hz would have the same groove velocity in this recording as with the whole side
    est = align.pm_tae(k["pm_k"], k.get("pm_kq", 0.0), k.get("pm_sig", float("nan")), k["b60_sum"], k["f1_hz"], k["f2_hz"], cal["r_mm"], PM_RPM, b_ref, sig_r_mm=cal.get("sig_mm", 5.0))
    est["rel_sys"] = float(np.hypot(est["rel_sys"], cal["rel"]))
    ent = SimpleNamespace(track=res.track, result=res, side="")
    t = dict(e=ent, r_mm=cal["r_mm"], est=est, cal=None)
    st = geo_state(None, setup, t, recs)
    return dict(status="ok", st=st, cal=cal, est=est)


def _cal_prov(cal):
    when = cal["stamps"][0] if cal["stamps"] else ""
    rtxt = tl("radius ±%s mm") % num(cal.get("sig_mm", 5.0), 1) + (tl(" (measured from a photo of the record)") if cal.get("sig_mm", 5.0) < 3.0 else "")
    s = tl("%s and the level calibration from Track 1 are from the previous analysis of the whole side (%s)") % (rtxt, when)
    if cal["n"] > 1:
        s = tl("%s and the level calibration from Track 1 are the median of %d previous analyses of the whole side (the last %s)") % (rtxt, cal["n"], when)
    if cal["spread_db"] > 1.0:
        s += tl("; the calibrations differ by %s dB between them - the cartridge or the gain was probably changed, the estimate is indicative") % num(cal["spread_db"], 1)
    return s


def attach_single_track(res, setup, recs=None):
    """Adds to the result of a standalone Track 9 the estimate of the tangential error, the comparison with the setup and the recommendation for adjusting the geometry (metrics, notes, interventions)
    and stores the values in `res.key` (→ history, so that it can be compared and the sign determined after a change of the geometry). Raises nothing."""
    try:
        info = single_track_geometry(res, setup, recs)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return None
    if info is None:
        return None
    k = res.key
    am, pm, share = k.get("imd_am_pct", 0.0), k.get("imd_pm_pct", 0.0), k.get("pm_share_pct", 0.0)
    head = _geo_head(res.track.no, am, pm, share)
    res.extras.append(tl("Estimate of the tangential error of the arm from a single Track 9 (radius and calibration from the previous whole side) and a recommendation for adjusting the geometry"))
    if info["status"] != "ok":
        if info["status"] == "eq":
            why = tl("the phono preamp is not set to RIAA in the Setup, so the level cannot be calibrated")
        else:
            why = (tl("the history does not contain an analysis of the WHOLE side A with both Track 1 and Track 9 (same gain in one recording; since "
                      "version 0.8.0, same rotation speed) - from it the radius of Track 9 and the level calibration are taken, which a standalone track "
                      "does not have"))
        res.notes.append(("info", head + tl(" From the phase component the tangential error in degrees can be determined even from a single Track 9, but here it is not "
                                            "possible: %s. Analyse the whole side A once - from then on the angle and the recommendation are calculated also for a standalone "
                                            "Track 9. The change of the PM component before/after the geometry adjustment can meanwhile be seen in the comparison with the "
                                            "previous measurement.")
                                         % why))
        return info
    st, cal = info["st"], info["cal"]
    lv, txt, acts, data = geometry_body(head, st, _cal_prov(cal), am, pm, share)
    # keys for the history (the same as with the analysis of a whole side - `enrich_records`)
    k["r_mm"] = float(cal["r_mm"])
    k["tae_hat_deg"] = float(st["hat"])
    k["tae_sig_deg"] = float(info["est"]["sig_deg"])
    k["tae_abs_deg"] = float(st["dabs"])
    k["tae_u60_cm_s"] = float(100.0 * cal["u60"])
    if st["diff"] is not None:
        k["tae_dev_deg"] = abs(float(st["diff"]))
    res.add(tl("Tangential error of the arm |δ|  [EXTRA]"), "%s° ± %s°" % (num(st["dabs"], 2), num(st["sig"], 2)),
            tl("from the phase (PM) component of the IMD at a radius of ≈ %s mm; radius and calibration from the whole side in the history") % num(cal["r_mm"], 0))
    if st["geom"] is not None and st["diff"] is not None:
        res.add(tl("Deviation from the entered setup  [EXTRA]"), tl("%s° (expected δ %s°)") % (num(st["diff"], 2, True), num(st["pred"], 2, True)),
                tl("the goal is agreement with the setup (not δ = 0); sign %s") % (tl("unambiguous") if st["clear"] else tl("not unambiguous from a single measurement")))
    res.notes.append((lv, txt))
    if data.get("geom") is not None and data.get("pred") is not None:
        res.notes.append(("info", tl("The graph “Tangential error δ(r)” (last page of the graphs): the black curve is δ(r) for the entered setup - this is the goal "
                                     "(not δ = 0); the red dot is the δ measured from the phase (PM) component of the IMD at the radius of the track (±%s mm), the "
                                     "empty dot is the same value with the opposite sign (the polarity of the chain is not certain from a single measurement - the one "
                                     "closer to the setup is chosen). Dashed line = the real state if the cause of the deviation is the rotation of the cartridge (the "
                                     "whole curve shifts equally), dotted = if the cause is the position of the arm base (pivot-to-spindle distance; more at the inner "
                                     "grooves). With a single radius these two possibilities cannot be told apart.") % num(cal.get("sig_mm", 5.0), 1)))
    if lv != "ok" and share >= 50.0:
        res.actions[0:0] = acts              # when the IMD is predominantly phase (PM), the geometry decides, not the VTA - interventions in the geometry go before the advice about VTA
    else:
        res.actions.extend(acts)
    if lv != "ok":
        short = (tl("Tonearm geometry (EXTRA): tangential error |δ| = %s° at ≈ %s mm; it differs from the entered setup by %s° - see the recommended intervention below.") % (
            num(st["dabs"], 2), num(cal["r_mm"], 0), num(abs(st["diff"]), 2))) if st["diff"] is not None else (
            tl("Tonearm geometry (EXTRA): tangential error |δ| = %s° at ≈ %s mm.") % (num(st["dabs"], 2), num(cal["r_mm"], 0)))
        res.find(lv, short)
    else:
        res.find("ok", tl("Tonearm geometry (EXTRA): tangential error |δ| = %s° at ≈ %s mm corresponds to the entered setup.") % (num(st["dabs"], 2), num(cal["r_mm"], 0)))
    res.geo_info = dict(data)
    if data.get("geom") is not None and data.get("pred") is not None:
        try:
            from .model import PlotSpec
            from .summary import _draw_geometry
            dd = dict(data)
            res.plots.append(PlotSpec(tl("Tangential error δ(r): the entered setup (goal) and the measured point from Track 9"), lambda ax, dd=dd: _draw_geometry(ax, dd), height=1.25))
        except Exception:
            traceback.print_exc(file=sys.stderr)
    return info


# ------------------------------------------------------------------ everything
def cross_items(run, setup):
    out = []
    for fn in (speed_item, balance_item, azimuth_item, ecc_item, distortion_item, geometry_item):
        try:
            it = fn(run, setup)
        except Exception:            # the auxiliary check must not bring down the summary
            it = None
        if it is not None:
            out.append(it)
    return out
