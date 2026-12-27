"""Analysis of a whole side (or both sides) of an LP from a long recording: finding the tracks, analysis of each, a summary PDF report."""
from .i18n import tl, tl_side, dec
import datetime
import io
import os
import shutil
import sys
import tempfile
import traceback
from dataclasses import dataclass, field
import numpy as np

from . import crosscheck, __version__, APP_NAME, history, parallel, session
from .analyzers import needledrop
from .audioio import AudioSource
from .analyzers.common import AnalysisError
from .catalog import DROP_NO, get_lp, get_track
from .sides import DetectionError, Match, Segment, detect_side, skip_hint
from .wavio import WavError


@dataclass
class Entry:
    side: str
    ex: dict
    track: object
    status: str                    # ok | error | missing
    match: object = None
    result: object = None
    error: str = ""
    path: str = ""
    fs: int = 0
    page_start: int = 0            # first page of the track in the finished PDF (from 0) and the number of pages - for taking over with a repeated edit
    page_count: int = 0
    reused: bool = False           # result taken over from the previous analysis (the track was not recalculated)
    src: str = ""                  # when assembling the PDF: "new" (pages just created) | "old" (from the old PDF)
    part: tuple = (0, 0)           # (first page, count) in the source PDF when assembling ("new": in the PDF of the track `blob`, "old": in the old PDF report)
    blob: object = None            # PDF of the pages of the new track (bytes) for assembling the final report


@dataclass
class SideRun:
    lp_id: str
    sides: list
    files: list
    entries: list = field(default_factory=list)
    messages: list = field(default_factory=list)     # (level, text)
    maps: list = field(default_factory=list)          # (label, scan, segments, entries_of_job)
    pdf_path: str = ""
    debug_files: list = field(default_factory=list)   # debug files of the detection (without audio)
    created: str = ""
    seconds: float = 0.0
    jobs_info: list = field(default_factory=list)     # for saving the session: path, detection, manual edits and the items of every recording
    history_since: str = ""
    session_id: str = ""
    recomputed: list = field(default_factory=list)    # (side, track number) recalculated with a repeated edit
    reused: list = field(default_factory=list)        # (side, track number) taken over from the previous analysis


class UserCancelled(Exception):
    """The user cancelled the analysis (e.g. in the dialog for checking the track assignment)."""


class NothingChanged(Exception):
    """With a repeated edit of the tracks nothing changed compared with the previous analysis - there is nothing to recalculate."""


SIDE_NAME = {"A": "A", "B": "B"}



def num_s(v):
    return dec("%.1f" % v)


def trk_name(tr):
    """Name of a track for messages: “Track 5”, or “Needle drop” (track no. 0)."""
    return tl("Needle drop") if tr.no == DROP_NO else tl("Track %d") % tr.no


