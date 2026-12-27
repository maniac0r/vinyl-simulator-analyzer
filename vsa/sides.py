"""Automatic finding of tracks in a recording of a whole LP side (or both sides).

Procedure:
 1. scan_features - a single pass through the file in blocks (even >1 GB): for every 50 ms frame the level, the L/R balance, the L/R correlation,
    the dominant frequency and the “tonality”.
 2. segment_frames - a division into continuous sections with signal (gaps between tracks), possibly a division of the sections by jumps
    in the character of the signal; a long section without signal at the end = the silent groove.
 3. match_tracks - dynamic programming: finds the best assignment of sections to the expected order of tracks (with the option to
    leave out a false section or a missing track). Every assignment has a certainty; uncertainties and missing tracks are reported.
"""
from .i18n import tl, Note
import math
from dataclasses import dataclass, field
import numpy as np
from scipy import fft as sfft
from scipy import ndimage

FRAME_S = 0.05


class DetectionError(Exception):
    """The track detection failed - the text is meant for the user."""


# ================================================================== 1) features by frames
@dataclass
class Scan:
    fs: int
    n: int
    frame: int                 # frame length [samples]
    t: np.ndarray              # centre of the frame [s]
    lvl: np.ndarray            # level (>80 Hz) [dBFS RMS, mean of the channels]
    lvl2: np.ndarray           # level (>20 Hz) - so that the end of a sweep in the bass is also seen
    lbal: np.ndarray           # L − R [dB]
    corr: np.ndarray           # L/R correlation for the frame (−1…+1)
    fpk: np.ndarray            # dominant frequency [Hz]
    pfrac: np.ndarray          # share of power in the dominant peak (tonality)
    pfracw: np.ndarray         # share of power in the wide neighbourhood of the peak (±16 bins) - it also recognises a fast sweep in the treble, where the peak is smeared
    lfr: np.ndarray            # share of power below 30 Hz (impacts, rumble)


def _peak_feats(P, k_lo, df):
    """The dominant peak of the power spectrum above the bin `k_lo`: (frequency [Hz], share of power in the narrow neighbourhood, share in the wide neighbourhood ±16 bins,
    absolute power of the peak)."""
    Pt = P.copy()
    Pt[:, :k_lo] = 0.0
    tot = Pt.sum(axis=1) + 1e-30
    kp = np.argmax(Pt, axis=1)
    last = Pt.shape[1] - 1
    a = np.log(np.take_along_axis(Pt, np.clip(kp - 1, 0, None)[:, None], 1)[:, 0] + 1e-30)
    b = np.log(np.take_along_axis(Pt, kp[:, None], 1)[:, 0] + 1e-30)
    c = np.log(np.take_along_axis(Pt, np.clip(kp + 1, None, last)[:, None], 1)[:, 0] + 1e-30)
    den = a - 2 * b + c
    ok = den < -1e-9
    d = np.where(ok, 0.5 * (a - c) / np.where(ok, den, -1.0), 0.0)   # division only where the parabola is valid (without a RuntimeWarning at 0/0)
    cs = np.cumsum(Pt, axis=1)

    def win(lo_k, hi_k):
        hi = np.clip(kp + hi_k, None, last)
        lo = np.clip(kp - lo_k, 0, None)
        return (np.take_along_axis(cs, hi[:, None], 1)[:, 0] - np.take_along_axis(cs, lo[:, None], 1)[:, 0]) / tot
    ppk = win(4, 3) * tot                      # absolute power in the narrow neighbourhood of the peak
    return (kp + np.clip(d, -0.5, 0.5)) * df, win(4, 3), win(17, 16), ppk


_SCAN_KEYS = ("lvl", "lvl2", "lbal", "corr", "fpk", "pfrac", "pfracw", "lfr")


def _scan_frame_len(fs):
    return max(256, int(sfft.next_fast_len(int(round(FRAME_S * fs)))))


