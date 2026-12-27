"""Setup guide (since 0.9.0): which tracks belong to which parameter and what to measure again after a change.

The module is deliberately independent of the GUI (no tkinter, matplotlib or numpy) - the data and the functions can be used by any interface (the current menu, a future UI, a CLI):

  * `PARAMS` - the parameters that are set on a turntable (geometry, tracking force, anti-skating, VTA, azimuth, load, resonance, RIAA/gain, speed, rumble),
    in the recommended order of tuning; for each a list of tracks for every test LP (main / check / indirect) with the reason;
  * `COUPLING` - couplings: what a change of a parameter also affects indirectly (and after the change it has to be verified with a check track);
  * `tracks_for(param, lp_id)` - tracks suitable for setting a parameter (for the menu and navigation in the app);
  * `recheck_after(params, lp_id, history=None)` - a MINIMAL recording plan after a change: only the necessary tracks (main + check for the connected parameters
    + the mandatory reference tracks), grouped by the sides of the LP, with an estimate of the time compared to recording the whole LP;
  * `params_for_track(lp_id, no)` - which parameters can be tuned according to the given track (for recommendations directly in the report of the track).

What a main and what a check track is:
  main       - a track on which the change of a parameter is directly visible (always repeat it),
  check      - a track that a change of the parameter affects indirectly (coupling); it is enough to measure it once after the change is finished,
  indirect   - a track from which the parameter can be judged only approximately (e.g. VTA from the Ortofon Test Record, which has no IMD track),
  reference  - a track without which the main track cannot be evaluated (e.g. Track 4 for Track 5; they are recorded with the same gain).

The couplings and the “check” tracks are general knowledge about turntables (not a proof from a particular measurement) - and they are worded as such in the report.
"""
from .i18n import tl, is_note
from dataclasses import dataclass, field

from . import catalog

MAIN, CONTROL, INDIRECT, REFERENCE = tl("main"), tl("check"), tl("indirect"), tl("reference")
_ROLE_RANK = {MAIN: 3, INDIRECT: 2, CONTROL: 2, REFERENCE: 1}


@dataclass
class Rel:
    no: int
    role: str
    why: str


@dataclass
class Param:
    id: str
    label: str
    short: str                     # short name for the menu
    what: str                      # what is being set and what it affects (one or two sentences)
    tag: str = ""                  # tag in `assess.TAGS` (if it exists)
    tracks: dict = field(default_factory=dict)       # lp_id -> [Rel]
    notes: dict = field(default_factory=dict)        # lp_id -> note (e.g. that the LP does not cover the given parameter)


