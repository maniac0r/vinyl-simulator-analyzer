"""Generator of the “ideal” Test LP - a reference recording of how the waveforms should look with a perfect turntable, cartridge and preamp.

For every test LP ONE FLAC file is created (by default 24 bit / 192 kHz, the resolution and sampling rate can be changed):
  * Analogue Productions - Ultimate Analogue Test LP: both sides (A = tracks 1-10, B = tracks 11-16) in one file,
  * Ortofon Test Record: only side A (side B is its copy) - 15 tracks.

The signals are mathematically pure (no distortion, crosstalk, speed variation, hum or resonances), the layout, lengths and levels
of the tracks correspond to the real recordings (nominal speed 33⅓ rpm). Reference level: 1 kHz at 5 cm/s RMS (Ortofon) ≈ 7 cm/s
peak (AP “0 VU”) = −21 dBFS RMS per active channel (as with real recordings through the PS Audio Stellar Phono); the AP tracks “−20 dBu” are
24 dB lower (0 VU = +4 dBu). The gaps and silence are digital silence with dither (TPDF) at the level of 1 LSB of the chosen resolution.

The sound is synthesised and written in blocks (the whole AP at 24/192 would not fit into memory as one array).
"""
from .i18n import tl
import math
import os
from dataclasses import dataclass, field

import numpy as np

from . import riaa

_U_REF_MS = 0.07                 # groove velocity of the 1 kHz reference tone (AP Track 1: 7 cm/s peak)
REF_DBFS = -21.0                 # RMS of the active channel at the 1 kHz reference tone (5 cm/s RMS ≈ AP “0 VU”)
DEFAULT_RATE = 192000
DEFAULT_BITS = 24
SUPPORTED_RATES = (44100, 48000, 88200, 96000, 176400, 192000)
SUPPORTED_BITS = (16, 24)
MIN_RATE, MAX_RATE = 44100, 384000

LEAD_S = 5.0                     # silence at the start of the recording (before the needle drop)
AP_GAP_S = 3.5                   # gap between the AP tracks
AP_SIDE_GAP_S = 15.0             # run-out of side A + turning the LP + lead-in of side B
ORT_SWEEP_GAP_S = 2.5
ORT_SWEEP_TONE_GAP_S = 20.0
ORT_TONE_GAP_S = 5.5
ORT_TRACK_GAP_S = 3.6
ORT_SWEEP_REL_DB = -4.0          # level of the Ortofon sweeps (at 1 kHz) relative to the reference tone - according to the real recordings
AP_LOW_DB = -24.0                # “−20 dBu” relative to “0 VU” (+4 dBu)
SQUARE_NEG_REL = 0.87            # the negative (narrow) pulse of the Ortofon square wave relative to the amplitude of the reference tone
FADE_S = 0.005                   # a short fade-in/fade-out of every signal (without a thump at the edge)
BLOCK_S = 4.0                    # length of the processed block [s]
PINK_RMS_DBFS = -36.0            # AP pink noise (RMS per channel)
PINK_BAND = (20.0, 20000.0)


class SynthCancelled(Exception):
    """The user cancelled the generation."""


# ================================================================== plan (layout of the LP in time)
@dataclass
class Seg:
    kind: str                    # "gap" | "track"
    dur: float                   # length [s]
    lp: str = ""
    no: int = 0                  # track number (with gap 0)
    side: str = ""               # "A" / "B"
    spec: dict = field(default_factory=dict)
    t0: float = 0.0              # start in the file [s] (after the plan is built)

    @property
    def t1(self):
        return self.t0 + self.dur


def _tone(f0, mode, db, dur):
    return dict(gen="tone", f0=f0, mode=mode, db=db, dur=dur)


def _step_dur(f_a, f_b, first=6.0, dwell=1.0, per_dec=20):
    return first + dwell * len(_step_freqs(f_a, f_b, per_dec)[1:])


def _step_freqs(f_a, f_b, per_dec=20):
    """Frequencies of the plateaus of a stepped sweep (step ≈ 12 %, as on the AP LP); the last plateau coincides with the end frequency ±1 %."""
    sgn = 1.0 if f_b > f_a else -1.0
    out = [float(f_a)]
    k = 1
    while True:
        f = f_a * 10 ** (sgn * k / per_dec)
        if (f > f_b * 1.01) if sgn > 0 else (f < f_b * 0.99):
            break
        out.append(f)
        k += 1
    return out


