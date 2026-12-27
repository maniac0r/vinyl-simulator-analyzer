"""Needle drop (touchdown): the moment when the cartridge lands on the LP (since 0.9.2).

From the needle drop the following can be reliably determined:
  • the resonance arm + cartridge (f₀) and its damping (ζ, Q) from the ring-down after the impact - the ideal is f₀ ≈ 8-12 Hz;
  • the difference between the levels of channels L and R in the impact (peak and RMS) and the share of the lateral (L+R) and the vertical (L−R) motion;
  • whether the stylus landed cleanly (one hit) or bounced;
  • (since 0.9.5) noise and hum of the recording chain from the silence before the impact (spectrum, hum at multiples of 50/60 Hz, noise without hum, A-weighted) - see `noisefloor`.
The needle drop CANNOT be used to determine the tracking force (VTF), VTA, azimuth or anti-skating - the report says so explicitly.

UI-independent functions: `find_touchdown` (finds the impact in a section of the file), `measure` (all numbers from the signal), `analyze` (analyzer for the report).
"""
from ..i18n import tl
import numpy as np
from scipy import signal, optimize

from ..model import PlotSpec
from ..dsp import db, decimate_to, pdb
from .. import noisefloor as nfl
from .common import new_result, require_stereo, check_audio, num, style_ax, logfreq_axis, COL_L, COL_R, COL_S, COL_K, AnalysisError

HP_HZ = 300.0               # high-pass of the impact detection (the impulse has a rise of ≈ 1 ms, the groove and rumble do not act here)
LF_HZ = 40.0                # low-pass of the ring-down analysis
FD_TARGET = 2000.0          # sampling rate of the ring-down analysis
MIN_RATIO_DB = 30.0         # the impact must be at least this much above the noise (MAD) of the recording above 300 Hz
MIN_PEAK_DBFS = -45.0       # and at least this much above zero (lower than that it is a crackle of the groove, not a needle drop)
FIT_START_S = (0.06, 0.07, 0.09, 0.11)     # starts of the windows of the ring-down fit after the impact [s]
FIT_END_S = (0.35, 0.50, 0.65, 0.80)       # the ends of the fit windows
BOUNCE_REL = 0.10           # another hit ≥ 10 % of the height of the main impact (−20 dB) = a bounce
CONTACT_REL = 0.05          # the first contact before the impact ≥ 5 % of the height of the main impact
Q_OK, Q_WARN = 2.5, 4.0     # damping: Q ≤ 2.5 fine, > 4 weak


# ---------------------------------------------------------------- finding the impact
def find_touchdown(read, fs, i_lo, i_hi, chunk_s=10.0, min_ratio_db=MIN_RATIO_DB, min_peak_dbfs=MIN_PEAK_DBFS):
    """Finds the needle drop in the section [i_lo, i_hi) of samples: the largest impulse above HP_HZ. `read(a, b)` returns an (n, ≥2) array of samples.
    Returns dict(i, peak, noise, ratio_db) or None if no sufficiently distinct impact was found (the impact must be ≥ `min_ratio_db` dB above the noise and
    ≥ `min_peak_dbfs` dBFS). `i` = the sample of the largest impulse (envelope above HP_HZ, both channels)."""
    i_lo, i_hi = int(max(0, i_lo)), int(i_hi)
    if i_hi - i_lo < int(0.2 * fs):
        return None
    hp_hz = min(HP_HZ, 0.1 * fs)
    sos = signal.butter(2, hp_hz / (fs / 2.0), btype="high", output="sos")
    zi = None
    step = int(chunk_s * fs)
    best_v, best_i = 0.0, -1
    meds = []
    for a in range(i_lo, i_hi, step):
        b = min(i_hi, a + step)
        x = np.asarray(read(a, b), dtype=np.float64)[:, :2]
        if len(x) < 16:
            continue
        if zi is None:
            zi = np.zeros((sos.shape[0], 2, x.shape[1]))
            zi[...] = 0.0
            # settling of the filter at the start (no false impulse arises from the initial step)
            y0 = x[:min(len(x), 256)].mean(axis=0)
            zi = signal.sosfilt_zi(sos)[:, :, None] * y0[None, None, :]
        y, zi = signal.sosfilt(sos, x, axis=0, zi=zi)
        e = np.max(np.abs(y), axis=1)
        j = int(np.argmax(e))
        meds.append(float(np.median(e)))
        if e[j] > best_v:
            best_v, best_i = float(e[j]), a + j
    if best_i < 0 or not meds:
        return None
    noise = max(float(np.median(meds)) / 0.6745, 1e-9)       # median of the envelope (|y|) ≈ 0.6745 σ → σ = median / 0.6745
    ratio_db = float(db(best_v / noise))
    if ratio_db < min_ratio_db or float(db(best_v)) < min_peak_dbfs:
        return None
    return dict(i=int(best_i), peak=float(best_v), noise=noise, ratio_db=ratio_db)


# ---------------------------------------------------------------- finding the needle drop in a whole-side file
SIDE_BACK_S = 90.0          # the needle drop is searched for at most this many seconds before the first track of the side
SIDE_PRE_S = 12.0           # cut: seconds before the impact (estimate of the noise and hum of the chain from the silence; the longest quiet section is analysed)
SIDE_POST_S = 6.0           # cut: at most this many seconds after the impact (ring-down; further on the start of the track usually begins)
SIDE_MIN_POST_S = 0.6       # less recording after the impact is not worth analysing
SIDE_MIN_LF_DB = 12.0       # after the impact a low-frequency ring-down at least this much above the band noise must follow (a crack of the record does not have it)
SIDE_PREV_MARGIN_S = 0.5    # nothing is searched for from the end of the previous side (end of the track, run-out, reverberation)
SIDE_PRE_QUIET_S = 0.4      # right before the impact there must be silence (otherwise it is the end/start of music, not a needle drop)
SIDE_PRE_QUIET_DB = 20.0    # ... by this many dB below the peak of the impact


def _pre_level(read, fs, a, b):
    """Level of the signal above HP_HZ right before the impact (90th percentile of the envelope); None if there is too little recording to judge."""
    if b - a < int(0.08 * fs):
        return None
    x = np.asarray(read(a, b), dtype=np.float64)[:, :2]
    if len(x) < 32:
        return None
    sos = signal.butter(2, min(HP_HZ, 0.1 * fs) / (fs / 2.0), btype="high", output="sos")
    zi = signal.sosfilt_zi(sos)[:, :, None] * x[:min(len(x), 64)].mean(axis=0)[None, None, :]
    y, _ = signal.sosfilt(sos, x, axis=0, zi=zi)
    y = y[int(0.2 * len(y)):]
    return float(np.percentile(np.max(np.abs(y), axis=1), 90))


