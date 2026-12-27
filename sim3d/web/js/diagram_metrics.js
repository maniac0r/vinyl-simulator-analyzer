// The calculations for the “Diagram” view: the track ranges on the test LP and the deviations of the current setup from the ideal
// (the channel balance, crosstalk, THD, zenith, SRA, VTF). Pure mathematics without 3D - it can be tested in Node.
//
// The track radii are MEASURED from photographs of the records with a ruler (the Vinyl Setup Analyzer calibrator 0.9.12 / 0.9.13, vsa/lpradius.py):
// AP Ultimate Analogue Test LP - both sides, Ortofon Test Record - side 1 (the other side carries the same 15 tracks). The uncertainty ≈ ±1.5 mm.
// For a record without a table the old estimate from the track lengths remains (buildBands without `radii`).
import * as P from './physics.js';
import { t as tl, decLoc } from './i18n.js';

const DEG = Math.PI / 180;

// ---------------------------------------------------------------- the test LP tracks
// [the track number, the name, the estimated length [s] (only for the old time estimate), the ids of the signals from signals.js that correspond to this track]
// The track numbers are the same as in the calibrator and on the record (AP: side 1 = 1-10, side 2 = 11-16).
const AP_SIDE1 = [
  [1, tl('1 kHz mono'), 60, ['ap1']], [2, tl('1 kHz left'), 30, ['ap2']], [3, tl('1 kHz right'), 30, ['ap3']], [4, tl('1 kHz −24 dB'), 40, ['ap4']],
  [5, tl('10 kHz −24 dB'), 40, ['ap5']], [6, tl('sweep 1-20 kHz'), 120, ['ap6']], [7, tl('sweep → 20 Hz'), 90, ['ap7']], [8, '100 Hz', 40, ['ap8']],
  [9, tl('IMD (VTA)'), 60, ['ap9']], [10, 'W&F 3150 Hz', 120, ['ap10']],
];
const AP_SIDE2 = [
  [11, tl('anti-skate 315 Hz'), 120, ['ap11']], [12, tl('pink noise lat.'), 60, ['ap12']], [13, tl('pink noise vert.'), 60, ['ap13']],
  [14, tl('1 kHz vertical'), 40, ['ap14']], [15, tl('sweep vertical'), 90, ['ap15']], [16, tl('silent groove'), 60, []],
];
const OR_SIDE = [
  [1, tl('sweep left'), 28, ['or1']], [2, tl('sweep right'), 28, ['or2']], [3, tl('sweep left'), 28, ['or1']], [4, tl('sweep right'), 28, ['or2']],
  [5, tl('1 kHz left'), 30, ['or5']], [6, tl('1 kHz right'), 30, ['or6']], [7, tl('1 kHz left'), 30, ['or5']], [8, tl('1 kHz right'), 30, ['or6']],
  [9, tl('tracking 50 µm'), 30, ['or9']], [10, tl('tracking 60 µm'), 30, ['or10']], [11, tl('tracking 70 µm'), 30, ['or11']],
  [12, tl('tracking 80 µm'), 30, ['or12']], [13, tl('tracking 90 µm'), 30, ['or13']], [14, tl('tracking 100 µm'), 30, ['or14']],
  [15, tl('square wave 2.7 ms'), 30, ['or15']],
];
const mk = (rows) => rows.map(([n, name, s, sigs]) => ({ n, name, s, sigs }));

// The measured radii of the track bands [mm]: the track number → [the inner edge, the outer edge]. The same numbers as vsa/lpradius.py.
export const AP_RADII = {
  1: [137.4, 145.3], 2: [133.3, 135.2], 3: [129.0, 131.0], 4: [125.5, 126.8], 5: [121.4, 123.2],
  6: [117.0, 119.0], 7: [111.9, 114.4], 8: [107.5, 109.2], 9: [97.5, 105.1], 10: [91.2, 94.9],
  11: [137.8, 144.0], 12: [129.1, 135.6], 13: [119.7, 126.7], 14: [109.6, 117.2], 15: [102.4, 106.6], 16: [94.1, 100.2],
};
export const ORTOFON_RADII = {
  1: [144.2, 146.7], 2: [141.5, 143.6], 3: [138.6, 140.9], 4: [136.0, 138.0],
  5: [113.8, 118.6], 6: [108.0, 113.1], 7: [102.0, 107.4], 8: [95.6, 101.4],
  9: [93.0, 94.9], 10: [90.9, 92.4], 11: [88.6, 90.2], 12: [86.2, 88.0], 13: [83.8, 85.6], 14: [81.6, 83.1],
  15: [74.8, 81.0],
};
export const ORTOFON_BLANK = [118.9, 135.7];            // the unmodulated gap between the sweeps and the tones (it is not a track)
export const RADIUS_SIGMA_MM = 1.5;