def _ap_track_specs():
    A = [
        (1, _tone(1000, "mono", 0.0, 120.0)),
        (2, _tone(1000, "left", 0.0, 30.0)),
        (3, _tone(1000, "right", 0.0, 30.0)),
        (4, _tone(1000, "mono", AP_LOW_DB, 20.0)),
        (5, _tone(10000, "mono", AP_LOW_DB, 30.0)),
        (6, dict(gen="step", f_a=1000, f_b=20000, mode="mono", db=AP_LOW_DB, dur=_step_dur(1000, 20000))),
        (7, dict(gen="step", f_a=1000, f_b=20, mode="mono", db=0.0, dur=_step_dur(1000, 20))),
        (8, _tone(100, "mono", 0.0, 30.0)),
        (9, dict(gen="imd", f_low=60, f_high=4000, ratio=4.0, db=0.0, dur=120.0)),
        (10, _tone(3150, "mono", 0.0, 60.0)),
    ]
    B = [
        (11, dict(gen="ramp", f0=315, db_from=-6.0, db_to=8.0, dur=75.0)),      # −2 … +12 dBu (0 VU = +4 dBu)
        (12, dict(gen="pink", vertical=False, dur=120.0)),
        (13, dict(gen="pink", vertical=True, dur=120.0)),
        (14, _tone(1000, "antiphase", 0.0, 110.0)),
        (15, dict(gen="step", f_a=1000, f_b=10, mode="antiphase", db=AP_LOW_DB, dur=_step_dur(1000, 10))),
        (16, dict(gen="silent", dur=120.0)),
    ]
    return A, B


def _ort_track_specs():
    S = []
    for no, ch in ((1, "left"), (2, "right"), (3, "left"), (4, "right")):
        S.append((no, dict(gen="cvsweep", f_a=800.0, f_b=50000.0, mode=ch, dur=28.0)))
    for no, ch in ((5, "left"), (6, "right"), (7, "left"), (8, "right")):
        S.append((no, _tone(1000, ch, 0.0, 60.0)))
    for no, um in ((9, 50), (10, 60), (11, 70), (12, 80), (13, 90), (14, 100)):
        S.append((no, dict(gen="tracking", f0=315.0, um=um, dur=12.0)))
    S.append((15, dict(gen="square", period_ms=2.7, duty=0.7, dur=60.0)))
    return S


def build_plan(lp_id):
    """List of sections (silence / track) in the order in the file, with the start time [s]. AP: both sides; Ortofon: side A."""
    segs = []

    def gap(d):
        segs.append(Seg("gap", float(d)))

    def trk(no, spec, side):
        segs.append(Seg("track", float(spec["dur"]), lp_id, no, side, spec))

    gap(LEAD_S)
    if lp_id == "ap":
        A, B = _ap_track_specs()
        for i, (no, sp) in enumerate(A):
            trk(no, sp, "A")
            gap(AP_SIDE_GAP_S if i == len(A) - 1 else AP_GAP_S)
        for i, (no, sp) in enumerate(B):
            trk(no, sp, "B")
            gap(AP_GAP_S if i < len(B) - 1 else LEAD_S)
    elif lp_id == "ortofon":
        T = _ort_track_specs()
        for no, sp in T:
            trk(no, sp, "A")
            if no < 4:
                gap(ORT_SWEEP_GAP_S)
            elif no == 4:
                gap(ORT_SWEEP_TONE_GAP_S)
            elif no < 8:
                gap(ORT_TONE_GAP_S)
            elif no == 8:
                gap(ORT_TONE_GAP_S)
            elif no < 14:
                gap(ORT_TRACK_GAP_S)
            elif no == 14:
                gap(ORT_TONE_GAP_S)
        gap(LEAD_S)
    else:
        raise KeyError(lp_id)
    t = 0.0
    for s in segs:
        s.t0 = t
        t += s.dur
    return segs


def plan_duration(lp_id):
    p = build_plan(lp_id)
    return p[-1].t1


