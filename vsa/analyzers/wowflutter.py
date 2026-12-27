"""Wow & flutter from the 3150 Hz tone (FM demodulation), rotation speed, spectrum of the variation."""
from ..i18n import tl
import numpy as np
from scipy import signal
from ..model import PlotSpec
from ..dsp import active_segment, decimate_to, peak_freq, inst_freq, phase_slope_freq, bandpass, welch_psd
from .. import defects
from .common import (new_result, require_stereo, check_audio, num, grade, style_ax, logfreq_axis,
                     COL_L, COL_R, COL_S, COL_D, COL_K, AnalysisError)


def weighting_filter(fs):
    """Approximate weighting filter of the speed variation: band-pass with a peak at 4 Hz (HP 1 Hz × LP 16 Hz), normalised to 0 dB at 4 Hz.

    WARNING: this is not a calibrated implementation of IEC 386 / DIN 45507 - it is an approximation for comparing between measurements.
    """
    w1, w2 = 2 * np.pi * 1.0, 2 * np.pi * 16.0
    num_ = np.polymul([1.0 / w1, 0.0], [1.0])
    den_ = np.polymul([1.0 / w1, 1.0], [1.0 / w2, 1.0])
    b, a = signal.bilinear(num_, den_, fs)
    _, h = signal.freqz(b, a, worN=[2 * np.pi * 4.0 / fs])
    return b / abs(h[0]), a


def _band(x, fs, lo, hi, order=3):
    """Zero-phase band-pass filter whose −3 dB points (after the double pass of filtfilt) lie exactly at lo/hi."""
    k = 0.414 ** (1.0 / (2 * order))
    return bandpass(x, fs, lo * k if lo else None, hi / k if hi else None, order)