def scan_block(src, fr0, fr1, N):
    """Features of the frames [fr0, fr1) (frame length N samples): dict {key: array}. The blocks are independent of each other, so they can also be calculated by
    worker processes (see scan_features)."""
    fs = src.fs
    win = np.hanning(N).astype(np.float32)
    w2 = float(np.sum(win.astype(np.float64) ** 2))
    df = fs / N
    k80, k20, k30 = max(1, int(np.ceil(80.0 / df))), max(1, int(np.ceil(20.0 / df))), max(2, int(30.0 / df))
    k150 = max(2, int(np.ceil(150.0 / df)))
    x = src.read(fr0 * N, fr1 * N)
    if x.shape[1] < 2:
        raise DetectionError(tl("The file is mono - test LPs must be recorded in stereo."))
    x = x[:(fr1 - fr0) * N, :2].reshape(fr1 - fr0, N, 2).astype(np.float32)
    X = sfft.rfft(x * win[None, :, None], axis=1, workers=2)         # (frames, bins, 2)
    PL = (X[:, :, 0].real ** 2 + X[:, :, 0].imag ** 2)
    PR = (X[:, :, 1].real ** 2 + X[:, :, 1].imag ** 2)
    cross = (X[:, :, 0] * np.conj(X[:, :, 1])).real
    st = float(getattr(src, "stretch", 1.0))
    if st != 1.0:
        # a recording from 45 rpm: the spectrum levels are adjusted as at 33⅓ (the stylus velocity and RIAA at a higher frequency), so that the levels of the tracks
        # and their ratios agree with what the detection expects (see riaa.speed_comp)
        from . import riaa
        w2k = riaa.speed_comp_mag2(np.arange(PL.shape[1]) * df, st, getattr(src, "comp_eq", "riaa")).astype(np.float32)[None, :]
        PL, PR, cross = PL * w2k, PR * w2k, cross * w2k
    eL, eR = PL[:, k80:].sum(axis=1) + 1e-30, PR[:, k80:].sum(axis=1) + 1e-30
    scale = 2.0 / (N * w2)
    out = {}
    out["lvl"] = 10 * np.log10(np.maximum(0.5 * (eL + eR) * scale, 1e-20))
    e2 = 0.5 * (PL[:, k20:].sum(axis=1) + PR[:, k20:].sum(axis=1))
    out["lvl2"] = 10 * np.log10(np.maximum(e2 * scale, 1e-20))
    out["lbal"] = np.clip(10 * np.log10(eL / eR), -60, 60)
    den_cr = np.sqrt(eL.astype(np.float64)) * np.sqrt(eR.astype(np.float64))      # float64: the product eL*eR (≈1e-60) would underflow to 0 in float32 → 0/0 = NaN + a warning
    cr = cross[:, k80:].sum(axis=1).astype(np.float64) / np.maximum(den_cr, 1e-30)
    out["corr"] = np.clip(cr, -1, 1)
    Pfull = PL + PR
    f_a, pf_a, pw_a, pp_a = _peak_feats(Pfull, k20, df)
    f_b, pf_b, pw_b, pp_b = _peak_feats(Pfull, k150, df)
    # If the dominant peak in the whole band lies in the rumble region (below 120 Hz), but above 150 Hz there is a comparably strong tonal peak (the quiet end
    # of a sweep that would otherwise “jump” to the rumble), that one is used. A strong tone in the bass (a 100 Hz tone, the end of a downward sweep) is not disturbed by this.
    use_b = (f_a < 120.0) & (pp_b >= 0.02 * pp_a) & ((pf_b > 0.5) | ((f_b > 2000.0) & (pw_b > 0.6)))
    out["fpk"] = np.where(use_b, f_b, f_a)
    out["pfrac"] = np.where(use_b, pf_b, pf_a)
    out["pfracw"] = np.where(use_b, pw_b, pw_a)
    P_all = PL + PR
    out["lfr"] = P_all[:, 1:k30].sum(axis=1) / (P_all[:, 1:].sum(axis=1) + 1e-30)
    return out


def scan_block_task(path, fr0, fr1, N, stretch=1.0, comp_eq="riaa"):
    """A task for a worker process: the features of one block of the file `path`."""
    from . import parallel
    return scan_block(parallel._get_src(path, stretch, comp_eq), fr0, fr1, N)


def scan_features(src, progress=None, block_s=40.0, pool=None):
    """Features of all 50 ms frames of the file. `pool` (parallel.TrackPool) - the blocks are distributed among the worker processes."""
    fs = src.fs
    N = _scan_frame_len(fs)
    nfr_total = src.nframes // N
    if nfr_total < 40:
        raise DetectionError(tl("The recording is too short (%.1f s) to contain a whole side of an LP.") % src.duration)
    use_pool = pool is not None and pool.active
    if use_pool:
        block_s = min(block_s, 10.0)               # smaller blocks: at 192 kHz the worker processes do not take hundreds of MB extra
    blk = max(1, int(block_s / FRAME_S))
    blocks = [(fr0, min(nfr_total, fr0 + blk)) for fr0 in range(0, nfr_total, blk)]
    res = [None] * len(blocks)
    if use_pool and len(blocks) > 1:
        import concurrent.futures as cf
        try:
            futs = {pool.submit(scan_block_task, src.path, fr0, fr1, N, getattr(src, "stretch", 1.0), getattr(src, "comp_eq", "riaa")): i for i, (fr0, fr1) in enumerate(blocks)}
        except Exception:                          # the processes failed - we calculate it the old way in this process
            futs = {}
            pool.broken = True
        nd = 0
        for fut in cf.as_completed(list(futs)):
            try:
                res[futs[fut]] = fut.result()
            except DetectionError:
                raise
            except Exception:
                import traceback
                traceback.print_exc()
                pool.broken = True
                break
            nd += 1
            if progress:
                progress(tl("Looking for tracks in the recording… %d %%") % int(100 * nd / len(blocks)))
    for i, (fr0, fr1) in enumerate(blocks):
        if res[i] is None:
            res[i] = scan_block(src, fr0, fr1, N)
            if progress:
                progress(tl("Looking for tracks in the recording… %d %%") % int(100 * fr1 / nfr_total))
    cat = {k: np.concatenate([r[k] for r in res]) for k in _SCAN_KEYS}
    t = (np.arange(len(cat["lvl"])) + 0.5) * N / fs
    return Scan(fs=fs, n=src.nframes, frame=N, t=t, **{k: cat[k] for k in _SCAN_KEYS})


# ================================================================== 2) segmentation
@dataclass
class Segment:
    a: int                    # first frame
    b: int                    # after the last frame
    kind: str = "other"       # tone | sweep | noise | silent | other
    feat: dict = field(default_factory=dict)
    junk: bool = False

    def dur(self, scan):
        return (self.b - self.a) * FRAME_S


def _two_means_threshold(lv):
    ref = float(np.percentile(lv, 97))
    x = np.clip(lv, ref - 70.0, ref)
    c1, c2 = float(np.percentile(x, 10)), float(np.percentile(x, 90))
    for _ in range(40):
        thr = 0.5 * (c1 + c2)
        lo, hi = x[x <= thr], x[x > thr]
        if lo.size == 0 or hi.size == 0:
            break
        n1, n2 = float(lo.mean()), float(hi.mean())
        if abs(n1 - c1) + abs(n2 - c2) < 1e-3:
            c1, c2 = n1, n2
            break
        c1, c2 = n1, n2
    return 0.5 * (c1 + c2), c1, c2, ref


