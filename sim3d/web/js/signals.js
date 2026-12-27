// The test LP signals (according to the calibrator's vsa/synth.py and vsa/catalog.py) converted to the groove wall displacement.
//
// Reference: 0 dB = 7 cm/s peak velocity per active channel (the 45° wall), as in the ideal test LP generator.
// The electrical level after playback through RIAA → the velocity on the record = the level / the RIAA gain (except sweeps cut at constant
// velocity and tracking, where the velocity / displacement is given directly).
// The output: components {f [Hz], aL, aR [µm, along the wall normal], ph [rad]};  d(t) = Σ a·sin(2π f t + ph).
import { t as tl } from './i18n.js';

export const REF_V = 7.0;                                   // cm/s peak
const T1 = 3180e-6, T2 = 318e-6, T3 = 75e-6;

function riaaMag(f) {
  const w = 2 * Math.PI * f;
  return Math.hypot(1, w * T2) / (Math.hypot(1, w * T1) * Math.hypot(1, w * T3));
}
export const riaaPlaybackGain = (f) => riaaMag(f) / riaaMag(1000);

const db = (x) => Math.pow(10, x / 20);
// the displacement along the wall normal [µm] for a peak velocity v [cm/s]
export const dispUm = (vCmS, f) => ((vCmS * 1e4) / (2 * Math.PI * f));

function velFromLevel(levelDb, f) { return (REF_V * db(levelDb)) / riaaPlaybackGain(f); }

function stereo(f, v, mode, ph = 0) {
  const a = dispUm(v, f);
  const m = { mono: [1, 1], left: [1, 0], right: [0, 1], antiphase: [1, -1] }[mode];
  return { f, aL: a * m[0], aR: a * m[1], ph };
}

const tone = (id, lp, track, label, f, mode, level) => ({ id, lp, track, label, comps: () => [stereo(f, velFromLevel(level, f), mode)] });
const sweep = (id, lp, track, label, f0, f1, def, mode, vel) => ({
  id, lp, track, label, freq: { min: Math.min(f0, f1), max: Math.max(f0, f1), def },
  comps: (o) => { const f = o.freq || def; return [stereo(f, vel(f), mode)]; },
});

function pink(vertical) {
  let seed = vertical ? 7 : 3;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const N = 36, comps = [];
  for (let i = 0; i < N; i++) {
    const f = 30 * Math.pow(12000 / 30, (i + rnd() * 0.5) / N);
    const level = -15 - 10 * Math.log10(N) + 3;
    comps.push(stereo(f, velFromLevel(level, f), vertical ? 'antiphase' : 'mono', rnd() * 2 * Math.PI));
  }
  return comps;
}

// Pink noise: for the geometry and physics (the drawing, the trace, tracking) 36 components in `comps` are enough; the sound would be heard as a tone cluster,
// so the signal also has `noise` - a description of the continuous spectrum from which audiosynth.js makes real noise (the same total level).
export const PINK_BAND = { f0: 30, f1: 12000, rmsDb: -15 };      // the band [Hz] and the effective electrical level (0 dB = the peak of a 1 kHz tone)
function pinkSignal(id, track, label, vertical) {
  return { id, lp: 'ap', track, label, noise: { ...PINK_BAND, vertical, seed: vertical ? 7 : 3 }, comps: () => pink(vertical) };
}

function square() {
  const T = 2.7e-3, d = 0.7, f0 = 1 / T, N = Math.floor(20000 / f0);
  const neg = 0.87 * REF_V, comps = [];
  for (let k = 1; k <= N; k++) {
    const x = k / (N + 1);
    const sinc = Math.sin(Math.PI * x) / (Math.PI * x);
    const c = ((sinc * 2) / (k * Math.PI)) * Math.sin(k * Math.PI * d) * (neg / d);   // the voltage component (in cm/s ref. units)
    const f = k * f0;
    const v = c / riaaPlaybackGain(f);                       // the velocity on the record
    const a = dispUm(v, f);
    // the voltage = Σ c·cos(2πkf0 t − kπd) → the displacement = Σ a·sin(...)
    comps.push({ f, aL: a, aR: a, ph: -k * Math.PI * d });
  }
  return comps;
}