R = Rel
PARAMS = [
    Param("geometria", tl("Tonearm geometry (overhang, angle, cartridge rotation)"), tl("Geometry"), tl("Rotation of the cartridge in the headshell, its shift forward/backward and the shift of the arm base (micrometer). It influences "
                                                                                                       "the tangential error (phase component of the IMD), distortion and skating."), tag="geometria",
          tracks={"ap": [R(9, MAIN, tl("IMD track: the phase (PM) component of the IMD gives an estimate of the tangential error (TAE) at the radius of Track 9")),
                         R(1, CONTROL, tl("1 kHz reference tone - verification that neither the level nor the L-R phase moved (the geometry estimate uses them)")),
                         R(11, CONTROL, tl("changing the cartridge angle changes the skating - verify the anti-skating")),
                         R(2, CONTROL, tl("when rotating the cartridge in the headshell the azimuth may have rotated")), R(3, CONTROL, tl("(pair to Track 2)"))],
                  "ortofon": [R(9, CONTROL, tl("groove tracking changes with the cartridge angle (skating) - verify the highest levels handled")),
                              R(5, CONTROL, tl("crosstalk/azimuth may have shifted when the cartridge was rotated")), R(6, CONTROL, tl("(pair to Track 5)"))]},
          notes={"ortofon": tl("The Ortofon Test Record has no IMD track - you cannot verify the geometry from it electronically (use the Ultimate Analogue Test LP, Track 9, or a mechanical protractor).")}),
    Param("vtf", tl("Tracking force (VTF)"), tl("Tracking force"), tl("Stylus tracking force: the ability to track the groove (distortion onset at high levels), skating, arm resonance and slightly also the SRA."), tag="vtf",
          tracks={"ap": [R(11, MAIN, tl("315 Hz amplitude ramp up to +12 dB: at a low tracking force the distortion shows earlier")),
                         R(6, CONTROL, tl("the tracking force changes the response in the treble (damping, SRA)")), R(15, CONTROL, tl("vertical sweep: the tracking force changes the arm-cartridge resonance")),
                         R(9, CONTROL, tl("the tracking force slightly changes the SRA - check the IMD"))],
                  "ortofon": [R(14, MAIN, tl("the highest tracking level (100 µm) - the strictest test of the tracking force")), R(13, MAIN, "90 µm"), R(12, MAIN, "80 µm"),
                              R(11, MAIN, "70 µm"), R(10, MAIN, "60 µm"), R(9, MAIN, "50 µm"),
                              R(1, CONTROL, tl("sweep: the tracking force changes the response in the treble"))]},
          notes={"ortofon": tl("The tracking tracks 9-14 are sorted by difficulty; to verify, the borderline level is enough (the last one handled and the first one the stylus did not handle) - the app can determine it from the last recording.")}),
    Param("antiskate", tl("Anti-skating"), tl("Anti-skating"), tl("Force against skating (the pull of the arm towards the centre): the difference between the left and right channel at high levels, crosstalk and azimuth."), tag="antiskate",
          tracks={"ap": [R(11, MAIN, tl("the left channel is on the inner and the right on the outer groove wall: the distortion should begin in both channels equally")),
                         R(14, CONTROL, tl("vertical signal (out of phase) - a second confirmation of the anti-skating according to the LP instructions")),
                         R(2, CONTROL, tl("anti-skating influences azimuth/crosstalk")), R(3, CONTROL, tl("(pair to Track 2)"))],
                  "ortofon": [R(14, MAIN, tl("100 µm: the difference between the L and R channel shows whether the anti-skating is correct")), R(13, MAIN, "90 µm"), R(12, MAIN, "80 µm"),
                              R(5, CONTROL, tl("anti-skating influences azimuth/crosstalk")), R(6, CONTROL, tl("(pair to Track 5)"))]}),
    Param("vta", tl("VTA / SRA (arm height)"), tl("VTA / SRA"), tl("Height of the rear part of the arm: the angle of the stylus relative to the groove (SRA). It influences the intermodulation distortion, the vertical component and slightly also the azimuth."), tag="vta",
          tracks={"ap": [R(9, MAIN, tl("IMD track 60 Hz + 4 kHz: the minimum of the IMD (amplitude component) is sought")),
                         R(2, CONTROL, tl("after EVERY VTA change verify the azimuth (changing the arm height also tilts the stylus sideways)")), R(3, CONTROL, tl("(pair to Track 2)")),
                         R(1, CONTROL, tl("THD of the reference tone - a short check that nothing got distorted"))],
                  "ortofon": [R(1, INDIRECT, tl("sweep (L): the VTA slightly changes the treble")), R(2, INDIRECT, tl("sweep (R)")),
                              R(14, INDIRECT, tl("tracking: a wrong SRA worsens the tracking at high levels")),
                              R(5, CONTROL, tl("verification of the azimuth after changing the arm height")), R(6, CONTROL, tl("(pair to Track 5)"))]},
          notes={"ortofon": tl("The Ortofon Test Record has no IMD track, you can judge the VTA from it only indirectly; for an accurate setting use the Ultimate Analogue Test LP, Track 9.")}),
    Param("azimut", tl("Azimuth (cartridge tilt)"), tl("Azimuth"), tl("Tilt of the cartridge about the longitudinal axis: crosstalk between the channels, which should be the same when playing the left and the right channel."), tag="azimut",
          tracks={"ap": [R(2, MAIN, tl("only the left channel plays: the crosstalk into the right is measured")), R(3, MAIN, tl("only the right channel plays: the crosstalk into the left is measured (the difference of both = azimuth error)")),
                         R(14, CONTROL, tl("vertical signal (out of phase): the depth of suppression of the sum L+R confirms the azimuth and the balance")),
                         R(9, CONTROL, tl("azimuth also changes the IMD (VTA ⇄ azimuth coupling) - check when finished"))],
                  "ortofon": [R(5, MAIN, tl("1 kHz left channel only: crosstalk into the right")), R(6, MAIN, tl("1 kHz right channel only: crosstalk into the left (pair to Track 5)")),
                              R(1, CONTROL, tl("sweep (L): crosstalk as a function of frequency")), R(2, CONTROL, tl("sweep (R)"))]}),
    Param("zataz", tl("Cartridge load (R, C) and cable"), tl("Load / cable"), tl("Input resistance and capacitance (cable + preamp): the shape of the frequency response in the treble and ringing."), tag="zataz",
          tracks={"ap": [R(6, MAIN, tl("sweep 1-20 kHz: response deviations in the treble and the resonance peak")),
                         R(5, MAIN, tl("10 kHz relative to 1 kHz: precise fine-tuning of the treble (the reference Track 4 is required)"))],
                  "ortofon": [R(1, MAIN, tl("sweep 800 Hz - 50 kHz, left channel")), R(2, MAIN, tl("sweep, right channel")),
                              R(15, MAIN, tl("square wave: the shape of the edges (overshoot, ringing) reflects the electrical load"))]},
          notes={"ap": tl("When changing the load there is no need to measure the whole LP - two short tracks in the treble are enough (Track 4 is only a reference for Track 5).")}),
    Param("rezonancia", tl("Arm-cartridge resonance (mass, compliance)"), tl("Tonearm resonance"), tl("Resonance of the arm mass and the cartridge compliance (ideally 8-12 Hz): it changes when the cartridge, headshell, counterweight or tracking force is changed."),
          tracks={"ap": [R(15, MAIN, tl("vertical sweep 1 kHz → 10 Hz: frequency and height of the resonance")), R(7, MAIN, tl("lateral sweep to 20 Hz: low-frequency response and the resonance peak"))]},
          notes={"ortofon": tl("The Ortofon Test Record starts with a sweep from 800 Hz - you cannot measure the arm resonance from it; use the needle drop (a separate track 0: f₀ and Q from the decay after the drop - record it separately or at the start of the side) or the Ultimate Analogue Test LP (Track 15 or 7).")}),
    Param("riaa", tl("RIAA correction and preamp gain"), tl("RIAA / gain"), tl("Setting of the phono preamp (gain, HF/LF correction, channel balance): level and response of the whole band."),
          tracks={"ap": [R(1, MAIN, tl("1 kHz reference: channel balance and level")), R(4, REFERENCE, tl("1 kHz, −20 dB: reference for Track 5 (same gain)")),
                         R(5, MAIN, tl("10 kHz relative to Track 4: HF correction")), R(8, MAIN, tl("100 Hz relative to Track 1: LF correction")),
                         R(7, MAIN, tl("sweep to 20 Hz: low-frequency correction over the whole band")), R(6, CONTROL, tl("sweep: overall response in the treble after the adjustment"))],
                  "ortofon": [R(5, MAIN, tl("1 kHz left channel: level and balance")), R(6, MAIN, tl("1 kHz right channel")),
                              R(1, CONTROL, tl("sweep: overall response after the adjustment")), R(2, CONTROL, tl("sweep (R)"))]}),
    Param("rychlost", tl("Rotation speed and speed variation (belt, motor)"), tl("Speed"), tl("Accuracy of the rotation speed (pitch, belt, motor) and its variation (wow & flutter)."),
          tracks={"ap": [R(10, MAIN, tl("3150 Hz tone: speed, wow & flutter and the speed-variation spectrum")), R(1, CONTROL, tl("speed from the 1 kHz tone (independent confirmation)"))],
                  "ortofon": [R(5, MAIN, tl("1 kHz tone (60 s): rotation speed")), R(6, CONTROL, tl("the other channel - independent confirmation"))]},
          notes={"ortofon": tl("Wow & flutter is not evaluated from the Ortofon Test Record (the 3150 Hz tone is missing); the speed is taken from the 1 kHz tone.")}),
    Param("rumble", tl("Rumble, hum and isolation of the turntable"), tl("Rumble / hum"), tl("Grounding, cable routing, platter bearing, motor and isolation from the stand."),
          tracks={"ap": [R(16, MAIN, tl("silent groove: rumble level, hum 50/100/150 Hz and impacts from tapping"))]},
          notes={"ortofon": tl("The Ortofon Test Record has no silent groove; hum is also visible in the tone tracks 5-8 (50/100 Hz components in the report).")}),
]
PARAM_BY_ID = {p.id: p for p in PARAMS}

