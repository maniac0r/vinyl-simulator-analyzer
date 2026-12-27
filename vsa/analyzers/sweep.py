"""Analysis of frequency sweeps (lateral as well as vertical): response, crosstalk, resonance."""
from ..i18n import tl, PERIOD
import numpy as np
from scipy import signal
from ..model import PlotSpec
from ..dsp import active_segment, decimate_to, smooth_octave_log, db, bandpass
from ..ridge import estimate_sweep_law
from .. import steps as stepmod
from .. import riaa
from .common import (new_result, require_stereo, check_audio, num, style_ax, logfreq_axis,
                     COL_L, COL_R, COL_S, COL_D, COL_K, AnalysisError)


def _mix(xd, mode):
    if mode == "left":
        return xd[:, 0]
    if mode == "right":
        return xd[:, 1]
    if mode == "antiphase":
        return xd[:, 0] - xd[:, 1]
    return xd[:, 0] + xd[:, 1]


def _continuous_points(res, p, xd, fsd, s, fs, act_dur, f_lo_t, f_hi_t, f_hi_eval, a0=None):
    """A continuous (logarithmic/linear) sweep: the sweep law from the ridge and the amplitude over time for log-spaced frequencies."""
    law = estimate_sweep_law(s, fsd, f_lo_t, f_hi_eval, act_dur)
    if law is None:
        raise AnalysisError(tl("No sweep in the expected range (%g-%g Hz) could be found in the recording. Check the selected track (or whether the signal is too "
                               "weak / covered by hum).") % (f_lo_t, f_hi_t))
    t_lo, t_hi = float(law["t_of_f"](f_lo_t)), float(law["t_of_f"](f_hi_eval))
    if not (np.isfinite(t_lo) and np.isfinite(t_hi)):
        raise AnalysisError(tl("The course of the sweep could not be determined."))
    t_a, t_b = sorted((t_lo, t_hi))
    dur = t_b - t_a
    direction = tl("rising") if law["up"] else tl("falling")
    exp_up = p["f_end"] > p["f_start"]
    res.add(tl("Sweep shape"), (tl("logarithmic") if law["kind"] == "log" else tl("linear")) + ", " + direction,
            tl("deviation from the model %s %%") % num(100 * law["rms"], 2))
    res.add(tl("Duration of the evaluated sweep"), num(dur, 1) + " s", "%g Hz → %g Hz" % ((f_lo_t, f_hi_eval) if law["up"] else (f_hi_eval, f_lo_t)))
    if law["up"] != exp_up:
        res.notes.append(("info", tl("The direction of the sweep in the recording (%s) is opposite to what the track list states - the analysis determined the direction automatically from the data.") % direction))
    if f_hi_eval < f_hi_t * 0.99:
        res.notes.append(("info", tl("A sample rate of %d Hz limits the analysis to %s kHz (the track extends to %s kHz). For analysis above 20 kHz record at 96 kHz or "
                                     "more.") % (fs, num(f_hi_eval / 1000, 1), num(f_hi_t / 1000, 0))))
    # check of the nominal duration (only if the track states it): the full range of the sweep according to the model vs. the nominal
    nom = p.get("dur_s")
    if nom:
        full = abs(float(law["t_of_f"](p["f_end"])) - float(law["t_of_f"](p["f_start"])))
        if np.isfinite(full) and abs(full / nom - 1.0) > 0.12:
            res.notes.append(("warn", tl("The sweep in the recording lasts about %s s, nominally it should last ~%s s (deviation %s %%). It may be a different track or a "
                                         "markedly wrong rotation speed (33⅓/45 rpm).") % (num(full, 1), num(nom, 0), num(100 * (full / nom - 1), 0, True))))
    pt_t, pt_f = law["pts"]
    tb, fb = pt_t, pt_f
    valid = np.ones(len(tb), bool)

    # ---- 2) amplitude over time for log-spaced frequencies
    npts = 500
    fgrid = np.geomspace(f_lo_t, f_hi_eval, npts)
    tg = law["t_of_f"](fgrid)
    cycles = 8.0
    Lmin, Lmax = 1024, int(1.2 * fsd)
    amps = np.full((npts, 4), np.nan)   # L, R, S=(L+R)/2, D=(L-R)/2
    for i, (f, t) in enumerate(zip(fgrid, tg)):
        L = int(np.clip(cycles / f * fsd, Lmin, Lmax))
        nc = int(round(t * fsd))
        L = min(L, 2 * min(nc, len(xd) - nc))
        if L < 256:
            continue
        if a0 is not None and nc - L // 2 < a0 + int(0.006 * fsd):
            continue            # the window would reach into the silence before the start of the sweep (build-up) - the amplitude would be lower by ~2 dB (an edge effect, not the response)
        L -= L % 2
        seg = xd[nc - L // 2:nc + L // 2]
        w = np.hanning(L)
        X = np.fft.rfft(seg * w[:, None], axis=0)
        span = float(law["rate"](f)) * L / fsd
        half = 0.5 * span + 3.0 * fsd / L
        k0 = max(1, int(np.floor((f - half) * L / fsd)))
        k1 = min(X.shape[0] - 1, int(np.ceil((f + half) * L / fsd)))
        if k1 <= k0:
            continue
        XL, XR = X[k0:k1 + 1, 0], X[k0:k1 + 1, 1]
        norm = L * np.sum(w ** 2)
        for j, Xc in enumerate((XL, XR, 0.5 * (XL + XR), 0.5 * (XL - XR))):
            amps[i, j] = 2.0 * np.sqrt(np.sum(np.abs(Xc) ** 2) / norm)
    okp = np.isfinite(amps[:, 0])
    if okp.sum() < 50:
        raise AnalysisError(tl("Not enough response points could be obtained from the recording."))
    fgrid, amps, tg = fgrid[okp], amps[okp], tg[okp]
    return fgrid, amps, tg, law, tb, fb, valid, t_a, t_b


def _step_points(res, p, xd, fsd, sd, fs, f_lo_t, f_hi_t, f_hi_eval):
    """Stepped sweep: the level from inside each plateau (1 point per frequency)."""
    st = [q for q in sd["steps"] if f_lo_t / 1.12 <= q["f"] <= f_hi_eval * 1.12]
    if len(st) < 5:
        raise AnalysisError(tl("I found too few sweep steps in the recording in the expected range (%g-%g Hz).") % (f_lo_t, f_hi_t))
    amps_t = stepmod.step_amplitudes(xd, fsd, st)
    okp = np.isfinite(amps_t[:, 0]) & (amps_t[:, 0] > 0)
    st = [q for q, o in zip(st, okp) if o]
    amps_t = amps_t[okp]
    if len(st) < 5:
        raise AnalysisError(tl("Not enough response points could be obtained from the recording."))
    order = np.argsort([q["f"] for q in st])
    fgrid = np.array([st[i]["f"] for i in order])
    amps = amps_t[order]
    tg = np.array([0.5 * (st[i]["tc0"] + st[i]["tc1"]) for i in order])
    t_a, t_b = min(q["t0"] for q in st), max(q["t1"] for q in st)
    up = sd["up"]
    exp_up = p["f_end"] > p["f_start"]
    inner = [q["t1"] - q["t0"] for q in st[1:-1]] or [st[0]["t1"] - st[0]["t0"]]
    dwell = float(np.median(inner))
    res.add(tl("Sweep shape"), tl("stepped (%d steps of ~%s s), %s") % (len(st), num(dwell, 1), tl("rising") if up else tl("falling")),
            tl("step ≈ %s %%; the level is measured in the middle of each step") % num(100 * (np.exp(sd["jump"]) - 1), 0))
    res.add(tl("Duration of the evaluated sweep"), num(t_b - t_a, 1) + " s", "%g Hz → %g Hz" % ((fgrid[0], fgrid[-1]) if up else (fgrid[-1], fgrid[0])))
    if up != exp_up:
        res.notes.append(("info", tl("The direction of the sweep in the recording (%s) is opposite to what the track list states - the analysis determined the direction automatically from the data.") % (tl("rising") if up else tl("falling"))))
    res.notes.append(("info", tl("This sweep is not continuous but stepped (each frequency is held for about %s s). The level is therefore measured inside the "
                                 "individual steps, not between them or at the jumps. The graph shows one point per step (without smoothing).") % num(dwell, 1)))
    if f_hi_eval < f_hi_t * 0.99:
        res.notes.append(("info", tl("A sample rate of %d Hz limits the analysis to %s kHz (the track extends to %s kHz). For analysis above 20 kHz record at 96 kHz or "
                                     "more.") % (fs, num(f_hi_eval / 1000, 1), num(f_hi_t / 1000, 0))))
    pt_t = np.concatenate([[q["t0"], q["t1"], np.nan] for q in st])
    pt_f = np.concatenate([[q["f"], q["f"], np.nan] for q in st])
    law = dict(kind="steps", up=up, rms=0.0, pts=(pt_t, pt_f), steps=st)
    return fgrid, amps, tg, law, pt_t, pt_f, np.ones(len(pt_t), bool), t_a, t_b


def _step_outliers(fgrid, resp, act, names, thr_db=4.0):
    """Isolated steps of a stepped sweep: the level in one step differs from the average of the two neighbouring steps by more than `thr_db` dB
    and by more than 1.5× the difference of the neighbours (so it is not a steep but smooth slope). The real response of a cartridge has no such “single-step” teeth;
    it is a defect of the cut/groove (dust, damage), interference or a measurement error. Returns (mask, list of (f, [(channel, deviation dB)]))."""
    n = len(fgrid)
    out = np.zeros(n, bool)
    lst = {}
    if n < 7:
        return out, []
    for j in act:
        y = resp[:, j]
        for i in range(1, n - 1):
            d = float(y[i] - 0.5 * (y[i - 1] + y[i + 1]))
            if abs(d) > max(thr_db, 1.5 * abs(float(y[i + 1] - y[i - 1]))):
                out[i] = True
                lst.setdefault(i, []).append((names[j], d))
    return out, [(float(fgrid[i]), lst[i]) for i in sorted(lst)]


def _hf_resonance(res, fgrid, smooth, act, names, f_hi_eval, band, tol):
    """Peak of the response in the treble (above ~8 kHz), even if it lies above the LP specification band (e.g. the cantilever resonance of an MC cartridge at 20-25 kHz).
    Returns dict(f, h, confirmed, v10, v16, v20) or None. The peak is considered confirmed if the response after it drops by ≥ 3 dB."""
    lim = min(f_hi_eval, 40000.0)
    m = (fgrid >= 8000.0) & (fgrid <= lim)
    if m.sum() < 5 or not act:
        return None
    f = fgrid[m]
    y = np.mean(smooth[m][:, act], axis=1)
    i = int(np.argmax(y))
    h = float(y[i])
    if h < tol or f[i] < 10000.0:
        return None
    confirmed = i < len(y) - 2 and float(np.min(y[i:])) <= h - 3.0
    yy = np.mean(smooth[:, act], axis=1)

    def at(fr):
        return float(np.interp(np.log(fr), np.log(fgrid), yy)) if fgrid[0] <= fr <= fgrid[-1] else None
    st = float(getattr(res.audio, "stretch", 1.0))       # recording at 45 rpm: the graph axis is 1.35 times lower than the real frequency (a mechanical resonance is stated as the real one)
    d = dict(f=float(f[i]), fp=float(f[i]) * st, h=h, confirmed=bool(confirmed), v10=at(10000.0), v16=at(16000.0), v20=at(20000.0))
    res.key["hf_peak_db"] = h
    res.key["hf_peak_hz"] = float(f[i]) * st
    if confirmed:
        res.add(tl("Treble resonance peak (%s)") % "+".join(names[j] for j in act),
                tl("%s dB @ %s kHz") % (num(h, 1, True), num(f[i] * st / 1000.0, 1)),
                tl("smoothed 1/6 oct., relative to 1 kHz; typically a mechanical resonance of the cantilever/stylus"))
    return d


def analyze(audio, track, setup, partner=None):
    require_stereo(audio)
    p = track.params
    mode = p["mode"]
    fs = audio.fs
    f_lo_t, f_hi_t = min(p["f_start"], p["f_end"]), max(p["f_start"], p["f_end"])
    f_hi_eval = min(f_hi_t, 0.45 * fs)
    res = new_result(track, audio)

    cv = bool(p.get("cv_cut"))       # cut at constant velocity: after playback through RIAA the treble drops by 6 dB/oct. (down to −27 dB at 50 kHz)
    i0, i1 = active_segment(audio.x[:, :2], fs, drop_db=36.0 if cv else 25.0, margin_s=0.0, min_s=3.0)
    pad = int(1.0 * fs)
    i0p, i1p = max(0, i0 - pad), min(audio.n, i1 + pad)
    res.window = (i0 / fs, i1 / fs)
    check_audio(res, audio, i0, i1, expect_db=-20.0 if "-20" in track.label.replace("−", "-") else 0.0)
    if (i1 - i0) / fs < 5.0:
        raise AnalysisError(tl("The section with signal is shorter than 5 s - the WAV does not look like a sweep."))

    xd, fsd = decimate_to(audio.x[i0p:i1p, :2], fs, max(2.6 * f_hi_eval, 6000.0))
    if mode in ("left", "right"):
        # the really active channel from the data (swapped L/R in the wiring or a wrong track): the channel in which the signal really is gets measured
        xh = bandpass(xd, fsd, min(500.0, 0.5 * f_lo_t), None) if f_lo_t >= 200 else xd
        pw = np.mean(xh.astype(np.float64) ** 2, axis=0)
        exp_i = 0 if mode == "left" else 1
        if pw[1 - exp_i] > 4.0 * pw[exp_i]:
            mode = "right" if mode == "left" else "left"
            res.find("bad", tl("The signal is in the %s channel although this track should play only the %s channel. Either the file contains a different track "
                               "than the one you selected, or the L/R channels are swapped in the wiring (cartridge, cable, ADC/preamp input). The analysis was "
                               "run with the channel in which the signal really is.")
                     % (tl("right", "loc.") if mode == "right" else tl("left", "loc."), tl("left") if mode == "right" else tl("right")))
    s = _mix(xd, mode)
    tstart = i0p / fs     # absolute start time of the array xd

    # ---- 1) sweep ridge in the spectrogram -> sweep law (robust, resistant to hum and rumble)
    act_dur = (i1 - i0) / fs
    sd = None if cv else stepmod.detect_steps(s, fsd, f_lo_t, f_hi_eval)      # stepped sweep (AP): plateaus with a constant frequency
    if sd is not None:
        fgrid, amps, tg, law, tb, fb, valid, t_a, t_b = _step_points(res, p, xd, fsd, sd, fs, f_lo_t, f_hi_t, f_hi_eval)
    else:
        fgrid, amps, tg, law, tb, fb, valid, t_a, t_b = _continuous_points(res, p, xd, fsd, s, fs, act_dur, f_lo_t, f_hi_t, f_hi_eval,
                                                                             a0=int(round((i0 - i0p) * fsd / fs)))
    stepped = law["kind"] == "steps"

    riaa_on = riaa.active(track, setup)
    if riaa_on:
        # the recording is cut at constant velocity without pre-correction -> the measured response contains the whole RIAA playback curve; it is removed
        amps = amps / riaa.playback_gain(fgrid)[:, None]
        res.key["riaa_corrected"] = 1.0
        res.add(tl("RIAA correction (constant-velocity cut)"), tl("applied"),
                tl("response divided by the RIAA curve: +%s dB at 10 kHz, +%s dB at 20 kHz, +%s dB at 50 kHz") % (
                    num(float(-riaa.playback_db(10000.0)), 1), num(float(-riaa.playback_db(20000.0)), 1), num(float(-riaa.playback_db(50000.0)), 1)))
        res.notes.append(("info", tl("The sweep on this recording is cut with constant stylus velocity (without RIAA pre-emphasis). When played through a phono preamp "
                                     "with RIAA the measured signal therefore falls above ~2 kHz by 6 dB/octave (−20 dB at 20 kHz). This fall is correct and was "
                                     "removed from the curve - the graph shows the actual response of the cartridge and load. Above ~20 kHz the result is less accurate "
                                     "(the signal is very weak there, the noise and the accuracy of the RIAA/ADC come into play).")))
    elif cv:
        res.add(tl("RIAA correction (constant-velocity cut)"), tl("not applied"), tl("the setup uses a phono preamp without RIAA correction - the response is taken directly"))

    ref_m = np.abs(np.log2(fgrid / 1000.0)) <= 0.35
    if ref_m.sum() < 3:
        ref_m = np.zeros(len(fgrid), bool)
        ref_m[np.argsort(np.abs(np.log(fgrid / 1000.0)))[:3]] = True
    Aref = np.median(amps[ref_m], axis=0)
    resp = db(amps / Aref)                      # relative to 1 kHz (each signal relative to itself)
    absdb = db(amps)                            # absolute (dBFS, peak amplitude)
    smooth = np.column_stack([smooth_octave_log(fgrid, resp[:, j], 1 / 6.0) for j in range(4)])
    res.edit("smooth", tl("1/6-octave smoothing"), tl("The response (curves L, R and vertical) was smoothed to 1/6 octave to determine the deviations from flatness, the −3 dB limits "
                                                     "and resonances; in the response graph the smoothed curve is marked in the legend."))

    band = p["band"]
    bm = (fgrid >= band[0]) & (fgrid <= min(band[1], f_hi_eval))
    tol = p["tol_db"]
    act = {"left": [0], "right": [1]}.get(mode, [0, 1] if mode == "mono" else [3])
    names = {0: "L", 1: "R", 3: tl("vertical (L−R)")}
    outl, outl_list = (_step_outliers(fgrid, resp, act, names) if stepped else (np.zeros(len(fgrid), bool), []))
    if outl.any():
        res.edit("mask", tl("isolated steps omitted"), tl("%d isolated steps of the stepped sweep (deviation from neighbours > 4 dB, mostly dust or groove damage) were not counted into the "
                                                             "response deviations; they are reported in the findings.") % int(outl.sum()))
        bm = bm & ~outl             # an isolated “tooth” is not a response of the cartridge - it is not counted into the deviations (but it is reported below)
        res.key["step_outliers"] = float(outl.sum())

    # ---- 3) statistics of the deviations
    worst = 0.0
    for j in act:
        sm = smooth[bm, j]
        fb_ = fgrid[bm]
        imax, imin = int(np.argmax(sm)), int(np.argmin(sm))
        dev = float(max(abs(sm[imax]), abs(sm[imin])))
        worst = max(worst, dev)
        res.add(tl("Response %s in the band %s-%s Hz") % (names[j], "%g" % band[0], "%g" % min(band[1], f_hi_eval)),
                tl("max %s dB @ %s Hz, min %s dB @ %s Hz") % (num(sm[imax], 2, True), num(fb_[imax], 0), num(sm[imin], 2, True), num(fb_[imin], 0)),
                tl("smoothed 1/6 oct., relative to 1 kHz"))
        out = np.mean(np.abs(smooth[bm, j]) > tol) * 100.0
        res.add(tl("Share of the band outside ±%s dB (%s)") % (num(tol, 1), names[j]), num(out, 1) + " %")
        if mode in ("mono", "left", "right") and band[0] >= 500:
            hi3 = _crossing(fgrid, smooth[:, j], -3.0, up=True)
            res.add(tl("−3 dB point (treble) %s") % names[j], ("%s Hz" % num(hi3, 0)) if hi3 else tl("above %s Hz") % num(f_hi_eval, 0))
        if band[1] <= 1000 and mode != "antiphase":
            lo3 = _crossing(fgrid, smooth[:, j], -3.0, up=False)
            res.add(tl("−3 dB point (bass) %s") % names[j], ("%s Hz" % num(lo3, 0)) if lo3 else tl("below %s Hz") % num(f_lo_t, 0))
            res.key["lo3_%s" % names[j][0]] = lo3 or f_lo_t
    res.key["dev_max_db"] = worst
    res.primary = ("dev_max_db", tl("Largest response deviation in the band"), "dB", True)

    if band[0] >= 500:
        hf = _hf_resonance(res, fgrid, smooth, act, names, f_hi_eval, band, tol)
        _hf_findings(res, fgrid, smooth, act, names, bm, tol, f_hi_eval, setup, track, hf=hf, outliers=outl_list)
    elif mode == "antiphase":
        _vertical_findings(res, fgrid, smooth, resp, bm, setup, fgrid[0])
    else:
        _lf_findings(res, fgrid, smooth, act, names, setup)

    # ---- 4) balance / crosstalk / purity
    extra_curve = None
    if mode == "mono":
        bal = absdb[:, 0] - absdb[:, 1]
        bsm = smooth_octave_log(fgrid, bal, 1 / 3.0)
        res.add(tl("L/R balance (mean in the band)"), num(float(np.mean(bal[bm])), 2, True) + " dB",
                tl("max. deviation from the mean %s dB") % num(float(np.max(np.abs(bsm[bm] - np.mean(bal[bm])))), 2))
        spread = float(np.max(np.abs(bsm[bm] - np.mean(bal[bm]))))
        res.key["bal_spread_db"] = spread
        if spread > 1.0:
            res.find("warn", tl("The L/R balance changes by %s dB in the band. A different frequency response of the channels: check the azimuth, an equal load on "
                                "both channels (capacitance/resistance) and wear of the stylus.") % num(spread, 1))
        else:
            res.find("ok", tl("The L/R balance is stable over the whole band (spread %s dB).") % num(spread, 2))
        vert = absdb[:, 3] - absdb[:, 2]     # D vs S: share of the vertical component with a lateral signal
        extra_curve = (tl("Share of the vertical (L−R) component relative to lateral (L+R) [dB]"), vert)
        res.add(tl("Share of the vertical component in the lateral sweep (median)"), num(float(np.median(vert[bm])), 1) + " dB",
                tl("the lower, the better (ideal: a pure lateral signal)"))
        curve_balance = (tl("Balance L − R [dB]"), bal)
    elif mode in ("left", "right"):
        a_i, o_i = (0, 1) if mode == "left" else (1, 0)
        sep = absdb[:, a_i] - absdb[:, o_i]
        extra_curve = (tl("Channel separation (active − inactive) [dB]"), sep)
        for fr in (1000.0, 3000.0, 10000.0, 15000.0):
            if fgrid[0] <= fr <= fgrid[-1]:
                m_ = np.abs(np.log2(fgrid / fr)) <= 0.17
                res.add(tl("Separation at %g Hz") % fr, num(float(np.median(sep[m_])), 1) + " dB")
        sep_mid = float(np.median(sep[(fgrid >= 1000) & (fgrid <= 4000)])) if np.any((fgrid >= 1000) & (fgrid <= 4000)) else float(np.median(sep))
        res.key["sep_mid_db"] = sep_mid
        lv = "ok" if sep_mid >= 25 else ("warn" if sep_mid >= 18 else "bad")
        res.find(lv, tl("The channel separation in the range 1-4 kHz is %s dB%s") % (num(sep_mid, 1), PERIOD if lv == "ok" else
                 tl(" - low. Check the azimuth (Track 2/3 or Ortofon 5/6).")))
        curve_balance = None
    else:
        pur = absdb[:, 2] - absdb[:, 3]
        extra_curve = (tl("Residual lateral (L+R) relative to vertical (L−R) [dB]"), pur)
        res.add(tl("Residual lateral component (median)"), num(float(np.median(pur[bm])), 1) + " dB", tl("the lower, the better"))
        curve_balance = None

    # ---- 5) charts
    fl = fgrid[0]
    fh = fgrid[-1]

    def draw_resp(ax):
        if band[0] < f_hi_eval:
            b1 = min(band[1], fh)
            ax.fill_between([max(band[0], fl), b1], -tol, tol, color="#e8f5e9", zorder=0, lw=0)      # the tolerance applies only in the LP specification band
            if b1 < 0.98 * fh:
                ax.axvline(b1, color="#7aa97d", lw=0.9, ls=(0, (3, 2)), zorder=1)
                ax.text(b1, 0.97, tl(" end of the band of the LP specification"), transform=ax.get_xaxis_transform(), fontsize=6.5, color="#4f7f52", va="top", ha="left")
        for j in act:
            col = {0: COL_L, 1: COL_R, 3: COL_D}[j]
            if stepped:
                ax.plot(fgrid, resp[:, j], "o-", color=col, lw=1.0, ms=3.0, label=names[j] + tl(" (1 point = 1 sweep step)"))
                continue
            ax.plot(fgrid, resp[:, j], color=col, lw=0.4, alpha=0.5)
            ax.plot(fgrid, smooth[:, j], color=col, lw=1.3, label=names[j] + tl(" (smoothed 1/6 oct.)"))
        logfreq_axis(ax, fl, fh)
        shown = (resp if stepped else smooth)[:, act]
        shown = shown[fgrid <= 40000.0]
        peak_shown = float(np.nanmax(np.abs(shown))) if shown.size else worst
        lim = max(3.0, min(14.0, max(worst * 1.5 + 1, 1.15 * peak_shown + 0.5)))
        ax.set_ylim(-lim, lim)
        style_ax(ax, tl("Frequency [Hz]"), tl("Response relative to 1 kHz [dB]"))
        ax.legend(fontsize=7, loc="lower left")
    res.plots.append(PlotSpec(tl("Frequency response%s (green band = tolerance ±%s dB)") % (tl(" after removing the RIAA curve") if riaa_on else "", num(tol, 1)), draw_resp, height=1.5))

    def draw_extra(ax):
        ttl, y = extra_curve
        ax.plot(fgrid, y, color=COL_K, lw=0.6)
        ax.plot(fgrid, smooth_octave_log(fgrid, y, 1 / 3.0), color=COL_S, lw=1.3)
        logfreq_axis(ax, fl, fh)
        style_ax(ax, tl("Frequency [Hz]"), ttl)
    res.plots.append(PlotSpec(extra_curve[0], draw_extra))
    if curve_balance:
        def draw_bal(ax):
            ttl, y = curve_balance
            ax.plot(fgrid, y, color=COL_K, lw=0.6)
            ax.plot(fgrid, smooth_octave_log(fgrid, y, 1 / 3.0), color=COL_S, lw=1.3)
            logfreq_axis(ax, fl, fh)
            style_ax(ax, tl("Frequency [Hz]"), ttl)
        res.plots.append(PlotSpec(curve_balance[0], draw_bal))

    def draw_law(ax):
        if stepped:
            ax.plot(tb + tstart, fb, "-", color=COL_R, lw=1.6, label=tl("sweep steps (plateaus of constant frequency)"))
        else:
            ax.plot(tb[valid] + tstart, fb[valid], ".", color="#aaaaaa", ms=2, label=tl("measured (ridge in the spectrogram)"))
            tt = np.linspace(t_a, t_b, 200)
            ax.plot(tt + tstart, law["f_of_t"](tt), color=COL_R, lw=1.0, label=tl("sweep model"))
        ax.set_yscale("log")
        from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
        tk_ = [v for v in (10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000) if f_lo_t * 0.9 <= v <= f_hi_eval * 1.1]
        ax.yaxis.set_major_locator(FixedLocator(tk_))
        ax.yaxis.set_minor_locator(NullLocator())
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: ("%g k" % (v / 1000.0)) if v >= 1000 else "%g" % v))
        style_ax(ax, tl("Time in the file [s]"), tl("Frequency [Hz]"))
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("Check: course of the sweep over time"), draw_law))

    res.spec_fmax = min(max(f_hi_t * 1.05, min(f_hi_t * 1.6, 40000.0)), fs / 2.0)
    res.spec_log = True
    res.key["f_hi_eval"] = f_hi_eval
    return res