# ================================================================== signal sources (random access: render(i0, i1) → (n, 2) float64)
def _amp_ref(ref_dbfs):
    """Peak amplitude of a sine with RMS `ref_dbfs`."""
    return 10.0 ** (ref_dbfs / 20.0) * math.sqrt(2.0)


def _chan(s, mode):
    z = np.zeros_like(s)
    if mode == "mono":
        return np.stack([s, s], 1)
    if mode == "left":
        return np.stack([s, z], 1)
    if mode == "right":
        return np.stack([z, s], 1)
    if mode == "antiphase":
        return np.stack([s, -s], 1)
    raise ValueError(mode)


def _src_tone(fs, n, spec, ref):
    A = ref * 10.0 ** (spec["db"] / 20.0)
    w = 2.0 * math.pi * spec["f0"] / fs

    def render(i0, i1):
        return _chan(A * np.sin(w * np.arange(i0, i1, dtype=np.float64)), spec["mode"])
    return render, A


def _src_imd(fs, n, spec, ref):
    A = ref * 10.0 ** (spec["db"] / 20.0)
    r = spec["ratio"]
    a_lo, a_hi = A * r / (r + 1.0), A / (r + 1.0)        # peak of the sum = the reference peak; ratio 4:1
    w1, w2 = 2 * math.pi * spec["f_low"] / fs, 2 * math.pi * spec["f_high"] / fs
    tae = spec.get("tae_deg")
    if tae:
        # tangential error: the stylus reads the groove with a time shift τ = Y·tan δ / v (Y = the groove deflection from 60 Hz); the voltage shifts as a whole (the carrier and the 60 Hz)
        f1 = float(spec["f_low"])
        u60 = _U_REF_MS * (a_lo / A) / float(riaa.playback_gain(f1))
        psi = float(np.angle(riaa._h(f1)))                   # RIAA phase at 60 Hz: the deflection is shifted relative to the voltage by this phase
        k = float(spec.get("tae_pol", 1.0)) * math.tan(math.radians(tae)) / (2 * math.pi * spec["r_mm"] * 1e-3 * 33.3333 / 60.0)
        wr1 = 2 * math.pi * f1

    def render(i0, i1):
        i = np.arange(i0, i1, dtype=np.float64)
        if tae:
            t = i / fs
            tau = k * (-(u60 / wr1) * np.cos(wr1 * t - psi))
            ii = (t - tau) * fs
        else:
            ii = i
        return _chan(a_lo * np.sin(w1 * ii) + a_hi * np.sin(w2 * ii), "mono")
    return render, A


def _src_ramp(fs, n, spec, ref):
    w = 2.0 * math.pi * spec["f0"] / fs
    d0, d1 = spec["db_from"], spec["db_to"]

    def render(i0, i1):
        i = np.arange(i0, i1, dtype=np.float64)
        db = d0 + (d1 - d0) * i / max(n - 1, 1)
        return _chan(ref * 10.0 ** (db / 20.0) * np.sin(w * i), "mono")
    return render, ref * 10.0 ** (max(d0, d1) / 20.0)


def _src_step(fs, n, spec, ref):
    """A stepped sweep (AP Track 6, 7, 15): 6 s at the start frequency, then every second a step of ≈ 12 % (20 steps per decade).
    The recording is cut with RIAA pre-emphasis → after playback the amplitude is constant."""
    A = ref * 10.0 ** (spec["db"] / 20.0)
    fr = np.array(_step_freqs(spec["f_a"], spec["f_b"]))
    lens = np.array([int(round(6.0 * fs))] + [int(round(1.0 * fs))] * (len(fr) - 1), dtype=np.int64)
    starts = np.concatenate([[0], np.cumsum(lens)[:-1]])
    phi = np.concatenate([[0.0], np.cumsum(2.0 * math.pi * fr * lens / fs)[:-1]])

    def render(i0, i1):
        i = np.arange(i0, i1, dtype=np.int64)
        k = np.clip(np.searchsorted(starts, i, side="right") - 1, 0, len(fr) - 1)
        ph = phi[k] + 2.0 * math.pi * fr[k] * (i - starts[k]) / fs
        return _chan(A * np.sin(ph), spec["mode"])
    return render, A