export const SIGNALS = [
  { id: 'silent', lp: '—', track: 0, label: tl('Silent groove (no modulation)'), comps: () => [] },
  tone('ap1', 'ap', 1, 'AP 1: 1 kHz mono (lateral), 0 dB', 1000, 'mono', 0),
  tone('ap2', 'ap', 2, tl('AP 2: 1 kHz left only (azimuth)'), 1000, 'left', 0),
  tone('ap3', 'ap', 3, tl('AP 3: 1 kHz right only (azimuth)'), 1000, 'right', 0),
  tone('ap4', 'ap', 4, 'AP 4: 1 kHz mono −24 dB', 1000, 'mono', -24),
  tone('ap5', 'ap', 5, 'AP 5: 10 kHz mono −24 dB', 10000, 'mono', -24),
  sweep('ap6', 'ap', 6, tl('AP 6: stepped sweep 1-20 kHz, −24 dB'), 1000, 20000, 5000, 'mono', (f) => velFromLevel(-24, f)),
  sweep('ap7', 'ap', 7, 'AP 7: sweep 1 kHz → 20 Hz, 0 dB', 20, 1000, 100, 'mono', (f) => velFromLevel(0, f)),
  tone('ap8', 'ap', 8, 'AP 8: 100 Hz mono', 100, 'mono', 0),
  { id: 'ap9', lp: 'ap', track: 9, label: tl('AP 9: IMD 60 Hz + 4 kHz (4:1) - VTA'), comps: () => [stereo(60, velFromLevel(20 * Math.log10(0.8), 60), 'mono'), stereo(4000, velFromLevel(20 * Math.log10(0.2), 4000), 'mono')] },
  tone('ap10', 'ap', 10, 'AP 10: 3150 Hz (wow & flutter)', 3150, 'mono', 0),
  { id: 'ap11', lp: 'ap', track: 11, label: tl('AP 11: 315 Hz with a rise −6 → +8 dB (anti-skate)'), level: { min: -6, max: 8, def: 8 }, comps: (o) => [stereo(315, velFromLevel(o.level ?? 8, 315), 'mono')] },
  pinkSignal('ap12', 12, tl('AP 12: pink noise - lateral'), false),
  pinkSignal('ap13', 13, tl('AP 13: pink noise - vertical'), true),
  tone('ap14', 'ap', 14, tl('AP 14: 1 kHz vertical (out of phase)'), 1000, 'antiphase', 0),
  sweep('ap15', 'ap', 15, tl('AP 15: vertical sweep 1 kHz → 10 Hz, −24 dB'), 10, 1000, 100, 'antiphase', (f) => velFromLevel(-24, f)),
  ...[1, 2].map((n) => sweep('or' + n, 'ortofon', n, `Ortofon ${n}${n === 1 ? ' (a 3)' : ' (a 4)'}: sweep 800 Hz-50 kHz ${n === 1 ? tl('left@@m.') : tl('right@@m.')}`, 800, 50000, 10000, n === 1 ? 'left' : 'right', () => REF_V * db(-4))),
  tone('or5', 'ortofon', 5, tl('Ortofon 5 (and 7): 1 kHz 5 cm/s RMS left'), 1000, 'left', 0),
  tone('or6', 'ortofon', 6, tl('Ortofon 6 (and 8): 1 kHz 5 cm/s RMS right'), 1000, 'right', 0),
  ...[[9, 50], [10, 60], [11, 70], [12, 80], [13, 90], [14, 100]].map(([n, um]) => ({
    id: 'or' + n, lp: 'ortofon', track: n, label: tl('Ortofon {0}: tracking 315 Hz, {1} µm lateral', n, um), um,
    comps: () => [{ f: 315, aL: um / Math.SQRT2, aR: um / Math.SQRT2, ph: 0 }],
  })),
  { id: 'or15', lp: 'ortofon', track: 15, label: tl('Ortofon 15: square wave 2.7 ms (3:7)'), comps: () => square() },
];