def _crossing(f, y, level, up):
    """The first frequency (from 1 kHz upwards / downwards) where the curve drops below 'level'."""
    if up:
        m = f >= 1000.0
        idx = np.flatnonzero(m & (y <= level))
        return float(f[idx[0]]) if idx.size else None
    m = f <= 1000.0
    idx = np.flatnonzero(m & (y <= level))
    return float(f[idx[-1]]) if idx.size else None


def _hf_findings(res, f, sm, act, names, bm, tol, f_hi, setup, track, hf=None, outliers=()):
    for fo, items in outliers:
        txt = ", ".join("%s %s dB" % (nm, num(d, 1, True)) for nm, d in items)
        res.find("warn", tl("An isolated sweep step at %s Hz differs by %s from both neighbouring steps - that is not the shape of the cartridge response "
                            "(which is smooth). Probably a local fault in the groove (dust, damage) or in the cut, interference or an error in measuring the "
                            "step. It was not counted into the deviations. Repeat the play of the track (if the same step recurs, it is a property of the LP).") % (num(fo, 0), txt))
    worst_pos, worst_neg = 0.0, 0.0
    f_pos = f_neg = None
    for j in act:
        s_ = sm[bm, j]
        if s_.max() > worst_pos:
            worst_pos, f_pos = float(s_.max()), float(f[bm][np.argmax(s_)])
        if s_.min() < worst_neg:
            worst_neg, f_neg = float(s_.min()), float(f[bm][np.argmin(s_)])
    dev = max(worst_pos, -worst_neg)
    lv = "ok" if dev <= tol else ("warn" if dev <= 2 * tol else "bad")
    if lv == "ok":
        res.find("ok", tl("The frequency response is within the tolerance ±%s dB (largest deviation %s dB).") % (num(tol, 1), num(dev, 2)))
        return
    mm = setup.cart_type in ("MM", "MI")
    parts = []
    if worst_pos > tol:
        edge = f_pos is not None and f_pos >= 0.9 * f[bm].max()
        parts.append(tl("peak %s dB at %s Hz%s") % (num(worst_pos, 1, True), num(f_pos, 0),
                     tl(" (at the edge of the band - the response keeps rising)") if (edge and hf and hf["f"] > f[bm].max()) else ""))
    if worst_neg < -tol:
        parts.append(tl("drop %s dB at %s Hz") % (num(worst_neg, 1, True), num(f_neg, 0)))
    res.find(lv, tl("Response outside the tolerance ±%s dB: %s.") % (num(tol, 1), ", ".join(parts)))
    if hf and hf["h"] > tol:
        pts = ", ".join(t for t in ((tl("%s dB at 10 kHz") % num(hf["v10"], 1, True)) if hf["v10"] is not None else "",
                                   (tl("%s dB at 16 kHz") % num(hf["v16"], 1, True)) if hf["v16"] is not None else "",
                                   (tl("%s dB at 20 kHz") % num(hf["v20"], 1, True)) if hf["v20"] is not None else "") if t)
        if hf["confirmed"]:
            res.find("info", tl("The response peaks at %s kHz (%s dB relative to 1 kHz). This is a cartridge resonance (cantilever/stylus), not a measurement "
                                "error; its run-out shows as a rise in the treble (%s). A peak at 15-30 kHz is common with cartridges with a shaped stylus (not "
                                "rarely several dB up to ~10 dB); more important is whether the rise reaches into the audible band (10-16 kHz).") % (num(hf["fp"] / 1000.0, 1), num(hf["h"], 1, True), pts))
        else:
            res.find("info", tl("The response in the treble rises up to the end of the measured range (%s dB at %s kHz; %s) - the peak of the cartridge resonance "
                                "lies above it. To find its position use the sweep up to 50 kHz (Ortofon Test Record, recording at 192 kHz).") % (num(hf["h"], 1, True), num(hf["fp"] / 1000.0, 1), pts))
    if worst_pos > tol:
        res.actions.append(tl("Peak in the treble: ") + (
            tl("with an MM/MI cartridge reduce the load capacitance (cable + preamp input) or the load resistance - the resonance of the coil and "
               "the capacitance shifts higher / its Q decreases.") if mm else
            tl("with an MC cartridge it is usually the mechanical resonance of the cantilever/stylus (15-30 kHz) and the load resistance hardly "
               "changes it (the MC coil has a low inductance, the electrical resonance lies far above 100 kHz). Take it as a property of the "
               "cartridge; changing the load (e.g. 100 Ω vs 47 kΩ, if the preamp allows it) can fine-tune it only by a few tenths of a dB.")))
    if worst_neg < -tol:
        res.actions.append(tl("Drop in the treble: ") + (
            tl("with an MM/MI cartridge try a larger load capacitance or a higher load resistance (more treble); check the length and capacitance of the cable.")
            if mm else
            tl("with an MC cartridge the load affects the treble only little; a roll-off rather means a worn stylus, unsuitable VTA/SRA or a "
               "filter in the preamp/ADC (verify the HF correction of RIAA - Track 5).")))
        res.actions.append(tl("In case of a roll-off also check the condition of the stylus (wear), the tracking force and the input anti-aliasing filter of the ADC (at 44.1/48 kHz sampling)."))
    res.actions.append(tl("Note: the measured deviations also include the inaccuracy of the recording itself and of the RIAA correction of the preamp. Use Track 5 (10 kHz) to calibrate the HF correction."))


