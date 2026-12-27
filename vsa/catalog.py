"""Catalogue of the test LPs and their tracks (texts in English)."""
from .i18n import tl
from dataclasses import dataclass, field
from typing import Optional

EXTRA = tl("EXTRA")   # tag for analyses added on top of the instructions of the LP
DROP_NO = 0       # the “track” Needle drop (since 0.9.2): the moment of the cartridge landing at the start of a side, it is not in the instructions of the LP


def drop_track(lp_id):
    """Needle drop as a separate track of the LP: resonance of the arm with the cartridge (f₀, Q), difference of the channel levels, bounces; noise and hum of the chain from the silence before the impact."""
    return Track(lp_id, DROP_NO, tl("Needle drop (at the start of the side)"), "needledrop", {},
                 tl("It is not in the LP instructions. The moment the cartridge lands on the record sets the arm with the cartridge swinging; from the decay the resonance (f₀) and its damping (Q) can be determined."),
                 tl("Tonearm + cartridge resonance (f₀, Q), decay, impact peak and RMS in L and R (difference in dB), ratio of lateral and vertical movement, stylus bounces; if there is at least 1.5 s of silence before the impact: mains hum (level in dBFS), noise without hum and A-weighted chain noise, spectrum of the silence."),
                 [tl("Arm + cartridge resonance from the decay (f₀, Q)"), tl("Difference of impact peak and RMS between channels"), tl("Bounces at the needle drop"), tl("Hum and chain noise from the silence before the needle drop")], side="A/B")


@dataclass
class Track:
    lp: str
    no: int
    label: str
    analyzer: str
    params: dict = field(default_factory=dict)
    purpose: str = ""            # what the track is for according to the instructions of the LP
    does: str = ""               # what we evaluate
    extras: list = field(default_factory=list)   # extra analyses (not in the instructions of the LP)
    partner: Optional[tuple] = None   # (track number, description, mandatory?)
    side: str = ""

    @property
    def key(self):
        return "%s:%d" % (self.lp, self.no)

    @property
    def title(self):
        if self.no == DROP_NO:
            return self.label
        return tl("Track %d - %s") % (self.no, self.label)


@dataclass
class LP:
    id: str
    name: str
    short: str
    tracks: list


