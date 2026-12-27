"""Square signal (Ortofon track 15): channel agreement, time shift, rise, overshoot, ringing."""
from ..i18n import tl
import numpy as np
from scipy import signal
from ..model import PlotSpec
from ..dsp import active_segment, db
from .common import (new_result, require_stereo, check_audio, num, grade, style_ax,
                     COL_L, COL_R, COL_S, COL_K, AnalysisError)

UP = 4   # oversampling factor for sub-sample edges

# Thresholds of the warning about the difference between the channels (since 0.9.2: ⚠ only for a large and statistically significant difference; a smaller difference is just information)
CORR_OK = 0.99        # agreement of the L/R shape: above this value everything is fine
CORR_WARN = 0.97      # below this value the shapes clearly differ (⚠)
SHIFT_OK_US = 5.0     # a shift of R relative to L up to this value is fine
SHIFT_WARN_US = 10.0  # above this value (and if significant) ⚠: of the order of the threshold from which an inter-channel shift is audible (≈ 10 µs)
SHIFT_SIGMA = 3.0     # the shift is “significant” if it is larger than 3 standard errors of the mean (spread of the edges / √number of edges)

NOTE_NOT_AZIMUTH = (tl("This test is not used to assess azimuth or tonearm geometry. The square wave is cut laterally (equally in both channels): an "
                       "azimuth error only changes the L/R amplitude ratio (≈ 0.3 dB per 1°), the shape of the edges and the time offset stay, and the "
                       "tonearm geometry (tangential error, rotation of the cartridge) acts on both channels equally and shifts them against each other "
                       "by at most a few µs. Look for a difference in the shape or offset of L/R therefore in the electronics (load, cable capacitance, "
                       "ADC/preamp inputs) or in the cartridge itself; azimuth is set using the tracks with crosstalk."))


def _edges(y, lo_v, hi_v, min_gap):
    """Rising edges with a Schmitt trigger (hysteresis 30 %/70 % of the height): ringing or a reflection after the falling edge (which may
    cross the 50 % level) does not cause a false edge. Returns the sub-sample position of the first crossing of 50 % at every rise."""
    amp = hi_v - lo_v
    th_lo, mid, th_hi = lo_v + 0.3 * amp, lo_v + 0.5 * amp, lo_v + 0.7 * amp
    ev = np.flatnonzero((y >= th_hi) | (y < th_lo))
    if ev.size < 2:
        return np.array([])
    st = y[ev] >= th_hi
    flips = np.flatnonzero(st[1:] & ~st[:-1]) + 1
    out = []
    last = -1e18
    for f in flips:
        j0, k = int(ev[f - 1]), int(ev[f])       # last sample below th_lo, first one above th_hi
        i = j0 + int(np.flatnonzero(y[j0:k + 1] >= mid)[0])
        if i <= 0 or i - 1 < j0:
            continue
        pos = (i - 1) + (mid - y[i - 1]) / (y[i] - y[i - 1])
        if pos - last < min_gap:
            continue
        out.append(pos)
        last = pos
    return np.array(out)


