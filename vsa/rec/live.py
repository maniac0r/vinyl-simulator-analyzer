"""Live analysis of the selected track during recording and the position of the stylus on the record.

`LiveAnalyzer` in a separate thread every ≈ 2 s takes the last at most `max_window_s` seconds of the recording from the start of the track (the start is found by `dsp.Activity`
or marked by the user with a button), runs the same analyzer as for the analysis of a file (`core.analyze_raw`, without writing to the history) and prepares the result for
the table: the quantities with those the track is meant for highlighted, the findings and the details. The position of the stylus = the radius in the band of the track according to the elapsed time since the start of the
track (the tables of `lpradius`); from it the place on the curve of the tangential error of the setup (`tae_curves`) can be marked.
"""
from ..i18n import tl
import dataclasses
import threading
import time

import numpy as np

from .. import assess, geometry, guide, lpradius, priority, quantities
from ..analyzers.common import AnalysisError
from ..catalog import DROP_NO, get_track
from ..model import Audio
from .backend import FORMAT_BITS

# parameter (guide.TRACK_PRIMARY) → groups of quantities (assess.GROUPS) that are tuned with it
PARAM_GROUPS = {"azimut": ["azimut"], "zataz": ["odozva"], "riaa": ["odozva"], "vta": ["vta", "tony"], "antiskate": ["sledovanie", "azimut"],
                "rezonancia": ["odozva", "rezonancia"], "rychlost": ["rychlost"], "rumble": ["sum"], "vtf": ["sledovanie"], "geometria": ["geometria"]}
MIN_S = {"imd": 5.0}
DEFAULT_MIN_S = 2.0


def track_groups(lp_id, no, primary_key=None):
    """Groups of quantities that are the main ones for the track: from `guide.TRACK_PRIMARY` + the group of the primary quantity of the result."""
    g = []
    for pid in guide.TRACK_PRIMARY.get((lp_id, no), []):
        for x in PARAM_GROUPS.get(pid, []):
            if x not in g:
                g.append(x)
    if primary_key and assess.KEY_GROUP.get(primary_key) and assess.KEY_GROUP[primary_key] not in g:
        g.append(assess.KEY_GROUP[primary_key])
    return g


def track_purpose(lp_id, no):
    """(text, list of parameters) - what the track is meant for."""
    t = get_track(lp_id, no)
    pids = guide.TRACK_PRIMARY.get((lp_id, no), [])
    names = []
    for p in pids:
        try:
            names.append(guide.get_param(p).short)
        except Exception:
            pass
    return t.purpose, names


def build_rows(res, lp_id, no):
    """Quantities of the result for the table: [dict(key, label, text, unit, level, prio, tier, mark)] sorted: the main ones for the track, then by importance."""
    groups = track_groups(lp_id, no, res.primary[0] if res.primary else None)
    rows = []
    for i, k in enumerate(quantities.ORDER):
        v = res.key.get(k)
        if v is None:
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if not np.isfinite(fv):
            continue
        q = quantities.REGISTRY[k]
        grp = assess.KEY_GROUP.get(k)
        prio = 2 if (res.primary and res.primary[0] == k) else (1 if grp in groups else 0)
        rows.append(dict(key=k, label=q.label, text=quantities.fmt(q, fv), unit=q.unit, value=fv, level=assess.level(k, fv), prio=prio,
                         tier=priority.tier(k), mark=priority.MARK if priority.tier(k) == 1 else "", group=grp, order=i))
    rows.sort(key=lambda r: (-r["prio"], r["tier"], r["order"]))
    return rows


def tae_curves(setup, n=240):
    """Curves of the tangential error of the setup: dict(r, cur, ref, nulls, L, d, beta) or None if the arm length is missing."""
    gg = setup.geometry()
    if gg is None:
        return None
    L1, d1, b1, d0, b0 = gg
    r = np.linspace(geometry.R_IN_MM, geometry.R_OUT_MM, n)
    cur = geometry.tae_deg(r, L1, d1, b1)
    ref = geometry.tae_deg(r, float(setup.arm_eff_length_mm), d0, b0)
    try:
        nulls = [float(x) for x in geometry.null_radii(L1, d1, b1)]
    except Exception:
        nulls = []
    return dict(r=r, cur=np.asarray(cur), ref=np.asarray(ref), nulls=nulls, L=L1, d=d1, beta=b1)


def tae_at(setup, r_mm):
    gg = setup.geometry()
    if gg is None or r_mm is None:
        return None
    L1, d1, b1 = gg[:3]
    return float(geometry.tae_deg(np.array([r_mm]), L1, d1, b1)[0])


