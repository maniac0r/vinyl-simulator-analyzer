// The synthesis of the test-LP signals into sound (a pure module without the DOM/WebAudio - tested in Node, tests/audio.test.mjs).
//
// The track signal (signals.js) = the components {f, aL, aR [µm along the wall normal], ph}. At the output of the phono preamp (after RIAA) the
// electrical amplitude of a component is  e = (2π f a · 1e-4 cm/µm) · G_RIAA(f) / REF_V,  so 1.0 = 0 dB (7 cm/s at 1 kHz).
// The sound loop is LOOP_SEC long; the frequencies are rounded to multiples of 1 / LOOP_SEC, so the loop fits exactly on the sample
// (without a click). The sweeps (if they are to play automatically as on the record) are logarithmic and SWEEP_SEC long.
import { REF_V, riaaPlaybackGain } from './signals.js';

export const LOOP_SEC = 4;
export const SWEEP_SEC = 12;
export const A0 = 0.3;                              // 0 dB of the electrical level = −10.5 dBFS (to leave headroom for the distortion and the pink noise)
export const FMAX_RATIO = 0.45;                     // the highest frequency of a component as a fraction of the sampling frequency
const TWO_PI = 2 * Math.PI;

// the electrical amplitude (1 = 0 dB) of a component with the wall excursion a [µm] at the frequency f [Hz]
export const electricalAmp = (aUm, f) => (TWO_PI * f * aUm * 1e-4 * riaaPlaybackGain(f)) / REF_V;

// The sweeps that are played downwards on the record (the frequency falls)
const DOWN = new Set(['ap7', 'ap15']);
export const sweepDirection = (id) => (DOWN.has(id) ? -1 : 1);
export const isSweep = (sig) => !!sig.freq;
export const hasLevelRamp = (sig) => !!sig.level;

const fade = (buf, n) => {                          // a short fade-in and fade-out of the loop so that there is no click at the boundary
  const m = Math.min(n, buf.length >> 1);
  for (let i = 0; i < m; i++) { const g = 0.5 - 0.5 * Math.cos((Math.PI * i) / m); buf[i] *= g; buf[buf.length - 1 - i] *= g; }
};

function peakOf(L, R) {
  let pk = 0;
  for (let i = 0; i < L.length; i++) { const a = Math.abs(L[i]), b = Math.abs(R[i]); if (a > pk) pk = a; if (b > pk) pk = b; }
  return pk;
}

// ---------------------------------------------------------------- tones (components), the loop is exactly whole periods
export function synthComps(comps, sr, { seconds = LOOP_SEC, envelope = null, a0 = A0, fadeSec = 0 } = {}) {
  const N = Math.round(sr * seconds), T = N / sr;
  const L = new Float32Array(N), R = new Float32Array(N);
  for (const c of comps) {
    if (!(c.f > 0) || c.f > FMAX_RATIO * sr) continue;
    const f = Math.max(1, Math.round(c.f * T)) / T;
    const eL = electricalAmp(c.aL, c.f) * a0, eR = electricalAmp(c.aR, c.f) * a0;
    if (!eL && !eR) continue;
    const w = (TWO_PI * f) / sr;
    for (let i = 0; i < N; i++) { const s = Math.sin(w * i + c.ph); L[i] += eL * s; R[i] += eR * s; }
  }
  if (envelope) for (let i = 0; i < N; i++) { const g = envelope(i / N); L[i] *= g; R[i] *= g; }
  if (fadeSec > 0) { fade(L, Math.round(fadeSec * sr)); fade(R, Math.round(fadeSec * sr)); }
  return { L, R, sr, seconds: T, peak: peakOf(L, R) };
}

