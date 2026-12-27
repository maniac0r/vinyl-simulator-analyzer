"""RIAA correction for test recordings cut with CONSTANT VELOCITY of the deflection (e.g. the sweeps of the Ortofon Test Record).

A phono preamp plays back according to the RIAA curve: above ~2.1 kHz the gain falls by 6 dB/octave (−19.6 dB at 20 kHz, −27 dB at 50 kHz).
If a recording is cut with constant velocity without RIAA pre-emphasis, the measured response = exactly this curve. The real response
of the cartridge is obtained by dividing out the RIAA curves (in this module)."""
from .i18n import tl
import numpy as np

T1, T2, T3 = 3180e-6, 318e-6, 75e-6      # RIAA time constants [s]


def _h(f):
    s = 2j * np.pi * np.asarray(f, dtype=np.float64)
    return (1.0 + s * T2) / ((1.0 + s * T1) * (1.0 + s * T3))


def playback_gain(f):
    """Amplitude gain of the RIAA playback curve (linear), normalised to 1 at 1 kHz."""
    return np.abs(_h(f)) / np.abs(_h(1000.0))


def playback_db(f):
    return 20.0 * np.log10(playback_gain(f))


def inverse_filter(x, fs, f_max=40000.0, axis=0):
    """An inverse RIAA filter with a zero-phase equivalent for the waveform: 1/H(f) is applied (complex, minimum-phase - the same
    phase that was added during playback is removed) in the band up to `f_max`. Above `f_max` the gain is smoothly limited (otherwise the
    noise above the band of the recording would be amplified). The length is padded with zeros (without cyclic wrap-around)."""
    x = np.asarray(x, dtype=np.float64)
    n = x.shape[axis]
    nfft = int(2 ** np.ceil(np.log2(n + 8192)))
    X = np.fft.rfft(x, nfft, axis=axis)
    f = np.fft.rfftfreq(nfft, 1.0 / fs)
    H = _h(f) / _h(1000.0)
    # band limitation: a 4th-order Butterworth low-pass at f_max (amplitude only; the phase is negligible below f_max)
    fm = min(float(f_max), 0.45 * fs)
    lim = 1.0 / np.sqrt(1.0 + (f / fm) ** 8)
    Hinv = lim / H
    sh = [1] * X.ndim
    sh[axis] = len(f)
    Y = X * Hinv.reshape(sh)
    y = np.fft.irfft(Y, nfft, axis=axis)
    idx = [slice(None)] * x.ndim
    idx[axis] = slice(0, n)
    return y[tuple(idx)]


# ------------------------------------------------------------------ a recording from 45 rpm “as at 33⅓”
def speed_comp(f, stretch, eq="riaa"):
    """A complex correction factor C(f) that turns a recording of an LP (cut for 33⅓) played `stretch` times faster into what would be measured at
    33⅓. `f` is the frequency in the RECALCULATED (stretched) axis, i.e. the groove frequency as at 33⅓.
    At a `stretch`-times speed the stylus velocity is `stretch` times higher (an MM/MI/MC cartridge gives a voltage proportional to the velocity) and a signal of frequency f
    is in fact played as stretch·f, so the phono preamp amplifies it by the RIAA curve at a different point: output(45) = stretch·H(stretch·f)·v(f)
    instead of H(f)·v(f). C = H(f) / (stretch·H(stretch·f)) - amplitude and phase (needed for the shape of the square wave and for distortion). With `eq` = "none"
    (a phono preamp without RIAA) only the difference of speeds remains: C = 1/stretch."""
    f = np.asarray(f, dtype=np.float64)
    if eq != "riaa":
        return np.full(f.shape, 1.0 / stretch, dtype=np.complex128)
    return _h(f) / (stretch * _h(stretch * f))


def speed_comp_mag2(f, stretch, eq="riaa"):
    """|C(f)|² (power correction - enough for overview spectra when searching for tracks)."""
    return np.abs(speed_comp(f, stretch, eq)) ** 2


def compensate_speed(x, fs, stretch, eq="riaa"):
    """Applies speed_comp to the samples x (n, ch) sampled at the recalculated `fs` (FFT with zero padding - without cyclic wrap-around; see speed_comp).
    Returns a new float32 array; with stretch = 1 it returns x unchanged."""
    if stretch == 1.0:
        return x
    x = np.asarray(x)
    if eq != "riaa":
        return (x * np.float32(1.0 / stretch)).astype(np.float32)
    from scipy import fft as sfft
    n = x.shape[0]
    nfft = int(sfft.next_fast_len(n + int(0.5 * fs), real=True))
    C = speed_comp(np.fft.rfftfreq(nfft, 1.0 / fs), stretch)
    out = np.empty(x.shape, dtype=np.float32)
    for c in range(x.shape[1]):
        X = sfft.rfft(x[:, c].astype(np.float64), nfft)
        X *= C
        out[:, c] = sfft.irfft(X, nfft)[:n]
    return out


def label(setup):
    return {"riaa": tl("RIAA"), "none": tl("without correction")}.get(getattr(setup, "phono_eq", "riaa"), tl("RIAA"))


def active(track, setup):
    """Should the inverse RIAA correction be applied for this track (cut with constant velocity and the preamp plays RIAA)?"""
    return bool(track.params.get("cv_cut")) and getattr(setup, "phono_eq", "riaa") == "riaa"