# couplings: a change of a parameter (key) affects these parameters (value) - with the reason. Includes `assess.COUPLED` (checked by a test) and additions from knowledge about turntables.
COUPLING = {
    "geometria": [("antiskate", tl("changing the cartridge angle also changes the skating (centrifugal force)")), ("azimut", tl("when rotating the cartridge in the headshell the azimuth may also rotate"))],
    "vtf": [("rezonancia", tl("the tracking force changes the arm-cartridge resonance and the damping in the treble")), ("antiskate", tl("skating is proportional to the tracking force - the anti-skating setting shifts when the tracking force changes")),
            ("vta", tl("the tracking force slightly changes the stylus height, and thus the SRA"))],
    "antiskate": [("azimut", tl("anti-skating influences crosstalk and azimuth"))],
    "vta": [("azimut", tl("the cartridge is not symmetric about the axis of rotation of the arm - changing the height also tilts the stylus sideways (VTA ⇄ azimuth)"))],
    "azimut": [("vta", tl("azimuth and VTA influence each other - after changing the azimuth verify the IMD"))],
    "zataz": [],
    "rezonancia": [("vtf", tl("if the mass/compliance changed, check that the tracking force and tracking are satisfactory"))],
    "riaa": [],
    "rychlost": [],
    "rumble": [],
}