def _ap():
    T = []
    a = T.append
    a(Track("ap", 1, tl("1 kHz reference tone, 7 cm/s, mono (lateral)"), "tone",
            {"f0": 1000, "mode": "mono", "level_db": 0},
            tl("The basic reference for all other measurements. It serves for channel balance and for checking that the L and R signals are "
               "exactly in phase (according to the instructions also for checking the offset angle of the cartridge on an oscilloscope)."),
            tl("Level and balance L/R, phase difference L-R, tone frequency, THD and THD+N, check of clipping and recording level."),
            [tl("Rotation speed from the tone frequency"), tl("THD / THD+N")], side="1"))
    a(Track("ap", 2, tl("1 kHz - left channel only (azimuth)"), "tone",
            {"f0": 1000, "mode": "left", "level_db": 0},
            tl("Azimuth: when only the left channel plays, the output of the right channel is measured (crosstalk). The cartridge is rotated "
               "about its longitudinal axis until the crosstalk of Track 2 and Track 3 is equal or very close."),
            tl("Crosstalk L→R, level, THD. If you also load Track 3, the crosstalk difference and an estimate of the azimuth error are calculated."),
            [tl("Estimate of the azimuth angle from the crosstalk phase"), tl("Rotation speed from the tone frequency")],
            partner=(3, tl("Track 3 (right channel only) - for the azimuth calculation"), False), side="1"))
    a(Track("ap", 3, tl("1 kHz - right channel only (azimuth)"), "tone",
            {"f0": 1000, "mode": "right", "level_db": 0},
            tl("Azimuth: when only the right channel plays, the output of the left channel is measured (crosstalk)."),
            tl("Crosstalk R→L, level, THD. If you also load Track 2, the crosstalk difference and an estimate of the azimuth error are calculated."),
            [tl("Estimate of the azimuth angle from the crosstalk phase"), tl("Rotation speed from the tone frequency")],
            partner=(2, tl("Track 2 (left channel only) - for the azimuth calculation"), False), side="1"))
    a(Track("ap", 4, tl("1 kHz, −20 dB (reference for the HF test)"), "tone",
            {"f0": 1000, "mode": "mono", "level_db": -20},
            tl("Reference level for the high-frequency test (Track 5)."),
            tl("Level and balance L/R, THD+N. Serves as a reference for Track 5."),
            [tl("Phase difference L-R"), tl("Rotation speed")], side="1"))
    a(Track("ap", 5, tl("10 kHz, −20 dB (HF adjustment)"), "tone",
            {"f0": 10000, "mode": "mono", "level_db": -20, "compare": "HF"},
            tl("Calibration of the RIAA correction at high frequencies: the level at 10 kHz should equal the level at 1 kHz from Track 4. After "
               "the adjustment an AC millivoltmeter should show the same value."),
            tl("Difference of the 10 kHz level relative to 1 kHz (Track 4) for each channel. The reference file from Track 4 is required (same gain)."),
            [tl("Recommendations for the cartridge load by type (MM/MC)")],
            partner=(4, tl("Track 4 (1 kHz, −20 dB) - reference, recorded with the same gain"), True), side="1"))
    a(Track("ap", 6, tl("Sweep 1 → 20 kHz, −20 dB, mono"), "sweep",
            {"f_start": 1000, "f_end": 20000, "mode": "mono", "band": (1000, 20000), "tol_db": 1.5},
            tl("Frequency response in the treble. The level should stay constant over the whole range; cable capacitance, cartridge load, "
               "tracking force and wear have an influence."),
            tl("Response curve for L and R relative to 1 kHz, deviations, −3 dB points, resonance peaks, L/R balance as a function of frequency, shape of the sweep."),
            [tl("L/R balance as a function of frequency"), tl("Recommendations for the cartridge load")], side="1"))
    a(Track("ap", 7, tl("Sweep 1 kHz → 20 Hz, 0 VU, mono"), "sweep",
            {"f_start": 1000, "f_end": 20, "mode": "mono", "band": (20, 1000), "tol_db": 1.5},
            tl("Setting/checking of the low-frequency RIAA correction. The output should be equal over the whole range. (Note: the track list of "
               "the original text states '1 kHz-20 kHz', but the track description speaks of a descent to 20 Hz; the application determines the "
               "sweep direction automatically.)"),
            tl("Response curve in the bass, −3 dB point, tonearm/cartridge resonance peak (if visible), L/R balance."),
            [tl("Comparison of the resonance with the one calculated from the arm mass and cartridge compliance")], side="1"))
    a(Track("ap", 8, tl("100 Hz reference tone, 0 VU"), "tone",
            {"f0": 100, "mode": "mono", "level_db": 0, "compare": "LF"},
            tl("Setting of the LF RIAA correction: the 100 Hz level is compared with the reference from Track 1."),
            tl("Difference of the 100 Hz level relative to 1 kHz (Track 1) for each channel. The reference file from Track 1 is required (same gain)."),
            [tl("Hum components (mains) around the tone")],
            partner=(1, tl("Track 1 (1 kHz, 7 cm/s) - reference, recorded with the same gain"), True), side="1"))
    a(Track("ap", 9, tl("VTA - IMD test 60 Hz + 4 kHz (4:1)"), "imd",
            {"f_low": 60, "f_high": 4000},
            tl("VTA/SRA setting: the minimum of intermodulation distortion (IEC IMD) is sought by the arm height."),
            tl("IMD for L, R, the mono sum and the difference (vertical component), sideband levels, comparison with the previous measurement."),
            [tl("Vertical (L−R) component of the lateral signal"), tl("Comparison with the measurement history")], side="1"))
    a(Track("ap", 10, tl("Wow & flutter, 3150 Hz"), "wowflutter",
            {"f0": 3150},
            tl("Rotation speed (the frequency counter should show exactly 3150 Hz at 33⅓ rpm, 4253 Hz at 45) and speed variation."),
            tl("Mean speed, drift, wow (0.5-6 Hz) and flutter (6-200 Hz), unweighted RMS, approximate weighted WRMS, peaks, spectrum of the speed variation."),
            [tl("Spectrum of the speed variation with recognition of the rotation harmonics (eccentricity, off-centre LP)")], side="1"))
    a(Track("ap", 11, tl("Anti-skating: 315 Hz, amplitude ramp up to +12 dB"), "antiskate",
            {"f0": 315},
            tl("Anti-skating: the signal should stay clean in both channels up to the highest level. The left channel is on the inner and the "
               "right on the outer groove wall. The distortion should begin in both channels equally."),
            tl("THD+N distortion as a function of level for L and R, level of the distortion onset, difference between the channels, recommendation for changing the anti-skating."),
            [tl("Recommendation of the direction of the anti-skating change"), tl("Comparison with the measurement history")], side=tl("2 (no. 1)")))
    a(Track("ap", 12, tl("Pink noise - lateral"), "pink",
            {"mode": "lateral"},
            tl("Intended for demagnetising the cartridge and loosening up the suspension (5-10× after every ~300 hours of playing). It is not a measuring track."),
            tl("(Everything is EXTRA) 1/3-octave spectrum L/R, balance, L/R correlation, share of the vertical component."),
            [tl("The whole analysis is an extra - the track is originally intended for demagnetising")], side=tl("2 (no. 2)")))
    a(Track("ap", 13, tl("Pink noise - vertical"), "pink",
            {"mode": "vertical"},
            tl("Intended for demagnetising the cartridge and loosening up the suspension. It is not a measuring track."),
            tl("(Everything is EXTRA) 1/3-octave spectrum L/R, balance, L/R correlation (should be negative), share of the lateral component."),
            [tl("The whole analysis is an extra - the track is originally intended for demagnetising")], side=tl("2 (no. 3)")))
    a(Track("ap", 14, tl("1 kHz vertical signal (out of phase)"), "tone",
            {"f0": 1000, "mode": "antiphase", "level_db": 0},
            tl("A signal out of phase should cancel to zero when summed to mono. The residual is distortion, channel imbalance or a phase "
               "anomaly. It can serve as a second confirmation of the anti-skating setting."),
            tl("Depth of suppression of the sum L+R relative to the difference L−R, channel imbalance, deviation of the phase from 180°, THD."),
            [tl("Decomposition of the residual into an amplitude and a phase error"), tl("Rotation speed")], side=tl("2 (no. 4)")))
    a(Track("ap", 15, tl("Sweep 1 kHz → 10 Hz, −20 dB, vertical"), "sweep",
            {"f_start": 1000, "f_end": 10, "mode": "antiphase", "band": (10, 1000), "tol_db": 3.0},
            tl("Resonance anomalies at the arm/cartridge interface show up as peaks and dips of the amplitude when the frequency descends. (Note: "
               "the track list in the original text states '1-10 kHz', the description speaks of 10 Hz; the direction is determined "
               "automatically.)"),
            tl("Response curve of the vertical component, frequency and height of the resonance, comparison with the value calculated from mass and compliance, residual lateral component."),
            [tl("Calculation of the expected resonance from the arm/cartridge mass and compliance")], side=tl("2 (no. 5)")))
    a(Track("ap", 16, tl("Silent groove - rumble and isolation of the turntable"), "silent",
            {},
            tl("Nothing should be transmitted from the turntable during playback. When tapping on the stand/base, little or no impact should be transmitted."),
            tl("Noise/rumble level (lateral and vertical), spectrum with mains hum and rotation harmonics, detection of impacts (tapping)."),
            [tl("Spectral identification of the hum (50/100/150 Hz), decomposition into the lateral/vertical component"), tl("Automatic detection of impacts")], side=tl("2 (no. 6)")))
    return T