// ---------------------------------------------------------------- the automatic sweep (logarithmic, like the track on the record)
export function synthSweep(sig, sr, { seconds = SWEEP_SEC, a0 = A0 } = {}) {
  const dir = sweepDirection(sig.id);
  const fLo = sig.freq.min, fHi = Math.min(sig.freq.max, FMAX_RATIO * sr);
  const N = Math.round(sr * seconds);
  const L = new Float32Array(N), R = new Float32Array(N);
  // the amplitudes (L, R) as a function of frequency from the signal definition, interpolated in log f
  const M = 120, lg0 = Math.log(fLo), lg1 = Math.log(fHi);
  const tabL = new Float64Array(M), tabR = new Float64Array(M);
  for (let k = 0; k < M; k++) {
    const f = Math.exp(lg0 + ((lg1 - lg0) * k) / (M - 1));
    const c = sig.comps({ freq: f })[0];
    tabL[k] = electricalAmp(c.aL, f) * a0; tabR[k] = electricalAmp(c.aR, f) * a0;
  }
  const ratio = fHi / fLo;
  let phase = 0;
  for (let i = 0; i < N; i++) {
    const x = i / N, u = dir > 0 ? x : 1 - x;                 // the position on the log f axis
    const f = fLo * Math.pow(ratio, u);
    const pos = u * (M - 1), k = Math.min(M - 2, Math.floor(pos)), fr = pos - k;
    const s = Math.sin(phase);
    L[i] = (tabL[k] * (1 - fr) + tabL[k + 1] * fr) * s;
    R[i] = (tabR[k] * (1 - fr) + tabR[k + 1] * fr) * s;
    phase += (TWO_PI * f) / sr;
  }
  fade(L, Math.round(0.05 * sr)); fade(R, Math.round(0.05 * sr));
  return { L, R, sr, seconds: N / sr, peak: peakOf(L, R) };
}

// ---------------------------------------------------------------- noise (a continuous spectrum)
// Pink noise made of tens of sine waves would sound like a tone cluster, so it is made spectrally: in every FFT bin between f0 and f1
// the amplitude is proportional to 1/√f (equal energy per octave = pink noise) and the phase is random; the inverse FFT gives a loop that joins
// exactly (whole periods), and thanks to thousands of independent components the time waveform has a Gaussian distribution like real noise.
export const NOISE_LOG2 = 19;                       // 2^19 samples ≈ 11 s at 48 kHz
export const NOISE_REF_CREST = 3.6;                 // the reference noise peak in multiples of the RMS value

// an in-place iterative FFT (radix-2), the kernel e^{+2πi k n / N}, without normalisation
export function fft(re, im) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) {                          // the bit reversal of the indices
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; }
  }
  const half = n >> 1, cosT = new Float64Array(half), sinT = new Float64Array(half);
  for (let k = 0; k < half; k++) { const a = (TWO_PI * k) / n; cosT[k] = Math.cos(a); sinT[k] = Math.sin(a); }
  for (let len = 2; len <= n; len <<= 1) {
    const h = len >> 1, step = n / len;
    for (let i = 0; i < n; i += len) {
      for (let k = 0, w = 0; k < h; k++, w += step) {
        const a = i + k, b = a + h;
        const xr = re[b] * cosT[w] - im[b] * sinT[w], xi = re[b] * sinT[w] + im[b] * cosT[w];
        re[b] = re[a] - xr; im[b] = im[a] - xi; re[a] += xr; im[a] += xi;
      }
    }
  }
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

// spec: { f0, f1 [Hz], rmsDb (the RMS electrical level, 0 dB = the tone peak 1.0), vertical, seed }
export function synthNoise(spec, sr, { a0 = A0, log2 = NOISE_LOG2 } = {}) {
  const N = 1 << log2, T = N / sr;
  const kLo = Math.max(1, Math.ceil(spec.f0 * T)), kHi = Math.min((N >> 1) - 1, Math.floor(Math.min(spec.f1, FMAX_RATIO * sr) * T));
  const re = new Float64Array(N), im = new Float64Array(N), rnd = mulberry32(spec.seed ?? 1);
  let inv = 0;                                                   // Σ 1/f (the normalisation to the given RMS value)
  for (let k = kLo; k <= kHi; k++) inv += T / k;
  const rms = Math.pow(10, spec.rmsDb / 20) * a0;
  const c = Math.sqrt((2 * rms * rms) / inv);                    // a_k = c/√f_k  ⇒  Σ a_k²/2 = rms²
  for (let k = kLo; k <= kHi; k++) {
    const a = c / Math.sqrt(k / T), ph = TWO_PI * rnd();
    re[k] = a * Math.cos(ph); im[k] = a * Math.sin(ph);
  }
  fft(re, im);                                                   // x[n] = Re Σ a_k e^{i(2πkn/N + φ_k)}
  const L = new Float32Array(N), R = new Float32Array(N), sg = spec.vertical ? -1 : 1;
  let pk = 0;
  for (let i = 0; i < N; i++) { const v = re[i]; L[i] = v; R[i] = sg * v; const a = Math.abs(v); if (a > pk) pk = a; }
  // the “peak” for the engine (the level before the shaper and the loudness equalisation) = 3.6 σ: noise has peaks of up to ~5 σ, but they are rare;
  // equalising to the real peak would attenuate the noise by 3 dB relative to the tones. The rare larger peaks stay in the reserve of the shaper and the protection.
  return { L, R, sr, seconds: T, peak: NOISE_REF_CREST * rms, absPeak: pk };
}