def _vertical_findings(res, f, sm, resp, bm, setup, f_first):
    if setup.view_stretch != 1.0:       # recording at 45 rpm: the arm resonance is a mechanical thing - it is judged at the REAL frequency (axis × 1.35)
        f = f * setup.view_stretch
    j = 3
    y = sm[:, j]
    base_m = (f >= 100) & (f <= 500)
    base = float(np.median(y[base_m])) if np.any(base_m) else 0.0
    low = f <= 60
    if not np.any(low):
        return
    ys = y[low] - base
    i = int(np.argmax(ys))
    fpk, hpk = float(f[low][i]), float(ys[i])
    at_edge = i <= 1
    res.key["res_peak_db"] = hpk
    if hpk > 1.5 and not at_edge:
        unc = _unconfirmed(fpk, f[0])
        if not unc:
            res.key["res_hz"] = fpk
        res.add(tl("Vertical resonance (response peak)") if not unc else tl("Peak of the vertical response (resonance not confirmed)"),
                "%s Hz, %s dB" % (num(fpk, 1), num(hpk, 1, True)),
                "" if not unc else tl("suspicious - see below"))
    elif hpk > 1.5:
        res.add(tl("Vertical resonance"), tl("below %s Hz (the response is still rising at the end of the sweep)") % num(f[0], 0))
    else:
        res.add(tl("Vertical resonance"), tl("not detected in the range %g-60 Hz") % f[0])
    fit = _fit_hp2(f, resp[:, j]) if (hpk > 1.5 and not at_edge and _unconfirmed(fpk, f[0])) else None
    if fit is not None:
        res.key["res_fit_f0"], res.key["res_fit_q"] = fit[0], fit[1]
    _resonance_assessment(res, fpk if (hpk > 1.5 and not at_edge) else None, hpk, setup, f[0], vertical=True, fit=fit)