def analyze(audio, track, setup, partner=None):
    require_stereo(audio)
    fs = audio.fs
    res = new_result(track, audio)
    f_nom = 3150.0 * setup.speed_factor
    i0, i1 = active_segment(audio.x[:, :2], fs, drop_db=12.0, margin_s=0.5)
    if (i1 - i0) / fs < 6.0:
        raise AnalysisError(tl("The section with signal is shorter than 6 s. To measure wow & flutter record at least ~10 s (ideally 20-30 s, i.e. several "
                               "revolutions of the LP)."))
    res.window = (i0 / fs, i1 / fs)
    check_audio(res, audio, i0, i1)
    xd, fsd = decimate_to(audio.x[i0:i1, :2], fs, 16000.0)
    s = xd[:, 0] + xd[:, 1]
    f_est = peak_freq(s, fsd, 0.9 * f_nom, 1.1 * f_nom)
    if abs(f_est / f_nom - 1) > 0.06:
        res.find("bad", tl("The tone frequency (%s Hz) is far from the expected one (%s Hz). Check the track and the set speed.") % (num(f_est, 1), num(f_nom, 1)))
    f_inst, env, ph = inst_freq(s, fsd, f_est - 350.0, f_est + 350.0)
    f_mean = phase_slope_freq(ph, fsd)
    if not np.isfinite(f_mean) or f_mean < 0.5 * f_nom or not np.any(np.asarray(env) > 1e-9):
        raise AnalysisError(tl("I did not find the %s Hz tone in the section (silence or a different track). Check that it is the track with the 3150 Hz tone, "
                               "and the speed setting.") % num(f_nom, 0))
    # low-pass filter of the instantaneous frequency and decimation to ~1 kHz
    sos = signal.butter(4, 250.0 / (fsd / 2), output="sos")
    fl = signal.sosfiltfilt(sos, f_inst)
    q = int(fsd // 1000)
    fdev = fsd / q
    fl = signal.resample_poly(fl, 1, q) if q > 1 else fl
    trim = int(1.0 * fdev)
    res.edit("band", tl("tone band ±350 Hz"), tl("The instantaneous frequency of the tone was tracked in a band of ±350 Hz around the tone (%s-%s Hz) and smoothed with a 250 Hz low-pass.") % (
        num(f_est - 350.0, 0), num(f_est + 350.0, 0)), band=(f_est - 350.0, f_est + 350.0))
    res.edit("skip", tl("1 s edges omitted"), tl("The first and last second of the analysed section were left out when evaluating the speed variation (filter run-in, transient at the stylus drop and lift)."),
             spans=[(res.window[0], res.window[0] + 1.0), (res.window[1] - 1.0, res.window[1])])
    dev = (fl / f_mean - 1.0) * 100.0
    dev = dev[trim:-trim]
    if len(dev) < 4 * fdev:
        raise AnalysisError(tl("After removing the edges too little data was left for the evaluation."))
    dev = dev - np.mean(dev)

    full = _band(dev, fdev, 0.5, 200.0)
    wow = _band(dev, fdev, 0.5, 6.0)
    flut = _band(dev, fdev, 6.0, 200.0)
    drift = _band(dev, fdev, None, 0.25)
    b, a = weighting_filter(fdev)
    wt = signal.lfilter(b, a, dev - np.mean(dev))[int(3 * fdev):]
    rms = lambda v: float(np.std(v))   # noqa: E731
    # LP defects: the eccentricity (1× per revolution) is subtracted from the variation (“masked”), so that an off-centre LP does not worsen the evaluation of the turntable
    f_rot0 = setup.rpm / 60.0 * (f_mean / f_nom)
    ecc = defects.eccentricity(dev, fdev, f_rot0)
    ecc_found = bool(ecc and ecc["detected"])
    if ecc_found:
        res.edit("subtract", tl("eccentricity subtracted (2nd value)"), tl("The components of 1×-3× the LP rotation (eccentricity/off-centre hole) were subtracted only in the separate value “after "
                                                                         "subtracting the rotation components”; the basic values (wow, flutter, WRMS) are without subtraction."))
        devm = dev - ecc["mask"]
        fullm = _band(devm, fdev, 0.5, 200.0)
        wtm = signal.lfilter(b, a, devm - np.mean(devm))[int(3 * fdev):]
    else:
        devm, fullm, wtm = dev, full, wt
    speed_err = (f_mean / f_nom - 1.0) * 100.0
    res.add(tl("Mean frequency of the tone (counter)"), num(f_mean, 2) + " Hz", tl("nominal %s Hz at %s rpm") % (num(f_nom, 1), num(setup.rpm, 2)))
    res.add(tl("Rotation speed deviation"), num(speed_err, 3, True) + " %", tl("from the tone frequency (including the accuracy of LP pressing and of the ADC clock)"))
    res.add(tl("Slow speed drift (< 0.25 Hz), peak to peak"), num(float(np.ptp(drift)), 3) + " %")
    res.add(tl("Wow (0.5-6 Hz), RMS"), num(rms(wow), 3) + " %")
    res.add(tl("Flutter (6-200 Hz), RMS"), num(rms(flut), 3) + " %")
    res.add(tl("Speed variation 0.5-200 Hz, unweighted RMS"), num(rms(full), 3) + " %")
    res.add(tl("Speed variation, approximate weighted WRMS"), num(rms(wt), 3) + " %", tl("an approximation of the weighting filter (peak 4 Hz); it is not a calibrated IEC 386 / DIN 45507"))
    res.add(tl("Peak speed variation (unweighted)"), "±" + num(float(np.max(np.abs(full))), 3) + " %")
    res.key.update(speed_err_pct=speed_err, wrms_pct=rms(wt), wf_unw_pct=rms(full), wow_pct=rms(wow), flutter_pct=rms(flut))
    defects.add_eccentricity(res, ecc, setup)
    if ecc_found:
        res.add(tl("Speed variation after subtracting the rotation components - WRMS"), num(rms(wtm), 3) + " %",
                tl("without the 1×-3× rotation components (eccentricity/off-centre hole), which are a fault of the LP/platter"))
        res.add(tl("Speed variation after subtracting the rotation components - unweighted RMS"), num(rms(fullm), 3) + " %")
        res.key["wrms_masked_pct"] = rms(wtm)
    if len(audio.x[i0:i1]) >= 6.0 * fs:
        defects.add_warp(res, defects.warp(audio.x[i0:i1, :2], fs, f_rot0))
    res.primary = ("wrms_pct", tl("Approximate WRMS"), "%", True)

    # ------------------------------------------------------------------ spectrum of the variation
    nper = int(min(len(full), 20 * fdev))
    fx, px = welch_psd(dev, fdev, nper, overlap=0.5, window="hann")
    df = fx[1] - fx[0]
    amp = np.sqrt(px * df * 1.5)            # RMS [%] in the bin, corrected for the ENBW of the Hann window (a tone reads exactly its RMS)
    m = (fx >= 0.2) & (fx <= 100.0)
    pk, _ = signal.find_peaks(amp[m], prominence=np.max(amp[m]) * 0.15)
    idx_m = np.flatnonzero(m)
    fpk = fx[idx_m][pk]
    apk = np.array([np.sqrt(np.sum(px[max(0, i - 2):i + 3]) * df) for i in idx_m[pk]])   # RMS of the component = integral over ±2 bins
    order = np.argsort(apk)[::-1][:5]
    f_rot = setup.rpm / 60.0 * (f_mean / f_nom)
    lines = []
    for i in order:
        k = fpk[i] / f_rot
        tag = ""
        if abs(k - round(k)) < 0.06 * max(1, round(k)) and round(k) >= 1:
            tag = tl("%d× LP rotation") % round(k)
        lines.append((fpk[i], apk[i], tag))
    for fr, ap_, tag in lines[:4]:
        res.add(tl("Speed variation component %s Hz") % num(fr, 2), num(ap_, 3) + tl(" % RMS"), tag or "")
    res.key["f_rot_hz"] = f_rot

    # ------------------------------------------------------------------ summary
    lv = grade(abs(speed_err), 0.5, 1.5)
    if lv == "ok":
        res.find("ok", tl("The rotation speed is fine (%s %%).") % num(speed_err, 2, True))
    else:
        res.find(lv, tl("The rotation speed deviates by %s %%.") % num(speed_err, 2, True))
        res.actions.append(tl("Fine-tune the speed (pitch/trimmer/motor control, or the condition of the belt) so that the tone is exactly %s Hz (the frequency "
                              "counter in this report). Note: a deviation of 0.1 %% ≈ 1.7 cents; the accuracy also depends on the pressing of the LP.") % num(f_nom, 1))
    w = rms(wtm)              # evaluated after subtracting the LP eccentricity (if it was detected)
    lv = grade(w, 0.15, 0.30)
    pre = tl("Speed variation: approximate WRMS %s %%") % num(w, 3)
    if ecc_found:
        pre += tl(" after subtracting the LP eccentricity (with it %s %%)") % num(rms(wt), 3)
    if lv == "ok":
        res.find("ok", pre + tl(" - very good."))
    else:
        res.find(lv, pre + tl(" - higher than is usual for good turntables (≲ 0.1 %)."))
    if lines:
        top_f, top_a, top_tag = lines[0]
        if top_tag.startswith("1×"):
            res.find("info", tl("The dominant speed-variation component is at the rotation frequency (%s Hz, 1× rotation): typically eccentricity - an off-centre "
                                "hole in the LP, a bent spindle, an uneven platter or the bearing.") % num(top_f, 2))
            res.actions.append(tl("Dominant 1× rotation: tell an off-centre LP from a turntable fault with the tool “Eccentricity: comparison of two measurements” "
                                  "(repeat this track with the LP rotated by 90° on the platter) or by measuring with another LP. A component that does not change "
                                  "when the LP is rotated belongs to the turntable (platter/spindle/bearing); a component that rotates with the LP is an off-centre "
                                  "LP."))
        elif top_tag.startswith("2×"):
            res.find("info", tl("The dominant component is 2× rotation (%s Hz): typically a warp/deformation of the LP or the platter is not flat.") % num(top_f, 2))
        elif top_f > 2.0 and top_a > 0.02:
            res.find("info", tl("The strongest speed-variation component is %s Hz (%s %% RMS), unrelated to the rotation of the LP. Look for the source in the "
                                "drive: belt/pulley, motor (cogging), motor power supply, or mechanical play.") % (num(top_f, 2), num(top_a, 3)))
            res.actions.append(tl("Component %s Hz: compare with the rotation frequency of the motor pulley/belt, or measure with a loosened belt/another pulley; "
                                  "with a direct drive it may be motor cogging.") % num(top_f, 1))

    # ------------------------------------------------------------------ charts
    td = np.arange(len(dev)) / fdev + 1.0

    def draw_time(ax):
        ax.plot(td, dev, color="#bbbbbb", lw=0.5, label=tl("whole (including drift)"))
        ax.plot(td[:len(full)], full, color=COL_K, lw=0.7, label="0,5-200 Hz")
        style_ax(ax, tl("Time in the analysed section [s]"), tl("Speed deviation [%]"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Speed variation over time"), draw_time))

    def draw_spec(ax):
        ax.plot(fx[m], amp[m], color=COL_K, lw=0.8)
        for k in range(1, 6):
            ax.axvline(k * f_rot, color="#d1342f", lw=0.9, ls=(0, (2, 2)), alpha=0.85, label=tl("rotation frequency and harmonics") if k == 1 else None)
            ax.text(k * f_rot, ax.get_ylim()[1], "%d×" % k, color="#d1342f", fontsize=6, va="top", ha="center")
        logfreq_axis(ax, 0.2, 100)
        ax.set_yscale("log")
        style_ax(ax, tl("Variation frequency [Hz]"), tl("RMS [%] per bin"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Spectrum of the speed variation (black line: spectrum; red dashed vertical: the rotation frequency and harmonics)"), draw_spec))

    def draw_rev(ax):
        T = 1.0 / f_rot
        n_rev = int(len(dev) / fdev / T)
        if n_rev < 2:
            return
        v = _band(dev, fdev, 0.15, 60.0)
        ph_ = ((np.arange(len(v)) / fdev) % T) / T * 360.0
        nb = 72
        idx = np.minimum((ph_ / 360.0 * nb).astype(int), nb - 1)
        prof = np.array([v[idx == i].mean() if np.any(idx == i) else np.nan for i in range(nb)])
        ax.plot((np.arange(nb) + 0.5) * 360.0 / nb, prof, color=COL_S, lw=1.2)
        style_ax(ax, tl("Rotation angle of the LP [°] (the start is arbitrary)"), tl("Mean deviation [%]"))
        ax.set_xlim(0, 360)
    res.plots.append(PlotSpec(tl("Speed as a function of the rotation angle (mean over all revolutions)"), draw_rev))
    res.spec_fmax = 6000.0
    return res