def find_side_drop(read, fs, lo, start):
    """Finds the needle drop before the start of the first track of a side. `read(a, b)` = samples of the file, `fs` = real sampling rate of the file,
    `lo` = the earliest permitted start [samples] (e.g. the end of the previous side), `start` = start of the first track of the side [samples].
    Returns (dict(i0, i1, i_main, ratio_db, lf_db, conf), "") or (None, reason)."""
    a = int(max(lo, start - SIDE_BACK_S * fs, 0))
    b = int(start - 0.3 * fs)
    if b - a < int(0.8 * fs):
        return None, tl("there is too little recording before the first track (%.1f s)") % max(0.0, (b - a) / fs)
    td_ = find_touchdown(read, fs, a, b)
    if td_ is None:
        return None, tl("there is no distinct impact before the first track (a pulse at least %d dB above the noise and %d dBFS)") % (int(MIN_RATIO_DB), int(MIN_PEAK_DBFS))
    i = td_["i"]
    if (i - a) < 0.1 * fs and a > 0:
        return None, tl("the impact is at the very edge of the searched section (probably the end of the previous side), not a needle drop")
    pre = _pre_level(read, fs, max(a, int(i - SIDE_PRE_QUIET_S * fs)), int(i - 0.005 * fs))
    if pre is not None and td_["peak"] < pre * 10 ** (SIDE_PRE_QUIET_DB / 20.0):
        return None, tl("there is no silence right before the impact (the impact is only %.0f dB above its surroundings) - it is music or the end of a track, not a needle drop") % float(db(td_["peak"] / max(pre, 1e-12)))
    w0 = int(max(a, i - SIDE_PRE_S * fs))
    w1 = int(min(start - 0.1 * fs, i + SIDE_POST_S * fs))
    if w1 - i < SIDE_MIN_POST_S * fs:
        return None, tl("the impact (%.1f s before the track) is too close to the start of the track - only %.1f s of recording follow it") % ((start - i) / fs, max(0.0, (w1 - i) / fs))
    x = np.asarray(read(w0, w1), dtype=np.float64)[:, :2]
    try:
        m = measure(x, fs, i_main=i - w0, fit=False)
    except Exception as ex:
        return None, tl("the impact measurement failed (%s)") % ex
    nl, rm = m.get("noise_lf", float("nan")), m.get("ring_rms_M", float("nan"))
    if not (np.isfinite(nl) and np.isfinite(rm) and nl > 0):
        return None, tl("the decay after the impact cannot be assessed")
    lf_db = float(db(rm / nl))
    if lf_db < SIDE_MIN_LF_DB:
        return None, tl("no low-frequency decay of the tonearm follows the impact (only %d dB above the noise) - it is probably a crackle of the record") % int(round(lf_db))
    ratio_db = float(td_["ratio_db"])
    conf = float(np.clip((ratio_db - 20.0) / 40.0, 0.3, 1.0))
    return dict(i0=w0, i1=w1, i_main=int(i), ratio_db=ratio_db, lf_db=lf_db, conf=conf), ""


def side_drops(src, matches, sides, scan_frame):
    """Needle drops for each side of the file: searched for before the first found track of the side (after the end of the last previous side).
    `matches` = final assignment of the tracks (Match), `sides` = sides in the file in the order of the recording, `scan_frame` = samples per frame of the detection.
    Returns (list of dict(side, i0, i1, i_main, ratio_db, lf_db, conf, start), list of (level, text))."""
    fs = float(getattr(src, "file_fs", src.fs))
    out, msgs = [], []
    prev_end = 0
    for sd in sides:
        ms = [m for m in matches if m.side == sd and m.seg is not None]
        if not ms:
            continue
        first = min(ms, key=lambda m: m.seg.a)
        start = int(first.seg.a * scan_frame)
        d, why = find_side_drop(lambda x, y: src.read(x, y), fs, prev_end, start)
        if d is None:
            msgs.append(("info", tl("Side %s: I did not find the stylus drop in the recording (%s) - this track was skipped.") % (sd, why)))
        else:
            d["side"], d["start"] = sd, start
            out.append(d)
        prev_end = max(int(m.i1) for m in ms) + int(SIDE_PREV_MARGIN_S * fs)
    return out, msgs


# ---------------------------------------------------------------- measurement
def _model(p, t):
    A, z, f, ph, c = p
    w = 2.0 * np.pi * f
    tt = t - t[0]
    return A * np.exp(-z * w * tt) * np.cos(w * np.sqrt(max(1.0 - z * z, 1e-6)) * tt + ph) + c


def fit_ring(td, y, t0, t1, f_lo=4.0, f_hi=25.0):
    """Damped sinusoid A·e^(−ζωt)·cos(ω_d·t + φ) + c in the window [t0, t1] [s]. Returns dict(f, z, Q, A, rel_resid) or None."""
    m = (td >= t0) & (td <= t1)
    if int(m.sum()) < 24:
        return None
    t, yy = td[m], y[m]
    sd = float(np.std(yy))
    if sd <= 0:
        return None
    best = None
    for f0 in (6.0, 9.0, 12.0, 16.0):
        for ph0 in np.linspace(-np.pi, np.pi, 7):
            try:
                r = optimize.least_squares(lambda p: _model(p, t) - yy, [1.4 * sd, 0.12, f0, ph0, 0.0],
                                           bounds=([0.0, 0.005, f_lo, -12.0, -3 * sd], [10 * sd + 1e-9, 0.95, f_hi, 12.0, 3 * sd]))
            except Exception:
                continue
            if best is None or r.cost < best.cost:
                best = r
    if best is None:
        return None
    A, z, f, ph, c = best.x
    return dict(f=float(f), z=float(z), Q=float(1.0 / (2.0 * z)), A=float(A), rel_resid=float(np.std(best.fun) / sd), t0=float(t0), t1=float(t1))


def fit_windows(td, y, t_ref, noise, max_resid=0.35, min_snr=4.0, ends=FIT_END_S, starts=FIT_START_S):
    """Ring-down fit over several windows (starts and ends); the result = the median of the accepted fits and their spread (uncertainty according to the choice of the window).
    Returns dict(f, f_sd, z, z_sd, Q, Q_sd, A, n, n_try, rel_resid) or None."""
    t_end_data = float(td[-1])
    outs = []
    n_try = 0
    for s in starts:
        for e in ends:
            if t_ref + e > t_end_data:
                continue
            n_try += 1
            r = fit_ring(td, y, t_ref + s, t_ref + e)
            if r is None or r["rel_resid"] > max_resid:
                continue
            if r["A"] * np.exp(-r["z"] * 2 * np.pi * r["f"] * s) < min_snr * noise:       # the amplitude at the start of the window must be clearly above the noise
                continue
            outs.append(r)
    if not outs:
        return None
    f = np.array([o["f"] for o in outs])
    z = np.array([o["z"] for o in outs])
    q = 1.0 / (2.0 * z)
    # amplitude extrapolated to the time of the impact (A·e^(+ζω·s))
    return dict(f=float(np.median(f)), f_sd=float(np.std(f)), z=float(np.median(z)), z_sd=float(np.std(z)), Q=float(np.median(q)), Q_sd=float(np.std(q)),
                A=float(np.median([o["A"] for o in outs])), n=len(outs), n_try=n_try, rel_resid=float(np.median([o["rel_resid"] for o in outs])))


