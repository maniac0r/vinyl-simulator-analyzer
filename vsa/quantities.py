"""Register of the measured quantities (the keys `res.key` from the history): name, unit, the direction of “better” and the threshold of measurement noise.

It serves the table “now / before / change” (the summary PDF and the comparison of two historical measurements). Green = better, red = worse,
grey = a change within the measurement noise (or a quantity without a direction, e.g. a frequency).

Direction (`mode`):
  lower  - a smaller value is better (distortion, crosstalk in dB - more negative is better, speed variation)
  higher - a greater value is better (channel separation, agreement of the shape of L and R)
  zero   - a value closer to zero is better (L−R balance with a sign, speed deviation)
  info   - without evaluation (frequencies, recording levels)
"""
from .i18n import tl
from collections import namedtuple

import numpy as np

from .analyzers.common import num
from .history import MIN_DELTA_KEY, MIN_DELTA_UNIT

Q = namedtuple("Q", "key label unit mode dec tol rel")

# tol = the smallest change above the measurement noise (None = from history.MIN_DELTA_KEY / MIN_DELTA_UNIT - the same as with “IMPROVEMENT/DETERIORATION” in the text of a track);
# rel = the relative change with respect to the previous value that we also still consider noise
_REL = 0.10
_TABLE = [
    # level, balance, speed
    Q("balance_abs", tl("Channel balance |L−R|"), "dB", "lower", 2, None, _REL),
    Q("phase_deg", tl("Phase difference of R relative to L"), "°", "zero", 2, 0.3, _REL),
    Q("speed_err_pct", tl("Rotation speed deviation"), "%", "zero", 3, 0.02, _REL),
    # distortion
    Q("thd_pct", tl("THD (worse channel)"), "%", "lower", 3, 0.05, _REL),
    Q("thdn_pct", tl("THD+N (worse channel)"), "%", "lower", 3, 0.05, _REL),
    Q("thdn_top_L", tl("THD+N at the highest level - L"), "%", "lower", 2, 0.5, _REL),
    Q("thdn_top_R", tl("THD+N at the highest level - R"), "%", "lower", 2, 0.5, _REL),
    Q("imd_pct", tl("IMD (mean L/R)"), "%", "lower", 3, None, _REL),
    Q("imd_worst_pct", tl("IMD (worse channel)"), "%", "lower", 3, 0.15, _REL),
    Q("imd_am_pct", tl("IMD - amplitude component (AM; VTA, tracking)"), "%", "lower", 3, 0.15, _REL),
    Q("imd_pm_pct", tl("IMD - phase component (PM/FM; arm geometry)"), "%", "info", 3, 0.0, 0.0),
    Q("imd_sum_pct", tl("IMD - lateral component (L+R)"), "%", "lower", 3, 0.10, _REL),
    Q("imd_diff_pct", tl("IMD - vertical component (L−R; VTA/SRA, azimuth)"), "%", "lower", 3, 0.15, _REL),
    Q("tae_abs_deg", tl("Tangential error |δ| at the radius of the IMD track"), "°", "info", 2, 0.0, 0.0),
    Q("tae_dev_deg", tl("Deviation of the tangential error from the entered setup"), "°", "lower", 2, 0.12, 0.0),
    Q("vert_60", tl("Vertical (L−R) component at 60 Hz"), "dB", "lower", 1, 1.0, 0.0),
    Q("vert_4", tl("Vertical (L−R) component at 4 kHz"), "dB", "lower", 1, 1.0, 0.0),
    # channels, crosstalk, azimuth
    Q("xtalk_db", tl("Crosstalk"), "dB", "lower", 1, None, _REL),
    Q("azim_deg_abs", tl("Estimate of the azimuth error |θ|"), "°", "lower", 2, None, _REL),
    Q("azim_deg", tl("Azimuth θ with sign (+ top towards the edge, − towards the centre)"), "°", "zero", 2, 0.15, 0.0),
    Q("xt_az_db", tl("Crosstalk - azimuth (in-phase) component"), "dB", "lower", 1, 2.0, 0.0),
    Q("xt_floor_db", tl("Crosstalk at ideal azimuth (residual, worse direction)"), "dB", "lower", 1, 2.0, 0.0),
    Q("azim_diff_db", tl("Crosstalk difference L/R (not a goal - watch |θ|)"), "dB", "lower", 1, 1.0, 0.0),
    Q("cancel_db", tl("Residual L+R relative to L−R (suppression)"), "dB", "lower", 1, None, _REL),
    Q("phase_vert_deg", tl("Deviation of the phase from 180° (vertical signal)"), "°", "zero", 2, 0.3, _REL),
    Q("cmp_err_abs", tl("Level deviation relative to 1 kHz"), "dB", "lower", 2, None, _REL),
    # frequency response
    Q("dev_max_db", tl("Largest response deviation in the band"), "dB", "lower", 2, None, _REL),
    Q("bal_spread_db", tl("Spread of the L/R balance in the band"), "dB", "lower", 2, 0.3, 0.0),
    Q("sep_mid_db", tl("Channel separation (1-4 kHz)"), "dB", "higher", 1, 2.0, 0.0),
    Q("hf_peak_db", tl("Height of the response peak in the treble"), "dB", "lower", 2, 0.5, 0.0),
    Q("hf_peak_hz", tl("Frequency of the peak in the treble"), "Hz", "info", 0, 0.0, 0.0),
    Q("res_peak_db", tl("Height of the resonance peak"), "dB", "lower", 2, 0.5, 0.0),
    Q("res_hz", tl("Resonance frequency"), "Hz", "info", 1, 0.0, 0.0),
    # anti-skating, tracking
    Q("onset_diff_abs", tl("Difference of the distortion onset L vs R"), "dB", "lower", 1, None, _REL),
    Q("bad_frac_pct", tl("Frames with distortion (worse channel)"), "%", "lower", 1, None, _REL),
    Q("bad_frac_L", tl("Frames with distortion - L"), "%", "lower", 1, 5.0, _REL),
    Q("bad_frac_R", tl("Frames with distortion - R"), "%", "lower", 1, 5.0, _REL),
    # speed variation
    Q("wrms_pct", tl("WRMS (approximate)"), "%", "lower", 3, None, _REL),
    Q("wrms_masked_pct", tl("WRMS without eccentricity"), "%", "lower", 3, 0.01, _REL),
    Q("wf_unw_pct", tl("Speed variation - unweighted RMS"), "%", "lower", 3, 0.01, _REL),
    Q("wow_pct", tl("Wow (0.5-6 Hz)"), "%", "lower", 3, 0.01, _REL),
    Q("flutter_pct", tl("Flutter (6-200 Hz)"), "%", "lower", 3, 0.01, _REL),
    # square wave
    Q("sq_corr", tl("Agreement of the L and R shape"), "", "higher", 3, None, _REL),
    Q("sq_delay_us", tl("Time offset of R relative to L"), "µs", "zero", 1, 5.0, 0.0),
    Q("sq_over_L", tl("Overshoot - L"), "%", "lower", 1, 2.0, 0.0),
    Q("sq_over_R", tl("Overshoot - R"), "%", "lower", 1, 2.0, 0.0),
    Q("sq_rise_L", tl("Rise time - L"), "µs", "lower", 1, 5.0, 0.0),
    Q("sq_rise_R", tl("Rise time - R"), "µs", "lower", 1, 5.0, 0.0),
    # needle drop (track 0): a single drop is a random trial, so the noise thresholds are large and the differences of the channels only “info”
    Q("nd_f0_hz", tl("Arm + cartridge resonance f₀ (from the needle drop)"), "Hz", "info", 2, 0.0, 0.0),
    Q("nd_f0_vert_hz", tl("Vertical resonance (indicative)"), "Hz", "info", 1, 0.0, 0.0),
    Q("nd_q", tl("Resonance damping Q (from the needle drop)"), "", "lower", 1, 0.7, 0.15),
    Q("nd_decay20_s", tl("Decay after the impact: −20 dB"), "s", "lower", 2, 0.1, 0.15),
    Q("nd_settle_s", tl("Decay after the impact: below the noise"), "s", "lower", 2, 0.3, 0.15),
    Q("nd_bounces", tl("Stylus bounces at the needle drop"), "", "lower", 0, 0.5, 0.0),
    Q("nd_peak_diff_db", tl("Impact peak difference L − R"), "dB", "info", 1, 0.0, 0.0),
    Q("nd_rms_imp_diff_db", tl("Impact RMS difference L − R"), "dB", "info", 1, 0.0, 0.0),
    Q("nd_rms_ring_diff_db", tl("Decay RMS difference L − R"), "dB", "info", 1, 0.0, 0.0),
    Q("nd_sv_db", tl("Vertical (L−R) relative to lateral (L+R) decay"), "dB", "info", 1, 0.0, 0.0),
    # noise and hum of the chain from the silence before the drop (since 0.9.5): the levels in dBFS depend on the input gain, so only “info”; gain-independent is the “hum relative to noise”
    Q("nd_hum_dbfs", tl("Mains hum from the silence before the drop (worse channel)"), tl("dBFS"), "info", 1, 0.0, 0.0),
    Q("nd_hum_hz", tl("Mains frequency detected from the hum"), "Hz", "info", 2, 0.0, 0.0),
    Q("nd_noise_dbfs", tl("Chain noise without hum 20 Hz-20 kHz (worse channel)"), tl("dBFS"), "info", 1, 0.0, 0.0),
    Q("nd_noise_a_dbfs", tl("Chain noise without hum, A-weighted (worse channel)"), "dBFS(A)", "info", 1, 0.0, 0.0),
    Q("nd_hum_excess_db", tl("Hum relative to the chain noise (hum − noise without hum)"), "dB", "lower", 1, 2.0, 0.0),
    # noise / pink noise
    Q("purity_db", tl("Signal purity (unwanted component)"), "dB", "lower", 1, None, _REL),
    Q("tilt_db_oct", tl("Spectrum slope"), tl("dB/oct"), "info", 2, 0.0, 0.0),
    Q("rms_L", tl("Noise 20 Hz-1.9 kHz - L"), tl("dBFS"), "lower", 1, 1.0, 0.0),
    Q("rms_R", tl("Noise 20 Hz-1.9 kHz - R"), tl("dBFS"), "lower", 1, 1.0, 0.0),
    Q("rms_Lateral", tl("Noise 20 Hz-1.9 kHz - lateral"), tl("dBFS"), "lower", 1, 1.0, 0.0),
    Q("rms_Vertical", tl("Noise 20 Hz-1.9 kHz - vertical"), tl("dBFS"), "lower", 1, 1.0, 0.0),
    Q("hum_n", tl("Number of hum components"), "", "lower", 0, 0.5, 0.0),
    # LP errors
    Q("ecc_pct", tl("Eccentricity (1× rotation)"), "%", "lower", 3, 0.02, _REL),
    Q("ecc_mm", tl("Estimate of the off-centre of the groove centre"), "mm", "lower", 2, 0.05, _REL),
    Q("warp_ver_dbfs", tl("Subsonic oscillations - vertical"), tl("dBFS"), "lower", 1, 3.0, 0.0),
    # recording level
    Q("peak_dbfs", tl("Peak level of the recording"), tl("dBFS"), "info", 1, 0.0, 0.0),
]
REGISTRY = {q.key: q for q in _TABLE}
ORDER = [q.key for q in _TABLE]

