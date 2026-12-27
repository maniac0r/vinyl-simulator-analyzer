"""Generator of synthetic test WAV files (24 bit) with KNOWN imperfections.

It serves for self-testing the analyzers (tests/run_selftest.py) - the values that we put into the signals must be found again by the application.
Usage:  python tools/make_test_wavs.py output_directory
"""
import os
import sys
import numpy as np
from scipy import signal

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vsa.wavio import write_wav24   # noqa: E402

RNG = np.random.default_rng(12345)


def _pad(x, fs, sec=2.0, noise=3e-5):
    z = RNG.normal(0, noise, (int(sec * fs), 2))
    return np.concatenate([z, x, z])


def _noise(n, level=3e-5):
    return RNG.normal(0, level, (n, 2))


def wow(t, speed=1.0, wow_pct=0.08, flutter_pct=0.02, f_rot=0.5556, f_fl=12.0):
    """A phase with speed variation (FM): returns the relative “speed” phase in seconds."""
    return speed * (t + wow_pct / 100 / (2 * np.pi * f_rot) * np.sin(2 * np.pi * f_rot * t)
                    + flutter_pct / 100 / (2 * np.pi * f_fl) * np.sin(2 * np.pi * f_fl * t))


def gen_tone(fs=96000, dur=12, f0=1000, speed=1.0, gL=0.3, gR=0.3, mode="mono", xt_LR=0.0, xt_RL=0.0,
             thd2=0.003, phase_deg=0.0, **kw):
    t = np.arange(int(fs * dur)) / fs
    ph = 2 * np.pi * f0 * wow(t, speed, **kw)
    s = np.sin(ph) + thd2 * np.sin(2 * ph)
    s2 = np.sin(ph + np.radians(phase_deg)) + thd2 * np.sin(2 * ph)
    zero = 0 * s
    L, R = {"mono": (gL * s, gR * s2), "left": (gL * s, zero), "right": (zero, gR * s2), "anti": (gL * s, -gR * s2)}[mode]
    L2, R2 = L + xt_RL * R, R + xt_LR * L
    return _pad(np.stack([L2, R2], 1) + _noise(len(t)), fs)


def gen_sweep(fs, f_a, f_b, T, H=None, mode="mono", gain=0.2, xt=0.0, hum=1e-4, hum_hz=50.0, anti_leak=0.0, cv=False):
    """A logarithmic sweep f_a -> f_b over T s; H(f) = response in dB; xt = linear crosstalk into the other channel.
    cv=True: a cut with constant velocity - after playback through RIAA the amplitude is multiplied by the RIAA playback curve (−20 dB at 20 kHz)."""
    t = np.arange(int(fs * T)) / fs
    r = f_b / f_a
    ph = 2 * np.pi * f_a * T / np.log(r) * (r ** (t / T) - 1.0)
    f_t = f_a * r ** (t / T)
    A = gain * (10 ** (H(f_t) / 20.0) if H else 1.0)
    if cv:
        from vsa import riaa
        A = A * riaa.playback_gain(f_t)
    s = A * np.sin(ph)
    z = np.zeros_like(s)
    L, R = {"mono": (s, s), "left": (s, z), "right": (z, s), "anti": (s, -s)}[mode]
    if mode == "anti":
        R = R * (1 - 0.03)          # small imbalance => a residual lateral component
    x = np.stack([L + xt * R, R + xt * L], 1) + _noise(len(t))
    x[:, 0] += hum * np.sin(2 * np.pi * hum_hz * t)
    x[:, 1] += hum * np.sin(2 * np.pi * hum_hz * t + 1.0)
    return _pad(x, fs)


