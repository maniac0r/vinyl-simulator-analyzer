// The model of setup defects for the sound (a pure module without the DOM/WebAudio - tested in Node, tests/audio.test.mjs).
//
// From the physics of the setup (physics.solve → s, parameters p) and the signal it derives what should happen to the sound, with the same formulas
// as the Δ panel in the Diagram drawing (diagram_metrics.js), so “THD 0.5 %” or “crosstalk −26 dB” mean the same thing there and here:
//
//   azimuth     → rotation of the cartridge axes: the channel matrix (balance for a mono signal, crosstalk L→R and R→L ± tan θ, the cartridge's own separation 30 dB)
//   zenith (TAE) → the second harmonic (s.hd2 at 10 cm/s, proportional to the signal velocity) and a delay of one channel (s.delayUs)
//   SRA         → a slight treble tilt (more SRA = brighter) and an increase of the second harmonic with the deviation from the design SRA
//   tracking force, anti-skate → the groove-tracking ability separately for the left and the right wall (s.trackL / trackR) → soft clipping on failure
//   rotation, wow, flutter, eccentricity → the pitch (the playback speed and its variation)
//
// All the “sensitivity” constants are lower in MODEL - they are estimates, not a measurement. The “gain” (exag) multiplies the size of the defects
// so that even small deviations can be heard (×1 = the real size).
import { SEPARATION_DB } from './diagram_metrics.js';

const DEG = Math.PI / 180;

export const MODEL = {
  shelfDbPerDeg: 0.6,           // the treble tilt [dB per ° of the SRA deviation] at 5 kHz and above (+ = brighter with a larger SRA)
  shelfHz: 5000,
  shelfMaxDb: 14,
  sraHd2PerDeg: 0.12,           // the increase of the second harmonic [% at 10 cm/s per ° of the SRA deviation]
  trackKnee: 0.6,               // from what fraction of the capability (excursion/trackability) the tracking failure starts (as trackingThdPct)
  trackGain: 1.05,              // a fine adjustment so that the THD of the shaper matches the trackingThdPct formula (±15 % for ρ 0.7-1.2)
  refCutoffHz: 315,             // the frequency at which the trackability is specified (µm lateral)
  wowHz: 0.555, flutterHz: 11,  // the same as the platter animation in scene.js
};

// ---------------------------------------------------------------- the shaper: the second harmonic + tracking failure
// The input w is the instantaneous excursion in units of the signal PEAK (|w| = 1 = the largest excursion of the track).
//   k2  : y = w + k2·w²  (the second harmonic at the peak = k2 / 2)
//   rho : the peak excursion / the ability to follow the wall (1 = exactly at the limit); above the knee the excursion is limited softly
export function trackSoftClip(u, knee = MODEL.trackKnee) {
  const a = Math.abs(u);
  if (a <= knee) return u;
  const y = knee + (1 - knee) * Math.tanh((a - knee) / (1 - knee));
  return u < 0 ? -y : y;
}

export function shaperValue(w, k2, rho) {
  const w2 = w + k2 * w * w;
  if (!(rho > 1e-3)) return w2;
  const g = rho * MODEL.trackGain;
  return trackSoftClip(w2 * g) / g;
}

// the curve for the WaveShaperNode: index → z ∈ [−1, 1], where |z| = 1 corresponds to w = scale (a multiple of the peak)
export function shaperCurve(k2, rho, n = 4097, scale = 4) {
  const c = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const z = -1 + (2 * i) / (n - 1);
    c[i] = shaperValue(z * scale, k2, rho) / scale;
  }
  return c;
}

// ---------------------------------------------------------------- signal peaks for the various sources
// a custom file: the peak corresponds to the velocity vPk [cm/s]; the excursion is converted to the 315 Hz equivalent (lateral → along the wall /√2)
export function fileStats(vPkCmS) {
  const latUm = (vPkCmS * 1e4) / (2 * Math.PI * MODEL.refCutoffHz);
  const wall = latUm / Math.SQRT2;
  return { pkL: wall, pkR: wall, vPk: vPkCmS };
}

export function neutralFx() {
  return {
    m: { LL: 1, RL: 0, LR: 0, RR: 1 },          // output L = LL·L + RL·R, output R = LR·L + RR·R
    delayL: 0, delayR: 0,                      // [s]
    k2: 0, rhoL: 0, rhoR: 0,
    shelfDb: 0, shelfHz: MODEL.shelfHz,
    speed: { factor: 1, wow: 0, flutter: 0, ecc: 0 },
    info: null,
  };
}