def measure(x, fs, i_main=None, fit=True):
    """All numbers from a single needle drop. `x` = (n, 2) float array (the section of the file with the needle drop), `i_main` = sample of the impact (otherwise it is found).
    Returns a dict (see the keys below) or raises AnalysisError if the needle drop was not found."""
    x = np.asarray(x, dtype=np.float64)[:, :2]
    n = len(x)
    if i_main is None:
        td_ = find_touchdown(lambda a, b: x[a:b], fs, 0, n)
        if td_ is None:
            raise AnalysisError(tl("I did not find the needle drop in the section (a distinct pulse at least %d dB above the noise). Check that the recording "
                                   "contains the moment the cartridge lands on the LP (not only music).") % int(MIN_RATIO_DB))
        i_main = td_["i"]
        ratio_db, noise_hp = td_["ratio_db"], td_["noise"]
    else:
        ratio_db, noise_hp = float("nan"), float("nan")
    out = dict(fs=fs, i_main=int(i_main), t_main=i_main / fs)
    # high-pass of the envelope (for the first contact, bounces and the noise above 300 Hz)
    hp_hz = min(HP_HZ, 0.1 * fs)
    sos = signal.butter(2, hp_hz / (fs / 2.0), btype="high", output="sos")
    y = signal.sosfiltfilt(sos, x, axis=0)
    env = np.max(np.abs(y), axis=1)
    pre = env[:max(1, int(i_main - 0.15 * fs))]
    post_far = env[int(i_main + 1.0 * fs):] if n > int(i_main + 1.5 * fs) else env[int(i_main + 0.6 * fs):]
    nz = [np.median(v) / 0.6745 for v in (pre, post_far) if len(v) > 64]
    noise_env = float(min(nz)) if nz else float("nan")
    if not np.isfinite(noise_env) or noise_env <= 0:
        noise_env = float(np.median(env) / 0.6745) or 1e-9
    out["noise_hp"] = noise_env
    out["ratio_db"] = float(db(env[i_main] / noise_env))
    # exact position of the main impulse = maximum of the envelope within ±5 ms
    w5 = int(0.005 * fs)
    j0 = max(0, i_main - w5)
    i_hp = j0 + int(np.argmax(env[j0:i_main + w5 + 1]))
    out["i_hp"] = int(i_hp)
    out["t_hp"] = i_hp / fs
    pk_hp = float(env[i_hp])
    # first contact before the main impact (≤ 150 ms) and bounces after it (≤ 600 ms)
    thr_c = max(CONTACT_REL * pk_hp, 8.0 * noise_env)
    a0 = max(0, i_hp - int(0.15 * fs))
    seg = env[a0:max(a0 + 1, i_hp - int(0.001 * fs))]
    out["t_contact"] = None
    if seg.size:
        idx = np.flatnonzero(seg >= thr_c)
        if idx.size:
            # start of the first cluster: the first sample above the threshold that is not preceded by another one above the threshold within 1 ms
            out["t_contact"] = float((a0 + int(idx[0])) / fs)
            out["contact_rel_db"] = float(db(float(np.max(seg[idx])) / pk_hp))
            out["dt_contact_ms"] = float((i_hp / fs - out["t_contact"]) * 1000.0)
    bounces = []
    b0, b1 = i_hp + int(0.004 * fs), min(n, i_hp + int(0.6 * fs))
    if b1 > b0:
        eb = env[b0:b1]
        thr_b = max(BOUNCE_REL * pk_hp, 12.0 * noise_env)
        idx = np.flatnonzero(eb >= thr_b)
        last = -10 ** 9
        for k in idx:
            if k - last > int(0.003 * fs):
                bounces.append([float((b0 + int(k)) / fs), float(eb[k])])
            else:
                bounces[-1][1] = max(bounces[-1][1], float(eb[k]))
            last = k
    out["bounces"] = [dict(t=t, dt_ms=(t - i_hp / fs) * 1000.0, rel_db=float(db(v / pk_hp))) for t, v in bounces]
    # peak and RMS of the channels - unfiltered samples
    wp0, wp1 = max(0, i_hp - int(0.015 * fs)), min(n, i_hp + int(0.025 * fs))
    pk = np.max(np.abs(x[wp0:wp1]), axis=0)
    out["peak_L"], out["peak_R"] = float(pk[0]), float(pk[1])
    out["peak_L_db"], out["peak_R_db"] = float(db(pk[0])), float(db(pk[1]))
    out["peak_diff_db"] = out["peak_L_db"] - out["peak_R_db"]
    r0, r1 = max(0, i_hp - int(0.003 * fs)), min(n, i_hp + int(0.020 * fs))
    rms_i = np.sqrt(np.mean(x[r0:r1] ** 2, axis=0))
    out["rms_imp_L_db"], out["rms_imp_R_db"] = float(db(rms_i[0])), float(db(rms_i[1]))
    out["rms_imp_diff_db"] = out["rms_imp_L_db"] - out["rms_imp_R_db"]
    # low-frequency part: decimation, low-pass, L+R (lateral) and L−R (vertical)
    xd, fd = decimate_to(x, fs, FD_TARGET)
    td = np.arange(len(xd)) / fd
    sos2 = signal.butter(4, LF_HZ / (fd / 2.0), btype="low", output="sos")
    Ld, Rd = signal.sosfiltfilt(sos2, xd[:, 0]), signal.sosfiltfilt(sos2, xd[:, 1])
    M, S = 0.5 * (Ld + Rd), 0.5 * (Ld - Rd)
    out.update(fd=float(fd), td=td, Ld=Ld, Rd=Rd, M=M, S=S)
    t_ref = i_hp / fs
    # noise in the low-frequency band: the section before the impact (without the 20 ms before it) or the end of the recording
    def _rms(v):
        return float(np.sqrt(np.mean(v ** 2))) if len(v) > 8 else float("nan")
    cand = []
    pre_m = (td < t_ref - 0.03) & (td > 0.02)
    if pre_m.sum() > int(0.1 * fd):
        cand.append(_rms(M[pre_m]))
    tail_m = td > min(td[-1] - 1.0, t_ref + 2.0)
    if td[-1] - t_ref > 2.5 and tail_m.sum() > int(0.5 * fd):
        cand.append(_rms(M[tail_m]))
    noise_lf = float(max(min([c for c in cand if np.isfinite(c)] or [float("nan")]), 1e-7)) if cand else float("nan")
    out["noise_lf"] = noise_lf
    if not np.isfinite(noise_lf):
        noise_lf = 1e-4
    # RMS of the ring-down (50-550 ms after the impact) in both channels (<40 Hz) and the ratio of the lateral and the vertical motion
    rm = (td >= t_ref + 0.05) & (td <= t_ref + 0.55)
    if rm.sum() > 20:
        rL, rR = _rms(Ld[rm]), _rms(Rd[rm])
        out["rms_ring_L_db"], out["rms_ring_R_db"] = float(db(rL)), float(db(rR))
        out["rms_ring_diff_db"] = out["rms_ring_L_db"] - out["rms_ring_R_db"]
        out["sv_db"] = float(db(_rms(S[rm]) / max(_rms(M[rm]), 1e-12)))        # L−R relative to L+R (negative = lateral motion prevails)
        out["ring_rms_M"] = _rms(M[rm])
    out["fit_M"], out["fit_S"] = None, None
    if fit and (td[-1] - t_ref) > 0.45:
        out["fit_M"] = fit_windows(td, M, t_ref, noise_lf)
        out["fit_S"] = fit_windows(td, S, t_ref, noise_lf, max_resid=0.6, min_snr=3.0)
        fm = out["fit_M"]
        if fm:
            w = 2.0 * np.pi * fm["f"]
            out["decay_db_per_cycle"] = float(-20.0 * np.log10(np.exp(-2.0 * np.pi * fm["z"] / np.sqrt(1.0 - fm["z"] ** 2))))
            out["decay20_s"] = float(np.log(10.0) / (fm["z"] * w))
            # time when the oscillations drop below the noise (amplitude from the fit at the time of the impact)
            a_t = fm["A"] * np.exp(w * fm["z"] * np.mean(FIT_START_S))
            out["settle_s"] = float(max(np.log(max(a_t / (2.0 * noise_lf), 1.0)) / (fm["z"] * w), 0.0) + np.mean(FIT_START_S))
    out["avail_s"] = float(td[-1] - t_ref)
    return out