def _lf_findings(res, f, sm, act, names, setup):
    st = setup.view_stretch             # 45 rpm: the arm resonance and the subsonic filter are in real Hz (axis × 1.35)
    if st != 1.0:
        f = f * st
    lo3s = [(res.key.get("lo3_%s" % names[j][0]) or 0.0) * st or None for j in act]
    lo3 = max([v for v in lo3s if v] or [f[0]])
    bm = (f >= 100) & (f <= 500)
    peaks = []
    for j in act:
        y = sm[:, j]
        base = float(np.median(y[bm])) if np.any(bm) else 0.0
        low = f <= 60
        ys = y[low] - base
        i = int(np.argmax(ys))
        peaks.append((float(f[low][i]), float(ys[i]), i <= 1))
    fpk, hpk, edge = max(peaks, key=lambda t: t[1])
    if hpk > 1.5 and not edge:
        if not _unconfirmed(fpk, f[0]):
            res.key["res_hz"] = fpk
        res.add(tl("Tonearm/cartridge resonance (bass peak)"), "%s Hz, %s dB" % (num(fpk, 1), num(hpk, 1, True)))
    if lo3 > 1.2 * f[0] + 1:
        res.find("warn", tl("The bass falls by −3 dB already at %s Hz. With an RIAA preamp and ADC this is usually given by the subsonic filter, coupling "
                            "capacitors or the input high-pass of the ADC (not by the cartridge). Check the LF correction (Track 8).") % num(lo3, 0))
    else:
        res.find("ok", tl("The bass is flat down to %s Hz (the −3 dB point is not reached).") % num(f[0], 0))
    _resonance_assessment(res, fpk if (hpk > 1.5 and not edge) else None, hpk, setup, f[0], vertical=False)


