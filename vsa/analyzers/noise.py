"""Pink noise (lateral/vertical) and the silent groove (rumble, hum, isolation)."""
from ..i18n import tl
import numpy as np
from scipy import signal
from ..model import PlotSpec
from ..dsp import (active_segment, decimate_to, welch_psd, band_power, third_octave_centers, third_octave_levels,
                   a_weighting_sos, bandpass, pdb, db)
from .. import defects
from .common import (new_result, require_stereo, check_audio, num, grade, style_ax, logfreq_axis,
                     COL_L, COL_R, COL_S, COL_D, COL_K, AnalysisError)


# =================================================================== PINK NOISE
def analyze_pink(audio, track, setup, partner=None):
    require_stereo(audio)
    vertical = track.params["mode"] == "vertical"
    res = new_result(track, audio)
    fs = audio.fs
    i0, i1 = active_segment(audio.x[:, :2], fs, drop_db=15.0, margin_s=0.5, min_s=3.0)
    if (i1 - i0) / fs < 3.0:
        raise AnalysisError(tl("The section with signal is shorter than 3 s."))
    res.window = (i0 / fs, i1 / fs)
    check_audio(res, audio, i0, i1)
    res.edit("band", tl("1/3 octaves 25 Hz - 20 kHz"), tl("The spectrum is calculated from 1/3-octave bands 25 Hz - 20 kHz (Welch method); L/R correlation in the bands < 200 Hz, 200 Hz - 2 kHz and > 2 kHz."),
             band=(25.0, 20000.0))
    xd, fsd = decimate_to(audio.x[i0:i1, :2], fs, 48000.0)
    nper = int(min(len(xd), 1 << 15))
    f, P = welch_psd(xd, fsd, nper)                  # (nf, 2)
    _, PS = welch_psd(0.5 * (xd[:, 0] + xd[:, 1]), fsd, nper)
    _, PD = welch_psd(0.5 * (xd[:, 0] - xd[:, 1]), fsd, nper)
    fc = third_octave_centers(25.0, min(20000.0, 0.45 * fsd))
    LL = third_octave_levels(f, P[:, 0], fc)
    LR = third_octave_levels(f, P[:, 1], fc)
    LS = third_octave_levels(f, PS, fc)
    LD = third_octave_levels(f, PD, fc)
    ref_m = (fc >= 500) & (fc <= 2000)
    refL, refR = np.mean(LL[ref_m]), np.mean(LR[ref_m])
    dL, dR = pdb(LL / refL), pdb(LR / refR)          # dB relative to the 0.5-2 kHz band
    bal = pdb(LL) - pdb(LR)
    # correlation in three bands
    corr = {}
    for nm, lo, hi in (("< 200 Hz", 40, 200), (tl("200 Hz - 2 kHz"), 200, 2000), (tl("> 2 kHz"), 2000, min(18000, 0.45 * fsd))):
        bl = bandpass(xd, fsd, lo, hi, order=4)
        c = float(np.corrcoef(bl[:, 0], bl[:, 1])[0, 1])
        corr[nm] = c
    # purity: lateral noise => D/S should be small; vertical => S/D should be small
    pur = pdb((LD / np.maximum(LS, 1e-30)) if not vertical else (LS / np.maximum(LD, 1e-30)))
    mid = (fc >= 250) & (fc <= 4000)
    pur_mid = float(np.median(pur[mid]))
    res.add(tl("Level L / R (RMS, whole band)"), tl("%s / %s dBFS") % (num(float(pdb(np.mean(xd[:, 0] ** 2))), 1), num(float(pdb(np.mean(xd[:, 1] ** 2))), 1)))
    res.add(tl("Balance L − R (0.5-2 kHz)"), num(float(pdb(refL / refR)), 2, True) + " dB")
    for nm, c in corr.items():
        res.add(tl("L/R correlation, %s") % nm, num(c, 3), tl("lateral noise: +1 (in phase); vertical: −1 (out of phase)"))
    res.add(tl("Share of the %s component (median 250 Hz-4 kHz)") % (tl("lateral", "gen.") if vertical else tl("vertical", "gen.")), num(pur_mid, 1) + " dB", tl("the lower, the cleaner the signal"))
    tilt = float(np.polyfit(np.log2(fc), 0.5 * (dL + dR), 1)[0])
    rip = float(np.ptp(0.5 * (dL + dR)[(fc >= 50) & (fc <= 16000)]))
    res.add(tl("Slope of the 1/3-octave spectrum"), num(tilt, 2, True) + tl(" dB/oct."), tl("pink noise after RIAA should be flat (0 dB/oct.)"))
    res.add(tl("Spread of the 1/3-octave spectrum (50 Hz-16 kHz)"), num(rip, 1) + " dB", tl("peak to peak"))
    res.key["balance_abs"] = abs(float(pdb(refL / refR)))
    res.key["purity_db"] = pur_mid
    res.key["tilt_db_oct"] = tilt
    res.primary = ("purity_db", tl("Signal purity (share of the unwanted component)"), "dB", True)

    res.find("info", tl("This whole analysis is EXTRA - according to the instructions this track is intended only to demagnetise the cartridge and loosen up the suspension, not for measuring."))
    c_mid = corr["200 Hz - 2 kHz"]
    good = (c_mid < -0.9) if vertical else (c_mid > 0.9)
    res.find("ok" if good else "warn",
             tl("L/R correlation in the mid band %s - %s") % (num(c_mid, 2),
             tl("corresponds to a %s signal.") % (tl("vertical", "dat.") if vertical else tl("lateral", "dat."))
             if good else tl("does not correspond to a pure %s signal (poor channel balance/phase or lateral↔vertical crosstalk).") % (tl("vertical", "dat.") if vertical else tl("lateral", "dat."))))
    if abs(float(pdb(refL / refR))) > 1.0:
        res.find("warn", tl("The channels are unbalanced by %s dB.") % num(float(pdb(refL / refR)), 1, True))
    if rip > 6:
        res.find("info", tl("The spectrum has a spread of %s dB. Large deviations point to the frequency response of the whole chain (cartridge, load, RIAA). "
                            "You can measure it more precisely with the sweeps (Track 6/7).") % num(rip, 1))
    res.notes.append(("info", tl("To demagnetise and loosen up the suspension of the cartridge, play these tracks 5-10× after every ~300 hours of regular playing "
                                 "(Ultimate Analogue Test LP instructions).")))

    def draw_spec(ax):
        ax.semilogx(fc, dL, "o-", color=COL_L, ms=2.5, lw=0.9, label="L")
        ax.semilogx(fc, dR, "o-", color=COL_R, ms=2.5, lw=0.9, label="R")
        ax.axhline(0, color="#999999", lw=0.5)
        logfreq_axis(ax, fc[0] * 0.9, fc[-1] * 1.1)
        ax.set_ylim(-12, 12)
        style_ax(ax, tl("Band centre frequency [Hz]"), tl("Level relative to 0.5-2 kHz [dB]"))
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("1/3-octave spectrum (pink noise should be flat after RIAA)"), draw_spec, height=1.3))

    def draw_pur(ax):
        ax.semilogx(fc, pur, "o-", color=COL_D, ms=2.5, lw=0.9)
        logfreq_axis(ax, fc[0] * 0.9, fc[-1] * 1.1)
        style_ax(ax, tl("Band centre frequency [Hz]"),
                 "%s [dB]" % (tl("Lateral relative to vertical") if vertical else tl("Vertical relative to lateral")))
    res.plots.append(PlotSpec(tl("Signal purity in the bands (lower = cleaner)"), draw_pur))
    res.spec_fmax = 20000.0
    res.spec_log = True
    return res