def gen_step_sweep(fs, f_a, f_b, first_dwell=6.0, dwell=1.0, H=None, mode="mono", gain=0.2, xt=0.0, hum=1e-4, hum_hz=50.0, click_rate=0.0, n_per_dec=20, wow_pct=0.0, flutter_pct=0.0):
    """A STEPPED sweep (like Analogue Productions Track 6/7/15): first `first_dwell` s at f_a, then every `dwell` s a step of 1/n_per_dec of a decade
    (R20: ~12 %) towards f_b; the frequency does not change within a step (a continuous phase). H(f) = response in dB; click_rate = number of crackles per second."""
    sgn = 1.0 if f_b > f_a else -1.0
    fr = [f_a]
    while (fr[-1] * 10 ** (sgn / n_per_dec) < f_b * 1.0001) if sgn > 0 else (fr[-1] * 10 ** (sgn / n_per_dec) > f_b * 0.9999):
        fr.append(fr[-1] * 10 ** (sgn / n_per_dec))
    n_first = int(first_dwell * fs)
    n_d = int(dwell * fs)
    f_t = np.concatenate([np.full(n_first, fr[0])] + [np.full(n_d, f) for f in fr[1:]])
    t = np.arange(len(f_t)) / fs
    A = gain * (10 ** (H(f_t) / 20.0) if H else 1.0)
    if wow_pct or flutter_pct:      # speed variation (LP eccentricity 0.556 Hz + flutter): changes the frequency also within a plateau
        f_t = f_t * (1.0 + wow_pct / 100.0 * np.sin(2 * np.pi * 0.5556 * t + 0.7) + flutter_pct / 100.0 * np.sin(2 * np.pi * 5.3 * t))
    ph = 2 * np.pi * np.cumsum(f_t) / fs
    s = A * np.sin(ph)
    z = np.zeros_like(s)
    L, R = {"mono": (s, s), "left": (s, z), "right": (z, s), "anti": (s, -s)}[mode]
    if mode == "anti":
        R = R * (1 - 0.03)
    x = np.stack([L + xt * R, R + xt * L], 1) + _noise(len(t))
    x[:, 0] += hum * np.sin(2 * np.pi * hum_hz * t)
    x[:, 1] += hum * np.sin(2 * np.pi * hum_hz * t + 1.0)
    if click_rate > 0:
        n = int(click_rate * len(t) / fs)
        idx = RNG.integers(int(0.5 * fs), len(t) - 10, n)
        for i in idx:
            x[i:i + 3, 0] += RNG.choice([-1, 1]) * 0.1
            x[i:i + 3, 1] += RNG.choice([-1, 1]) * 0.1
    return _pad(x, fs)


def gen_imd(fs=96000, dur=12, a2=0.05, A1=0.4, A2=0.1, speed=1.0):
    t = np.arange(int(fs * dur)) / fs
    tt = wow(t, speed)
    x = A1 * np.sin(2 * np.pi * 60 * tt) + A2 * np.sin(2 * np.pi * 4000 * tt)
    y = x + a2 * x ** 2
    return _pad(np.stack([y, y * 0.97], 1) + _noise(len(t)), fs)


def gen_wf(fs=96000, dur=20, speed=1.0015, wow_pct=0.08, flutter_pct=0.03):
    t = np.arange(int(fs * dur)) / fs
    s = 0.3 * np.sin(2 * np.pi * 3150 * wow(t, speed, wow_pct, flutter_pct))
    return _pad(np.stack([s, s], 1) + _noise(len(t)), fs)


def gen_antiskate(fs=96000, dur=24, a0=0.01, a1=0.5, lim_L=0.40, lim_R=0.22):
    t = np.arange(int(fs * dur)) / fs
    env = a0 * (a1 / a0) ** (t / dur)
    x = env * np.sin(2 * np.pi * 315 * wow(t))
    L = lim_L * np.tanh(x / lim_L)
    R = lim_R * np.tanh(x / lim_R)
    return _pad(np.stack([L, R], 1) + _noise(len(t)), fs)


def gen_tracking(fs=96000, dur=15, amp=0.3, bad_R=True, bad_L=False):
    t = np.arange(int(fs * dur)) / fs
    x = amp * np.sin(2 * np.pi * 315 * wow(t))
    L, R = x.copy(), x.copy()
    for t0 in (3.0, 6.0, 9.5, 12.0):
        m = (t >= t0) & (t < t0 + 0.4)
        if bad_R:
            R[m] = np.clip(R[m] * 1.6, -0.22, 0.22) + RNG.normal(0, 0.02, m.sum())
        if bad_L:
            L[m] = np.clip(L[m] * 1.6, -0.22, 0.22) + RNG.normal(0, 0.02, m.sum())
    return _pad(np.stack([L, R], 1) + _noise(len(t)), fs)