def _runs(mask):
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []
    cuts = np.flatnonzero(np.diff(idx) > 1) + 1
    return [(int(r[0]), int(r[-1]) + 1) for r in np.split(idx, cuts)]


def _grow_weak(act, weak, gap, min_weak_only):
    """Extends the strong sections by continuous weak tonal frames and also adds separate longer sections of a weak tonal signal."""
    both = act | weak
    runs = _runs(both)
    # bridging short gaps also in a weak signal
    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], r[1])
        else:
            merged.append(r)
    out = act.copy()
    for a, b in merged:
        if act[a:b].any() or (b - a) >= min_weak_only:
            out[a:b] = True
    return out


def load_detection_dump(path):
    """Loads the debug detection file (`*_detection.npz`, without audio) and returns (meta, Scan). The detection can be repeated offline from it
    (segment_frames → _match_side) - it serves for tuning the recognition of tracks from a recording that we do not have available."""
    import json
    d = np.load(path, allow_pickle=True)
    meta = json.loads(str(d["meta"]))
    t = d["t"].astype(np.float64)
    N = int(round((t[1] - t[0]) * meta["fs"]))
    return meta, Scan(fs=meta["fs"], n=meta["nframes"], frame=N, t=t,
                      **{k: d[k].astype(np.float64) for k in ("lvl", "lvl2", "lbal", "corr", "fpk", "pfrac", "pfracw", "lfr")})


def segment_frames(scan, min_s=1.5, bridge_s=0.4, silent_min_s=8.0):
    """Returns (segments, info). info: thr, floor_db, ref_db."""
    lv = scan.lvl
    thr, c_lo, c_hi, ref = _two_means_threshold(lv)
    if c_hi - c_lo < 10.0:
        raise DetectionError(tl("I did not find distinct sections of signal separated by silence in the recording (level difference only %.0f dB). Check that it "
                                "is a recording of a side of a test LP.") % (c_hi - c_lo))
    act = (lv > thr) | ((scan.lvl2 > thr + 8.0) & (scan.pfrac > 0.5))
    # a weak tonal signal (a quiet track, the end of a sweep after the RIAA roll-off): below the threshold, but clearly above the groove noise and purely tonal
    tonal_fr = (scan.pfrac > 0.5) | ((scan.fpk > 2000.0) & (scan.pfracw > 0.6))
    weak = tonal_fr & (lv > c_lo + 8.0) & (scan.fpk > 200.0)
    act = _grow_weak(act, weak, int(bridge_s / FRAME_S), int(8.0 / FRAME_S))
    # bridging short dips
    gap = int(bridge_s / FRAME_S)
    runs = _runs(act)
    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], r[1])
        else:
            merged.append(r)
    segs = []
    min_fr = int(min_s / FRAME_S)
    for a, b in merged:
        segs.append(Segment(a, b, junk=(b - a) < min_fr))
    # weak noise tracks (pink noise ~25 dB below the reference, i.e. below the signal threshold, but clearly above the silent groove)
    act_mask = np.zeros(len(lv), bool)
    for a, b in merged:
        act_mask[a:b] = True
    for a, b in _weak_noise_runs(scan, act_mask):
        segs.append(Segment(a, b))
    segs.sort(key=lambda z: z.a)
    junk = [s for s in segs if s.junk]
    core = _split_by_changes(scan, [s for s in segs if not s.junk])
    for s in core:
        _features(scan, s)
    _merge_sweep_tails(scan, core)
    _extend_sweep_tails(scan, core)
    nfr = len(lv)
    # a long section without signal = a candidate for the silent groove
    sil = []
    sil_fr = int(silent_min_s / FRAME_S)
    prev_end = 0
    for s in core + [Segment(nfr, nfr)]:
        if s.a - prev_end >= sil_fr and (prev_end > 0 or s.a > 0):
            q = Segment(prev_end, s.a, kind="silent")
            q.feat = dict(dur=q.dur(scan), lvl=float(np.median(lv[q.a:q.b])))
            sil.append(q)
        prev_end = max(prev_end, s.b)
    out = sorted(core + sil, key=lambda z: z.a)
    info = dict(thr=thr, floor_db=c_lo, ref_db=c_hi, junk=junk)
    return out, info


def _weak_noise_runs(scan, act_mask, min_s=8.0, bridge_s=0.5, min_sep_db=12.0):
    """Looks for long sections of STABLE weak noise (the pink noise on test LPs is ~20-25 dB quieter than the reference tones, i.e. below the signal threshold)
    that are clearly louder than the silent groove and separated from their surroundings by gaps at the level of the silent groove.
    Returns a list of (a, b) in frames. Nothing is returned if two levels (noise vs. silence) cannot be distinguished in the “low” part of the recording."""
    lv = scan.lvl
    low = ~act_mask
    if low.sum() < int(2 * min_s / FRAME_S):
        return []
    x = np.clip(lv[low], -110.0, 0.0)
    c1, c2 = float(np.percentile(x, 8)), float(np.percentile(x, 92))
    if c2 - c1 < min_sep_db:
        return []
    for _ in range(40):
        thr = 0.5 * (c1 + c2)
        lo_, hi_ = x[x <= thr], x[x > thr]
        if lo_.size == 0 or hi_.size == 0:
            return []
        n1, n2 = float(lo_.mean()), float(hi_.mean())
        if abs(n1 - c1) + abs(n2 - c2) < 1e-3:
            c1, c2 = n1, n2
            break
        c1, c2 = n1, n2
    if c2 - c1 < min_sep_db:
        return []
    thr = 0.5 * (c1 + c2)
    cand = low & (lv > thr)
    gap = int(bridge_s / FRAME_S)
    merged = []
    for r in _runs(cand):
        if merged and r[0] - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], r[1])
        else:
            merged.append(r)
    out = []
    blk = int(1.0 / FRAME_S)
    for a, b in merged:
        if b - a < int(min_s / FRAME_S):
            continue
        # stable level (medians over 1 s), without a tone (noise), not rumble
        nb = (b - a) // blk
        if nb < 4:
            continue
        med = np.array([np.median(lv[a + i * blk:a + (i + 1) * blk]) for i in range(nb)])
        if np.std(med) > 3.0:
            continue
        if np.median(scan.pfrac[a:b]) > 0.5 or np.median(scan.lfr[a:b]) > 0.5:
            continue
        # the level must differ clearly from the silent groove
        if float(np.median(lv[a:b])) < c1 + 0.6 * (c2 - c1):
            continue
        out.append((a, b))
    return out


