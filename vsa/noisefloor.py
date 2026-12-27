"""Noise and hum of the recording chain from the silence before the needle drop (since 0.9.5).

While the stylus still hangs in the air, the recording contains only the electrical noise of the chain (the cartridge as a source, the cable, the phono preamp, the ADC) and any mains
hum. This module:
  1. finds in the section before the impact the longest QUIET section (without a click of the lift, a touch of a hand etc.),
  2. makes a fine spectrum (Welch) separately for L and R,
  3. finds the hum - lines at multiples of the mains frequency (50/60 Hz) - and measures their power above the surrounding noise,
  4. from the total noise 20 Hz - 20 kHz calculates the “noise without hum” (the power of the hum is left out of it) and also the A-weighted one,
  5. also finds any other tonal lines (e.g. a switched-mode power supply) outside the hum.

The levels are in dBFS (RMS): they depend on the input gain. The distance of the hum and the noise from the reference level of the recording is therefore expressed by `snr_ref`.
UI-independent functions: `quiet_segment`, `measure`. Nothing is filtered - the hum is only measured and marked.
"""
from .i18n import tl
import numpy as np
from scipy import signal, ndimage

from .dsp import decimate_to, third_octave_centers, third_octave_levels, pdb

NF_MIN_S = 1.5              # at least this many seconds of quiet silence for the analysis
NF_MAX_S = 12.0             # at most this many seconds (the last ones before the impact) are analysed
NF_START_S = 0.3            # the start of the recording (recording run-in) is left out
NF_GUARD_S = 0.3            # right before the impact (the arm, the first contact) is left out
NF_BLOCK_S = 0.25           # length of a block for judging the quiet
NF_QUIET_DB = 3.0           # a block is quiet if it has at most this many dB more energy than the 20th percentile of the blocks
BAND = (20.0, 20000.0)      # noise band
HUM_FMAX = 2000.0           # the hum is searched for up to this frequency
HUM_PROM_DB = 6.0           # a line is hum if in its band it is at least this many dB above the surrounding noise
TONE_PROM_DB = 12.0         # other tonal lines: at least this many dB above the noise
REF_DBFS = -20.0            # assumption: a 5 cm/s reference tone gives ≈ −20 dBFS RMS (a typical input setting)
HUM_OK_DB, HUM_WARN_DB = 70.0, 55.0         # distance of the hum from the reference: ≥ 70 dB negligible, < 55 dB disturbing
NOISE_OK_DB, NOISE_WARN_DB = 75.0, 65.0     # distance of the A-weighted noise: ≥ 75 dB does not exceed the groove noise of the LP, < 65 dB masks it


def db20(v):
    return 20.0 * np.log10(max(float(v), 1e-12))


def a_weight_db(f):
    """A-weighting (IEC 61672) in dB at the frequencies f [Hz]."""
    f = np.asarray(f, dtype=np.float64)
    f2 = f * f
    ra = (12194.0 ** 2 * f2 * f2) / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194.0 ** 2))
    return 20.0 * np.log10(np.maximum(ra, 1e-30)) + 2.0


# ---------------------------------------------------------------- quiet section
def quiet_segment(x, fs, i_lo, i_hi, min_s=NF_MIN_S, max_s=NF_MAX_S):
    """The longest quiet section in [i_lo, i_hi) samples (with the same length the later one). Returns dict(a, b, dropped=[(a, b)…], run_s, span_s) or
    dict(reason=…, span_s=…) if there is not enough quiet recording. `dropped` = non-quiet blocks before the selected section (within the searched range)."""
    i_lo, i_hi = int(max(0, i_lo)), int(min(len(x), i_hi))
    span_s = max(0.0, (i_hi - i_lo) / fs)
    nb_len = int(NF_BLOCK_S * fs)
    if span_s < min_s or nb_len < 16:
        return dict(reason=tl("the silence before the impact lasts only %.1f s (at least %.1f s are needed)") % (span_s, min_s), span_s=span_s)
    y = np.asarray(x[i_lo:i_hi, :2], dtype=np.float64)
    y = signal.sosfiltfilt(signal.butter(2, 10.0 / (fs / 2.0), btype="high", output="sos"), y, axis=0)      # without the DC component and drift
    nb = len(y) // nb_len
    p = np.mean(y[:nb * nb_len].reshape(nb, nb_len, -1) ** 2, axis=(1, 2))
    ref = float(np.percentile(p, 20))
    ok = p <= max(ref, 1e-20) * 10 ** (NF_QUIET_DB / 10.0)
    runs, j = [], 0
    while j < nb:
        if ok[j]:
            k = j
            while k + 1 < nb and ok[k + 1]:
                k += 1
            runs.append((j, k + 1))
            j = k + 1
        else:
            j += 1
    if not runs:
        return dict(reason=tl("there is no quiet section in the silence before the impact"), span_s=span_s)
    j0, j1 = max(runs, key=lambda r: ((r[1] - r[0]), r[0]))
    a, b = i_lo + j0 * nb_len, i_lo + j1 * nb_len
    if b - a > max_s * fs:
        a = int(b - max_s * fs)
    if (b - a) / fs < min_s:
        return dict(reason=tl("the longest quiet section before the impact is %.1f s (at least %.1f s are needed)") % ((b - a) / fs, min_s), span_s=span_s)
    dropped = []
    for q in range(nb):
        qa, qb = i_lo + q * nb_len, i_lo + (q + 1) * nb_len
        if not ok[q] and qb <= a:
            if dropped and dropped[-1][1] == qa:
                dropped[-1] = (dropped[-1][0], qb)
            else:
                dropped.append((qa, qb))
    return dict(a=int(a), b=int(b), dropped=dropped, run_s=(b - a) / fs, span_s=span_s)


