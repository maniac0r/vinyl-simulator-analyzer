"""Estimate of the course of a sweep (frequency over time) from a short-time spectrum.

Instead of the instantaneous frequency of the whole signal (the Hilbert transform), which falls apart with hum, rumble and noise,
we look in the spectrogram for a “ridge” - the strongest narrow peak in every time frame - and fit a sweep model
(logarithmic or linear) through the points robustly (RANSAC). Points outside the model (50/100 Hz hum, rumble, impacts,
crackle) are thus ignored.
"""
import numpy as np
from scipy import signal


def ridge_points(s, fs, f_lo, f_hi, dur_guess, min_prom_db=12.0, t_offset=0.0):
    """Returns (t, f, w): the points of the ridge (time [s], frequency [Hz], window index) from several window lengths."""
    ln_ratio = max(0.3, np.log(max(f_hi, f_lo * 1.01) / f_lo))
    dur_guess = max(3.0, dur_guess)
    cand = []
    for f in (f_lo * 1.2, np.sqrt(f_lo * f_hi), f_hi * 0.8):
        r = f * ln_ratio / dur_guess
        T = float(np.clip(1.0 / np.sqrt(max(r, 1e-3)), 0.004, 0.8))
        if not any(0.7 < T / c < 1.4 for c in cand):
            cand.append(T)
    T_all, F_all, W_all = [], [], []
    fa, fb = max(1.0, f_lo / 1.3), min(0.49 * fs, f_hi * 1.15)
    for wi, T in enumerate(cand):
        nper = int(max(64, round(T * fs)))
        nper += nper % 2
        hop = max(1, nper // 4)
        if len(s) < 2 * nper:
            continue
        nfft = 1 << int(np.ceil(np.log2(nper * 2)))
        f, t, Z = signal.stft(s, fs, window="hann", nperseg=nper, noverlap=nper - hop, nfft=nfft,
                              boundary=None, padded=False)
        k0, k1 = max(1, int(np.floor(fa * nfft / fs))), min(len(f) - 2, int(np.ceil(fb * nfft / fs)))
        if k1 - k0 < 6:
            continue
        P = np.abs(Z[k0:k1 + 1]) ** 2 + 1e-30
        kk = np.argmax(P, axis=0)
        cols = np.arange(P.shape[1])
        pk = P[kk, cols]
        med = np.median(P, axis=0)
        prom = 10 * np.log10(pk / med)
        ok = (prom >= min_prom_db) & (kk > 0) & (kk < P.shape[0] - 1)
        if not np.any(ok):
            continue
        kk, cols, pk = kk[ok], cols[ok], pk[ok]
        a = 10 * np.log10(P[kk - 1, cols])
        b = 10 * np.log10(pk)
        c = 10 * np.log10(P[kk + 1, cols])
        den = a - 2 * b + c
        okd = np.abs(den) > 1e-9
        dlt = np.where(okd, 0.5 * (a - c) / np.where(okd, den, 1.0), 0.0)
        dlt = np.clip(dlt, -0.5, 0.5)
        fr = (k0 + kk + dlt) * fs / nfft
        T_all.append(t[cols] + t_offset)
        F_all.append(fr)
        W_all.append(np.full(len(cols), T))
    if not T_all:
        return np.array([]), np.array([]), np.array([])
    return np.concatenate(T_all), np.concatenate(F_all), np.concatenate(W_all)


def _fit_models(t, f, w, tol, rng):
    """RANSAC for both the log and the linear model. Returns a list of (kind, coef, inlier_mask)."""
    out = []
    n = len(t)
    span = np.ptp(t)
    for kind in ("log", "linear"):
        y = np.log(f) if kind == "log" else f
        best, best_n = None, -1
        for _ in range(400):
            i, j = rng.integers(0, n, 2)
            if abs(t[i] - t[j]) < 0.25 * span:
                continue
            b = (y[j] - y[i]) / (t[j] - t[i])
            a = y[i] - b * t[i]
            pred = np.exp(a + b * t) if kind == "log" else a + b * t
            ok = np.abs(pred / f - 1.0) < tol
            if kind == "linear" and b == 0:
                continue
            c = int(ok.sum())
            if c > best_n:
                best, best_n = ok, c
        if best is None or best_n < 12:
            continue
        # refinement by the least squares method on the inner points (iteratively)
        ok = best
        for _ in range(6):
            if ok.sum() < 8:
                break
            c = np.polyfit(t[ok], y[ok], 1)
            pred = np.exp(np.polyval(c, t)) if kind == "log" else np.polyval(c, t)
            r = pred / f - 1.0
            sig = 1.4826 * np.median(np.abs(r[ok] - np.median(r[ok]))) + 1e-9
            new = np.abs(r) < max(3.0 * sig, 0.004)
            if np.array_equal(new, ok) or new.sum() < 8:
                break
            ok = new
        c = np.polyfit(t[ok], y[ok], 1)
        pred = np.exp(np.polyval(c, t[ok])) if kind == "log" else np.polyval(c, t[ok])
        rms = float(np.sqrt(np.mean((pred / f[ok] - 1.0) ** 2)))
        out.append((kind, c, ok, rms))
    return out


def estimate_sweep_law(s, fs, f_lo, f_hi, dur_guess, t_offset=0.0, seed=1):
    """Finds the law of the sweep. Returns dict (kind, f_of_t, t_of_f, rate, rms, up, n_inl, pts) or None if no sweep was found."""
    t, f, w = ridge_points(s, fs, f_lo, f_hi, dur_guess, t_offset=t_offset)
    if len(t) < 20:
        return None
    # only points in the expected band
    m = (f > f_lo / 1.2) & (f < f_hi * 1.2)
    t, f, w = t[m], f[m], w[m]
    if len(t) < 20:
        return None
    rng = np.random.default_rng(seed)
    fits = _fit_models(t, f, w, 0.08, rng)
    if not fits:
        return None
    # second round: of the points keep those whose window corresponds to the local speed of the sweep
    kind, c, ok, rms = max(fits, key=lambda q: (int(q[2].sum()) * (1.0 if q[0] == "log" else 0.98)))
    b = c[0]
    ff = np.exp(np.polyval(c, t)) if kind == "log" else np.polyval(c, t)
    rate = ff * abs(b) if kind == "log" else abs(b) * np.ones_like(ff)
    Topt = 1.0 / np.sqrt(np.maximum(rate, 1e-3))
    good = (w / Topt > 0.4) & (w / Topt < 2.5)
    if good.sum() >= 20:
        fits2 = _fit_models(t[good], f[good], w[good], 0.05, rng)
        if fits2:
            kind2, c2, ok2, rms2 = max(fits2, key=lambda q: (int(q[2].sum()) * (1.0 if q[0] == "log" else 0.98)))
            idx = np.flatnonzero(good)
            full = np.zeros(len(t), bool)
            full[idx[ok2]] = True
            kind, c, ok, rms = kind2, c2, full, rms2
    n_inl = int(ok.sum())
    if n_inl < 12:
        return None
    b, a = c[0], c[1]
    if abs(b) < 1e-12:
        return None
    if kind == "log":
        law = dict(kind="log", f_of_t=lambda x, a=a, b=b: np.exp(a + b * np.asarray(x)),
                   t_of_f=lambda y, a=a, b=b: (np.log(np.asarray(y)) - a) / b,
                   rate=lambda y, tt=None, b=b: np.asarray(y, float) * abs(b))
    else:
        law = dict(kind="linear", f_of_t=lambda x, a=a, b=b: a + b * np.asarray(x),
                   t_of_f=lambda y, a=a, b=b: (np.asarray(y) - a) / b,
                   rate=lambda y, tt=None, b=b: abs(b) * np.ones_like(np.asarray(y, float)))
    law.update(rms=float(rms), up=bool(b > 0), n_inl=n_inl, n_pts=int(len(t)),
               pts=(t[ok], f[ok]), pts_all=(t, f), t_cover=(float(t[ok].min()), float(t[ok].max())),
               f_cover=(float(f[ok].min()), float(f[ok].max())))
    return law