def _src_cvsweep(fs, n, spec, ref):
    """A logarithmic sweep cut with constant velocity (Ortofon Track 1-4): after playback through RIAA the amplitude is proportional to the RIAA
    playback curve (−19.6 dB at 20 kHz). Above ≈ 0.46·fs the sweep stops (above the Nyquist frequency aliasing would occur)."""
    A = ref * 10.0 ** (ORT_SWEEP_REL_DB / 20.0)
    fa, fb, T = spec["f_a"], spec["f_b"], spec["dur"]
    rr = fb / fa
    lnr = math.log(rr)
    f_hi = 0.46 * fs
    t_end = T if f_hi >= fb else T * math.log(f_hi / fa) / lnr

    def render(i0, i1):
        t = np.arange(i0, i1, dtype=np.float64) / fs
        ph = 2.0 * math.pi * fa * T / lnr * (np.exp(lnr * t / T) - 1.0)
        f = fa * np.exp(lnr * t / T)
        s = A * riaa.playback_gain(f) * np.sin(ph)
        s[t >= t_end] = 0.0
        return _chan(s, spec["mode"])
    return render, A * float(np.max(riaa.playback_gain(np.geomspace(fa, fb, 400))))


def tracking_amp(um, ref_dbfs=REF_DBFS, f0=315.0):
    """Peak amplitude (FS) of an Ortofon tracking track: the deflection velocity 2π·f·x relative to 5 cm/s RMS, played back through RIAA."""
    v_pk = 2.0 * math.pi * f0 * um * 1e-4          # cm/s
    v_ref = 5.0 * math.sqrt(2.0)
    return _amp_ref(ref_dbfs) * (v_pk / v_ref) * float(riaa.playback_gain(f0))


def _src_tracking(fs, n, spec, ref):
    v_pk = 2.0 * math.pi * spec["f0"] * spec["um"] * 1e-4      # cm/s
    A = ref * (v_pk / (5.0 * math.sqrt(2.0))) * float(riaa.playback_gain(spec["f0"]))
    w = 2.0 * math.pi * spec["f0"] / fs

    def render(i0, i1):
        return _chan(A * np.sin(w * np.arange(i0, i1, dtype=np.float64)), "mono")
    return render, A


def _src_square(fs, n, spec, ref):
    """A square wave of 2.7 ms, 3:7 (70 % of the period a positive plateau, 30 % a narrow negative pulse, mean value 0), band-limited to min(50 kHz, 0.45·fs)
    (a Fourier series with Lanczos smoothing - without aliasing, a small overshoot). The edge ≈ 10-25 µs."""
    T = spec["period_ms"] * 1e-3
    d = spec["duty"]
    f0 = 1.0 / T
    N = int(min(50000.0, 0.45 * fs) / f0)
    M = 1 << 17
    ph = np.arange(M) / M
    nn = np.arange(1, N + 1, dtype=np.float64)
    coef = np.sinc(nn / (N + 1.0)) * 2.0 / (nn * math.pi) * np.sin(nn * math.pi * d)
    tab = np.zeros(M)
    for k in range(0, N, 16):               # in groups (memory)
        kk = nn[k:k + 16]
        tab += (coef[k:k + 16, None] * np.cos(2.0 * math.pi * kk[:, None] * (ph[None, :] - d / 2.0))).sum(axis=0)
    neg = SQUARE_NEG_REL * ref
    tab *= neg / d                          # negative plateau = −neg, positive = neg·(1−d)/d

    def render(i0, i1):
        p = (np.arange(i0, i1, dtype=np.float64) / fs * f0) % 1.0
        s = np.interp(p, ph, tab, period=1.0)
        return np.stack([s, s], 1)
    return render, neg