VERDICT_TEXT = {"better": tl("better"), "worse": tl("worse"), "same": tl("unchanged"), "info": "", None: ""}
# (cell background, text colour) - the light mode of the PDF; green/red are distinguishable also by the arrow and the word in the “Change” column
VERDICT_COLORS = {"better": ("#dcf1e3", "#17703d"), "worse": ("#fbdedb", "#b3261e"), "same": ("#eeeeee", "#555555"), "info": (None, "#444444"), None: (None, "#444444")}


def clean(key):
    """Only finite numbers from `res.key` (the same as the history stores them)."""
    return {k: float(v) for k, v in (key or {}).items() if isinstance(v, (int, float, np.floating)) and not isinstance(v, bool) and np.isfinite(v)}


def tolerance(q, prev):
    """The smallest change that we consider real. The same formula as for the main value in the text of a track (history.compare)."""
    tol = q.tol if q.tol is not None else MIN_DELTA_KEY.get(q.key, MIN_DELTA_UNIT.get(q.unit, 0.0))
    return max(abs(prev) * q.rel, tol, 1e-6) if q.mode != "info" else 0.0


def judge(q, cur, prev):
    """Returns (change, evaluation): evaluation = "better" | "worse" | "same" | "info"."""
    d = cur - prev
    if q.mode == "info":
        return d, "info"
    if q.mode == "zero":
        d_eff = abs(cur) - abs(prev)
    elif q.mode == "higher":
        d_eff = -d
    else:
        d_eff = d
    if abs(d) <= tolerance(q, prev) or abs(d_eff) <= 1e-12:
        return d, "same"
    return d, ("better" if d_eff < 0 else "worse")