# ---------------------------------------------------------------- analyzer
def _band_txt(f, lo=7.0, hi=14.0):
    return tl("in the recommended band") if lo <= f <= hi else (tl("below the band") if f < lo else tl("above the band"))


def _fmt_db(v, nd=1):
    return "-" if v is None or not np.isfinite(v) else num(v, nd)


def _noise_analysis(res, m, x, fs, setup):
    """Noise and hum of the chain from the silence before the impact: adds metric rows, history keys and a ‘scope’ adjustment. Returns a dict for the findings and graphs or None."""
    t_hp = m["t_hp"]
    guard = nfl.NF_GUARD_S
    if m.get("t_contact") is not None:
        guard = max(guard, (t_hp - m["t_contact"]) + 0.1)
    q = nfl.quiet_segment(x, fs, int(nfl.NF_START_S * fs), int((t_hp - guard) * fs))
    if "a" not in q:
        res.notes.append(("info", tl("The noise and hum of the recording chain were not evaluated: %s. To measure them, record at least %s s of silence before the "
                                     "stylus drop (stylus still above the record, without tapping or handling).") % (q["reason"], num(nfl.NF_MIN_S + 1.5, 0))))
        return None
    mains = float(setup.mains_hz) * float(getattr(setup, "view_stretch", 1.0))
    sc = fs / float(res.audio.fs)                                # seconds of real time -> time axis of the recording
    try:
        nm = nfl.measure(x[q["a"]:q["b"], :2], fs, mains)
    except Exception as e:                                       # noqa: BLE001
        res.notes.append(("info", tl("The noise and hum of the recording chain could not be evaluated (%s).") % e))
        return None
    h = nm["hum"]
    t0, t1 = q["a"] / fs, q["b"] / fs
    drop_s = sum(b - a for a, b in q["dropped"]) / fs
    res.add(tl("Silence before the impact (analysed section)"), "%s - %s s (%s s)" % (num(t0, 1), num(t1, 1), num(q["run_s"], 1)),
            tl("spectral resolution %s Hz%s") % (num(nm["df"], 2), (tl("; %s s with disturbances were left out") % num(drop_s, 1)) if drop_s > 0.05 else ""))
    wk = None
    if h["detected"]:
        tot = h["total_db"]
        res.add(tl("Mains hum (L / R)"), tl("%s / %s dBFS") % (_fmt_db(tot[0]), _fmt_db(tot[1])),
                tl("fundamental %s Hz, %d components; strongest %d× (%s Hz)") % (num(h["f_mains"], 2), h["n"], h["dominant"]["k"], num(h["dominant"]["f"], 1)))
        parts = []
        for c in sorted(h["comps"], key=lambda c_: c_["k"])[:6]:
            parts.append("%s Hz: %s / %s" % (num(c["f"], 0), _fmt_db(c["lev_db"][0] if c["present"][0] else None), _fmt_db(c["lev_db"][1] if c["present"][1] else None)))
        res.add(tl("Hum components (L / R, dBFS)"), " · ".join(parts), tl("power of the line above the surrounding noise; the hum was NOT filtered out of the recording"))
        fin = [v for v in tot if np.isfinite(v)]
        wk = int(np.argmax([v if np.isfinite(v) else -1e9 for v in tot]))
        hum_worst = max(fin)
    else:
        res.add(tl("Mains hum"), tl("not detected"), tl("no line at multiples of %s Hz stands out of the noise by at least %d dB") % (num(float(h["nominal"]), 0), int(nfl.HUM_PROM_DB)))
        hum_worst = None
    res.add(tl("Noise without hum 20 Hz - 20 kHz (L / R)"), tl("%s / %s dBFS") % (num(nm["res_db"][0], 1), num(nm["res_db"][1], 1)),
            tl("A-weighted %s / %s dBFS(A)") % (num(nm["resa_db"][0], 1), num(nm["resa_db"][1], 1)))
    if h["detected"]:
        res.add(tl("Total noise including hum (L / R)"), tl("%s / %s dBFS") % (num(nm["tot_db"][0], 1), num(nm["tot_db"][1], 1)),
                tl("the hum worsens the total noise by %s / %s dB") % (num(nm["tot_db"][0] - nm["res_db"][0], 1), num(nm["tot_db"][1] - nm["res_db"][1], 1)))
    if nm["tones"]:
        res.add(tl("Tonal lines other than hum"), " · ".join(tl("%s Hz (%s dBFS)") % (num(f_, 0 if f_ >= 100 else 1), num(l_, 1)) for f_, l_, _p in nm["tones"]),
                tl("a line at least %d dB above the surrounding noise - usually a source outside the mains (switching power supply, digital electronics, radio interference)") % int(nfl.TONE_PROM_DB))
    k = res.key
    res_w = max(nm["res_db"])
    resa_w = max(nm["resa_db"])
    k.update(nd_noise_dbfs=res_w, nd_noise_a_dbfs=resa_w)
    if hum_worst is not None:
        k.update(nd_hum_dbfs=hum_worst, nd_hum_hz=h["f_mains"], nd_hum_excess_db=hum_worst - nm["res_db"][wk])
    res.edit("scope", tl("noise and hum from the silence before the impact"),
             tl("The chain noise and hum were evaluated from a quiet section of silence before the impact (%s-%s s%s): raw signal, 20 Hz - 20 kHz "
                "band (after downsampling to %g kHz), Welch method. The hum was not filtered out of the recording - it was only measured and its "
                "power was left out of the “noise without hum” value.") % (
                 num(t0, 1), num(t1, 1), (tl("; noisy blocks of %s s were left out") % num(drop_s, 1)) if drop_s > 0.05 else "", nm["fs"] / 1000.0))
    if q["dropped"]:
        res.edit("skip", tl("noisy blocks of silence omitted"), tl("Blocks with disturbances (lift click, touch, shock) were left out of the silence before the impact - they did not enter the noise and hum."),
                 spans=[(a / fs * sc, b / fs * sc) for a, b in q["dropped"]])
    return dict(nm=nm, q=q, t0=t0, t1=t1, hum_worst=hum_worst, wk=wk, mains=mains)


