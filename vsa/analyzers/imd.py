"""IMD test 60 Hz + 4 kHz (4:1) - setting the VTA/SRA."""
from ..i18n import tl, PERIOD
import numpy as np
from ..model import PlotSpec
from ..dsp import active_segment, decimate_to, peak_freq, welch_psd, band_power, db, pdb
from .. import align, riaa
from .common import (new_result, require_stereo, check_audio, num, grade, style_ax,
                     COL_L, COL_R, COL_S, COL_D, COL_K, AnalysisError)

NSB = 3          # number of sidebands on each side of the carrier
HW = 10.0        # half-width of the integration band [Hz]


def _imd(f, psd, f1, f2, noise):
    """Returns (imd_ratio, carrier_power, [(n, P_lower, P_upper)])."""
    pc = max(band_power(f, psd, f2 - 12, f2 + 12) - noise * 24.0, 1e-30)
    sb = []
    tot = 0.0
    for n in range(1, NSB + 1):
        lo = max(band_power(f, psd, f2 - n * f1 - HW, f2 - n * f1 + HW) - noise * 2 * HW, 0.0)
        hi = max(band_power(f, psd, f2 + n * f1 - HW, f2 + n * f1 + HW) - noise * 2 * HW, 0.0)
        sb.append((n, lo, hi))
        tot += lo + hi
    return float(np.sqrt(tot / pc)), pc, sb


def _am_pm(res, s4, fsd, f1, f2):
    """EXTRA: decomposition of the sidebands into an amplitude (AM) and a phase (PM = FM) modulation of the carrier. The PM is bound to the 60 Hz EXCURSION and arises with
    the tangential error of the arm (the stylus reads the groove with a shift Y·tg δ), the AM arises from groove tracking and an incorrect VTA/SRA."""
    try:
        d = align.imd_am_pm(s4, fsd, f1, f2)
    except Exception as e:          # the auxiliary analysis must not bring down the main one
        res.notes.append(("info", tl("The decomposition of IMD into an AM and a PM component could not be calculated: %s") % e))
        return
    psi = float(np.degrees(np.angle(riaa._h(f1))))
    p, q = d["pm"][0]
    K = -p * np.sin(np.radians(psi)) + q * np.cos(np.radians(psi))
    Kq = p * np.cos(np.radians(psi)) + q * np.sin(np.radians(psi))
    sg = d["pm_sig"][0]
    res.key["imd_am_pct"] = 100.0 * d["am_rms"]
    res.key["imd_pm_pct"] = 100.0 * d["pm_rms"]
    res.key["pm_k"] = float(K)
    res.key["pm_kq"] = float(Kq)
    res.key["pm_sig"] = float(np.nanmax(sg)) if np.all(np.isfinite(sg)) else float("nan")
    res.key["pm_n1"] = float(np.hypot(p, q))
    res.key["b60_sum"] = d["B60"]
    res.key["f1_hz"] = float(f1)
    res.key["f2_hz"] = float(f2)
    tot = max(100.0 * d["imd_chk"], 1e-9)
    share = 100.0 * d["pm_rms"] ** 2 / max(d["am_rms"] ** 2 + d["pm_rms"] ** 2, 1e-30)
    res.key["pm_share_pct"] = share
    res.add(tl("IMD - amplitude component (AM)  [EXTRA]"), num(100 * d["am_rms"], 3) + " %",
            tl("sidebands in the amplitude of the 4 kHz carrier: groove tracking, VTA/SRA"))
    res.add(tl("IMD - phase component (PM/FM)  [EXTRA]"), num(100 * d["pm_rms"], 3) + " %",
            tl("sidebands in the carrier phase: tangential error of the tonearm (geometry); share %s %% of the total IMD (in power)") % num(share, 0))
    res.extras.append(tl("Decomposition of IMD into an AM (VTA/tracking) and a PM (tonearm geometry) component"))
    if share >= 50.0 and d["pm_rms"] * 100 >= 0.5:
        res.notes.append(("info", tl("More than half of the IMD (%s %%) is the PHASE (PM/FM) component. It is not produced by VTA/SRA but by the tangential error of "
                                     "the tonearm (pivot-to-spindle distance, rotation of the cartridge in the headshell). Changing the arm height therefore does not "
                                     "reduce it; when tuning VTA watch the AM component. The geometry is checked by the “Tonearm geometry” section - in the summary of "
                                     "the whole side and since 0.9.1 also for a standalone Track 9 (in the notes below; it needs one analysis of the whole side A in "
                                     "the history).") % num(100 * d["pm_rms"], 2)))
    else:
        res.notes.append(("info", tl("IMD consists of an amplitude (AM %s %%) and a phase (PM %s %%) component. AM changes with VTA/SRA and groove tracking, PM with "
                                     "the tangential error of the tonearm (geometry). When tuning VTA look for the minimum of the AM component.") % (num(100 * d["am_rms"], 2), num(100 * d["pm_rms"], 2))))


