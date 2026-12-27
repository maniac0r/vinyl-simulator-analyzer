"""Frame analyses of the 315 Hz tone: anti-skating (rise of the amplitude) and the ability to track the groove (tracking)."""
from ..i18n import tl
import numpy as np
from scipy import signal
from ..model import PlotSpec
from ..dsp import active_segment, decimate_to, peak_freq, bandpass, frame_tone_track, db
from .. import defects
from .common import (new_result, require_stereo, check_audio, num, grade, style_ax,
                     COL_L, COL_R, COL_S, COL_K, AnalysisError)

THR_ABS = 3.0       # % - absolute threshold of the onset of distortion (anti-skating)
THR_REL = 3.0       # × - multiple of the base THD+N level
THR_TRACK_ABS = 5.0  # % - distortion threshold in the tracking track (THD+N per frame)
THR_TRACK_MAX = 10.0  # % - upper limit of the threshold (a channel with a permanently higher THD+N is marked as failing)
EDGE_FRAMES = 2     # number of frames left out at the start/end of the tone (frame 100 ms, step 50 ms: a frame that covers the tone only partly has a meaningless THD+N)


def _prep(audio, f_nom, drop_db, margin, min_s):
    fs = audio.fs
    i0, i1 = active_segment(audio.x[:, :2], fs, drop_db=drop_db, margin_s=margin, min_s=min_s)
    if (i1 - i0) / fs < 4.0:
        raise AnalysisError(tl("The section with signal is shorter than 4 s - the WAV does not look like the selected track."))
    xd, fsd = decimate_to(audio.x[i0:i1, :2], fs, 12000.0)
    f0 = peak_freq(xd[:, 0] + xd[:, 1], fsd, f_nom * 0.9, f_nom * 1.1)
    xb = bandpass(xd, fsd, 60.0, 5000.0)      # without the subsonic rumble; the harmonics and the groove noise remain
    fr = frame_tone_track(xb, fsd, f0, win_s=0.1, hop_s=0.05)
    fr["xd"], fr["fsd"] = xd, fsd
    return i0, i1, f0, fr


def _lp_defects(res, audio, fr, f0, i0, i1, setup, bad_flags=None):
    """Eccentricity, warp and periodicity of the failures (informative only)."""
    try:
        if (i1 - i0) / audio.fs < 7.0:
            return
        xd, fsd = fr["xd"], fr["fsd"]
        s = xd[:, 0] + xd[:, 1]
        dev, fo, _ = defects.fm_deviation(s, fsd, f0)
        f_rot = setup.rpm / 60.0
        ecc = defects.eccentricity(dev, fo, f_rot)
        defects.add_eccentricity(res, ecc, setup)
        if ecc is not None:
            f_rot = ecc["f_rot"]
        defects.add_warp(res, defects.warp(audio.x[i0:i1, :2], audio.fs, f_rot))
        if bad_flags is not None:
            defects.add_periodic_failures(res, bad_flags, float(fr["t"][1] - fr["t"][0]), f_rot)
    except Exception as e:
        res.notes.append(("info", tl("LP fault detection (eccentricity/warp) did not succeed for this recording: %s") % e))


def _register_edits(res, smooth=False):
    res.edit("band", tl("60-5000 Hz band"), tl("Before the frame analysis (100 ms frames) the signal was filtered to the 60-5000 Hz band: without subsonic rumble; harmonics and "
                                                "groove noise remain, so THD+N includes them as well."), band=(60.0, 5000.0))
    if smooth:
        res.edit("smooth", tl("median of 3-5 frames"), tl("The level curves (5 frames) and THD+N (3 frames) were smoothed with a median so that a single crackle of the record does not cause a false onset of distortion."))


def _med3(v):
    return signal.medfilt(v, 3)