def _noise_findings(res, ns):
    nm, h = ns["nm"], ns["nm"]["hum"]
    ref = nfl.REF_DBFS
    ref_txt = tl("at a recording level where the 5 cm/s reference tone gives ≈ %d dBFS") % int(ref)
    if h["detected"]:
        hw = ns["hum_worst"]
        snr = nfl.snr_ref(hw)
        dom = h["dominant"]
        lv = max(v for v in dom["lev_db"] if np.isfinite(v))
        txt = (tl("Mains hum %s Hz: the strongest component %d× (%s Hz) %s dBFS, all components together %s dBFS in the worse channel (%s) - that is %s dB below the reference recording level (%s).") % (
            num(h["f_mains"], 1), dom["k"], num(dom["f"], 0), num(lv, 1), num(hw, 1), "L" if ns["wk"] == 0 else "R", num(snr, 0), ref_txt))
        if snr >= nfl.HUM_OK_DB:
            res.find("ok", txt + tl(" It is negligible."))
        elif snr >= nfl.HUM_WARN_DB:
            res.find("info", txt + tl(" It may be audible only in quiet passages at high volume."))
        else:
            res.find("warn", txt + tl(" It is disturbing - audible even at normal volume."))
            res.actions.append(tl("Mains hum %s Hz: check the grounding of the tonearm and the preamp (a single ground point, no ground loop between the turntable, "
                                  "the preamp and the ADC), the distance of the mains transformer and power cables from the cartridge and the phono cable; after "
                                  "each adjustment record the silence again and compare in the history.") % num(h["f_mains"], 0))
        tot = h["total_db"]
        if all(np.isfinite(v) for v in tot) and abs(tot[0] - tot[1]) >= 6.0:
            res.find("info", tl("The hum differs between the channels (L %s, R %s dBFS; difference %s dB). A ground loop usually gives the same hum in both "
                                "channels; a different hum points rather to magnetic interference in the cartridge coil of one channel (position relative to the "
                                "transformer/motor) or to the cable of one channel.") % (num(tot[0], 1), num(tot[1], 1), num(abs(tot[0] - tot[1]), 1)))
        gain = max(nm["tot_db"][i] - nm["res_db"][i] for i in (0, 1))
        if gain >= 1.0:
            res.find("info", tl("The hum raises the total noise 20 Hz - 20 kHz by %s dB; after removing it the total noise would drop to the level of the “noise without hum” (%s / %s dBFS).") % (
                num(gain, 1), num(nm["res_db"][0], 1), num(nm["res_db"][1], 1)))
    else:
        res.find("ok", tl("Mains hum (multiples of %s Hz) was not detected in the silence before the impact - no line stands out of the chain noise by at least %d dB.") % (num(float(h["nominal"]), 0), int(nfl.HUM_PROM_DB)))
    rw = max(nm["resa_db"])
    snrn = nfl.snr_ref(rw)
    ntxt = (tl("Chain noise without hum: %s / %s dBFS (A-weighted %s / %s dBFS(A)); in the worse channel the A-weighted noise is %s dB below the reference recording level (%s).") % (
        num(nm["res_db"][0], 1), num(nm["res_db"][1], 1), num(nm["resa_db"][0], 1), num(nm["resa_db"][1], 1), num(snrn, 0), ref_txt))
    if snrn >= nfl.NOISE_OK_DB:
        res.find("ok", ntxt + tl(" The noise of an LP groove is typically on the order of 60-65 dB below the reference, so the chain noise does not worsen it."))
    elif snrn >= nfl.NOISE_WARN_DB:
        res.find("info", ntxt + tl(" This is close to the noise of the LP groove (approximately 60-65 dB below the reference) - on quiet LPs it may raise it slightly."))
    else:
        res.find("warn", ntxt + tl(" This is louder than the typical LP groove noise (approximately 60-65 dB below the reference): the chain noise is audible."))
        res.actions.append(tl("The chain noise is high: check the input gain (the 5 cm/s reference tone should give about −20 dBFS - at a lower level the noise "
                              "of the ADC and preamp shows more), the cartridge cable, the loading and the quality of the phono preamp/ADC."))
    if nm["tones"]:
        f_, l_, p_ = nm["tones"][0]
        res.find("info", tl("Besides hum there is a line at %s Hz in the silence (%s dBFS, %s dB above the surrounding noise) - it is not a multiple of the mains; the source is usually a switching power supply, digital electronics or radio interference.") % (
            num(f_, 0 if f_ >= 100 else 1), num(l_, 1), num(p_, 0)))
    res.notes.append(("info", tl("The noise and hum levels are in dBFS and depend on the input gain; the distance from the reference assumes that the 5 cm/s "
                                 "reference tone gives ≈ %d dBFS RMS (if your setting is different, shift the values by the difference). Comparing in the history "
                                 "makes sense at the same gain - the gain-independent figure is the “hum relative to noise”.") % int(nfl.REF_DBFS)))