class _Pink:
    """1/f pink noise in the band 20 Hz - 20 kHz (in blocks with FFT and an overlap of sin/cos - stationary power, without repetition)."""

    def __init__(self, fs, rms, sign, seed):
        self.hop = 1 << int(round(math.log2(2.7 * fs)))
        self.L = 2 * self.hop
        self.sign = sign
        self.seed = seed
        f = np.fft.rfftfreq(self.L, 1.0 / fs)
        lo, hi = PINK_BAND[0], min(PINK_BAND[1], 0.45 * fs)
        mag = np.zeros_like(f)
        m = f > 0
        mag[m] = 1.0 / np.sqrt(f[m]) / np.sqrt(1.0 + (lo / f[m]) ** 8) / np.sqrt(1.0 + (f[m] / hi) ** 8)
        var = (mag[0] ** 2 + mag[-1] ** 2 + 2.0 * np.sum(mag[1:-1] ** 2)) / self.L
        self.mag = mag * (rms / math.sqrt(var))
        self.w = np.sin(math.pi * (np.arange(self.L) + 0.5) / self.L)
        self.cache = {}

    def _blk(self, j):
        if j not in self.cache:
            for k in [k for k in self.cache if k < j - 1]:
                del self.cache[k]
            g = np.random.default_rng([self.seed, j + 1])
            W = np.fft.rfft(g.standard_normal(self.L))
            self.cache[j] = np.fft.irfft(W * self.mag, self.L)
        return self.cache[j]

    def render(self, i0, i1):
        H = self.hop
        out = np.empty(i1 - i0)
        p = i0
        while p < i1:
            j = p // H
            e = min(i1, (j + 1) * H)
            q = np.arange(p - j * H, e - j * H)
            out[p - i0:e - i0] = self._blk(j)[q] * self.w[q] + self._blk(j - 1)[q + H] * self.w[q + H]
            p = e
        return out


def _src_pink(fs, n, spec, ref, seed):
    rms = 10.0 ** (PINK_RMS_DBFS / 20.0)
    pk = _Pink(fs, rms, -1.0 if spec["vertical"] else 1.0, seed)

    def render(i0, i1):
        s = pk.render(i0, i1)
        return np.stack([s, pk.sign * s], 1)
    return render, 5.0 * rms


def _src_silent(fs, n, spec, ref):
    return (lambda i0, i1: np.zeros((i1 - i0, 2))), 0.0


def make_source(seg, fs, ref, seed=1):
    """(render, peak estimate) for the section `seg`; render(i0, i1) returns (i1−i0, 2) float64 (without fade-in and dither)."""
    n = int(round(seg.dur * fs))
    sp = seg.spec
    g = sp["gen"]
    if g == "pink":
        return _src_pink(fs, n, sp, ref, seed + 1000 * seg.no)
    fn = {"tone": _src_tone, "imd": _src_imd, "ramp": _src_ramp, "step": _src_step, "cvsweep": _src_cvsweep,
          "tracking": _src_tracking, "square": _src_square, "silent": _src_silent}[g]
    return fn(fs, n, sp, ref)


def peak_estimate(lp_id, fs=DEFAULT_RATE, ref_dbfs=REF_DBFS):
    ref = _amp_ref(ref_dbfs)
    pk = 0.0
    for s in build_plan(lp_id):
        if s.kind == "track":
            pk = max(pk, make_source(s, fs, ref)[1])
    return pk


# ================================================================== writing
def _check(fs, bits, ref_dbfs):
    if int(fs) < MIN_RATE or int(fs) > MAX_RATE:
        raise ValueError(tl("The sample rate must be %d-%d Hz.") % (MIN_RATE, MAX_RATE))
    if int(bits) not in SUPPORTED_BITS:
        raise ValueError(tl("The resolution must be 16 or 24 bit (FLAC)."))
    if not -60.0 <= float(ref_dbfs) <= -6.0:
        raise ValueError(tl("The reference level must be between −60 and −6 dBFS RMS."))


def default_filename(lp_id, fs=DEFAULT_RATE, bits=DEFAULT_BITS):
    name = {"ap": "Ideal_Test_LP_AP_both_sides", "ortofon": "Ideal_Test_LP_Ortofon_side_A"}[lp_id]
    return "%s_%dbit_%gkHz.flac" % (name, int(bits), int(fs) / 1000.0)


