"""Recommendation for adjusting the geometry of the tonearm (EXTRA, since 0.9.1): by how much and in which direction to rotate the cartridge and shift the arm base (distance pivot - spindle).

Without a GUI - it can be called from any interface. The input is the deviation `diff` = δ_measured − δ_expected (from the declared setup) at the radius `r`,
which is determined by crosscheck.geo_state (from Track 9).

What can be said from a single radius and what cannot:
  * The measurement gives ONE equation. Rotating the cartridge clockwise by ε shifts δ by −ε at all radii equally, changing the distance
    pivot - spindle by Δd shifts δ by (∂δ/∂d)·Δd, where ∂δ/∂d < 0 and is larger at the inner grooves (≈ −0.62 °/mm at 93 mm, −0.96 °/mm at 60 mm,
    −0.40 °/mm at 146 mm). The deviation at the radius r is removed by every pair (Δd, ε) for which ε = diff + (∂δ/∂d)·Δd - a straight line in the plane (Δd, ε).
  * From a single radius it therefore cannot be determined whether the error is in the rotation or in the distance. The difference is only in the other radii (a rotation shifts the whole
    curve δ(r), a shift of the base more at the inner grooves); the AP LP has only one IMD track (side A, Track 9, ≈ 93 mm), so we cannot find out
    electronically. A physical check of the distance d with a gauge helps to decide (accuracy ≈ ±0.5 mm ⇒ a contribution of at most ≈ ±0.3°) - the rest is rotation.
  * Therefore the smallest and reversible intervention is recommended - the rotation - and only with a really found deviation of d a shift of the base with fine-tuning of the rotation according to the formula.
"""
from .i18n import tl, dec
import numpy as np

from . import align, geometry

D_TOL_MM = 0.5            # to what accuracy the distance pivot - spindle can be set/checked with a gauge or a protractor (±)
ROT_TOL_DEG = 0.3         # to what accuracy the rotation of the cartridge can be set with a protractor (±)
D_IMPLAUSIBLE = 2.0       # a d error larger than this multiple of D_TOL_MM is not considered the sole cause of the deviation
STEP_UNSURE_DEG = 0.3     # size of the step with an uncertain sign


def _n(x, nd=2, sign=False):
    s = ("%." + str(nd) + "f") % x
    if sign and x > 0:
        s = "+" + s
    return dec(s).replace("-", "−")


def _rr():
    return np.linspace(geometry.R_IN_MM, geometry.R_OUT_MM, 220)


def advise(L, d, beta, r, diff, d_tol_mm=D_TOL_MM):
    """Recommendation for a deviation `diff` [°] (δ_measured − δ_expected) at the radius `r` [mm] for the setup (L, d, β).

    Returns a dict:
      diff, r, k (|∂δ/∂d| in °/mm), line = (Δd → ε)
      rot_only  - rotation [°] (+ = clockwise) that alone removes the deviation,
      slide_only - shift of the base [mm] (+ = away from the spindle, d grows) that alone removes it, and the new d,
      rot_for(dd) - the rotation needed with a shift of the base by dd mm,
      mix - half and half (shift of the base by slide_only/2 and the corresponding rotation),
      resid_per_mm, resid_r - the largest remainder of δ [°] elsewhere in the groove for every mm of wrong split between d and the rotation, and the radius where it occurs,
      d_share_deg - how many degrees at most the error of d explains within `d_tol_mm`, rot_min - the smallest rotation if d is verified to ±d_tol_mm,
      d_plausible - whether an error of d alone (|slide_only| ≤ D_IMPLAUSIBLE·d_tol_mm) can explain the deviation."""
    sd = float(geometry.dtae_dd(r, L, d, beta))               # °/mm (negative)
    k = abs(sd)
    rot_only = float(diff)
    slide_only = float(-diff / sd) if k > 1e-6 else float("nan")
    rr = _rr()
    hh = np.array([geometry.dtae_dd(x, L, d, beta) for x in rr])
    dev = np.abs(hh - sd)
    i = int(np.argmax(dev))
    out = dict(diff=float(diff), r=float(r), k=k, sd=sd, rot_only=rot_only, slide_only=slide_only, d_new=float(d + slide_only) if np.isfinite(slide_only) else float("nan"),
               resid_per_mm=float(dev[i]), resid_r=float(rr[i]), d_share_deg=float(k * d_tol_mm), rot_min=float(max(abs(diff) - k * d_tol_mm, 0.0)),
               d_plausible=bool(np.isfinite(slide_only) and abs(slide_only) <= D_IMPLAUSIBLE * d_tol_mm), d_tol_mm=float(d_tol_mm), L=float(L), d=float(d), beta=float(beta))
    out["mix"] = dict(slide_mm=0.5 * slide_only if np.isfinite(slide_only) else float("nan"), rotate_deg=float(diff + sd * 0.5 * slide_only) if np.isfinite(slide_only) else float("nan"))
    out["resid_wrong"] = float(dev[i] * abs(slide_only)) if np.isfinite(slide_only) else float("nan")     # if the real cause is the opposite of the chosen intervention
    return out