export const TEST_LPS = {
  ap1: { key: 'ap1', title: tl('AP Ultimate Test LP - side 1'), short: tl('AP side 1'), tracks: mk(AP_SIDE1), radii: AP_RADII },
  ap2: { key: 'ap2', title: tl('AP Ultimate Test LP - side 2'), short: tl('AP side 2'), tracks: mk(AP_SIDE2), radii: AP_RADII },
  ortofon: { key: 'ortofon', title: tl('Ortofon Test Record - side'), short: 'Ortofon', tracks: mk(OR_SIDE), radii: ORTOFON_RADII, blank: ORTOFON_BLANK },
};

// the groove layout on the record; the radii from the outermost to the innermost [mm].
// If the record has measured radii (def.radii), they are used; otherwise the old estimate: the lead-in and lead-out, the gap between the tracks and the mean pitch
// of the groove, which fills the whole grooved area (R_OUT … R_IN).
export function buildBands(def, { rOuter = P.R_OUT - 0.05, rInner = P.R_IN + 0.3, gap = 3, lead = 8 } = {}) {
  if (def.radii) {
    return def.tracks.map((tr) => {
      const [r1, r0] = def.radii[tr.n];
      return { n: tr.n, name: tr.name, sigs: tr.sigs, r0, r1, mid: (r0 + r1) / 2 };
    });
  }
  const n = def.tracks.length;
  const total = lead * 2 + gap * (n - 1) + def.tracks.reduce((a, t) => a + t.s, 0);
  const perSec = (rOuter - rInner) / total;
  let t = lead;
  return def.tracks.map((tr) => {
    const r0 = rOuter - t * perSec;
    t += tr.s;
    const r1 = rOuter - t * perSec;
    t += gap;
    return { n: tr.n, name: tr.name, sigs: tr.sigs, r0, r1, mid: (r0 + r1) / 2 };
  });
}

const cache = {};
export function layout(key) {
  const def = TEST_LPS[key] || TEST_LPS.ap1;
  return (cache[def.key] ??= { ...def, bands: def.bands || buildBands(def) });
}

// A custom record from an uploaded file (customlp.js): one side with one track. null = cancel.
export function setCustomLayout(def) {
  delete cache.custom;
  if (def) TEST_LPS.custom = def; else delete TEST_LPS.custom;
  if (!def && hint === 'custom') hint = 'ap1';
}
// the side shown by the record: for a signal without a track (a silent groove) this one is drawn, not always AP side 1
let hint = 'ap1';
export function setLayoutHint(key) { hint = TEST_LPS[key] ? key : 'ap1'; }

// Which side of which test LP contains the given signal; without a match (a silent groove) AP side 1 is shown without highlighting.
export function layoutForSignal(sigId) {
  for (const key of Object.keys(TEST_LPS)) {
    const lay = layout(key);
    const active = lay.bands.filter((b) => b.sigs.includes(sigId)).map((b) => b.n);
    if (active.length) return { ...lay, active };
  }
  return { ...layout(hint), active: [] };
}

// The radius to which the stylus should move when a signal is selected: the center of the band of the first track with the signal; a silent groove / an unknown signal → null (the arm does not move)
export function trackRadiusForSignal(sigId) {
  const lay = layoutForSignal(sigId);
  const b = lay.bands.find((x) => x.n === lay.active[0]);
  return b ? b.mid : null;
}

// The signal the stylus plays at the radius r on the test LP side `layoutKey` ('ap1' | 'ap2' | 'ortofon'): a track → its signal
// (if the track also contains the current signal - e.g. a sweep on two tracks - it stays), the gap between the tracks, the unmodulated gap,
// the lead-in/lead-out and a track without a signal → 'silent' (a silent groove).
export function signalAtRadius(layoutKey, r, currentId = null) {
  const b = bandAt(layout(layoutKey), r);
  if (!b || !b.sigs.length) return 'silent';
  return b.sigs.includes(currentId) ? currentId : b.sigs[0];
}

// the track containing the radius r (the stylus); the gap between the tracks → null
export function bandAt(lay, r) {
  return lay.bands.find((b) => r <= b.r0 + 1e-9 && r >= b.r1 - 1e-9) || null;
}

// ---------------------------------------------------------------- the deviation models
export const SEPARATION_DB = 30;                        // the channel separation of the cartridge in the model (the same as physics.solve)

// the loudness difference left − right [dB] for a mono (center) signal when the azimuth ≠ 0
export function channelBalanceDb(azDeg) {
  const a = azDeg * DEG;
  const hi = Math.sin(Math.PI / 4 + a), lo = Math.sin(Math.PI / 4 - a);
  return 20 * Math.log10(Math.max(1e-6, hi) / Math.max(1e-6, lo));
}

