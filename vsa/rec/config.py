"""Remembered settings of the recording module (`recorder.json` in the settings folder): the last ADC, sampling rate, bit depth, gains, track, views."""
from ..i18n import tl
import json

from ..model import config_dir

DEFAULTS = dict(
    device="",              # key “name|hostapi” of the last selected ADC
    pair=[0, 1],            # pair of channels
    fs=96000,
    fmt="24",
    master_db=0.0,
    trim_l_db=0.0,
    trim_r_db=0.0,
    container="wav",        # wav | flac
    out_dir="",
    lp="ap",
    track=0,                # 0 = only record (without live analysis), otherwise the number of the track
    wave_view="live30",     # all | live30 | live5 | scope
    wave_views2="",         # second view at the same time (empty = none)
    spec_band="main",       # low | main | high
    spec_view="live30",
    spec_ch="sum",          # sum | L | R
    fft_n=16384,
    fft_ch="both",
    fake=False,
    rescan_s=1.0,
    geometry="",
)


def path():
    return config_dir() / "recorder.json"


def load():
    d = dict(DEFAULTS)
    try:
        d.update({k: v for k, v in json.loads(path().read_text(encoding="utf-8")).items() if k in DEFAULTS})
    except Exception:
        pass
    return d


def save(d):
    try:
        path().write_text(json.dumps({k: d.get(k, DEFAULTS[k]) for k in DEFAULTS}, ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except Exception:
        return False