def stylus_xy(setup, r_mm):
    """Position of the stylus tip (x, y) [mm] in the view from above (spindle at the origin, arm axis to the right), or None without geometry."""
    gg = setup.geometry()
    if gg is None or r_mm is None:
        return None
    L1, d1, _ = gg[:3]
    if d1 <= 0:
        return None
    x = (r_mm ** 2 + d1 ** 2 - L1 ** 2) / (2.0 * d1)
    y2 = r_mm ** 2 - x ** 2
    if y2 < 0:
        return None
    return dict(x=x, y=-float(np.sqrt(y2)), pivot=(d1, 0.0))


class LiveAnalyzer:
    def __init__(self, engine, setup, lp_id, track_no, max_window_s=30.0, period_s=2.0):
        self.engine = engine
        self.setup = dataclasses.replace(setup)
        self.lp_id, self.track_no = lp_id, int(track_no)
        self.track = get_track(lp_id, self.track_no)
        self.max_window_s, self.period_s = float(max_window_s), float(period_s)
        self.lock = threading.Lock()
        self.latest = None
        self.status = tl("Waiting for the recording to start…")
        self.runs = 0
        self.last_runtime = 0.0
        self._stop = threading.Event()
        self._th = None
        self._frozen = None

    def start(self):
        self._th = threading.Thread(target=self._loop, daemon=True)
        self._th.start()

    def stop(self):
        self._stop.set()
        if self._th is not None and self._th is not threading.current_thread():
            self._th.join(timeout=5.0)

    def get(self):
        with self.lock:
            return self.latest, self.status

    def _set(self, status=None, latest=None):
        with self.lock:
            if status is not None:
                self.status = status
            if latest is not None:
                self.latest = latest

    # ------------------------------------------------------------------ position
    def position(self):
        """Position of the stylus on the record according to the time since the start of the track → dict(state, t, dur, frac, r_mm, span, tae) or None."""
        eng = self.engine
        with eng.lock:
            s = eng.session
            if s is None or self.track.no == DROP_NO:
                return None
            now = s.frames / float(eng.fs)
            onset = s.activity.onset_s()
        span = lpradius.track_span_mm(self.lp_id, self.track_no)
        dur = guide._track_sec(self.lp_id, self.track_no) / max(self.setup.stretch, 1e-6)
        if onset is None:
            return dict(state="wait", t=0.0, dur=dur, frac=0.0, r_mm=None, span=span, tae=None, onset=None)
        t = max(0.0, now - onset)
        frac = min(1.0, t / dur) if dur > 0 else 0.0
        r = None if span is None else float(span[1] - frac * (span[1] - span[0]))
        return dict(state="track" if t <= dur * 1.05 else "after", t=t, dur=dur, frac=frac, r_mm=r, span=span, tae=tae_at(self.setup, r), onset=onset)

    # ------------------------------------------------------------------ thread
    def _loop(self):
        next_t = time.monotonic() + 1.0
        while not self._stop.wait(0.25):
            if time.monotonic() < next_t:
                continue
            t0 = time.monotonic()
            try:
                self.once()
            except Exception as e:
                self._set(tl("Live analysis error: %s") % e)
            self.last_runtime = time.monotonic() - t0
            next_t = time.monotonic() + max(self.period_s, 1.5 * self.last_runtime)

    def _window(self):
        """(x, text, info) - a section of audio for analysis or (None, reason, None)."""
        eng = self.engine
        with eng.lock:
            s = eng.session
            if s is None or eng.state not in ("recording", "paused"):
                return None, tl("Waiting for the recording to start…"), None
            fs = eng.fs
            frames = s.frames
            now = frames / float(fs)
            onset = s.activity.onset_s()
            drop_t = s.noise.drop_time_s
            tr = self.track
            if tr.no == DROP_NO:
                if drop_t is None:
                    return None, tl("Waiting for the needle drop (silence with the stylus in the air → impact)…"), None
                if self._frozen is not None:
                    return None, None, None
                end_t = drop_t + 12.0
                if onset is not None and onset > drop_t + 1.0:
                    end_t = min(end_t, onset - 0.2)           # after the start of the track it is no longer the lead-in groove
                if now < end_t + 0.1:
                    return None, tl("Needle drop recorded - waiting for the decay (%.0f s)…") % max(0.0, end_t - now), None
                i0, i1 = int(max(0.0, drop_t - 6.0) * fs), int(end_t * fs)
                x, lo = eng.ring.range(eng.ring.total - frames + i0, eng.ring.total - frames + i1)
                if len(x) < 3 * fs:
                    return None, tl("The needle drop section is no longer in memory (the recording started late)."), None
                self._frozen = True
                return x, "", dict(window=(drop_t - 6.0, end_t))
            if onset is None and tr.analyzer == "silent":
                onset = (drop_t + 3.0) if drop_t is not None else max(0.0, now - 20.0)
            if onset is None:
                return None, tl("Waiting for the signal of the track (or press “The track started now”)…"), None
            minimum = MIN_S.get(tr.analyzer, DEFAULT_MIN_S)
            win = min(now - onset, self.max_window_s)
            if win < minimum:
                return None, tl("Collecting the signal of the track: %.1f s of the required %.0f s…") % (max(0.0, now - onset), minimum), None
            n = int(win * fs)
            x = eng.ring.last(n)
            return x, "", dict(window=(now - win, now), onset=onset)

    def once(self):
        from .. import core
        x, why, info = self._window()
        if x is None:
            if why is not None:
                self._set(why)
            return
        eng = self.engine
        stretch = self.setup.stretch
        audio = Audio(x=x.astype(np.float32, copy=False), fs=eng.fs / stretch, bits=FORMAT_BITS.get(eng.fmt, 24), path=tl("live recording"), fmt="PCM", stretch=stretch)
        t0 = time.monotonic()
        try:
            res = core.analyze_raw(audio, self.track, self.setup)
        except AnalysisError as e:
            self._set(tl("Analysis is not possible yet: %s") % e)
            return
        dt = time.monotonic() - t0
        rows = build_rows(res, self.lp_id, self.track_no)
        out = dict(rows=rows, findings=[(f.level, f.text) for f in res.findings], metrics=[(m.name, m.value, m.note) for m in res.metrics],
                   primary=res.primary, window_s=len(x) / float(eng.fs), t=time.time(), runtime=dt, res=res, notes=list(res.notes), info=info)
        self.runs += 1
        self._set(tl("Live analysis: %.1f s of signal, computation %.1f s") % (out["window_s"], dt), out)