# =================================================================== SILENT GROOVE
def _settle_skip(audio, i0, i1, quiet_s=1.5, max_skip_s=12.0, margin_db=5.0):
    """Length of the initial reverberation (s) that must be left out of the silent groove; 0 if the recording is quiet from the start."""
    fs = audio.fs
    if (i1 - i0) < 25 * fs:
        return 0.0
    try:
        xd, fsd = decimate_to(audio.x[i0:i1, :2], fs, 1200.0)
        v = bandpass(xd, fsd, 8.0, 300.0, order=4)          # both channels separately: the reverberation after a vertical sweep is in L−R, not in (L+R)
    except Exception:
        return 0.0
    blk = int(0.1 * fsd)
    nb = len(v) // blk
    pw = 0.5 * (v[:, 0] ** 2 + v[:, 1] ** 2)
    env = 10 * np.log10(np.maximum(np.mean(pw[:nb * blk].reshape(nb, blk), axis=1), 1e-24))
    w = int(quiet_s / 0.1)
    if nb < 3 * w:
        return 0.0
    med = float(np.median(env))
    for j in range(0, min(int(max_skip_s / 0.1), nb - w)):
        if float(np.median(env[j:j + w])) < med + margin_db:
            return 0.0 if j == 0 else round(j * 0.1 + 0.5, 1)
    return 0.0