def _pink(n):
    X = np.fft.rfft(RNG.normal(size=n))
    f = np.arange(len(X)); f[0] = 1
    X = X / np.sqrt(f)
    X[0] = 0
    y = np.fft.irfft(X, n)
    return y / np.std(y)


def gen_pink(fs=96000, dur=20, vertical=False, gR=0.97, level=0.06):
    n = int(fs * dur)
    p = _pink(n) * level
    # band limitation 20 Hz - 20 kHz
    sos = signal.butter(2, [20 / (fs / 2), 20000 / (fs / 2)], btype="band", output="sos")
    p = signal.sosfilt(sos, p)
    L, R = p, (-gR if vertical else gR) * p
    return _pad(np.stack([L, R], 1) + _noise(n), fs)


def gen_silent(fs=96000, dur=30, mains=50.0):
    n = int(fs * dur)
    t = np.arange(n) / fs
    x = RNG.normal(0, 1.5e-4, (n, 2))
    rumble = signal.sosfilt(signal.butter(2, [5 / (fs / 2), 30 / (fs / 2)], btype="band", output="sos"), RNG.normal(0, 1, n))
    x[:, 0] += 8e-4 * rumble / np.std(rumble)
    x[:, 1] -= 6e-4 * rumble / np.std(rumble)
    for k, a in ((1, 4e-4), (2, 2e-4), (3, 1e-4)):
        x += a * np.sin(2 * np.pi * mains * k * t + k)[:, None]
    for t0 in (8.0, 14.0, 20.0):
        i = int(t0 * fs)
        m = np.arange(int(0.4 * fs))
        burst = 0.03 * np.exp(-m / (0.08 * fs)) * np.sin(2 * np.pi * 35 * m / fs)
        x[i:i + len(m), 0] += burst
        x[i:i + len(m), 1] -= 0.8 * burst
    return _pad(x, fs, sec=2.0, noise=1.5e-4)


def gen_square(fs=192000, dur=8, delayR_us=6.0, f_ring=17000.0, Q=2.5, amp=0.3, period_ms=2.7, duty=0.3):
    t = np.arange(int(fs * dur)) / fs
    T = period_ms / 1000.0

    def sq(tt):
        return np.where(((tt / T) % 1.0) < duty, 1.0, -1.0)
    w0 = 2 * np.pi * f_ring
    b, a = signal.bilinear([w0 ** 2], [1, w0 / Q, w0 ** 2], fs)
    L = signal.lfilter(b, a, sq(t))
    R = signal.lfilter(b, a, sq(t - delayR_us * 1e-6))
    x = amp * np.stack([L, R], 1)
    return _pad(x + _noise(len(t)), fs)


def hf_peak(f):
    return 2.0 * np.exp(-0.5 * (np.log2(f / 17000.0) / 0.35) ** 2) - 0.3 * (f > 12000) * np.log2(np.maximum(f, 12000) / 12000)


def lf_res(f_res=10.0, h=6.0, q_oct=0.5):
    return lambda f: h * np.exp(-0.5 * (np.log2(f / f_res) / q_oct) ** 2)