class NoiseMonitor:
    """A thread that calculates `noisefloor.measure` from the stored segments (the chain noise before the needle drop, the quietest section of the groove): the noise 20 Hz-20 kHz,
    the A-weighted noise without hum and the mains hum. The result is refreshed only with a new segment."""

    def __init__(self, engine, mains=50.0, period_s=1.5):
        self.engine = engine
        self.mains = float(mains)
        self.period_s = period_s
        self.chain = None
        self.groove = None
        self.error = ""
        self._cv = self._gv = -1
        self._stop = threading.Event()
        self._th = None
        self.lock = threading.Lock()

    def start(self):
        self._th = threading.Thread(target=self._loop, daemon=True)
        self._th.start()

    def stop(self):
        self._stop.set()
        if self._th is not None and self._th is not threading.current_thread():
            self._th.join(timeout=5.0)

    def _loop(self):
        while not self._stop.wait(self.period_s):
            try:
                self.once()
            except Exception as e:
                self.error = str(e)

    def get(self):
        with self.lock:
            return dict(chain=self.chain, groove=self.groove, error=self.error)

    def _measure(self, seg, fs):
        from .. import noisefloor
        m = noisefloor.measure(seg, fs, self.mains)
        hum = m.get("hum") or {}
        comps = [c for c in (hum.get("comps") or []) if c.get("present")]
        top = max(comps, key=lambda c: float(np.max(c["lev_db"]))) if comps else None
        return dict(dur=len(seg) / float(fs), tot_db=[float(v) for v in m["tot_db"]], res_db=[float(v) for v in m["res_db"]],
                    resa_db=[float(v) for v in m["resa_db"]], tota_db=[float(v) for v in m["tota_db"]],
                    hum_f=(None if top is None else float(top["f"])), hum_db=(None if top is None else [float(v) for v in top["lev_db"]]),
                    hum_total_db=(None if not hum.get("total_db") else [float(v) for v in hum["total_db"]]))

    def once(self):
        eng = self.engine
        with eng.lock:
            s = eng.session
            if s is None:
                return
            fs = eng.fs
            cv, gv = s.noise.chain_version, s.noise.groove_version
            cs = s.noise.chain_seg if cv != self._cv else None
            gs = s.noise.groove_seg if gv != self._gv else None
            gs = None if gs is None else gs.copy()
        if cs is not None and len(cs) >= 1.5 * fs:
            r = self._measure(cs, fs)
            with self.lock:
                self.chain = r
            self._cv = cv
        if gs is not None and len(gs) >= 1.5 * fs:
            r = self._measure(gs, fs)
            with self.lock:
                self.groove = r
            self._gv = gv
