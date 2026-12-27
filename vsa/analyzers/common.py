"""Common helpers for the analyzers: number formatting, input check, graph colours."""
from ..i18n import tl, dec
import datetime
import numpy as np
from ..model import Result
from ..dsp import db

COL_L = "#1f6fbf"
COL_R = "#d1342f"
COL_S = "#2a9d57"
COL_D = "#8a5cc2"
COL_K = "#444444"


class AnalysisError(Exception):
    """An error that is shown to the user (e.g. a mono WAV, a file that is too short)."""


def num(x, nd=2, sign=False):
    """A number with the decimal separator of the chosen language and a true minus sign."""
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return "-"
    s = ("%+." + str(nd) + "f") % x if sign else ("%." + str(nd) + "f") % x
    return dec(s).replace("-", "\u2212")


def new_result(track, audio):
    r = Result(track=track, audio=audio)
    r.created = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    r.extras = list(track.extras)
    return r


def require_stereo(audio):
    if audio.channels < 2:
        raise AnalysisError(tl("The file is mono. Test LPs must be recorded in stereo (both L and R channel)."))


def check_audio(res, audio, i0, i1, expect_db=0.0, dc_note=True):
    """General checks of the recording: clipping, a signal that is too quiet, DC offset."""
    x = audio.raw if audio.raw is not None else audio.x      # recording at 45 rpm: clipping and level are judged on the samples from the file (before the correction)
    seg = x[i0:i1, :2]
    peak = float(np.max(np.abs(seg))) if seg.size else 0.0
    peak_db = float(db(peak))
    res.key["peak_dbfs"] = peak_db
    clipped = int(np.count_nonzero(np.abs(x[:, :2]) >= 0.9995))
    if clipped > 0:
        res.notes.append(("bad", tl("The WAV contains %d samples at full scale (clipping). Reduce the input gain of the audio interface/preamp and record the track "
                                    "again - the measured distortion and levels may be false.") % clipped))
    elif peak > 0.89:
        res.notes.append(("warn", tl("The peak level is %s dBFS - just below full scale. We recommend reducing the gain by at least 3-6 dB (headroom against clipping "
                                     "on impacts and clicks).") % num(peak_db, 1)))
    limit = -40.0 + expect_db
    if peak_db < limit:
        res.notes.append(("warn", tl("The signal is too quiet (peak %s dBFS). Increase the input gain; at a low level the signal-to-noise ratio gets worse and "
                                     "(especially at 16 bit) quantisation distortion grows.") % num(peak_db, 1)))
    if seg.size and dc_note:
        dc = np.mean(seg.astype(np.float64), axis=0)
        if np.max(np.abs(dc)) > 0.01:
            res.notes.append(("info", tl("A DC offset of the signal of %s %% FS was detected. This is for information only; the analysis removes it.") %
                              num(100 * float(np.max(np.abs(dc))), 2)))
            res.edit("subtract", tl("DC removed"), tl("The DC offset of the signal (%s %% FS) was subtracted before the analysis; it only affects the measurement, not the recording itself.") %
                     num(100 * float(np.max(np.abs(dc))), 2))
    if audio.fs < 88200:
        res.notes.append(("info", tl("Sample rate %d Hz: analyses above ~%d kHz are not possible.") % (audio.fs, int(audio.fs * 0.45 / 1000))))


def grade(value, good, warn, higher_is_worse=True):
    """Returns 'ok' / 'warn' / 'bad' according to the thresholds (good <= warn)."""
    if higher_is_worse:
        return "ok" if value <= good else ("warn" if value <= warn else "bad")
    return "ok" if value >= good else ("warn" if value >= warn else "bad")


def style_ax(ax, xlabel=None, ylabel=None, grid=True):
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=8)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=8)
    ax.tick_params(labelsize=7)
    if grid:
        ax.grid(True, alpha=0.3, linewidth=0.5)


def logfreq_axis(ax, lo, hi):
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
    ax.set_xscale("log")
    ax.set_xlim(lo, hi)
    cand = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000]
    ticks = [t for t in cand if lo * 0.999 <= t <= hi * 1.001]
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: ("%g k" % (v / 1000.0)) if v >= 1000 else "%g" % v))