// ---------------------------------------------------------------- the track signal → the sound loop
// opts: { freq, level, auto (sweeps and level rises run by themselves as on the record), sr }. A silent groove → null.
export function synthSignal(sig, { freq = null, level = null, auto = true, sr = 48000 } = {}) {
  if (!sig || !sig.comps) return null;
  if (isSweep(sig)) {
    if (auto) return { ...synthSweep(sig, sr), kind: 'sweep' };
    const comps = sig.comps({ freq: freq ?? sig.freq.def });
    return { ...synthComps(comps, sr), kind: 'tone' };
  }
  if (hasLevelRamp(sig)) {
    const hi = sig.level.max, lo = sig.level.min;
    if (auto) {                                              // the level rises from lo to hi (dB linearly in time), then the loop returns to the start
      const comps = sig.comps({ level: hi });
      return { ...synthComps(comps, sr, { seconds: SWEEP_SEC, envelope: (x) => Math.pow(10, ((lo - hi) * (1 - x)) / 20), fadeSec: 0.05 }), kind: 'ramp' };
    }
    return { ...synthComps(sig.comps({ level: level ?? sig.level.def }), sr), kind: 'tone' };
  }
  if (sig.noise) return { ...synthNoise(sig.noise, sr), kind: 'noise' };
  const comps = sig.comps({});
  if (!comps.length) return null;
  return { ...synthComps(comps, sr), kind: 'tone' };
}

// The peaks of the wall excursion [µm] and of the velocity [cm/s] of the signal (the same estimate as signalStats), for the calculation of the distortion and the tracking.
export function wallPeaks(comps) {
  if (!comps.length) return { pkL: 0, pkR: 0, vPk: 0 };
  let fMin = Infinity, fMax = 0;
  for (const c of comps) { fMin = Math.min(fMin, c.f); fMax = Math.max(fMax, c.f); }
  const T = 1 / fMin, N = Math.min(6000, Math.max(400, Math.ceil((fMax / fMin) * 24)));
  let pkL = 0, pkR = 0, vPk = 0;
  for (let i = 0; i < N; i++) {
    const t = (T * i) / N;
    let dl = 0, dr = 0, vl = 0, vr = 0;
    for (const c of comps) {
      const a = TWO_PI * c.f * t + c.ph, s = Math.sin(a), co = Math.cos(a) * TWO_PI * c.f * 1e-4;
      dl += c.aL * s; dr += c.aR * s; vl += c.aL * co; vr += c.aR * co;
    }
    pkL = Math.max(pkL, Math.abs(dl)); pkR = Math.max(pkR, Math.abs(dr));
    vPk = Math.max(vPk, Math.abs(vl), Math.abs(vr));
  }
  return { pkL, pkR, vPk };
}

// the peaks for the sound: for an automatic sweep the largest over the whole band, for a level rise at the highest level
export function audioStats(sig, { freq = null, level = null, auto = true } = {}) {
  if (!sig || !sig.comps) return { pkL: 0, pkR: 0, vPk: 0 };
  if (isSweep(sig) && auto) {
    let o = { pkL: 0, pkR: 0, vPk: 0 };
    const { min, max } = sig.freq, top = Math.min(max, 20000);
    for (let k = 0; k < 48; k++) {
      const f = min * Math.pow(top / min, k / 47);
      const w = wallPeaks(sig.comps({ freq: f }));
      o = { pkL: Math.max(o.pkL, w.pkL), pkR: Math.max(o.pkR, w.pkR), vPk: Math.max(o.vPk, w.vPk) };
    }
    return o;
  }
  if (isSweep(sig)) return wallPeaks(sig.comps({ freq: freq ?? sig.freq.def }));
  if (hasLevelRamp(sig)) return wallPeaks(sig.comps({ level: auto ? sig.level.max : (level ?? sig.level.def) }));
  return wallPeaks(sig.comps({}));
}