// crosstalk [dB]: the cartridge's own separation ± the leakage from the tilt (tan of the azimuth). Left = the inner wall, right = the outer one.
export function crosstalkDb(azDeg, sepDb = SEPARATION_DB) {
  const x0 = Math.pow(10, -sepDb / 20), t = Math.tan(azDeg * DEG);
  const floor = 1e-3;                                     // noise and imperfection: a crosstalk below −60 dB is not reached
  const db = (v) => 20 * Math.log10(Math.hypot(v, floor));
  return { lr: db(x0 + t), rl: db(x0 - t) };
}

// the distortion from the inability to track the groove: it grows when the peak excursion of the signal exceeds ~60 % of the capability (trackability)
export function trackingThdPct(latPkUm, capUm) {
  if (!(latPkUm > 0) || !(capUm > 0)) return 0;
  const rho = latPkUm / capUm;
  return Math.min(40, 0.03 + 25 * Math.max(0, rho - 0.6) ** 2);
}

export const thdPct = (hd2, trk) => Math.hypot(hd2, trk);

// the TAE of the reference geometry (according to the choice in the TAE(r) graph: the manufacturer's or a standard geometry) at the radius r; 0 if it cannot be computed
export function idealTae(p, r) {
  const rg = P.refGeometry(p.L);
  const t = P.taeDeg(r, p.L, rg.d, rg.beta);
  return Number.isFinite(t) ? t : 0;
}

// ---------------------------------------------------------------- the deviation table
const G = P.GRAV;
const FMT = { dB: 2, '°': 2, '%': 2, g: 2 };
const absTol = (ok, warn) => ({ ok, warn });
export const TOL = {
  bal: absTol(0.3, 0.8), az: absTol(0.2, 0.6), xtLR: absTol(2, 5), xtRL: absTol(2, 5), xtD: absTol(2, 5),
  thd: absTol(0.15, 0.5), tae: absTol(0.3, 0.8), sra: absTol(0.8, 2), vtf: absTol(0.05, 0.15),
};

export const gradeOf = (id, delta) => {
  const t = TOL[id], a = Math.abs(delta);
  return !t || !Number.isFinite(a) ? 'ok' : a <= t.ok ? 'ok' : a <= t.warn ? 'warn' : 'bad';
};

// s = the P.solve result (real values), p = the parameters, sig = { latPk } (the peak excursion of the signal [µm])
export function liveMetrics(s, p, sig = {}) {
  const az = s.azimuth;
  const xt = crosstalkDb(az);
  const cap = Math.min(s.trackL, s.trackR);
  const trk = trackingThdPct(sig.latPk || 0, cap);
  const taeI = idealTae(p, s.r);
  const hd2I = (100 / s.V) * Math.tan(Math.abs(taeI) * DEG) * 100;
  const x0 = -SEPARATION_DB;
  const rows = [
    { id: 'bal', label: tl('Channel balance L−R'), unit: 'dB', now: channelBalanceDb(az), ideal: 0, signed: true },
    { id: 'xtD', label: tl('Crosstalk difference'), unit: 'dB', now: xt.lr - xt.rl, ideal: 0, signed: true },
    { id: 'thd', label: tl('THD (estimate)'), unit: '%', now: thdPct(s.hd2, trk), ideal: thdPct(hd2I, trk) },
    { id: 'tae', label: tl('Zenith (TAE)'), unit: '°', now: s.tae, ideal: taeI, signed: true },
    { id: 'az', label: tl('Azimuth'), unit: '°', now: az, ideal: 0, signed: true },
    { id: 'sra', label: 'SRA', unit: '°', now: s.sra, ideal: p.sraDesign ?? 92, signed: true },
    { id: 'vtf', label: 'VTF', unit: 'g', now: s.vtf_mN / G, ideal: p.vtfRec },
    { id: 'xtLR', label: tl('Crosstalk L→R'), unit: 'dB', now: xt.lr, ideal: x0 },
    { id: 'xtRL', label: tl('Crosstalk R→L'), unit: 'dB', now: xt.rl, ideal: x0 },
  ];
  for (const r of rows) { r.delta = r.now - r.ideal; r.grade = gradeOf(r.id, r.delta); }
  return rows;
}

// writing a number with a sign (the minus as “−”) and the decimal separator of the language
export function fmtNum(v, digits = 2, signed = false) {
  if (!Number.isFinite(v)) return '-';
  const t = decLoc(Math.abs(v).toFixed(digits));
  const neg = v < 0 && Number(t.replace(',', '.')) !== 0;
  return (neg ? '−' : signed ? '+' : '') + t;
}
export const digitsOf = (unit) => FMT[unit] ?? 2;

// The tracks on the LP in the Diagram: with the switch off they are drawn only at the highest zoom on the stylus in the groove
// (the camera at most TIP_ZOOM_DIST mm from the target - the closest possible zoom is 30 mm - and the stylus in the frame).
export const TIP_ZOOM_DIST = 48;
export const bandsVisible = (flag, camDist, tipOnScreen) => flag !== false || (camDist <= TIP_ZOOM_DIST && !!tipOnScreen);