def _merge_sweep_tails(scan, core, max_gap_s=0.6, max_tail_s=14.0):
    """The ends of sweeps that the detection tore off as a separate “tone” (a sudden change of level at the end: e.g. the last steps of the AP sweep 18-20 kHz have a 15 dB
    higher level; in the bass the last steps below ~45 Hz) are attached to the sweep if the frequency continues smoothly in the same direction."""
    changed = True
    while changed:
        changed = False
        order = sorted(core, key=lambda z: z.a)
        for k in range(len(order) - 1):
            a, nx = order[k], order[k + 1]
            fa, fn = a.feat, nx.feat
            if a.kind != "sweep" or nx.kind in ("silent", "sweep") or nx.junk:
                continue
            if (nx.a - a.b) * FRAME_S > max_gap_s or nx.dur(scan) > max_tail_s:
                continue
            fl, ff = fa.get("last_f", float("nan")), fa.get("first_f", float("nan"))
            nf0, nf1 = fn.get("first_f", float("nan")), fn.get("last_f", float("nan"))
            if not (np.isfinite(fl) and np.isfinite(ff) and np.isfinite(nf0) and np.isfinite(nf1)):
                continue
            up = fl > ff
            if up and 0.9 * fl <= nf0 <= 1.5 * fl and nf1 >= 0.95 * nf0:
                pass
            elif (not up) and 0.5 * fl <= nf0 <= 1.12 * fl and nf1 <= 1.05 * nf0:
                pass
            else:
                continue
            a.b = nx.b
            core.remove(nx)
            _features(scan, a)
            changed = True
            break


def _extend_sweep_tails(scan, core):
    """An upward sweep (e.g. the Ortofon 800 Hz - 50 kHz after the RIAA roll-off) has a quiet end below the level threshold at the finish. The section is extended by the frames that
    evidently continue the sweep: a tonal peak whose frequency keeps rising (not hum or noise)."""
    tonal = (scan.pfrac > 0.5) | ((scan.fpk > 2000.0) & (scan.pfracw > 0.6))
    n = len(scan.fpk)
    order = sorted(core, key=lambda z: z.a)
    for k, sg in enumerate(order):
        f = sg.feat
        if sg.kind != "sweep" or not (f.get("last_f", 0) > f.get("first_f", 1e9)):
            continue
        limit = order[k + 1].a - 1 if k + 1 < len(order) else n
        i = sg.b
        prev = float(np.median(scan.fpk[max(sg.a, sg.b - 8):sg.b]))
        last_ok, miss = sg.b - 1, 0
        while i < limit and miss < 5:
            fr = float(scan.fpk[i])
            if tonal[i] and prev * 0.95 <= fr <= prev * 1.35:
                prev, last_ok, miss = max(prev, fr), i, 0
            else:
                miss += 1
            i += 1
        if last_ok + 1 > sg.b:
            sg.b = last_ok + 1
            _features(scan, sg)


def _split_by_changes(scan, segs, win_s=0.6, min_len_s=12.0):
    """Splits long sections where the character of the signal suddenly changes (neighbouring tracks without a gap)."""
    W = int(win_s / FRAME_S)
    out = []
    for s in segs:
        L = s.b - s.a
        if s.kind == "silent" or L < int(min_len_s / FRAME_S) or L < 4 * W:
            out.append(s)
            continue
        sl = slice(s.a, s.b)
        lb = ndimage.median_filter(scan.lbal[sl], size=W, mode="nearest")
        cr = ndimage.median_filter(scan.corr[sl], size=W, mode="nearest")
        lv = ndimage.median_filter(scan.lvl2[sl], size=W, mode="nearest")
        lf = np.log2(np.maximum(ndimage.median_filter(scan.fpk[sl], size=W, mode="nearest"), 1.0))
        tonal = ndimage.median_filter(scan.pfrac[sl], size=W, mode="nearest") > 0.5
        h = W // 2
        score = np.zeros(L)
        for i in range(W, L - W):
            a_, b_ = slice(i - W, i), slice(i, i + W)
            sc = max(abs(np.median(lb[b_]) - np.median(lb[a_])) / 15.0,
                     abs(np.median(cr[b_]) - np.median(cr[a_])) / 1.0,
                     abs(np.median(lv[b_]) - np.median(lv[a_])) / 10.0)
            if tonal[a_].mean() > 0.8 and tonal[b_].mean() > 0.8:
                sc = max(sc, abs(np.median(lf[b_]) - np.median(lf[a_])) / 0.6)
            score[i] = sc
        cuts = []
        i = W
        while i < L - W:
            if score[i] >= 1.0:
                j = i
                while j + 1 < L - W and score[j + 1] >= 1.0:
                    j += 1
                k = i + int(np.argmax(score[i:j + 1]))
                if not cuts or k - cuts[-1] > int(1.5 / FRAME_S):
                    cuts.append(k)
                i = j + 1
            else:
                i += 1
        if not cuts:
            out.append(s)
            continue
        edges = [0] + cuts + [L]
        for a_, b_ in zip(edges[:-1], edges[1:]):
            if b_ - a_ >= int(1.5 / FRAME_S):
                out.append(Segment(s.a + a_, s.a + b_))
    return out