def _fit_hp2(f, y, f_max=400.0):
    """Fits the response (dB relative to the high band) with a damped 2nd-order high-pass |H| = r²/√((1−r²)²+(r/Q)²), r = f/f0 - the shape of the resonance
    arm + cartridge (below f0 a drop of 12 dB/oct., at f0 a peak ≈ Q). Returns (f0, Q, rms deviation in dB) or None if there is too little data or the shape does not fit."""
    from scipy.optimize import least_squares
    f = np.asarray(f, float)
    y = np.asarray(y, float)
    m = (f <= f_max) & np.isfinite(y)
    if int(m.sum()) < 8:
        return None
    ff, yy = f[m], y[m]

    def mod(p, x):
        r = x / p[0]
        return 20.0 * np.log10(r ** 2 / np.sqrt((1.0 - r ** 2) ** 2 + (r / p[1]) ** 2)) + p[2]
    best = None
    for f0 in (8.0, 12.0, 18.0, 25.0, 35.0, 50.0):
        for q in (0.7, 1.5, 3.0):
            try:
                r_ = least_squares(lambda p: mod(p, ff) - yy, [f0, q, 0.0], bounds=([3.0, 0.4, -3.0], [80.0, 12.0, 3.0]))
            except Exception:
                continue
            if best is None or r_.cost < best.cost:
                best = r_
    if best is None:
        return None
    rms = float(np.sqrt(np.mean((mod(best.x, ff) - yy) ** 2)))
    flat = float(np.sqrt(np.mean((yy - np.median(yy)) ** 2)))
    if rms > 1.0 or rms > 0.5 * flat:
        return None
    return float(best.x[0]), float(best.x[1]), rms