# ---------------------------------------------------------------- spectrum and hum
def _band_idx(f, lo, hi):
    return np.flatnonzero((f >= lo) & (f <= hi))


def _peak_near(f, p, center, half):
    """Index of the bin with the greatest power within ±half [Hz] around center and a parabolic correction of the frequency."""
    idx = _band_idx(f, center - half, center + half)
    if idx.size == 0:
        return None, None
    j = int(idx[np.argmax(p[idx])])
    fj = float(f[j])
    if 0 < j < len(p) - 1 and p[j - 1] > 0 and p[j + 1] > 0 and p[j] > 0:
        a_, b_, c_ = np.log(p[j - 1]), np.log(p[j]), np.log(p[j + 1])
        den = a_ - 2 * b_ + c_
        if den < 0:
            fj += 0.5 * (a_ - c_) / den * (f[1] - f[0])
    return j, fj


def measure(xq, fs, mains=50.0):
    """Noise and hum from the quiet section `xq` (n, 2), `fs` = real sampling rate, `mains` = real mains frequency [Hz].

    Returns a dict:
      dur, fs, df, f (frequencies), P (n_f, 2) power density [FS²/Hz], P_clean (without hum),
      tot_db[2] total noise 20 Hz-20 kHz [dBFS], res_db[2] noise without hum, resa_db[2] A-weighted noise without hum, tota_db[2] A-weighted total,
      hum = dict(f_mains, nominal, comps=[dict(k, f, lev_db[2], prom_db[2], present)], total_db[2] | None, n, dominant),
      tones=[(f, lev_db, prom_db)] - tonal lines outside the hum,
      fc, third_db (n_fc, 2) - 1/3-octave levels including the hum.
    """
    x = np.asarray(xq, dtype=np.float64)[:, :2]
    x = x - x.mean(axis=0, keepdims=True)
    xd, fsd = decimate_to(x, fs, 48000.0)
    dur = len(xd) / fsd
    nper = int(min(len(xd), max(0.4 * fsd, fsd * min(2.0, dur / 2.0))))
    f, P = signal.welch(xd, fsd, window="hann", nperseg=nper, noverlap=nper // 2, axis=0, scaling="density")
    df = float(f[1] - f[0])
    Pm = P.mean(axis=1)
    hw = max(1.0, 3.0 * df)                                   # half-width of the band of a line [Hz]
    flank = hw + max(8.0, 4.0 * df)

    # --- exact mains frequency from the first harmonics
    ests = []
    for k in range(1, 7):
        c = k * mains
        j, fj = _peak_near(f, Pm, c, max(0.6, 0.012 * c))
        if j is None:
            continue
        fl = np.concatenate([P[_band_idx(f, fj - flank, fj - hw), :].mean(axis=1), P[_band_idx(f, fj + hw, fj + flank), :].mean(axis=1)])
        floor = float(np.median(fl)) if fl.size else 0.0
        if floor > 0 and Pm[j] > floor * 10 ** (HUM_PROM_DB / 10.0):
            ests.append(fj / k)
    f_m = float(np.median(ests)) if ests else float(mains)

    comps = []
    P_clean = P.copy()
    kmax = int(HUM_FMAX // f_m)
    for k in range(1, kmax + 1):
        c = k * f_m
        j, fj = _peak_near(f, Pm, c, max(0.5, 0.004 * c))
        if j is None:
            continue
        band = _band_idx(f, fj - hw, fj + hw)
        fl_idx = np.concatenate([_band_idx(f, fj - flank, fj - hw - df), _band_idx(f, fj + hw + df, fj + flank)])
        if band.size == 0 or fl_idx.size < 4:
            continue
        lev, prom, present, floors = [], [], [], []
        for ch in range(P.shape[1]):
            floor = float(np.median(P[fl_idx, ch]))
            tot = float(np.sum(P[band, ch]) * df)
            exc = tot - floor * band.size * df
            pr = 10.0 * np.log10(max(tot, 1e-30) / max(floor * band.size * df, 1e-30))
            ok_ = exc > 0 and pr >= HUM_PROM_DB
            lev.append(float(pdb(exc)) if exc > 0 else float("-inf"))
            prom.append(float(pr))
            present.append(bool(ok_))
            floors.append(floor)
        if any(present):
            comps.append(dict(k=k, f=float(fj), lev_db=lev, prom_db=prom, present=present, floor=floors, band=(int(band[0]), int(band[-1]))))
            for ch in range(P.shape[1]):
                if present[ch]:
                    P_clean[band, ch] = np.minimum(P[band, ch], floors[ch])
    hum_tot = None
    if comps:
        hum_tot = []
        for ch in range(P.shape[1]):
            pw = sum(10 ** (c["lev_db"][ch] / 10.0) for c in comps if c["present"][ch] and np.isfinite(c["lev_db"][ch]))
            hum_tot.append(float(pdb(pw)) if pw > 0 else float("-inf"))
    dominant = max(comps, key=lambda c: max(v for v in c["lev_db"] if np.isfinite(v)) if any(np.isfinite(v) for v in c["lev_db"]) else -1e9) if comps else None

    sel = _band_idx(f, BAND[0], min(BAND[1], f[-1]))
    aw = 10 ** (a_weight_db(f[sel]) / 10.0)
    tot = np.sum(P[sel], axis=0) * df
    res = np.sum(P_clean[sel], axis=0) * df
    tota = np.sum(P[sel] * aw[:, None], axis=0) * df
    resa = np.sum(P_clean[sel] * aw[:, None], axis=0) * df

    # --- other tonal lines outside the hum
    tones = []
    try:
        Pmx = P.max(axis=1)                                      # a line in either channel
        size = int(max(41, 400.0 / df)) | 1
        flo = ndimage.median_filter(Pmx, size=size, mode="nearest")
        ratio = Pmx / np.maximum(flo, 1e-30)
        pk, _ = signal.find_peaks(ratio, height=10 ** (TONE_PROM_DB / 10.0), distance=max(1, int(3.0 / df)))
        for j in pk:
            fj = float(f[j])
            if fj < BAND[0] or fj > BAND[1]:
                continue
            k = fj / f_m
            if abs(k - round(k)) * f_m < max(1.5, hw) and round(k) >= 1:
                continue                                             # that is hum (or its harmonic)
            lo_, hi_ = max(0, j - 3), min(len(f) - 1, j + 3)
            exc = float(np.sum(Pmx[lo_:hi_ + 1] - flo[lo_:hi_ + 1]) * df)
            if exc > 0:
                tones.append((fj, float(pdb(exc)), float(10 * np.log10(ratio[j]))))
        tones.sort(key=lambda t: -t[1])
    except Exception:
        tones = []

    fc = third_octave_centers(BAND[0], min(BAND[1], 0.45 * fsd))
    third = np.column_stack([pdb(third_octave_levels(f, P[:, ch], fc)) for ch in range(P.shape[1])])
    return dict(dur=float(dur), fs=float(fsd), df=df, nper=nper, f=f, P=P, P_clean=P_clean,
                tot_db=[float(pdb(v)) for v in tot], res_db=[float(pdb(v)) for v in res],
                tota_db=[float(pdb(v)) for v in tota], resa_db=[float(pdb(v)) for v in resa],
                hum=dict(f_mains=f_m, nominal=float(mains), comps=comps, total_db=hum_tot, n=len(comps), dominant=dominant, detected=bool(comps), from_harm=bool(ests)),
                tones=tones[:3], fc=fc, third_db=third)


def snr_ref(level_dbfs, ref_dbfs=REF_DBFS):
    """Distance of the level from the reference level of the recording [dB] (positive = below the reference)."""
    return float(ref_dbfs - level_dbfs)