def estimate(lp_id, fs=DEFAULT_RATE, bits=DEFAULT_BITS):
    """Estimate: length [s], size of the uncompressed data and the approximate size of the FLAC [bytes]."""
    dur = plan_duration(lp_id)
    raw = dur * fs * 2 * (int(bits) // 8)
    k = (0.20 if fs <= 96000 else 0.15) if int(bits) == 24 else (0.16 if fs <= 96000 else 0.12)     # FLAC of synthetic signals (measured)
    return dict(duration_s=dur, raw_bytes=raw, flac_bytes=raw * k)


def track_table(lp_id):
    """[(side, track no., start [s], end [s], name)] - the marks of the tracks in the recording."""
    from .catalog import get_track
    out = []
    for s in build_plan(lp_id):
        if s.kind == "track":
            out.append((s.side, s.no, s.t0, s.t1, get_track(lp_id, s.no).title))
    return out


def write_labels(path, lp_id):
    """A label file for Audacity (File → Import → Labels): start<TAB>end<TAB>name."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for side, no, t0, t1, title in track_table(lp_id):
            lab = ("%s: %s" % (side, title)) if lp_id == "ap" else title
            f.write("%.6f\t%.6f\t%s\n" % (t0, t1, lab))


def drop_signal(fs, i0, i1, t_hit, f0=9.0, zeta=0.11, a_lat=0.05, a_vert=0.012, f_vert=14.0, zeta_vert=0.25, click=0.35, balance_db=0.0, bounce_ms=None):
    """The needle drop signal for the samples [i0, i1) of the file: a sharp impact (a short ringing pulse ≈ 3 kHz) at the time `t_hit` [s] and the decaying resonance
    of the arm with the cartridge - the lateral component (L+R, f0, ζ) and a weaker vertical one (L−R, f_vert); `balance_db` = L − R at the impact. For tests of the analysis
    (tests/needledrop_selftest.py) and tuning; `bounce_ms` adds a bounce of the stylus (a second impact, −12 dB) that many ms later."""
    t = (np.arange(i0, i1) / float(fs)) - float(t_hit)
    pos = t >= 0.0
    tp = np.where(pos, t, 0.0)
    w, wv = 2 * math.pi * f0, 2 * math.pi * f_vert
    M = np.where(pos, a_lat * np.exp(-zeta * w * tp) * np.sin(w * math.sqrt(1 - zeta ** 2) * tp), 0.0)
    S = np.where(pos, a_vert * np.exp(-zeta_vert * wv * tp) * np.sin(wv * math.sqrt(1 - zeta_vert ** 2) * tp + 0.8), 0.0)
    imp = np.where(pos, click * np.exp(-tp / 0.0007) * np.sin(2 * math.pi * 3000.0 * tp), 0.0)
    if bounce_ms:
        t2 = np.where(t >= bounce_ms * 1e-3, t - bounce_ms * 1e-3, 0.0)
        imp = imp + np.where(t >= bounce_ms * 1e-3, 0.25 * click * np.exp(-t2 / 0.0007) * np.sin(2 * math.pi * 3000.0 * t2), 0.0)
    g = 10 ** (balance_db / 40.0)                          # L o +balance/2, R o −balance/2
    L = (M + S) * g + imp * g
    R = (M - S) / g + imp / g
    return np.column_stack([L, R])


def _apply_tae(plan, tae):
    """Adds δ(r) and the radius to the specification of the IMD tracks (the position of the track within the side, constant groove pitch: area linear with time)."""
    from . import geometry, lpradius
    from .crosscheck import R_OUT_MM, R_IN_MM
    for side in sorted(set(s.side for s in plan if s.kind == "track")):
        ts = [s for s in plan if s.kind == "track" and s.side == side]
        t0, t1 = min(s.t0 for s in ts), max(s.t1 for s in ts)
        for s in ts:
            if s.spec.get("gen") != "imd":
                continue
            u = min(max((0.5 * (s.t0 + s.t1) - t0) / (t1 - t0), 0.0), 1.0)
            r = math.sqrt(R_OUT_MM ** 2 - u * (R_OUT_MM ** 2 - R_IN_MM ** 2))
            r_tab = lpradius.track_radius_mm(s.lp, s.no)            # AP: the real position of the track (the same as in the analysis), otherwise the time model
            if r_tab is not None:
                r = float(r_tab)
            s.spec = dict(s.spec, tae_deg=float(geometry.tae_deg(r, tae["L"], tae["d"], tae["beta"])), r_mm=r, tae_pol=float(tae.get("pol", 1.0)))


def synth_lp(lp_id, out_path, fs=DEFAULT_RATE, bits=DEFAULT_BITS, ref_dbfs=REF_DBFS, progress=None, cancel=None, labels=True, seed=1, tae=None, drops=None):
    """Generates the ideal Test LP into the FLAC `out_path`. progress(share 0-1, text), cancel() → True = cancel (SynthCancelled).

    It is written to `out_path + '.part'` and renamed when finished (on an error/cancellation the temporary file is deleted).
    Returns dict(path, labels, duration_s, fs, bits, size, tracks).

    `tae` (tests only): dict(L, d, beta[, pol]) - the arm geometry with which the LP would be “played”: the IMD track gets the tangential error δ(r) for the radius
    according to the position of the track in the side (the same model as in the analysis), pol = ±1 polarity of the chain.

    `drops` (tests only): a list of dict(t=time in the file [s], + the parameters of `drop_signal`) - needle drops added to the audio (e.g. into the lead-in gap)."""
    import soundfile as sf
    fs, bits = int(fs), int(bits)
    _check(fs, bits, ref_dbfs)
    ref = _amp_ref(ref_dbfs)
    plan = build_plan(lp_id)
    if tae:
        _apply_tae(plan, tae)
    if peak_estimate(lp_id, fs, ref_dbfs) > 0.98:
        raise ValueError(tl("At a reference level of %.1f dBFS the signal would clip (tracking 100 µm is the highest) - reduce the level.") % ref_dbfs)
    out_path = str(out_path)
    d = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(d, exist_ok=True)
    tmp = out_path + ".part"
    lsb = 1.0 / float(2 ** (bits - 1))
    rng = np.random.default_rng(seed)
    total = sum(int(round(s.dur * fs)) for s in plan)
    nfade = max(2, int(round(FADE_S * fs)))
    blk = int(BLOCK_S * fs)
    done = 0
    t_pos = 0.0
    tracks = []
    sub = "PCM_%d" % bits
    try:
        with sf.SoundFile(tmp, "w", samplerate=fs, channels=2, format="FLAC", subtype=sub) as f:
            for si, s in enumerate(plan):
                n = int(round(s.dur * fs))
                render = make_source(s, fs, ref, seed)[0] if s.kind == "track" else None
                if s.kind == "track":
                    from .catalog import get_track
                    msg = "%s%d - %s" % ((s.side + ": ") if lp_id == "ap" else "", s.no, get_track(lp_id, s.no).label)
                    tracks.append(dict(side=s.side, no=s.no, t0=t_pos, t1=t_pos + n / fs))
                else:
                    msg = tl("gap / silence")
                for i0 in range(0, n, blk):
                    if cancel is not None and cancel():
                        raise SynthCancelled()
                    i1 = min(i0 + blk, n)
                    if render is None:
                        x = np.zeros((i1 - i0, 2))
                    else:
                        x = render(i0, i1)
                        if i0 < nfade:                                    # fade-in
                            k = np.arange(i0, min(i1, nfade))
                            x[:len(k)] *= (0.5 - 0.5 * np.cos(math.pi * (k + 0.5) / nfade))[:, None]
                        if i1 > n - nfade:                                # dobeh
                            k = np.arange(max(i0, n - nfade), i1)
                            x[k - i0] *= (0.5 - 0.5 * np.cos(math.pi * (n - k - 0.5) / nfade))[:, None]
                    for dd in (drops or ()):
                        kw = dict(dd)
                        th = kw.pop("t")
                        g0 = int(round(t_pos * fs))
                        if g0 + i1 > th * fs and g0 + i0 < th * fs + 12 * fs:
                            x = x + drop_signal(fs, g0 + i0, g0 + i1, th, **kw)
                    x = x + (rng.random(x.shape) - rng.random(x.shape)) * lsb          # TPDF dither (±1 LSB)
                    np.clip(x, -1.0, 1.0 - lsb, out=x)
                    f.write(x)
                    done += i1 - i0
                    if progress is not None:
                        progress(done / total, "%s  (%d / %d s)" % (msg, int((t_pos + i1 / fs)), int(total / fs)))
                t_pos += n / fs
        os.replace(tmp, out_path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    lab = None
    if labels:
        lab = os.path.splitext(out_path)[0] + "_labels_Audacity.txt"
        write_labels(lab, lp_id)
    return dict(path=out_path, labels=lab, duration_s=total / fs, fs=fs, bits=bits, size=os.path.getsize(out_path), tracks=tracks)
