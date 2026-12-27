"""Session of the analysis of a whole LP side: storing the track detection, manual edits and the results of individual tracks so that one can
return to the recording (edit the starts/ends of the tracks again) without a new detection and recalculate only the changed tracks.

On disk (next to the PDF report):
  <report>_detection.npz   - features by frames, found sections, the automatic and the final assignment of tracks, manual edits, results of the tracks
In the settings directory:
  sessions.json           - a list of the last sessions (where the files are, which LP, when)
"""
from .i18n import tl
import json
import os
import time
from dataclasses import dataclass, field, asdict

import numpy as np

from . import edits as edits_mod
from .model import Audio, Finding, Metric, Result, config_dir
from .sides import Match, Segment, load_detection_dump, _build_exps

MAX_SESSIONS = 40
FORMAT = 1


# ---------------------------------------------------------------- JSON helpers
def jsonable(o):
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return jsonable(o.tolist())
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return float(o)
    if o is None or isinstance(o, (int, str)):
        return o
    return str(o)


def result_to_dict(res):
    """Numeric and text results of a track (without audio and graphs) - enough for the summary report and for reuse without a new analysis."""
    a = res.audio
    return {"window": list(res.window), "metrics": [[m.name, m.value, m.note] for m in res.metrics],
            "findings": [[f.level, f.text] for f in res.findings], "actions": list(res.actions), "extras": list(res.extras),
            "notes": [list(n) for n in res.notes], "key": jsonable(res.key), "primary": list(res.primary) if res.primary else None,
            "spec_fmax": res.spec_fmax, "spec_log": bool(res.spec_log), "partner_path": res.partner_path, "user_note": res.user_note,
            "created": res.created, "history_cmp": list(res.history_cmp), "offset_s": float(res.offset_s), "side_label": res.side_label,
            "detect_note": res.detect_note, "geom": jsonable(res.geom), "recheck": list(res.recheck), "edits": [edits_mod.to_dict(e) for e in getattr(res, "edits", [])], "audio": {"fs": (int(a.fs) if a.stretch == 1.0 else float(a.fs)), "bits": int(a.bits), "path": a.path, "fmt": a.fmt, "stretch": float(a.stretch)}}


def result_from_dict(d, track):
    a = d.get("audio", {})
    st = float(a.get("stretch", 1.0) or 1.0)
    audio = Audio(x=np.zeros((0, 2), np.float32), fs=(int(a.get("fs", 0)) if st == 1.0 else float(a.get("fs", 0))), bits=int(a.get("bits", 0)),
                  path=a.get("path", ""), fmt=a.get("fmt", "PCM"), stretch=st)
    pr = d.get("primary")
    return Result(track=track, audio=audio, window=tuple(d.get("window", (0.0, 0.0))),
                  metrics=[Metric(*m) for m in d.get("metrics", [])], findings=[Finding(*f) for f in d.get("findings", [])],
                  actions=list(d.get("actions", [])), extras=list(d.get("extras", [])), notes=[tuple(n) for n in d.get("notes", [])],
                  plots=[], key=dict(d.get("key", {})), primary=tuple(pr) if pr else None, spec_fmax=d.get("spec_fmax"),
                  spec_log=bool(d.get("spec_log", False)), partner_path=d.get("partner_path", ""), user_note=d.get("user_note", ""),
                  created=d.get("created", ""), history_cmp=list(d.get("history_cmp", [])), offset_s=float(d.get("offset_s", 0.0)),
                  side_label=d.get("side_label", ""), detect_note=d.get("detect_note", ""), geom=dict(d.get("geom", {}) or {}),
                  recheck=list(d.get("recheck", [])), edits=[edits_mod.from_dict(e) for e in d.get("edits", [])])


def segment_to_dict(z):
    return dict(a=int(z.a), b=int(z.b), kind=z.kind, feat=jsonable(z.feat), junk=bool(z.junk))


def segment_from_dict(d):
    return Segment(int(d["a"]), int(d["b"]), d.get("kind", "other"), dict(d.get("feat", {})), bool(d.get("junk", False)))


def match_to_dict(m, segs):
    return dict(no=int(m.ex["no"]), side=m.side, seg=(segs.index(m.seg) if (m.seg is not None and m.seg in segs) else -1),
                cost=float(m.cost), confidence=float(m.confidence), i0=int(m.i0), i1=int(m.i1), manual=bool(m.manual), swapped=bool(m.swapped))


def entry_to_dict(e):
    d = dict(side=e.side, no=int(e.track.no), status=e.status, error=e.error, pages=[int(e.page_start), int(e.page_count)],
             i0=int(e.match.i0) if e.match is not None else 0, i1=int(e.match.i1) if e.match is not None else 0)
    d["result"] = result_to_dict(e.result) if (e.status == "ok" and e.result is not None) else None
    return d