def _z(v, dec):
    """−0.00 is not displayed: a value that rounds to zero is zero."""
    return 0.0 if v is not None and round(v, dec) == 0 else v


def fmt(q, v):
    return "-" if v is None else num(_z(v, q.dec), q.dec)


def compare_rows(cur_key, prev_key=None, include=None):
    """Table rows for the quantities present in at least one of the keys, in the order of the register.

    Every row: dict(key, label, unit, cur, prev, delta, verdict, cur_txt, prev_txt, delta_txt, arrow). `include` = a list of keys to show
    (e.g. only the values of the given track), otherwise all known ones."""
    cur_key, prev_key = clean(cur_key), clean(prev_key) if prev_key is not None else None
    rows = []
    for k in ORDER:
        if include is not None and k not in include:
            continue
        c = cur_key.get(k)
        p = prev_key.get(k) if prev_key is not None else None
        if c is None and p is None:
            continue
        q = REGISTRY[k]
        d, v = (None, None)
        if c is not None and p is not None:
            d, v = judge(q, c, p)
        arrow = ""
        if d is not None and v != "same" and abs(d) > 0:
            arrow = "▲" if d > 0 else "▼"
        rows.append(dict(key=k, label=q.label, unit=q.unit, cur=c, prev=p, delta=d, verdict=v, cur_txt=fmt(q, c), prev_txt=fmt(q, p),
                         delta_txt=("" if d is None else ((arrow + " " if arrow else "") + num(_z(d, q.dec), q.dec, True))), arrow=arrow))
    return rows


def count(rows):
    """(better, worse, unchanged) - only quantities with a direction."""
    n = {"better": 0, "worse": 0, "same": 0}
    for r in rows:
        if r["verdict"] in n:
            n[r["verdict"]] += 1
    return n["better"], n["worse"], n["same"]


def with_unit(txt, unit):
    return txt if (txt in ("-", "") or not unit) else "%s %s" % (txt, unit)
