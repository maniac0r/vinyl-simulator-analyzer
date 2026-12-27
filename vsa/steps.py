"""Stepped (“staircase”) sweeps: every frequency is held for ~1 s and then jumps to the next (Analogue Productions - Tracks 6, 7, 15).

The model of a continuous sweep (ridge.py) fails on such a signal: the amplitude is measured at a time when the tone is just not there (between steps, or
right after a jump), which creates false dips and a shift of the reference. Here, therefore, the “plateaus” - sections with a constant frequency - are found first
and the level is measured in the middle of every plateau. If the signal is not stepped (a continuous sweep), the function returns None and the original analysis is used.
"""
import numpy as np


def _ridge_frames(s, fs, T, hop_s, f_a, f_b, min_prom_db=15.0, chunk=160, min_frac=0.02):
    """The ridge (the strongest peak) in frames of length T. Returns arrays (t, f, prom_db)."""
    nper = int(max(64, round(T * fs)))
    nper += nper % 2
    hop = max(1, int(round(hop_s * fs)))
    nfr = (len(s) - nper) // hop + 1
    if nfr < 3:
        return np.array([]), np.array([]), np.array([])
    nfft = 1 << int(np.ceil(np.log2(nper * 2)))
    w = np.hanning(nper)
    k0 = max(1, int(np.floor(f_a * nfft / fs)))
    k1 = min(nfft // 2 - 2, int(np.ceil(f_b * nfft / fs)))
    if k1 - k0 < 6:
        return np.array([]), np.array([]), np.array([])
    # The neighbourhood of 8 bins outside the band serves for the test “a real narrow peak”: the peak must be clearly higher than its surroundings (±6 bins). A smooth “skirt”
    # of the leakage of a strong tone outside the band (e.g. 316 Hz when searching above 350 Hz) is thus not considered a tone.
    E = 8
    e0, e1 = max(0, k0 - E), min(nfft // 2, k1 + E)
    o0 = k0 - e0
    ar = np.arange(nper)[None, :]
    T_, F_, P_ = [], [], []
    for c0 in range(0, nfr, chunk):
        c1 = min(nfr, c0 + chunk)
        idx = np.arange(c0, c1)[:, None] * hop + ar
        XF = np.fft.rfft(s[idx] * w, nfft, axis=1)
        tot = np.sum(XF.real ** 2 + XF.imag ** 2, axis=1) + 1e-30      # total power of the frame (all frequencies)
        PE = (XF.real ** 2 + XF.imag ** 2)[:, e0:e1 + 1] + 1e-30
        P = PE[:, o0:o0 + (k1 - k0) + 1]
        kk = np.argmax(P, axis=1)
        rows = np.arange(P.shape[0])
        pk = P[rows, kk]
        prom = 10 * np.log10(pk / np.median(P, axis=1))
        ke = kk + o0
        lo_n = PE[rows, np.clip(ke - 6, 0, PE.shape[1] - 1)]
        hi_n = PE[rows, np.clip(ke + 6, 0, PE.shape[1] - 1)]
        narrow = (pk > 4.0 * lo_n) & (pk > 4.0 * hi_n)
        # The real tone of a stepped sweep is dominant in the frame (at least ~2 % of the total power). The mains hum of 50 Hz with a 1 kHz tone is tens of
        # dB weaker, so this test rules it out (otherwise it would pose as a long “plateau” in the lower band).
        near = np.zeros(len(rows))
        for dk in range(-3, 4):
            near += PE[rows, np.clip(ke + dk, 0, PE.shape[1] - 1)]
        dom = near > min_frac * tot
        ok = (prom >= min_prom_db) & narrow & dom & (kk > 0) & (kk < P.shape[1] - 1)
        if not np.any(ok):
            continue
        r, k = rows[ok], kk[ok]
        a, b, c = np.log(P[r, k - 1]), np.log(P[r, k]), np.log(P[r, k + 1])
        den = a - 2 * b + c
        okd = den < -1e-9
        dl = np.where(okd, 0.5 * (a - c) / np.where(okd, den, -1.0), 0.0)
        dl = np.clip(dl, -0.5, 0.5)
        T_.append((c0 + r) * hop / fs + 0.5 * nper / fs)
        F_.append((k0 + k + dl) * fs / nfft)
        P_.append(prom[ok])
    if not T_:
        return np.array([]), np.array([]), np.array([])
    return np.concatenate(T_), np.concatenate(F_), np.concatenate(P_)


def _group(t, f, w, max_gap=0.45):
    """Groups the points of the ridge into plateaus (a constant frequency within a tolerance). Returns a list of dicts(t0, t1, f, n)."""
    groups, cur = [], None

    def close():
        if cur is not None and len(cur["t"]) >= 3:
            groups.append(cur)

    for ti, fi, wi in zip(t, f, w):
        tol = max(0.012, 0.6 / (wi * fi))
        if cur is not None and (ti - cur["t"][-1]) < max_gap and abs(np.log(fi / np.median(cur["f"]))) < tol:
            cur["t"].append(ti)
            cur["f"].append(fi)
            continue
        close()
        cur = dict(t=[ti], f=[fi], w=wi)
    close()
    out = []
    for g in groups:
        tt, ff = np.array(g["t"]), np.array(g["f"])
        # the edge frames of a window that reaches into the neighbouring step have a shifted frequency - cut them off (keep the core of the plateau)
        med = np.median(ff)
        good = np.abs(np.log(ff / med)) < 0.005
        if np.sum(good) >= 3:
            ii = np.where(good)[0]
            a, b = ii[0], ii[-1]
            tt, ff = tt[a:b + 1], ff[a:b + 1]
        out.append(dict(t0=float(tt[0]), t1=float(tt[-1]), f=float(np.median(ff)), n=len(tt), tt=tt, ff=ff, w=g["w"]))
    return out


def _peak_present(s, fs, f, tc0, tc1):
    """Is there a clear peak at the frequency f in the section <tc0, tc1> [s] (≥ 12 dB above the surroundings)?"""
    a, b = int(round(tc0 * fs)), int(round(tc1 * fs))
    a = max(0, a)
    n = min(b, len(s)) - a
    if n < 64:
        return False
    w = np.hanning(n)
    nfft = 1 << int(np.ceil(np.log2(n * 4)))
    X = np.abs(np.fft.rfft(s[a:a + n] * w, nfft))
    df = fs / nfft
    k0 = int(round(f / df))
    half = int(round(1.2 * fs / n / df))                    # ±1.2 bin of the window
    if k0 + 3 * half + 2 >= len(X):
        return False
    pk = float(np.max(X[max(1, k0 - half):k0 + half + 1]))
    lo_k, hi_k = max(1, int(0.5 * f / df)), min(len(X) - 1, int(2.0 * f / df))
    ref = np.concatenate([X[lo_k:max(lo_k, k0 - 3 * half)], X[k0 + 3 * half:hi_k]])
    return bool(ref.size >= 8 and pk >= 4.0 * float(np.median(ref)))


def _fill_steps(s, fs, steps, f_lo, f_hi):
    """Adds the steps that cannot be reliably found by the ridge (below ~30 Hz a 0.3 s window is too short, even in the middle of a series) and extends the series
    to the end of the sweep.

    A stepped sweep is regular - every step lasts equally long and changes the frequency by the same ratio. From the found steps a grid is determined
    (ratio, duration, start) and the missing steps are calculated; a step is accepted only if there is a clear peak in the spectrum at its frequency.
    If the found steps are not regular (it is not a grid), the series is not changed."""
    if len(steps) < 6:
        return steps
    lf = np.log([q["f"] for q in steps])
    d = np.diff(lf)
    lr0 = float(np.median(d))
    if abs(lr0) < 0.03:
        return steps
    ok = d[(d / lr0 > 0.6) & (d / lr0 < 1.4)]
    if len(ok) < 4:
        return steps
    lr = float(np.median(ok))
    k = np.round((lf - lf[0]) / lr).astype(int)
    if len(set(k.tolist())) < len(k) - 1:
        return steps
    tc = np.array([0.5 * (q["tc0"] + q["tc1"]) for q in steps])
    sel = k > 0                                   # the first (longer) step has a different centre
    if np.sum(sel) < 5:
        return steps
    A = np.column_stack([np.ones(np.sum(sel)), k[sel]])
    (a0, dw), *_ = np.linalg.lstsq(A, tc[sel], rcond=None)
    if not (0.5 < dw < 2.5) or float(np.max(np.abs(tc[sel] - A @ np.array([a0, dw])))) > 0.2 * dw:
        return steps
    by_k = {}
    for q, kk in zip(steps, k):
        by_k.setdefault(int(kk), q)
    f0 = steps[0]["f"]
    T = len(s) / fs
    f_edge = f_lo * 0.92 if lr < 0 else f_hi * 1.08
    out = []
    k_last = max(by_k)
    kk = 0
    while True:
        f = f0 * np.exp(lr * kk)
        if (lr < 0 and f < f_edge) or (lr > 0 and f > f_edge):
            break
        if kk in by_k:
            out.append(by_k[kk])
        else:
            tcen = a0 + dw * kk
            tc0, tc1 = tcen - 0.32 * dw, tcen + 0.32 * dw
            if tc1 > T:
                break
            if _peak_present(s, fs, f, tc0, tc1):
                out.append(dict(f=float(f), t0=float(tcen - 0.5 * dw), t1=float(tcen + 0.5 * dw), tc0=float(tc0), tc1=float(tc1), n=0, extrapolated=True))
            elif kk > k_last:
                break
        kk += 1
        if kk > 400:
            break
    return out if len(out) >= len(steps) else steps


def detect_steps(s, fs, f_lo, f_hi, min_step_s=0.5, min_steps=6):
    """Finds the plateaus of a stepped sweep in a 1-D signal `s` (sampling `fs`).

    Returns dict(steps=[dict(f, t0, t1, tc0, tc1, n)], jump) - sorted by time - or None if the signal is not stepped.
    tc0..tc1 is the inner part of the plateau (without the edges with a jump) in which the level is measured."""
    fa, fb = max(2.0, f_lo / 1.3), min(0.49 * fs, f_hi * 1.15)
    T1, T2 = 0.30, 0.10
    groups = []
    n_pts = 0
    for T, lo_, hi_ in ((T1, fa, min(450.0, fb)), (T2, max(350.0, fa), fb)):
        if hi_ - lo_ < 20.0:
            continue
        t, f, _ = _ridge_frames(s, fs, T, T / 4, lo_, hi_)
        m = (f > f_lo / 1.25) & (f < f_hi * 1.25)
        t, f = t[m], f[m]
        n_pts += len(t)
        if len(t):
            groups += _group(t, f, np.full(len(t), T))        # every window is grouped separately (different frequency precisions)
    if n_pts < 3 * min_steps:
        return None
    groups.sort(key=lambda g: g["t0"])
    # join a neighbour after a common frequency (an interruption by a crackle)
    merged = []
    for g in groups:
        done = False
        for p in reversed(merged[-4:]):
            tol = max(0.012, 0.6 / (min(g["w"], p["w"]) * g["f"]), 0.003 * 1)
            if g["t0"] - p["t1"] < 0.6 and abs(np.log(g["f"] / p["f"])) < tol:
                p["t1"] = max(p["t1"], g["t1"])
                p["t0"] = min(p["t0"], g["t0"])
                p["tt"] = np.concatenate([p["tt"], g["tt"]])
                p["ff"] = np.concatenate([p["ff"], g["ff"]])
                p["n"] += g["n"]
                p["f"] = float(np.median(p["ff"]))
                p["w"] = min(p["w"], g["w"])
                done = True
                break
        if not done:
            merged.append(dict(g))
    steps = []
    for g in merged:
        d = g["t1"] - g["t0"] + 0.5 * g["w"]
        if d < min_step_s or g["n"] < 5:
            continue
        # a plateau must not drift (a continuous sweep would not break up into “steps” like this)
        sl = np.polyfit(g["tt"], np.log(g["ff"]), 1)[0]
        if abs(sl) * (g["t1"] - g["t0"]) > 0.012:
            continue
        dd = g["t1"] - g["t0"]
        steps.append(dict(f=g["f"], t0=g["t0"] - 0.25 * g["w"], t1=g["t1"] + 0.25 * g["w"], tc0=g["t0"] + 0.1 * dd, tc1=g["t1"] - 0.1 * dd, n=g["n"]))
    if len(steps) < min_steps:
        return None
    lf = np.log([q["f"] for q in steps])
    jumps = np.abs(np.diff(lf))
    if np.median(jumps) < 0.035:
        return None
    sgn = np.sign(np.diff(lf))
    if max(np.mean(sgn > 0), np.mean(sgn < 0)) < 0.8:
        return None
    steps = _fill_steps(s, fs, steps, f_lo, f_hi)
    span = steps[-1]["t1"] - steps[0]["t0"]
    cover = sum(q["t1"] - q["t0"] for q in steps) / max(span, 1e-9)
    if cover < 0.5:
        return None
    return dict(steps=steps, jump=float(np.median(jumps)), cover=float(cover), up=bool(lf[-1] > lf[0]))


def step_amplitudes(xd, fsd, steps):
    """Amplitudes (peak) L, R, S=(L+R)/2, D=(L−R)/2 in the middle of every plateau. Returns an array (n_steps, 4).

    The frequency of the tone on a plateau is NOT constant: speed variation (LP eccentricity, wow) changes it by ±0.3-0.5 %, at 20 kHz that is ±100 Hz.
    Measuring with one long FFT with a narrow band around the median frequency would therefore underestimate the level (with a long plateau by 6-10 dB, in the treble
    by up to 20 dB) and the result would depend on the phase of the variation. The plateau is therefore split into short sub-windows, in each the real peak is found
    (± 3 % from the median), its power is summed over ± 3 bins (after subtracting the noise from the surrounding bins) and the median of the windows is taken."""
    out = np.full((len(steps), 4), np.nan)
    for i, q in enumerate(steps):
        a, b = int(round(q["tc0"] * fsd)), int(round(q["tc1"] * fsd))
        a, b = max(a, 0), min(b, len(xd))
        n = b - a
        if n < 128:
            continue
        f = float(q["f"])
        Lf = int(round(min(max(6.0 / np.sqrt(f), 0.03), n / fsd) * fsd))
        Lf = max(128, Lf - Lf % 2)
        if Lf > n:
            Lf = n - n % 2
        hop = max(1, Lf // 2)
        starts = np.arange(a, b - Lf + 1, hop)
        if len(starts) == 0:
            starts = np.array([a])
        w = np.hanning(Lf)
        norm = Lf * np.sum(w ** 2)
        kc = f * Lf / fsd
        hr = max(3.0, 0.03 * kc)
        k_lo = max(4, int(np.floor(kc - hr)))
        k_hi = min(Lf // 2 - 5, int(np.ceil(kc + hr)))
        if k_hi <= k_lo:
            continue
        P = np.empty((len(starts), 4))
        for r, st0 in enumerate(starts):
            X = np.fft.rfft(xd[st0:st0 + Lf, :2] * w[:, None], axis=0)
            Y = (X[:, 0], X[:, 1], 0.5 * (X[:, 0] + X[:, 1]), 0.5 * (X[:, 0] - X[:, 1]))
            tot = np.abs(X[:, 0]) ** 2 + np.abs(X[:, 1]) ** 2
            kp = k_lo + int(np.argmax(tot[k_lo:k_hi + 1]))
            k0, k1 = max(1, kp - 3), min(len(tot) - 1, kp + 3)
            nb = np.r_[max(1, kp - 24):max(1, kp - 8), kp + 9:min(len(tot) - 1, kp + 25)]
            for j, Yc in enumerate(Y):
                pw = np.abs(Yc) ** 2
                p_in = float(np.sum(pw[k0:k1 + 1]))
                if len(nb) >= 8:
                    p_in = max(p_in - (k1 - k0 + 1) * float(np.median(pw[nb])) / np.log(2.0), 1e-3 * p_in)
                P[r, j] = p_in
        out[i] = 2.0 * np.sqrt(np.median(P, axis=0) / norm)
    return out