def analyze(audio, track, setup, partner=None):
    require_stereo(audio)
    fs = audio.fs * (getattr(audio, "stretch", 1.0) or 1.0)       # real sampling rate (at 45 rpm audio.fs is “virtual”; the arm resonance does not depend on the speed)
    res = new_result(track, audio)
    x = audio.x[:, :2]
    n = len(x)
    if n < int(0.5 * fs):
        raise AnalysisError(tl("The recording is shorter than 0.5 s - evaluating the needle drop needs at least 1 s before the impact and 2-3 s after it."))
    m = measure(x, fs)
    t_hp = m["t_hp"]
    w_i0, w_i1 = int(max(0.0, t_hp - 0.1) * fs), int(min(n / fs, t_hp + 1.0) * fs)
    res.window = (w_i0 / audio.fs, w_i1 / audio.fs)
    check_audio(res, audio, w_i0, w_i1, expect_db=-1000.0)
    sc = fs / float(audio.fs)             # seconds of real time -> time axis of the recording (at 45 rpm audio.fs is “virtual”)
    res.edit("band", tl("band < %g Hz") % LF_HZ, tl("The tonearm decay was evaluated in the band < %g Hz (low-pass and downsampling to %g Hz). The impact peaks and RMS L/R come from the unfiltered signal.") % (LF_HZ, FD_TARGET),
             band=(0.0, LF_HZ))
    res.edit("skip", tl("impact run-in omitted"), tl("The impact and the first %d ms after it were not included in the resonance fit (the fit starts %d-%d ms after the impact so that the sharp pulse and the crackle do not disturb the estimate of f₀ and Q).") % (
        int(round(FIT_START_S[0] * 1000)), int(round(FIT_START_S[0] * 1000)), int(round(FIT_START_S[-1] * 1000))),
        spans=[(t_hp * sc, (t_hp + FIT_START_S[0]) * sc)])
    if fs < 44100:
        res.notes.append(("warn", tl("The sample rate of %d Hz is low for resolving a short impact (we recommend 96 kHz or more).") % fs))
    # ---- metriky
    res.add(tl("Moment of the impact in the recording"), "%s s" % num(t_hp, 3), tl("largest pulse above %g Hz; signal-to-noise %s dB") % (HP_HZ, num(m["ratio_db"], 0)))
    if m.get("t_contact") is not None:
        res.add(tl("First touch before the stylus settles in the groove"), tl("%s ms before the impact") % num(m["dt_contact_ms"], 1), tl("%s dB relative to the main impact") % num(m["contact_rel_db"], 1, True))
    res.add(tl("Impact peak L / R"), tl("%s / %s dBFS") % (num(m["peak_L_db"], 1), num(m["peak_R_db"], 1)), tl("unfiltered signal ±15…25 ms around the impact"))
    res.add(tl("Peak difference L − R"), "%s dB" % num(m["peak_diff_db"], 1, True))
    res.add(tl("Impact RMS L / R"), tl("%s / %s dBFS") % (num(m["rms_imp_L_db"], 1), num(m["rms_imp_R_db"], 1)), tl("window −3…+20 ms around the impact"))
    res.add(tl("Impact RMS difference L − R"), "%s dB" % num(m["rms_imp_diff_db"], 1, True))
    if "rms_ring_diff_db" in m:
        res.add(tl("RMS of the decay L / R (<%g Hz)") % LF_HZ, tl("%s / %s dBFS") % (num(m["rms_ring_L_db"], 1), num(m["rms_ring_R_db"], 1)), tl("50-550 ms after the impact"))
        res.add(tl("Decay RMS difference L − R"), "%s dB" % num(m["rms_ring_diff_db"], 1, True))
        res.add(tl("Ratio of the vertical (L−R) to the lateral (L+R) decay"), "%s dB" % num(m["sv_db"], 1, True), tl("negative = lateral movement of the tonearm dominates (with correct channel phase)"))
    fm, fsd = m["fit_M"], m["fit_S"]
    if fm:
        res.add(tl("Tonearm + cartridge resonance (lateral, L+R)"), "%s Hz ± %s" % (num(fm["f"], 2), num(max(fm["f_sd"], 0.02), 2)),
                tl("damped sine fit over %d windows; fit deviation %s %% of the signal standard deviation") % (fm["n"], num(100 * fm["rel_resid"], 0)))
        res.add(tl("Damping: ζ / Q"), "%s / %s" % (num(fm["z"], 3), num(fm["Q"], 1)), tl("Q ± %s (depending on the choice of the fit window); attenuation %s dB per cycle") % (num(max(fm["Q_sd"], 0.05), 1), num(m["decay_db_per_cycle"], 1)))
        res.add(tl("Decay −20 dB / below the noise"), "%s s / %s s" % (num(m["decay20_s"], 2), num(m["settle_s"], 2)), tl("measuring can start after this time (e.g. a silent groove)"))
    if fsd:
        res.add(tl("Vertical resonance (L−R), indicative"), "%s Hz, Q ≈ %s" % (num(fsd["f"], 1), num(fsd["Q"], 1)), tl("weak signal, the fit is approximate (%d windows)") % fsd["n"])
    if m["bounces"]:
        res.add(tl("Stylus bounces"), "%d" % len(m["bounces"]), "; ".join("+%s ms (%s dB)" % (num(b["dt_ms"], 0), num(b["rel_db"], 0, True)) for b in m["bounces"][:4]))
    else:
        res.add(tl("Stylus bounces"), tl("none", "n."), tl("only quiet decays follow the main impact (< %d %% of its height)") % int(BOUNCE_REL * 100))
    ns = _noise_analysis(res, m, x, fs, setup)
    # ---- keys for the history
    k = res.key
    k.update(nd_peak_L_dbfs=m["peak_L_db"], nd_peak_R_dbfs=m["peak_R_db"], nd_peak_diff_db=m["peak_diff_db"], nd_rms_imp_diff_db=m["rms_imp_diff_db"],
             nd_bounces=float(len(m["bounces"])))
    if "rms_ring_diff_db" in m:
        k.update(nd_rms_ring_diff_db=m["rms_ring_diff_db"], nd_sv_db=m["sv_db"])
    if m.get("dt_contact_ms") is not None:
        k["nd_dt_contact_ms"] = m["dt_contact_ms"]
    if fm:
        k.update(nd_f0_hz=fm["f"], nd_zeta=fm["z"], nd_q=fm["Q"], nd_decay20_s=m["decay20_s"], nd_settle_s=m["settle_s"])
        res.primary = ("nd_q", tl("Damping of the tonearm resonance Q"), "", True)
    else:
        res.primary = ("nd_peak_diff_db", tl("Impact peak difference L − R"), "dB", True)
    if fsd:
        k["nd_f0_vert_hz"] = fsd["f"]

    # ---- findings
    if not m["bounces"]:
        res.find("ok", tl("The stylus settled cleanly: after the main impact (%s dBFS in L, %s dBFS in R) no further hit (bounce) follows.") % (num(m["peak_L_db"], 1), num(m["peak_R_db"], 1)))
    else:
        b = m["bounces"][0]
        res.find("warn", tl("The stylus bounced after the drop: another hit %s ms after the first, %s dB below it (%d hits in total). Lower the arm more "
                            "slowly and smoothly (lift/cueing lever, not by hand from a height) and check that the lift is adjusted correctly.") % (num(b["dt_ms"], 0), num(abs(b["rel_db"]), 0), len(m["bounces"]) + 1))
        res.actions.append(tl("Stylus bounce at the needle drop: lower the arm with the lift (cueing lever) in a slow, smooth movement; repeat the needle drop and check that the bounce does not recur."))
    exp = setup.resonance_hz()
    if fm is None:
        why = (tl("the recording after the impact lasts only %s s") % num(m["avail_s"], 2)) if m["avail_s"] < 0.9 else tl("the decay does not have the shape of a damped oscillation (heavily damped system) or is below the noise")
        res.find("info", tl("The resonance of the tonearm and cartridge could not be determined from this recording: %s. To determine it you need at least 2-3 "
                            "s of recording after the impact, preferably in the (silent) lead-in groove without music.") % why)
    else:
        f0, Q = fm["f"], fm["Q"]
        if f0 < 7.0:
            res.find("warn", tl("The resonance of the tonearm with the cartridge %s Hz is low (< 7 Hz): risk that record warps and shocks set the arm swinging. "
                                "Consider a lighter arm/headshell or a less compliant cartridge.") % num(f0, 1))
        elif f0 > 14.0:
            res.find("warn", tl("The resonance of the tonearm with the cartridge %s Hz is high (> 14 Hz): it is approaching audible bass. Consider a heavier arm/headshell or a more compliant cartridge.") % num(f0, 1))
        else:
            res.find("ok", tl("The resonance of the tonearm with the cartridge %s Hz (lateral, L+R) lies in the recommended band (8-12 Hz, tolerated 7-14 Hz).") % num(f0, 1))
        qtxt = (tl("Decay after the impact: ζ ≈ %s, Q ≈ %s (attenuation %s dB per cycle; −20 dB after %s s). ") % (num(fm["z"], 2), num(Q, 1), num(m["decay_db_per_cycle"], 1), num(m["decay20_s"], 2)))
        if Q <= Q_OK:
            res.find("ok", qtxt + tl("The tonearm with the cartridge is well damped - the resonance does not amplify low-frequency movements."))
        elif Q <= Q_WARN:
            res.find("info", qtxt + tl("The damping is medium; with a heavily warped record the resonance may amplify the low-frequency movement by about %s dB (≈ 20·log₁₀ Q).") % num(20 * np.log10(Q), 0))
        else:
            res.find("warn", qtxt + tl("The system is weakly damped (“rings”): at the resonance it amplifies the low-frequency movement (warp, shocks) by about %s dB (≈ "
                                       "20·log₁₀ Q) and after an impact it rings out for %s s.") % (num(20 * np.log10(Q), 0), num(m["settle_s"], 1)))
            res.actions.append(tl("Weak damping of the resonance (Q ≈ %s): if your tonearm has damping (silicone/oil damper, damping fluid), increase it and repeat "
                                  "the needle drop (target Q ≲ 2.5). Compare Q in the history - a measurement of a single needle drop varies when repeated, so treat "
                                  "a change smaller than ≈ 15 %% as noise.") % num(Q, 1))
        if exp:
            d = (f0 / exp - 1.0) * 100.0
            res.find("info", tl("Expected resonance from mass and compliance (Setup): %s Hz, measured %s Hz (%s %%)%s.") % (
                num(exp, 1), num(f0, 1), num(d, 0, True), tl(" - check the entered arm mass, cartridge mass and compliance") if abs(d) > 25 else ""))
        else:
            res.notes.append(("info", tl("To compare with the calculation enter the effective mass of the arm, the mass of the cartridge and the compliance in the Setup; "
                                         "from f₀ the total effective mass can also be estimated back (M = 1/((2π·f₀)²·C)).")))
        if "sv_db" in m:
            if m["sv_db"] <= -6.0:
                res.find("info", tl("The decay is predominantly LATERAL: L−R is %s dB below L+R. With correct channel phase this means that mainly the arm oscillates "
                                    "in the plane of the record; vertical resonance (L−R)%s.") % (num(abs(m["sv_db"]), 0), (tl(" comes out indicatively as %s Hz") % num(fsd["f"], 1)) if fsd else tl(" is too weak in this recording")))
            elif m["sv_db"] >= 6.0:
                res.find("info", tl("The decay is predominantly VERTICAL: L−R is %s dB above L+R (or one channel is wired out of phase - check the phase test).") % num(m["sv_db"], 0))
            else:
                res.find("info", tl("The decay contains both lateral and vertical movement (L−R is %s dB relative to L+R).") % num(m["sv_db"], 1, True))
    pd, rd = m["peak_diff_db"], m["rms_imp_diff_db"]
    if abs(pd) > 3.0 or abs(rd) > 3.0:
        res.find("info", tl("The channels differ in the impact: peak L − R = %s dB, RMS L − R = %s dB. The impact is random and depends on the direction of "
                            "the landing, so a single needle drop says nothing about balance or azimuth - take the difference seriously only if it repeats "
                            "over several needle drops (comparison in the history).") % (num(pd, 1, True), num(rd, 1, True)))
    else:
        res.find("ok", tl("The channels differ only slightly in the impact: peak L − R = %s dB, RMS L − R = %s dB.") % (num(pd, 1, True), num(rd, 1, True)))
    if m.get("t_contact") is not None:
        res.find("info", tl("Before the main impact there is a first touch (%s ms earlier, %s dB): the stylus first touched the surface and only then dropped into the groove - this is common when landing on the lead-in spiral.") % (
            num(m["dt_contact_ms"], 0), num(abs(m["contact_rel_db"]), 0)))
    if ns is not None:
        _noise_findings(res, ns)
    res.notes.append(("info", tl("What the needle drop does NOT tell: tracking force (VTF), VTA/SRA, azimuth and anti-skating cannot be determined from it (impacts "
                                 "are random; those settings are measured with the tracks of the test LP). Only the resonance of the tonearm with the cartridge "
                                 "(f₀, Q), the decay and whether the stylus settled cleanly can be reliably derived from it.")))
    if m["avail_s"] < 2.0:
        res.notes.append(("info", tl("Only %s s of recording is available after the impact - the decay of low frequencies is seen only partly; for a more precise f₀ and Q record 3-5 s after the needle drop.") % num(m["avail_s"], 2)))
    if m.get("noise_lf", 0) and fm and fm["A"] < 6 * m["noise_lf"]:
        res.notes.append(("warn", tl("The decay is only %s× above the noise of the low-frequency band - the estimate of f₀ and Q is less certain.") % num(fm["A"] / m["noise_lf"], 1)))
    res.spec_fmax = 100.0
    _plots(res, m, ns)
    return res


