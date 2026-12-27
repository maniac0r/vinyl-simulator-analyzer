"""Defects of the test LP itself (and of the platter): eccentricity (off-centre hole), warp, periodic failures.

Eccentricity: an offset of the centre of the groove relative to the axis of rotation by `e` causes a variation of the groove velocity under the stylus
Δv/v ≈ e/r with the period of one revolution (f_rot = rpm / 60) - it shows up as a 1× component in the FM spectrum of the measuring tone.
Warp: vertical oscillations of the stylus with the period of the revolution (1-3×) - in the spectrum of the vertical component (L−R) below ~8 Hz.
Masking: the components at the revolution frequencies can be subtracted from the speed variation (W&F), so that a defect of the LP
does not worsen the evaluation of the turntable; at the same time the user is told that these defects are in the recording.
"""
from .i18n import tl
import numpy as np
from scipy import signal
from .dsp import inst_freq, phase_slope_freq, db
from .analyzers.common import num


def fm_deviation(x, fs, f_est, bw=None, out_fs=100.0):
    """FM demodulation of a tone. Returns (dev [%] sampled at out_fs, out_fs, f_mean) - dev has its mean value removed."""
    bw = bw or max(0.06 * f_est, 30.0)
    f_inst, env, ph = inst_freq(x, fs, max(1.0, f_est - bw), f_est + bw)
    f_mean = phase_slope_freq(ph, fs)
    lp = min(30.0, 0.4 * out_fs)
    sos = signal.butter(4, lp / (fs / 2.0), output="sos")
    fl = signal.sosfiltfilt(sos, f_inst)
    q = max(1, int(fs // out_fs))
    fo = fs / q
    fl = signal.resample_poly(fl, 1, q) if q > 1 else fl
    trim = int(0.8 * fo)
    dev = (fl / f_mean - 1.0) * 100.0
    dev = dev[trim:-trim] if len(dev) > 4 * trim else dev
    return dev - np.mean(dev), fo, f_mean


def _lsq_comb(t, y, f, ks):
    cols = [np.ones_like(t), t - t.mean(), (t - t.mean()) ** 2]
    for k in ks:
        cols += [np.cos(2 * np.pi * k * f * t), np.sin(2 * np.pi * k * f * t)]
    A = np.column_stack(cols)
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    return A, coef


def eccentricity(dev, fo, f_rot_nom, search=0.06, harmonics=(1, 2, 3)):
    """Components of the variation at the revolution frequency. Returns a dict or None (the recording is too short).

    Keys: f_rot, amp[k] (peak, %), snr_db[k] (distance from the surroundings, dB), detected (list of k), mask (time series of the components 1×…3× in %,
    the same length as dev).
    """
    n = len(dev)
    T = n / fo
    if T < 4.0 / f_rot_nom:
        return None
    t = np.arange(n) / fo
    # coarse determination of the revolution frequency at a reduced sampling rate (faster)
    qd = max(1, int(fo // 100))
    dd = signal.resample_poly(dev, 1, qd) if qd > 1 else dev
    fd = fo / qd
    td = np.arange(len(dd)) / fd
    best = None
    for f in np.linspace(f_rot_nom * (1 - search), f_rot_nom * (1 + search), 61):
        A, coef = _lsq_comb(td, dd, f, (1,))
        v = float(np.sum((dd - A @ coef) ** 2))
        if best is None or v < best[0]:
            best = (v, f)
    f_rot = best[1]
    A, coef = _lsq_comb(t, dev, f_rot, harmonics)
    amp = {}
    for i, k in enumerate(harmonics):
        amp[k] = float(np.hypot(coef[3 + 2 * i], coef[4 + 2 * i]))
    mask = A[:, 3:] @ coef[3:]
    # distance of the component from the surroundings: amplitude spectrum (Hann) and the median of the surrounding bins
    w = np.hanning(len(dd))
    nfft = 1 << int(np.ceil(np.log2(len(dd) * 4)))
    X = np.abs(np.fft.rfft((dd - np.mean(dd)) * w, nfft)) * 2.0 / np.sum(w)
    fx = np.fft.rfftfreq(nfft, 1.0 / fd)
    snr = {}
    for k in harmonics:
        fk = k * f_rot
        band = (fx > max(0.15, fk - 0.6)) & (fx < fk + 0.6) & (np.abs(fx - fk) > 0.12)
        pk = np.abs(fx - fk) < 0.03 * max(1, k) * f_rot
        if not np.any(band) or not np.any(pk):
            snr[k] = 0.0
            continue
        snr[k] = float(20 * np.log10(max(np.max(X[pk]), 1e-12) / max(np.median(X[band]), 1e-12)))
    detected = [k for k in harmonics if snr[k] >= 10.0 and amp[k] >= 0.008]
    return dict(f_rot=f_rot, amp=amp, snr_db=snr, detected=detected, mask=mask, T=T)


def offset_mm(amp_pct, radius_mm=110.0):
    """Equivalent offset of the centre of the groove at the radius radius_mm (Δv/v = e/r)."""
    return amp_pct / 100.0 * radius_mm


def warp(x_lr, fs, f_rot, band=(0.3, 8.0)):
    """LP warp from the vertical component (L−R)/2 below ~8 Hz. x_lr is (n, 2). Returns a dict or None."""
    n = len(x_lr)
    if n < 6.0 * fs:
        return None
    x = x_lr.astype(np.float64)
    ver = 0.5 * (x[:, 0] - x[:, 1])
    lat = 0.5 * (x[:, 0] + x[:, 1])
    out = {}
    for nm, v in (("ver", ver), ("lat", lat)):
        q1 = max(1, int(fs // 2000))
        y = signal.resample_poly(v, 1, q1) if q1 > 1 else v
        f1 = fs / q1
        q2 = max(1, int(f1 // 100))
        y = signal.resample_poly(y, 1, q2) if q2 > 1 else y
        f2 = f1 / q2
        y = y[int(2 * f2):-int(2 * f2)] if len(y) > 8 * f2 else y
        out[nm] = (y - np.mean(y), f2)
    yv, f2 = out["ver"]
    yl, _ = out["lat"]
    sos = signal.butter(3, [band[0] / (f2 / 2), min(band[1], 0.45 * f2) / (f2 / 2)], btype="band", output="sos")
    bv, bl = signal.sosfiltfilt(sos, yv), signal.sosfiltfilt(sos, yl)
    rms_v, rms_l = float(np.std(bv)), float(np.std(bl))
    nn = len(yv)
    w = np.hanning(nn)
    nfft = 1 << int(np.ceil(np.log2(nn * 4)))
    X = np.abs(np.fft.rfft((yv - np.mean(yv)) * w, nfft)) * 2.0 / np.sum(w)
    fx = np.fft.rfftfreq(nfft, 1.0 / f2)
    pk = {}
    inb = (fx >= band[0]) & (fx <= band[1])
    for k in (1, 2, 3, 4):
        fk = k * f_rot
        if fk > band[1]:
            continue
        sel = np.abs(fx - fk) < 0.08 * max(1.0, k) * f_rot * 0.5
        ref = inb & (np.abs(fx - fk) > 0.12) & (np.abs(fx - fk) < 0.8)
        if not np.any(sel) or not np.any(ref):
            continue
        pk[k] = (float(np.max(X[sel])), float(20 * np.log10(max(np.max(X[sel]), 1e-12) / max(np.median(X[ref]), 1e-12))))
    synchro = [k for k, (a, s_) in pk.items() if s_ >= 12.0]
    if not any(k in (1, 2) for k in synchro):      # the warp must show up at 1× or 2× the revolution
        synchro = []
    return dict(rms_ver=rms_v, rms_lat=rms_l, peaks=pk, synchro=synchro, f2=f2, spectrum=(fx[inb], X[inb]),
                ver_dominant=rms_v > 1.4 * rms_l)


def periodicity(flag, dt, f_rot, min_events=4):
    """Do events (flag=True) repeat with the period of the revolution? Returns dict(k, ratio_db) or None."""
    flag = np.asarray(flag, float)
    if flag.sum() < min_events or len(flag) * dt < 5.0 / f_rot:
        return None
    y = flag - flag.mean()
    n = len(y)
    nfft = 1 << int(np.ceil(np.log2(n * 8)))
    X = np.abs(np.fft.rfft(y * np.hanning(n), nfft)) ** 2
    fx = np.fft.rfftfreq(nfft, dt)
    base = (fx > 0.2) & (fx < 0.5 / dt * 0.9)
    med = float(np.median(X[base])) + 1e-30
    best = None
    for k in (1, 2, 3):
        sel = np.abs(fx - k * f_rot) < 0.04 * k * f_rot
        if not np.any(sel):
            continue
        r = 10 * np.log10(max(float(np.max(X[sel])), 1e-30) / med)
        if best is None or r > best[1]:
            best = (k, r)
    return dict(k=best[0], ratio_db=best[1], periodic=best[1] >= 12.0) if best else None


# ------------------------------------------------------------------ writing into the result
def add_eccentricity(res, ecc, setup, radius_mm=110.0):
    """Adds metrics/findings about the eccentricity. Returns True if the 1× component is significant."""
    if ecc is None:
        return False
    a1 = ecc["amp"].get(1, 0.0)
    res.add(tl("Eccentricity (1× rotation component) - peak"), num(a1, 3) + " %" + ("" if 1 in ecc["detected"] else tl(" (not detected)")),
            tl("rotation frequency %s Hz; distance from the surroundings %s dB") % (num(ecc["f_rot"], 3), num(ecc["snr_db"].get(1, 0.0), 0)))
    res.key["ecc_pct"] = a1
    res.key["ecc_f_rot"] = ecc["f_rot"]
    if 1 in ecc["detected"]:
        e = offset_mm(a1, radius_mm)
        res.key["ecc_detected"] = 1.0
        res.add(tl("Estimate of the off-centre of the groove centre"), "≈ %s mm" % num(e, 2), tl("from Δv/v = e/r at an estimated radius of %d mm (indicative)") % radius_mm)
        res.key["ecc_mm"] = e
        sev = "info" if a1 < 0.7 else "warn"      # eccentricity is a defect of the LP/its placement, not of the cartridge setup - a warning only for a large one (≳ 0.8 mm)
        res.find(sev, tl("Detected eccentricity: speed variation %s %% (peak) with the period of one revolution (%s Hz), which corresponds to an off-centre "
                         "of the groove centre of ≈ %s mm. It is a fault of the LP (off-centre hole) or of its seating on the platter - not of the "
                         "cartridge setup.") %
                 (num(a1, 2), num(ecc["f_rot"], 2), num(e, 1)))
        res.notes.append(("info", tl("The LP eccentricity was subtracted (masked) from the W&F measurement - values marked “after subtraction” do not contain it. To "
                                     "tell an off-centre LP from a faulty platter/bearing use the tool “Eccentricity: comparison of two measurements” (LP rotated by "
                                     "90° on the platter) or repeat the measurement with another LP. When analysing a whole side the dependence on the groove radius is "
                                     "evaluated in addition.")))
        return True
    return False


def add_warp(res, wp):
    if wp is None:
        return False
    res.add(tl("Subsonic oscillations vertical / lateral (0.3-8 Hz), RMS"), tl("%s / %s dBFS") % (num(float(db(wp["rms_ver"])), 1), num(float(db(wp["rms_lat"])), 1)),
            tl("vertical (L−R)/2 vs lateral (L+R)/2 below 8 Hz; excluding DC"))
    if wp["peaks"]:
        s = ", ".join("%d× %s dB" % (k, num(sn, 0)) for k, (a, sn) in sorted(wp["peaks"].items()))
        res.add(tl("Components at the rotation frequencies in the vertical component"), s, tl("distance from the surrounding spectrum"))
    res.key["warp_ver_dbfs"] = float(db(wp["rms_ver"]))
    if wp["synchro"] and wp["ver_dominant"]:
        k_txt = ", ".join("%d×" % k for k in wp["synchro"])
        res.key["warp_detected"] = 1.0
        res.find("info", tl("Detected LP warp: vertical oscillations of the stylus repeat with the rotation (%s revolutions) and dominate over the lateral "
                            "component. It is a fault of the LP pressing/storage (warp), not of the turntable setup. It can worsen the tracking and THD "
                            "measured on this LP and excite the arm resonance.") % k_txt)
        return True
    return False


def add_periodic_failures(res, bad, dt, f_rot, label=tl("tracking failures")):
    pr = periodicity(bad, dt, f_rot)
    if pr and pr["periodic"]:
        res.find("info", tl("Frames with distortion repeat with the period of %s× the LP rotation (distance %s dB): it is probably damage/warp of the LP at "
                            "one place of the circumference, not the general cartridge setup.") % (pr["k"], num(pr["ratio_db"], 0)))
        res.key["bad_periodic"] = 1.0
        return True
    return False