# order of tuning (for the menu and for sorting the plan): geometry → tracking force → anti-skating → VTA → azimuth → VTA + azimuth once more
TUNING_ORDER = ["geometria", "vtf", "antiskate", "vta", "azimut"]

# approximate duration of the tracks [s] (according to the real LPs; the AP sweeps are stepped) - only for estimating the time saved when recording
_AP_SEC = {1: 120, 2: 30, 3: 30, 4: 20, 5: 30, 6: 32, 7: 40, 8: 30, 9: 120, 10: 60, 11: 75, 12: 120, 13: 120, 14: 110, 15: 46, 16: 120}
_ORT_SEC = {**{n: 28 for n in (1, 2, 3, 4)}, **{n: 60 for n in (5, 6, 7, 8)}, **{n: 12 for n in (9, 10, 11, 12, 13, 14)}, 15: 60}
GAP_NEXT_SEC = 4         # gap between adjacent tracks (the same as on the LP)
GAP_SKIP_SEC = 15        # skipping tracks: lift the stylus, find the start of the track, put the stylus down
NEEDLE_DROP_SEC = 20     # putting the stylus down at the start of a side, possibly turning the LP over


def _track_sec(lp_id, no):
    if no == catalog.DROP_NO:
        return 10.0                       # needle drop + several seconds of the lead-in groove
    return float((_AP_SEC if lp_id == "ap" else _ORT_SEC).get(no, 60))


def _side(lp_id, no):
    if lp_id == "ap":
        return "A" if no <= 10 else "B"
    return "A"


def side_label(lp_id, side):
    if lp_id == "ortofon":
        return tl("side A (side B is a copy of it)")
    return tl("side %s (tracks %s)") % (side, "1-10" if side == "A" else "11-16")


# ---------------------------------------------------------------- dotazy
def lp_ids():
    return [lp.id for lp in catalog.LPS]


def param_ids():
    return [p.id for p in PARAMS]


def get_param(pid):
    return PARAM_BY_ID[pid]


def tracks_for(param, lp_id):
    """Tracks suitable for setting a parameter for the given LP: [(Track, Rel)] - main, indirect, check, references (in this order)."""
    p = PARAM_BY_ID[param]
    rels = p.tracks.get(lp_id, [])
    order = {MAIN: 0, INDIRECT: 1, CONTROL: 2, REFERENCE: 3}
    out = [(catalog.get_track(lp_id, r.no), r) for r in sorted(rels, key=lambda r: (order[r.role], r.no))]
    return out


def note_for(param, lp_id):
    return PARAM_BY_ID[param].notes.get(lp_id, "")


def covered(param, lp_id):
    """Does the LP have at least one main/indirect track for the parameter?"""
    return any(r.role in (MAIN, INDIRECT) for r in PARAM_BY_ID[param].tracks.get(lp_id, []))


def params_for_track(lp_id, no, roles=(MAIN, INDIRECT)):
    """Parameters tuned according to the given track (in the order of tuning)."""
    out = []
    for p in PARAMS:
        if any(r.no == no and r.role in roles for r in p.tracks.get(lp_id, [])):
            out.append(p.id)
    return sorted(out, key=lambda i: TUNING_ORDER.index(i) if i in TUNING_ORDER else 50 + param_ids().index(i))


