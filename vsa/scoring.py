"""Summary evaluation of the measurements from the history: which measurement was closest to the ideal and which was the best according to the importance of the quantities (since version 0.9.5).

Principle
---------
Every value of every quantity (track × side × quantity) gets a “deviation from the ideal” p (0 = ideal, 1 = the “out of the norm” limit, at most `CAP`):
  • a quantity with thresholds in `assess.QUALITY`: p = the distance from the ideal / the distance of the “elevated” limit from the ideal (the ideal = 0, with crosstalk, suppression
    and channel separation `IDEAL`; better than the ideal is not penalised);
  • a quantity without thresholds: p = (value − the best value in the history) / max(the span of the history, 4 × the measurement noise) - the “ideal” here is the best achieved,
    while differences within the measurement noise are not magnified (a floor of the span);
  • “info” quantities (frequencies, levels) and levels in dBFS that depend on the input gain (`GAIN_DEPENDENT`) are not evaluated.
A measurement gets three scores = 100 × (1 − the mean p), 0-100 (100 = ideal):
  1. general - the mean p in every group of quantities (`assess.GROUPS`: azimuth, VTA, tracking, tones, …), all groups equally important (a group with several
     tracks, e.g. eccentricity from every track, thus does not weigh more just because it is measured more often);
  2. weighted - the same group means, but the groups weighted by importance (azimuth, VTA, geometry, tracking 1.0 … LP noise 0.15);
  3. setup only (since version 0.9.9) - a weighted score only from the groups that are tuned with the cartridge and the arm (`SETUP_GROUPS`: azimuth, VTA, geometry, tracking, tones,
     balance, response). It leaves out speed (motor, belt), eccentricity and LP noise (the state of the record and its mounting) and the needle drop (depends on the hand). Values from a track
     that is clipped at 0 dBFS in the given measurement (`CLIP_DBFS`) are not evaluated in this score (a clipped signal gives nonsensical numbers).
A quantity that a measurement does not have (not all tracks were measured) is replaced for it by the mean deviation of that quantity from the other measurements (a measurement does not win just because
it left out the “difficult” tracks); if fewer than `MIN_COVER` of the weight of the best covered measurement is really measured, it is not among the candidates for “best” (“incomplete”). Identical measurements (the same recording analysed repeatedly) count as one.
The sides A and B of the same recording (the same file and time, different tracks; e.g. the AP Test LP, where one file contains both sides) have been counted since version 0.9.9 as a single
measurement (“no. 75+76”) - otherwise every side would have a low coverage and would not get among the candidates for “best”.
"""
from .i18n import tl
from dataclasses import dataclass, field

import numpy as np

from . import assess, cmptable, quantities

CAP = 1.5                       # the maximum p of one value (one catastrophic value must not outweigh everything else)
NOISE_FLOOR_MULT = 4.0          # the span of the history is taken as at least 4 × the tolerance of the measurement
MIN_COVER = 0.6                 # share of the weights of the covered groups relative to the best covered measurement, from which a measurement can be “the best”
DUP_SAME_FRAC = 0.9             # share of exactly equal values from which two measurements are considered identical
DUP_MIN_COMMON = 8              # at least this many common values for identity to be judged
MERGE_MIN = 30.0                # sides of the same recording (file) with a time within this many minutes count as one measurement
CLIP_DBFS = -0.3                # the peak of a track's recording from this level = a clipped signal (in the “setup only” score such a track is not evaluated)
SETUP_GROUPS = assess.SETUP_GROUPS    # groups that are tuned with the cartridge and the arm (the only definition is in assess.py)
SCORE_NAMES = {"general": tl("Closest to the ideal"), "weighted": tl("Best weighted"), "setup": tl("Best by the setup only")}
IDEAL = {"xtalk_db": -30.0, "cancel_db": -30.0, "sep_mid_db": 30.0, "sq_corr": 1.0}
# levels in dBFS without a relation to the reference: when the input gain changes they change by the same number of dB, so they are not suitable for comparing measurements
GAIN_DEPENDENT = {"rms_L", "rms_R", "rms_Lateral", "rms_Vertical", "warp_ver_dbfs"}