def rot_for(adv, dd_mm):
    """Rotation [°; + = clockwise] needed with a shift of the base by `dd_mm` [mm; + = away from the spindle] to remove the deviation."""
    return float(adv["diff"] + adv["sd"] * dd_mm)


def residual_after(adv, dd_mm, rot_deg, e_d_true=None):
    """A check in the form “what δ remains at the radius r?”: the state that would arise if the real error of d were `e_d_true` mm (with the rest of the deviation in the rotation),
    after the intervention (shift of the base `dd_mm`, rotation `rot_deg`). Returns dict(at_r, max_other, where) - the remainder at the measurement radius and the largest one elsewhere in the groove [°]."""
    L, d, b, r, diff = adv["L"], adv["d"], adv["beta"], adv["r"], adv["diff"]
    if e_d_true is None:
        e_d_true = 0.0
    # real state: d_a = d + e_d_true, β_a such that δ(r) = δ_expected + diff
    pred = float(geometry.tae_deg(r, L, d, b))
    da = d + e_d_true
    ba = float(b + (float(geometry.tae_deg(r, L, da, b)) - (pred + diff)))
    rr = _rr()
    after = geometry.tae_deg(rr, L, da + dd_mm, ba + rot_deg)
    target = geometry.tae_deg(rr, L, d, b)
    dev = after - target
    at_r = float(geometry.tae_deg(r, L, da + dd_mm, ba + rot_deg) - pred)
    j = int(np.argmax(np.abs(dev)))
    return dict(at_r=at_r, max_other=float(abs(dev[j])), where=float(rr[j]))


def text_rot(deg):
    return align.side_text_rotate(deg)


def text_pivot(d, dd_mm):
    """“Increase/decrease the distance pivot - spindle by X mm (from A to B mm) - move the base away from the spindle / towards the spindle”."""
    if not np.isfinite(dd_mm) or abs(dd_mm) < 0.005:
        return tl("pivot-to-spindle distance unchanged")
    return tl("pivot-to-spindle distance %s by %s mm (from %s to %s mm; move the arm base %s)") % (
        tl("increase") if dd_mm > 0 else tl("decrease"), _n(abs(dd_mm), 2), _n(d, 1), _n(d + dd_mm, 1), tl("away from the platter spindle") if dd_mm > 0 else tl("towards the platter spindle"))