def _unconfirmed(fpk, fmin):
    """A response peak above 20 Hz is not considered a confirmed arm + cartridge resonance: common combinations have 7-14 Hz (f = 159/√(m·C); 27 Hz would
    require e.g. 10 g and 3.5 cu - an extremely stiff cartridge), while the shape of the cut of the test LP below ~30 Hz need not be flat."""
    return fpk is not None and fpk > 20.0


def _resonance_assessment(res, fpk, hpk, setup, fmin, vertical, fit=None):
    exp = setup.resonance_hz()
    kind = tl("vertical") if vertical else tl("lateral")
    if _unconfirmed(fpk, fmin):
        txt = (tl("The response (%s) has a peak of %s dB at %s Hz and falls below it%s.") % (
            kind, num(hpk, 1, True), num(fpk, 1),
            (tl(" (the sweep can be measured only down to %s Hz, below that the steps are too weak)") % num(fmin, 0)) if fmin > 12.0 else ""))
        if fit is not None:
            txt += (tl(" The curve is smooth and corresponds very well to a damped 2nd-order resonant system (f0 ≈ %s Hz, Q ≈ %s, fit deviation %s dB), "
                       "so it is neither noise nor an isolated tooth.") % (num(fit[0], 0), num(fit[1], 1), num(fit[2], 1)))
        txt += (tl(" Such a high tonearm + cartridge resonance is very unlikely with common combinations (typically 7-12 Hz; %s Hz would require an "
                   "extremely stiff cartridge and a light arm)") % num(fit[0] if fit is not None else fpk, 0))
        mt = setup.total_mass_g()
        if fit is not None and mt > 0:
            txt += tl(", at a total mass of %s g this would mean a vertical compliance of only ≈ %s cu") % (num(mt, 1), num((159.0 / fit[0]) ** 2 / mt, 1))
        txt += (tl(", therefore it is not reported as a tonearm resonance. It is more likely a property of the cut of this sweep on the test LP or "
                   "another vertical resonance (stand, headshell). Verification: if your system causes it, a similar peak at 20-40 Hz must also "
                   "appear in the spectrum of the vertical pink noise (AP Track 13) compared with lateral (Track 12); if it is not there, it is the "
                   "LP. The real resonance of the arm probably lies below the measured range. Enter the mass of the arm, the cartridge and the "
                   "compliance in the Setup (the program calculates the expected resonance) and compare with the lateral sweep (AP Track 7)."))
        res.find("info", txt)
        if exp:
            res.find("info", tl("Expected resonance from mass and compliance: %s Hz (only a peak at %s Hz was measured).") % (num(exp, 1), num(fpk, 1)))
        else:
            res.notes.append(("info", tl("To compare the resonance with the calculation enter the effective mass of the arm, the mass of the cartridge and its compliance in the Setup.")))
        return
    if fpk is None:
        res.find("info", tl("The resonance (%s) is not clearly visible in the measured range (the sweep ends at %g Hz). It typically lies at 8-12 Hz; if the "
                            "response rises at the end of the sweep, it is probably below %g Hz.") % (kind, fmin, fmin))
    else:
        if fpk < 7:
            res.find("warn", tl("The resonance (%s) %s Hz is low (<7 Hz): risk of influence by LP warps and higher sensitivity to shocks. Consider a lighter "
                                "arm/lower effective mass or a stiffer (less compliant) cartridge.") % (kind, num(fpk, 1)))
        elif fpk > 14:
            res.find("warn", tl("The resonance (%s) %s Hz is high (>14 Hz): it is approaching the audible bass band. Consider a heavier arm/headshell or a more "
                                "compliant cartridge.") % (kind, num(fpk, 1)))
        else:
            res.find("ok", tl("The resonance (%s) %s Hz lies in the recommended band (approx. 8-12 Hz, tolerated 7-14 Hz).") % (kind, num(fpk, 1)))
        if hpk > 6:
            res.find("warn", tl("The resonance peak is marked (%s dB) - weak damping of the arm (e.g. silicone damping) may help.") % num(hpk, 1))
    if exp:
        txt = tl("Expected resonance from mass and compliance: %s Hz") % num(exp, 1)
        if fpk is not None:
            d = (fpk / exp - 1) * 100
            txt += tl("; measured %s Hz (%s %%).") % (num(fpk, 1), num(d, 0, True))
            if abs(d) > 25:
                txt += (tl(" A large deviation - check the entered values (effective arm mass, mass of the cartridge + screws, compliance at 10 vs 100 Hz); "
                           "the compliance of older cartridges changes over time."))
        res.find("info", txt)
    else:
        res.notes.append(("info", tl("To compare the resonance with the calculation enter the effective mass of the arm, the mass of the cartridge and its compliance in the Setup.")))
