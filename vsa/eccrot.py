"""Eccentricity: comparison of two (or more) measurements with the LP rotated on the platter - distinguishing an off-centre LP from a turntable fault.

Principle. Eccentricity (offset of the centre of the groove relative to the axis of rotation) shows up as a speed variation Δv/v with the period of one revolution.
This variation is a vector (amplitude + phase). The phase refers to a fixed point of the LP - the start of the track (the onset of the tone): z(t) = Re[ z · e^{jλ(t)} ],
λ(t) = 2π f_rot (t − t_onset).
  * A component bound to the LP (off-centre hole/centre of the groove) ALWAYS has the same phase relative to the start of the track - rotating the LP does not change it.
  * A component bound to the platter/spindle/bearing has a phase shifted relative to the start of the track by the angle of the LP rotation.
Measurement k (LP rotated by φ_k in the direction of rotation of the platter, φ_1 = 0):  z_k = z_LP + z_G · e^{−jφ_k}.
Seen from above the platter turns clockwise, so rotating the LP clockwise has φ_k > 0 and counter-clockwise φ_k < 0.
(The phase λ(t) grows with time in the direction of rotation of the platter; rotating the LP against the direction of rotation shifts the phase of the component bound to the platter the opposite way.)
From two measurements both components are determined exactly, from three or more by least squares (the remainder shows whether the model fits - e.g. the LP settles differently
on the spindle each time it is placed).
"""
from .i18n import tl, PERIOD
import numpy as np
from scipy import signal

from .dsp import decimate_to, bandpass, inst_freq, phase_slope_freq, peak_freq
from .analyzers.common import AnalysisError, num