@dataclass
class Row:
    idx: int                         # the number of the measurement that the row represents (with merged sides the last one)
    start: str
    file: str
    general: float = None            # score 0-100
    weighted: float = None
    setup: float = None              # setup only (without speed, eccentricity, LP noise, needle drop and clipped tracks)
    coverage: float = 0.0            # share of the weight of the groups that the measurement covers (0-1)
    setup_coverage: float = 0.0      # the same only for the “setup only” groups (without clipped tracks)
    n: int = 0                       # number of evaluated values
    groups: dict = field(default_factory=dict)       # group id → mean p
    dup_of: int = None               # number of the first identical measurement (if this one is its copy)
    complete: bool = True
    complete_setup: bool = True
    members: list = field(default_factory=list)      # numbers of all measurements merged into the row (the sides A and B of the same recording), sorted
    clipped: list = field(default_factory=list)      # numbers of the tracks clipped at 0 dBFS (left out of the “setup only” score)

    def __post_init__(self):
        if not self.members:
            self.members = [self.idx]

    @property
    def label(self):
        """Number of the measurement for display: “76” or with merged sides “75+76”."""
        return "+".join(str(i) for i in self.members)


@dataclass
class Scores:
    rows: list = field(default_factory=list)
    dups: list = field(default_factory=list)          # [[idx, idx, …]] groups of identical measurements (sorted; the numbers of the representing measurements)
    group_best: dict = field(default_factory=dict)    # the group id → (Row, p)
    n_series: int = 0
    n_values: int = 0
    skipped: list = field(default_factory=list)       # keys of the quantities left out because of the dependence on the gain (only those that occurred in the history)

    def is_complete(self, r, which="general"):
        return r.complete_setup if which == "setup" else r.complete

    def candidates(self, which="general"):
        return [r for r in self.rows if r.dup_of is None and self.is_complete(r, which) and getattr(r, which) is not None]

    def top(self, which, n=3):
        c = self.candidates(which)
        return sorted(c, key=lambda r: (-getattr(r, which), r.idx))[:n]

    def best(self, which):
        t = self.top(which, 1)
        return t[0] if t else None

    def dup_members(self, idx):
        for g in self.dups:
            if g[0] == idx:
                return g[1:]
        return []

    def row(self, idx):
        return next((r for r in self.rows if idx in r.members), None)

    def label(self, idx):
        """Number of the measurement for display (with merged sides “75+76”)."""
        r = self.row(idx)
        return r.label if r is not None else str(idx)


def _scale_ideal(s):
    """(ideal, scale, direction) of a quantity: direction 1 = a greater value is worse, −1 = a greater one is better, 0 = |value|. None if the quantity is not evaluated."""
    q = s.q
    if q.mode == "info" or s.qkey in GAIN_DEPENDENT:
        return None
    vals = np.array([p.v for p in s.pts], float)
    qual = assess.QUALITY.get(s.qkey)
    if q.mode == "zero":
        ideal, sign, dist = 0.0, 0, np.abs(vals)
    elif q.mode == "higher":
        sign = -1
        ideal = IDEAL.get(s.qkey, float(vals.max()))
        dist = np.maximum(0.0, ideal - vals)
    else:
        sign = 1
        ideal = IDEAL.get(s.qkey, 0.0 if qual is not None else float(vals.min()))
        dist = np.maximum(0.0, vals - ideal)
    if qual is not None:
        ok, warn, kind = qual
        scale = abs(warn) if kind == "abs" else abs(warn - ideal)
    else:
        tol = quantities.tolerance(q, float(np.mean(np.abs(vals)))) if vals.size else 0.0
        scale = max(float(dist.max()) if dist.size else 0.0, NOISE_FLOOR_MULT * tol)
    if not scale or scale < 1e-12:
        scale = 1.0
    return ideal, scale, sign


def penalty(s, v, ideal, scale, sign):
    if sign == 0:
        d = abs(v)
    elif sign < 0:
        d = max(0.0, ideal - v)
    else:
        d = max(0.0, v - ideal)
    return min(CAP, d / scale)


def _minutes_apart(a, b):
    """Difference of the times of two measurements in minutes (None if the time cannot be determined)."""
    xa, xb = a.get("x"), b.get("x")
    if xa is None or xb is None:
        return 0.0 if a.get("start") == b.get("start") else None
    return abs((xa - xb).total_seconds()) / 60.0


