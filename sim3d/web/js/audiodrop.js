// The sound of the needle drop on the record - a pure module without the DOM/WebAudio (tested in Node, tests/audiodrop.test.mjs).
//
// What happens at the drop and what of it can be heard:
//   • the stylus hits the groove wall: a short crack (a broadband “tick”, the stronger the higher the impact speed),
//   • the arm with the cartridge swings on its resonance (the elastic cantilever + the arm mass, f0 ≈ 8 - 12 Hz) and the oscillation decays according to the damping ζ:
//     10 Hz alone is not audible, but in the phono preamp (RIAA boosts the bass by ≈ 20 dB) and the loudspeakers harmonics arise,
//     which give the typical “thump” (hence the oscillation is slightly distorted - tanh adds odd harmonics),
//   • the body of the “bump”: a deep noise (≈ 50 - 300 Hz) that decays as fast as the resonance.
// The inputs are what the simulation computes (playback.js): the impact speed, the resonances f0 / f0v and the damping ζ - from a needle-drop measurement if entered,
// otherwise from the ideal model (ζ = 0.1, f0 from the compliance and the mass). Bounces are triggered as further, weaker impacts.
export const DROP_MAX_SEC = 1.6;

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

// the impact loudness (peak 0 - 0.95) according to the impact speed [mm/s]: 3 mm/s (a normal lowering of the lift) ≈ 0.35
export const dropLevel = (speed) => Math.min(0.95, 0.35 * Math.pow(Math.max(0.05, speed) / 3, 0.7));

// opts: { speed [mm/s], f0, f0v [Hz], zeta, offsetUm [µm], sr, strength (1 = the first impact, < 1 = a bounce), seed }
export function synthDrop({ speed = 3, f0 = 10, f0v = 0, zeta = 0.1, offsetUm = 0, sr = 48000, strength = 1, seed = 1 } = {}) {
  const fr = Math.min(40, Math.max(3, f0v > 0 ? f0v : f0 > 0 ? f0 : 10));
  const z = Math.min(0.6, Math.max(0.01, Number.isFinite(zeta) ? zeta : 0.1));
  const w0 = 2 * Math.PI * fr;
  const tau = 1 / (z * w0);                                         // the decay time constant of the envelope exp(−ζ ω t)
  const dur = Math.min(DROP_MAX_SEC, Math.max(0.25, 5 * tau));
  const N = Math.round(sr * dur);
  const L = new Float32Array(N), R = new Float32Array(N);
  const rndL = mulberry32(seed * 2 + 1), rndR = mulberry32(seed * 2 + 2);
  const wd = w0 * Math.sqrt(1 - Math.min(0.95, z) ** 2);
  const bodyTau = Math.min(0.4, Math.max(0.05, 0.35 * tau));        // the body of the bump decays faster than the oscillation itself
  const lat = Math.min(1, Math.max(0, offsetUm / 100));            // the lateral deviation of the impact: more “scuffing” sideways (a sharper tick)
  // one-pole filters: a high-pass (≈ 50 Hz) and a low-pass (≈ 300 Hz) for the body, the band 0.8 - 6 kHz for the tick
  const lp = (f) => 1 - Math.exp((-2 * Math.PI * f) / sr);
  const aLo = lp(300), aHi = lp(50), aT1 = lp(6000), aT2 = lp(800);
  let bL = 0, bR = 0, hL = 0, hR = 0, tL1 = 0, tR1 = 0, tL2 = 0, tR2 = 0;
  const tickTau = 0.004 * (1 + 0.8 * lat);
  const shape = (x) => Math.tanh(2.2 * x) / Math.tanh(2.2);
  let pk = 0;
  for (let i = 0; i < N; i++) {
    const t = i / sr;
    const env = Math.exp(-t / tau), attack = 1 - Math.exp(-t / 0.0015);
    const boom = shape(env * Math.sin(wd * t)) * attack;
    const nl = rndL() * 2 - 1, nr = rndR() * 2 - 1;
    bL += aLo * (nl - bL); hL += aHi * (bL - hL);                     // the band 50 - 300 Hz
    bR += aLo * (nr - bR); hR += aHi * (bR - hR);
    const body = Math.exp(-t / bodyTau) * attack;
    tL1 += aT1 * (nl - tL1); tL2 += aT2 * (tL1 - tL2);
    tR1 += aT1 * (nr - tR1); tR2 += aT2 * (tR1 - tR2);
    const tick = Math.exp(-t / tickTau);
    const l = 0.55 * boom + 5.5 * (bL - hL) * body + 7 * (tL1 - tL2) * tick * 0.8;
    const r = 0.55 * boom + 5.5 * (bR - hR) * body + 7 * (tR1 - tR2) * tick * 0.8;
    L[i] = l; R[i] = r;
    const a = Math.max(Math.abs(l), Math.abs(r));
    if (a > pk) pk = a;
  }
  const level = dropLevel(speed) * Math.min(1, Math.max(0, strength));
  const g = pk > 0 ? level / pk : 0;
  const m = Math.min(N, Math.round(0.02 * sr));                         // the ramp down to zero (no click at the end)
  for (let i = 0; i < N; i++) { const k = i >= N - m ? 0.5 + 0.5 * Math.cos((Math.PI * (i - (N - m))) / m) : 1; L[i] *= g * k; R[i] *= g * k; }
  return { L, R, sr, seconds: dur, peak: level, tau, f: fr, zeta: z };
}