def _sb_total(sb):
    return float(sum(lo + hi for _, lo, hi in sb))


def _diff_sum(res, sbs, pcs, f):
    """EXTRA (0.9.11): IMD separately in the lateral (L+R) and the vertical (L−R) component and their mutual relation.

    The sidebands in the channels are the sum of the lateral component m and the vertical component s: L = m + s, R = m − s (S = ½(L+R), D = ½(L−R)). Both are expressed relative to the lateral CARRIER
    signal (S), so they are comparable. If s is larger than m, most of the IMD in the channels is formed by the vertical component (VTA/SRA, azimuth, asymmetry of tracking, different channels),
    not by the tangential error of the arm, and the difference between channels L and R is not changed by the arm geometry. Phase angle φ between m and s: |L|² − |R|² = 4·|m|·|s|·cos φ."""
    pc = max(pcs["S"], 1e-30)
    p_sum, p_dif = _sb_total(sbs["S"]), _sb_total(sbs["D"])
    p_l, p_r = _sb_total(sbs["L"]), _sb_total(sbs["R"])
    m, s = float(np.sqrt(p_sum / pc)), float(np.sqrt(p_dif / pc))
    res.key["imd_sum_pct"] = 100.0 * m
    res.key["imd_diff_pct"] = 100.0 * s
    res.key["imd_diff_ratio"] = float(s / max(m, 1e-9))
    cosphi = None
    if m > 1e-6 and s > 1e-6:
        cosphi = float(np.clip((p_l - p_r) / pc / (4.0 * m * s), -1.0, 1.0))
        res.key["imd_phase_deg"] = float(np.degrees(np.arccos(cosphi)))
    res.add(tl("IMD - lateral component (L+R)  [EXTRA]"), num(100 * m, 3) + " %", tl("sidebands in the L+R sum relative to the lateral signal carrier"))
    res.add(tl("IMD - vertical component (L−R)  [EXTRA]"), num(100 * s, 3) + " %",
            tl("sidebands in the L−R difference relative to the lateral signal carrier; depends on VTA/SRA, azimuth and tracking, not on the tangential error of the arm") +
            (tl("; phase relative to the lateral component %s°") % num(res.key["imd_phase_deg"], 0) if cosphi is not None else ""))
    res.extras.append(tl("IMD separately in the lateral (L+R) and vertical (L−R) component"))
    worse = "L" if p_l > p_r else "R"
    if s >= 1.3 * m and s * 100 >= 0.5:
        res.notes.append(("info", tl("Most of the IMD in the channels is the VERTICAL (L−R) component: %s %% versus %s %% in lateral. In channel %s it adds to the "
                                     "lateral component, in the other it is partly subtracted, which is why L and R differ (L %s %%, R %s %%). This component is not "
                                     "affected by the zenith or the arm-base shift (geometry); it is related to VTA/SRA, azimuth, tracking and the cartridge itself. If "
                                     "the channel difference does not move even when VTA/azimuth is changed, try swapping L/R at the preamp/ADC input: if the error "
                                     "stays in the same cartridge channel, it is in the cartridge; if it follows the channel, it is in the chain.") % (
                                      num(100 * s, 2), num(100 * m, 2), worse, num(100 * np.sqrt(p_l / max(pcs["L"], 1e-30)), 2), num(100 * np.sqrt(p_r / max(pcs["R"], 1e-30)), 2))))
    else:
        res.notes.append(("info", tl("The IMD in the lateral component (%s %%) and in the vertical component (%s %%) are comparable - the difference between the L and R channels is small.") % (num(100 * m, 2), num(100 * s, 2))))


