"""History of measurements: comparison with the previous measurement of the same track (for iterative tuning of VTA, azimuth, anti-skating)."""
from .i18n import tl, tl_side, src, canon_numbers, localize_numbers, from_legacy
import datetime
import json
import shutil
import os
import threading
import numpy as np
from .model import config_dir
from .analyzers.common import num

MAX_RECORDS = 3000      # the report of the development of the setup needs a long history (one record = one track of one analysis; a whole LP ≈ 16 records); 500 was enough for ~30 measurements
LOCK = threading.RLock()  # writes into the history (an analysis in a thread, editing a note in the History window) must not overlap: load → change → save is a single operation

# From which version of the program the results of the given type of analysis are comparable with today's (a change of the algorithm changes the meaning of the values, e.g. stepped sweeps
# in 0.4.1 (stepped sweeps in 0.4.0 underestimated the level with speed variation): the old “largest deviation of the response” were measured wrongly, comparing them would claim a worsening/improvement that did not happen).
COMPARABLE_SINCE = {"sweep": (0, 4, 1)}


def _ver(v):
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except Exception:
        return (0, 0, 0)


def _same_side(rec, side):
    """True if the record does not belong to another LP side than `side` (an empty label on any side = no restriction)."""
    rs = rec.get("side") or ""
    return not (side and rs and rs != side)


def prev_record(recs, track_key, stretch=1.0, before_ts=None, need_key=None, analyzer="", side=""):
    """The previous comparable measurement of the same track in the history `recs` or None: the same speed (stretch), the same LP side,
    a record older than `before_ts` ("YYYY-MM-DD HH:MM:SS"; None = any), containing `need_key` and coming from a version that measures the same way
    (COMPARABLE_SINCE). The same rules as for the comparison in the text of a track (compare)."""
    need = COMPARABLE_SINCE.get(analyzer, (0, 0, 0))
    best = None
    for r in recs:
        if r.get("track") != track_key or abs(float(r.get("stretch", 1.0)) - float(stretch)) >= 1e-3 or not _same_side(r, side):
            continue
        if before_ts and str(r.get("ts", "")) >= before_ts:
            continue
        if need_key is not None and need_key not in r.get("key", {}):
            continue
        if _ver(r.get("ver", "0.0.0")) < need:
            continue
        if best is None or str(r.get("ts", "")) >= str(best.get("ts", "")):
            best = r
    return best


def _path():
    return config_dir() / "history.json"


def _migrate_legacy(recs):
    """Records written by versions up to 0.11.1 hold Slovak texts (side labels, names of quantities) and the key "rms_Vertikálna"; in memory they are converted to the
    current English source texts (translated by tl() when displayed). Unknown texts (e.g. the user's own notes) stay unchanged."""
    for r in recs:
        if not isinstance(r, dict):
            continue
        if r.get("side"):
            r["side"] = from_legacy(r["side"])
        pr = r.get("primary")
        if isinstance(pr, list) and len(pr) > 1:
            pr[1] = from_legacy(pr[1])
        for m in r.get("metrics") or []:
            if isinstance(m, list) and m:
                m[0] = from_legacy(m[0])
        k = r.get("key")
        if isinstance(k, dict) and "rms_Vertikálna" in k:
            k["rms_Vertical"] = k.pop("rms_Vertikálna")


def load(include_excluded=False):
    """History of measurements. Records that the user EXCLUDED (`excluded`, see histedit.set_excluded) are not normally returned - they are not used as the previous
    measurement in a comparison, in the development of the setup or in the reports. `include_excluded=True` returns all (the History of measurements window and all writes)."""
    p = _path()
    if p.exists():
        try:
            recs = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return []
        if not isinstance(recs, list):
            return []
        try:
            from . import lpradius
            lpradius.migrate_records(recs)          # 0.9.12: the radius of the IMD track according to the real position on the record (in memory; it gets to disk at the next write)
        except Exception:
            pass
        _migrate_legacy(recs)
        return recs if include_excluded else [r for r in recs if not r.get("excluded")]
    return []


def excluded_count(lp_id=None):
    """Number of excluded records (one record = one track of one analysis) - in total or for one LP."""
    return sum(1 for r in load(include_excluded=True) if r.get("excluded") and (not lp_id or r.get("lp") == lp_id))