def _features(scan, s):
    sl = slice(s.a, s.b)
    n = s.b - s.a
    m0, m1 = s.a + int(0.15 * n), s.b - int(0.15 * n)
    mid = slice(m0, max(m1, m0 + 1))
    lvl, lbal, corr = scan.lvl[sl], scan.lbal[sl], scan.corr[sl]
    fpk, pf, lfr = scan.fpk[sl], scan.pfrac[sl], scan.lfr[sl]
    tonal = (pf > 0.4) | ((fpk > 2000.0) & (scan.pfracw[sl] > 0.6))
    f = dict(
        dur=n * FRAME_S, lvl=float(np.median(scan.lvl[mid])), lbal=float(np.median(scan.lbal[mid])),
        corr=float(np.median(scan.corr[mid])), tonal=float(np.mean(tonal)), lfr=float(np.median(lfr)))
    k = max(3, int(0.15 * n))
    f["trend"] = float(np.median(lvl[-k:]) - np.median(lvl[:k]))
    if tonal.sum() >= 8:
        ft, tt = fpk[tonal], (scan.t[sl])[tonal]
        lf = np.log2(np.maximum(ft, 1.0))
        f["fmed"] = float(np.median(ft))
        f["flo"], f["fhi"] = float(np.percentile(ft, 8)), float(np.percentile(ft, 92))
        f["frange"] = float(np.log2(f["fhi"] / max(f["flo"], 1.0)))
        # monotonicity: Spearman correlation of frequency with time
        r1 = np.argsort(np.argsort(lf))
        r2 = np.arange(len(lf))
        rho = float(np.corrcoef(r1, r2)[0, 1]) if len(lf) > 3 else 0.0
        f["rho"] = rho
        f["first_f"], f["last_f"] = float(np.median(ft[:max(3, len(ft) // 10)])), float(np.median(ft[-max(3, len(ft) // 10):]))
    else:
        f.update(fmed=float("nan"), flo=float("nan"), fhi=float("nan"), frange=0.0, rho=0.0, first_f=float("nan"), last_f=float("nan"))
    if f["tonal"] >= 0.5 and f["frange"] >= 1.0 and abs(f["rho"]) >= 0.85:
        s.kind = "sweep"
    elif f["tonal"] >= 0.5 and f["frange"] < 0.6:
        s.kind = "tone"
    elif f["tonal"] < 0.35 and f["lfr"] < 0.5:
        s.kind = "noise"
    else:
        s.kind = "other"
    s.feat = f


# ================================================================== 3) expected order and assignment
def _tracking_rel(um):
    """The expected level of the 315 Hz track with a deflection `um` [µm peak] relative to the 1 kHz / 5 cm/s RMS reference tones (in one channel) in dB.
    Velocity = 2π·f·x; the RIAA phono preamp raises 315 Hz relative to 1 kHz; the indicator `lvl` is the power mean of both channels, so
    a mono signal (L=R) is 3 dB higher than a signal in one channel only. Verified on a real recording (50 µm: +11.7 dB measured, +11.3 calculated)."""
    from . import riaa
    v_rms = 2 * math.pi * 315.0 * um * 1e-6 / math.sqrt(2.0)
    return 20 * math.log10(v_rms / 0.05) + float(riaa.playback_db(315.0)) + 3.01


def expected_tracks(lp_id, side):
    """List of the expected tracks of a side: dict(no, kind, f0, ...)."""
    E = []
    add = E.append
    if lp_id == "ap":
        if side in ("A", "1"):
            add(dict(no=1, kind="tone", f0=1000, ch="mono", rel=0))
            add(dict(no=2, kind="tone", f0=1000, ch="left", rel=0))
            add(dict(no=3, kind="tone", f0=1000, ch="right", rel=0))
            add(dict(no=4, kind="tone", f0=1000, ch="mono", rel=-20))
            add(dict(no=5, kind="tone", f0=10000, ch="mono", rel=-20))
            add(dict(no=6, kind="sweep", f_start=1000, f_end=20000, ch="mono", rel=-20))
            add(dict(no=7, kind="sweep", f_start=1000, f_end=20, ch="mono", rel=0))
            add(dict(no=8, kind="tone", f0=100, ch="mono", rel=0))
            add(dict(no=9, kind="multi", f0=(60, 4000), ch="mono", rel=None))
            add(dict(no=10, kind="tone", f0=3150, ch="mono", rel=0))
        else:
            add(dict(no=11, kind="ramp", f0=315, ch="mono", rel=None))
            add(dict(no=12, kind="noise", ch="mono", rel=None))
            add(dict(no=13, kind="noise", ch="anti", rel=None))
            add(dict(no=14, kind="tone", f0=1000, ch="anti", rel=0))
            add(dict(no=15, kind="sweep", f_start=1000, f_end=10, ch="anti", rel=-20))
            add(dict(no=16, kind="silent"))
    else:
        for no, ch in ((1, "left"), (2, "right"), (3, "left"), (4, "right")):
            add(dict(no=no, kind="sweep", f_start=800, f_end=50000, ch=ch, rel=None, dur=28.0))
        for no, ch in ((5, "left"), (6, "right"), (7, "left"), (8, "right")):
            add(dict(no=no, kind="tone", f0=1000, ch=ch, rel=0))
        for no in range(9, 15):
            um = 50 + 10 * (no - 9)
            add(dict(no=no, kind="tone", f0=315, ch="mono", rel=_tracking_rel(um), soft=True, um=um, group="tracking"))
        add(dict(no=15, kind="square", f0=370, ch="mono", rel=None))
    return E


def _cost(seg, ex, G, speed):
    """Mismatch of a section with the expected track: 0 = perfect; >2.4 = inadmissible."""
    f = seg.feat
    if ex["kind"] == "silent":
        return 0.0 if seg.kind == "silent" else 9.0
    if seg.kind == "silent":
        return 9.0
    c = 0.0
    k = seg.kind
    ek = ex["kind"]
    if ek in ("tone", "ramp", "multi", "square"):
        if k == "tone":
            pass
        elif k == "other" and ek in ("multi", "square"):
            c += 0.3
        elif k == "sweep" and f.get("frange", 0) < 1.6:
            c += 0.8
        else:
            c += 1.6
        fm = f.get("fmed", float("nan"))
        if np.isfinite(fm):
            tgts = ex["f0"] if isinstance(ex["f0"], tuple) else (ex["f0"],)
            d = min(abs(math.log2(fm / (t * speed))) for t in tgts)
            c += min(d / 0.1, 2.2)
        else:
            c += 1.0
        if ek == "ramp":
            tr = f.get("trend", 0.0)
            c += 0.0 if tr >= 4.0 else 0.8
        elif k == "tone" and f.get("trend", 0) > 6.0 and ek != "multi":
            c += 0.4
    elif ek == "sweep":
        if k == "sweep":
            fs_, fe_ = ex["f_start"], ex["f_end"]
            up_exp = fe_ > fs_
            up_obs = f["last_f"] > f["first_f"]
            c += 0.0 if up_exp == up_obs else 1.0
            lo_e, hi_e = max(min(fs_, fe_) * speed, 30.0), max(fs_, fe_) * speed     # below ~30 Hz the ridge cannot be seen in 50 ms frames
            dlo = abs(math.log2(max(f["flo"], 1.0) / lo_e))
            dhi = abs(math.log2(max(f["fhi"], 1.0) / hi_e))
            # the upper end of a sweep may be limited by sampling/response -> milder
            c += min(0.5 * dlo + 0.35 * dhi, 1.5)
        elif k == "other":
            c += 0.9
        else:
            c += 2.0
        if ex.get("dur"):
            c += min(abs(math.log(max(f["dur"], 0.1) / ex["dur"])) / 0.25, 1.5)
    elif ek == "noise":
        if k == "noise":
            pass
        elif k == "other":
            c += 0.7
        else:
            c += 2.0
    # channels
    ch = ex.get("ch")
    lb, cr = f.get("lbal", 0.0), f.get("corr", 0.0)
    if ch == "mono":
        c += 0.0 if (cr > 0.5 and abs(lb) < 8) else 1.2
    elif ch == "anti":
        c += 0.0 if (cr < -0.5 and abs(lb) < 8) else 1.2
    elif ch in ("left", "right"):
        sgn = 1.0 if ch == "left" else -1.0
        if sgn * lb > 10:
            pass
        elif sgn * lb < -10:
            c += 0.6          # the channels are probably swapped (wiring)
        else:
            c += 1.5
    # level relative to the reference of the side
    if G is not None and ex.get("rel") is not None and np.isfinite(f.get("lvl", float("nan"))):
        if ex.get("soft"):
            # a calculated (not entered) level, accuracy ~±1 dB: it decides with a missing track (a shift of the assignment by one)
            c += 1.0 * min(abs(f["lvl"] - G - ex["rel"]) / 3.0, 1.6)
        else:
            w = 0.25 if ex["kind"] == "sweep" else 0.5        # the mean level of a sweep depends on the response of the cartridge/RIAA
            c += w * min(abs(f["lvl"] - G - ex["rel"]) / 6.0, 1.6)
    return c


SKIP_TRACK = 1.3
MAX_MATCH = 2.4


def _skip_seg_cost(seg):
    if seg.kind == "silent":
        return 0.6
    f = seg.feat
    d = f.get("dur", 0.0)
    if d < 4.0:
        return 0.25
    return 0.8


def _dp(segs, exps, G, speed):
    m, n = len(segs), len(exps)
    INF = 1e9
    D = np.full((m + 1, n + 1), INF)
    B = [[None] * (n + 1) for _ in range(m + 1)]
    D[0, 0] = 0.0
    C = np.full((m, n), INF)
    for i in range(m):
        for j in range(n):
            c = _cost(segs[i], exps[j], G, speed)
            if c <= MAX_MATCH:
                C[i, j] = c
    for i in range(m + 1):
        for j in range(n + 1):
            d = D[i, j]
            if d >= INF:
                continue
            if i < m and d + _skip_seg_cost(segs[i]) < D[i + 1, j]:
                D[i + 1, j] = d + _skip_seg_cost(segs[i])
                B[i + 1][j] = ("skipseg", i, j)
            if j < n and d + SKIP_TRACK < D[i, j + 1]:
                D[i, j + 1] = d + SKIP_TRACK
                B[i][j + 1] = ("skiptrack", i, j)
            if i < m and j < n and C[i, j] < INF and d + C[i, j] < D[i + 1, j + 1]:
                D[i + 1, j + 1] = d + C[i, j]
                B[i + 1][j + 1] = ("match", i, j)
    i, j = m, n
    pairs = {}
    while (i, j) != (0, 0):
        op, pi, pj = B[i][j]
        if op == "match":
            pairs[pj] = (pi, C[pi, pj])
        i, j = pi, pj
    return pairs, float(D[m, n])


@dataclass
class Match:
    ex: dict
    seg: object = None          # Segment | None
    cost: float = 0.0
    confidence: float = 0.0
    side: str = ""
    swapped: bool = False       # a single-channel track has its signal in the opposite channel (L/R swapped)
    i0: int = 0                 # cut-out section in the original file [samples]
    i1: int = 0
    manual: bool = False        # the assignment was edited by the user (not the automatic detection)
    skip: object = None         # a missing tracking track: a short loud section in its place (the stylus jumped out of the groove) - dict(a, b, dur_s, lvl)


def match_tracks(segs, exps, speed=1.0):
    """Assigns sections to the expected tracks. Returns (list[Match], G)."""
    # pass 1 - without level
    pairs, _ = _dp(segs, exps, None, speed)
    offs = []
    for j, (i, c) in pairs.items():
        e = exps[j]
        if e.get("rel") is not None and not e.get("soft") and segs[i].kind in ("tone", "noise") and c < 1.6:
            offs.append(segs[i].feat["lvl"] - e["rel"])
    G = float(np.median(offs)) if len(offs) >= 2 else None
    pairs, total = _dp(segs, exps, G, speed)
    out = []
    for j, e in enumerate(exps):
        if j in pairs:
            i, c = pairs[j]
            mt = Match(e, segs[i], float(c), float(np.clip(1.0 - c / 2.0, 0.0, 1.0)))
            lb = segs[i].feat.get("lbal", 0.0)
            if e.get("ch") in ("left", "right") and abs(lb) > 10 and ((lb > 0) != (e["ch"] == "left")):
                mt.swapped = True
            out.append(mt)
        else:
            out.append(Match(e))
    return out, G


def skip_hint(m, matches, scan, thr=None, min_s=0.15, max_s=1.5, margin_db=8.0):
    """A missing track of the tracking test (50-100 µm) and in its place (between the neighbouring found tracks) only a short loud section: at this
    level the stylus jumped out of the groove and skipped (typically a pop and silence). Such a section is “scrap” for the detection (< 1.5 s), so it is searched for separately here.
    Returns dict(a, b, dur_s, lvl) [frames / s / dB] or None."""
    if m.ex.get("group") != "tracking" or m.seg is not None:
        return None
    same = [x for x in matches if x.side == m.side]
    if m not in same:
        return None
    k = same.index(m)
    prev = next((x for x in reversed(same[:k]) if x.seg is not None), None)
    nxt = next((x for x in same[k + 1:] if x.seg is not None), None)
    lv = np.asarray(scan.lvl, float)
    a_lo = int(prev.seg.b) if prev is not None else 0
    b_hi = int(nxt.seg.a) if nxt is not None else len(lv)
    if b_hi - a_lo < 3:
        return None
    if thr is None:
        thr = _two_means_threshold(lv)[0]
    ref = None
    if prev is not None and isinstance(prev.seg.feat, dict):
        ref = prev.seg.feat.get("lvl")
    best = None
    for a, b in _runs(lv[a_lo:b_hi] > thr):
        a, b = a + a_lo, b + a_lo
        dur = (b - a) * FRAME_S
        if not (min_s <= dur < max_s):
            continue
        lvl = float(np.percentile(lv[a:b], 85))
        if ref is not None and lvl < ref - margin_db:
            continue
        if best is None or lvl > best["lvl"]:
            best = dict(a=int(a), b=int(b), dur_s=float(dur), lvl=lvl)
    return best


def _settle_start(scan, a, b, quiet_s=1.5, max_skip_s=12.0, margin_db=5.0):
    """The beginning of the “truly silent” part of the silent groove: after the preceding track (e.g. a sweep to 10 Hz) the arm and the cartridge still ring for several seconds
    (the level > 20 Hz is 20 dB above the resting one). Returns the first frame from which the median level in the window `quiet_s` is close to the median of the whole groove."""
    l2 = np.asarray(scan.lvl2[a:b], float)
    w = int(quiet_s / FRAME_S)
    if len(l2) < int(20.0 / FRAME_S) or len(l2) < 3 * w:
        return a
    med = float(np.median(l2))
    for j in range(0, min(int(max_skip_s / FRAME_S), len(l2) - w)):
        if float(np.median(l2[j:j + w])) < med + margin_db:
            return a + j + (int(0.5 / FRAME_S) if j > 0 else 0)
    return a


def compute_cuts(matches, segs, scan, pad_s=1.5, silent_max_s=40.0):
    """Determines for every found track the section of the file to cut out (with a margin at the edges, within the gaps to the neighbours)."""
    fr = FRAME_S
    order = sorted(segs, key=lambda z: z.a)
    for m in matches:
        z = m.seg
        if z is None or z.kind == "manual":      # a manually entered time range does not change
            continue
        k = order.index(z)
        prev_b = order[k - 1].b if k > 0 else 0
        next_a = order[k + 1].a if k + 1 < len(order) else len(scan.lvl)
        a, b = z.a, z.b
        if z.kind == "silent":
            a2 = _settle_start(scan, a + int(1.0 / fr), b)
            b2 = min(b - int(1.0 / fr), a2 + int(silent_max_s / fr))
            ia, ib = a2, max(b2, a2 + int(5 / fr))
        else:
            f = z.feat
            ex = m.ex
            if ex["kind"] == "sweep" and ex["f_end"] < 100 and f.get("last_f", 0) > ex["f_end"] and f.get("first_f", 0) > f.get("last_f", 0):
                # a downward sweep: the end in the bass is not visible in the level measurement - it is calculated from the logarithmic law
                vis = (b - a) * fr
                rem = vis * math.log(f["last_f"] / ex["f_end"]) / max(math.log(f["first_f"] / f["last_f"]), 1e-3)
                b = int(min(b + min(rem, 15.0) / fr, next_a - 0.3 / fr))
            ia = max(a - int(pad_s / fr), prev_b + int(0.3 / fr), 0)
            ib = min(b + int(pad_s / fr), next_a - int(0.3 / fr), len(scan.lvl))
            if ib <= a:
                ib = min(len(scan.lvl), b + 1)
        m.i0 = int(ia * scan.frame)
        m.i1 = int(min(ib * scan.frame, scan.n))
    return matches


def _refine_groups(matches):
    """A group of similar tracks (tracking 50-100 µm): if one is missing, the differences of levels between neighbouring tracks decide on the assignment
    (the level grows with the amplitude 50 → 100 µm; the difference of neighbouring tracks is exactly 20·log10(µm₂/µm₁))."""
    idx = [i for i, m in enumerate(matches) if m.ex.get("group") == "tracking"]
    notes = []
    if len(idx) < 3:
        return notes
    # groups by sides
    groups = {}
    for i in idx:
        groups.setdefault(matches[i].side, []).append(i)
    for side, gi in groups.items():
        segs = [matches[i].seg for i in gi if matches[i].seg is not None]
        n, k = len(gi), len(segs)
        if k == n or k < 2:
            if k < n:
                notes.append(tl("Tracking (side %s): only %d of %d tracks were found - the assignment to the levels may be inaccurate.") % (side, k, n))
            continue
        segs = sorted(segs, key=lambda z: z.a)
        lv = np.array([z.feat["lvl"] for z in segs])
        ums = np.array([matches[i].ex["um"] for i in gi], float)
        lexp = 20 * np.log10(ums / ums[0])
        import itertools
        best = None
        for comb in itertools.combinations(range(n), k):
            e = lexp[list(comb)]
            off = np.median(lv - e)
            err = float(np.sum(np.abs(lv - off - e)))
            if best is None or err < best[0]:
                best = (err, comb)
        err, comb = best
        for m_i in gi:
            matches[m_i].seg = None
            matches[m_i].cost, matches[m_i].confidence = 0.0, 0.0
        for z, c in zip(segs, comb):
            m = matches[gi[c]]
            m.seg, m.cost = z, float(err / k)
            m.confidence = float(np.clip(1.0 - err / k / 1.5, 0.0, 1.0)) * (0.85 if k < n else 1.0)
        miss = [matches[gi[c]].ex["no"] for c in range(n) if c not in comb]
        notes.append(tl("Tracking (side %s): track %s is missing - I determined the assignment of the others by the growth of the level (50 → 100 µm).") %
                     (side, ", ".join(str(q) for q in miss)))
    return notes


def _build_exps(lp_id, sides, only=None):
    """The expected tracks of the chosen sides. only - the numbers of the tracks that the recording contains (a partial recording: e.g. {4, 5}); the others are not searched for.
    Without this information tracks with the same content (Ortofon 1 ≡ 3, 5 ≡ 7 …) and tracks distinguished only by level (AP 1 / 4) cannot be told apart reliably."""
    exps = []
    for sd in sides:
        side_id = ("1" if sd == "A" else "2") if lp_id == "ap" else sd
        for e in expected_tracks(lp_id, side_id):
            if only and e["no"] not in only:
                continue
            e = dict(e)
            e["side"] = sd
            exps.append(e)
    return exps


def _match_side(segs, scan, lp_id, sides, speed, only=None):
    exps = _build_exps(lp_id, sides, only)
    if not exps:
        raise DetectionError(tl("The entered tracks (%s) do not belong to the selected side of the LP.") % ", ".join(str(n) for n in sorted(only or [])))
    matches, G = match_tracks(segs, exps, speed)
    for m, e in zip(matches, exps):
        m.side = e["side"]
    notes = _refine_groups(matches)
    return matches, G, notes


def _quality(matches):
    """Mean certainty of the found tracks (0 if none is found)."""
    c = [m.confidence for m in matches if m.seg is not None]
    return float(np.mean(c)) if c else 0.0


def detect_side(src, lp_id, sides, speed=1.0, progress=None, pool=None, only=None):
    """The main function: finds the tracks in a recording of the chosen sides. sides = ["A"] / ["B"] / ["A", "B"].

    With an LP with different sides (Ultimate Analogue) and one chosen side it also checks the opposite one: if the recording evidently belongs to it,
    it uses it and points this out.
    Returns dict(matches=[Match…], scan, segments, info, G, notes, sides_used).
    """
    scan = scan_features(src, progress, pool=pool)
    segs, info = segment_frames(scan)
    if progress:
        progress(tl("Assigning sections to tracks…"))
    only = set(only) if only else None
    matches, G, notes = _match_side(segs, scan, lp_id, sides, speed, only)
    used = list(sides)
    if only:
        notes = [tl("Partial recording: looking only for tracks %s.") % ", ".join(str(n) for n in sorted(only))] + notes
    if lp_id == "ap" and len(sides) == 1 and not only:
        other = "B" if sides[0] == "A" else "A"
        q0 = _quality(matches)
        n0 = sum(m.seg is not None for m in matches)
        if q0 < 0.7 or n0 < 0.6 * len(matches):
            m2, G2, notes2 = _match_side(segs, scan, lp_id, [other], speed)
            q2 = _quality(m2)
            n2 = sum(m.seg is not None for m in m2)
            score0, score2 = q0 * n0 / max(len(matches), 1), q2 * n2 / max(len(m2), 1)
            if score2 > score0 + 0.2 and q2 >= 0.6:
                notes = [Note(tl("You chose side %s, but the recording corresponds to side %s - I am analysing it as side %s.") % (sides[0], other, other), "warn")] + notes2
                matches, G, used = m2, G2, [other]
    compute_cuts(matches, segs, scan)
    return dict(matches=matches, scan=scan, segments=segs, info=info, G=G, notes=notes, sides_used=used)