def _onset(t_idx_ok, thdn_pct, lev_db, thr_abs=THR_ABS, thr_rel=THR_REL, run=3):
    """The first frame where the THD+N exceeds the threshold `run` frames in a row. Returns (index|None, threshold, base)."""
    s = _med3(thdn_pct)
    base = float(np.percentile(s[t_idx_ok], 20)) if np.any(t_idx_ok) else float(np.percentile(s, 20))
    thr = max(thr_abs, thr_rel * base)
    over = (s > thr) & t_idx_ok
    for i in range(len(over) - run + 1):
        if over[i:i + run].all():
            return i, thr, base
    return None, thr, base


# =================================================================== ANTI-SKATING
def analyze_antiskate(audio, track, setup, partner=None):
    require_stereo(audio)
    res = new_result(track, audio)
    f_nom = track.params["f0"] * setup.speed_factor
    i0, i1, f0, fr = _prep(audio, f_nom, drop_db=55.0, margin=0.3, min_s=4.0)
    res.window = (i0 / audio.fs, i1 / audio.fs)
    check_audio(res, audio, i0, i1)
    _register_edits(res, smooth=True)
    t = fr["t"]
    amp = fr["amp"]
    thdn = fr["thdn"] * 100.0
    lev = db(0.5 * (amp[:, 0] + amp[:, 1]) / np.sqrt(2.0))
    lev_s = signal.medfilt(lev, 5)
    lmax = float(np.percentile(lev_s, 98))
    lrel = lev_s - lmax
    if (lmax - np.percentile(lev_s, 2)) < 10:
        res.notes.append(("warn", tl("The signal level in the recording rises by less than 10 dB - the track does not look like an amplitude ramp up to +12 dB. Check "
                                     "that it is the correct track.")))
    valid = lrel > -35.0       # the upper 35 dB of the ramp (below that noise dominates)
    # the section where the signal really is: without the run-out after the end of the track (the level drops by tens of dB, the THD+N would jump to 100 %) and without the first 0.5 s (onset).
    # A frame (100 ms, step 50 ms) that covers the tone only partly has a huge THD+N (the remainder after subtracting the tone is there even where the tone is missing), but its level is only 1-15 dB
    # lower - therefore the edges are determined from the RAW level (not the median-smoothed one) and 2 frames are left out from every edge that forms the real start/end of the tone.
    lrel_raw = lev - lmax
    core = lrel_raw > -30.0
    idx_c = np.flatnonzero(core)
    if idx_c.size:
        runs_c = np.split(idx_c, np.flatnonzero(np.diff(idx_c) > 3) + 1)
        best_c = max(runs_c, key=len)
        c0, c1 = int(best_c[0]), int(best_c[-1]) + 1
        if c0 > 0:
            c0 += EDGE_FRAMES                      # the edge is the real start of the tone (before it there is silence/groove noise)
        if c1 < len(t):
            c1 -= EDGE_FRAMES                      # the edge is the real end of the tone
        c0 = max(c0, int(np.searchsorted(t, 0.5)))
        if c1 - c0 < 10:                            # the section is too short: better not to trim anything than to leave an empty graph
            c0, c1 = int(best_c[0]), int(best_c[-1]) + 1
    else:
        c0, c1 = 0, len(t)
    show = np.zeros(len(t), bool)
    show[c0:c1] = True
    valid &= show
    _w0, _w1 = res.window
    _sp = [(a_, b_) for a_, b_ in ((_w0, _w0 + float(t[c0])), (_w0 + float(t[min(c1, len(t)) - 1]), _w1)) if b_ - a_ >= 0.3]
    if _sp:
        res.edit("skip", tl("ramp edges omitted"), tl("The search for the distortion onset and the graphs ignore the run-in (first 0.5 s), the run-out after the end of the track where "
                                                          "the level dropped by more than 30 dB below the maximum, and 2 frames (0.1 s) at the real start and end of the tone: a frame that "
                                                          "covers the tone only partly has a meaningless THD+N (hundreds of %), although its level is only a few dB lower."), spans=_sp)
    onset = {}
    for c, nm in ((0, "L"), (1, "R")):
        idx, thr, base = _onset(valid, thdn[:, c], lev_s)
        onset[nm] = dict(idx=idx, thr=thr, base=base,
                         rel=None if idx is None else float(lrel[idx]),
                         dbfs=None if idx is None else float(lev_s[idx]))
        top = thdn[lrel > -3.0, c]
        onset[nm]["top"] = float(np.median(top)) if top.size else float("nan")
    res.add(tl("Tone frequency"), num(f0, 1) + " Hz", tl("nominal %s Hz") % num(f_nom, 1))
    res.add(tl("Signal level range"), tl("%s … %s dBFS (RMS)") % (num(float(np.percentile(lev_s, 2)), 1), num(lmax, 1)))
    for nm, side in (("L", tl("left channel = inner groove wall")), ("R", tl("right channel = outer groove wall"))):
        o = onset[nm]
        res.add(tl("Distortion onset - %s") % nm,
                tl("did not occur (clean up to the maximum)") if o["rel"] is None else tl("%s dB below the maximum (%s dBFS)") % (num(o["rel"], 1), num(o["dbfs"], 1)),
                tl("THD+N threshold %s %% ; %s") % (num(o["thr"], 1), side))
        res.add(tl("THD+N at the highest level - %s") % nm, num(o["top"], 2) + " %")
    # --- evaluation
    big = 99.0
    rl = onset["L"]["rel"] if onset["L"]["rel"] is not None else big
    rr = onset["R"]["rel"] if onset["R"]["rel"] is not None else big
    diff = (min(rl, 60.0) - min(rr, 60.0)) if (onset["L"]["rel"] is not None or onset["R"]["rel"] is not None) else 0.0
    # diff > 0: the left one starts later (higher level) -> the right one earlier
    res.key["onset_diff_abs"] = abs(diff)
    res.key["thdn_top_L"] = onset["L"]["top"]
    res.key["thdn_top_R"] = onset["R"]["top"]
    res.primary = ("onset_diff_abs", tl("Difference of the distortion onset L vs R"), "dB", True)
    if onset["L"]["rel"] is None and onset["R"]["rel"] is None:
        res.find("ok", tl("The signal stays clean in both channels up to the highest level - anti-skating is fine (or the load was not enough to test it)."))
    else:
        if abs(diff) <= 1.5:
            res.find("ok", tl("Distortion starts in both channels at the same level (difference %s dB) - anti-skating is balanced.") % num(abs(diff), 1))
            if min(rl, rr) > -3 or min(rl, rr) == big:
                pass
            if min(rl, rr) < -12:
                res.find("warn", tl("Both channels distort already %s dB below the maximum. With balanced channels this points to insufficient tracking force (VTF) or "
                                    "a worn/dirty stylus, possibly a wrong VTA.") % num(abs(min(rl, rr)), 0))
                res.actions.append(tl("Both channels distort early: try slightly increasing the tracking force (within the range recommended by the manufacturer%s), "
                                      "check the stylus (cleanliness, wear) and the VTA (Track 9).") %
                                   (" - %s g" % num(setup.vtf_rec_g, 1) if setup.vtf_rec_g > 0 else ""))
        elif diff > 1.5 or (onset["L"]["rel"] is None and onset["R"]["rel"] is not None):
            res.find("bad" if abs(diff) > 4 else "warn",
                     tl("The right channel (outer wall) distorts earlier than the left (by %s dB): the stylus loses contact with the outer groove wall - "
                        "anti-skating is probably too WEAK.") % num(abs(diff), 1))
            res.actions.append(tl("INCREASE anti-skating (a small step, e.g. ~0.1-0.2 g or one scale division) and repeat this track; the goal is that both channels "
                                  "begin to distort at the same level (difference ≤ ~1.5 dB)."))
        else:
            res.find("bad" if abs(diff) > 4 else "warn",
                     tl("The left channel (inner wall) distorts earlier than the right (by %s dB): anti-skating is probably too STRONG.") % num(abs(diff), 1))
            res.actions.append(tl("DECREASE anti-skating (a small step, e.g. ~0.1-0.2 g or one scale division) and repeat this track; the goal is that both channels "
                                  "begin to distort at the same level."))
        res.actions.append(tl("Note: with a difference of up to ~1.5 dB the setting is fine. Anti-skating changes with the radius (stronger towards the centre "
                              "of the LP) - the setting is always a compromise. After every change write the value into the 'Measurement note' field."))

    _lp_defects(res, audio, fr, f0, i0, i1, setup)

    # --- charts
    def draw_level(ax):
        for c, col, nm in ((0, COL_L, "L"), (1, COL_R, "R")):
            ax.semilogy(lev_s[c0:c1], np.maximum(thdn[c0:c1, c], 1e-3), color=col, lw=1.0, label=nm)
            o = onset[nm]
            if o["idx"] is not None:
                ax.axvline(lev_s[o["idx"]], color=col, lw=1.4, ls="--", alpha=0.9, label=tl("distortion onset %s (%s dBFS)") % (nm, num(float(lev_s[o["idx"]]), 1)))
        ax.axhline(THR_ABS, color="#222222", lw=1.2, ls=(0, (1.5, 1.5)), label=tl("absolute threshold %s %%") % num(THR_ABS, 0))
        style_ax(ax, tl("Signal level [dBFS RMS]"), tl("THD+N [%]"))
        ax.set_ylim(0.05, 100)
        ax.legend(fontsize=7, loc="upper left")
    res.plots.append(PlotSpec(tl("THD+N by level (solid: L, R; vertical dashed: distortion onset; dotted: threshold %s %%)") % num(THR_ABS, 0),
                              draw_level, height=1.4))

    def draw_time(ax):
        ax.plot((t + res.window[0])[c0:c1], lev_s[c0:c1], color=COL_K, lw=0.8)
        style_ax(ax, tl("Time in the file [s]"), tl("Level [dBFS RMS]"))
    res.plots.append(PlotSpec(tl("Signal level over time"), draw_time))

    def draw_thd_time(ax):
        for c, col, nm in ((0, COL_L, "L"), (1, COL_R, "R")):
            ax.semilogy((t + res.window[0])[c0:c1], np.maximum(thdn[c0:c1, c], 1e-3), color=col, lw=0.8, label=nm)
        style_ax(ax, tl("Time in the file [s]"), tl("THD+N [%]"))
        ax.set_ylim(0.05, 100)
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("THD+N over time"), draw_thd_time))
    res.spec_fmax = 3000.0
    return res