def affected_by(param):
    """Parameters that a change of `param` affects indirectly: [(parameter, reason)]."""
    return list(COUPLING.get(param, []))


def tag_to_param(tag):
    """Tag from `assess.TAGS` (azimut, vta, vtf, antiskate, geometria, zataz) → parameter id."""
    return tag if tag in PARAM_BY_ID else None


# ---------------------------------------------------------------- recording plan after a change
@dataclass
class Item:
    no: int
    role: str
    why: list = field(default_factory=list)       # reasons (for which parameter the track is measured)
    params: list = field(default_factory=list)
    side: str = "A"
    sec: float = 0.0


@dataclass
class Plan:
    lp_id: str
    params: list
    items: list                 # [Item] sorted by side and number
    skipped: list               # [(param, text)] parameters that the LP does not cover (or only indirectly)
    notes: list
    sec: float = 0.0            # estimate of the recording time of only these tracks (including gaps and turning the LP)
    full_sec: float = 0.0       # estimate of the recording time of the whole LP
    refined: list = field(default_factory=list)   # refinements from the history (e.g. the threshold levels of tracking)

    def by_side(self):
        out = {}
        for it in self.items:
            out.setdefault(it.side, []).append(it)
        return out

    def numbers(self, role=None):
        return [it.no for it in self.items if role is None or it.role == role]

    def lines(self):
        return plan_lines(self)

    def short(self):
        return plan_short(self)


def _plan_sec(lp_id, items):
    """Estimate of the recording time of a list of tracks (Item or (side, number)): lengths of the tracks + stylus moves + turning the LP."""
    if not items:
        return 0.0
    seq = sorted(((it.side, it.no) if hasattr(it, "no") else tuple(it) for it in items))
    t, prev = 0.0, None
    for side, no in seq:
        t += _track_sec(lp_id, no)
        if prev is None or prev[0] != side:
            t += NEEDLE_DROP_SEC
        else:
            t += GAP_NEXT_SEC if no == prev[1] + 1 else GAP_SKIP_SEC
        prev = (side, no)
    return t


def _full_sec(lp_id):
    tr = _AP_SEC if lp_id == "ap" else _ORT_SEC
    return _plan_sec(lp_id, [(_side(lp_id, no), no) for no in tr])


def _merge_role(a, b):
    return a if _ROLE_RANK[a] >= _ROLE_RANK[b] else b


def refine_tracking(history, lp_id="ortofon"):
    """From the last recording in the history finds the THRESHOLD level of tracking of the Ortofon Test Record: (last one handled, first one not handled) or None.

    `history` - list of history records (`history.load`) - the last measurement of each of the tracks 9-14 is taken. A track is taken as not handled when the share
    of distorted frames `bad_frac_pct` is above 5 % (the same threshold as in the evaluation of tracking)."""
    if lp_id != "ortofon" or not history:
        return None
    last = {}
    for r in history:
        t = r.get("track", "")
        if not t.startswith("ortofon:"):
            continue
        try:
            no = int(t.split(":")[1])
        except Exception:
            continue
        if 9 <= no <= 14 and "bad_frac_pct" in (r.get("key") or {}):
            if no not in last or str(r.get("ts", "")) >= str(last[no].get("ts", "")):
                last[no] = r
    if len(last) < 2:
        return None
    nos = sorted(last)
    fails = [n for n in nos if float(last[n]["key"]["bad_frac_pct"]) > 5.0]
    if not fails:
        return (nos[-1], None)          # all measured levels handled: it is enough to verify the highest
    f = fails[0]
    passed = [n for n in nos if n < f]
    return (passed[-1] if passed else None, f)


# Ortofon Test Record: tracks 3, 4, 7, 8 repeat tracks 1, 2, 5, 6 (the same content) - for comparison with the history the same track must be recorded as before
ORT_COPY = {1: 3, 2: 4, 5: 7, 6: 8}


def _swap_copies(items, lp_id):
    if lp_id != "ortofon":
        return items
    out = {}
    for no, it in items.items():
        n2 = ORT_COPY.get(no, no)
        it.no = n2
        out[n2] = it
    return out


