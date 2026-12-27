"""Analysis of the tone tracks: 1 kHz reference, azimuth (crosstalk), 10 kHz / 100 Hz comparison, vertical signal."""
from ..i18n import tl, PERIOD
import numpy as np
from scipy import signal
from ..model import PlotSpec
from ..dsp import (active_segment, decimate_to, peak_freq, inst_freq, phase_slope_freq, bandpass,
                   db, dbfs_rms, wrap_deg)
from .. import defects, xtalk
from .common import (new_result, require_stereo, check_audio, num, grade, style_ax, logfreq_axis,
                     COL_L, COL_R, COL_K, AnalysisError)

CH = ("L", "R")
THD_OK, THD_WARN = 2.0, 5.0      # % - indicative thresholds for the THD from vinyl (valid for tones up to ~2 kHz; above that informative only)
THD_INFO_F0 = 3000.0              # Hz - from this tone frequency the THD is informative only (the distortion of the cut/tracking grows with frequency)
SPEED_OK, SPEED_WARN = 0.5, 1.5   # % - deviation of the rotation speed (0.5 % ≈ 9 cents; the accuracy also depends on the pressing of the LP)
BAL_OK, BAL_WARN = 1.2, 2.5       # dB - channel balance at 1 kHz (the usual tolerance of cartridges is ±1 dB; it can be equalised with the balance control)
SEP_OK, SEP_WARN = 22.0, 15.0     # dB - channel separation at 1 kHz
AZ_DIFF_OK, AZ_DIFF_WARN = 6.0, 12.0   # dB - the crosstalk difference L→R / R→L
AZ_DEG_OK, AZ_DEG_WARN = 1.0, 2.0      # ° - estimate of the azimuth error (up to 1° it has no audible effect in practice)
XT_FLOOR_DB = -70.0                    # dB - crosstalk below this limit is at the level of noise/numerics (a real cartridge does not reach it)
AZ_HINT_DEG = 0.3                      # ° - from this error on, a (optional) fine adjustment with a direction is stated
CANCEL_OK, CANCEL_WARN = 22.0, 15.0    # dB - suppression of the vertical signal when adding L+R (Track 14)
CMP_OK, CMP_WARN = 1.0, 2.5            # dB - deviation of 10 kHz / 100 Hz relative to 1 kHz
PH_OK_DEG, PH_WARN_DEG = 8.0, 20.0     # ° at 1 kHz; at higher frequencies the threshold is scaled according to the equivalent time shift
PH_OK_US, PH_WARN_US = 22.0, 55.0      # µs - equivalent time shift between the channels


def phase_limits(f0):
    """Thresholds of the L/R phase difference [°] for the tone f0: at least PH_*_DEG, at higher frequencies according to the equivalent time shift."""
    return max(PH_OK_DEG, 360.0 * f0 * PH_OK_US * 1e-6), max(PH_WARN_DEG, 360.0 * f0 * PH_WARN_US * 1e-6)


def _mix(xd, mode):
    if mode == "left":
        return xd[:, 0]
    if mode == "right":
        return xd[:, 1]
    if mode == "antiphase":
        return xd[:, 0] - xd[:, 1]
    return xd[:, 0] + xd[:, 1]


