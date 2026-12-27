"""Checking and manual editing of the assignment of tracks to the sections of the recording (logic without a GUI - can be tested separately).

For every expected track the model keeps one row: which section (a segment found by the detection) or a manually entered time range
belongs to it, or that it is missing in the recording. `apply()` assembles from that the edited result of the detection for `run_side_job`."""
from .i18n import tl, Note
import copy
import re
from dataclasses import dataclass
from typing import Optional

import numpy as np
from scipy import ndimage

from .sides import FRAME_S, Segment, compute_cuts, _features


def fmt_t(sec):
    sec = max(0.0, float(sec))
    return "%d:%04.1f" % (int(sec // 60), sec % 60)


def parse_time(txt):
    """'83,5' | '83.5' | '1:23.5' | '1:23' -> seconds; ValueError for an invalid input."""
    t = str(txt).strip().replace(",", ".")
    if not t:
        raise ValueError(tl("empty time"))
    if ":" in t:
        parts = t.split(":")
        if len(parts) > 3 or not all(re.fullmatch(r"\d+(\.\d+)?", p.strip()) for p in parts):
            raise ValueError(tl("invalid time"))
        v = 0.0
        for p in parts:
            v = v * 60.0 + float(p)
        return v
    if not re.fullmatch(r"\d+(\.\d+)?", t):
        raise ValueError(tl("invalid time"))
    return float(t)


@dataclass
class Row:
    orig: object                      # original Match from the detection
    seg: Optional[object] = None      # Segment (found by the detection, or manually created kind="manual")
    manual: bool = False
    t0: float = 0.0                   # displayed start [s] (only if seg is not None)
    t1: float = 0.0


class ReviewModel:
    def __init__(self, det, fs, n_samples=None):
        self.det = det
        self.fs = fs
        self.scan = det["scan"]
        self.n = n_samples if n_samples is not None else self.scan.n
        self.all_segments = list(det["segments"])
        self.segments = [s for s in self.all_segments if not s.junk]
        self.rows = []
        self.reset()
        self.prior_cuts = det.get("prior_cuts")          # {(side, number): (i0, i1) | None} from the previous analysis (a repeated edit)
        self.restored = self.load_state(det["restore_state"]) if det.get("restore_state") else 0

    # ---------------------------------------------------------------- state
    def reset(self):
        """Back to the automatic assignment (also the original automatically found sections - cancels the splits and merges)."""
        self.all_segments = list(self.det["segments"])
        self.segments = [s for s in self.all_segments if not s.junk]
        self.rows = []
        for m in self.det["matches"]:
            r = Row(orig=m, seg=m.seg, manual=False)
            if m.seg is not None:
                if m.i1 > m.i0:                      # we show the real cut that will be analysed (also with the margin at the edges)
                    r.t0, r.t1 = m.i0 / float(self.fs), m.i1 / float(self.fs)
                else:
                    r.t0, r.t1 = m.seg.a * FRAME_S, m.seg.b * FRAME_S
            self.rows.append(r)

    def _cut_range(self, i, seg):
        """Start and end time of the cut [s] that track `i` would get if the section `seg` belonged to it (the same as with the automatic assignment)."""
        m = copy.copy(self.rows[i].orig)
        m.seg = seg
        try:
            compute_cuts([m], self.segments, self.scan)
            if m.i1 > m.i0:
                return m.i0 / float(self.fs), m.i1 / float(self.fs)
        except ValueError:
            pass
        return seg.a * FRAME_S, seg.b * FRAME_S

    def row_cut(self, i):
        """(i0, i1) of the samples cut out for track `i` (the same as in `apply()`), or None if the track is not assigned."""
        r = self.rows[i]
        if r.seg is None:
            return None
        if not r.manual:
            return (int(r.orig.i0), int(r.orig.i1))
        if r.seg.kind == "manual":
            return (int(max(0, round(r.t0 * self.fs))), int(min(self.n, round(r.t1 * self.fs))))
        m = copy.copy(r.orig)
        m.seg = r.seg
        compute_cuts([m], self.segments, self.scan)
        return (int(m.i0), int(m.i1))

    def changed_rows(self, prior_cuts=None):
        """Rows whose cut differs from the previous analysis (`prior_cuts`: {(side, number): (i0, i1) | None}) - they are recalculated with
        a repeated edit. Without `prior_cuts` (the first analysis) it returns an empty list."""
        pc = prior_cuts if prior_cuts is not None else self.prior_cuts
        if pc is None:
            return []
        out = []
        for i, r in enumerate(self.rows):
            old = pc.get((r.orig.side, int(r.orig.ex["no"])))
            old = tuple(old) if old is not None else None
            if self.row_cut(i) != old:
                out.append(i)
        return out

    def segment_users(self, seg):
        return [i for i, r in enumerate(self.rows) if r.seg is seg]

    def state_text(self, i):
        r = self.rows[i]
        if r.seg is None:
            return tl("not found")
        if r.manual:
            return tl("manual")
        return tl("auto %d %%") % int(round(100 * r.orig.confidence))

    # ---------------------------------------------------------------- edits
    def assign_segment(self, i, seg):
        """Assigns the section `seg` to track `i` (if another track has it, that one loses the assignment)."""
        for j in self.segment_users(seg):
            if j != i:
                self.rows[j].seg, self.rows[j].manual = None, False
        r = self.rows[i]
        same_as_auto = (seg is r.orig.seg)
        r.seg, r.manual = seg, not same_as_auto
        if same_as_auto and r.orig.i1 > r.orig.i0:
            r.t0, r.t1 = r.orig.i0 / float(self.fs), r.orig.i1 / float(self.fs)
        else:
            r.t0, r.t1 = self._cut_range(i, seg)

    def assign_range(self, i, t0, t1):
        """A manually entered time range [s]."""
        if not (t1 > t0):
            raise ValueError(tl("The end must be later than the start."))
        dur_file = self.n / float(self.fs)
        if t0 >= dur_file:
            raise ValueError(tl("The start is after the end of the file (%s).") % fmt_t(dur_file))
        t1 = min(t1, dur_file)
        if t1 - t0 < 1.0:
            raise ValueError(tl("The section is shorter than 1 s."))
        seg = Segment(int(round(t0 / FRAME_S)), int(round(t1 / FRAME_S)), kind="manual")
        r = self.rows[i]
        r.seg, r.manual, r.t0, r.t1 = seg, True, float(t0), float(t1)

    def clear(self, i):
        r = self.rows[i]
        r.seg, r.manual = None, False

    # ---------------------------------------------------------------- splitting a section
    MIN_PART_S = 1.5
    MIN_TRACK_S = 1.05        # the shortest allowed manual range of a track [s] (assign_range rejects < 1 s)

    def split_segment(self, seg, t, assign=False):
        """Splits the found section `seg` at the time `t` [s] into two separate sections (e.g. two pink noise tracks without a distinct gap).
        The tracks that were assigned to the original section lose the assignment (they have to be assigned again) - unless `assign=True`:
        then the left part stays with the original track and the right one is assigned to the neighbouring still unassigned track. Returns (left, right)."""
        ta, tb = seg.a * FRAME_S, seg.b * FRAME_S
        if not (ta + self.MIN_PART_S <= t <= tb - self.MIN_PART_S):
            raise ValueError(tl("The cut must be inside the section (%s - %s) and at least %.1f s from its edges.") % (fmt_t(ta), fmt_t(tb), self.MIN_PART_S))
        k = int(round(t / FRAME_S))
        left, right = Segment(seg.a, k), Segment(k, seg.b)
        for part in (left, right):
            _features(self.scan, part)
        users = self.segment_users(seg)
        for j in users:
            self.rows[j].seg, self.rows[j].manual = None, False
        for lst in (self.segments, self.all_segments):
            if seg in lst:
                i = lst.index(seg)
                lst[i:i + 1] = [left, right]
        if assign and users:
            self._assign_pair(users[0], left, right)
        return left, right

    def _assign_pair(self, i, left, right):
        """After splitting: track `i` gets the left part; if the next (otherwise the previous) track of the same side is unassigned, it gets the right
        part (or the left one if it is the previous track)."""
        n = len(self.rows)
        side = self.rows[i].orig.side

        def free(j):
            return 0 <= j < n and self.rows[j].seg is None and self.rows[j].orig.side == side
        if free(i + 1):
            self.assign_segment(i, left)
            self.assign_segment(i + 1, right)
        elif free(i - 1):
            self.assign_segment(i - 1, left)
            self.assign_segment(i, right)
        else:
            self.assign_segment(i, left)

    def split_row(self, i, t, assign=True):
        """Splits the manually entered range of track `i` at the time `t` [s]: the left part stays with the track, the right one becomes a new section (assigned
        to the next unassigned track, if there is one). Returns the right section."""
        r = self.rows[i]
        if r.seg is None or r.seg.kind != "manual":
            raise ValueError(tl("Only a manually entered range can be split."))
        ta, tb = r.t0, r.t1
        if not (ta + self.MIN_PART_S <= t <= tb - self.MIN_PART_S):
            raise ValueError(tl("The cut must be inside the section (%s - %s) and at least %.1f s from its edges.") % (fmt_t(ta), fmt_t(tb), self.MIN_PART_S))
        k = int(round(t / FRAME_S))
        right = Segment(k, max(int(round(tb / FRAME_S)), k + 1))
        _features(self.scan, right)
        self.assign_range(i, ta, t)
        for lst in (self.segments, self.all_segments):
            lst.append(right)
            lst.sort(key=lambda z: z.a)
        n = len(self.rows)
        j = i + 1
        if assign and j < n and self.rows[j].seg is None and self.rows[j].orig.side == r.orig.side:
            self.assign_range(j, t, tb)
        return right

    def set_edge(self, i, edge, t):
        """Moves the start (edge=0) or the end (edge=1) of the assigned track `i` to the time `t` [s] (beyond the file and closer than MIN_TRACK_S to
        the other edge it is clipped). Turns an automatic section into a manually entered range. Returns (t0, t1)."""
        r = self.rows[i]
        if r.seg is None:
            raise ValueError(tl("The track has no section assigned."))
        dur = self.n / float(self.fs)
        t0, t1 = r.t0, r.t1
        if edge == 0:
            t0 = min(max(float(t), 0.0), t1 - self.MIN_TRACK_S)
        else:
            t1 = max(min(float(t), dur), t0 + self.MIN_TRACK_S)
        self.assign_range(i, t0, t1)
        return t0, t1

    def new_range(self, i, ta, tb):
        """A new manual range of track `i` (e.g. by dragging in the graph); the order of the edges and the limits of the file are handled."""
        ta, tb = sorted((float(ta), float(tb)))
        self.assign_range(i, max(ta, 0.0), tb)

    def row_at(self, t):
        """Index of the row (track) whose assigned range contains the time `t` [s], or None."""
        for i, r in enumerate(self.rows):
            if r.seg is not None and r.t0 <= t <= r.t1:
                return i
        return None

    def segment_at(self, t):
        """The found section (from the list of sections) that contains the time `t` [s], or None."""
        for sg in self.segments:
            if sg.a * FRAME_S <= t <= sg.b * FRAME_S:
                return sg
        return None

    def merge_with_next(self, seg):
        """Merges the section with the next section (the opposite of splitting). Returns the new section or None if there is nothing to merge with."""
        order = sorted(self.segments, key=lambda z: z.a)
        i = order.index(seg)
        if i + 1 >= len(order):
            return None
        nx = order[i + 1]
        if (nx.a - seg.b) * FRAME_S > 20.0:
            return None
        new = Segment(seg.a, nx.b)
        _features(self.scan, new)
        for z in (seg, nx):
            for j in self.segment_users(z):
                self.rows[j].seg, self.rows[j].manual = None, False
        for lst in (self.segments, self.all_segments):
            if seg in lst and nx in lst:
                i0 = lst.index(seg)
                lst[i0:i0 + 2] = [new]
        return new

    def suggest_cut(self, seg):
        """Proposes the time of a cut [s] inside a section: the place of the greatest change in the character of the signal (level, L/R correlation, balance) or
        of the deepest dip in level. Returns None if the section is too short."""
        sc = self.scan
        L = seg.b - seg.a
        W = max(4, int(1.0 / FRAME_S))
        if L < 2 * int(self.MIN_PART_S / FRAME_S) + 2 * W:
            return None
        sl = slice(seg.a, seg.b)
        lv = ndimage.median_filter(sc.lvl2[sl], size=3, mode="nearest")
        cr = ndimage.median_filter(sc.corr[sl], size=W, mode="nearest")
        lb = ndimage.median_filter(sc.lbal[sl], size=W, mode="nearest")
        lo = int(self.MIN_PART_S / FRAME_S) + W
        best_i, best = None, 0.0
        for i in range(lo, L - lo):
            a_, b_ = slice(i - W, i), slice(i, i + W)
            score = max(abs(np.median(cr[b_]) - np.median(cr[a_])) / 1.0,
                        abs(np.median(lb[b_]) - np.median(lb[a_])) / 15.0,
                        abs(np.median(lv[b_]) - np.median(lv[a_])) / 10.0)
            med = float(np.median(lv))
            dip = (med - float(np.min(lv[max(0, i - 2):i + 3]))) / 20.0     # dip in level (a gap between tracks)
            score = max(score, dip)
            if score > best:
                best, best_i = score, i
        if best_i is None:
            return None
        return (seg.a + best_i) * FRAME_S

    # ---------------------------------------------------------------- saving and restoring the edits
    STATE_VERSION = 1

    def to_state(self):
        """The user's edits as a JSON-compatible dictionary (the current sections and the assignment of every track). `load_state` restores them
        over a model from the same automatic detection."""
        rows = []
        for r in self.rows:
            d = {"side": r.orig.side, "no": int(r.orig.ex["no"])}
            if r.seg is None:
                d["mode"] = "none"
            elif r.manual and r.seg.kind == "manual":
                d.update(mode="range", t0=float(r.t0), t1=float(r.t1))
            elif r.manual:
                d.update(mode="seg", a=int(r.seg.a), b=int(r.seg.b))
            else:
                d["mode"] = "auto"
            rows.append(d)
        return {"v": self.STATE_VERSION, "segments": [[int(z.a), int(z.b)] for z in sorted(self.segments, key=lambda z: z.a)], "rows": rows}

    def load_state(self, st):
        """Restores the edits from `to_state()` (over a fresh model, i.e. after `reset()`). Returns the number of restored edits."""
        if not st or int(st.get("v", 0)) != self.STATE_VERSION:
            return 0
        nfr = len(self.scan.lvl)
        want = sorted({(int(a), int(b)) for a, b in st.get("segments", []) if 0 <= int(a) < int(b) <= nfr})
        if want:
            have = {(z.a, z.b): z for z in self.segments}
            for key, z in have.items():
                if key not in want:                  # the section has been split or merged in the meantime
                    for lst in (self.segments, self.all_segments):
                        if z in lst:
                            lst.remove(z)
            for a, b in want:
                if (a, b) not in have:
                    z = Segment(a, b)
                    _features(self.scan, z)
                    self.segments.append(z)
                    self.all_segments.append(z)
            self.segments.sort(key=lambda z: z.a)
            self.all_segments.sort(key=lambda z: z.a)
            for r in self.rows:                      # the original sections of the automatic detection that have disappeared are no longer valid
                if r.seg is not None and r.seg not in self.segments and r.seg.kind != "manual":
                    r.seg, r.manual = None, False
        by_ab = {(z.a, z.b): z for z in self.segments}
        idx = {(r.orig.side, int(r.orig.ex["no"])): i for i, r in enumerate(self.rows)}
        n = 0
        for d in st.get("rows", []):
            i = idx.get((d.get("side"), int(d.get("no", -1))))
            if i is None:
                continue
            mode = d.get("mode")
            try:
                if mode == "none":
                    self.clear(i)
                    n += 1
                elif mode == "seg" and (int(d["a"]), int(d["b"])) in by_ab:
                    self.assign_segment(i, by_ab[(int(d["a"]), int(d["b"]))])
                    n += 1
                elif mode == "range":
                    self.assign_range(i, float(d["t0"]), float(d["t1"]))
                    n += 1
            except (ValueError, KeyError, TypeError):
                continue
        return n

    # ---------------------------------------------------------------- result
    def apply(self):
        """Returns a copy of `det` with the edited assignments (matches). Unchanged rows stay as the detection found them."""
        out = []
        for r in self.rows:
            m = copy.copy(r.orig)
            if r.seg is None:
                m.seg, m.confidence, m.manual, m.i0, m.i1, m.swapped = None, 0.0, False, 0, 0, False
            elif not r.manual:
                pass                                   # original automatic assignment
            elif r.seg.kind == "manual":
                m.seg, m.confidence, m.manual, m.swapped = r.seg, 1.0, True, False
                m.i0 = int(max(0, round(r.t0 * self.fs)))
                m.i1 = int(min(self.n, round(r.t1 * self.fs)))
            else:                                      # another found section - the edges are calculated as with the automatic detection
                m.seg, m.confidence, m.manual, m.swapped = r.seg, 1.0, True, False
                compute_cuts([m], self.segments, self.scan)
            out.append(m)
        det = dict(self.det)
        det.pop("restore_state", None)
        det["matches"] = out
        det["segments"] = list(self.all_segments)
        det["review_state"] = self.to_state()
        n_manual = sum(1 for r in self.rows if r.manual or (r.seg is None and r.orig.seg is not None))
        notes = list(det.get("notes", []))
        if n_manual:
            notes.append(Note(tl("You adjusted the track assignment manually (%d changes).") % n_manual, "manual"))
        det["notes"] = notes
        return det

    def overlaps(self, min_overlap_s=1.0):
        """Pairs of rows whose assigned sections overlap by more than `min_overlap_s`."""
        # automatically found sections are compared by their core (without the margin at the edges of the cut - it may overlap with the silence next to it), manual ones by the entered range
        a = [(i, r.t0, r.t1) if r.seg.kind == "manual" else (i, r.seg.a * FRAME_S, r.seg.b * FRAME_S) for i, r in enumerate(self.rows) if r.seg is not None]
        out = []
        for x in range(len(a)):
            for y in range(x + 1, len(a)):
                if min(a[x][2], a[y][2]) - max(a[x][1], a[y][1]) > min_overlap_s:
                    out.append((a[x][0], a[y][0]))
        return out

    def changed(self):
        return any(r.manual or (r.seg is None) != (r.orig.seg is None) for r in self.rows)
