"""Geometry of a pivoted tonearm: the tangential angle error (TAE), null points, standard setups (Baerwald, Löfgren A/B, Stevenson).

An arm with an effective length L [mm] (pivot of the arm - stylus tip), a distance pivot - platter spindle d [mm] and an angle
of rotation of the cartridge in the headshell (offset angle) β [°]. For the stylus tip at the radius r from the spindle:

        sin(δ + β) = r / (2 L) + (L² − d²) / (2 L r)            →   δ(r) = asin( … ) − β

δ is the angle between the longitudinal axis of the cartridge and the tangent of the groove (tangential error, tracking angle error). The sign (a standard arm with the pivot
at the right rear and the platter turning clockwise, view from above): δ > 0 = the cartridge is rotated too little clockwise
(it has to be rotated clockwise), δ < 0 = too much. Increasing β (more offset) = rotating the cartridge about the stylus tip clockwise
and decreases δ at all radii by the same value.

The null points (δ = 0) satisfy  r1 + r2 = 2 L sin β  and  r1 · r2 = L² − d²  (for any β and d that give real roots); the overhang = L − d.
"""
from .i18n import tl
import math

import numpy as np

# range of the groove of a 12" LP (the limits for Baerwald/Löfgren/Stevenson follow IEC: 146.05 / 60.325 mm)
R_OUT_MM = 146.05
R_IN_MM = 60.325

PRESETS = {
    # id: (name, inner null point [mm] or a function, outer null point)
    "baerwald": (tl("Baerwald / IEC (Löfgren A)"), 66.0, 120.9),
    "lofgren_b": (tl("Löfgren B"), 70.3, 116.6),
    "stevenson": (tl("Stevenson"), 60.325, 117.4),
}
PRESET_ORDER = ["baerwald", "lofgren_b", "stevenson"]


def nulls_to_geometry(L, r1, r2):
    """From the arm length and two null points returns (d, β[°], overhang).

    Conditions: r1 + r2 = 2 L sin β  and  r1 r2 = L² − d²."""
    s = (r1 + r2) / (2.0 * L)
    if not (0.0 < s < 1.0):
        raise ValueError(tl("The null points are unrealistic for this arm length."))
    beta = math.degrees(math.asin(s))
    d2 = L * L - r1 * r2
    if d2 <= 0:
        raise ValueError(tl("The null points are unrealistic for this arm length."))
    d = math.sqrt(d2)
    return d, beta, L - d


def preset_geometry(L, preset="baerwald"):
    """(d, β, overhang) for a standard setup (`PRESETS`) with the effective length L."""
    _, r1, r2 = PRESETS[preset]
    return nulls_to_geometry(L, r1, r2)


def tae_deg(r, L, d, beta_deg):
    """Tangential angle error δ [°] at the radius r [mm] (an array or a number). NaN if the stylus tip does not reach this radius."""
    r = np.asarray(r, dtype=np.float64)
    s = r / (2.0 * L) + (L * L - d * d) / (2.0 * L * r)
    with np.errstate(invalid="ignore"):
        out = np.degrees(np.arcsin(np.where(np.abs(s) <= 1.0, s, np.nan))) - beta_deg
    return out if out.ndim else float(out)


def null_radii(L, d, beta_deg):
    """(r1, r2) - the radii where δ = 0 (or None if they do not exist)."""
    b = math.radians(beta_deg)
    p = 2.0 * L * math.sin(b)
    q = L * L - d * d
    disc = p * p - 4.0 * q
    if q <= 0 or disc < 0:
        return None
    s = math.sqrt(disc)
    return (0.5 * (p - s), 0.5 * (p + s))


def dtae_dd(r, L, d, beta_deg, h=0.05):
    """∂δ/∂d [°/mm]: by how much δ changes when the pivot of the arm is moved by 1 mm (positive d = further from the spindle), L and β do not change."""
    return (tae_deg(r, L, d + h, beta_deg) - tae_deg(r, L, d - h, beta_deg)) / (2 * h)


def dtae_dbeta(r=None):
    """∂δ/∂β = −1 [°/°] for all radii."""
    return -1.0


def shift_cartridge(L, d, beta_deg, shift_mm):
    """New (L', d, β') after moving the cartridge in the headshell by shift_mm [mm] along its longitudinal axis (+ = stylus tip forward = a larger overhang).

    The stylus tip moves along the axis of the cartridge, the axis stays parallel to the original one, but the line pivot of the arm - stylus tip turns, so β changes too
    (by about 0.07° per 1 mm). Derived in coordinates (without approximation) and verified by an independent calculation."""
    b = math.radians(beta_deg)
    # coordinates: pivot P = (0, 0), stylus tip S = (L, 0) in the direction of the line; the cartridge axis points from the stylus tip backwards at an angle β (±) from the line tip→P
    # the direction of the line tip→P is (−1, 0); the cartridge axis (from the tip backwards) is (−cos β, −sin β) - the sign of β is not important here, only consistent
    ax, ay = -math.cos(b), -math.sin(b)
    sx, sy = L - shift_mm * ax, 0.0 - shift_mm * ay        # the stylus is shifted by shift_mm “forward” (away from the cartridge body) = against the direction (ax, ay)
    L2 = math.hypot(sx, sy)
    # new β = the angle between the cartridge axis and the line tip→P
    ux, uy = -sx / L2, -sy / L2
    cosb = ax * ux + ay * uy
    sinb = abs(ax * uy - ay * ux)
    beta2 = math.degrees(math.atan2(sinb, cosb))
    # the angle can come out with the opposite sign compared to the original setup - keep the orientation
    cross = ax * uy - ay * ux
    cross0 = ax * 0.0 - ay * (-1.0)
    if cross * cross0 < 0:
        beta2 = -beta2
    return L2, d, beta2


