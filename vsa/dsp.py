"""Common DSP helpers."""
import numpy as np
from scipy import signal

EPS = 1e-12


def db(x):
    """Amplitude -> dB."""
    return 20.0 * np.log10(np.maximum(np.abs(x), EPS))


def pdb(p):
    """Power -> dB."""
    return 10.0 * np.log10(np.maximum(p, 1e-24))


def dbfs_rms(amp_peak):
    """Peak amplitude of a sinusoid -> dBFS RMS."""
    return db(np.asarray(amp_peak) / np.sqrt(2.0))


# ------------------------------------------------------------------ basics
def decimate_to(x, fs, target):
    """Decimation by an integer factor so that the resulting fs >= target. Returns (y float64, fs_new)."""
    q = int(fs // target)
    x = np.asarray(x)
    if q <= 1:
        return x.astype(np.float64), float(fs)
    y = signal.resample_poly(x.astype(np.float64), 1, q, axis=0)
    return y, fs / q


def active_segment(x, fs, drop_db=12.0, margin_s=0.3, min_s=1.0, frame_s=0.02, bridge_s=0.25):
    """Finds the longest continuous section with a signal. Returns (i0, i1) in samples of the original fs."""
    x2 = x if x.ndim == 2 else x[:, None]
    n = max(1, int(frame_s * fs))
    m = len(x2) // n
    if m < 5:
        return 0, len(x2)
    r = x2[:m * n].reshape(m, n, -1)
    env = np.sqrt(np.einsum("ijk,ijk->i", r, r).astype(np.float64) / (n * r.shape[2]))
    ref = np.percentile(env, 90)
    if ref <= 0:
        return 0, len(x2)
    act = env > ref * 10 ** (-drop_db / 20.0)
    idx = np.flatnonzero(act)
    if idx.size == 0:
        return 0, len(x2)
    gap = max(1, int(bridge_s / frame_s))
    runs = np.split(idx, np.flatnonzero(np.diff(idx) > gap) + 1)
    best = max(runs, key=len)
    a, b = int(best[0]), int(best[-1]) + 1
    i0, i1 = int(a * n + margin_s * fs), int(b * n - margin_s * fs)
    if i1 - i0 < min_s * fs:
        i0, i1 = a * n, b * n
    return i0, i1


def bandpass(x, fs, lo, hi, order=4):
    """Zero-phase Butterworth. lo/hi can be None."""
    nyq = fs / 2.0
    if hi is not None:
        hi = min(hi, 0.98 * nyq)
    if lo is not None and hi is not None:
        sos = signal.butter(order, [lo / nyq, hi / nyq], btype="band", output="sos")
    elif lo is not None:
        sos = signal.butter(order, lo / nyq, btype="high", output="sos")
    else:
        sos = signal.butter(order, hi / nyq, btype="low", output="sos")
    return signal.sosfiltfilt(sos, x, axis=0)


def peak_freq(x, fs, f_lo, f_hi):
    """Frequency of the strongest component in [f_lo, f_hi] (Blackman-Harris, parabolic interpolation)."""
    n = len(x)
    w = signal.windows.blackmanharris(n)
    nfft = 1 << int(np.ceil(np.log2(n * 2)))
    X = np.abs(np.fft.rfft((x - np.mean(x)) * w, nfft))
    k0 = max(1, int(f_lo * nfft / fs))
    k1 = min(len(X) - 2, int(np.ceil(f_hi * nfft / fs)))
    if k1 <= k0:
        return 0.5 * (f_lo + f_hi)
    k = k0 + int(np.argmax(X[k0:k1 + 1]))
    a, b, c = np.log(X[k - 1] + EPS), np.log(X[k] + EPS), np.log(X[k + 1] + EPS)
    den = a - 2 * b + c
    d = 0.5 * (a - c) / den if abs(den) > 1e-12 else 0.0
    return (k + d) * fs / nfft


def inst_freq(x, fs, f_lo, f_hi, order=4):
    """Instantaneous frequency from the analytic signal. Returns (f_inst[n-1], amp[n-1], phase[n])."""
    bp = bandpass(x, fs, f_lo, f_hi, order)
    z = signal.hilbert(bp)
    ph = np.unwrap(np.angle(z))
    f = np.diff(ph) * fs / (2 * np.pi)
    return f, np.abs(z)[1:], ph


def phase_slope_freq(ph, fs, trim=0.05):
    """Mean frequency from a linear regression of the phase (accuracy of the order of ppm)."""
    n = len(ph)
    a, b = int(n * trim), int(n * (1 - trim))
    t = np.arange(a, b) / fs
    p = ph[a:b]
    tm, pm = t.mean(), p.mean()
    slope = np.sum((t - tm) * (p - pm)) / np.sum((t - tm) ** 2)
    return slope / (2 * np.pi)


def tone_amp(x, fs, f, trim_win=True):
    """Complex (peak) amplitude of a sinusoid at the frequency f; x (n,) or (n,ch)."""
    x2 = x if x.ndim == 2 else x[:, None]
    n = len(x2)
    w = np.hanning(n) if trim_win else np.ones(n)
    e = np.exp(-2j * np.pi * f * np.arange(n) / fs) * w
    return 2.0 * (e @ x2) / np.sum(w)


def welch_psd(x, fs, nperseg, overlap=0.5, window="blackmanharris"):
    nperseg = int(min(nperseg, len(x)))
    f, p = signal.welch(x, fs, window=window, nperseg=nperseg,
                        noverlap=int(nperseg * overlap), scaling="density", axis=0)
    return f, p


def band_power(f, psd, lo, hi):
    """Integral of the PSD over the band [lo, hi) -> power."""
    m = (f >= lo) & (f < hi)
    if not np.any(m):
        return 0.0
    df = f[1] - f[0]
    return float(np.sum(psd[m]) * df)


def third_octave_centers(fmin=25.0, fmax=20000.0):
    k = np.arange(-16, 14)
    fc = 1000.0 * 2.0 ** (k / 3.0)
    return fc[(fc >= fmin * 0.99) & (fc <= fmax * 1.01)]


def third_octave_levels(f, psd, centers):
    out = np.zeros(len(centers))
    for i, fc in enumerate(centers):
        out[i] = band_power(f, psd, fc * 2 ** (-1 / 6), fc * 2 ** (1 / 6))
    return out


def a_weighting_sos(fs):
    f1, f2, f3, f4 = 20.598997, 107.65265, 737.86223, 12194.217
    z = np.zeros(4)
    p = -2 * np.pi * np.array([f1, f1, f4, f4, f2, f3])
    zd, pd_, kd = signal.bilinear_zpk(z, p, 1.0, fs)
    sos = signal.zpk2sos(zd, pd_, kd)
    _, h = signal.sosfreqz(sos, worN=[2 * np.pi * 1000.0 / fs])
    sos[0, :3] /= abs(h[0])
    return sos


def smooth_octave_log(freqs, y_db, frac=1 / 6.0):
    """Smoothing of a curve on a log axis (moving average ± frac of an octave), freqs rising."""
    lf = np.log2(freqs)
    out = np.empty_like(y_db)
    for i in range(len(freqs)):
        m = np.abs(lf - lf[i]) <= frac / 2.0
        out[i] = np.mean(y_db[m])
    return out


def frame_tone_track(x, fs, f0, win_s=0.1, hop_s=0.05, search=0.03, poly=3):
    """Frame analysis of a tone: amplitude, frequency and THD+N for each frame - resistant to speed variation.

    The phase of the fundamental is tracked in each frame by a polynomial (degree `poly`) from the analytic signal, so slow
    variation of the rotation speed (wow, LP eccentricity) is NOT counted as distortion. The remainder after subtracting the fundamental
    (harmonics + groove noise) gives the THD+N. x is (n,) or (n,ch), already band-pass filtered.
    Returns a dict with the arrays t, amp, f, thdn (n_frames, ch).
    """
    x2 = x if x.ndim == 2 else x[:, None]
    N = int(round(win_s * fs))
    H = int(round(hop_s * fs))
    nfr = max(0, (len(x2) - N) // H + 1)
    nch = x2.shape[1]
    bp = bandpass(x2, fs, f0 * 0.8, f0 * 1.2, order=3)
    th = np.unwrap(np.angle(signal.hilbert(bp, axis=0)), axis=0)
    tt = (np.arange(N) - 0.5 * N) / fs
    amp = np.zeros((nfr, nch))
    fr = np.zeros((nfr, nch))
    thdn = np.zeros((nfr, nch))
    t = (np.arange(nfr) * H + N / 2.0) / fs
    for i in range(nfr):
        seg = x2[i * H:i * H + N]
        for c in range(nch):
            s = seg[:, c]
            cf = np.polyfit(tt, th[i * H:i * H + N, c], poly)
            thf = np.polyval(cf, tt)
            A = np.column_stack([np.cos(thf), np.sin(thf), np.ones(N)])
            coef, *_ = np.linalg.lstsq(A, s, rcond=None)
            resid = s - A @ coef
            a_pk = float(np.hypot(coef[0], coef[1]))
            amp[i, c] = a_pk
            fr[i, c] = float(np.polyval(np.polyder(cf), 0.0)) / (2 * np.pi)
            thdn[i, c] = float(np.sqrt(np.mean(resid ** 2))) / max(a_pk / np.sqrt(2.0), EPS)
    return {"t": t, "amp": amp, "f": fr, "thdn": thdn}


def wrap_deg(a):
    """Wraps an angle into (-180, 180]."""
    return (np.asarray(a) + 180.0) % 360.0 - 180.0