def _overlay(td, y, t_hp, fm):
    """Curve of the fit for drawing: the frequency and the damping are medians from fm, the amplitude and the phase are calculated linearly from the data in the middle window of the fit.
    Returns dict(t, fit, env, c) - env = envelope A·e^(−ζωt) (without the offset c)."""
    s0, e0 = t_hp + float(np.mean(FIT_START_S)), t_hp + float(np.mean(FIT_END_S))
    mm = (td >= s0) & (td <= min(e0, td[-1]))
    if mm.sum() < 24:
        return None
    w = 2.0 * np.pi * fm["f"]
    wd = w * np.sqrt(1.0 - fm["z"] ** 2)
    tr = td[mm] - td[mm][0]
    Z = np.exp(-fm["z"] * w * tr)
    cf, *_ = np.linalg.lstsq(np.column_stack([Z * np.cos(wd * tr), Z * np.sin(wd * tr), np.ones_like(tr)]), y[mm], rcond=None)
    t1 = np.linspace(td[mm][0], min(td[-1], t_hp + 1.5), 800)
    tr1 = t1 - td[mm][0]
    Z1 = np.exp(-fm["z"] * w * tr1)
    amp = float(np.hypot(cf[0], cf[1]))
    return dict(t=t1, fit=cf[0] * Z1 * np.cos(wd * tr1) + cf[1] * Z1 * np.sin(wd * tr1) + cf[2], env=amp * Z1, c=float(cf[2]))


