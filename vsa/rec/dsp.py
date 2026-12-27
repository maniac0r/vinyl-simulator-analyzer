"""DSP of the recording module: level meters, waveform envelope, ring memory, spectrograms of three bands, FFT, tracking of noise and activity.

Everything here is without a GUI and without a sound card (tested in tests/rec_selftest.py). The signal blocks are float (n, 2), full scale = ±1.
"""
from ..i18n import tl
import math

import numpy as np
from scipy import signal

DB_FLOOR = -150.0


def db(v):
    return 20.0 * np.log10(np.maximum(np.abs(v), 1e-9))


def db_ms(ms):
    return 10.0 * np.log10(np.maximum(ms, 1e-18))


# ------------------------------------------------------------------------------------------ level meter
class Meter:
    """L/R meter: RMS with an integration of ≈ 300 ms (like a VU), the block peak, peak hold, the maximum since the start and the number of overloads."""

    def __init__(self, fs, tau=0.3, hold_s=2.0):
        self.fs, self.tau, self.hold_n = float(fs), float(tau), int(hold_s * fs)
        self.reset()

    def reset(self):
        self.ms = None
        self.peak = np.zeros(2)
        self.hold = np.zeros(2)
        self._hold_age = np.zeros(2, dtype=np.int64)
        self.vmax = np.zeros(2)
        self.clips = np.zeros(2, dtype=np.int64)
        self.frames = 0

    def reset_peaks(self):
        self.vmax[:] = 0
        self.hold[:] = 0
        self.clips[:] = 0

    def push(self, x):
        n = x.shape[0]
        if n == 0:
            return
        a = np.abs(x)
        pk = a.max(axis=0).astype(np.float64)
        ms = np.mean(np.square(x, dtype=np.float64), axis=0)
        if self.ms is None:
            self.ms = ms
        else:
            al = 1.0 - math.exp(-n / (self.fs * self.tau))
            self.ms = self.ms + al * (ms - self.ms)
        self.peak = pk
        for c in range(2):
            self._hold_age[c] += n
            if pk[c] >= self.hold[c] or self._hold_age[c] > self.hold_n:
                self.hold[c] = pk[c]
                self._hold_age[c] = 0
            if pk[c] > self.vmax[c]:
                self.vmax[c] = pk[c]
        self.clips += (a >= 0.9995).sum(axis=0)
        self.frames += n

    def snapshot(self):
        ms = self.ms if self.ms is not None else np.zeros(2)
        rms = db_ms(ms)
        return dict(rms_db=rms, peak_db=db(self.peak), hold_db=db(self.hold), max_db=db(self.vmax), clips=self.clips.copy(),
                    diff_db=float(rms[0] - rms[1]), peak_diff_db=float(db(self.hold[0]) - db(self.hold[1])))


# ------------------------------------------------------------------------------------------ ring memory
class Ring:
    def __init__(self, seconds, fs, nch=2):
        self.cap = int(seconds * fs)
        self.buf = np.zeros((self.cap, nch), dtype=np.float32)
        self.total = 0

    def push(self, x):
        n = x.shape[0]
        if n >= self.cap:
            self.buf[:] = x[-self.cap:]
            self.total += n
            return
        i = self.total % self.cap
        j = i + n
        if j <= self.cap:
            self.buf[i:j] = x
        else:
            k = self.cap - i
            self.buf[i:] = x[:k]
            self.buf[:n - k] = x[k:]
        self.total += n

    def last(self, n):
        """The last `n` samples (at most as many as the memory contains)."""
        n = int(min(n, self.total, self.cap))
        if n <= 0:
            return np.zeros((0, self.buf.shape[1]), dtype=np.float32)
        end = self.total % self.cap
        if end >= n:
            return self.buf[end - n:end].copy()
        return np.concatenate([self.buf[self.cap - (n - end):], self.buf[:end]])

    def range(self, i0, i1):
        """Samples with absolute indices [i0, i1) since the start (only what is still in memory)."""
        lo = max(i0, self.total - self.cap, 0)
        hi = min(i1, self.total)
        if hi <= lo:
            return np.zeros((0, self.buf.shape[1]), dtype=np.float32), lo
        tail = self.last(self.total - lo)
        return tail[:hi - lo], lo