def analyze_silent(audio, track, setup, partner=None):
    require_stereo(audio)
    res = new_result(track, audio)
    fs = audio.fs
    dur = audio.duration
    if dur < 5:
        raise AnalysisError(tl("The recording is shorter than 5 s - the rumble analysis needs at least ~10 s of silent groove."))
    # there is nothing to “detect” here: the whole file is used without 0.5 s at the edges and without the reverberation after the previous track / needle drop
    m = int(0.5 * fs)
    i0, i1 = m, audio.n - m
    skip_s = _settle_skip(audio, i0, i1)
    if skip_s > 0:
        i0 += int(skip_s * fs)
        res.notes.append(("info", tl("The first %s s of the recording were omitted: the arm and cartridge are still ringing after the previous signal or the stylus "
                                     "drop (the low-frequency level is then tens of dB higher than in the quiet groove) and it would distort the rumble and the number "
                                     "of impacts.") % num(skip_s, 1)))
    res.window = (i0 / fs, i1 / fs)
    check_audio(res, audio, i0, i1, expect_db=-1000.0)   # clipping check; “too quiet” does not apply here
    if skip_s > 0:
        res.edit("skip", tl("reverberation at the start omitted"), tl("The first %s s of the recording were omitted - the arm and cartridge were still ringing after the previous signal or the stylus drop.") % num(skip_s, 1))
    res.edit("band", tl("band 20 Hz - 1.9 kHz"), tl("Noise and rumble are measured in the band 20 Hz - 1.9 kHz (and in the narrower bands 10-20, 20-100, 100-500, 500-1900 Hz); the "
                                                     "A-weighted value skips the first second (filter settling). Mains hum and its harmonics were NOT filtered out - they are only "
                                                     "marked in the spectrum so that you can see what is hum."), band=(20.0, 1900.0))
    xd, fsd = decimate_to(audio.x[i0:i1, :2], fs, 4000.0)
    S = 0.5 * (xd[:, 0] + xd[:, 1])      # lateral
    D = 0.5 * (xd[:, 0] - xd[:, 1])      # vertical
    sigs = {"L": xd[:, 0], "R": xd[:, 1], "Lateral": S, "Vertical": D}
    rms = lambda v: float(np.sqrt(np.mean(np.square(v - np.mean(v)))))   # noqa: E731
    bands = [(tl("10-20 Hz (subsonic)"), 10, 20), (tl("20-100 Hz (rumble)"), 20, 100), ("100-500 Hz", 100, 500), ("500-1900 Hz", 500, 1900)]
    sosA = a_weighting_sos(fsd)
    for nm, v in sigs.items():
        tot = rms(bandpass(v, fsd, 20, 1900, order=4))
        aw = rms(signal.sosfilt(sosA, v)[int(fsd):])
        res.key["rms_%s" % nm] = float(db(tot))
        res.add(tl("Noise 20 Hz - 1.9 kHz - %s") % {"Lateral": tl("Lateral"), "Vertical": tl("Vertical")}.get(nm, nm), tl("%s dBFS (A-weighted %s dBFS)") % (num(float(db(tot)), 1), num(float(db(aw)), 1)))
    rows = []
    for nm, lo, hi in bands:
        rows.append((nm, [float(db(rms(bandpass(sigs[k], fsd, lo, hi, order=4)))) for k in ("L", "R", "Lateral", "Vertical")]))
    for nm, v in rows:
        res.add(tl("Band %s") % nm, tl("L %s / R %s / lat. %s / vert. %s dBFS") % tuple(num(x, 1) for x in v))
    lat, ver = res.key["rms_Lateral"], res.key["rms_Vertical"]
    res.add(tl("Vertical vs lateral (20 Hz-1.9 kHz)"), num(ver - lat, 1, True) + " dB",
            tl("bearing rumble tends to be more pronounced in the vertical component; groove noise in the lateral"))

    # --- LP warp (subsonic vertical component) - the silent groove is the cleanest for it
    try:
        defects.add_warp(res, defects.warp(audio.x[i0:i1, :2], fs, setup.rpm / 60.0))
    except Exception:
        pass

    # --- spectrum and peaks
    nper = int(min(len(xd), 4 * fsd))
    f, PL = welch_psd(S, fsd, nper, window="hann")
    _, PV = welch_psd(D, fsd, nper, window="hann")
    _, P1 = welch_psd(xd[:, 0], fsd, nper, window="hann")
    _, P2 = welch_psd(xd[:, 1], fsd, nper, window="hann")
    df = f[1] - f[0]
    ptot = (P1 + P2)
    lev_bin = pdb(ptot * df)
    sel = (f >= 8) & (f <= 800)
    pk, prop = signal.find_peaks(lev_bin[sel], prominence=8.0)
    fpk = f[sel][pk]
    lpk = lev_bin[sel][pk]
    order = np.argsort(lpk)[::-1][:8]
    mains = setup.mains_hz                  # in the analysis axis (at 45 rpm it is 50 Hz / 1.35 - the sound is stretched)
    mains_ph = mains * setup.view_stretch   # real mains frequency (for display)
    rot = setup.rpm / 60.0
    peaks = []
    for i in order:
        fq = float(fpk[i])
        tag = ""
        is_hum = False
        k = fq / mains
        if abs(k - round(k)) * mains < 1.0 / setup.view_stretch and round(k) >= 1:
            tag = tl("mains hum %d× %g Hz") % (round(k), mains_ph)
            is_hum = True
        else:
            kr = fq / rot
            if abs(kr - round(kr)) < 0.04 * max(1, round(kr)) and round(kr) >= 1 and fq < 30:
                tag = tl("revolutions of LP/platter %d×") % round(kr)
        peaks.append((fq, float(lpk[i]), tag, is_hum))
    for fq, lv, tag, _h in peaks[:6]:
        res.add(tl("Spectral line %s Hz") % num(fq, 1), tl("%s dBFS") % num(lv, 1), tag)
    hum = [p for p in peaks if p[3]]
    res.key["hum_n"] = float(len(hum))

    # --- impacts
    ev = bandpass(xd, fsd, 8.0, 300.0, order=4)
    envs = np.sqrt(np.mean(ev ** 2, axis=1))
    blk = int(0.01 * fsd)
    nb = len(envs) // blk
    e10 = np.sqrt(np.mean(envs[:nb * blk].reshape(nb, blk) ** 2, axis=1))
    base = float(np.median(e10))
    rel = db(e10 / max(base, 1e-12))
    th = 15.0
    over = np.flatnonzero(rel > th)
    events = []
    if over.size:
        groups = np.split(over, np.flatnonzero(np.diff(over) > int(0.25 / 0.01)) + 1)
        for g in groups:
            j = g[np.argmax(rel[g])]
            events.append((float(j * 0.01 + res.window[0]), float(rel[j])))
    res.add(tl("Detected impacts / bumps (> +%d dB above the noise, 8-300 Hz)") % th, "%d" % len(events),
            "; ".join("%s s (+%s dB)" % (num(t_, 1), num(v_, 0)) for t_, v_ in events[:6]))
    res.key["events"] = float(len(events))

    # --- summary
    floor = res.key["rms_Lateral"]
    res.find("info", tl("The silent groove alone has no absolute reference: the values are in dBFS. What matters most is comparing them with a recording "
                        "where the stylus hangs in the air (ADC/preamp noise) - the difference shows the contribution of the turntable and the LP."))
    if hum:
        res.find("warn", tl("There are lines in the spectrum at multiples of the mains frequency %g Hz (%s) - hum. Check the grounding (the arm ground wire), "
                            "the shielding/distance of the power supply from the cartridge and cable, and possibly ground loops.") % (mains_ph, ", ".join(num(p[0] * setup.view_stretch, 0) for p in hum[:4])))
        res.actions.append(tl("Hum %g Hz and multiples: check the grounding of the arm/preamp, the distance of the mains transformer and power cables from the "
                              "cartridge and the phono cable; try a different grounding point.") % mains_ph)
    else:
        res.find("ok", tl("No distinct hum lines were detected at multiples of %g Hz.") % mains_ph)
    if 6 < ver - lat <= 12:
        res.find("info", tl("The vertical noise component is %s dB higher than lateral - common with turntables (vertical rumble from the bearing/motor tends "
                            "to be stronger than lateral); it is a problem only with a larger difference (above 12 dB).") % num(ver - lat, 1))
    if ver - lat > 12:
        res.find("warn", tl("The vertical noise component is %s dB higher than lateral - typical of rumble from the bearing/motor of the turntable or of vibrations transmitted from the stand.") % num(ver - lat, 1))
        res.actions.append(tl("Vertical rumble: check the oil bearing/platter bearing, the balance of the platter and motor, and the isolation of the turntable "
                              "from its stand (feet, mat); repeat the test with tapping on the stand."))
    low_peaks = [p for p in peaks if p[0] < 30 and not p[3]]
    if low_peaks:
        res.find("info", tl("Low-frequency lines below 30 Hz: %s - the source is usually the rotation of the platter/pulley/motor or a resonance of the stand.") %
                 ", ".join("%s Hz%s" % (num(p[0], 1), (" (" + p[2] + ")") if p[2] else "") for p in low_peaks[:3]))
    if events:
        mx = max(e[1] for e in events)
        res.find("info", tl("Found %d impacts (the strongest %s dB above the noise). If you tapped the stand during the recording, compare their number with "
                            "the taps: the lower the height above the noise, the better the isolation of the turntable.") % (len(events), num(mx, 0)))
        res.actions.append(tl("Isolation: if the impacts from tapping reach > +20 dB above the noise, try better feet/an isolation pad or a heavier/stiffer "
                              "stand and repeat the measurement (the value 'Detected impacts' should go down)."))
    else:
        res.find("ok", tl("No distinct impacts/bumps found (>+%d dB above the noise).") % th)
    res.extras = list(track.extras)

    td = (np.arange(nb) + 0.5) * 0.01 + res.window[0]

    def draw_psd(ax):
        for P_, col, nm in ((PL, COL_S, tl("lateral (L+R)/2")), (PV, COL_D, tl("vertical (L−R)/2"))):
            ax.semilogx(f[1:], pdb(P_[1:] * df), color=col, lw=0.8, label=nm)
        for k in range(1, 6):
            ax.axvline(mains * k, color="#d1342f", lw=0.9, ls=(0, (2, 2)), alpha=0.85, label=tl("multiples of %g Hz") % mains_ph if k == 1 else None)
        logfreq_axis(ax, 5, 1900)
        style_ax(ax, tl("Frequency [Hz]"), tl("Level [dBFS²/bin]", "alt"))
        ax.legend(fontsize=7)
    res.plots.append(PlotSpec(tl("Spectrum of the silent groove (solid lines: lateral and vertical component; red dashed: multiples of %g Hz)") % mains_ph, draw_psd, height=1.4))

    def draw_ev(ax):
        ax.plot(td, rel, color=COL_K, lw=0.6)
        ax.axhline(th, color="#d1342f", lw=1.1, ls=(0, (4, 2)), label=tl("event threshold +%d dB") % th)
        for t_, v_ in events:
            ax.plot([t_], [v_], "o", color="#d1342f", ms=4)
        style_ax(ax, tl("Time in the file [s]"), tl("Level 8-300 Hz relative to the median [dB]"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Envelope of the low frequencies (impacts/bumps; red dots = detected events)"), draw_ev))
    res.spec_fmax = 1000.0
    return res