// ---------------------------------------------------------------- the main calculation
// s: the result of physics.solve (azimuth, tae, sra, hd2, delayUs, trackL, trackR, r), p: the parameters, stats: {pkL, pkR, vPk}
// opt: { exag }
export function computeFx(s, p, stats, { exag = 1, tracking = true } = {}) {
  const k = Math.max(0, exag);
  const x0 = Math.pow(10, -SEPARATION_DB / 20);

  // azimuth: a rotation of the pair of axes; for a mono signal tan(45° + a) holds, L→R = −(x0 + t), R→L = +(t − x0)
  const a = s.azimuth * k * DEG;
  const t = Math.tan(a), c = Math.cos(a);
  const m = { LL: c, RL: c * (t - x0), LR: -c * (t + x0), RR: c };

  // zenith: a delay of one channel (the sign according to s.delayUs)
  const d = (s.delayUs * k) * 1e-6;
  const delayR = d > 0 ? d : 0, delayL = d < 0 ? -d : 0;

  // the second harmonic: the zenith and the SRA deviation, proportional to the velocity (hd2 is at 10 cm/s)
  const dSra = (s.sra - (p.sraDesign ?? 92)) * k;
  const hd2At10 = Math.hypot(s.hd2 * k, MODEL.sraHd2PerDeg * Math.abs(s.sra - (p.sraDesign ?? 92)) * k);
  const hd2Pk = (hd2At10 * (stats.vPk || 0)) / 10;            // [%] at the signal peak
  const k2 = (2 * hd2Pk) / 100;

  // groove tracking: ρ = the wall peak (the lateral equivalent √2·pk) / the wall capability; the amplification of the difference relative to the ideal (the trackability from the cartridge data)
  const ideal = Math.max(1e-6, p.trackability || 70);
  const rho = (pk, cap) => {
    const r0 = (Math.SQRT2 * pk) / ideal;                     // ρ at the recommended tracking force and without a side load
    const r1 = (Math.SQRT2 * pk) / Math.max(1e-6, cap);
    return Math.max(0, r0 + k * (r1 - r0));
  };
  // with the automatic sweeps the excursion amplitude changes with frequency while the shaper has one curve: tracking is not modelled there
  const rhoL = tracking ? rho(stats.pkL, s.trackL) : 0, rhoR = tracking ? rho(stats.pkR, s.trackR) : 0;

  // SRA: the treble tilt
  const shelfDb = Math.max(-MODEL.shelfMaxDb, Math.min(MODEL.shelfMaxDb, MODEL.shelfDbPerDeg * dSra));

  const speed = {
    factor: 1 + (k * (p.speedErr || 0)) / 100,
    wow: (k * (p.wow || 0)) / 100,
    flutter: (k * (p.flutter || 0)) / 100,
    ecc: s.r > 0 ? (k * (p.ecc || 0)) / s.r : 0,
  };

  const db = (v) => 20 * Math.log10(Math.max(1e-6, Math.abs(v)));
  const dbFloor = (v) => 20 * Math.log10(Math.hypot(v, 1e-3));      // the same floor (noise) as crosstalkDb in the Δ panel
  const info = {
    balDb: db(m.LL + m.RL) - db(m.LR + m.RR),                  // mono: L − R [dB]
    xtLR: dbFloor(m.LR / m.LL), xtRL: dbFloor(m.RL / m.RR),            // crosstalk [dB]
    hd2Pct: hd2Pk, rhoL, rhoR, tracking, shelfDb, delayUs: s.delayUs * k, speedPct: (speed.factor - 1) * 100,
    exag: k,
  };
  return { m, delayL, delayR, k2, rhoL, rhoR, shelfDb, shelfHz: MODEL.shelfHz, speed, info };
}

// The resulting playback speed: the actual platter speed relative to the speed for which the recording is cut (the generated test LP tracks: 33⅓;
// a custom file: the speed chosen when it was loaded) × the speed deviation. The same ratio determines how fast the stylus travels along the track
// of a custom record (customlp.js: vT = pitch × the cutting speed / 60), so the sound and the stylus position stay synchronised.
export const RPM_NOMINAL = 100 / 3;
export const baseRate = (rpmActual, speedFactor = 1, rpmNominal = RPM_NOMINAL) => (rpmActual / (rpmNominal > 0 ? rpmNominal : RPM_NOMINAL)) * speedFactor;