# ------------------------------------------------------------------------------------------ waveform envelope
class Envelope:
    """Min/max for every `bin` samples - the waveform of the whole recording (even hours) is drawn from it without keeping all samples in memory."""

    def __init__(self, fs, bin=512):
        self.fs, self.bin = int(fs), int(bin)
        self.mn = np.zeros((4096, 2), dtype=np.float32)
        self.mx = np.zeros((4096, 2), dtype=np.float32)
        self.n = 0
        self._carry = np.zeros((0, 2), dtype=np.float32)

    def _grow(self, need):
        if need <= len(self.mn):
            return
        cap = len(self.mn)
        while cap < need:
            cap *= 2
        for name in ("mn", "mx"):
            a = np.zeros((cap, 2), dtype=np.float32)
            a[:self.n] = getattr(self, name)[:self.n]
            setattr(self, name, a)

    def push(self, x):
        if self._carry.shape[0]:
            x = np.concatenate([self._carry, x.astype(np.float32, copy=False)])
        m = x.shape[0] // self.bin
        if m:
            y = x[:m * self.bin].reshape(m, self.bin, 2)
            self._grow(self.n + m)
            self.mn[self.n:self.n + m] = y.min(axis=1)
            self.mx[self.n:self.n + m] = y.max(axis=1)
            self.n += m
        self._carry = x[m * self.bin:].astype(np.float32, copy=True)

    @property
    def frames(self):
        return self.n * self.bin + self._carry.shape[0]

    def get(self, i0, i1, npix):
        """The envelope for the samples [i0, i1) in `npix` columns → (mn, mx) of shape (≤npix, 2). If there are fewer points than columns, a finer resolution is returned (1 bin = 1 point)."""
        b0 = max(0, int(i0) // self.bin)
        b1 = min(self.n, max(b0 + 1, int(math.ceil(i1 / float(self.bin)))))
        if b1 <= b0:
            return np.zeros((0, 2), np.float32), np.zeros((0, 2), np.float32)
        mn, mx = self.mn[b0:b1], self.mx[b0:b1]
        nb = b1 - b0
        if nb <= npix:
            return mn.copy(), mx.copy()
        edges = np.unique(np.linspace(0, nb, int(npix) + 1).astype(np.int64)[:-1])
        return np.minimum.reduceat(mn, edges, axis=0), np.maximum.reduceat(mx, edges, axis=0)


def minmax_cols(x, npix):
    """From direct samples `x` (n, 2) makes min/max for `npix` columns (displaying the waveform “like an oscilloscope”)."""
    n = x.shape[0]
    if n == 0:
        return np.zeros((0, 2), np.float32), np.zeros((0, 2), np.float32)
    if n <= npix:
        return x.astype(np.float32), x.astype(np.float32)
    edges = np.unique(np.linspace(0, n, int(npix) + 1).astype(np.int64)[:-1])
    return np.minimum.reduceat(x, edges, axis=0), np.maximum.reduceat(x, edges, axis=0)


# ------------------------------------------------------------------------------------------ spektrogram
BAND_INFO = {
    "low": dict(label="0-200 Hz", fmin=0.0, fmax=200.0, log=False),
    "main": dict(label=tl("20 Hz - 20 kHz"), fmin=20.0, fmax=20000.0, log=True),
    "high": dict(label=tl("10 - 50 kHz"), fmin=10000.0, fmax=50000.0, log=False),
}
LVL_LO, LVL_HI = -150.0, 0.0           # dBFS ↔ uint8 0…255


def to_u8(lvl_db):
    return np.clip((lvl_db - LVL_LO) / (LVL_HI - LVL_LO) * 255.0 + 0.5, 0, 255).astype(np.uint8)


def from_u8(u):
    return u.astype(np.float32) * ((LVL_HI - LVL_LO) / 255.0) + LVL_LO


class ColStore:
    """Columns of a spectrogram (time × frequency rows) as uint8; grows as needed."""

    def __init__(self, rows, col_rate):
        self.rows, self.col_rate = int(rows), float(col_rate)
        self.a = np.zeros((2048, self.rows), dtype=np.uint8)
        self.n = 0

    def append(self, cols):
        m = cols.shape[0]
        if self.n + m > len(self.a):
            cap = len(self.a)
            while cap < self.n + m:
                cap *= 2
            b = np.zeros((cap, self.rows), dtype=np.uint8)
            b[:self.n] = self.a[:self.n]
            self.a = b
        self.a[self.n:self.n + m] = cols
        self.n += m

    def view(self, c0, c1, npix):
        """Columns [c0, c1) reduced (maximum) to at most `npix` columns → (k, rows)."""
        c0, c1 = max(0, int(c0)), min(self.n, int(c1))
        if c1 <= c0:
            return np.zeros((0, self.rows), np.uint8)
        a = self.a[c0:c1]
        if a.shape[0] <= npix:
            return a
        edges = np.unique(np.linspace(0, a.shape[0], int(npix) + 1).astype(np.int64)[:-1])
        return np.maximum.reduceat(a, edges, axis=0)


class BandSpec:
    """A streaming spectrogram of one band: `low` 0-200 Hz (decimated to ≈ 800 Hz, window ≈ 2.6 s), `main` 20 Hz-20 kHz (logarithmic axis, window ≈ 0.17 s)
    and `high` 10-50 kHz (at a sampling rate ≥ 88.2 kHz). Level in dBFS (the amplitude of a sine 1 → 0 dBFS), in steps of 0.59 dB in uint8."""

    def __init__(self, band, fs, ch="sum"):
        self.band, self.fs, self.ch = band, int(fs), ch
        info = BAND_INFO[band]
        self.label = info["label"]
        self.available, self.reason = True, ""
        self.q = 1
        self.fs_d = float(fs)
        self.sos = None
        self._zi = None
        self._seen = 0
        if band == "low":
            self.q = max(1, int(fs // 800))
            self.fs_d = fs / float(self.q)
            self.sos = signal.butter(8, 230.0 / (fs / 2.0), output="sos")
            self.N, self.hop = 2048, max(1, int(round(self.fs_d / 10.0)))
            self.freqs = np.linspace(0.5, 199.5, 200)
            self.edges = np.linspace(0.0, 200.0, 201)
        elif band == "main":
            self.q = max(1, int(fs // 48000))
            self.fs_d = fs / float(self.q)
            if self.q > 1:
                self.sos = signal.butter(8, 0.46 * self.fs_d / (fs / 2.0), output="sos")
            self.N, self.hop = 8192, max(1, int(round(self.fs_d / 20.0)))
            fmax = min(20000.0, 0.49 * self.fs_d)
            self.edges = np.geomspace(20.0, fmax, 241)
            self.freqs = np.sqrt(self.edges[:-1] * self.edges[1:])
        else:
            if fs < 88200:
                self.available = False
                self.reason = tl("The 10-50 kHz band requires a sample rate of at least 88.2 kHz (better 96 - 192 kHz).")
            self.N, self.hop = 8192, max(1, int(round(fs / 20.0)))
            fmax = min(50000.0, 0.49 * fs)
            self.edges = np.linspace(10000.0, fmax, 201)
            self.freqs = 0.5 * (self.edges[:-1] + self.edges[1:])
        self.rows = len(self.freqs)
        self.col_rate = self.fs_d / float(self.hop)
        self.win = signal.windows.hann(self.N, sym=False).astype(np.float32)
        self.norm = 2.0 / float(self.win.sum())
        df = self.fs_d / self.N
        lo = np.clip(np.floor(self.edges[:-1] / df).astype(int), 0, self.N // 2)
        hi = np.clip(np.ceil(self.edges[1:] / df).astype(int), 0, self.N // 2)
        hi = np.maximum(hi, lo + 1)
        self._lo, self._hi = lo, hi
        self._starts = np.unique(lo)
        self._start_map = np.searchsorted(self._starts, lo)
        self._kmax = int(hi.max()) + 1
        self.store = ColStore(self.rows, self.col_rate)
        self._buf = np.zeros(0, dtype=np.float32)

    def _mono(self, x):
        if self.ch == "L":
            return x[:, 0]
        if self.ch == "R":
            return x[:, 1]
        if self.ch == "diff":
            return 0.5 * (x[:, 0] - x[:, 1])
        return 0.5 * (x[:, 0] + x[:, 1])

    def push(self, x):
        """Processes a block (n, 2); returns the number of new columns."""
        if not self.available:
            return 0
        m = self._mono(x).astype(np.float64)
        if self.sos is not None:
            if self._zi is None:
                self._zi = np.zeros((self.sos.shape[0], 2))
            m, self._zi = signal.sosfilt(self.sos, m, zi=self._zi)
            # decimation: keeps every q-th sample (the phase is kept through the total count)
            off = (-self._seen) % self.q
            self._seen += len(m)
            m = m[off::self.q]
        self._buf = np.concatenate([self._buf, m.astype(np.float32)])
        n = len(self._buf)
        if n < self.N:
            return 0
        k = (n - self.N) // self.hop + 1
        fr = np.lib.stride_tricks.sliding_window_view(self._buf, self.N)[::self.hop][:k]
        fr = (fr - fr.mean(axis=1, keepdims=True)) * self.win
        X = np.abs(np.fft.rfft(fr, axis=1)) * self.norm
        S = 20.0 * np.log10(np.maximum(X[:, :self._kmax], 1e-9))
        red = np.maximum.reduceat(S, self._starts, axis=1)[:, self._start_map]
        self.store.append(to_u8(red))
        self._buf = self._buf[k * self.hop:]
        return k


# ------------------------------------------------------------------------------------------ FFT (live spectrum)
class Spectrum:
    """A live spectrum from the last N samples: Hann window, dBFS (the amplitude of a sine 1 → 0 dBFS), averaging and peak hold on a logarithmic axis."""

    def __init__(self, fs, n=16384):
        self.fs = int(fs)
        self.set_n(n)
        self.avg = None
        self.peak = None
        self.alpha = 0.35

    def set_n(self, n):
        self.n = int(n)
        self.win = signal.windows.hann(self.n, sym=False)
        self.norm = 2.0 / float(self.win.sum())
        self.f = np.fft.rfftfreq(self.n, 1.0 / self.fs)
        self.avg = None
        self.peak = None

    def compute(self, x, ch="both"):
        """x (n, 2) → dB for L and R (n_f, 2) (with `sum` a single column)."""
        if x.shape[0] < self.n:
            x = np.concatenate([np.zeros((self.n - x.shape[0], x.shape[1]), x.dtype), x])
        x = x[-self.n:].astype(np.float64)
        if ch == "sum":
            x = x.mean(axis=1, keepdims=True)
        x = x - x.mean(axis=0, keepdims=True)
        X = np.abs(np.fft.rfft(x * self.win[:, None], axis=0)) * self.norm
        return 20.0 * np.log10(np.maximum(X, 1e-9))

    def update(self, x, ch="both"):
        S = self.compute(x, ch)
        P = 10.0 ** (S / 10.0)
        if self.avg is None or self.avg.shape != P.shape:
            self.avg = P
            self.peak = P.copy()
        else:
            self.avg = self.avg + self.alpha * (P - self.avg)
            self.peak = np.maximum(self.peak * 0.97, P)
        return 10.0 * np.log10(np.maximum(self.avg, 1e-18)), 10.0 * np.log10(np.maximum(self.peak, 1e-18))

    def reset_peak(self):
        self.peak = None if self.avg is None else self.avg.copy()


def log_reduce(f, y, fmin, fmax, npix):
    """A spectrum (f, y[n_f, c]) → `npix` points on a logarithmic axis (the maximum in every column). Returns (centres, values (npix, c))."""
    fmax = min(fmax, f[-1])
    edges = np.geomspace(fmin, fmax, int(npix) + 1)
    idx = np.searchsorted(f, edges)
    idx = np.clip(idx, 1, len(f) - 1)
    lo, hi = idx[:-1], np.maximum(idx[1:], idx[:-1] + 1)
    hi = np.minimum(hi, len(f))
    out = np.empty((int(npix), y.shape[1]), dtype=np.float64)
    for j, (a, b) in enumerate(zip(lo, hi)):
        out[j] = y[a:b].max(axis=0)
    return np.sqrt(edges[:-1] * edges[1:]), out


# ------------------------------------------------------------------------------------------ noise and activity
class NoiseTracker:
    """Tracks the level in blocks of 0.25 s. Before the needle drop (stylus in the air) it finds the CHAIN NOISE SEGMENT, after the drop it keeps the QUIETEST 2 s section of the groove
    (GROOVE NOISE SEGMENT - typically a gap between tracks). The raw segments are measured in `noisefloor.measure` (hum, A-weighting) in the thread of the live analysis."""
    BLOCK_S = 0.25
    GROOVE_S = 2.0
    PRE_MAX_S = 20.0
    SKIP_AFTER_DROP_S = 3.0
    DROP_MIN_PEAK = 10 ** (-50.0 / 20.0)

    def __init__(self, fs):
        self.fs = int(fs)
        self.nb = int(self.BLOCK_S * fs)
        self._carry = np.zeros((0, 2), dtype=np.float32)
        self.pre = []                 # blocks before the drop [(rms[2], peak, raw)]
        self.drop_block = None        # index of the block with the drop
        self.no_pre = False           # the recording began with the stylus in the groove → the chain noise cannot be measured
        self.blocks = []              # (rms2[2], peak) all blocks since the start
        self.groove_ms = None
        self.groove_seg = None
        self.groove_version = 0
        self.chain_seg = None
        self.chain_version = 0
        self.drop_time_s = None
        self._tail = []               # the last blocks (raw) for assembling the 2 s window

    def push(self, x):
        x = np.concatenate([self._carry, x.astype(np.float32, copy=False)]) if self._carry.shape[0] else x.astype(np.float32, copy=False)
        m = x.shape[0] // self.nb
        for k in range(m):
            self._block(x[k * self.nb:(k + 1) * self.nb])
        self._carry = x[m * self.nb:].copy()

    def _block(self, b):
        bd = b.astype(np.float64)
        bd = bd - bd.mean(axis=0, keepdims=True)
        ms = np.mean(bd * bd, axis=0)
        pk = float(np.abs(b).max())
        i = len(self.blocks)
        self.blocks.append((ms, pk))
        nbl_groove = int(round(self.GROOVE_S / self.BLOCK_S))
        if self.drop_block is None and not self.no_pre:
            self.pre.append((ms, pk, b.copy()))
            if len(self.pre) * self.BLOCK_S > self.PRE_MAX_S + 1:
                self.pre.pop(0)
            if i == 5 and float(np.mean([db_ms(p[0]).max() for p in self.pre[:6]])) > -55.0 and max(p[1] for p in self.pre[:6]) > 0.01:
                self.no_pre = True                                 # there is signal from the beginning (the stylus is already in the groove)
                self.pre = []
                return
            if i >= 6:
                prev = np.median([p[1] for p in self.pre[-9:-1]])
                if pk > self.DROP_MIN_PEAK and pk > 8.0 * max(prev, 1e-6):
                    self.drop_block = i
                    self.drop_time_s = i * self.BLOCK_S
                    pre = [p[2] for p in self.pre[:-1]][-int(self.PRE_MAX_S / self.BLOCK_S):]
                    if len(pre) >= 6:
                        seg = np.concatenate(pre[:-1] if len(pre) > 8 else pre)           # without the last block before the impact
                        self.chain_seg = seg
                        self.chain_version += 1
                    self.pre = []
            return
        if self.drop_block is None:
            return
        self._tail.append(b.copy())
        if len(self._tail) > nbl_groove:
            self._tail.pop(0)
        if len(self._tail) == nbl_groove and (i - self.drop_block) * self.BLOCK_S >= self.SKIP_AFTER_DROP_S:
            ms_w = float(np.mean([t.sum() for t in [np.mean(blk[0]) for blk in self.blocks[-nbl_groove:]]])) / nbl_groove
            if self.groove_ms is None or ms_w < self.groove_ms * 0.97:
                self.groove_ms = ms_w
                self.groove_seg = np.concatenate(self._tail)
                self.groove_version += 1

    def now_db(self, seconds=2.0):
        """RMS level (dBFS) over the last `seconds` for L and R."""
        k = max(1, int(seconds / self.BLOCK_S))
        if not self.blocks:
            return np.full(2, DB_FLOOR)
        ms = np.mean([b[0] for b in self.blocks[-k:]], axis=0)
        return db_ms(ms)

    def levels(self):
        out = dict(drop_s=self.drop_time_s, no_pre=self.no_pre, chain_s=None if self.chain_seg is None else len(self.chain_seg) / float(self.fs),
                   groove_s=None if self.groove_seg is None else len(self.groove_seg) / float(self.fs))
        return out


class Activity:
    """Determines when the signal of a track starts in the recording: a 0.1 s block is active if it is ≥ 20 dB above the floor (the quietest 1 s section in the last 40 s, but at most −75 dBFS -
    so for a recording started in the middle of a signal everything above −55 dBFS is active).
    The start of a track (`onset`) = the start of a CONTINUOUS active section at least `min_run_s` long (the short impact of the drop and its decay do not count),
    preceded by at least `gap_s` of silence. The user can overwrite it (`mark_now`)."""
    BLOCK_S = 0.1

    def __init__(self, fs, gap_s=2.0, margin_db=20.0, min_floor_db=-100.0, max_floor_db=-75.0, min_run_s=1.5):
        self.fs = int(fs)
        self.nb = int(self.BLOCK_S * fs)
        self.gap_s, self.margin_db, self.min_floor_db, self.max_floor_db, self.min_run_s = float(gap_s), float(margin_db), float(min_floor_db), float(max_floor_db), float(min_run_s)
        self._carry = np.zeros((0, 2), dtype=np.float32)
        self.lev = []               # dB (maximum of L/R) every 0.1 s
        self.onset = None           # the block index
        self.active = False
        self.floor_db = None
        self.forced_onset = None
        self._run_start = None      # start of the current active section
        self._run_gap = 0           # consecutive inactive blocks in the section
        self._run_ok = False        # the section has already reached min_run_s
        self._last_end = None       # the last active block of a confirmed section

    def push(self, x):
        x = np.concatenate([self._carry, x.astype(np.float32, copy=False)]) if self._carry.shape[0] else x.astype(np.float32, copy=False)
        m = x.shape[0] // self.nb
        if m:
            y = x[:m * self.nb].reshape(m, self.nb, 2).astype(np.float64)
            y = y - y.mean(axis=1, keepdims=True)
            lv = db_ms(np.mean(y * y, axis=1)).max(axis=1)
            for v in lv:
                self._one(float(v))
        self._carry = x[m * self.nb:].copy()

    def _one(self, v):
        self.lev.append(v)
        i = len(self.lev) - 1
        w = 10
        if i >= w - 1:
            lo = max(w - 1, i - 400)
            c = np.cumsum(np.insert(np.asarray(self.lev[lo - w + 1:i + 1]), 0, 0.0))
            self.floor_db = min(self.max_floor_db, max(self.min_floor_db, float(((c[w:] - c[:-w]) / w).min())))
        if self.floor_db is None:
            return
        act = v > self.floor_db + self.margin_db
        self.active = act
        if act:
            self._run_gap = 0
            if self._run_start is None:
                self._run_start = i
                self._run_ok = False
            if not self._run_ok and (i - self._run_start + 1) * self.BLOCK_S >= self.min_run_s:
                self._run_ok = True
                gap = (self._run_start - self._last_end) * self.BLOCK_S if self._last_end is not None else 1e9
                if self.onset is None or gap >= self.gap_s:
                    self.onset = self._run_start
            if self._run_ok:
                self._last_end = i
        elif self._run_start is not None:
            self._run_gap += 1
            if self._run_gap > 3:
                self._run_start = None
                self._run_ok = False

    def onset_s(self):
        if self.forced_onset is not None:
            return self.forced_onset
        return None if self.onset is None else self.onset * self.BLOCK_S

    def end_s(self):
        """End of the last confirmed active section [s] (or None)."""
        return None if self._last_end is None else (self._last_end + 1) * self.BLOCK_S

    def mark_now(self):
        self.forced_onset = len(self.lev) * self.BLOCK_S
        return self.forced_onset

    def clear_mark(self):
        self.forced_onset = None

    @property
    def elapsed_s(self):
        return len(self.lev) * self.BLOCK_S