export const signalById = (id) => SIGNALS.find((s) => s.id === id) || SIGNALS[0];

// A custom file as the signal “file” (the only track of a custom record): comps is a sampled object from filesignal.js. null = unregister.
export const FILE_SIGNAL_ID = 'file';
export function registerFileSignal(comps, label) {
  const i = SIGNALS.findIndex((s) => s.id === FILE_SIGNAL_ID);
  if (i >= 0) SIGNALS.splice(i, 1);
  if (comps) SIGNALS.push({ id: FILE_SIGNAL_ID, lp: 'custom', track: 1, label, file: true, comps: () => comps });
}

// The wall displacements at the time t [s] (µm along the normal).
// `comps` is usually an array of components; a custom file (filesignal.js) supplies instead an object with `sampled` - a sampled course
// of the displacement `sampled.disp(t) → {L, R}`, which is read the same way (the groove, the stylus trace, the forces).
export function wallDisp(comps, t) {
  if (comps.sampled) return comps.sampled.disp(t);
  let L = 0, R = 0;
  for (const c of comps) {
    const s = Math.sin(2 * Math.PI * c.f * t + c.ph);
    L += c.aL * s; R += c.aR * s;
  }
  return { L, R };
}

// The signal peak values (an estimate on a fine grid).
export function signalStats(comps) {
  if (comps.sampled) return comps.sampled.stats;
  if (!comps.length) return { latPk: 0, vertPk: 0, vPk: 0, fMin: 0, fMax: 0 };
  let fMin = Infinity, fMax = 0;
  for (const c of comps) { fMin = Math.min(fMin, c.f); fMax = Math.max(fMax, c.f); }
  const T = 1 / fMin, N = Math.min(6000, Math.max(400, Math.ceil((fMax / fMin) * 24)));
  let latPk = 0, vertPk = 0, vPk = 0;
  for (let i = 0; i < N; i++) {
    const t = (T * i) / N;
    const d = wallDisp(comps, t);
    latPk = Math.max(latPk, Math.abs(d.L + d.R) / Math.SQRT2);
    vertPk = Math.max(vertPk, Math.abs(d.L - d.R) / Math.SQRT2);
    let vl = 0, vr = 0;
    for (const c of comps) {
      const k = 2 * Math.PI * c.f * Math.cos(2 * Math.PI * c.f * t + c.ph) * 1e-4;   // µm/s → cm/s
      vl += c.aL * k; vr += c.aR * k;
    }
    vPk = Math.max(vPk, Math.abs(vl), Math.abs(vr));
  }
  return { latPk, vertPk, vPk, fMin, fMax };
}

// The envelope (tracing): the effective wall displacement that a stylus with the radius rScan [µm] “sees” at the time t at the groove speed V [mm/s].
export function tracedDisp(comps, t, ch, V, rScan, nPts = 25) {
  const v = V * 1000;                                       // µm/s
  const span = Math.min(6 * rScan, 20);
  let best = -Infinity, bestU = 0;
  for (let i = 0; i < nPts; i++) {
    const u = -span + (2 * span * i) / (nPts - 1);          // µm along the groove
    const d = wallDisp(comps, t + u / v)[ch] - (u * u) / (2 * rScan);
    if (d > best) { best = d; bestU = u; }
  }
  return { d: best, u: bestU };
}

// The smallest curvature radius of the modulation [µm] (to track without distortion it must be larger than the stylus radius along the groove).
export function minCurvatureRadius(comps, V) {
  if (comps.sampled) return comps.sampled.minCurvatureRadius(V);
  if (!comps.length) return Infinity;
  const v = V * 1000;
  let k = 0;
  for (const c of comps) {
    const kk = (2 * Math.PI * c.f / v) ** 2;
    k += Math.max(Math.abs(c.aL), Math.abs(c.aR)) * kk;
  }
  return 1 / k;
}
