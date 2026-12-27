"""Data model: audio, result of the analysis, turntable setup."""
from __future__ import annotations
from .i18n import tl
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Optional
import numpy as np


@dataclass
class Audio:
    x: np.ndarray            # (n, ch) float32, full scale = ±1.0
    fs: int
    bits: int
    path: str
    fmt: str = "PCM"
    stretch: float = 1.0                          # 45 rpm: the audio is taken as stretched ×1.35 (fs is already “virtual” = file_fs / stretch)
    raw: Optional[np.ndarray] = None              # uncompensated samples (at 45 rpm: x is after the level/RIAA correction, raw is what is in the file)

    @property
    def fs_file(self) -> float:
        """Real sampling rate of the file (for a recording from 45 rpm `fs` is recalculated: file_fs / 1.35)."""
        return self.fs * self.stretch

    @property
    def n(self) -> int:
        return self.x.shape[0]

    @property
    def channels(self) -> int:
        return self.x.shape[1]

    @property
    def duration(self) -> float:
        return self.n / float(self.fs)


@dataclass
class Metric:
    name: str
    value: str
    note: str = ""


@dataclass
class Finding:
    level: str     # ok | warn | bad | info
    text: str


@dataclass
class Edit:
    """An edit of the raw recording before the analysis (since 0.9.2) - see vsa/edits.py."""
    kind: str                # window | skip | mask | band | subtract | smooth | resample | flip | stretch
    label: str               # short name for the badge at the graph (“band 60-5000 Hz”)
    text: str                # a whole sentence for the part of the report “Signal edits before the analysis”
    spans: list = field(default_factory=list)    # [(t0, t1)] in seconds of the cut - omitted sections (greyed out in the waveform)
    band: Optional[tuple] = None                 # (f_lo, f_hi) [Hz] - the band in which the analysis was done (dashed lines in the spectrogram)


@dataclass
class PlotSpec:
    title: str
    draw: Callable           # draw(ax) -> None
    height: float = 1.0      # relative height
    ideal: Optional[Callable] = None   # draw(ax) -> None: the same graph from the IDEAL data; it is drawn next to the measured one (since 0.9.0)
    ideal_title: str = ""
    explain: str = ""        # explanation of the graph (below the graphs, in small type)
    signal: str = "processed"   # "processed" = the graph is based on processed data (badge “processed: …” if the signal was edited); "raw" = unfiltered signal (without a badge)


@dataclass
class Result:
    track: object
    audio: Audio
    window: tuple = (0.0, 0.0)           # analysed window in seconds
    metrics: list = field(default_factory=list)
    findings: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    extras: list = field(default_factory=list)   # analyses on top of the instructions of the LP
    notes: list = field(default_factory=list)    # general notes/warnings (WAV, level...)
    plots: list = field(default_factory=list)
    key: dict = field(default_factory=dict)      # key values for the history
    primary: Optional[tuple] = None              # (key, description, unit, lower_is_better)
    spec_fmax: Optional[float] = None            # upper limit of the spectrogram
    spec_log: bool = False
    partner_path: str = ""
    user_note: str = ""
    created: str = ""                            # time of the analysis
    history_cmp: list = field(default_factory=list)
    offset_s: float = 0.0                        # start of the cut-out section in the original (long) file [s]
    side_label: str = ""                         # e.g. "side A" with the analysis of a whole side
    detect_note: str = ""                        # certainty of the automatic finding of the track
    geom: dict = field(default_factory=dict)     # arm geometry set at this measurement (Setup.geometry_snapshot)
    recheck: list = field(default_factory=list)  # “after the adjustment measure only these tracks again” (guide.recheck_for_result), since 0.9.0
    edits: list = field(default_factory=list)    # edits of the raw signal before the analysis (Edit), since 0.9.2 - see vsa/edits.py

    def edit(self, kind, label, text, spans=None, band=None):
        """Records a signal edit (the same edit - the same kind and name - is recorded once)."""
        if any(e.kind == kind and e.label == label for e in self.edits):
            return
        self.edits.append(Edit(kind, label, text, [(float(a), float(b)) for a, b in (spans or [])],
                               (float(band[0]), float(band[1])) if band else None))

    def add(self, name, value, note=""):
        self.metrics.append(Metric(name, value, note))

    def find(self, level, text):
        self.findings.append(Finding(level, text))