def tone_thd(x1, fs, f0, win_s=0.25, nh=8, max_frames=40, return_detail=False):
    """Median THD and THD+N (as a ratio, not in %) of one channel per frame via FFT (Blackman-Harris).

    THD: the sum of harmonics 2-8 with NOISE COMPENSATION - from the power of every harmonic the groove/ADC noise estimated
    from the surrounding frequency bins is subtracted, and a harmonic that does not stand out above the noise is not counted. Groove noise and hum thus
    do not raise the apparent “distortion”.
    THD+N: the whole band without the subsonic rumble (from 80 Hz) up to 20 kHz without the fundamental (±4 bins).
    """
    N = int(win_s * fs)
    if len(x1) < N:
        N = len(x1)
    H = max(1, N // 2)
    starts = np.arange(0, len(x1) - N + 1, H)
    if len(starts) > max_frames:
        starts = starts[np.linspace(0, len(starts) - 1, max_frames).astype(int)]
    w = signal.windows.blackmanharris(N)
    df = fs / N
    lobe = 4
    thd, thdn = [], []
    harm = []
    floors = []
    k_lo = int(min(80.0, 0.6 * f0) / df)
    k_hi = int(min(20000.0, 0.45 * fs) / df)
    for s0 in starts:
        X = np.abs(np.fft.rfft(x1[s0:s0 + N] * w)) ** 2
        kc = int(round(f0 / df))
        a, b = max(1, int(kc * 0.98)), min(len(X) - 1, int(kc * 1.02) + 1)
        k1 = a + int(np.argmax(X[a:b]))
        p1 = X[k1 - lobe:k1 + lobe + 1].sum()
        ph = 0.0
        used = 0
        hh = []
        fl = 0.0
        for h in range(2, nh + 1):
            kh = int(round(k1 * h))
            if kh + lobe + 40 >= len(X) or h * f0 > 0.45 * fs:
                break
            kh2 = kh - 2 + int(np.argmax(X[kh - 2:kh + 3]))
            ph_raw = X[kh2 - lobe:kh2 + lobe + 1].sum()
            # noise from the surroundings (outside the lobe) - the median divided by 0.69 = the mean of the exponential distribution
            nb = np.concatenate([X[kh2 - 40:kh2 - lobe - 3], X[kh2 + lobe + 4:kh2 + 41]])
            nb = nb[nb > 0]
            n_lobe = (np.median(nb) / 0.693) * (2 * lobe + 1) if nb.size > 8 else 0.0
            fl += 3.0 * n_lobe
            clean = ph_raw - n_lobe
            if clean < 3.0 * n_lobe:          # does not stand out above the noise -> not counted
                clean = 0.0
            ph += max(clean, 0.0)
            hh.append(np.sqrt(max(clean, 0.0) / max(p1, 1e-30)))
            used += 1
        tot = X[k_lo:k_hi].sum()
        thd.append(np.sqrt(ph / max(p1, 1e-30)) if used else np.nan)
        thdn.append(np.sqrt(max(tot - p1, 0.0) / max(p1, 1e-30)))
        harm.append(hh + [0.0] * (nh - 1 - len(hh)))
        floors.append(np.sqrt(fl / max(p1, 1e-30)))
    t_ = float(np.nanmedian(thd)) if not np.all(np.isnan(thd)) else np.nan
    n_ = float(np.median(thdn))
    if return_detail:
        return t_, n_, np.median(np.array(harm), axis=0), float(np.median(floors))
    return t_, n_


def tone_run(s, fsd, f_est, min_s=2.0, rel_db=-6.0, margin_s=0.3):
    """The longest continuous section in which the tone is really present (the envelope in a narrow band around the tone ≥ −6 dB from the median), without the edges.

    The overall `active_segment` judges the energy of the whole band, so with a quieter tone (−20 dB) or a noisy edge (crackle in the lead-in/lead-out groove)
    it also catches the surroundings of the track where the tone is not and the instantaneous frequency is just noise. Returns (v0, v1) in samples of `s`, or None."""
    n = len(s)
    if n < int(2.5 * min_s * fsd):
        return None
    f_lo, f_hi = f_est * 0.92, min(f_est * 1.08, 0.45 * fsd)
    z = signal.hilbert(bandpass(s - np.mean(s), fsd, f_lo, f_hi))
    blk = max(1, int(0.05 * fsd))
    nb = n // blk
    e = np.abs(z[:nb * blk]).reshape(nb, blk)
    env = np.sqrt(np.mean(e ** 2, axis=1))
    k = max(1, int(round(0.25 / 0.05)))
    sm = np.convolve(env, np.ones(k) / k, mode="same")
    med = float(np.median(sm))
    if med <= 0:
        return None
    good = sm > med * 10 ** (rel_db / 20.0)
    idx = np.flatnonzero(good)
    if idx.size == 0:
        return None
    runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
    best = max(runs, key=len)
    m = int(round(margin_s / 0.05))
    a, b = int(best[0]) + m, int(best[-1]) + 1 - m
    if (b - a) * 0.05 < min_s:
        return None
    return a * blk, b * blk


def measure_tone(audio, f_nom, mode, drop_db=12.0, margin=0.4):
    fs = audio.fs
    i0, i1 = active_segment(audio.x[:, :2], fs, drop_db=drop_db, margin_s=margin)
    if (i1 - i0) / fs < 1.0:
        raise AnalysisError(tl("The detected section with signal is shorter than 1 s. Check that the WAV contains the selected track."))
    xd, fsd = decimate_to(audio.x[i0:i1, :2], fs, 48000.0)
    s = _mix(xd, mode)
    f_est = peak_freq(s, fsd, f_nom * 0.8, f_nom * 1.2)
    run = tone_run(s, fsd, f_est)
    if run is not None and (run[0] > 0 or run[1] < len(s)):
        v0, v1 = run
        q = fs / fsd
        i0, i1 = i0 + int(round(v0 * q)), i0 + int(round(v1 * q))
        xd, s = xd[v0:v1], s[v0:v1]
        f_est = peak_freq(s, fsd, f_nom * 0.8, f_nom * 1.2)
    f_inst, env, ph = inst_freq(s, fsd, f_est * 0.9, f_est * 1.1)
    f_mean = phase_slope_freq(ph, fsd)
    # amplitudes and the mutual phase of the channels from the analytic signal (resistant to speed variation / FM):
    # a direct DFT at a single frequency would underestimate the level with wow (sidebands outside the bin).
    bp = bandpass(xd, fsd, f_mean * 0.9, f_mean * 1.1)
    z = signal.hilbert(bp, axis=0)
    tr = max(1, int(0.05 * len(z)))
    z = z[tr:-tr]
    ref = 1 if mode == "right" else 0
    # With single-channel tracks the really active channel is determined from the data (swapped L/R in the wiring or a wrong track must not
    # lead to the report “crosstalk +30 dB”): if the “inactive” channel is clearly louder, the roles of the channels are swapped.
    swapped = False
    pws = [float(np.mean(np.abs(z[:, c]) ** 2)) for c in (0, 1)]
    if mode in ("left", "right") and pws[1 - ref] > 4.0 * pws[ref]:
        ref = 1 - ref
        swapped = True
    oth = 1 - ref
    pw = pws[ref]
    r_c = np.mean(z[:, oth] * np.conj(z[:, ref])) / max(pw, 1e-30)     # coherent ratio (noise is not counted)
    a = np.zeros(2, dtype=complex)
    a[ref] = np.sqrt(pw)
    a[oth] = np.sqrt(pw) * r_c
    thd = [np.nan, np.nan]
    thdn = [np.nan, np.nan]
    harm = [None, None]
    floor = [np.nan, np.nan]
    active = [ref] if mode in ("left", "right") else [0, 1]
    for c in active:
        thd[c], thdn[c], harm[c], floor[c] = tone_thd(xd[:, c], fsd, f_mean, return_detail=True)
    return dict(i0=i0, i1=i1, xd=xd, fsd=fsd, f_mean=f_mean, f_inst=f_inst, a=a, thd=thd, thdn=thdn, harm=harm, thd_floor=floor, mode=mode,
                act=ref, swapped=swapped)


def _phase_deg(c):
    return float(np.degrees(np.angle(c)))


def analyze(audio, track, setup, partner=None):
    require_stereo(audio)
    p = track.params
    mode = p["mode"]
    f_nom = p["f0"] * setup.speed_factor
    res = new_result(track, audio)
    m = measure_tone(audio, f_nom, mode)
    fs, xd, fsd = audio.fs, m["xd"], m["fsd"]
    res.window = (m["i0"] / fs, m["i1"] / fs)
    check_audio(res, audio, m["i0"], m["i1"], expect_db=p.get("level_db", 0.0))
    aL, aR = m["a"]
    f_mean = m["f_mean"]
    res.edit("band", tl("tone band ±10 %"),
             tl("The levels and the mutual phase of the channels are measured in a band of ±10 %% around the tone (%s-%s Hz); groove noise, hum and harmonics outside the band were not included in these figures.") %
             (num(0.9 * f_mean, 0), num(1.1 * f_mean, 0)), band=(0.9 * f_mean, 1.1 * f_mean))
    lev = [float(dbfs_rms(abs(aL))), float(dbfs_rms(abs(aR)))]
    res.key["amp_sum_pk"] = float(abs(aL + aR))      # peak amplitude of the lateral sum L+R (level calibration for the estimate of the tangential error, Track 1)
    res.spec_fmax = min(24000.0, max(5000.0, p["f0"] * 5.0))

    # ------------------------------------------------------------ basic data
    res.add(tl("Tone frequency"), num(f_mean, 2) + " Hz", tl("nominal %s Hz at %s rpm") % (num(f_nom, 1), num(setup.rpm, 2)))
    speed_err = (f_mean / f_nom - 1.0) * 100.0
    res.add(tl("Rotation speed deviation"), num(speed_err, 3, True) + " %",
            tl("of the tone frequency; includes the accuracy of LP pressing and of the ADC clock (typ. <0.01 %)"))
    res.key["speed_err_pct"] = speed_err
    if abs(f_mean / f_nom - 1.0) > 0.06:
        res.find("bad", tl("The tone frequency (%s Hz) is far from the expected one (%s Hz). Check that you recorded the correct track and that the correct "
                           "speed is set (33⅓ / 45 rpm).") % (num(f_mean, 1), num(f_nom, 1)))
    else:
        lvl = grade(abs(speed_err), SPEED_OK, SPEED_WARN)
        res.find(lvl, tl("Rotation speed %s %% compared with nominal%s") % (
            num(speed_err, 2, True),
            PERIOD if lvl == "ok" else tl(" - fine-tune the speed (pitch/motor rpm, belt). Note: the accuracy also depends on the pressing of the LP.")))
    res.add(tl("Level L / R (RMS)"), tl("%s / %s dBFS") % (num(lev[0], 2), num(lev[1], 2)))

    # ------------------------------------------------------------ according to the mode
    if mode == "mono":
        _mono(res, m, aL, aR, lev, p, setup, partner, f_nom)
    elif mode in ("left", "right"):
        _single(res, m, aL, aR, lev, mode, partner, f_nom)
    else:
        _antiphase(res, m, aL, aR, lev)

    # THD (harmonics; the groove noise is subtracted) + THD+N
    ths = [(CH[c], m["thd"][c], m["thdn"][c]) for c in (0, 1) if not np.isnan(m["thd"][c])]
    if ths:
        res.edit("subtract", tl("THD without groove noise"),
                 tl("THD: from the power of each harmonic (2nd-8th) the groove and ADC noise estimated from the surrounding frequencies was "
                    "subtracted, and a harmonic that does not stand out of it (< 3×) is not counted. THD+N (including noise) is shown separately in "
                    "the table and the subtraction does not apply to it."))
        def _tv(c):
            t_, fl_ = m["thd"][c], m["thd_floor"][c]
            return ("< %s %%" % num(100 * fl_, 2)) if (t_ <= 0.0 and fl_ > 0) else ("%s %%" % num(100 * t_, 3))
        res.add(tl("THD (harmonics 2-8, without noise)"), " / ".join("%s %s" % (CH[c], _tv(c)) for c in (0, 1) if not np.isnan(m["thd"][c])),
                tl("groove noise and hum are subtracted from the harmonics; “<” = the harmonics are below the noise level"))
        res.add(tl("THD+N (80 Hz-20 kHz, including noise)"), " / ".join("%s %s %%" % (n, num(100 * tn, 3)) for n, _, tn in ths),
                tl("for information: contains groove noise, crackle and hum"))
        c_w = max((0, 1), key=lambda c: (-1 if np.isnan(m["thd"][c]) else m["thd"][c]))
        hv = m["harm"][c_w]
        if hv is not None and np.max(hv) > 0:
            hk = int(np.argmax(hv))
            res.add(tl("Dominant harmonic (%s)") % CH[c_w], "H%d: %s dB (%s %%)" % (hk + 2, num(float(db(hv[hk])), 1), num(100 * float(hv[hk]), 3)),
                    tl("even ones (H2, H4) tend to come from the cut/VTA, odd ones (H3, H5) from groove tracking"))
            res.key["thd_dom_h"] = float(hk + 2)
        worst = max(t for _, t, _ in ths) * 100
        res.key["thd_pct"] = worst
        res.key["thdn_pct"] = max(tn for _, _, tn in ths) * 100
        lvl = grade(worst, THD_OK, THD_WARN)
        txt = tl("THD %s %% ") % num(worst, 2)
        if p["f0"] >= THD_INFO_F0:
            lvl = "info"          # at high frequencies (10 kHz: H2 = 20 kHz) the THD from vinyl cannot be measured reliably
            res.find("info", txt + tl("at the %s kHz tone it is for information only (the harmonics lie above ~%s kHz, where the cut and groove-tracing distortion "
                                      "dominates; it says nothing about the cartridge setup).") % (num(p["f0"] / 1000.0, 1), num(2 * p["f0"] / 1000.0, 0)))
        elif lvl == "ok":
            res.find("ok", txt + tl("- within the norm for playing vinyl from a test LP (indicatively up to %s %%).") % num(THD_OK, 1))
        else:
            res.find(lvl, txt + tl("- elevated. Possible causes: a worn/dirty stylus, wrong VTA/SRA, low/high tracking force (VTF), faulty anti-skating, an "
                                   "overloaded ADC/preamp input (wrong gain), or a worn/damaged LP."))
        res.notes.append(("info", tl("THD from vinyl is not the pure distortion of an amplifier: it also contains the distortion of the cut and pressing of the LP and "
                                     "the distortion in tracking the groove (tracing distortion), so values of 0.3-1.5 % are common. It serves best for COMPARING "
                                     "before/after an adjustment (VTA, tracking force, anti-skating, load), not as an absolute verdict. Groove noise, hum and slow "
                                     "speed variation (wow) are not counted into THD.")))

    _lp_defects(res, audio, m, setup, mode)
    _plots(res, m, f_nom)
    res.key["f_mean_hz"] = f_mean
    return res


def _lp_defects(res, audio, m, setup, mode):
    """LP defects (eccentricity, warp) from a longer tone - informative only, skipped with a shorter recording."""
    try:
        if (m["i1"] - m["i0"]) / audio.fs < 7.0:
            return
        xd, fsd = m["xd"], m["fsd"]
        s = _mix(xd, mode)
        dev, fo, fm_ = defects.fm_deviation(s, fsd, m["f_mean"])
        f_rot = setup.rpm / 60.0 * (m["f_mean"] / (res.track.params["f0"] * setup.speed_factor))
        ecc = defects.eccentricity(dev, fo, f_rot)
        defects.add_eccentricity(res, ecc, setup)
        defects.add_warp(res, defects.warp(audio.x[m["i0"]:m["i1"], :2], audio.fs, f_rot))
    except Exception as e:       # the auxiliary analysis must not bring down the main one
        res.notes.append(("info", tl("LP fault detection (eccentricity/warp) did not succeed for this recording: %s") % e))


def _mono(res, m, aL, aR, lev, p, setup, partner, f_nom):
    bal = float(db(aL) - db(aR))
    ph = float(wrap_deg(_phase_deg(aR / aL)))
    res.add(tl("Channel balance (L − R)"), num(bal, 3, True) + " dB")
    res.add(tl("Phase difference of R relative to L"), num(ph, 2, True) + "°", tl("should be ≈ 0° (signals in phase)"))
    res.key["balance_db"] = bal
    res.key["phase_deg"] = ph
    res.primary = ("balance_abs", tl("Channel balance |L−R|"), "dB", True)
    res.key["balance_abs"] = abs(bal)
    lvl = grade(abs(bal), BAL_OK, BAL_WARN)
    if lvl == "ok":
        res.find("ok", tl("The channels are balanced (difference %s dB).") % num(bal, 2, True))
    else:
        side = tl("left") if bal > 0 else tl("right")
        res.find(lvl, tl("Channel imbalance %s dB (the %s channel is louder). Equalise the balance on the preamp/ADC; if the difference is larger than ~1 "
                         "dB, it may be a cartridge fault (different sensitivity of the channels), azimuth or a different load of the channels.") % (num(bal, 2, True), side))
    aph = abs(ph)
    f0 = float(p["f0"])
    us = ph / (360.0 * f0) * 1e6
    res.add(tl("Equivalent time offset of R relative to L"), num(us, 1, True) + " µs", tl("phase converted to time - independent of the tone frequency"))
    res.key["phase_delay_us"] = us
    if aph > 150:
        res.find("bad", tl("The channels are out of phase (%s°) - one channel probably has inverted polarity (wiring of the cartridge/cable/preamp).") % num(ph, 0))
    else:
        ok_d, warn_d = phase_limits(f0)
        lvl = grade(aph, ok_d, warn_d)
        if lvl == "ok":
            res.find("ok", tl("The L/R phase is fine (%s°, ≈ %s µs).") % (num(ph, 1, True), num(abs(us), 0)))
        else:
            res.find(lvl, tl("The L/R phase difference %s° (≈ %s µs) is larger than is usual. Possible causes: different load/electrical properties of the "
                             "channels (at high frequencies especially a different resonance), faulty wiring, or a time offset in the ADC/preamp.") % (
                              num(ph, 1, True), num(abs(us), 0)))
    # comparison modes (HF / LF)
    cmpk = p.get("compare")
    if cmpk:
        _compare(res, m, lev, cmpk, partner, setup, p)
    elif p.get("level_db", 0) == 0 and p["f0"] == 1000 and partner is None:
        pass


def _compare(res, m, lev, cmpk, partner, setup, p):
    label = tl("10 kHz") if cmpk == "HF" else "100 Hz"
    if partner is None:
        res.find("warn", tl("The reference file (%s) is missing - without it the deviation %s from 1 kHz cannot be determined. Only absolute levels are shown.") %
                 (tl("Track 4") if cmpk == "HF" else tl("Track 1"), label))
        return
    pm = measure_tone(partner, 1000.0 * setup.speed_factor, "mono")
    pl = [float(dbfs_rms(abs(pm["a"][0]))), float(dbfs_rms(abs(pm["a"][1])))]
    d = [lev[0] - pl[0], lev[1] - pl[1]]
    res.add(tl("Reference 1 kHz (L / R)"), tl("%s / %s dBFS") % (num(pl[0], 2), num(pl[1], 2)), tl("file: ") + _short(partner.path))
    res.add(tl("Deviation %s relative to 1 kHz (L / R)") % label, "%s / %s dB" % (num(d[0], 2, True), num(d[1], 2, True)),
            tl("should be 0 dB; both files must be recorded with the same gain"))
    worst = max(abs(d[0]), abs(d[1]))
    res.key["cmp_err_abs"] = worst
    res.primary = ("cmp_err_abs", tl("Deviation %s relative to 1 kHz (max. of the channels)") % label, "dB", True)
    lvl = grade(worst, CMP_OK, CMP_WARN)
    res.find(lvl, tl("Deviation at %s: L %s dB, R %s dB%s") % (label, num(d[0], 2, True), num(d[1], 2, True),
                                                           PERIOD if lvl == "ok" else tl(" - outside the tolerance ±%s dB.") % num(CMP_OK, 1)))
    if lvl != "ok":
        avg = 0.5 * (d[0] + d[1])
        if cmpk == "HF":
            low = avg < 0
            res.actions.append(tl("A preamp with adjustable HF correction: %s HF until the level at 10 kHz equals the level at 1 kHz (Track 4).") %
                               (tl("increase", "imp.") if low else tl("decrease", "imp.")))
            if setup.cart_type in ("MM", "MI"):
                res.actions.append(tl("MM/MI cartridge: the treble is influenced by the load. %s") % (
                    tl("With a treble roll-off try a larger load capacitance or a higher load resistance (shifts the resonance down/reduces the damping).")
                    if low else
                    tl("With an excessive treble peak try a smaller capacitance or a lower load resistance (more damping).")))
            else:
                res.actions.append(tl("MC cartridge: the treble can be influenced by the load resistance (lower resistance = more damping); the changes are usually "
                                      "small. Also check the capacitance of the cable and of the preamp input."))
            if abs(d[0] - d[1]) > 1.0:
                res.actions.append(tl("The channels differ by %s dB - check the azimuth and an equal electrical load on both channels.") % num(abs(d[0] - d[1]), 2))
        else:
            res.actions.append(tl("A preamp with adjustable LF correction: adjust LF so that the level at 100 Hz matches 1 kHz. If the preamp is not adjustable, "
                                  "check the subsonic filter, the input high-pass of the ADC and the coupling capacitors - they reduce the bass."))
    if cmpk == "HF" and worst > CMP_OK and partner is not None:
        res.notes.append(("info", tl("The 10 kHz tone is near the upper limit at 44.1/48 kHz sampling. The anti-aliasing filter of the ADC may slightly reduce the level.")))


def _short(path):
    import os
    return os.path.basename(path)


def _lean_text(theta_deg, short=False):
    """Verbal description of the tilt of the cartridge from the azimuth estimate θ (θ = −tg δ; δ < 0 ⇒ the top of the cartridge is tilted outwards, towards the edge of the record)."""
    if abs(theta_deg) < 0.05:
        return tl("no tilt")
    if theta_deg > 0:
        return tl("top of the cartridge tilted towards the edge of the record") if short else tl("the cartridge is tilted towards the edge of the record (the outer side is lower)")
    return tl("top of the cartridge tilted towards the centre of the record") if short else tl("the cartridge is tilted towards the centre of the record (the inner side is lower)")


def azimuth_advice(theta_deg, optional=False):
    """Verbal recommendation of the direction of rotation of the cartridge (about the longitudinal axis) from the estimate of the azimuth error θ [°].

    Derivation (45/45 stereo groove, left channel = inner wall, right = outer): when the body of the cartridge is tilted by an angle δ about the longitudinal axis
    the crosstalk is R/L = tg δ and L/R = −tg δ, hence θ = ½(Re c₃ − Re c₂) = −tg δ. θ > 0 ⇒ δ < 0 ⇒ the top of the cartridge is tilted outwards (towards the edge of the record),
    so the outer side of the cartridge (closer to the edge) is lower - it has to be raised (or the inner one lowered)."""
    mag = abs(theta_deg)
    if theta_deg > 0:
        how = (tl("raise the side of the cartridge closer to the EDGE of the record (and/or lower the side closer to the centre) - i.e. tilt the top "
                  "of the cartridge by ≈ %s° towards the CENTRE of the record") % num(mag, 1))
    else:
        how = (tl("raise the side of the cartridge closer to the CENTRE of the record (and/or lower the side closer to the edge) - i.e. tilt the top "
                  "of the cartridge by ≈ %s° towards the EDGE of the record") % num(mag, 1))
    return (tl("%sAzimuth: %s. Rotation about the longitudinal axis of the cartridge - best with the azimuth screw/headshell; rotating the whole "
               "arm in its cradle changes along with the azimuth also the position of the stylus (SRA), so the VTA has to be verified again "
               "afterwards. Indicatively: 1° corresponds to a height difference of ≈ 0.3 mm between the edges of the cartridge body (width ≈ 18 "
               "mm). The direction is derived from the 45/45 model - VERIFY it with the first attempt: after a small change repeat Track 2 and "
               "Track 3; if |θ| falls, continue; if it rises, turn the opposite way. Target: |θ| ≲ 0.5° and better crosstalk in both directions "
               "(do not treat the difference of the crosstalks in dB as a target - see the note on crosstalk). Azimuth and VTA influence each "
               "other (changing the arm height also tilts the stylus sideways), so verify the azimuth after every VTA change and the VTA after "
               "every larger intervention in the azimuth.") % (tl("Optional fine-tuning - ") if optional else "", how))


def _single(res, m, aL, aR, lev, mode, partner, f_nom):
    act = m["act"]                      # the really active channel (from the data)
    oth = 1 - act
    a = (aL, aR)
    r = a[oth] / a[act]
    xt = float(db(r))
    nm = "L→R" if act == 0 else "R→L"
    expected = tl("left") if mode == "left" else tl("right")
    actual = tl("left", "loc.") if act == 0 else tl("right", "loc.")
    if m["swapped"]:
        res.find("bad", tl("The signal is in the %s channel although this track should play only the %s channel. Either the file contains a different track "
                           "than the one you selected (Track 2 ↔ Track 3 / left ↔ right Ortofon), or the L/R channels are swapped in the wiring (cartridge, "
                           "cable, ADC/preamp input). Furthermore the crosstalk is calculated from the channel in which the signal really is (%s).") % (actual, expected, nm))
    res.add(tl("Crosstalk %s") % nm, num(xt, 2) + " dB", tl("level of the inactive channel relative to the active one"))
    res.add(tl("Phase of the crosstalk relative to the active channel"), num(_phase_deg(r), 1, True) + "°")
    res.key["xtalk_db"] = xt
    res.key["xt_re"] = float(np.real(r))
    res.key["active_ch"] = "LR"[act]
    res.primary = ("xtalk_db", tl("Crosstalk %s") % nm, "dB", True)
    sep = -xt
    lvl = grade(sep, SEP_OK, SEP_WARN, higher_is_worse=False) if sep > 0 else "bad"
    if sep <= 0:
        txt = tl("The inactive channel is louder than the active one (%s dB) - the measurement makes no sense, check the track and the channel wiring.") % num(xt, 1)
    else:
        txt = tl("Crosstalk %s is %s dB (channel separation %s dB)%s") % (
            nm, num(xt, 1), num(sep, 1),
            PERIOD if lvl == "ok" else tl(" - a lower separation than is usual for a good cartridge (indicatively ≥ 25 dB at 1 kHz). Check the azimuth."))
    res.find(lvl, txt)
    if partner is not None:
        pm = measure_tone(partner, f_nom, "right" if mode == "left" else "left")
        pa = pm["a"]
        pact = pm["act"]
        pr = pa[1 - pact] / pa[pact]
        if pact == act:
            res.find("warn", tl("The supplementary file (%s) has the signal in the same channel (%s) as the main file - to calculate the azimuth you need an "
                                "L-only and an R-only pair (e.g. Track 2 and Track 3).") % (_short(partner.path), "L" if act == 0 else "R"))
            return
        # c2 = R/L from the recording where the left channel plays; c3 = L/R from the recording where the right channel plays
        c2, c3 = (r, pr) if act == 0 else (pr, r)
        xt2, xt3 = float(db(c2)), float(db(c3))
        theta = 0.5 * (np.real(c3) - np.real(c2))
        theta_deg = float(np.degrees(np.arctan(theta)))
        diff = xt2 - xt3
        if max(xt2, xt3) < XT_FLOOR_DB:
            # the crosstalk is below the limit that a real cartridge reaches (an ideal/synthetic recording or ADC noise) - the difference of two numbers
            # at the noise level says nothing, the azimuth is not evaluated
            diff, theta_deg = 0.0, 0.0
        res.add(tl("Crosstalk L→R / R→L"), "%s / %s dB" % (num(xt2, 1), num(xt3, 1)), tl("pair file: ") + _short(partner.path))
        res.add(tl("Crosstalk difference (L→R − R→L)"), num(diff, 2, True) + " dB", tl("should be ≈ 0 dB"))
        res.add(tl("Estimate of the azimuth error"), num(abs(theta_deg), 2) + "° (%s)" % _lean_text(theta_deg, short=True),
                tl("from the phase of the crosstalk; the sign indicates the direction of the cartridge tilt"))
        res.key["azim_deg_abs"] = abs(theta_deg)
        res.key["azim_diff_db"] = abs(diff)
        res.key["azim_deg"] = theta_deg
        res.primary = ("azim_deg_abs", tl("Estimate of the azimuth error |θ|"), "°", True)
        # 0.9.11: crosstalk = azimuth (in-phase) component + the remainder (quadrature and common), which the azimuth does not change
        dx = xtalk.decompose(c2, c3)
        res.key.update(xtalk.keys(dx))
        res.add(tl("Crosstalk - azimuth (in-phase) component"), num(dx["az_db"], 1) + " dB",
                tl("from |θ|; only this part changes by rotating the cartridge"))
        res.add(tl("Crosstalk at ideal azimuth (L→R / R→L)"), "%s / %s dB" % (num(dx["floor_lr_db"], 1), num(dx["floor_rl_db"], 1)),
                tl("residual (quadrature and common component) - it will not improve with azimuth; quadrature components: %s / %s dB") % (num(dx["quad_lr_db"], 1), num(dx["quad_rl_db"], 1)))
        if abs(theta_deg) >= 0.15 or abs(dx["floor_lr_db"] - dx["floor_rl_db"]) >= 2.0:
            floor_diff = dx["floor_lr_db"] - dx["floor_rl_db"]
            res.notes.append(("info", tl("The crosstalk consists of an azimuth (in-phase) component (%s dB) and a residual that the azimuth will not change. With ideal "
                                         "azimuth the crosstalk would be ≈ %s / %s dB (L→R / R→L), i.e. up to %s dB better than now. The difference of the crosstalks in dB "
                                         "is NOT a target: in this pair it would be %s dB at ideal azimuth, because the residual (quadrature) component differs in the two "
                                         "directions - after improving the azimuth the difference in dB may even grow. Watch |θ| (target ≲ 0.5°) and the crosstalk in dB in "
                                         "both directions.") % (num(dx["az_db"], 1), num(dx["floor_lr_db"], 1), num(dx["floor_rl_db"], 1), num(dx["gain_db"], 1), num(floor_diff, 1, True))))
        lv_d = grade(abs(diff), AZ_DIFF_OK, AZ_DIFF_WARN)
        lv_t = grade(abs(theta_deg), AZ_DEG_OK, AZ_DEG_WARN)
        lv = max((lv_d, lv_t), key=("ok", "warn", "bad").index)
        if lv == "ok":
            res.find("ok", tl("The crosstalk difference between the channels %s dB, estimated azimuth error %s° - the azimuth is %s.") % (
                num(diff, 1, True), num(abs(theta_deg), 2), tl("very good") if abs(theta_deg) < AZ_HINT_DEG else tl("OK")))
        else:
            res.find(lv, tl("The crosstalk difference between the channels %s dB (estimated azimuth error %s°) - the azimuth %s.") % (
                num(diff, 1, True), num(abs(theta_deg), 2), tl("could be fine-tuned") if lv == "warn" else tl("needs fine-tuning")))
        if abs(theta_deg) >= AZ_HINT_DEG:
            res.actions.append(azimuth_advice(theta_deg, optional=(lv == "ok")))
            res.actions.append(tl("Check: a small mirror under the stylus - the reflection of the groove/stylus should be flush with the cartridge body when seen "
                                  "from the front. Electrically only the azimuth can be verified (this track), not “the arm parallel to the platter” - check that "
                                  "mechanically (spirit level/mirror) and after changing the arm position repeat both the VTA and the azimuth."))
    else:
        res.notes.append(("info", tl("To calculate the azimuth also load the second channel (%s). The crosstalk from a single track alone is not enough to decide in "
                                     "which direction to rotate the cartridge.") % (tl("Track 3 / Ortofon pair") if mode == "left" else tl("Track 2 / Ortofon pair"))))
        res.actions.append(tl("Also measure the opposite channel (the second track of the pair) and load it as a supplementary file - then the application will estimate the direction and size of the azimuth error."))


def antiphase_parts(aL, aR):
    """Decomposition of the remainder of the vertical (antiphase) signal. aL, aR are the complex amplitudes of the channels.

    ρ = −aR/aL (ideally 1). The remainder r = |L+R| / |L−R| = |1−ρ| / |1+ρ|; the “signal” is L−R (vertical motion of the stylus), the “remainder” L+R (ideally 0).
    Amplitude part: r_amp = |1−|ρ|| / (1+|ρ|) (imbalance only), phase part: r_ph = tg(Δφ/2) (deviation of the phase from 180° only).
    Returns dict(r, canc_db, r_amp, r_ph, bal_db, dphi_deg)."""
    rho = -aR / aL
    A = abs(rho)
    r = abs(1 - rho) / max(abs(1 + rho), 1e-12)
    dphi = float(wrap_deg(np.degrees(np.angle(rho))))
    r_amp = abs(1 - A) / (1 + A)
    r_ph = float(np.tan(np.radians(abs(dphi)) / 2.0))
    return dict(r=float(r), canc_db=float(db(max(r, 1e-12))), r_amp=float(r_amp), r_ph=r_ph, bal_db=float(db(abs(aL)) - db(abs(aR))), dphi_deg=dphi)


def _antiphase(res, m, aL, aR, lev):
    pt = antiphase_parts(aL, aR)
    bal, dph, canc = pt["bal_db"], pt["dphi_deg"], pt["canc_db"]
    res.add(tl("Channel balance (L − R) with a vertical signal"), num(bal, 3, True) + " dB",
            tl("compare with Track 1 (lateral): the difference of both values reveals the tilt of the cartridge (azimuth)"))
    res.add(tl("Deviation of the phase from 180°"), num(dph, 2, True) + "°", tl("ideally 0°"))
    res.add(tl("Residual L+R relative to the L−R signal"), tl("%s dB (residual = %s %% of the signal)") % (num(canc, 2), num(100 * pt["r"], 1)),
            tl("signal = L−R (vertical movement of the stylus, the channels subtract), residual = L+R (ideally 0); the lower, the better"))
    res.add(tl("Of that: imbalance only / phase only"), "%s / %s dB" % (num(db(max(pt["r_amp"], 1e-9)), 1), num(db(max(pt["r_ph"], 1e-9)), 1)),
            tl("which of the errors determines the residual (together they add up as the root of the sum of squares)"))
    res.key["cancel_db"] = canc
    res.key["balance_abs"] = abs(bal)
    res.key["balance_vert_db"] = bal
    res.key["phase_vert_deg"] = dph
    res.primary = ("cancel_db", tl("Residual L+R relative to L−R"), "dB", True)
    lvl = grade(-canc, CANCEL_OK, CANCEL_WARN, higher_is_worse=False)
    base = tl("The vertical signal is suppressed by %s dB when L+R is summed to mono (residual %s %% of the signal)") % (num(-canc, 1), num(100 * pt["r"], 1))
    if lvl == "ok":
        res.find("ok", base + tl(" - within the norm (indicatively ≥ %s dB; the residual arises from the channel imbalance %s dB and the phase %s°).") % (
            num(CANCEL_OK, 0), num(bal, 2, True), num(dph, 1, True)))
        return
    amp_part, ph_part = pt["r_amp"], pt["r_ph"]
    res.find(lvl, base + tl(" - the residual is larger than is usual (indicatively ≥ %s dB).") % num(CANCEL_OK, 0))
    if amp_part > ph_part * 1.5:
        res.actions.append(tl("Track 14: the residual is determined mainly by the channel imbalance (%s dB). If it is the same as in Track 1 (lateral), it is a "
                              "different sensitivity/gain of the channels - it is equalised by the balance of the preamp/ADC. If it differs from Track 1, it is "
                              "a tilt of the cartridge (azimuth) - see Track 2/3.") % num(bal, 2, True))
    elif ph_part > amp_part * 1.5:
        res.actions.append(tl("Track 14: the residual is determined mainly by a phase/time error (%s°): check the wiring and an equal load on the channels "
                              "(cable, load, preamp input) and compare with the phase of Track 1.") % num(dph, 1, True))
    else:
        res.actions.append(tl("Track 14: the residual comes from both the imbalance (%s dB) and the phase (%s°): first equalise the balance and check the "
                              "azimuth (Track 2/3), then repeat this track.") % (num(bal, 2, True), num(dph, 1, True)))


# ---- Lissajous: helper functions (since 0.9.0) ----
_LIS_IDEAL_TILT = {"mono": 45.0, "antiphase": 135.0, "left": 0.0, "right": 90.0}


def _lis_segment(m):
    xd, fsd, f_mean = m["xd"], m["fsd"], m["f_mean"]
    n = int(fsd * 5.0 / max(f_mean, 1.0))
    n = max(200, min(n, len(xd)))
    mid = len(xd) // 2
    return xd[mid:mid + n]


def _lis_stats(seg):
    """Tilt of the main axis of the figure [°, 0-180 from the X axis], ratio of the axes (minor/major) and level of R relative to L [dB]."""
    x = seg[:, 0] - seg[:, 0].mean()
    y = seg[:, 1] - seg[:, 1].mean()
    sxx, syy, sxy = float(np.mean(x * x)), float(np.mean(y * y)), float(np.mean(x * y))
    th = (0.5 * np.degrees(np.arctan2(2 * sxy, sxx - syy))) % 180.0
    tr, det = sxx + syy, sxx * syy - sxy * sxy
    disc = float(np.sqrt(max(tr * tr / 4.0 - det, 0.0)))
    l1, l2 = tr / 2.0 + disc, tr / 2.0 - disc
    return dict(tilt=float(th), ratio=float(np.sqrt(max(l2, 0.0) / max(l1, 1e-30))), bal=float(10 * np.log10((syy + 1e-30) / (sxx + 1e-30))))


def _lis_ideal(mode, n=400, cycles=5.0):
    """The ideal figure for the given track mode: mono L=R (line /), antiphase L=−R (line \\), L only (horizontal), R only (vertical)."""
    s = np.sin(2 * np.pi * cycles * np.linspace(0, 1, n))
    if mode == "antiphase":
        return s, -s
    if mode == "left":
        return s, 0 * s
    if mode == "right":
        return 0 * s, s
    return s, s


def _lis_axes(ax, seg, lim):
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_aspect("equal")
    ax.axhline(0, color="#bbbbbb", lw=0.4)
    ax.axvline(0, color="#bbbbbb", lw=0.4)
    style_ax(ax, tl("L [relative]"), tl("R [relative]"))


def _lis_explain(mode, st):
    what = {"mono": tl("This track is mono (the same signal in both channels): an ideal cartridge draws a straight line at 45° (/) - equal level and zero phase difference."),
            "antiphase": tl("This track is out of phase (L = −R, vertical signal): an ideal cartridge draws a straight line at 135° (\\)."),
            "left": tl("This track is in the left channel only: an ideal cartridge draws a horizontal line (the right channel is silent); everything that deviates from it (tilt, thickness) is crosstalk into the right channel."),
            "right": tl("This track is in the right channel only: an ideal cartridge draws a vertical line (the left channel is silent); everything that deviates from it (tilt, thickness) is crosstalk into the left channel.")}[mode]
    ideal = _LIS_IDEAL_TILT[mode]
    d = (st["tilt"] - ideal + 90.0) % 180.0 - 90.0
    return (tl("What it is: the Lissajous figure is a view like on an oscilloscope in X-Y mode - at every moment the point on the horizontal axis "
               "is the value of the left channel (L) and on the vertical axis the value of the right (R). A pure tone in both channels draws a "
               "line or an ellipse. ") + what +
            tl(" How to read the deviations: the tilt of the line from the ideal = different level of the channels (imbalance, azimuth, different "
               "gain); the line widening into an ellipse = a phase or time difference between the channels (wiring, load, cable capacitance) or "
               "crosstalk; a thick, blurred line = noise, distortion or speed variation. Measured in this section: tilt of the main axis %s° "
               "(ideal %s°, difference %s°), axis ratio %s (ideal 0), level of R relative to L %s dB.") % (
                num(st["tilt"], 1), num(ideal, 0), num(d, 1, True), num(st["ratio"], 3), num(st["bal"], 2, True)))


def _plots(res, m, f_nom):
    xd, fsd, mode = m["xd"], m["fsd"], m["mode"]
    f_mean = m["f_mean"]

    # 1) spectrum
    def draw_spec(ax):
        nperseg = int(min(len(xd), 1 << 15))
        f, P = signal.welch(xd, fsd, window="blackmanharris", nperseg=nperseg, noverlap=nperseg // 2, scaling="spectrum", axis=0)
        for c, col in ((0, COL_L), (1, COL_R)):
            ax.plot(f[1:], 10 * np.log10(np.maximum(P[1:, c], 1e-20)), color=col, lw=0.7, label=CH[c])
        for h in range(1, 9):
            if h * f_mean < fsd / 2:
                ax.axvline(h * f_mean, color="#333333", lw=0.8, ls=(0, (2, 2)), alpha=0.7, label=tl("tone and harmonics") if h == 1 else None)
        logfreq_axis(ax, 20, min(24000, fsd / 2))
        ax.set_ylim(-150, 0)
        style_ax(ax, tl("Frequency [Hz]"), tl("Level [dBFS RMS]"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Spectrum of the analysed section (solid lines: L and R; vertical dashed: the tone and its harmonics)"), draw_spec))

    # 2) frequency variation over time
    def draw_dev(ax):
        fi = m["f_inst"]
        blk = max(1, int(fsd * 0.02))
        n = len(fi) // blk
        if n < 3:
            return
        fb = fi[:n * blk].reshape(n, blk).mean(axis=1)
        t = (np.arange(n) + 0.5) * blk / fsd
        ax.plot(t, (fb / f_mean - 1.0) * 100.0, color=COL_K, lw=0.7)
        style_ax(ax, tl("Time in the analysed section [s]"), tl("Frequency deviation [%]"))
        ax.axhline(0, color="#999999", lw=0.5)
        ax.set_ylim(-0.6, 0.6)
    res.plots.append(PlotSpec(tl("Instantaneous deviation of the tone frequency (rotation speed over time)"), draw_dev))

    # 3) Lissajous (since 0.9.0 with an explanation and an ideal diagram next to it)
    seg = _lis_segment(m)
    st = _lis_stats(seg)

    def draw_lis(ax):
        # both axes are normalised by the same value (the L:R ratio is preserved), so that the graph can be compared directly with the ideal on the right
        k = float(np.max(np.abs(seg))) + 1e-12
        _lis_axes(ax, None, 1.15)
        ax.plot(seg[:, 0] / k, seg[:, 1] / k, color=COL_K, lw=0.5)

    def draw_ideal(ax):
        ax.plot(*_lis_ideal(mode), color="#2a9d57", lw=1.2)
        _lis_axes(ax, None, 1.15)
        th0 = _LIS_IDEAL_TILT[mode]
        ax.text(0.03, 0.97, tl("ideal: tilt %s°, axis ratio 0") % num(th0, 0), transform=ax.transAxes, fontsize=7, va="top", color="#2a9d57")

    res.plots.append(PlotSpec(tl("Lissajous L-R (X = left, Y = right channel) - MEASURED"), draw_lis, height=1.95,
                              ideal=draw_ideal, ideal_title=tl("Lissajous from IDEAL data (the same track, an ideal cartridge)"),
                              explain=_lis_explain(mode, st)))