def analyze(audio, track, setup, partner=None):
    require_stereo(audio)
    fs = audio.fs
    sf = setup.speed_factor
    res = new_result(track, audio)
    i0, i1 = active_segment(audio.x[:, :2], fs, drop_db=15.0, margin_s=0.5)
    if (i1 - i0) / fs < 4.0:
        raise AnalysisError(tl("The section with signal is shorter than 4 s - the IMD analysis needs at least ~5 s of signal."))
    res.window = (i0 / fs, i1 / fs)
    check_audio(res, audio, i0, i1)
    xd, fsd = decimate_to(audio.x[i0:i1, :2], fs, 32000.0)
    s4 = xd[:, 0] + xd[:, 1]
    f2 = peak_freq(s4, fsd, 4000 * sf * 0.9, 4000 * sf * 1.1)
    f1 = f2 * 60.0 / 4000.0
    sigs = {"L": xd[:, 0], "R": xd[:, 1], "S": 0.5 * (xd[:, 0] + xd[:, 1]), "D": 0.5 * (xd[:, 0] - xd[:, 1])}
    nper = int(fsd)       # window 1 s => 1 Hz resolution
    psd = {}
    for k, v in sigs.items():
        f, p = welch_psd(v, fsd, nper)
        psd[k] = p
    # noise density from the neighbourhood of the carrier outside the sidebands
    mnoise = (np.abs(f - f2) > 6 * f1 + 40) & (np.abs(f - f2) < 1500)
    noise = {k: float(np.median(psd[k][mnoise])) for k in psd}

    imd = {}
    sbs = {}
    pcs = {}
    for k in ("L", "R", "S", "D"):
        imd[k], pcs[k], sbs[k] = _imd(f, psd[k], f1, f2, noise[k])
    res.add(tl("Measured frequencies (low / high)"), "%s Hz / %s Hz" % (num(f1, 2), num(f2, 1)), tl("nominal 60 Hz and 4 kHz, amplitude ratio 4:1"))
    for k, nm in (("L", tl("left channel")), ("R", tl("right channel")), ("S", tl("mono sum (lateral)"))):
        res.add(tl("IMD - %s") % nm, num(100 * imd[k], 3) + " %", tl("RSS of the 4 kHz ± n·60 Hz sidebands, n = 1…%d") % NSB)
    # the ratio 60 Hz : 4 kHz
    for k in ("L", "R"):
        a1 = np.sqrt(max(band_power(f, psd[k], f1 - 6, f1 + 6) - noise[k] * 12, 1e-30))
        a2 = np.sqrt(max(band_power(f, psd[k], f2 - 12, f2 + 12) - noise[k] * 24, 1e-30))
        res.key["ratio_%s" % k] = float(db(a1 / a2))
    res.add(tl("Ratio 60 Hz : 4 kHz (L / R)"), "%s / %s dB" % (num(res.key["ratio_L"], 1), num(res.key["ratio_R"], 1)),
            tl("nominal 12.0 dB (4:1); for information only"))
    # vertical component
    for nm, fr, w in (("60 Hz", f1, 6.0), (tl("4 kHz"), f2, 12.0)):
        ps = band_power(f, psd["S"], fr - w, fr + w)
        pd_ = band_power(f, psd["D"], fr - w, fr + w)
        res.add(tl("Vertical (L−R) component at %s relative to lateral") % nm, num(float(pdb(pd_ / max(ps, 1e-30))), 1) + " dB",
                tl("the mono-lateral signal should have this component as small as possible"))
        res.key["vert_%s" % nm.split()[0]] = float(pdb(pd_ / max(ps, 1e-30)))

    _am_pm(res, s4, fsd, f1, f2)
    _diff_sum(res, sbs, pcs, f)
    worst = 100 * max(imd["L"], imd["R"])
    mean = 100 * 0.5 * (imd["L"] + imd["R"])
    res.key["imd_pct"] = mean
    res.key["imd_worst_pct"] = worst
    res.primary = ("imd_pct", tl("IMD (mean L/R)"), "%", True)
    lv = grade(worst, 2.0, 5.0)
    res.find(lv, tl("IMD %s %% (L %s %%, R %s %%)%s") % (num(mean, 2), num(100 * imd["L"], 2), num(100 * imd["R"], 2),
                                                     PERIOD if lv == "ok" else tl(" - elevated.")))
    res.notes.append(("info", tl("The 2 % / 5 % thresholds are indicative; IMD depends on the recording level, the cartridge and the stylus. What matters is to "
                                 "look for the MINIMUM when changing the arm height, not the absolute value.")))
    res.actions.append(tl("VTA/SRA: change the arm height by a small step (e.g. ~0.5 mm on the arm pillar), repeat the measurement and compare the IMD - the "
                          "minimum is what you look for (when tuning VTA watch the amplitude AM component of the IMD, not the phase PM one - that is "
                          "determined by the tonearm geometry). Always write the current arm height into the 'Measurement note' field (e.g. 'VTA +0.5 mm'); "
                          "the application compares it with the previous measurement and evaluates whether the change was an overall improvement."))
    res.actions.append(tl("After EVERY VTA change verify the azimuth again (Track 2 and 3; AnalogMagik: “Change the VTA, change the azimuth”) - changing the "
                          "arm height also tilts the stylus sideways, so crosstalk may get worse although the VTA is right. Judge the VTA only after the "
                          "azimuth has been re-tuned; recommended order: geometry → tracking force → anti-skating → VTA → azimuth → VTA and azimuth once "
                          "more."))
    if lv != "ok":
        res.actions.append(tl("If IMD stays high over the whole VTA range, check: cleanliness and wear of the stylus, tracking force (VTF), anti-skating (Track "
                              "11), the recording level (do not overload the input) and the condition of the LP."))
    if abs(res.key["ratio_L"] - 12.04) > 3 or abs(res.key["ratio_R"] - 12.04) > 3:
        res.notes.append(("info", tl("The 60 Hz : 4 kHz ratio deviates from 4:1 by more than 3 dB - check the RIAA correction of the preamp and the ADC input.")))

    def draw_hi(ax):
        m = (f > f2 - 6 * f1 - 40) & (f < f2 + 6 * f1 + 40)
        pref = max(band_power(f, psd["L"], f2 - 12, f2 + 12), 1e-30)
        for k, col in (("L", COL_L), ("R", COL_R)):
            ax.plot(f[m], pdb(np.maximum(psd[k][m], 1e-30) * (f[1] - f[0]) / pref), color=col, lw=0.8, label=k)
        for n in range(1, NSB + 1):
            for sgn in (-1, 1):
                ax.axvline(f2 + sgn * n * f1, color="#333333", lw=0.9, ls=(0, (2, 2)), alpha=0.8,
                           label=tl("sidebands 4 kHz ± n·60 Hz") if (n == 1 and sgn == -1) else None)
        ax.set_ylim(-110, 5)
        style_ax(ax, tl("Frequency [Hz]"), tl("Level relative to the 4 kHz carrier [dB]"))
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("Spectrum around 4 kHz (solid lines: L and R; vertical dashed: positions of the 4 kHz ± n·60 Hz sidebands)"), draw_hi, height=1.3))

    def draw_lo(ax):
        m = (f > 0) & (f < 600)
        for k, col in (("L", COL_L), ("R", COL_R)):
            ax.plot(f[m], pdb(psd[k][m] * (f[1] - f[0])), color=col, lw=0.8, label=k)
        for h in range(1, 6):
            ax.axvline(f1 * h, color="#333333", lw=0.9, ls=(0, (2, 2)), alpha=0.8, label=tl("60 Hz and harmonics") if h == 1 else None)
        style_ax(ax, tl("Frequency [Hz]"), tl("Level [dBFS²/bin]"))
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("Low-frequency part of the spectrum (solid lines: L and R; vertical dashed: 60 Hz and its harmonics)"), draw_lo))

    def draw_bars(ax):
        names, vals, cols = ["L", "R", "L+R"], [100 * imd["L"], 100 * imd["R"], 100 * imd["S"]], [COL_L, COL_R, COL_S]
        ax.bar(names, vals, color=cols)
        for i, v in enumerate(vals):
            ax.text(i, v, num(v, 2) + " %", ha="center", va="bottom", fontsize=8)
        ax.axhline(2.0, color="#2a9d57", lw=1.5, ls="--", label=tl("“normal” threshold 2 %"))
        ax.axhline(5.0, color="#d1342f", lw=1.5, ls="--", label=tl("“elevated” threshold 5 %"))
        ax.legend(fontsize=7, loc="upper right")
        style_ax(ax, None, tl("IMD [%]"))
    res.plots.append(PlotSpec(tl("IMD (green line 2 %, red 5 % - indicative thresholds)"), draw_bars))
    res.spec_fmax = 8000.0
    return res
