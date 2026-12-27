"""Electronic verification of the tonearm geometry from the LP signal (EXTRA - not in the instructions of the test LPs).

Principle. If the longitudinal axis of the cartridge is rotated by the tangential error δ relative to the tangent of the groove, the stylus reads the groove with a shift along the track Δs = Y·tg δ
(Y = instantaneous lateral excursion of the groove). The time shift τ = Y·tg δ / v (v = peripheral speed of the groove) causes:
  * with the IMD track (60 Hz + 4 kHz) a phase (FM) modulation of the 4 kHz carrier with the index φ = ω_c · a60 · tg δ / v, which is in phase with the EXCURSION (not the velocity)
    of 60 Hz - unlike the amplitude (AM) component of the IMD, which is produced by VTA/SRA and by non-linearity of the tracking;
  * with a pure tone a second harmonic h2 = U · tg δ / (2 v) (U = groove velocity) - this is NOT USED here: the distortion of the cut and of the cartridge gives a 2H of the same order
    and in phase it cannot be reliably separated from the TAE (simulation: 0.3 % of foreign 2H = an error of ±3°).
Both quantities depend on the radius of the groove and change with d (distance of the arm pivot - spindle) and β (rotation of the cartridge in the headshell).

The output is not always an unambiguous angle: the sign of δ cannot be determined from a single measurement (the polarity of the whole chain is not known) - it is determined from the a priori geometry
or, reliably, from a DIFFERENTIAL measurement (shift of the micrometer by a known value). The absolute size requires a level calibration from Track 1 (7 cm/s).
"""
from .i18n import tl, dec
import math

import numpy as np
from scipy import signal

from . import geometry, riaa
from .dsp import bandpass

U_REF_MS = 0.07           # peak groove velocity of the 1 kHz reference tone (AP Track 1: 7 cm/s)
NSEG = 8


def riaa_phase_deg(f):
    """Absolute phase of the RIAA playback curve [°] (voltage versus groove velocity; a real preamp has it, only the amplitude is normalised)."""
    return float(np.degrees(np.angle(riaa._h(f))))


def _trim(n, fs, sec):
    k = int(sec * fs)
    return k, n - k


def _theta(s, fs, f0, hw):
    """Phase of the fundamental (unwrapped) from the analytic signal in the band f0 ± hw + amplitude."""
    z = signal.hilbert(bandpass(s, fs, max(f0 - hw, 1.0), f0 + hw, order=4))
    return np.unwrap(np.angle(z)), np.abs(z)


def _regress(y, th, nh):
    """Least squares y ≈ Σ_n c_n cos(nθ) + s_n sin(nθ) (n = 1..nh) + constant. Returns an array (nh, 2)."""
    cols = [np.ones_like(th)]
    for n in range(1, nh + 1):
        cols += [np.cos(n * th), np.sin(n * th)]
    X = np.stack(cols, 1)
    c, *_ = np.linalg.lstsq(X, y, rcond=None)
    return c[1:].reshape(nh, 2)


def _seg_stats(y, th, nh, nseg=NSEG):
    """Regression over the whole section + standard deviation of the mean from `nseg` equally long sub-sections (includes speed variation as well as noise)."""
    full = _regress(y, th, nh)
    n = len(y)
    if n < nseg * 200:
        return full, np.full_like(full, np.nan)
    parts = []
    for i in range(nseg):
        a, b = i * n // nseg, (i + 1) * n // nseg
        parts.append(_regress(y[a:b], th[a:b], nh))
    parts = np.array(parts)
    return full, parts.std(axis=0, ddof=1) / math.sqrt(nseg)