def recheck_after(params, lp_id, history=None, include_control=True, focus=None, copies=False):
    """Minimal recording plan after a change of a parameter/parameters.

    params - ids of the parameters (or tags from `assess.TAGS`) that changed. history - optionally the history records (refinement of tracking).
    focus - optionally the numbers of the tracking tracks (Ortofon 9-14) on which the change should be verified (e.g. {12, 11}: the not handled and the last handled level).
    copies - Ortofon: instead of tracks 1, 2, 5, 6 use their repetition 3, 4, 7, 8 (the same content; suitable if the previous measurement was from those tracks).
    Returns a `Plan`: the main tracks of the changed parameters + check tracks for the CONNECTED parameters (couplings) + the mandatory references."""
    ps = []
    for p in (params or []):
        p = tag_to_param(p)
        if p and p not in ps:
            ps.append(p)
    ps.sort(key=lambda i: TUNING_ORDER.index(i) if i in TUNING_ORDER else 50 + param_ids().index(i))
    items = {}
    skipped, notes, refined = [], [], []

    def add(no, role, why, pid):
        it = items.get(no)
        if it is None:
            it = items[no] = Item(no=no, role=role, side=_side(lp_id, no), sec=_track_sec(lp_id, no))
        else:
            it.role = _merge_role(it.role, role)
        if why and why not in it.why:
            it.why.append(why)
        if pid not in it.params:
            it.params.append(pid)

    for pid in ps:
        P = PARAM_BY_ID[pid]
        rels = P.tracks.get(lp_id, [])
        mains = [r for r in rels if r.role in (MAIN, INDIRECT)]
        if not mains:
            skipped.append((pid, P.notes.get(lp_id) or tl("This LP has no suitable track for the parameter “%s”.") % P.short))
        elif all(r.role == INDIRECT for r in mains):
            skipped.append((pid, P.notes.get(lp_id, "")))
        elif P.notes.get(lp_id):
            notes.append(P.notes[lp_id])
        for r in rels:
            if r.role == CONTROL and not include_control:
                continue
            add(r.no, r.role, "%s: %s" % (P.short, r.why) if r.role in (MAIN, INDIRECT) else r.why, pid)
        # connected parameters: check tracks (only their MAIN tracks; the others are already in the list of this coupling)
        if include_control:
            for cp, reason in COUPLING.get(pid, []):
                if cp in ps:
                    continue                      # that one is measured anyway
                for r in PARAM_BY_ID[cp].tracks.get(lp_id, []):
                    if r.role == MAIN:
                        # the reason of the coupling is added only to a track that is not yet in the plan (otherwise the text from the parameter's own check tracks would repeat)
                        add(r.no, CONTROL, "" if r.no in items else tl("check of the parameter “%s” - %s") % (PARAM_BY_ID[cp].short, reason), pid)
    # mandatory references from the catalogue (Track 5 ← Track 4, Track 8 ← Track 1 …)
    for no in list(items):
        tr = catalog.get_track(lp_id, no)
        if tr.partner and tr.partner[2] and tr.partner[0] not in items:
            add(tr.partner[0], REFERENCE, tl("reference for Track %d (same gain, without it the level difference cannot be evaluated)") % no, items[no].params[0])
    # refinement of tracking (Ortofon): the threshold level is enough - from the history, or from the track that has just failed (focus)
    if lp_id == "ortofon":
        trk = [n for n in items if 9 <= n <= 14]
        keep, msg = set(), ""
        b = refine_tracking(history, lp_id) if history else None
        if b and trk:
            keep = set(x for x in b if x)
            if b[1]:
                msg = (tl("Tracking: in the last measurement the stylus handled %s and did not handle Track %d - it is enough to repeat these two tracks (the borderline), not all six.") %
                       ((tl("Track %d") % b[0]) if b[0] else tl("no level"), b[1]))
            else:
                msg = tl("Tracking: in the last measurement the stylus handled all measured levels - it is enough to verify the highest (Track %d).") % b[0]
        elif focus and trk:
            keep = set(n for n in focus if 9 <= n <= 14)
            msg = tl("Tracking: it is enough to repeat the level that failed and the nearest lower one (Track %s) - not all six levels.") % ", ".join(str(n) for n in sorted(keep, reverse=True))
        if keep:
            drop = [n for n in trk if n not in keep and items[n].role == MAIN]
            if len(drop) < len(trk):
                for n in drop:
                    del items[n]
                if drop:
                    refined.append(msg)
    if copies:
        items = _swap_copies(items, lp_id)
    order = sorted(items.values(), key=lambda it: (it.side, it.no))
    plan = Plan(lp_id=lp_id, params=ps, items=order, skipped=skipped, notes=notes, refined=refined)
    plan.sec = _plan_sec(lp_id, order)
    plan.full_sec = _full_sec(lp_id)
    return plan