# ---------------------------------------------------------------- charts
def _plots(res, m, ns=None):
    fs, t_hp = m["fs"], m["t_hp"]
    x = res.audio.x[:, :2]
    fm, fsd = m["fit_M"], m["fit_S"]
    td, M, S = m["td"], m["M"], m["S"]

    def draw_impact(ax):
        i0, i1 = int(max(0, (t_hp - 0.030) * fs)), int(min(len(x), (t_hp + 0.080) * fs))
        tt = (np.arange(i0, i1) / fs - t_hp) * 1000.0
        ax.plot(tt, x[i0:i1, 0], color=COL_L, lw=0.9, label=tl("L (peak %s dBFS)") % num(m["peak_L_db"], 1))
        ax.plot(tt, x[i0:i1, 1], color=COL_R, lw=0.9, ls="--", label=tl("R (peak %s dBFS)") % num(m["peak_R_db"], 1))
        if m.get("t_contact") is not None:
            ax.axvline((m["t_contact"] - t_hp) * 1000.0, color="#888888", lw=0.7, ls=":")
            ax.text((m["t_contact"] - t_hp) * 1000.0, ax.get_ylim()[1] * 0.92, tl(" first touch"), fontsize=6.5, color="#666666", va="top")
        for b in m["bounces"][:4]:
            ax.axvline(b["dt_ms"], color="#d98200", lw=0.7, ls=":")
        style_ax(ax, tl("Time from the main impact [ms]"), tl("Amplitude [FS]"))
        ax.legend(fontsize=7, loc="lower right")
    res.plots.append(PlotSpec(tl("Moment of the needle drop - L and R (unfiltered signal)"), draw_impact, height=1.05, signal="raw"))

    ov = _overlay(td, M, t_hp, fm) if fm else None

    def draw_ring(ax):
        m_ = (td >= t_hp - 0.05) & (td <= min(td[-1], t_hp + 1.5))
        ax.plot(td[m_] - t_hp, M[m_] * 1000.0, color=COL_L, lw=1.2, label=tl("L+R (lateral movement)"))
        ax.plot(td[m_] - t_hp, S[m_] * 1000.0, color=COL_S, lw=1.0, label=tl("L−R (vertical movement)"))
        if ov is not None:
            ax.plot(ov["t"] - t_hp, ov["fit"] * 1000.0, color=COL_K, lw=0.9, ls="--", label=tl("damped sine (f₀ %s Hz, Q %s)") % (num(fm["f"], 1), num(fm["Q"], 1)))
            ax.plot(ov["t"] - t_hp, (ov["env"] + ov["c"]) * 1000.0, color="#888888", lw=0.7, label=tl("envelope"))
            ax.plot(ov["t"] - t_hp, (-ov["env"] + ov["c"]) * 1000.0, color="#888888", lw=0.7)
        ax.axvspan(0.0, float(np.mean(FIT_START_S)), color="#bbbbbb", alpha=0.25, lw=0)
        style_ax(ax, tl("Time from the main impact [s]  (grey band = transient after the impact, not part of the fit)"), tl("Amplitude [‰ FS]"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Decay of the tonearm with the cartridge (band < %g Hz) and the resonance fit") % LF_HZ, draw_ring, height=1.5))

    def draw_env(ax):
        m_ = (td >= t_hp + 0.03) & (td <= min(td[-1], t_hp + 2.0))
        sos = signal.butter(3, [4.0 / (m["fd"] / 2.0), 20.0 / (m["fd"] / 2.0)], btype="band", output="sos")
        e = np.abs(signal.hilbert(signal.sosfiltfilt(sos, M)))
        ax.plot(td[m_] - t_hp, db(np.maximum(e[m_], 1e-9)), color=COL_L, lw=1.1, label=tl("envelope L+R (4-20 Hz)"))
        if np.isfinite(m.get("noise_lf", np.nan)):
            ax.axhline(float(db(m["noise_lf"])), color="#888888", lw=0.8, ls=":", label=tl("noise of the band < %g Hz") % LF_HZ)
        floor = float(db(m["noise_lf"])) if np.isfinite(m.get("noise_lf", np.nan)) else -100.0
        if ov is not None:
            ee = db(np.maximum(ov["env"], 1e-9))
            keep = ee >= floor - 12.0
            ax.plot((ov["t"] - t_hp)[keep], ee[keep], color=COL_K, lw=0.9, ls="--", label=tl("attenuation from the fit (%s dB per cycle)") % num(m["decay_db_per_cycle"], 1))
        ax.set_ylim(floor - 18.0, None)
        style_ax(ax, tl("Time from the main impact [s]"), tl("Envelope level [dBFS]"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Decay attenuation in dB (envelope L+R)"), draw_env, height=1.0))

    def draw_spec(ax):
        t_a = t_hp + 0.05
        t_b = min(td[-1], t_hp + 1.1)
        mm = (td >= t_a) & (td <= t_b)
        if mm.sum() < 32:
            ax.text(0.5, 0.5, tl("The recording after the impact is too short for a spectrum"), ha="center", transform=ax.transAxes, fontsize=8)
            return
        N = 1 << 14
        for y, col, nm in ((M, COL_L, "L+R"), (S, COL_S, "L−R")):
            v = y[mm] * np.hanning(mm.sum())
            Y = np.abs(np.fft.rfft(v, N)) / max(mm.sum(), 1)
            fr = np.fft.rfftfreq(N, 1.0 / m["fd"])
            k = (fr >= 1.0) & (fr <= LF_HZ)
            ax.plot(fr[k], db(np.maximum(Y[k], 1e-12)), color=col, lw=1.1, label=nm)
        if fm:
            ax.axvline(fm["f"], color=COL_K, lw=0.8, ls="--")
            ax.annotate(" f₀ %s Hz" % num(fm["f"], 1), xy=(fm["f"], 0.96), xycoords=("data", "axes fraction"), fontsize=7, va="top")
        ax.axvspan(8.0, 12.0, color="#2a9d57", alpha=0.08, lw=0)
        style_ax(ax, tl("Frequency [Hz]   (green band = recommended 8-12 Hz; spectral resolution ≈ 1 Hz for ~1 s of decay)"), tl("Level [dB]"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Spectrum of the decay after the impact (L+R and L−R)"), draw_spec, height=1.0))
    if ns is not None:
        _noise_plots(res, ns)


def _noise_plots(res, ns):
    nm, h = ns["nm"], ns["nm"]["hum"]
    f, P, df = nm["f"], nm["P"], nm["df"]

    def draw_noise_spec(ax):
        k = (f >= 10.0) & (f <= 20000.0)
        yl, yr = pdb(P[k, 0] * df), pdb(P[k, 1] * df)
        ax.semilogx(f[k], yl, color=COL_L, lw=0.7, label="L")
        ax.semilogx(f[k], yr, color=COL_R, lw=0.7, alpha=0.85, label="R")
        lo = float(np.percentile(np.concatenate([yl, yr]), 3)) - 6.0
        hi = float(max(np.max(yl), np.max(yr))) + 8.0
        ax.set_ylim(lo, hi)
        logfreq_axis(ax, 10.0, 20000.0)
        marks = sorted(h["comps"], key=lambda c: -max(v for v in c["lev_db"] if np.isfinite(v)))[:3] if h["detected"] else []
        for c in h["comps"]:
            if c["f"] <= 2000.0:
                ax.axvline(c["f"], color="#d1342f", lw=0.6, ls=(0, (2, 3)), alpha=0.7, zorder=0)
        for c in marks:
            lv = max(v for v in c["lev_db"] if np.isfinite(v))
            j = int(np.argmin(np.abs(f - c["f"])))
            ax.annotate(tl("%s Hz\n%s dBFS") % (num(c["f"], 0), num(lv, 1)), xy=(c["f"], float(max(pdb(P[j, 0] * df), pdb(P[j, 1] * df)))), xytext=(0, 12), textcoords="offset points",
                        fontsize=6.3, ha="center", color="#8a1f1b", arrowprops=dict(arrowstyle="-", lw=0.5, color="#8a1f1b"))
        for f_, l_, _p in nm["tones"]:
            j = int(np.argmin(np.abs(f - f_)))
            ax.plot([f_], [float(max(pdb(P[j, 0] * df), pdb(P[j, 1] * df))) + 3.0], marker="v", color="#7a4d00", ms=4, ls="none")
            ax.annotate("%s Hz" % num(f_, 0 if f_ >= 100 else 1), xy=(f_, float(max(pdb(P[j, 0] * df), pdb(P[j, 1] * df))) + 3.0), xytext=(0, 5), textcoords="offset points",
                        fontsize=6.0, ha="center", color="#7a4d00")
        if h["detected"]:
            ax.plot([], [], color="#d1342f", lw=0.8, ls=(0, (2, 3)), label=tl("multiples of %s Hz (hum)") % num(h["f_mains"], 1))
        style_ax(ax, tl("Frequency [Hz]   (silence %s-%s s, resolution %s Hz)") % (num(ns["t0"], 1), num(ns["t1"], 1), num(df, 2)), tl("Level in the FFT bin [dBFS]"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Spectrum of the silence before the stylus drop - chain noise and hum (raw signal; red lines = multiples of %s Hz)") % num(h["f_mains"], 1),
                              draw_noise_spec, height=1.4, signal="raw"))

    def draw_third(ax):
        fc, th = nm["fc"], nm["third_db"]
        ax.semilogx(fc, th[:, 0], "o-", color=COL_L, ms=2.6, lw=0.9, label=tl("L (total %s dBFS)") % num(nm["tot_db"][0], 1))
        ax.semilogx(fc, th[:, 1], "o-", color=COL_R, ms=2.6, lw=0.9, label=tl("R (total %s dBFS)") % num(nm["tot_db"][1], 1))
        logfreq_axis(ax, fc[0] * 0.9, fc[-1] * 1.1)
        style_ax(ax, tl("Centre frequency of the 1/3-octave band [Hz]"), tl("Level in the band [dBFS]"))
        ax.legend(fontsize=7, loc="upper right")
    res.plots.append(PlotSpec(tl("Noise in 1/3-octave bands (including hum; noise without hum: %s / %s dBFS, A-weighted %s / %s dBFS(A))") % (
        num(nm["res_db"][0], 1), num(nm["res_db"][1], 1), num(nm["resa_db"][0], 1), num(nm["resa_db"][1], 1)), draw_third, height=1.0, signal="raw"))