# =================================================================== TRACKING
def analyze_tracking(audio, track, setup, partner=None):
    require_stereo(audio)
    res = new_result(track, audio)
    um = float(track.params["um"])
    f_nom = track.params["f0"] * setup.speed_factor
    i0, i1, f0, fr = _prep(audio, f_nom, drop_db=12.0, margin=0.5, min_s=4.0)
    res.window = (i0 / audio.fs, i1 / audio.fs)
    check_audio(res, audio, i0, i1)
    _register_edits(res)
    t, amp, thdn = fr["t"], fr["amp"], fr["thdn"] * 100.0
    vpk = 2 * np.pi * track.params["f0"] * um * 1e-6 * 100.0     # cm/s (peak) - for the nominal frequency
    res.add(tl("Tone frequency"), num(f0, 1) + " Hz", tl("nominal %s Hz") % num(f_nom, 1))
    res.add(tl("Modulation on the track"), tl("%g µm (peak)") % um, tl("peak velocity ≈ %s cm/s") % num(vpk, 1))
    amp_med = np.median(amp, axis=0)
    stats = {}
    for c, nm in ((0, "L"), (1, "R")):
        med = float(np.median(thdn[:, c]))
        p95 = float(np.percentile(thdn[:, c], 95))
        # threshold: at least 5 %, with a noisier base 4× the median - but at most 10 % (a channel with a permanently high THD+N is to be marked, not "got used to").
        # If the median THD+N itself is above 5 %, the channel does not track the groove continuously - the threshold is then not raised (otherwise a permanent distortion of 6 % would come out as "clean").
        thr = min(max(THR_TRACK_ABS, 4.0 * med), THR_TRACK_MAX)
        if med > THR_TRACK_ABS:
            thr = THR_TRACK_ABS
        d_amp = db(amp[:, c] / max(amp_med[c], 1e-12))
        bad = (thdn[:, c] > thr) | (np.abs(d_amp) > 3.0)
        frac = float(np.mean(bad)) * 100.0
        stats[nm] = dict(med=med, p95=p95, thr=thr, bad=bad, frac=frac, worst=float(np.max(thdn[:, c])), d_amp=d_amp)
        res.add(tl("THD+N - %s (median / 95th percentile / max.)") % nm,
                "%s / %s / %s %%" % (num(med, 2), num(p95, 2), num(stats[nm]["worst"], 1)))
        res.add(tl("Frames with distortion or an amplitude dropout - %s") % nm, num(frac, 1) + " %",
                tl("THD+N > %s %% or amplitude ±3 dB from the median") % num(thr, 1))
    fL, fR = stats["L"]["frac"], stats["R"]["frac"]
    fmax = max(fL, fR)
    res.key["bad_frac_pct"] = fmax
    res.key["bad_frac_L"] = fL
    res.key["bad_frac_R"] = fR
    res.key["um"] = um
    res.key["pass"] = 1.0 if fmax < 3.0 else 0.0
    res.primary = ("bad_frac_pct", tl("Share of frames with distortion (max. of the channels)"), "%", True)
    passL, passR = fL < 3.0, fR < 3.0
    spec = setup.trackability_um
    beyond = spec > 0 and um > spec            # the level is above the stated ability of the cartridge -> the failure is expected, not a setup error
    lv_fail = "info" if beyond else "bad"
    res.key["beyond_spec_fail"] = 1.0 if (beyond and not (passL and passR)) else 0.0      # failure above the stated ability of the cartridge (expected)
    if passL and passR:
        res.find("ok", tl("The cartridge tracks the level of %g µm cleanly in both channels (frames with distortion: L %s %%, R %s %%).") %
                 (um, num(fL, 1), num(fR, 1)))
    elif not passL and not passR:
        more = ""
        if max(fL, fR) > 2.0 * min(fL, fR) + 5.0:
            more = tl(" The right channel (outer wall) fails more markedly.") if fR > fL else tl(" The left channel (inner wall) fails more markedly.")
        res.find(lv_fail, tl("The cartridge does not track the level of %g µm cleanly in any channel (L %s %%, R %s %% of frames with distortion).%s%s") %
                 (um, num(fL, 1), num(fR, 1), more, tl(" The level is above the specified ability of the cartridge (%g µm), so this is expected.") % spec if beyond else ""))
        if not beyond:
            res.actions.append(tl("Both sides failed: increase the tracking force (VTF) in small steps (~0.1 g) within the manufacturer's range%s until the "
                                  "improvement stops; check the cleanliness and wear of the stylus and the VTA.") %
                               (" (%s g)" % num(setup.vtf_rec_g, 1) if setup.vtf_rec_g > 0 else ""))
            if more and fR > fL:
                res.actions.append(tl("Since the right channel fails more, also try slightly INCREASING anti-skating (and verify it with Track 11 of the Ultimate Analogue LP)."))
            elif more:
                res.actions.append(tl("Since the left channel fails more, also try slightly DECREASING anti-skating (and verify it with Track 11 of the Ultimate Analogue LP)."))
    elif not passR:
        res.find(lv_fail, tl("Only the right channel (outer wall) fails: anti-skating is probably too weak, or it is an azimuth error.%s") %
                 (tl(" The level is above the specified ability of the cartridge (%g µm), so this is only indicative.") % spec if beyond else ""))
        res.actions.append(tl("Slightly INCREASE anti-skating and repeat this track (and Track 11 from the Ultimate Analogue LP)."))
    else:
        res.find(lv_fail, tl("Only the left channel (inner wall) fails: anti-skating is probably too strong, or it is an azimuth error.%s") %
                 (tl(" The level is above the specified ability of the cartridge (%g µm), so this is only indicative.") % spec if beyond else ""))
        res.actions.append(tl("Slightly DECREASE anti-skating and repeat this track (and Track 11 from the Ultimate Analogue LP)."))
    if spec > 0:
        if um <= spec and not (passL and passR):
            res.find("warn", tl("The cartridge has a specified tracking ability of %g µm, but fails at %g µm - below specification. Check the setup (VTF, "
                                "anti-skating, VTA, azimuth), the condition of the stylus and cleanliness.") % (spec, um))
        elif beyond and passL and passR:
            res.find("info", tl("The cartridge also handles %g µm, which is more than the specified %g µm.") % (um, spec))
    res.notes.append(("info", tl("The distortion detection thresholds (THD+N > 5 %, with a noisier baseline 4× the median, at most 10 %; with a median above 5 % "
                                 "the threshold stays at 5 %; or an amplitude dropout > 3 dB) are initial estimates. Real recordings may need them to be "
                                 "fine-tuned; the listening impression (spitting, interrupted tone) is decisive as well.")))
    _lp_defects(res, audio, fr, f0, i0, i1, setup, bad_flags=(stats["L"]["bad"] | stats["R"]["bad"]))
    # charts
    def draw_thd(ax):
        for c, col, nm in ((0, COL_L, "L"), (1, COL_R, "R")):
            ax.semilogy(t + res.window[0], np.maximum(thdn[:, c], 1e-2), color=col, lw=0.8, label=nm)
            b = stats[nm]["bad"]
            ax.semilogy((t + res.window[0])[b], np.maximum(thdn[b, c], 1e-2), "o", color=col, ms=3)
        for c, col, nm in ((0, COL_L, "L"), (1, COL_R, "R")):
            ax.axhline(stats[nm]["thr"], color=col, lw=1.1, ls=(0, (4, 2)), alpha=0.85, label=tl("detection threshold %s: %s %%") % (nm, num(stats[nm]["thr"], 1)))
        style_ax(ax, tl("Time in the file [s]"), tl("THD+N [%]"))
        ax.set_ylim(0.05, 100)
        ax.legend(fontsize=7, loc="upper left", ncol=2)
    res.plots.append(PlotSpec(tl("THD+N over time (solid lines: L and R; dots: frames with distortion; dashed horizontal: detection threshold)"), draw_thd, height=1.3))

    def draw_amp(ax):
        for nm, col in (("L", COL_L), ("R", COL_R)):
            ax.plot(t + res.window[0], stats[nm]["d_amp"], color=col, lw=0.8, label=nm)
        ax.axhline(3, color="#222222", lw=1.1, ls=(0, (1.5, 1.5)), label=tl("dropout threshold ±3 dB"))
        ax.axhline(-3, color="#222222", lw=1.1, ls=(0, (1.5, 1.5)))
        style_ax(ax, tl("Time in the file [s]"), tl("Amplitude relative to the median [dB]"))
        ax.set_ylim(-12, 6)
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("Amplitude of 315 Hz over time (dropouts = loss of contact with the groove; dotted black: ±3 dB threshold)"), draw_amp))
    res.spec_fmax = 3000.0
    return res