# ---------------------------------------------------------------- text
def _mmss(sec):
    sec = int(round(sec / 10.0) * 10)
    m, s = divmod(sec, 60)
    return (tl("%d min %02d s") % (m, s)) if m else "%d s" % s


def _nos(items):
    return ", ".join(str(i.no) for i in items)


def plan_short(plan):
    """One sentence for the recommendations in the report: “After the change (VTA): measure only Track 9 again; check: Tracks 2, 3 - about 5 min instead of 20 min with the whole LP.”"""
    if not plan.items:
        return ""
    main = [i for i in plan.items if i.role in (MAIN, INDIRECT)]
    ctl = [i for i in plan.items if i.role == CONTROL]
    ref = [i for i in plan.items if i.role == REFERENCE]
    parts = []
    if main:
        parts.append("%s %s%s" % (tl("Track") if len(main) == 1 else tl("Tracks"), _nos(main), tl(" (only indirectly)") if all(i.role == INDIRECT for i in main) else ""))
    if ref:
        parts.append(tl("reference: Track %s") % _nos(ref))
    if ctl:
        parts.append(tl("check: Track %s") % _nos(ctl))
    names = ", ".join(PARAM_BY_ID[p].short for p in plan.params)
    head = (tl("After the change (%s): ") % names) if names else ""
    tail = tl("approximately %s instead of %s when recording the whole LP.") % (_mmss(plan.sec), _mmss(max(plan.full_sec, 1.0)))
    if not main and plan.skipped:
        return tl("%sthis LP does not measure the change directly; verify only: %s - %s") % (head, "; ".join(parts), tail)
    return tl("%smeasure again only %s - %s") % (head, "; ".join(parts), tail)


def plan_lines(plan):
    """Detailed plan by rows (for the report and the program window)."""
    out = []
    if not plan.items and not plan.skipped:
        return out
    names = ", ".join(PARAM_BY_ID[p].short for p in plan.params)
    lp = catalog.get_lp(plan.lp_id)
    out.append(tl("After the change (%s) measure only these tracks again (%s) - there is no need to record the whole LP:") % (names, lp.short))
    for side, items in sorted(plan.by_side().items()):
        sl = side_label(plan.lp_id, side)
        out.append(sl[0].upper() + sl[1:] + ":")
        for it in items:
            tr = catalog.get_track(plan.lp_id, it.no)
            out.append(tl("   • Track %d - %s  [%s]  %s") % (it.no, tr.label, it.role, "; ".join(it.why)))
    if plan.refined:
        out += plan.refined
    for pid, txt in plan.skipped:
        if txt:
            out.append(tl("Note (%s): %s") % (PARAM_BY_ID[pid].short, txt))
    for n in plan.notes:
        out.append(tl("Note: ") + n)
    out.append(tl("Estimate of the recording time: %s (whole LP ≈ %s). Record the tracks in one file per side - the app finds them itself, or load them one by one.")
               % (_mmss(plan.sec), _mmss(plan.full_sec)))
    return out


# parameters whose tuning is recommended in the report of the given track according to its result (in the order of importance for that track)
TRACK_PRIMARY = {
    ("ap", 1): ["riaa"], ("ap", 2): ["azimut"], ("ap", 3): ["azimut"], ("ap", 4): ["riaa"], ("ap", 5): ["zataz", "riaa"], ("ap", 6): ["zataz"],
    ("ap", 7): ["rezonancia", "riaa"], ("ap", 8): ["riaa"], ("ap", 9): ["vta"], ("ap", 10): ["rychlost"], ("ap", 11): ["antiskate", "vtf"],
    ("ap", 14): ["azimut", "antiskate"], ("ap", 15): ["rezonancia"], ("ap", 16): ["rumble"],
    **{("ortofon", n): ["zataz"] for n in (1, 2, 3, 4)}, **{("ortofon", n): ["azimut"] for n in (5, 6, 7, 8)},
    **{("ortofon", n): ["vtf", "antiskate"] for n in (9, 10, 11, 12, 13, 14)}, ("ortofon", 15): ["zataz"],
}