# ------------------------------------------------------------------ IMD (60 Hz + 4 kHz): decomposition into AM and PM
def imd_am_pm(s, fs, f1, f2, nh=3, trim_s=0.5, hp_hz=12.0):
    """Decomposition of the 4 kHz ± n·60 Hz sidebands into an amplitude (AM) and a phase (PM = FM) modulation of the carrier.

    Returns a dict: am[n-1] = (c, s), pm[n-1] = (c, s) [harmonics n = 1..nh relative to the phase θ60 of the 60 Hz tone; AM relative to the carrier, PM in radians],
    standard deviations am_sig, pm_sig, rms values am_rms, pm_rms, amplitudes B60 (peak, signal units) and B4, and the check imd_chk = √(am²+pm²)."""
    s = np.asarray(s, dtype=np.float64)
    th, _ = _theta(s, fs, f1, 10.0)
    z = signal.hilbert(bandpass(s, fs, f2 - 6.0 * f1, f2 + 6.0 * f1, order=4))
    A = np.abs(z)
    ph = np.unwrap(np.angle(z))
    t = np.arange(len(s)) / fs
    k = np.polyfit(t, ph, 1)
    ph = ph - np.polyval(k, t)
    am = A / max(float(np.mean(A)), 1e-30) - 1.0
    sos = signal.butter(4, hp_hz / (0.5 * fs), btype="high", output="sos")
    ph = signal.sosfiltfilt(sos, ph)
    am = signal.sosfiltfilt(sos, am)
    a, b = _trim(len(s), fs, trim_s)
    if b - a < 4000:
        a, b = 0, len(s)
    pm_c, pm_sg = _seg_stats(ph[a:b], th[a:b], nh)
    am_c, am_sg = _seg_stats(am[a:b], th[a:b], nh)
    s60, _ = _seg_stats(s[a:b], th[a:b], 1)
    B60 = float(math.hypot(*s60[0]))
    pm_rms = float(math.sqrt(np.sum(pm_c ** 2) / 2.0))
    am_rms = float(math.sqrt(np.sum(am_c ** 2) / 2.0))
    return dict(am=am_c, pm=pm_c, am_sig=am_sg, pm_sig=pm_sg, am_rms=am_rms, pm_rms=pm_rms, B60=B60, B4=float(np.mean(A[a:b])),
                imd_chk=float(math.hypot(am_rms, pm_rms)), f1=f1, f2=f2)


def pm_tae(k, kq, sk, b60, f1, f2, r_mm, rpm, b_ref, u_ref_ms=U_REF_MS, sig_r_mm=5.0):
    """From the values stored by the IMD analysis (k, kq = PM component in the direction/quadrature expected from the 60 Hz excursion, sk = uncertainty of k, b60 = amplitude of 60 Hz
    in the sum L+R) and from the calibration (b_ref = amplitude of the sum L+R at the 1 kHz, 7 cm/s reference, in the same units) estimates the tangential error.

    K = ω_c · a60 · tg δ / v (the output phase is −ω_c·τ, hence δ = −K·v/(ω_c·a60) with the “normal” polarity). Returns a dict: tan, delta_deg (for the normal polarity;
    with the opposite one it has the opposite sign), sig_deg (statistical uncertainty), rel_sys (systematic: radius ±sig_r_mm, calibration, RIAA at 60 Hz), u60 [m/s], a60_um, v, off_deg
    (angle between the measured PM phasor and the one expected from the excursion: close to 0° = pure TAE)."""
    pg = float(riaa.playback_gain(f1))
    u60 = u_ref_ms * (b60 / b_ref) / pg
    a60 = u60 / (2.0 * math.pi * f1)
    v = 2.0 * math.pi * (r_mm * 1e-3) * rpm / 60.0
    wc = 2.0 * math.pi * f2
    scale = v / (wc * a60)
    tan = -k * scale
    off = math.degrees(math.atan2(abs(kq), abs(k))) if (abs(k) + abs(kq)) > 1e-12 else float("nan")
    sig = math.degrees(math.atan(abs(sk * scale))) if np.isfinite(sk) else float("nan")
    return dict(tan=float(tan), delta_deg=float(math.degrees(math.atan(tan))), sig_deg=float(sig), u60=float(u60), a60_um=float(a60 * 1e6),
                v=float(v), off_deg=float(off), scale=float(scale), rel_sys=float(math.hypot(sig_r_mm / max(r_mm, 1.0), 0.10)))