def drop_match(d, frame):
    """A Match for the needle drop (track no. 0) from the result of needledrop.side_drops: for the map of the recording it gets its own section `kind="drop"`."""
    seg = Segment(int(d["i0"] // frame), int(-(-int(d["i1"]) // frame)), kind="drop")
    mt = Match(ex=dict(no=DROP_NO, kind="drop", ch="mono", rel=None), seg=seg, cost=0.0, confidence=float(d["conf"]), side=d["side"],
               i0=int(d["i0"]), i1=int(d["i1"]), manual=False)
    mt.drop_ratio_db = float(d.get("ratio_db", 0.0))
    return mt

def side_title(lp_id, side):
    """The canonical side label (English): it is stored in the history and compared, so it is not translated; it is displayed via tl_side(side_title(...))."""
    if lp_id == "ap":
        return "side %s (%s)" % (side, "1" if side == "A" else "2")
    return "side %s" % side


def default_pdf_path(path, sides, outdir=None):
    stem = os.path.splitext(os.path.basename(path))[0]
    tag = "".join(sides) if len(sides) <= 2 else "AB"
    name = "%s_report_side-%s_%s.pdf" % (stem, tag, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    d = outdir or os.path.dirname(os.path.abspath(path))
    if not os.access(d, os.W_OK):
        d = os.path.join(os.path.expanduser("~"), "Documents", "VinylSetupAnalyzer")
        os.makedirs(d, exist_ok=True)
    return os.path.join(d, name)


def save_detection_dump(path_base, src, det, sides, setup, ses=None):
    """Saves a small debug detection file (without audio, ~0.5 MB): features by frames, found sections and the assignment of tracks.
    It helps to fine-tune the recognition of tracks when the whole (large) recording is not available. `ses` (optional) - the session data for restoring
    the edits and reusing the results (see session.py). Returns the path or ''."""
    import json
    try:
        sc = det["scan"]
        segs = det["segments"]
        meta = dict(app=__version__, file=os.path.basename(src.path) if hasattr(src, "path") else "", fs=int(getattr(src, "file_fs", src.fs)), nframes=int(src.nframes),
                    sides=list(sides), speed=float(setup.speed_factor), stretch=float(getattr(src, "stretch", 1.0)), thr=float(det["info"].get("thr", 0.0)),
                    floor_db=float(det["info"].get("floor_db", 0.0)), ref_db=float(det["info"].get("ref_db", 0.0)),
                    segments=[session.segment_to_dict(z) for z in segs],
                    matches=[session.match_to_dict(m, segs) for m in det["matches"]])
        if ses is not None:
            meta["session"] = ses
        out = path_base + "_detection.npz"
        np.savez_compressed(out, meta=np.array(json.dumps(meta, ensure_ascii=False)), t=sc.t.astype(np.float32),
                            **{k: getattr(sc, k).astype(np.float32) for k in ("lvl", "lvl2", "lbal", "corr", "fpk", "pfrac", "pfracw", "lfr")})
        return out
    except Exception:
        return ""


def _session_meta(job):
    """Session data of one recording for saving into the debug file (the automatic detection, manual edits, items with results)."""
    da = job["det_auto"]
    info = {k: float(da.get("info", {}).get(k, 0.0)) for k in ("thr", "floor_db", "ref_db")}
    return dict(path=job["path"], auto_segments=[session.segment_to_dict(z) for z in da["segments"]],
                auto_matches=[session.match_to_dict(m, da["segments"]) for m in da["matches"]], info=info,
                G=(float(da["G"]) if da.get("G") is not None else None), notes=list(da.get("notes", [])), review_state=job["review_state"],
                entries=[session.entry_to_dict(e) for e in job["entries"]])


def _reuse_blocker(prior, setup):
    """The reason why the results of the previous analysis cannot be taken over (an empty text = they can)."""
    if prior.ver != __version__:
        return tl("the program has a different version (%s → %s), the results would not be comparable") % (prior.ver or "?", __version__)
    if prior.setup != session.setup_dict(setup):
        return tl("the turntable or cartridge setup changed")
    mg = session.pdf_merger()
    if mg is None:
        return tl("the pypdf library for assembling the PDF is missing (install: pip install pypdf)")
    if not prior.pdf or not os.path.isfile(prior.pdf):
        return tl("the original PDF report no longer exists (%s)") % (os.path.basename(prior.pdf) if prior.pdf else "?")
    try:
        npages = len(mg[0](prior.pdf).pages)
    except Exception as ex:
        return tl("the original PDF report could not be opened (%s)") % ex
    for pj in prior.jobs:
        for d in pj.entries.values():
            if d.get("status") == "ok" and (not d.get("result") or d["pages"][1] <= 0 or d["pages"][0] + d["pages"][1] > npages):
                return tl("the data on the sides of the original report do not match")
    return ""


def _dirty_tracks(pj, matches, lp_id):
    """The set of (side, track number) that must be recalculated/overwritten because their cut (or assignment) changed compared with the previous
    analysis - including the tracks that depend on them (a complementary file: the opposite channel/reference; the summary of tracking)."""
    old = pj.entries
    dirty = set()
    for m in matches:
        key = (m.side, m.ex["no"])
        o = old.get(key)
        if o is None:
            dirty.add(key)
        elif m.seg is None:
            if o["status"] != "missing":
                dirty.add(key)
        elif o["status"] not in ("ok", "error") or o["i0"] != m.i0 or o["i1"] != m.i1:
            dirty.add(key)
    found = {(m.side, m.ex["no"]) for m in matches if m.seg is not None}
    changed = True
    while changed:
        changed = False
        for key in list(found - dirty):
            tr = get_track(lp_id, key[1])
            dep = tr.partner is not None and (key[0], tr.partner[0]) in dirty
            if not dep and tr.analyzer == "tracking":
                dep = any(k[0] == key[0] and k[1] < key[1] and get_track(lp_id, k[1]).analyzer == "tracking" for k in dirty)
            if dep:
                dirty.add(key)
                changed = True
    return dirty


def _assemble_pdf(out_pdf, sum_blob, old_pdf, entries, meta):
    """Assembles the resulting PDF: the summary (a PDF in memory `sum_blob`), then the pages of the tracks in order - new ones from their own PDFs (`Entry.blob`),
    unchanged ones from the old report `old_pdf`. Sets Entry.page_start/page_count."""
    PdfReader, PdfWriter = session.pdf_merger()
    keep = []
    ro = PdfReader(old_pdf) if old_pdf else None
    w = PdfWriter()
    rs = PdfReader(io.BytesIO(sum_blob))
    keep.append(rs)
    for pg in rs.pages:
        w.add_page(pg)
    pos = len(rs.pages)
    for e in entries:
        if e.src not in ("new", "old") or e.part[1] <= 0:
            e.page_start, e.page_count = 0, 0
            continue
        if e.src == "new":
            rd = PdfReader(io.BytesIO(e.blob))
            keep.append(rd)
        else:
            rd = ro
        for i in range(e.part[0], e.part[0] + e.part[1]):
            w.add_page(rd.pages[i])
        e.page_start, e.page_count = pos, e.part[1]
        pos += e.part[1]
    try:
        w.add_metadata({"/Title": meta["Title"], "/Creator": meta["Creator"]})
    except Exception:
        pass
    with open(out_pdf, "wb") as f:
        w.write(f)


def _analyze_tracks(plan, tasks, src, lp_id, run, say, record_history, workers, ctx):
    """Processes the tracks of one recording (in parallel in worker processes or in this process) and fills in their Entry (result, PDF pages,
    errors) in the order of the tracks. The records into the history are written only at the end, in the order of the tracks."""
    est = [parallel.est_task_bytes((m.i1 - m.i0) + ((t["partner"][1] - t["partner"][0]) if t["partner"] else 0), src.channels)
           for (_e, m, _tr), t in zip(plan, tasks)]
    n_req = parallel.choose_workers(est, parallel.requested_workers(workers))
    key_dir = tempfile.mkdtemp(prefix="vsa_run_")
    try:
        hist = history.load()                       # the state of the history after deleting the corrected measurements; the tracks are compared with it
        deps_idx, trk = {}, []
        for i, ((_e, _m, tr), t) in enumerate(zip(plan, tasks)):
            t["hist"], t["key_dir"] = hist, key_dir
            deps_idx[i] = []
            if tr.analyzer == "tracking":           # the summary of tracking needs the numbers of the earlier tracking tracks of the same analysis
                t["publish"], t["deps"], deps_idx[i] = True, [plan[j][2].no for j in trk], list(trk)
                trk.append(i)
        pool = ctx["pool"]
        if pool is None:
            pool = ctx["pool"] = parallel.TrackPool(n_req)
        order = parallel.submit_order([m.i1 - m.i0 for _e, m, _tr in plan], [deps_idx[i] for i in range(len(plan))])
        total = len(tasks)
        if pool.active:
            say(tl("Analysing %d tracks in parallel (%d processes)…") % (total, pool.n))

        def on_start(i):
            _e, m, tr = plan[i]
            say(tl("Analysing %s - %s (%d/%d)…") % (tl_side(side_title(lp_id, m.side)), trk_name(tr).lower() if tr.no == DROP_NO else tl("track %d") % tr.no, i + 1, total))

        def on_done(i, out, nd):
            if pool.active:
                say(tl("Analysing - %d of %d tracks done (latest track %d)…") % (nd, total, plan[i][2].no))

        outs = pool.run(tasks, order=order, on_done=on_done, on_start=on_start, src_for=lambda _p: src)
    finally:
        shutil.rmtree(key_dir, ignore_errors=True)
    new_recs = []
    for (e, m, tr), out in zip(plan, outs):
        if out["status"] == "ok":
            e.result = session.result_from_dict(out["result"], tr)
            e.src, e.part, e.blob = "new", (0, int(out["n_pages"])), out["pdf"]
            if out.get("record"):
                new_recs.append(out["record"])
        else:
            e.status, e.error = "error", out["error"]
            if out.get("kind") == "unexpected":
                run.messages.append(("bad", tl("%s (%s): unexpected error %s") % (trk_name(tr), tl_side(side_title(lp_id, m.side)), out.get("detail", ""))))
                if out.get("tb"):
                    print(out["tb"], file=sys.stderr)
            else:
                run.messages.append(("bad", "%s (%s): %s" % (trk_name(tr), tl_side(side_title(lp_id, m.side)), out["error"])))
    if new_recs:
        crosscheck.enrich_records(run, tasks[0]["setup"], new_recs)           # radius and estimate of the tangential error (IMD track) into the history record
    if record_history and new_recs:
        history.append_records(new_recs)


def _task_dict(src, m, tr, setup, note, record_history, side_label, since, by_side_no):
    """A task for a worker process (parallel.run_track) - one track."""
    partner = None
    if tr.partner:
        pm = by_side_no.get((m.side, tr.partner[0]))
        if pm is not None and pm.seg is not None:
            partner = (int(pm.i0), int(pm.i1))
    return dict(path=src.path, i0=int(m.i0), i1=int(m.i1), partner=partner, lp=tr.lp, no=tr.no, setup=setup, note=note,
                record_history=record_history, offset_s=m.i0 / src.fs, side_label=side_label,
                detect_note=(tl("needle drop found automatically (impact %.0f dB above the noise)") % m.drop_ratio_db) if getattr(m, "drop_ratio_db", None) else
                (tl("track assigned manually") if m.manual else tl("confidence of finding track %d %%") % int(round(100 * m.confidence))),
                conf=float(m.confidence), manual=bool(m.manual), since=since, hist=[], key_dir="", deps=[], publish=False)


def run_side_job(jobs, lp_id, setup, out_pdf, progress=None, note="", record_history=True, summary_builder=None, review=None, prior=None,
                 workers=None, only=None):
    """jobs = [(path_to_file, ["A"]), …]; e.g. [("lp.wav", ["A", "B"])] or [("a.wav", ["A"]), ("b.flac", ["B"])].

    review(file_name, fs, nsamples, det, sides) - an optional check of the track assignment by the user: returns the edited `det`
    (or raises UserCancelled). It is called after the automatic detection, before the analysis.

    prior - the previous analysis of the same recordings (session.load_prior): the detection is not repeated (the stored one is used), in the check
    of the assignment the manual edits are restored and only the tracks whose cut changed are recalculated; the others are taken over from its PDF report.
    If nothing changed, it raises NothingChanged.

    workers - the number of worker processes for the parallel analysis of tracks (None = automatically according to cores and memory, the environment variable
    VSA_WORKERS overrides it; 1 = everything in a single process). The result is the same with any number of processes.

    only - the numbers of the tracks that the recording contains (a partial recording after changing one parameter - see guide.recheck_after); only those are searched for.
    With an LP with different sides (AP) each file is judged only by the tracks of its side.

    Raises DetectionError/WavError with a readable text if nothing can be processed. Errors of individual tracks are written into the result.
    """
    import time
    t_start = time.time()
    lp = get_lp(lp_id)
    if session.pdf_merger() is None:
        raise DetectionError(tl("The pypdf library for assembling the PDF report is missing (install it with the command: pip install pypdf)."))
    want_drop = (not only) or (DROP_NO in only)           # the needle drop (track 0) is searched for in a recording of a whole side, or when a partial recording explicitly lists it
    if only and not [n for n in only if n != DROP_NO]:
        raise DetectionError(tl("The needle drop (track 0) is analysed as a separate track: in the main window select the LP → “Needle drop” and the file with the "
                                "drop. In a recording of a side the program finds it itself, before the first track."))
    only = set(n for n in only if n != DROP_NO) if only else None
    run = SideRun(lp_id=lp_id, sides=[s for _, ss in jobs for s in ss], files=[p for p, _ in jobs],
                  created=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    run.history_since = (prior.history_since or prior.created) if prior is not None else run.created

    def say(m):
        if progress:
            progress(m)

    block = ""
    if prior is not None:
        if len(prior.jobs) != len(jobs):
            raise DetectionError(tl("The previous analysis had %d recordings, now there are %d.") % (len(prior.jobs), len(jobs)))
        block = _reuse_blocker(prior, setup)
        if block:
            run.messages.append(("warn", tl("The results of the previous analysis cannot be taken over (%s) - all tracks will be recalculated.") % block))
    reuse_on = prior is not None and not block
    meta = {"Title": "%s - %s - %s" % (APP_NAME, lp.short, ", ".join(run.sides)), "Creator": "%s %s" % (APP_NAME, __version__)}
    any_dirty = False
    ctx = {"pool": None}               # group of worker processes (created at the first recording with tracks to analyse)
    wrote_pdf = False
    try:
        for jk, (path, sides_in_file) in enumerate(jobs):
            src = AudioSource(path, setup.stretch, getattr(setup, "phono_eq", "riaa"))
            try:
                pj = prior.jobs[jk] if prior is not None else None
                if pj is not None:
                    if pj.fs != getattr(src, "file_fs", src.fs) or pj.nframes != src.nframes or list(pj.sides) != list(sides_in_file):
                        raise DetectionError(tl("The file %s differs from the recording that was originally analysed (a different length or sample rate). Select the original file.") % os.path.basename(path))
                    say(tl("Loading the saved track detection…"))
                    da = pj.det_auto
                    det = dict(da, matches=list(da["matches"]), notes=list(da["notes"]))
                    if pj.review_state:
                        det["restore_state"] = pj.review_state
                    det["prior_cuts"] = {k: ((d["i0"], d["i1"]) if d["status"] != "missing" else None) for k, d in pj.entries.items()}
                else:
                    say(tl("Looking for the tracks in the file %s…") % os.path.basename(path))
                    if ctx["pool"] is None:       # the processes start at once: they help already when searching for tracks (blocks of the file) and then in the analysis
                        n0 = parallel.choose_workers([parallel.est_task_bytes(120.0 * src.fs, src.channels)] * 16, parallel.requested_workers(workers))
                        ctx["pool"] = parallel.TrackPool(n0)
                    det = detect_side(src, lp_id, sides_in_file, speed=setup.speed_factor,
                                      progress=lambda m: say(m), pool=ctx["pool"], only=only)
                det_auto = det
                entries_job = []
                for n in det["notes"]:
                    run.messages.append(("warn" if getattr(n, "kind", "") == "warn" else "info", n))
                if det["sides_used"] != list(sides_in_file):
                    run.sides = [s for s in run.sides if s not in sides_in_file] + list(det["sides_used"])
                    sides_in_file = list(det["sides_used"])
                if review is not None:
                    say(tl("Waiting for the track assignment check…"))
                    det = review(os.path.basename(path), src.fs, src.nframes, det, list(sides_in_file))
                    for n in det["notes"]:
                        if getattr(n, "kind", "") == "manual" and ("info", n) not in run.messages:
                            run.messages.append(("info", n))
                dump_base = os.path.splitext(out_pdf)[0] + ("" if len(jobs) == 1 else "_%d" % (len(run.maps) + 1))
                dump = save_detection_dump(dump_base, src, det, sides_in_file, setup)
                if dump:
                    run.debug_files.append(dump)
                found = [m for m in det["matches"] if m.seg is not None]
                if not found:
                    raise DetectionError(tl("None of the expected tracks could be found in the recording. Check that it is a recording of the correct side and the correct LP "
                                            "(%s).") % lp.short)
                total = len(det["matches"])
                run.messages.append(("ok" if len(found) == total else "warn",
                                     tl("%s: found %d of %d expected tracks.") % (os.path.basename(path), len(found), total)))
                # needle drop (track no. 0): searched for before the first found track of every side (only in a recording of a whole side, not in a partial one)
                drops = {}
                if want_drop:
                    say(tl("Looking for the needle drop at the start of the side…"))
                    try:
                        dl, dmsgs = needledrop.side_drops(src, det["matches"], sides_in_file, det["scan"].frame)
                    except Exception as ex:                         # searching for the drop must not bring down the analysis of the side
                        traceback.print_exc()
                        dl, dmsgs = [], [("info", tl("The needle drop could not be searched for (%s).") % ex)]
                    run.messages.extend(dmsgs)
                    drops = {d["side"]: drop_match(d, det["scan"].frame) for d in dl}
                matches_all, seen_sd = [], set()
                for m in det["matches"]:
                    if m.side not in seen_sd:
                        seen_sd.add(m.side)
                        if m.side in drops:
                            matches_all.append(drops[m.side])
                    matches_all.append(m)
                if record_history and pj is not None:                    # a drop that was no longer found must not stay in the history as a measurement
                    for sd in sides_in_file:
                        o = pj.entries.get((sd, DROP_NO))
                        if o and o.get("status") == "ok" and o.get("result") and sd not in drops:
                            history.drop_record(get_track(lp_id, DROP_NO).key, o["result"].get("created"))
                by_side_no = {(m.side, m.ex["no"]): m for m in matches_all}
                dirty = _dirty_tracks(pj, matches_all, lp_id) if (reuse_on and pj is not None) else None
                if dirty:
                    any_dirty = True
                plan = []                  # (Entry, match, track) tracks for analysis in this recording (in order)
                tasks = []                 # tasks for parallel.run_track (in the same order)
                for k, m in enumerate(matches_all, 1):
                    tr = get_track(lp_id, m.ex["no"])
                    key = (m.side, m.ex["no"])
                    old = pj.entries.get(key) if pj is not None else None
                    if record_history and old and old.get("status") == "ok" and old.get("result") and (dirty is None or key in dirty):
                        history.drop_record(tr.key, old["result"].get("created"))      # the corrected measurement replaces the wrong one, it is not compared with it
                    if m.seg is None:
                        try:
                            m.skip = skip_hint(m, det["matches"], det["scan"], (det.get("info") or {}).get("thr"))
                        except Exception:
                            m.skip = None
                        e = Entry(m.side, m.ex, tr, "missing", match=m, path=path, fs=src.fs)
                        run.entries.append(e)
                        entries_job.append(e)
                        if m.skip:
                            from .report import _mmss
                            run.messages.append(("warn", tl("Track %d (%s): the stylus probably jumped out of the groove - in its place there is only a short section of signal (%s s at %s in "
                                                            "the file), then silence. The cartridge therefore does not track the level of %g µm.") % (
                                tr.no, tl_side(side_title(lp_id, m.side)), num_s(m.skip["dur_s"]), _mmss(m.skip["a"] * det["scan"].frame / max(src.fs, 1)), m.ex.get("um", 0))))
                        else:
                            run.messages.append(("warn", tl("I did not find Track %d (%s) in the recording - %s.") % (
                                tr.no, tl_side(side_title(lp_id, m.side)), tl("the analysis will be skipped"))))
                        continue
                    if dirty is not None and key not in dirty:           # the cut did not change - we take over the result and the pages from the previous report
                        e = Entry(m.side, m.ex, tr, old["status"], match=m, path=path, fs=src.fs, error=old.get("error", ""), reused=True)
                        if old["status"] == "ok":
                            e.result = session.result_from_dict(old["result"], tr)
                            e.src, e.part = "old", (int(old["pages"][0]), int(old["pages"][1]))
                        else:
                            run.messages.append(("bad", "%s (%s): %s" % (trk_name(tr), tl_side(side_title(lp_id, m.side)), e.error)))
                        run.entries.append(e)
                        entries_job.append(e)
                        run.reused.append(key)
                        continue
                    run.recomputed.append(key)
                    e = Entry(m.side, m.ex, tr, "ok", match=m, path=path, fs=src.fs)
                    run.entries.append(e)
                    entries_job.append(e)
                    plan.append((e, m, tr))
                    tasks.append(_task_dict(src, m, tr, setup, note, record_history, side_title(lp_id, m.side), run.history_since, by_side_no))
                if tasks:
                    _analyze_tracks(plan, tasks, src, lp_id, run, say, record_history, workers, ctx)
                low = [m for m in found if m.confidence < 0.5 and not m.manual]
                for m in low:
                    run.messages.append(("warn", tl("Track %d (%s): low confidence of finding (%d %%).") % (m.ex["no"], tl_side(side_title(lp_id, m.side)), int(round(100 * m.confidence)))))
                if any(m.swapped for m in found):
                    run.messages.append(("warn", tl("The single-channel tracks (left/right) have the signal in the opposite channel than expected - the L/R channels are probably "
                                                    "swapped in the wiring (cartridge/cable/ADC input). The analysis processed them according to the actual signal.")))
                run.maps.append((os.path.basename(path), det["scan"], det["segments"], entries_job, sides_in_file))
                run.jobs_info.append(dict(path=path, src=src, det=det, det_auto=det_auto, review_state=det.get("review_state"), entries=entries_job,
                                          dump_base=dump_base, dump=dump, sides=list(sides_in_file)))
            finally:
                src.close()
        if ctx["pool"] is not None:
            ctx["pool"].close()
            ctx["pool"] = None
        if reuse_on and not any_dirty:
            raise NothingChanged(tl("The starts and ends of the tracks are the same as in the previous analysis - there is nothing to recalculate."))
        if reuse_on:
            multi = len(set(x[0] for x in run.recomputed + run.reused)) > 1
            names = ", ".join(("%s%d" % (sd, no)) if multi else str(no) for sd, no in run.recomputed)
            run.messages.insert(0, ("info", tl("Re-editing of the tracks: recalculated tracks %s; the others (%d) were taken over from the previous analysis unchanged.") % (
                names or tl("- none (only the omission of tracks changed)"), len(run.reused))))
        # summary at the beginning of the PDF
        from .summary import build_summary
        say(tl("Assembling the summary report…"))
        run.seconds = time.time() - t_start
        sum_blob = parallel.render_pdf(build_summary(run, setup), meta)
        say(tl("Assembling the PDF report…"))
        wrote_pdf = True
        _assemble_pdf(out_pdf, sum_blob, prior.pdf if reuse_on else None, run.entries, meta)
        for e in run.entries:
            e.blob = None
    except BaseException:
        if ctx["pool"] is not None:
            ctx["pool"].abort()
        if wrote_pdf:
            try:
                os.remove(out_pdf)            # we do not leave an unfinished PDF on disk
            except OSError:
                pass
        raise
    run.pdf_path = out_pdf
    run.seconds = time.time() - t_start
    _save_session(run, setup, note, prior)
    return run


def _save_session(run, setup, note, prior):
    """Saves the session (detection, manual edits, track results) so that one can return to the recording. Saving errors do not bring the analysis down."""
    try:
        dumps = []
        for j in run.jobs_info:
            ses = _session_meta(j)
            d = save_detection_dump(j["dump_base"], j["src"], j["det"], j["sides"], setup, ses=ses)
            if d:
                dumps.append(d)
        if len(dumps) != len(run.jobs_info):
            return
        run.debug_files = list(dumps)
        run.session_id = session.new_session_id(run.pdf_path)
        session.register(dict(id=run.session_id, lp=run.lp_id, sides=list(run.sides), files=[j["path"] for j in run.jobs_info], created=run.created,
                              history_since=run.history_since, pdf=run.pdf_path, dumps=dumps, ver=__version__,
                              note=note, setup=session.setup_dict(setup),
                              n_tracks=sum(1 for e in run.entries if e.status != "missing")))
    except Exception:
        traceback.print_exc()
