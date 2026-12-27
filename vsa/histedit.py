"""Editing of notes of historical measurements (since 0.9.0). Without a GUI: used by the History of measurements window, it can also be called from another interface.

A note belongs to every history record (one record = one track of one analysis). A “measurement note” = the same note on all tracks
of one measurement (session - see `cmptable.group_records`); the note of a single track can also be edited separately.

Why the note matters: the comparison of measurements and the evaluation of a change (assess) find out from it WHAT you changed between the measurements (“VTA +0.5 mm”, “azimuth to the left”,
“tracking force 1.9 g”…). A note added afterwards is therefore used in the next comparison.
"""
from .i18n import tl
import datetime
import os
import shutil

from . import history

MAX_NOTE = 400
TS_FMT = "%Y-%m-%d %H:%M:%S"


def clean_note(text):
    """A one-line note without surrounding spaces, at most MAX_NOTE characters."""
    t = " ".join(str(text or "").split())
    return t[:MAX_NOTE]


def group_note(group):
    """Measurement note: the common note of all tracks; if they differ, the one from the newest record. Empty if no track has a note."""
    notes = [(str(r.get("ts", "")), r.get("note", "") or "") for r in group["recs"].values()]
    vals = {n for _, n in notes if n}
    if not vals:
        return ""
    if len(vals) == 1:
        return next(iter(vals))
    return max((x for x in notes if x[1]), key=lambda x: x[0])[1]


def notes_differ(group):
    """True if the tracks of the measurement have different notes (or only some have one)."""
    notes = {(r.get("note", "") or "") for r in group["recs"].values()}
    return len(notes) > 1


def _backup():
    """Before the first edit in this session of the program a backup of the history is saved (history.json.bak)."""
    p = history._path()
    b = p.with_name(p.name + ".bak")
    try:
        if p.exists() and not getattr(_backup, "done", False):
            shutil.copyfile(str(p), str(b))
            _backup.done = True
    except Exception:
        pass


def _backup_before_delete():
    """Before EVERY deletion of records a separate backup of the whole history is saved (history.json.<time>.before-deletion.bak) - it is never overwritten.
    Returns the path to the backup (or None if it failed: in that case nothing is deleted)."""
    p = history._path()
    try:
        if not p.exists():
            return None
        b = p.with_name("%s.%s.before-deletion.bak" % (p.name, datetime.datetime.now().strftime("%Y%m%d-%H%M%S")))
        n = 1
        while b.exists():
            n += 1
            b = p.with_name("%s.%s-%d.before-deletion.bak" % (p.name, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"), n))
        shutil.copyfile(str(p), str(b))
        return b
    except Exception:
        return None


def set_note(track_key, ts, note):
    """Sets the note of one record (track, time of the measurement). Returns True if the record was found and changed."""
    return set_notes([(track_key, ts)], note) > 0


def set_notes(keys, note):
    """Sets the note of the records [(track, ts), …] at once. Returns the number of changed records (a record with the same note is not counted)."""
    note = clean_note(note)
    want = {(k, t) for k, t in keys}
    n = 0
    stamp = datetime.datetime.now().strftime(TS_FMT)
    with history.LOCK:                                   # load → change → save at once: an analysis running in a thread does not add a record in the meantime that would be lost
        recs = history.load(include_excluded=True)       # the write is always over the WHOLE history, otherwise the excluded records would be lost
        for r in recs:
            if (r.get("track"), r.get("ts")) in want and (r.get("note", "") or "") != note:
                if not n:
                    _backup()
                r["note"] = note
                r["note_edited"] = stamp
                n += 1
        if n:
            history._save(recs)
    return n


def set_group_note(group, note):
    """Sets the same note to all tracks of a measurement. Returns the number of changed records."""
    return set_notes([(r.get("track"), r.get("ts")) for r in group["recs"].values()], note)


def rec_edited(rec):
    return rec.get("note_edited", "")


# ---------------------------------------------------------------- excluding and deleting measurements (since 0.9.3)
def rec_excluded(rec):
    return bool(rec.get("excluded"))


def group_excluded(group):
    """"all" - all records of the measurement are excluded; "some" - only some; "" - none."""
    flags = [rec_excluded(r) for r in group["recs"].values()]
    if flags and all(flags):
        return "all"
    return "some" if any(flags) else ""


def set_excluded(keys, flag=True):
    """Excludes (flag=True) or includes again (False) the records [(track, ts), …]. An excluded record stays in the history (and in the History of measurements window), but is not used
    as the previous measurement in a comparison, in the development of the setup or in the reports. Returns the number of changed records."""
    want = {(k, t) for k, t in keys}
    n = 0
    stamp = datetime.datetime.now().strftime(TS_FMT)
    with history.LOCK:
        recs = history.load(include_excluded=True)
        for r in recs:
            if (r.get("track"), r.get("ts")) in want and rec_excluded(r) != bool(flag):
                if not n:
                    _backup()
                if flag:
                    r["excluded"] = stamp
                else:
                    r.pop("excluded", None)
                n += 1
        if n:
            history._save(recs)
    return n


def set_group_excluded(group, flag=True):
    """Excludes / includes all tracks of a measurement. Returns the number of changed records."""
    return set_excluded([(r.get("track"), r.get("ts")) for r in group["recs"].values()], flag)


def delete_records(keys):
    """IRREVERSIBLY deletes the records [(track, ts), …] from the history (before that a separate backup of the whole history is saved - `_backup_before_delete`). Returns
    (number of deleted ones, path to the backup). If the backup fails, nothing is deleted and an exception is raised."""
    want = {(k, t) for k, t in keys}
    with history.LOCK:
        recs = history.load(include_excluded=True)
        keep = [r for r in recs if (r.get("track"), r.get("ts")) not in want]
        n = len(recs) - len(keep)
        if not n:
            return 0, None
        b = _backup_before_delete()
        if b is None:
            raise OSError(tl("The backup of the history could not be saved, so nothing was deleted."))
        history._save(keep)
    return n, b


def delete_group(group):
    """Deletes all tracks of a measurement. Returns (number of deleted records, path to the backup)."""
    return delete_records([(r.get("track"), r.get("ts")) for r in group["recs"].values()])