# ---------------------------------------------------------------- loading
@dataclass
class PriorJob:
    path: str
    fs: int
    nframes: int
    sides: list
    det_auto: dict                 # result of the automatic detection (matches, scan, segments, info, G, notes, sides_used)
    review_state: object = None    # manual edits (ReviewModel.to_state) or None
    entries: dict = field(default_factory=dict)      # (side, track number) -> dictionary entry_to_dict


@dataclass
class Prior:
    lp_id: str
    sides: list
    created: str
    history_since: str
    ver: str
    setup: dict
    note: str
    pdf: str
    jobs: list
    sid: str = ""


def load_job(dump_path, lp_id):
    """Loads one recording from the debug detection file (`*_detection.npz`) saved by the new version. Raises ValueError if it does not contain
    the data for restoring the session."""
    meta, scan = load_detection_dump(dump_path)
    ses = meta.get("session")
    if not ses or "auto_matches" not in ses or "auto_segments" not in ses:
        raise ValueError(tl("The file %s contains no data for restoring the session (it was created by an older version of the program).") % os.path.basename(dump_path))
    segs = [segment_from_dict(z) for z in ses["auto_segments"]]
    sides_used = list(meta["sides"])
    exps = _build_exps(lp_id, sides_used)
    matches = []
    for e, d in zip(exps, ses["auto_matches"]):
        k = int(d["seg"])
        matches.append(Match(ex=e, seg=(segs[k] if 0 <= k < len(segs) else None), cost=float(d.get("cost", 0.0)),
                             confidence=float(d.get("confidence", 0.0)), side=d["side"], swapped=bool(d.get("swapped", False)),
                             i0=int(d["i0"]), i1=int(d["i1"]), manual=False))
    det = dict(matches=matches, scan=scan, segments=segs, info=dict(ses.get("info", {})), G=ses.get("G"), notes=list(ses.get("notes", [])),
               sides_used=sides_used)
    ents = {(d["side"], int(d["no"])): d for d in ses.get("entries", [])}
    return PriorJob(path=ses.get("path", meta.get("file", "")), fs=int(meta["fs"]), nframes=int(meta["nframes"]), sides=sides_used,
                    det_auto=det, review_state=ses.get("review_state"), entries=ents)


# ---------------------------------------------------------------- list of sessions
def _index_path():
    return config_dir() / "sessions.json"


def _load_index():
    try:
        d = json.loads(_index_path().read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def register(info):
    """Writes the session to the beginning of the list (the newest first). `info`: id, lp, sides, files, created, pdf, dumps, ver, note, setup, history_since."""
    idx = [x for x in _load_index() if x.get("id") != info["id"]]
    idx.insert(0, jsonable(info))
    try:
        _index_path().write_text(json.dumps(idx[:MAX_SESSIONS], ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def list_sessions(lp_id=None, sides=None):
    """Sessions whose debug files still exist (the newest first); optionally only for the given LP and sides (contains at least one of them)."""
    out = []
    for x in _load_index():
        if lp_id and x.get("lp") != lp_id:
            continue
        if sides and not (set(sides) & set(x.get("sides", []))):
            continue
        if not x.get("dumps") or not all(os.path.isfile(p) for p in x["dumps"]):
            continue
        out.append(x)
    return out


def load_prior(info):
    """Loads a session from the list (`list_sessions`) into `Prior`. Raises ValueError/OSError with a readable text for damaged files."""
    jobs = [load_job(p, info["lp"]) for p in info["dumps"]]
    return Prior(lp_id=info["lp"], sides=list(info["sides"]), created=info.get("created", ""), history_since=info.get("history_since") or info.get("created", ""),
                 ver=info.get("ver", ""), setup=dict(info.get("setup", {})), note=info.get("note", ""), pdf=info.get("pdf", ""), jobs=jobs, sid=info["id"])


def new_session_id(out_pdf):
    return "%s-%d" % (os.path.splitext(os.path.basename(out_pdf))[0], int(time.time()))


def setup_dict(setup):
    return jsonable(asdict(setup))


# ---------------------------------------------------------------- PDF
def pdf_merger():
    """(PdfReader, PdfWriter) from the pypdf library (or PyPDF2), or None if it is not installed."""
    try:
        from pypdf import PdfReader, PdfWriter
        return PdfReader, PdfWriter
    except Exception:
        try:
            from PyPDF2 import PdfReader, PdfWriter
            return PdfReader, PdfWriter
        except Exception:
            return None