def make_all(outdir, fs=96000):
    os.makedirs(outdir, exist_ok=True)
    W = lambda name, x, f=fs: write_wav24(os.path.join(outdir, name), x.astype(np.float32), f)   # noqa: E731
    # Analogue Productions
    W("ap_01.wav", gen_tone(fs, gL=0.30, gR=0.285, speed=1.002))
    W("ap_02.wav", gen_tone(fs, mode="left", gL=0.30, xt_LR=0.02, xt_RL=0.0, speed=1.002))
    W("ap_03.wav", gen_tone(fs, mode="right", gR=0.30, xt_RL=-0.03, speed=1.002))
    W("ap_04.wav", gen_tone(fs, gL=0.03, gR=0.0285, speed=1.002))
    W("ap_05.wav", gen_tone(fs, f0=10000, gL=0.03 * 10 ** (-1.2 / 20), gR=0.0285 * 10 ** (-0.2 / 20), speed=1.002, thd2=0.0))
    W("ap_06.wav", gen_sweep(fs, 1000, 20000, 20, H=hf_peak, gain=0.03))
    W("ap_07.wav", gen_sweep(fs, 1000, 20, 20, H=lf_res(), gain=0.2))
    W("ap_08.wav", gen_tone(fs, f0=100, gL=0.30 * 10 ** (-1.0 / 20), gR=0.285 * 10 ** (-1.0 / 20), speed=1.002))
    W("ap_09.wav", gen_imd(fs))
    W("ap_10.wav", gen_wf(fs))
    W("ap_11.wav", gen_antiskate(fs))
    W("ap_12.wav", gen_pink(fs))
    W("ap_13.wav", gen_pink(fs, vertical=True))
    W("ap_14.wav", gen_tone(fs, mode="anti", gL=0.30, gR=0.285, speed=1.002, phase_deg=1.5))
    W("ap_15.wav", gen_sweep(fs, 1000, 10, 20, H=lf_res(11.0, 8.0), mode="anti", gain=0.05))
    W("ap_16.wav", gen_silent(fs))
    # Ortofon
    W("ortofon_01.wav", gen_sweep(192000, 800, 50000, 28, H=hf_peak, mode="left", gain=0.1, xt=0.03, cv=True), 192000)
    W("ortofon_02.wav", gen_sweep(192000, 800, 50000, 28, H=hf_peak, mode="right", gain=0.1, xt=0.03, cv=True), 192000)
    W("ortofon_05.wav", gen_tone(fs, mode="left", gL=0.2, xt_LR=0.025))
    W("ortofon_06.wav", gen_tone(fs, mode="right", gR=0.2, xt_RL=-0.02))
    W("ortofon_09.wav", gen_tracking(fs, amp=0.2, bad_R=False))
    W("ortofon_12.wav", gen_tracking(fs, amp=0.3, bad_R=True))
    W("ortofon_15.wav", gen_square(192000, duty=0.7, Q=4.0), 192000)   # narrow negative pulses and strong ringing (the overshoot after the edge exceeds 50 %) as on a real recording


if __name__ == "__main__":
    make_all(sys.argv[1] if len(sys.argv) > 1 else "test_wavs")
    print("Done.")


# ---------------------------------------------------------------- a whole LP side in one file
def _surface(x, fs, rumble=0.004, hum=0.0006, surf=1.5e-4):
    """Adds to a recording realistic groove noise, rumble and hum (so that the gaps between tracks are not digital silence)."""
    n = len(x)
    t = np.arange(n) / fs
    r = signal.sosfilt(signal.butter(2, [5 / (fs / 2), 30 / (fs / 2)], "band", output="sos"), RNG.normal(size=n))
    r = r / np.std(r) * rumble
    y = x.copy()
    for c in range(2):
        y[:, c] += r * (1 if c == 0 else -0.8) + hum * np.sin(2 * np.pi * 50 * t + c)
        pn = signal.sosfilt(signal.butter(1, 6000 / (fs / 2), output="sos"), RNG.normal(size=n))
        y[:, c] += surf * pn / np.std(pn)
    return y