def _save(recs):
    """Writing the history: first into a temporary file, then renaming it - an interrupted write does not damage the existing history."""
    p = _path()
    tmp = p.with_name("%s.%d.%d.tmp" % (p.name, os.getpid(), threading.get_ident()))      # each thread's own temporary file
    try:
        if any(r.get("r_fix") for r in recs):                                    # the first write after the correction of the radii: a backup of the original file
            bak = p.with_name("history.pre-0.9.12.json")
            if p.exists() and not bak.exists():
                shutil.copy2(str(p), str(bak))
        tmp.write_text(json.dumps(recs[-MAX_RECORDS:], ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(str(tmp), str(p))
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _clean_key(key):
    return {k: float(v) for k, v in key.items() if isinstance(v, (int, float, np.floating)) and np.isfinite(v)}


# the smallest change of the primary value that we consider real (above the measurement noise): by key, otherwise by unit
MIN_DELTA_KEY = {"bad_frac_pct": 5.0, "onset_diff_abs": 1.0, "xtalk_db": 2.0, "azim_deg_abs": 0.15, "balance_abs": 0.15,
                 "sq_corr": 0.1, "dev_max_db": 0.5, "wrms_pct": 0.01, "imd_pct": 0.15, "purity_db": 1.5, "cancel_db": 2.0,
                 "nd_q": 0.7, "nd_peak_diff_db": 3.0}
MIN_DELTA_UNIT = {"dB": 0.5, "°": 0.1, "%": 0.05, "": 0.05}


def compare_and_record(res, record=True, since=None):
    """Adds res.history_cmp (rows of text) and adds a record to the history.

    `since` ("YYYY-MM-DD HH:MM:SS") - with the analysis of a whole side: the summary of tracking takes only the measurements from this session (not the old files)."""
    recs = load()
    compare(res, recs, since=since)
    if record:
        append_records([make_record(res)])              # the history is loaded again under the lock - in the meantime an edit of a note from the History window may have been added


def compare(res, recs, since=None):
    """Compares the result with the history `recs` (a list of records that the function does not change) and adds res.history_cmp and the conclusions.
    It reads or writes nothing on disk - thanks to that it can also be called from the worker processes in the parallel analysis."""
    track = res.track
    st = float(getattr(res.audio, "stretch", 1.0))
    # a measurement at 45 rpm is compared only with measurements at 45 rpm (and 33⅓ with 33⅓): a different speed = different physical conditions (stylus velocity, acceleration)
    # Ortofon: the same track is on both sides of the LP - side A is compared with side A (a record without a side label is compared with everything)
    side = getattr(res, "side_label", "") or ""
    same = [r for r in recs if r.get("track") == track.key and abs(float(r.get("stretch", 1.0)) - st) < 1e-3 and _same_side(r, side)]
    rows = []
    if res.primary:
        k, label, unit, lower_better = res.primary
        cur = res.key.get(k)
        need = COMPARABLE_SINCE.get(track.analyzer, (0, 0, 0))
        prev = next((r for r in reversed(same) if k in r.get("key", {}) and _ver(r.get("ver", "0.0.0")) >= need), None)
        if prev is not None and cur is not None:
            pv = prev["key"][k]
            d = cur - pv
            rows.append(tl("Previous measurement: %s (%s)%s") % (prev["ts"], os.path.basename(prev.get("file", "")),
                        (tl(" - note: ") + prev["note"]) if prev.get("note") else ""))
            rows.append(tl("%s: before %s %s → now %s %s (change %s %s)") % (
                label, num(pv, 3), unit, num(cur, 3), unit, num(d, 3, True), unit))
            tol = max(abs(pv) * 0.10, MIN_DELTA_KEY.get(k, MIN_DELTA_UNIT.get(unit, 0.0)), 1e-6)
            # IMD (Track 9): since 0.8.0 it is decomposed into AM (VTA, tracking) and PM (tangential error of the arm) - a change of the overall IMD may come from the geometry alone
            amp = None
            if track.analyzer == "imd" and k == "imd_pct":
                pk = prev.get("key", {})
                if all(x in res.key and x in pk for x in ("imd_am_pct", "imd_pm_pct")):
                    amp = (pk["imd_am_pct"], res.key["imd_am_pct"], pk["imd_pm_pct"], res.key["imd_pm_pct"])
                    rows.append(tl("   of which AM (VTA/tracking): %s → %s %%, PM (arm geometry): %s → %s %%") % tuple(num(x, 3) for x in amp))
            pm_only = False                     # the change of the overall IMD comes only from the phase component (geometry), the amplitude one (VTA) did not change
            if amp is not None and abs(d) > tol:
                am0, am1, pm0, pm1 = amp
                pm_only = abs(am1 - am0) <= max(abs(am0) * 0.10, 0.15) and abs(pm1 - pm0) > max(abs(pm0) * 0.10, 0.15)
            if abs(d) <= tol:
                verdict = tl("without a significant change")
                res.find("info", tl("Compared with the previous measurement (%s) no significant change in the value '%s'.") % (prev["ts"], label))
            elif pm_only:
                verdict = tl("IMPROVEMENT") if ((d < 0) if lower_better else (d > 0)) else tl("DETERIORATION")
                res.find("info", tl("Compared with the previous measurement (%s) the IMD changed %s → %s %%, but only its PHASE component (PM %s → %s %%) - that is "
                                    "determined by the arm geometry (tangential error), not by the VTA; the amplitude component (VTA/tracking) did not change (%s → %s "
                                    "%%). Therefore do not change or revert the VTA because of this change. Note: the PM at Track 9 is minimal at δ = 0 exactly at "
                                    "this radius, but the goal is agreement with the setup (Baerwald/Löfgren) - judge by the deviation from the entered geometry in "
                                    "the section Tonearm geometry.") % (prev["ts"], num(pv, 2), num(cur, 2), num(pm0, 2), num(pm1, 2), num(am0, 2), num(am1, 2)))
                verdict += tl(" (PM only - geometry)")
            else:
                better = (d < 0) if lower_better else (d > 0)
                verdict = tl("IMPROVEMENT") if better else tl("DETERIORATION")
                if better:
                    res.find("ok", tl("Compared with the previous measurement (%s) '%s' is better: %s → %s %s. Continue in the same direction in small steps until the improvement stops.") %
                             (prev["ts"], label, num(pv, 2), num(cur, 2), unit))
                else:
                    res.find("warn", tl("Compared with the previous measurement (%s) '%s' is worse: %s → %s %s. Revert the last change and try the opposite direction.") %
                             (prev["ts"], label, num(pv, 2), num(cur, 2), unit))
            rows.append(tl("Evaluation: ") + verdict)
        elif same:
            rows.append(tl("The previous measurement of this track has no comparable value (the new version of the program evaluates this track differently)."))
        else:
            rows.append(tl("The first measurement of this track in the history - there is nothing to compare with. After changing the setup repeat the measurement."))
    # summary of tracking in the session (the last 24 h)
    if track.analyzer == "tracking":
        cutoff = datetime.datetime.now() - datetime.timedelta(hours=24)
        best = {}
        for r in recs + [{"track": track.key, "ts": res.created, "key": res.key, "file": res.audio.path, "lp": track.lp, "stretch": st}]:
            if r.get("lp") != track.lp or not r.get("track", "").startswith(track.lp + ":"):
                continue
            if abs(float(r.get("stretch", 1.0)) - st) >= 1e-3:
                continue
            try:
                no = int(r["track"].split(":")[1])
            except Exception:
                continue
            if not (9 <= no <= 14) or "pass" not in r.get("key", {}):
                continue
            try:
                t_r = datetime.datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S")
                if t_r < cutoff or (since and r["ts"] < since):
                    continue
            except Exception:
                continue
            best[no] = r
        if len(best) > 1:
            rows.append(tl("Tracking summary %s (the latest measurement of each track):") % (tl("in this analysis of the side") if since else tl("in the last 24 h")))
            passed = []
            for no in sorted(best):
                kk = best[no]["key"]
                ok = kk.get("pass", 0) >= 1.0
                if ok:
                    passed.append(kk.get("um", 0))
                rows.append(tl("   Track %d (%g µm): %s - frames with distortion %s %%") % (no, kk.get("um", 0), tl("CLEAN") if ok else tl("FAILS"),
                                                                                num(kk.get("bad_frac_pct", 0), 1)))
            if passed:
                res.find("info", tl("The highest level tracked cleanly in this session: %g µm (%s).") % (max(passed), tl("according to this analysis of the side") if since else tl("according to the measurements of the last 24 h")))
    res.history_cmp = rows


def make_record(res):
    """A record of a measurement into the history (called after compare(), because the summary of the state `worst` also depends on its conclusions)."""
    track = res.track
    worst = "ok"
    for f in res.findings:
        if f.level == "bad":
            worst = "bad"
            break
        if f.level == "warn":
            worst = "warn"
    from . import __version__
    rec = {"ts": res.created, "ver": __version__, "lp": track.lp, "track": track.key, "file": res.audio.path, "note": res.user_note,
           "primary": ([res.primary[0], src(res.primary[1])] + list(res.primary[2:])) if res.primary else None, "key": _clean_key(res.key),
           "metrics": [[src(m.name), canon_numbers(m.value)] for m in res.metrics[:14]], "worst": worst,
           "side": res.side_label, "stretch": float(getattr(res.audio, "stretch", 1.0))}
    if getattr(res, "geom", None):
        rec["geom"] = dict(res.geom)
    return rec


def stub_record(res):
    """A shortened record (only what the summary of tracking reads): the parallel analysis publishes it right after the calculation, before the report is drawn."""
    return {"ts": res.created, "lp": res.track.lp, "track": res.track.key, "key": _clean_key(res.key), "file": res.audio.path,
            "stretch": float(getattr(res.audio, "stretch", 1.0))}


def append_records(new, recs=None):
    """Appends records to the end of the history (`recs` - the already loaded history, otherwise it is loaded). Write errors do not bring the analysis down."""
    with LOCK:
        recs = list(load(include_excluded=True) if recs is None else recs)          # the write is always over the WHOLE history (excluded records must not be lost)
        recs.extend(new)
        try:
            _save(recs)
        except Exception:
            pass


def drop_record(track_key, ts):
    """Removes from the history the record of the measurement of the track `track_key` from the time `ts` (with a corrected cut of the track it is replaced by a new measurement, so that the
    new measurement is not compared with its own wrong predecessor). Returns True if the record was found."""
    if not ts:
        return False
    with LOCK:
        recs = load(include_excluded=True)
        keep = [r for r in recs if not (r.get("track") == track_key and r.get("ts") == ts)]
        if len(keep) == len(recs):
            return False
        try:
            _save(keep)
        except Exception:
            return False
        return True


def last_for_track(track_key, side=None, recs=None):
    """The last record of a measurement of the given track (or None); `side` ("A"/"B") limits it to the measurement of the given side."""
    for r in reversed(recs if recs is not None else load()):
        if r.get("track") != track_key:
            continue
        if side and not str(r.get("side", "")).startswith("side %s" % side):
            continue
        return r
    return None


def last_by_track(lp_id, side=None, recs=None):
    """dict {track number: last record} for the given LP. `side` ("A"/"B") limits the records to the measurement of the given side
    (according to the side label stored with the analysis of a whole side)."""
    out = {}
    for r in (recs if recs is not None else load()):
        if r.get("lp") != lp_id:
            continue
        if side and not str(r.get("side", "")).startswith("side %s" % side):
            continue
        try:
            no = int(r.get("track", "").split(":")[1])
        except Exception:
            continue
        out[no] = r
    return out


def describe_record(r, with_metrics=True, header=True):
    """Text of the last measurement: date and time, file, the main value, state, selected quantities."""
    if not r:
        return tl("Not measured yet.")
    when = "%s%s" % (r.get("ts", "?"), (" (" + tl_side(r["side"]) + ")") if r.get("side") else "")
    lines = [tl("Last measurement: %s") % when if header else when]
    lines.append(tl("File: %s") % os.path.basename(r.get("file", "")))
    pr = r.get("primary")
    if pr and pr[0] in r.get("key", {}):
        lines.append("%s: %s %s" % (tl(pr[1]), num(r["key"][pr[0]], 3), pr[2]))
    st = {"ok": tl("OK"), "warn": tl("warning"), "bad": tl("problem")}.get(r.get("worst", ""), "")
    if st:
        lines.append(tl("State: %s") % st)
    if r.get("note"):
        lines.append(tl("Note: %s") % r["note"])
    if with_metrics and r.get("metrics"):
        lines.append("")
        lines.append(tl("Measured quantities:"))
        for nm, v in r["metrics"][:10]:
            lines.append("  %s: %s" % (tl(nm), localize_numbers(v)))
    return "\n".join(lines)