def _find_period(x, fs, T0):
    """Period of a periodic signal from the normalised autocorrelation; None if the signal is not periodic."""
    n = len(x)
    if n < int(8 * T0 * fs) or n < 64:
        return None
    nfft = 1 << int(np.ceil(np.log2(2 * n)))
    X = np.fft.rfft(x - np.mean(x), nfft)
    ac = np.fft.irfft(np.abs(X) ** 2, nfft)[:n]
    if ac[0] <= 0:
        return None
    ac = ac * (n / (n - np.arange(n)))        # compensation of the triangular bias
    ac /= ac[0]

    def pick(lo_s, hi_s, thr):
        lo, hi = max(2, int(lo_s * fs)), min(n // 3, int(hi_s * fs))
        if hi - lo < 4:
            return None
        pk, _ = signal.find_peaks(ac[lo:hi], height=thr)
        if not len(pk):
            return None
        pk = pk + lo
        best = float(np.max(ac[pk]))
        k = int(pk[np.argmax(ac[pk] >= 0.85 * best)])       # the first of the distinct peaks
        a_, b_, c_ = ac[k - 1], ac[k], ac[k + 1]
        den = a_ - 2 * b_ + c_
        sh = float(np.clip(0.5 * (a_ - c_) / den, -0.5, 0.5)) if den < -1e-12 else 0.0
        return (k + sh) / fs

    T = pick(0.85 * T0, 1.15 * T0, 0.3)
    if T is None:
        T = pick(max(0.2e-3, 2.5 / fs), 0.04, 0.3)
    return T


def analyze(audio, track, setup, partner=None):
    require_stereo(audio)
    fs = audio.fs
    res = new_result(track, audio)
    i0, i1 = active_segment(audio.x[:, :2], fs, drop_db=12.0, margin_s=0.3, min_s=1.0)
    if (i1 - i0) / fs < 1.0:
        raise AnalysisError(tl("The section with signal is shorter than 1 s."))
    res.window = (i0 / fs, i1 / fs)
    check_audio(res, audio, i0, i1, dc_note=False)
    if fs < 88200:
        res.notes.append(("warn", tl("The sample rate of %d Hz is low for measuring the rise and ringing (cartridge ringing is usually 10-30 kHz). We recommend 96 kHz "
                                     "or more.") % fs))
    seg = audio.x[i0:i1, :2].astype(np.float64)
    if len(seg) > int(6.0 * fs) + int(0.25 * fs):
        res.edit("skip", tl("only the first 6 s"), tl("Only the first 6 s of the analysed section were used (the periods are averaged from them); the rest was not evaluated."),
                 spans=[(res.window[0] + 6.0, res.window[1])])
    seg = seg[:min(len(seg), int(6.0 * fs))]
    seg -= np.mean(seg, axis=0)
    # opposite polarity of the channels (one channel in antiphase): the sum L+R would cancel and the period would not be found - R is inverted before the evaluation
    c0 = float(np.dot(seg[:, 0], seg[:, 1]) / max(np.linalg.norm(seg[:, 0]) * np.linalg.norm(seg[:, 1]), 1e-30))
    inverted = c0 < -0.5
    if inverted:
        seg[:, 1] = -seg[:, 1]
        res.edit("flip", tl("R inverted"), tl("The right channel had the opposite polarity to the left (correlation %s); it was therefore inverted for measuring the offset and the shape of the edges. Check the wiring.") % num(c0, 2))
    # period from the autocorrelation (robustly: first the neighbourhood of the nominal period, then the whole range)
    mix = seg[:, 0] + seg[:, 1]
    T0 = track.params["period_ms"] / 1000.0 / setup.speed_factor
    T = _find_period(mix, fs, T0)
    if T is None:
        raise AnalysisError(tl("The signal does not look like a periodic square wave (no repeating period was found). Check that the WAV contains Ortofon Track "
                               "15 (2.7 ms square wave) and that the recording level is sufficient."))
    res.add(tl("Signal period"), num(T * 1000, 4) + " ms", tl("frequency %s Hz; nominal %s ms") % (num(1 / T, 1), num(T0 * 1000, 2)))
    if abs(T / T0 - 1) > 0.06:
        res.find("bad", tl("The signal period (%s ms) differs markedly from the expected %s ms - check that it is the correct track and that the correct "
                           "rotation speed is set.") % (num(T * 1000, 2), num(T0 * 1000, 2)))
    if T * fs < 16:
        raise AnalysisError(tl("The signal period (%s ms) is too short at this sample rate to be evaluated.") % num(T * 1000, 3))

    # oversampling and edges
    ys = signal.resample_poly(seg, UP, 1, axis=0)
    res.edit("resample", tl("oversampling ×%d") % UP, tl("Before the edges were measured the signal was oversampled ×%d (to %s kHz) so that the offset between the channels can be determined with a resolution better than one sample.") % (
        UP, num(fs * UP / 1000.0, 0)))
    fsu = fs * UP
    cyc = {}
    edges = {}
    for c, nm in ((0, "L"), (1, "R")):
        y = ys[:, c]
        m = y > np.mean(y)
        hi_v, lo_v = float(np.median(y[m])), float(np.median(y[~m]))
        e = _edges(y, lo_v, hi_v, 0.6 * T * fsu)
        e = e[(e > 0.2 * T * fsu) & (e < len(y) - 1.2 * T * fsu)]
        if len(e) < 20:
            raise AnalysisError(tl("Not enough square-wave edges were found in the signal (channel %s). Check the track.") % nm)
        edges[nm] = e
        pre = int(0.15 * T * fsu)
        L = int(T * fsu)
        base = np.round(e).astype(int)
        grid = np.arange(-pre, L - pre)
        acc = np.zeros(L)
        cnt = 0
        for ei, bi in zip(e, base):
            # linear interpolation of a shift by a fraction of a sample
            fr = ei - bi
            if bi - pre < 0:
                continue
            seg_ = y[bi - pre:bi - pre + L + 1]
            if len(seg_) < L + 1:
                continue
            acc += seg_[:L] * (1 - fr) + seg_[1:L + 1] * fr
            cnt += 1
        if cnt < 10:
            raise AnalysisError(tl("Not enough square-wave periods could be assembled (channel %s). Check the track.") % nm)
        cyc[nm] = acc / cnt
    tau = np.arange(-int(0.15 * T * fsu), int(T * fsu) - int(0.15 * T * fsu)) / fsu * 1e6   # µs
    res.edit("smooth", tl("mean of the periods"), tl("The square-wave shape was obtained by averaging all found periods (%d L / %d R), so individual crackles of the record cancel out, but the regular ringing remains.") % (
        len(edges["L"]), len(edges["R"])))

    info = {}
    for nm in ("L", "R"):
        cy = cyc[nm]
        m = cy > np.mean(cy)
        hi_v, lo_v = float(np.median(cy[m])), float(np.median(cy[~m]))
        mid = 0.5 * (hi_v + lo_v)
        amp = hi_v - lo_v
        i_e = int(0.15 * T * fsu)
        # wide neighbourhood of the edge
        up = np.flatnonzero((cy[:-1] < mid) & (cy[1:] >= mid))
        up = up[np.argmin(np.abs(up - i_e))] if up.size else i_e
        # falling edge: only after reaching the upper state (70 %), so that ringing right after the rise does not cause a false fall
        up = int(up)
        reach = np.flatnonzero(cy[up:] >= lo_v + 0.7 * amp)
        k0 = up + int(reach[0]) if reach.size else up
        dn = np.flatnonzero((cy[k0:-1] >= mid) & (cy[k0 + 1:] < mid))
        dn = k0 + int(dn[0]) if dn.size else int(up + 0.3 * T * fsu)
        hi_dur = (dn - up) / fsu
        # rise 10-90 %
        l10, l90 = lo_v + 0.1 * amp, lo_v + 0.9 * amp
        j = up
        while j > 0 and cy[j] > l10:
            j -= 1
        j2 = up
        while j2 < len(cy) - 1 and cy[j2] < l90:
            j2 += 1
        rise_us = (j2 - j) / fsu * 1e6
        # overshoot and ringing after the rise
        w0 = j2
        w1 = min(int(up + min(0.6 * hi_dur, 0.5e-3) * fsu), dn - 2)
        ring_f, ring_q, over = None, None, 0.0
        if w1 - w0 > 8:
            part = cy[w0:w1] - hi_v
            over = float(max(np.max(part), 0.0) / amp * 100.0)
            pk, _ = signal.find_peaks(np.abs(part), prominence=0.015 * amp)
            if len(pk) >= 3:
                tt = pk / fsu
                ring_f = float(1.0 / (2.0 * np.mean(np.diff(tt))))
                av = np.abs(part[pk])
                r = float(np.exp(np.mean(np.diff(np.log(np.maximum(av, 1e-12))))))
                if 0 < r < 0.98:
                    ring_q = float(np.pi / (-2.0 * np.log(r)))
        # slope of the plateau
        a1, a2 = int(up + 0.55 * (dn - up)), int(up + 0.9 * (dn - up))
        tilt = float((np.mean(cy[a2 - 3:a2 + 3]) - np.mean(cy[a1 - 3:a1 + 3])) / amp * 100.0) if a2 > a1 + 10 else 0.0
        info[nm] = dict(amp=amp, rise=rise_us, over=over, ring_f=ring_f, ring_q=ring_q, hi_dur=hi_dur, tilt=tilt, up=up,
                        pol=tl("positive") if hi_dur < 0.5 * T else tl("negative"))
    # comparison of the channels
    cl, cr = cyc["L"], cyc["R"]
    corr = float(np.corrcoef(cl, cr)[0, 1])
    amp_ratio = float(db(info["L"]["amp"] / info["R"]["amp"]))
    dl = []
    for e in edges["L"]:
        j = np.argmin(np.abs(edges["R"] - e))
        if abs(edges["R"][j] - e) < 0.25 * T * fsu:
            dl.append((edges["R"][j] - e) / fsu * 1e6)
    if dl:
        dl = np.array(dl)
        dl = dl[np.abs(dl - np.median(dl)) < 0.1 * T * 1e6]      # rejection of outliers
    delay = float(np.mean(dl)) if len(dl) else float("nan")
    jitter = float(np.std(dl)) if len(dl) else float("nan")
    n_dl = int(len(dl))
    # statistical significance of the shift: larger than SHIFT_SIGMA standard errors of the mean and than the resolution (one oversampled sample)
    se_delay = jitter / np.sqrt(n_dl) if n_dl >= 2 else float("nan")
    shift_sig = bool(n_dl >= 10 and np.isfinite(delay) and abs(delay) > max(SHIFT_SIGMA * se_delay, 1e6 / fsu))

    for nm in ("L", "R"):
        i = info[nm]
        res.add(tl("Square wave %s: amplitude (peak to peak)") % nm, num(float(db(i["amp"])), 2) + tl(" dBFS"), tl("pulse polarity: %s, duration of the high part %s ms") % (i["pol"], num(i["hi_dur"] * 1000, 3)))
        res.add(tl("Square wave %s: rise time 10-90 %%") % nm, num(i["rise"], 1) + " µs", tl("resolution ~%s µs") % num(1e6 / fsu, 1))
        res.add(tl("Square wave %s: overshoot") % nm, num(i["over"], 1) + " %")
        res.add(tl("Square wave %s: ringing") % nm,
                tl("%s kHz%s") % (num(i["ring_f"] / 1000, 1), (", Q ≈ %s" % num(i["ring_q"], 1)) if i["ring_q"] else "") if i["ring_f"] else tl("not detected", "n."),
                tl("frequency and damping of the ringing after the edge"))
        res.add(tl("Square wave %s: plateau slope") % nm, num(i["tilt"], 1, True) + " %", tl("reflects the low-frequency response (RIAA/high-pass)"))
    res.add(tl("Agreement of the L and R shape (correlation of the mean periods)"), num(corr, 4))
    res.add(tl("L/R amplitude ratio"), num(amp_ratio, 2, True) + " dB")
    res.add(tl("Time offset of R relative to L"), num(delay, 1, True) + " µs", tl("spread %s µs, %d edges%s") % (num(jitter, 1), n_dl, "" if shift_sig else tl("; within the measurement noise")))
    res.key.update(sq_corr=corr, sq_delay_us=delay, sq_over_L=info["L"]["over"], sq_over_R=info["R"]["over"], sq_rise_L=info["L"]["rise"], sq_rise_R=info["R"]["rise"])
    res.primary = ("sq_corr", tl("Agreement of the L and R shape"), "", False)

    if inverted or corr < 0:
        res.find("bad", tl("The square waves L and R have opposite polarity (correlation of L and R %s) - one channel is wired out of phase (the phase check is also in the Track with the phase test)%s.") %
                 (num(c0 if inverted else corr, 2), tl("; the other values are evaluated with the R channel inverted") if inverted else ""))
    else:
        d_txt = (tl(", offset %s µs") % num(delay, 1, True)) if np.isfinite(delay) else ""
        big_shape = corr < CORR_WARN
        big_shift = shift_sig and abs(delay) > SHIFT_WARN_US
        small_shape = CORR_WARN <= corr < CORR_OK
        small_shift = shift_sig and SHIFT_OK_US < abs(delay) <= SHIFT_WARN_US
        if big_shape or big_shift:
            parts = []
            if big_shape:
                parts.append(tl("the shape differs (correlation %s)") % num(corr, 3))
            if big_shift:
                parts.append(tl("time offset %s µs") % num(delay, 1, True))
            res.find("warn", tl("The channels differ: %s. Possible causes: different electrical load/capacitance of the channels, different cartridge coils or "
                                "different ADC/preamp inputs (azimuth and tonearm geometry do not affect this test).") % ", ".join(parts))
        elif small_shape or small_shift:
            parts = []
            if small_shape:
                parts.append(tl("the shape differs slightly (correlation %s)") % num(corr, 3))
            if small_shift:
                parts.append(tl("offset %s µs") % num(delay, 1, True))
            res.find("info", tl("A small difference between the channels: %s. With real cartridges and cables this is common (slightly different coils, "
                                "capacitance, load) and needs no action. The ⚠ warning appears only at a correlation below %s or at a significant offset above %s "
                                "µs.") %
                     (", ".join(parts), num(CORR_WARN, 2), num(SHIFT_WARN_US, 0)))
        else:
            res.find("ok", tl("The square waves L and R are almost identical and lie exactly on top of each other (correlation %s%s) - the wiring is correct.") % (num(corr, 3), d_txt))
    if abs(amp_ratio) > 1.0:
        res.find("warn", tl("The L and R amplitudes differ by %s dB - channel imbalance.") % num(amp_ratio, 1, True))
    ov = max(info["L"]["over"], info["R"]["over"])
    rf = [i["ring_f"] for i in info.values() if i["ring_f"]]
    if ov > 25.0:
        res.find("warn", tl("Marked overshoot (%s %%) and ringing%s: the HF resonant circuit of the cartridge and load is poorly damped.") %
                 (num(ov, 0), (tl(" around %s kHz") % num(np.mean(rf) / 1000, 1)) if rf else ""))
        mm = setup.cart_type in ("MM", "MI")
        res.actions.append(tl("Ringing/overshoot: ") + (
            tl("with MM/MI reduce the load resistance (more damping) or the capacitance (resonance higher); ringing around 15-25 kHz is usually normal.")
            if mm else tl("with MC try a lower load resistance; check the cable/connections and the properties of the cartridge (cantilever resonance).")))
    elif ov > 8.0:
        res.find("info", tl("Slight overshoot (%s %%)%s - normal for a cartridge with an HF resonance.") % (num(ov, 0), (tl(", ringing ~%s kHz") % num(np.mean(rf) / 1000, 1)) if rf else ""))
    else:
        res.find("ok", tl("The edges are clean, the overshoot is small (%s %%).") % num(ov, 1))
    res.notes.append(("info", tl("The square-wave shape after RIAA correction is not always ideal (plateau slope, rounding) - judge mainly the agreement of L and R "
                                 "and the behaviour of the edges. The absolute polarity (positive/negative pulse) cannot be judged because the cutting polarity of "
                                 "the LP is not stated in the manual.")))
    res.notes.append(("info", NOTE_NOT_AZIMUTH))

    # charts
    def draw_cycle(ax):
        ax.plot(tau / 1000.0, cl, color=COL_L, lw=1.0, label="L")
        ax.plot(tau / 1000.0, cr, color=COL_R, lw=1.0, ls="--", label="R")
        style_ax(ax, tl("Time from the edge [ms]"), tl("Amplitude [FS]"))
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("Mean period (synchronously averaged over all cycles) - L and R"), draw_cycle, height=1.3))

    def draw_zoom(ax):
        m = (tau > -100) & (tau < 300)
        ax.plot(tau[m], cl[m], color=COL_L, lw=1.0, marker=".", ms=2, label="L")
        ax.plot(tau[m], cr[m], color=COL_R, lw=1.0, marker=".", ms=2, ls="--", label="R")
        style_ax(ax, tl("Time from the edge [µs]"), tl("Amplitude [FS]"))
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("Detail of the leading edge and ringing"), draw_zoom, height=1.3))

    def draw_raw(ax):
        n = int(3.5 * T * fs)
        s0 = int(len(seg) // 2)
        tt = np.arange(n) / fs * 1000.0
        ax.plot(tt, seg[s0:s0 + n, 0], color=COL_L, lw=0.7, label="L")
        ax.plot(tt, seg[s0:s0 + n, 1], color=COL_R, lw=0.7, ls="--", label="R")
        style_ax(ax, tl("Time [ms]"), tl("Amplitude [FS]"))
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("Raw signal (view like on an oscilloscope)"), draw_raw))
    res.spec_fmax = min(40000.0, fs / 2.0)
    return res