def make_side(lp="ap", side="A", fs=96000, swap=False, drop=(), thump=True, speed=1.0, tone_s=30.0, sweep_gain=0.05, tracking_s=12.0, skip=()):
    """Assembles a whole side of a test LP into one array. Returns (x, truth) where truth = [(track no., start s, end s)].

    drop - numbers of the tracks that are left out of the recording (a simulation of a missing track); swap - channels L/R swapped;
    skip - numbers of the tracking tracks (9-14) of which only a short section remains (the stylus jumped out of the groove; then silence)."""
    parts = []
    if lp == "ap" and side == "A":
        parts = [(1, gen_tone(fs, dur=12, gL=0.30, gR=0.285, speed=speed)),
                 (2, gen_tone(fs, dur=12, mode="left", gL=0.30, xt_LR=0.02, speed=speed)),
                 (3, gen_tone(fs, dur=12, mode="right", gR=0.30, xt_RL=-0.03, speed=speed)),
                 (4, gen_tone(fs, dur=12, gL=0.03, gR=0.0285, speed=speed)),
                 (5, gen_tone(fs, dur=12, f0=10000, gL=0.03, gR=0.0285, speed=speed, thd2=0.0)),
                 (6, gen_sweep(fs, 1000, 20000, 20, H=hf_peak, gain=0.03)),
                 (7, gen_sweep(fs, 1000, 20, 25, H=lf_res(), gain=0.2)),
                 (8, gen_tone(fs, dur=12, f0=100, gL=0.25, gR=0.24, speed=speed)),
                 (9, gen_imd(fs, speed=speed)),
                 (10, gen_wf(fs, dur=20, speed=speed))]
    elif lp == "ap":
        parts = [(11, gen_antiskate(fs)), (12, gen_pink(fs)), (13, gen_pink(fs, vertical=True)),
                 (14, gen_tone(fs, dur=12, mode="anti", gL=0.30, gR=0.285, speed=speed)),
                 (15, gen_sweep(fs, 1000, 10, 25, H=lf_res(11.0, 8.0), mode="anti", gain=0.05)),
                 (16, gen_silent(fs))]
    else:
        # levels as on a real recording: tones 5 cm/s ≈ 0.1 FS (1 channel), tracking 315 Hz about 11 dB higher (50 µm ≈ 0.26 FS, 100 µm ≈ 0.52 FS);
        # sweeps cut with constant velocity (after RIAA −20 dB at 20 kHz)
        f_hi = 0.46 * fs
        for no, md in ((1, "left"), (2, "right"), (3, "left"), (4, "right")):
            parts.append((no, gen_sweep(fs, 800, f_hi, 28, H=hf_peak, mode=md, gain=sweep_gain, xt=0.03, cv=True)))
        for no, md in ((5, "left"), (6, "right"), (7, "left"), (8, "right")):
            parts.append((no, gen_tone(fs, dur=tone_s, mode=md, gL=0.1, gR=0.1, xt_LR=0.025, xt_RL=-0.02, speed=speed)))
        for no in range(9, 15):
            um = 50 + 10 * (no - 9)
            if no in skip:
                parts.append((no, gen_tracking(fs, dur=0.45, amp=0.262 * um / 50.0, bad_R=False)))
            else:
                parts.append((no, gen_tracking(fs, dur=tracking_s, amp=0.262 * um / 50.0, bad_R=(no >= 12))))
        parts.append((15, gen_square(fs, dur=tone_s, duty=0.7, Q=4.0)))
    chunks, truth, pos = [], [], 0.0
    if thump:        # needle drop at the start + a short impact
        n = int(1.5 * fs)
        m = np.arange(int(0.3 * fs))
        z = RNG.normal(0, 1.5e-4, (n, 2))
        z[int(0.8 * fs):int(0.8 * fs) + len(m), 0] += 0.04 * np.exp(-m / (0.05 * fs)) * np.sin(2 * np.pi * 25 * m / fs)
        z[int(0.8 * fs):int(0.8 * fs) + len(m), 1] -= 0.03 * np.exp(-m / (0.05 * fs)) * np.sin(2 * np.pi * 25 * m / fs)
        chunks.append(z)
        pos += 1.5
    for no, x in parts:
        if no in drop:
            continue
        chunks.append(x)
        # every track from the generator has 2 s of silence (pad) at the edges - the real start/end is 2 s inside
        truth.append((no, pos + 2.0, pos + len(x) / fs - 2.0))
        pos += len(x) / fs
    chunks.append(RNG.normal(0, 1.5e-4, (int(3 * fs), 2)))
    x = _surface(np.concatenate(chunks), fs)
    if swap:
        x = x[:, ::-1].copy()
    return x.astype(np.float32), truth