def track_hints(lp_id, no, focus=None):
    copies = lp_id == "ortofon" and no in ORT_COPY.values()
    tl("Recommendations for the report of a single track: which tracks to measure again after adjusting the parameter that this track sets - a list of sentences (empty if not suitable).")
    out = []
    for pid in TRACK_PRIMARY.get((lp_id, no), [])[:2]:
        if not any(r.no == no and r.role in (MAIN, INDIRECT) for r in PARAM_BY_ID[pid].tracks.get(lp_id, [])) and pid not in ("riaa",):
            continue
        t = plan_short(recheck_after([pid], lp_id, focus=focus, copies=copies))
        if t:
            out.append(t)
    return out


def recheck_for_result(res):
    """Rows “what to measure again” for the result of a track: only if the report contains an intervention (a recommendation) or a warning/error - otherwise there is nothing to change."""
    tr = res.track
    acts = [a for a in (res.actions or []) if not is_note(a)]
    bad = any(getattr(f, "level", "") in ("warn", "bad") for f in (res.findings or []))
    if not (acts or bad):
        return []
    focus = {tr.no, tr.no - 1} if (tr.lp == "ortofon" and 9 <= tr.no <= 14) else None
    try:
        return track_hints(tr.lp, tr.no, focus=focus)
    except Exception:
        return []


def problem_params(entries):
    """For the summary of a side: the parameters to be tuned according to the tracks with warnings/errors (in the order of tuning). entries: items of the run (status, track, result)."""
    found = {}
    for e in entries:
        res = getattr(e, "result", None)
        if getattr(e, "status", "") != "ok" or res is None:
            continue
        if not any(getattr(f, "level", "") in ("warn", "bad") for f in res.findings):
            continue
        for pid in TRACK_PRIMARY.get((e.track.lp, e.track.no), [])[:1]:
            found.setdefault(pid, []).append(e.track.no)
    order = lambda i: TUNING_ORDER.index(i) if i in TUNING_ORDER else 50 + param_ids().index(i)     # noqa: E731
    return [(pid, found[pid]) for pid in sorted(found, key=order)]


def param_menu_text(param, lp_id):
    """Text for the window “Parameter → tracks”: description, list of tracks with the role and the reason, couplings and a note."""
    P = PARAM_BY_ID[param]
    lp = catalog.get_lp(lp_id)
    out = ["%s  -  %s" % (P.label, lp.short), "", P.what, ""]
    rows = tracks_for(param, lp_id)
    if rows:
        out.append(tl("Tracks:"))
        for tr, rel in rows:
            out.append(tl("  • Track %d (%s) - %s  [%s]") % (tr.no, tl("side ") + _side(lp_id, tr.no) if lp_id == "ap" else tl("side A"), tr.label, rel.role))
            out.append("       %s" % rel.why)
    else:
        out.append(tl("This LP has no suitable track for the parameter."))
    nt = P.notes.get(lp_id)
    if nt:
        out += ["", tl("Note: ") + nt]
    aff = COUPLING.get(param, [])
    if aff:
        out += ["", tl("Changing this parameter also influences:")]
        for cp, why in aff:
            out.append("  • %s - %s" % (PARAM_BY_ID[cp].short, why))
    if param in TUNING_ORDER:
        out += ["", tl("Recommended tuning order: ") + " → ".join(PARAM_BY_ID[i].short for i in TUNING_ORDER) + tl(" → VTA and azimuth once more.")]
    return "\n".join(out)


def parse_tracks(text, lp_id):
    """A list of tracks written by the user (“4, 5”, “11-12”, “2 3 9”) → a sorted list of numbers; for an invalid entry raises ValueError with a readable text.
    An empty entry = None (the recording contains all tracks)."""
    import re
    t = (text or "").strip()
    if not t:
        return None
    valid = {tr.no for tr in catalog.get_lp(lp_id).tracks} | {catalog.DROP_NO}
    out = set()
    for part in re.split(r"[,;\s]+", t):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*[-\u2013]\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                a, b = b, a
            out.update(range(a, b + 1))
        elif re.fullmatch(r"\d+", part):
            out.add(int(part))
        else:
            raise ValueError(tl("“%s” is not a track number. Enter e.g. 4, 5 or 11-12.") % part)
    bad = sorted(n for n in out if n not in valid)
    if bad:
        raise ValueError(tl("Track %s does not exist on this LP (valid numbers are %d-%d and 0 = needle drop).") % (", ".join(map(str, bad)), min(valid - {catalog.DROP_NO}), max(valid)))
    return sorted(out)


def format_tracks(nos):
    return ", ".join(str(n) for n in sorted(nos))