def merge_units(evo):
    """Groups of measurement numbers that count as one measurement in the score: sides of the same recording (the same file, a time within `MERGE_MIN` minutes, different side labels
    and different tracks; track 0 = the needle drop is separate for every side) - e.g. the AP Test LP, whose one file contains both sides A and B.
    Returns [[idx, …], …] sorted by the last measurement of the group; a measurement without a pair is a group with a single number."""
    sess = list(evo.sessions)
    units, used = [], set()
    for a in sess:
        if a["idx"] in used:
            continue
        cur = [a]
        used.add(a["idx"])
        for b in sess:
            if b["idx"] in used or not a.get("file") or b.get("file") != a.get("file"):
                continue
            sides = {c.get("side", "") for c in cur}
            if not b.get("side") or "" in sides or b.get("side") in sides:
                continue
            gap = _minutes_apart(a, b)
            if gap is None or gap > MERGE_MIN:
                continue
            tr_cur = {t for c in cur for t in c.get("tracks", []) if t}
            if tr_cur & {t for t in b.get("tracks", []) if t}:
                continue
            cur.append(b)
            used.add(b["idx"])
        units.append(sorted(c["idx"] for c in cur))
    return sorted(units, key=lambda u: u[-1])


def _vectors(evo, rep=None):
    """idx of the measurement → {(track_key, side, quantity): value} (also the non-evaluated quantities: identity is judged from all). `rep` = idx → the number of the representing
    measurement (merged sides)."""
    rep = rep or {}
    vec = {}
    for s in evo.series:
        for p in s.pts:
            vec.setdefault(rep.get(p.idx, p.idx), {})[(s.track_key, s.side, s.qkey)] = p.v
    return vec


def duplicates(evo, rep=None):
    """Groups of identical measurements [[first, others, …]]: at least `DUP_MIN_COMMON` common values and ≥ `DUP_SAME_FRAC` of them exactly equal."""
    vec = _vectors(evo, rep)
    idxs = sorted(vec)
    parent = {i: i for i in idxs}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for ai, a in enumerate(idxs):
        va = vec[a]
        for b in idxs[ai + 1:]:
            vb = vec[b]
            common = [k for k in va if k in vb]
            if len(common) < DUP_MIN_COMMON:
                continue
            same = sum(1 for k in common if abs(va[k] - vb[k]) <= 1e-9)
            if same / len(common) >= DUP_SAME_FRAC:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[max(ra, rb)] = min(ra, rb)
    groups = {}
    for i in idxs:
        groups.setdefault(find(i), []).append(i)
    return [sorted(g) for g in sorted(groups.values()) if len(g) > 1]


def _aggregate(entries, units, wts):
    """Deviations p by groups and the score: entries = [(group id, {number of the representing measurement: p})]. A missing value is replaced by the median of the others.
    → {number of the representative: dict(groups, general, weighted, coverage, n, meas)}."""
    per = {u: {} for u in units}
    meas = {u: {} for u in units}
    gtot = {}
    for gid, d in entries:
        if not d:
            continue
        med = float(np.median(list(d.values())))
        gtot[gid] = gtot.get(gid, 0) + 1
        for u in units:
            per[u].setdefault(gid, []).append(d.get(u, med))
            if u in d:
                meas[u][gid] = meas[u].get(gid, 0) + 1
    wg = [g for g in gtot if g in wts]
    tot_w = sum(wts[g] for g in wg) or 1.0
    out = {}
    for u in units:
        groups = {g: float(np.mean(v)) for g, v in per[u].items() if v}
        o = dict(groups=groups, general=None, weighted=None, coverage=0.0, n=sum(meas[u].values()), meas=meas[u])
        if groups:
            o["general"] = 100.0 * (1.0 - min(1.0, float(np.mean(list(groups.values())))))
        if wg:
            wsum = sum(wts[g] for g in wg)
            o["weighted"] = 100.0 * (1.0 - min(1.0, sum(wts[g] * groups.get(g, 0.0) for g in wg) / wsum))
            o["coverage"] = sum(wts[g] * meas[u].get(g, 0) / gtot[g] for g in wg) / tot_w
        out[u] = o
    return out