def advice_lines(adv, pred, delta, alt_diff, setting_text):
    """Paragraphs of the recommendation for a CERTAIN (probable) sign of the deviation: [the intervention and its verification at half, rotation or distance pivot - spindle?].

    `pred` = expected δ at the measurement radius (from the setup), `delta` = δ with the sign that is considered correct, `alt_diff` = deviation with the opposite sign (None if the sign is determined by a differential measurement),
    `setting_text` = description of the entered setup (L, d, β) for the reader."""
    r, diff = adv["r"], adv["diff"]
    rot, sl, k = adv["rot_only"], adv["slide_only"], adv["k"]
    edge = 40.0 * np.tan(np.radians(abs(rot)))
    head = (tl("Tonearm geometry (EXTRA) - recommended intervention: at a radius of %s mm the measured δ is %s° %s than for the entered setup "
               "(%s) - expected %s°. The smallest and reversible intervention that removes the deviation: %s (with a cartridge body ≈ 40 mm long "
               "this is a sideways shift of the rear end by ≈ %s mm). Rotation shifts δ equally at all radii. ") % (_n(r, 0), _n(abs(diff), 2), tl("smaller") if diff < 0 else tl("larger"), setting_text, _n(pred, 2, True), text_rot(rot), _n(edge, 1)))
    tail = (tl("Do NOT enter this correction into the Setup: the Setup describes the intended geometry (the starting point + only deliberate "
               "experiments) and the correction only approximates the real state to it; enter only a change that you make deliberately (an "
               "experiment)."))
    if alt_diff is None:                                    # the sign is determined by a differential measurement - there is no need to verify at half
        a1 = head + (tl("After the intervention repeat Track 9 (the track alone is enough): |δ| should come out ≈ %s° (agreement with the setup) and the deviation from the setup below ≈ 0.25°. ") % _n(abs(pred), 2)) + tail
    else:
        half = 0.5 * rot
        d_a = abs(delta - half)                             # |δ| after a half step, if the sign is correct
        d_b = abs(-delta - half)                            # … if it is the opposite
        a1 = head + (tl("Do it in two steps: first half (%s°) and repeat Track 9 (the track alone is enough) - with the correct sign |δ| should come out ≈ "
                        "%s°; if it comes out ≈ %s°, the sign was opposite: put the half back and rotate the cartridge by %s° %s from the original "
                        "position. Then finish the second half - |δ| should come out ≈ %s° (agreement with the setup) and the deviation from the setup "
                        "below ≈ 0.25°. ") % (_n(abs(half), 2), _n(d_a, 2), _n(d_b, 2), _n(abs(alt_diff), 2),
                                                                                       tl("clockwise") if alt_diff > 0 else tl("counter-clockwise"),
                                                                                       _n(abs(pred), 2))) + tail
    mix = adv["mix"]
    kk = _n(k, 2)
    a2 = (tl("Pivot-to-spindle distance, or rotation? From a single radius (Track 9 is the only IMD track of the LP) only their COMBINATION can "
             "be determined, not each separately: clockwise rotation [°] = %s − %s × (arm-base shift away from the spindle [mm]). Equivalent "
             "interventions (ONE is enough): (1) rotation only: %s; (2) distance only: %s, rotation unchanged; (3) half-half: %s and %s.")
          % (_n(diff, 2, True), kk, text_rot(rot), text_pivot(adv["d"], sl), text_pivot(adv["d"], mix["slide_mm"]), text_rot(mix["rotate_deg"])))
    if adv["d_plausible"]:
        a2 += (tl(" The error of the distance alone (%s mm) is within the range of what is possible (d set with a protractor is usually accurate to "
                  "±%s mm), so measure d with a ruler (centre of the arm's rotation axis - centre of the spindle): if it differs from %s mm by ε mm, "
                  "add ε × %s° to the rotation according to the formula and rotate the rest.") % (_n(abs(sl), 2), _n(adv["d_tol_mm"], 1), _n(adv["d"], 1), kk))
    else:
        a2 += (tl(" The error of the distance alone would have to be %s mm - that is significantly more than the accuracy of setting with a "
                  "protractor (±%s mm, which is only ±%s° in δ), so it is far more likely that it is mainly the ROTATION of the cartridge (or a "
                  "difference between the cartridge body and the real direction of the cantilever - the protractor does not see it). Change the "
                  "distance only when you measure it with a ruler as different from %s mm: adjust the found difference ε mm and the rotation by the "
                  "formula (ε × %s°).")
               % (_n(abs(sl), 1), _n(adv["d_tol_mm"], 1), _n(adv["d_share_deg"], 2), _n(adv["d"], 1), kk))
    a2 += (tl(" If you get the split wrong, at the other radii a deviation from the entered setup of at most ≈ %s° per every mm of error in d "
              "remains (the most at a radius of %s mm); even with a complete error (%s mm) it would be ≈ %s°, i.e. less than the whole measured "
              "deviation (%s°).")
           % (_n(adv["resid_per_mm"], 2), _n(adv["resid_r"], 0), _n(abs(sl), 1), _n(adv["resid_wrong"], 2), _n(abs(diff), 2)))
    return [a1, a2]


def unsure_lines(adv, pred, alt_diff, setting_text):
    """Recommendation when the sign of δ cannot be determined from a single measurement: one small step and a differential verification (the application determines the sign from the difference of two measurements)."""
    r, diff = adv["r"], adv["diff"]
    step = float(np.sign(diff) * min(STEP_UNSURE_DEG, abs(diff)))
    sl_step = float(-step / adv["sd"]) if adv["sd"] else float("nan")
    return [(tl("Tonearm geometry (EXTRA): the sign cannot be determined from a single measurement, so neither can the exact size of the "
                "intervention (the deviation from the setup is ≈ %s° to %s°). The safest procedure: make ONE small step - %s (or shift the base "
                "with the micrometer by ≈ %s mm %s) -, enter it in the Setup (Tonearm geometry) and repeat Track 9 (the track alone is enough; the "
                "radius and calibration are taken from the previous whole side in the history). From the difference of the two measurements the "
                "application determines the sign and says how much more to adjust. The goal is agreement with the setup (%s° at this radius), not "
                "δ = 0.")
             % (_n(min(abs(diff), abs(alt_diff)), 1), _n(max(abs(diff), abs(alt_diff)), 1), text_rot(step), _n(abs(sl_step), 1), tl("away from the spindle") if sl_step > 0 else tl("towards the spindle"),
                _n(pred, 2, True)))]