def effective_overhang(L, d):
    return L - d


def delta_after(L, d, beta_deg, r, *, slide_mm=0.0, shift_mm=0.0, rotate_deg=0.0):
    """δ(r) after a change of the setup: shift of the arm base along the axis (slide_mm: + = away from the spindle), shift of the cartridge in the headshell (shift_mm: + = stylus tip forward)
    and rotation of the cartridge (rotate_deg: + = clockwise = more offset)."""
    L2, d2, b2 = shift_cartridge(L, d, beta_deg, shift_mm) if shift_mm else (L, d, beta_deg)
    return tae_deg(r, L2, d2 + slide_mm, b2 + rotate_deg)


def fit_two_nulls_from_delta(L, pts, d0, beta0, sig_d=1.5, sig_b=0.4):
    """Regularised least squares for (d, β) from the measurements δ_i at the radii r_i.

    pts = [(r_mm, delta_deg, sigma_deg)]. As the prior value (d0, β0) is taken with the standard deviations sig_d [mm], sig_b [°]. Returns
    (d, β, covariance 2×2, remainder χ²) or None. Gauss-Newton with a numerical Jacobian (a few iterations are enough)."""
    if not pts:
        return None
    x = np.array([d0, beta0], dtype=float)
    pr = np.array([d0, beta0], dtype=float)
    ps = np.array([sig_d, sig_b], dtype=float)
    r = np.array([p[0] for p in pts], dtype=float)
    y = np.array([p[1] for p in pts], dtype=float)
    s = np.array([max(p[2], 1e-3) for p in pts], dtype=float)

    def model(v):
        return tae_deg(r, L, v[0], v[1])

    cov = None
    for _ in range(25):
        f0 = model(x)
        J = np.empty((len(r), 2))
        for j in range(2):
            h = 0.01 if j == 0 else 0.002
            xp, xm = x.copy(), x.copy()
            xp[j] += h
            xm[j] -= h
            J[:, j] = (model(xp) - model(xm)) / (2 * h)
        W = 1.0 / s
        A = np.vstack([J * W[:, None], np.diag(1.0 / ps)])
        b = np.concatenate([(y - f0) * W, (pr - x) / ps])
        try:
            dx, *_ = np.linalg.lstsq(A, b, rcond=None)
            cov = np.linalg.inv(A.T @ A)
        except np.linalg.LinAlgError:
            return None
        x = x + dx
        if np.max(np.abs(dx / np.array([0.01, 0.002]))) < 1e-3:
            break
    res = (y - model(x)) / s
    return float(x[0]), float(x[1]), cov, float(np.sum(res ** 2))


def apply_changes(L, d, beta_deg, slide_mm=0.0, shift_mm=0.0, rotate_deg=0.0):
    """New (L', d', β') after moving the cartridge in the headshell (shift_mm), moving the arm base (slide_mm: + = away from the spindle) and rotating the cartridge
    (rotate_deg: + = clockwise = more offset). Order: shift of the cartridge → shift of the base → rotation."""
    if shift_mm:
        L, d, beta_deg = shift_cartridge(L, d, beta_deg, shift_mm)
    return L, d + slide_mm, beta_deg + rotate_deg


def reference_geometry(L, preset="baerwald", d=0.0, beta_deg=0.0):
    """Starting geometry (d, β, overhang): with `preset == "custom"` (or if both d and β are given) the given values, otherwise the standard setup for the length L."""
    if preset == "custom" or (d > 0 and beta_deg > 0):
        if d <= 0 or beta_deg <= 0:
            raise ValueError(tl("For a custom setup enter both the pivot-to-spindle distance and the cartridge offset angle."))
        return d, beta_deg, L - d
    return preset_geometry(L, preset if preset in PRESETS else "baerwald")


def correction_options(L, d, beta_deg, r_mm, d_delta_deg):
    """How to remove the deviation `d_delta_deg` (= δ_measured − δ_expected) at the radius r_mm. Returns a dict with three equivalent interventions:
    rotate_deg (rotation of the cartridge; + = clockwise), slide_mm (shift of the arm base; + = away from the spindle) and shift_mm (shift of the cartridge in the headshell; + = stylus tip forward)."""
    out = {"rotate_deg": float(d_delta_deg)}              # δ decreases by 1° per 1° of rotation clockwise
    sd = dtae_dd(r_mm, L, d, beta_deg)
    out["slide_mm"] = float(-d_delta_deg / sd) if abs(sd) > 1e-6 else float("nan")
    # shift: the sensitivity numerically
    h = 0.05
    L1, _, b1 = shift_cartridge(L, d, beta_deg, h)
    L2, _, b2 = shift_cartridge(L, d, beta_deg, -h)
    ss = (tae_deg(r_mm, L1, d, b1) - tae_deg(r_mm, L2, d, b2)) / (2 * h)
    out["shift_mm"] = float(-d_delta_deg / ss) if abs(ss) > 1e-6 else float("nan")
    out["sens_slide"] = float(sd)
    out["sens_shift"] = float(ss)
    return out