def compute(evo):
    """Scores of all measurements of this history (`Scores`). With fewer than two measurements the scores are empty (there is nothing to compare with).

    A quantity that a measurement does not have (e.g. not all tracks were measured) is replaced in that measurement by the mean value of the deviation of this quantity from the other measurements - a measurement
    therefore cannot win just because it left out the “difficult” tracks. Coverage measures how many of the evaluated quantities (by the weight of the group) were really measured in the measurement.
    The sides of the same recording are merged into one measurement (`merge_units`)."""
    sc = Scores()
    if len(evo.sessions) < 2:
        return sc
    units = merge_units(evo)
    rep = {i: u[-1] for u in units for i in u}
    reps = [u[-1] for u in units]
    sc.dups = duplicates(evo, rep)
    dup_of = {m: g[0] for g in sc.dups for m in g[1:]}
    wts = {g[0]: g[2] for g in assess.GROUPS}
    sess = {s["idx"]: s for s in evo.sessions}
    # clipped tracks: (track, side, number of the representing measurement) with the recording peak from CLIP_DBFS
    clip = set()
    for s in evo.series:
        if s.qkey == "peak_dbfs":
            for p in s.pts:
                if p.v >= CLIP_DBFS:
                    clip.add((s.track_key, s.side, rep.get(p.idx, p.idx)))
    pall, pset = [], []                                      # [(gid, {idx: p})] all quantities / “setup only” quantities
    seen_skip = set()
    for s in evo.series:
        if s.qkey in GAIN_DEPENDENT and s.q.mode != "info":
            seen_skip.add(s.qkey)
        si = _scale_ideal(s)
        if si is None:
            continue
        if assess.QUALITY.get(s.qkey) is None and len(s.pts) < 2:
            continue                                         # without thresholds and measured only once: there is nothing to compare with
        ideal, scale, sign = si
        gid = assess.KEY_GROUP.get(s.qkey, "_other")
        acc = {}
        for p in s.pts:
            acc.setdefault(rep.get(p.idx, p.idx), []).append(penalty(s, p.v, ideal, scale, sign))   # merged sides with the same quantity: the mean
        d = {u: float(np.mean(v)) for u, v in acc.items()}
        pall.append((gid, d))
        sc.n_values += len(s.pts)
        if gid in SETUP_GROUPS:
            pset.append((gid, {u: v for u, v in d.items() if (s.track_key, s.side, u) not in clip}))
    sc.n_series = len(pall)
    sc.skipped = sorted(seen_skip)
    agg = _aggregate(pall, reps, wts)
    agg_s = _aggregate(pset, reps, {g: wts[g] for g in SETUP_GROUPS})
    clipped = {}
    for tk, _side, u in clip:
        clipped.setdefault(u, set()).add(cmptable.track_no(tk))
    for u in units:
        i = u[-1]
        first = sess[u[0]]
        o, os_ = agg[i], agg_s[i]
        r = Row(idx=i, start=first["start"], file=first["file"], n=o["n"], dup_of=dup_of.get(i), members=list(u),
                general=o["general"], weighted=o["weighted"], coverage=o["coverage"], groups=o["groups"],
                setup=os_["weighted"], setup_coverage=os_["coverage"], clipped=sorted(t for t in clipped.get(i, ()) if t))
        sc.rows.append(r)
    maxcov = max((r.coverage for r in sc.rows if r.dup_of is None), default=0.0)
    maxcov_s = max((r.setup_coverage for r in sc.rows if r.dup_of is None), default=0.0)
    for r in sc.rows:
        r.complete = r.coverage >= MIN_COVER * maxcov and r.weighted is not None
        r.complete_setup = r.setup_coverage >= MIN_COVER * maxcov_s and r.setup is not None
    for g in assess.GROUPS:
        cand = [(r.groups[g[0]], r.idx, r) for r in sc.rows if r.dup_of is None and r.complete and g[0] in r.groups and agg[r.idx]["meas"].get(g[0])]
        if cand:
            p, _i, r = min(cand, key=lambda t: (t[0], t[1]))
            sc.group_best[g[0]] = (r, p)
    return sc


def score_txt(v):
    return "-" if v is None else "%d" % round(v)