# ------------------------------------------------------------------ a single measurement
def tone_onset(x, fs, f_est, plateau_frac=0.5):
    """Exact onset time of the tone [s] in the section `x` (1-D): the first moment when the envelope (band-pass filter around f_est) exceeds `plateau_frac` of the plateau."""
    bp = bandpass(x, fs, f_est * 0.85, f_est * 1.15)
    env = np.abs(signal.hilbert(bp))
    k = max(1, int(0.004 * fs))
    env = np.convolve(env, np.ones(k) / k, mode="same")
    n = len(env)
    plateau = float(np.median(env[n // 4: 3 * n // 4]))
    if plateau <= 0:
        raise AnalysisError(tl("There is no tone in the section - check the track."))
    idx = np.flatnonzero(env > plateau_frac * plateau)
    if idx.size == 0:
        raise AnalysisError(tl("The onset of the tone was not found."))
    return float(idx[0] / fs), float(idx[-1] / fs)


def _dev_series(s, fs, f_est, out_fs=100.0):
    """FM demodulation of a tone on a time relative to the start of `s`. Returns (t [s], dev [%], f_mean)."""
    bw = max(0.06 * f_est, 30.0)
    f_inst, env, ph = inst_freq(s, fs, max(1.0, f_est - bw), f_est + bw)
    f_mean = phase_slope_freq(ph, fs)
    lp = min(30.0, 0.4 * out_fs)
    sos = signal.butter(4, lp / (fs / 2.0), output="sos")
    fl = signal.sosfiltfilt(sos, f_inst)
    q = max(1, int(fs // out_fs))
    fo = fs / q
    fl = signal.resample_poly(fl, 1, q) if q > 1 else fl
    trim = int(0.8 * fo)
    dev = (fl / f_mean - 1.0) * 100.0
    t = np.arange(len(dev)) / fo                       # resample_poly: output j corresponds to input j·q ⇒ time j/fo from the start of the section
    if len(dev) > 4 * trim:
        dev, t = dev[trim:-trim], t[trim:-trim]
    return t, dev - np.mean(dev), fo, f_mean


def _design(t, f, ks=(1,)):
    cols = [np.ones_like(t), t - t.mean(), (t - t.mean()) ** 2]
    for k in ks:
        cols += [np.cos(2 * np.pi * k * f * t), np.sin(2 * np.pi * k * f * t)]
    return np.column_stack(cols)


def _fit_rot(t, dev, f_nom, search=0.05):
    """Revolution frequency: coarse + fine search for the minimum of the remainder for a model with a 1× component."""
    td = t[:: max(1, int(len(t) // 6000))]
    dd = dev[:: max(1, int(len(t) // 6000))]
    best = None
    for f in np.linspace(f_nom * (1 - search), f_nom * (1 + search), 81):
        A = _design(td, f)
        c, *_ = np.linalg.lstsq(A, dd, rcond=None)
        v = float(np.sum((dd - A @ c) ** 2))
        if best is None or v < best[0]:
            best = (v, f)
    f0 = best[1]
    step = f_nom * 2 * search / 80
    best = None
    for f in np.linspace(f0 - step, f0 + step, 81):
        A = _design(td, f)
        c, *_ = np.linalg.lstsq(A, dd, rcond=None)
        v = float(np.sum((dd - A @ c) ** 2))
        if best is None or v < best[0]:
            best = (v, f)
    return best[1]


def ecc_vector(x, fs, f_nom, f_rot_nom, mode="mono"):
    """Eccentricity vector of one measurement.

    x - (n, 2) section containing the whole track (even with margins of silence is enough), fs - sampling rate, f_nom - nominal frequency of the tone, f_rot_nom - nominal
    revolution frequency [Hz]. Returns dict(z, amp, phase_deg, f_rot, snr_db, sigma, stability, t_on, duration)."""
    xd, fsd = decimate_to(np.asarray(x)[:, :2], fs, 48000.0)
    s = {"left": xd[:, 0], "right": xd[:, 1], "antiphase": xd[:, 0] - xd[:, 1]}.get(mode, xd[:, 0] + xd[:, 1])
    f_est = peak_freq(s, fsd, f_nom * 0.9, f_nom * 1.1)
    t_on, t_off = tone_onset(s, fsd, f_est)
    i_on, i_off = int(round(t_on * fsd)), int(round(t_off * fsd))
    if (i_off - i_on) / fsd < 8.0 / max(f_rot_nom, 0.1):
        raise AnalysisError(tl("The tone is too short to determine the eccentricity (at least ~8 revolutions of the LP are needed, i.e. ≳ 15 s)."))
    t, dev, fo, f_mean = _dev_series(s[i_on:i_off], fsd, f_est)
    f_rot = _fit_rot(t, dev, f_rot_nom)
    A = _design(t, f_rot)
    c, *_ = np.linalg.lstsq(A, dev, rcond=None)
    a, b = float(c[3]), float(c[4])
    z = complex(a, -b)                    # dev = Re(z e^{jλ}) = a cos λ + b sin λ  ⇒  z = a − j b
    resid = dev - A @ c
    # noise of the vector z: from the variance of the remainder (white noise) - modestly increased, because the remainder is not white (wow, flutter)
    sigma = float(np.std(resid) * np.sqrt(2.0 / len(t)) * 3.0)
    # spectral distance from the surroundings (as in defects.eccentricity)
    nn = len(dev)
    w = np.hanning(nn)
    nfft = 1 << int(np.ceil(np.log2(nn * 4)))
    X = np.abs(np.fft.rfft((dev - dev.mean()) * w, nfft)) * 2.0 / np.sum(w)
    fx = np.fft.rfftfreq(nfft, 1.0 / fo)
    band = (fx > max(0.15, f_rot - 0.6)) & (fx < f_rot + 0.6) & (np.abs(fx - f_rot) > 0.12)
    pk = np.abs(fx - f_rot) < 0.04 * f_rot
    snr = float(20 * np.log10(max(np.max(X[pk]), 1e-12) / max(np.median(X[band]), 1e-12))) if np.any(band) and np.any(pk) else 0.0
    # stability: first vs second half (the same phase reference)
    half = len(t) // 2
    zs = []
    for sl in (slice(0, half), slice(half, None)):
        Ah = _design(t[sl], f_rot)
        ch, *_ = np.linalg.lstsq(Ah, dev[sl], rcond=None)
        zs.append(complex(ch[3], -ch[4]))
    stability = float(abs(zs[0] - zs[1]) / max(abs(z), 1e-9))
    return dict(z=z, amp=abs(z), phase_deg=float(np.degrees(np.angle(z))), f_rot=float(f_rot), snr_db=snr, sigma=max(sigma, 1e-4),
                stability=stability, t_on=float(t_on), duration=float((i_off - i_on) / fsd), f_mean=float(f_mean))


# ------------------------------------------------------------------ comparison
def decompose(zs, angles_deg, ccw=True):
    """Decomposes the measurements into a component bound to the LP and to the turntable (platter/spindle/bearing).

    zs - complex vectors of the measurements, angles_deg - by how many degrees the LP was rotated relative to the first measurement (the first = 0),
    ccw - the LP was rotated counter-clockwise seen from above (i.e. against the direction of rotation of the platter); False = clockwise (as the platter turns).
    Returns dict(z_lp, z_dev, resid[…], cond)."""
    # φ_k measured in the direction of rotation of the platter (clockwise seen from above): a counter-clockwise rotation is negative
    phis = np.radians(np.asarray(angles_deg, float)) * (-1.0 if ccw else 1.0)
    M = np.column_stack([np.ones(len(zs), complex), np.exp(-1j * phis)])
    z = np.asarray(zs, complex)
    sol, *_ = np.linalg.lstsq(M, z, rcond=None)
    resid = z - M @ sol
    return dict(z_lp=complex(sol[0]), z_dev=complex(sol[1]), resid=resid, cond=float(np.linalg.cond(M)))


def compare(meas, angles_deg, ccw=None):
    """Evaluation of a set of measurements `meas` (outputs of ecc_vector) at the rotations `angles_deg`. ccw=None ⇒ the direction of rotation is not used (range).

    Returns a dict with the keys: verdict (lp | device | mixed | none | unsure), confidence (high | medium | low), text, details."""
    zs = [m["z"] for m in meas]
    angles = list(angles_deg)
    if len(zs) < 2:
        raise AnalysisError(tl("At least two measurements are needed for the comparison."))
    if max(abs(((a - angles[0]) + 180.0) % 360.0 - 180.0) for a in angles) < 20.0:
        raise AnalysisError(tl("The rotation angles of the LP differ by less than 20° - the comparison would not be reliable (recommended 180° - the direction does not matter - or 90°)."))
    sig = float(np.sqrt(np.mean([m["sigma"] ** 2 for m in meas])))
    amp_min = 0.04                          # % - below this value the eccentricity is not measurable (noise, wow)
    out = dict(meas=meas, angles=angles, sigma=sig)
    if max(abs(z) for z in zs) < amp_min:
        out.update(verdict="none", confidence="high",
                   text=tl("The eccentricity is below the limit of measurability (< %s %%) in all measurements - there is nothing to distinguish.") % num(amp_min, 2))
        return out
    # the direction of rotation does not matter at 0°/180° (e^{-jφ} is real); otherwise, with an unknown direction, both are evaluated
    sym = all(abs(np.sin(np.radians(a - angles[0]))) < 0.05 for a in angles)
    variants = [True, False] if (ccw is None and not sym) else [True if ccw is None else bool(ccw)]
    decs = [decompose(zs, angles, c) for c in variants]
    phis = np.radians(np.asarray(angles) - angles[0])
    gap = float(np.min(np.abs(np.exp(-1j * phis[1:]) - 1))) if len(phis) > 1 else 1.0
    sig_dev = sig * np.sqrt(2.0) / max(gap, 0.3)          # uncertainty of the decomposition (rough estimate)
    res_norm = max(float(np.max(np.abs(d["resid"]))) for d in decs)

    # certainty: poor stability of the individual measurements or a large remainder of the model with ≥3 measurements reduce the confidence
    conf = "high"
    reasons = []
    if [m for m in meas if m["stability"] > 0.45]:
        conf = "medium"
        reasons.append(tl("the speed variation is not stable in time (the first and second half of the recording differ by more than 45 %)"))
    if [m for m in meas if m["snr_db"] < 6.0]:
        conf = "low"
        reasons.append(tl("the 1× rotation component does not stand out enough from its surroundings in the speed-variation spectrum (distance < 6 dB)"))
    if len(meas) >= 3 and res_norm > max(0.35 * max(abs(z) for z in zs), 3 * sig):
        conf = "low"
        reasons.append(tl("the measurements cannot be reconciled by a simple model (the LP probably seated differently on the spindle each time)"))

    def classify(d):
        a_dev, a_lp = abs(d["z_dev"]), abs(d["z_lp"])
        if a_dev < 2 * sig_dev + 0.015 and a_lp < 2 * sig_dev + 0.015:
            return "unsure"
        if a_dev <= max(2.0 * sig_dev, 0.2 * a_lp):
            return "lp"
        if a_lp <= max(2.0 * sig_dev, 0.2 * a_dev):
            return "device"
        return "mixed"

    verd = [classify(d) for d in decs]
    a_dev = abs(decs[0]["z_dev"])                     # |z_dev| does not depend on the direction of rotation
    a_lp = [abs(d["z_lp"]) for d in decs]
    a_lp_lo, a_lp_hi = min(a_lp), max(a_lp)
    out.update(a_dev=float(a_dev), a_lp=(float(a_lp_lo), float(a_lp_hi)), decs=decs, sigma_dev=float(sig_dev), resid=float(res_norm),
               variants=variants, reasons=reasons)
    rng = lambda lo, hi: (num(lo, 2) if abs(hi - lo) < 0.005 else "%s-%s" % (num(lo, 2), num(hi, 2)))
    if len(set(verd)) > 1:
        names = {"lp": tl("off-centre LP"), "device": tl("turntable (platter/spindle/bearing)"), "mixed": tl("a mix of the LP and the turntable"), "unsure": tl("unclear")}
        out.update(verdict="unsure", confidence="low")
        out["text"] = (tl("The result depends on the direction in which you rotated the LP: with a counter-clockwise rotation (seen from above) the result "
                          "is %s (LP ≈ %s %%, turntable ≈ %s %%), with a clockwise rotation %s (LP ≈ %s %%, turntable ≈ %s %%). Enter the direction, or "
                          "repeat the measurement with a rotation of 180° - there the direction does not matter.") % (
                           names[verd[0]], num(a_lp[0], 2), num(a_dev, 2), names[verd[1]], num(a_lp[1], 2), num(a_dev, 2)))
        return out
    verdict = verd[0]
    if verdict == "unsure":
        out.update(verdict="unsure", confidence="low")
        out["text"] = tl("The differences between the measurements are within the measurement noise - the eccentricity could not be reliably separated.")
        return out
    if verdict in ("lp", "device") and sig_dev > 0.25 * max(a_dev, a_lp_hi):
        conf = "low" if conf != "high" else "medium"
        reasons.append(tl("the measurement uncertainty is higher than appropriate compared with the size of the eccentricity"))
    out.update(verdict=verdict, confidence=conf, reasons=reasons)
    if verdict == "lp":
        out["text"] = (tl("The eccentricity rotated together with the LP (component bound to the turntable ≈ %s %%, component bound to the LP ≈ %s %%): the "
                          "cause is an off-centre LP (the hole/groove centre does not coincide with the rotation axis). The turntable (platter, spindle, "
                          "bearing) is fine.") % (num(a_dev, 2), rng(a_lp_lo, a_lp_hi)))
    elif verdict == "device":
        out["text"] = (tl("The eccentricity did not change when the LP was rotated (component bound to the turntable ≈ %s %%, component bound to the LP ≈ %s "
                          "%%): the cause is in the turntable - a deflected spindle/platter, play in the bearing or a drive fault with a period of one "
                          "revolution. Try another LP and check the spindle and the platter.") % (
                           num(a_dev, 2), rng(a_lp_lo, a_lp_hi)))
    else:
        out["text"] = (tl("The eccentricity is a mix: component bound to the LP ≈ %s %% and component bound to the turntable ≈ %s %%. Both the off-centre LP "
                          "and the turntable contribute; the larger part comes from %s.") % (rng(a_lp_lo, a_lp_hi), num(a_dev, 2), tl("turntable") if a_dev > a_lp_hi else "LP" if a_lp_hi > a_dev else tl("both equally")))
    return out


def mm_equivalent(amp_pct, radius_mm):
    return amp_pct / 100.0 * radius_mm


# ------------------------------------------------------------------ files and report
def measure_file(path, lp_id, track_no, side, setup, progress=None):
    """Measures the eccentricity vector of the given track from a WAV/FLAC file (a whole LP side, or a file with only this track).

    A long file (> 4 min) is taken as a whole side and the track is found in it automatically; a shorter file is taken as the track itself."""
    from .audioio import AudioSource
    from .catalog import get_track
    from .sides import detect_side, DetectionError
    track = get_track(lp_id, track_no)
    f0 = track.params.get("f0")
    if not f0 or track.analyzer not in ("tone", "wowflutter"):
        raise AnalysisError(tl("Track %d is not a tone track (1 kHz/3150 Hz…) - eccentricity cannot be measured from it. Choose a longer tone track (e.g. AP: "
                               "Track 1, 8 or 10).") % track_no)
    mode = track.params.get("mode", "mono")
    f_nom = f0 * setup.speed_factor
    f_rot_nom = setup.analysis_view().rpm / 60.0       # at 45 rpm the audio is stretched to 33⅓ (AudioSource.stretch), so the revolution frequency is 33⅓/60
    src = AudioSource(path, setup.stretch, getattr(setup, "phono_eq", "riaa"))
    try:
        fs = src.fs
        if src.duration > 240.0:
            if progress:
                progress(tl("Looking for track %d in the file %s…") % (track_no, path.split("/")[-1]))
            try:
                det = detect_side(src, lp_id, [side], speed=setup.speed_factor, progress=progress)
            except DetectionError as e:
                raise AnalysisError(str(e))
            m = next((m for m in det["matches"] if m.ex["no"] == track_no and m.side == side and m.seg is not None), None)
            if m is None:
                raise AnalysisError(tl("I did not find Track %d (side %s) in the recording %s.") % (track_no, side, path.split("/")[-1]))
            pad = int(0.25 * fs)
            x = src.read(max(0, m.i0 - pad), min(src.nframes, m.i1 + pad))
        else:
            x = src.read(0, None)
        if progress:
            progress(tl("Measuring the eccentricity (%s)…") % path.split("/")[-1])
        out = ecc_vector(x, fs, f_nom, f_rot_nom, mode)
        out["file"] = path
        out["f0"] = float(f0)
        return out
    finally:
        src.close()


def build_compare_report(cmp, meta, setup):
    """PDF/figures with the result of the comparison. `meta` = dict(lp, side, track_no, track_title, files, angles, ccw, created)."""
    from .report import Flow, LEVEL_STYLE
    from .analyzers.common import style_ax
    from . import __version__, APP_NAME
    import os
    flow = Flow(running=tl("%s - Eccentricity: comparison of measurements") % APP_NAME)
    flow.title(tl("%s - eccentricity: comparison of measurements") % APP_NAME)
    flow.para("%s - %s" % (meta.get("lp_name", ""), meta.get("track_title", "")), size=11.5, bold=True, gap=0.1)
    flow.row(tl("Date and time"), meta.get("created", ""))
    flow.row(tl("Program version"), "%s %s" % (APP_NAME, __version__))
    flow.row(tl("Direction of LP rotation"), {True: tl("counter-clockwise (seen from above)", "short"), False: tl("clockwise (seen from above)", "short"), None: tl("not entered")}[meta.get("ccw")])
    for k, (m, ang, f) in enumerate(zip(cmp["meas"], cmp["angles"], meta["files"]), 1):
        flow.row(tl("Measurement %d - LP rotation") % k, "%s°" % num(ang - cmp["angles"][0], 0), os.path.basename(f))
        flow.row(tl("   amplitude / phase of the 1× rotation"), "%s %%  /  %s°" % (num(m["amp"], 3), num(m["phase_deg"], 0)),
                 tl("peak of the speed variation; phase relative to the onset of the tone (fixed point of the LP); rotation frequency %s Hz") % num(m["f_rot"], 4))
        flow.row(tl("   measurement quality"), tl("distance %s dB, stability %s %%") % (num(m["snr_db"], 0), num(100 * min(m["stability"], 9.99), 0)),
                 tl("stability = difference of the vector from the first and second half of the recording (less = better)"))
    flow.heading(tl("Result"))
    lvl = {"lp": "info", "device": "warn", "mixed": "warn", "unsure": "warn", "none": "ok"}.get(cmp["verdict"], "info")
    names = {"lp": tl("Cause: off-centre LP"), "device": tl("Cause: turntable (platter/spindle/bearing)"), "mixed": tl("Cause: a mix of the LP and the turntable"),
             "unsure": tl("The cause could not be determined reliably"), "none": tl("The eccentricity is negligible")}
    flow.para(names.get(cmp["verdict"], ""), size=10.5, bold=True, bullet=LEVEL_STYLE[lvl], gap=0.05)
    flow.para(cmp["text"], size=9.2, gap=0.05)
    conf = {"high": tl("high", "f."), "medium": tl("medium", "f."), "low": tl("low", "f.")}.get(cmp.get("confidence"), "")
    if conf:
        flow.para(tl("Certainty of the result: %s%s") % (conf, (" - " + "; ".join(cmp.get("reasons", []))) if cmp.get("reasons") else PERIOD), size=8.8, color="#444444", gap=0.05)
    if "a_dev" in cmp:
        lo, hi = cmp["a_lp"]
        e_lp = mm_equivalent(hi, 110.0)
        flow.row(tl("Component bound to the LP"), ("%s %%" % (num(lo, 3) if abs(hi - lo) < 0.005 else "%s-%s %%" % (num(lo, 3), num(hi, 3))) if hi > 0 else "0"),
                 tl("≈ %s mm off-centre of the groove centre at a radius of 110 mm (Δv/v = e/r)") % num(e_lp, 2))
        flow.row(tl("Component bound to the turntable"), "%s %%" % num(cmp["a_dev"], 3), tl("≈ %s mm at a radius of 110 mm") % num(mm_equivalent(cmp["a_dev"], 110.0), 2))
        flow.row(tl("Uncertainty of the decomposition (1σ ≈)"), "%s %%" % num(max(cmp["sigma_dev"] / 3.0, 0.001), 3), tl("from the measurement noise; if the uncertainty is larger than the difference the result is not taken as decided"))

        def draw(ax):
            cols = ["#1f6fbf", "#d1342f", "#2a9d57", "#9b59b6"]
            for k, m in enumerate(cmp["meas"]):
                ax.annotate("", xy=(m["z"].real, m["z"].imag), xytext=(0, 0), arrowprops=dict(arrowstyle="-|>", color=cols[k % 4], lw=1.6))
                ax.text(m["z"].real, m["z"].imag, " M%d" % (k + 1), color=cols[k % 4], fontsize=8, va="bottom")
            d = cmp["decs"][0]
            ax.annotate("", xy=(d["z_lp"].real, d["z_lp"].imag), xytext=(0, 0), arrowprops=dict(arrowstyle="-|>", color="#555555", lw=1.2, ls="--"))
            ax.text(d["z_lp"].real, d["z_lp"].imag, " LP", color="#555555", fontsize=8, va="top")
            lim = 1.25 * max([abs(m["z"]) for m in cmp["meas"]] + [abs(d["z_lp"]), abs(d["z_dev"]), 0.05])
            ax.set_xlim(-lim, lim)
            ax.set_ylim(-lim, lim)
            ax.set_aspect("equal")
            ax.axhline(0, color="#bbbbbb", lw=0.5)
            ax.axvline(0, color="#bbbbbb", lw=0.5)
            style_ax(ax, "Re  [%]", "Im  [%]")
        flow.para(tl("Phasor diagram: each arrow is the eccentricity vector of one measurement (length = amplitude, direction = phase relative to the "
                     "onset of the tone). The dashed arrow is the component bound to the LP (it does not move when the LP is rotated); the rest turns "
                     "from measurement to measurement by the angle of rotation - that is the component bound to the turntable."),
                  size=8.2, color="#555555", gap=0.02)
        flow.plot(2.9, draw, left=0.3, right=0.7)
    flow.heading(tl("What follows from it"))
    v = cmp["verdict"]
    adv = {
        "lp": [tl("This LP is to blame, not the turntable: the hole/groove centre are off-centre. If you need to measure accurately with this LP, "
                  "use another copy; for evaluating the turntable the eccentricity is subtracted in the W&F, so the W&F results are not affected by "
                  "it."),
               tl("An eccentricity of ≈ 0.2-0.4 mm is normal on a regular LP (the manufacturers' tolerance is around ±0.2-0.5 mm).")],
        "device": [tl("The component stayed in place although the LP was rotated - it belongs to the turntable. Check: straightness and cleanliness of "
                      "the spindle (seating the LP without play), a bent spindle, an uneven or dirty platter/mat (unevenness under the LP), play in the "
                      "main platter bearing and the pulley/belt (a fault with the period of the platter rotation)."),
                   tl("Verification: repeat the measurement with another LP - if the component stays the same with another LP (also in phase relative to the onset of the tone), it is the turntable.")],
        "mixed": [tl("Both causes contribute. First remove the larger of them (see the numbers above) and repeat the measurement."),
                  tl("Check of the turntable: spindle, platter, bearing, pulley/belt; check of the LP: try another copy.")],
        "unsure": [tl("Repeat the measurement more carefully: rotate the LP by exactly 180° (the direction of rotation then does not matter), record the "
                      "tone in full (at least 60 s), the onset of the tone must be captured the same way in both recordings and do not lift the LP "
                      "during the measurement. When placing it, press the LP onto the spindle always in the same direction.")],
        "none": [tl("The eccentricity is below the limit of measurability - there is nothing to solve.")],
    }.get(v, [])
    for t in adv:
        flow.para(t, bullet=("•", "#1a3d6d"), size=8.8, gap=0.03)
    flow.heading(tl("How to measure"))
    for t in [tl("Record the same tone track (e.g. AP Track 1 - 1 kHz, 2 minutes; or Track 10 - 3150 Hz) before and after rotating the LP. The start of the track is used as a fixed point on the LP."),
              tl("It is best to rotate the LP by 180°: then the direction of rotation does not matter and the decomposition is the most accurate. "
                 "Rotating by 90° also works, but you must enter whether you rotated the LP counter-clockwise or clockwise (viewed from above); if "
                 "the direction is unknown, both cases are evaluated and if the result differs, the program says so."),
              tl("Each time you place the LP, press it onto the spindle in the same direction and keep the same tracking force/VTF. Especially with "
                 "three or more measurements (e.g. 0°, 90°, 180°) the program also finds out whether the LP seated differently each time it was "
                 "placed (the residual of the model)."),
              tl("Method: the 1× rotation component of the speed variation is fitted on the time from the onset of the tone (phasor). A component "
                 "bound to the LP has a constant phase relative to the onset; a component bound to the platter/spindle turns by −φ when the LP is "
                 "rotated by the angle φ.")]:
        flow.para(t, bullet=("•", "#666666"), size=8.4, color="#444444", gap=0.03)
    for i, f in enumerate(flow.figs, 1):
        f.text(0.5, 0.025, tl("%s %s · %s · page %d/%d") % (APP_NAME, __version__, meta.get("created", ""), i, len(flow.figs)), fontsize=7, color="#888888", ha="center")
    return flow.figs


def run_compare(files, angles, lp_id, track_no, side, setup, ccw=None, out_pdf=None, progress=None):
    """Measures every file and compares. Returns (cmp, meta, pdf_path). `files`/`angles` - at least two files and the angles of rotation of the LP relative to the first (first = 0)."""
    import datetime
    from .catalog import get_lp, get_track
    from matplotlib.backends.backend_pdf import PdfPages
    if len(files) != len(angles) or len(files) < 2:
        raise AnalysisError(tl("Enter at least two files and the rotation angle of the LP for each."))
    meas = [measure_file(f, lp_id, track_no, side, setup, progress=progress) for f in files]
    cmp = compare(meas, angles, ccw=ccw)
    lp = get_lp(lp_id)
    tr = get_track(lp_id, track_no)
    meta = dict(lp_name=lp.name, track_title=tr.title, files=list(files), angles=list(angles), ccw=ccw,
                created=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), side=side)
    path = ""
    if out_pdf:
        figs = build_compare_report(cmp, meta, setup)
        with PdfPages(out_pdf, metadata={"Title": tl("Eccentricity - comparison of measurements"), "Creator": "Vinyl Setup Analyzer"}) as pdf:
            for f in figs:
                pdf.savefig(f, dpi=150)
        path = out_pdf
    return cmp, meta, path