def _ortofon():
    T = []
    a = T.append
    for no, ch in ((1, "L"), (2, "R"), (3, "L"), (4, "R")):
        a(Track("ortofon", no, tl("Sweep 800 Hz - 50 kHz, %s channel (log, 28 s)") % (tl("left") if ch == "L" else tl("right")), "sweep",
                {"f_start": 800, "f_end": 50000, "mode": "left" if ch == "L" else "right",
                 "band": (800, 20000), "tol_db": 1.5, "dur_s": 28, "cv_cut": True},
                tl("Check of the frequency response (800-20,000 Hz ±1.5 dB according to the specification of the recording). The signal must be clean "
                   "over the whole sweep. Cable capacitance, cartridge load, tracking force and worn parts have an influence. Tracks 1-4 alternate L, "
                   "R, L, R."),
                tl("Response curve of the active channel relative to 1 kHz, deviations from ±1.5 dB, −3 dB points, peaks, crosstalk into the other channel as a function of frequency."),
                [tl("Crosstalk (channel separation) as a function of frequency"), tl("Analysis above 20 kHz (if the sample rate allows it)")],
                side="A/B"))
    for no, ch in ((5, "L"), (6, "R"), (7, "L"), (8, "R")):
        pn = {5: 6, 6: 5, 7: 8, 8: 7}[no]
        a(Track("ortofon", no, tl("Reference tone 1 kHz, 5 cm/s RMS, %s channel") % (tl("left") if ch == "L" else tl("right")), "tone",
                {"f0": 1000, "mode": "left" if ch == "L" else "right", "level_db": 0},
                tl("Check of the correct wiring of the channels, of the channel balance and of the rotation speed of the turntable. According to the "
                   "manual the azimuth of the cartridge is checked with a small mirror; this analysis complements it by measuring crosstalk."),
                tl("Level, crosstalk into the other channel, rotation speed, THD. If you also load the other channel (L/R), the balance and an estimate of the azimuth are calculated."),
                [tl("Estimate of the azimuth angle from the crosstalk (when a L+R pair is loaded)"), tl("THD / THD+N")],
                partner=(pn, tl("Track %d (opposite channel) - for balance and azimuth") % pn, False), side="A/B"))
    for no, um in ((9, 50), (10, 60), (11, 70), (12, 80), (13, 90), (14, 100)):
        a(Track("ortofon", no, tl("Ability to track the groove (tracking), lateral 315 Hz, %d µm") % um, "tracking",
                {"f0": 315, "um": um},
                tl("The cartridge should track the given level without audible distortion (deviation from a pure tone, 'spitting', interrupted tone). "
                   "If the channels differ, the anti-skating needs fine-tuning; if both fail, increase the tracking force (VTF)."),
                tl("THD+N distortion over time for L and R, share of frames with distortion, amplitude dropouts, evaluation relative to the specified ability of the cartridge."),
                [tl("Summary of the tracking levels measured so far in the session"), tl("Calculation of the peak velocity for a given amplitude")], side="A/B"))
    a(Track("ortofon", 15, tl("Square wave 2.7 ms, 3:7"), "square",
            {"period_ms": 2.7},
            tl("With correct wiring of the cartridge the square waves from both channels lie exactly on top of each other on the oscilloscope. "
               "The shape of the edges (overshoot, ringing) reflects the electromechanical properties of the cartridge and the load."),
            tl("Agreement of the L and R shape, time offset of the channels, rise time, overshoot, frequency and damping of the ringing."),
            [tl("Ringing and rise time (estimate of the cartridge resonance)")], side="A/B"))
    return T


LPS = [
    LP("ap", tl("Analogue Productions - Ultimate Analogue Test LP"), tl("Ultimate Analogue Test LP"), _ap()),
    LP("ortofon", tl("Ortofon Test Record"), tl("Ortofon Test Record"), _ortofon()),
]


def get_lp(lp_id):
    for lp in LPS:
        if lp.id == lp_id:
            return lp
    raise KeyError(lp_id)


def tracks_with_drop(lp, side=None):
    """Tracks of the LP including “Needle drop” at the start (for lists in the interface). `side` (AP only: "A"/"B") limits the tracks to one side;
    the needle drop is at the start of every side, so it is always added."""
    ts = [t for t in lp.tracks if not (lp.id == "ap" and side and {"1": "A", "2": "B"}.get(t.side[:1]) != side)]
    return [drop_track(lp.id)] + ts


def get_track(lp_id, no):
    if no == DROP_NO:
        get_lp(lp_id)
        return drop_track(lp_id)
    for t in get_lp(lp_id).tracks:
        if t.no == no:
            return t
    raise KeyError((lp_id, no))