# ------------------------------------------------------------------ deciding the sign and the differential measurement
SIGN_CLEAR_MIN_DEG = 0.3         # difference between the credibility of the two signs from which the sign is “clear”


def sign_candidates(delta_abs, sig, pred):
    """From the magnitude |δ| and the expected value `pred` (from the declared geometry) selects the more probable sign.

    Two candidates: δ = +|δ| and δ = −|δ|. Deviation from the expectation: Δ± = ±|δ| − pred. The more probable one is the one with the smaller |Δ| (a priori the real
    geometry is expected to be close to the declared one). The sign is “clear” if the other candidate is further away by at least twice as much and by SIGN_CLEAR_MIN_DEG.
    Returns dict(sign, delta, diff (Δ of the selected one), alt_diff, clear)."""
    dp, dm = delta_abs - pred, -delta_abs - pred
    if abs(dp) <= abs(dm):
        sign, best, alt = 1, dp, dm
    else:
        sign, best, alt = -1, dm, dp
    clear = abs(alt) >= 2.0 * abs(best) + SIGN_CLEAR_MIN_DEG
    return dict(sign=sign, delta=sign * delta_abs, diff=float(best), alt_diff=float(alt), clear=bool(clear))


def diff_resolve(hat_cur, hat_prev, pred_cur, pred_prev, sig_cur=0.0, sig_prev=0.0, min_step_deg=0.25):
    """Differential measurement: between two measurements the geometry was changed by a known value (the assumed change of δ = pred_cur − pred_prev).

    `hat_*` are estimates of δ with the “normal” polarity of the chain; the real δ = pol · hat. The polarity pol = ±1 is determined so that the measured change
    pol·(hat_cur − hat_prev) agrees with the assumed one. Unambiguous only if the assumed change is large enough relative to the uncertainty.

    Returns None (the change is too small) or dict(pol, step_pred, step_meas, ratio, delta_cur (signed), diff (δ_cur − pred_cur), clear)."""
    step = pred_cur - pred_prev
    sig = math.hypot(sig_cur, sig_prev)
    if abs(step) < max(min_step_deg, 3.0 * sig):
        return None
    m = hat_cur - hat_prev
    e_p, e_m = abs(m - step), abs(-m - step)
    pol = 1 if e_p <= e_m else -1
    e_best, e_alt = min(e_p, e_m), max(e_p, e_m)
    clear = e_alt >= 2.0 * e_best + 0.5 * abs(step) * 0.5
    ratio = (pol * m) / step if abs(step) > 1e-9 else float("nan")
    return dict(pol=pol, step_pred=float(step), step_meas=float(pol * m), ratio=float(ratio), delta_cur=float(pol * hat_cur),
                diff=float(pol * hat_cur - pred_cur), clear=bool(clear))


def side_text_rotate(deg):
    """Text for the rotation of the cartridge (view from above, standard arm)."""
    if abs(deg) < 0.005:
        return tl("no rotation")
    return tl("rotate the cartridge by %s° %s") % (_n(abs(deg), 2), tl("clockwise (seen from above)") if deg > 0 else tl("counter-clockwise (seen from above)"))


def side_text_slide(mm):
    if not np.isfinite(mm) or abs(mm) < 0.005:
        return tl("no arm-base shift")
    return tl("move the tonearm base by %s mm %s") % (_n(abs(mm), 2), tl("away from the spindle (smaller overhang)") if mm > 0 else tl("towards the spindle (larger overhang)"))


def side_text_shift(mm):
    if not np.isfinite(mm) or abs(mm) < 0.005:
        return tl("no cartridge shift")
    return tl("move the cartridge in the headshell by %s mm %s") % (_n(abs(mm), 2), tl("forward (stylus further from the arm, larger overhang)") if mm > 0 else tl("backward (stylus closer to the arm, smaller overhang)"))


def _n(x, nd):
    return dec(("%." + str(nd) + "f") % x)