# ---------------------------------------------------------------- setup
@dataclass
class Setup:
    rpm: float = 33.333
    mains_hz: float = 50.0
    arm_name: str = ""
    arm_eff_length_mm: float = 0.0
    arm_eff_mass_g: float = 0.0
    cart_name: str = ""
    cart_type: str = "MM"            # MM | MI | MC
    cart_mass_g: float = 0.0
    hardware_mass_g: float = 0.0     # screws, adapter, extra headshell
    compliance_cu: float = 0.0       # 1e-6 cm/dyn  (= µm/mN)
    compliance_at_hz: int = 10       # 10 or 100
    vtf_rec_g: float = 0.0
    vtf_set_g: float = 0.0
    trackability_um: float = 0.0     # stated ability to track @315 Hz
    load_r_kohm: float = 0.0
    load_c_pf: float = 0.0
    phono_eq: str = "riaa"           # phono preamp curve: riaa | none (for correcting sweeps cut at constant velocity)
    # arm geometry (optional; for electronic verification of the tangential error): the starting point = a standard setup according to the arm length or custom values,
    # changes from the starting point (shift of the base by a micrometer, shift of the cartridge in the headshell, rotation of the cartridge) are recorded with every measurement
    align_preset: str = "baerwald"   # baerwald | lofgren_b | stevenson | custom
    arm_pivot_dist_mm: float = 0.0   # distance pivot of the arm - platter spindle (for a custom setup only)
    arm_offset_deg: float = 0.0      # angle of rotation of the cartridge in the headshell (offset angle; for a custom setup only)
    geom_slide_mm: float = 0.0       # shift of the arm base (micrometer) from the starting point; + = away from the spindle (smaller overhang)
    geom_shift_mm: float = 0.0       # shift of the cartridge in the headshell from the starting point; + = stylus tip forward (larger overhang)
    geom_rot_deg: float = 0.0        # rotation of the cartridge from the starting point; + = clockwise (view from above)
    # platter mat, puck/clamp and rack: so far only a record (written into the reports and the history; the 3D simulation derives from them the height of the arm above the record)
    mat_name: str = ""               # platter mat (e.g. Hexmat Eclipse)
    mat_mm: float = 0.0              # its thickness [mm]; 0 = not stated / the original mat of the turntable
    puck_name: str = ""              # puck or clamp
    puck_g: float = 0.0              # its mass [g]; 0 = not stated
    rack_name: str = ""              # rack / platform under the turntable (e.g. IsoHertz T1)

    def accessory_label(self) -> str:
        """Mat, puck and rack in a single line for the report (an empty text if nothing is entered)."""
        parts = []
        if self.mat_name or self.mat_mm > 0:
            parts.append((tl("mat %s") % self.mat_name).strip() + ((" %g mm" % self.mat_mm) if self.mat_mm > 0 else ""))
        if self.puck_name or self.puck_g > 0:
            parts.append((tl("puck %s") % self.puck_name).strip() + ((" %g g" % self.puck_g) if self.puck_g > 0 else ""))
        if self.rack_name:
            parts.append(tl("stand %s") % self.rack_name)
        return ", ".join(parts)

    @property
    def stretch(self) -> float:
        """The ratio of the real speed during recording to 33⅓ (1.0 at 33⅓, 1.35 at 45 rpm). A recording from 45 rpm is “stretched”
        by this ratio on loading (virtual sampling rate fs/stretch), so the whole analysis sees a 33⅓ recording."""
        return 1.0 if self.rpm < 40.0 else float(self.rpm) * 3.0 / 100.0          # 45 → exactly 1.35

    @property
    def speed_factor(self) -> float:
        """The ratio of the nominal frequencies in the ANALYSED (recalculated) axis to 33⅓ - after stretching a recording from 45 rpm it is again ≈1."""
        return self.rpm / 33.3333 / self.stretch

    @property
    def view_stretch(self) -> float:
        """Set only in `analysis_view()`: by how much the analysed axis is slower than the real sound (real frequency = axis × view_stretch)."""
        return float(getattr(self, "_view_stretch", 1.0))

    def analysis_view(self) -> "Setup":
        """The setup as the analysis sees it: at 45 rpm the audio was stretched to 33⅓, so the speed is 33⅓ and the mains frequency
        (hum) is lower in the stretched axis. At 33⅓ it is an unchanged copy."""
        import dataclasses
        st = self.stretch
        if st == 1.0:
            return self
        v = dataclasses.replace(self, rpm=33.333, mains_hz=self.mains_hz / st)
        object.__setattr__(v, "_view_stretch", st)
        return v

    def speed_label(self) -> str:
        return "33⅓" if self.stretch == 1.0 else ("%g" % self.rpm)

    def geometry(self):
        """(L, d, β, d0, β0) - the real (after changes) and the starting geometry of the arm, or None if the effective length of the arm is missing or the custom values are incomplete."""
        from . import geometry as g
        L = float(self.arm_eff_length_mm)
        if L <= 0:
            return None
        try:
            d0, b0, _ = g.reference_geometry(L, self.align_preset, float(self.arm_pivot_dist_mm), float(self.arm_offset_deg))
        except Exception:
            return None
        L1, d1, b1 = g.apply_changes(L, d0, b0, self.geom_slide_mm, self.geom_shift_mm, self.geom_rot_deg)
        return L1, d1, b1, d0, b0

    def geometry_snapshot(self) -> dict:
        """Written with every measurement into the history: the length of the arm and the geometry setup (or empty if the geometry is not entered)."""
        gg = self.geometry()
        if gg is None:
            return {}
        L1, d1, b1, d0, b0 = gg
        return dict(L=float(self.arm_eff_length_mm), preset=self.align_preset, d0=float(d0), b0=float(b0), slide=float(self.geom_slide_mm),
                    shift=float(self.geom_shift_mm), rot=float(self.geom_rot_deg), d=float(d1), beta=float(b1), Leff=float(L1))

    def total_mass_g(self) -> float:
        return self.arm_eff_mass_g + self.cart_mass_g + self.hardware_mass_g

    def resonance_hz(self) -> Optional[float]:
        """Estimate of the resonance arm+cartridge: f = 159 / sqrt(M[g] * C[cu @10 Hz])."""
        if self.compliance_cu <= 0 or self.total_mass_g() <= 0:
            return None
        c = self.compliance_cu * (1.7 if self.compliance_at_hz == 100 else 1.0)  # rough conversion 100 Hz -> 10 Hz
        return 159.0 / float(np.sqrt(self.total_mass_g() * c))


def config_dir() -> Path:
    import os
    d = Path(os.environ.get("VSA_CONFIG_DIR") or (Path.home() / ".vinyl-setup-analyzer"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_setup() -> Setup:
    p = config_dir() / "setup.json"
    s = Setup()
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            for k, v in data.items():
                if hasattr(s, k):
                    setattr(s, k, v)
        except Exception:
            pass
    return s


def save_setup(s: Setup) -> None:
    (config_dir() / "setup.json").write_text(
        json.dumps(asdict(s), ensure_ascii=False, indent=2), encoding="utf-8")
