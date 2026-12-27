// A custom audio file as a signal cut into the groove: the file samples → the groove velocity (the inverse RIAA) → the wall excursion [µm].
// A pure module without the DOM and WebAudio (tested in Node, tests/filesignal.test.mjs).
//
// The file is taken as an electrical signal at the phono preamp output: the file peak corresponds to the peak groove velocity vCut [cm/s]
// at 1 kHz (the same “peak velocity” setting as for the sound). The groove velocity at the frequency f is e(f)·vCut / G(f), where G is
// the RIAA playback curve normalised to 1 kHz (as the signal synth in signals.js), and the excursion is its integral. The transfer from the electrical
// signal to the excursion is therefore
//     D(s) = vCut·1e4·riaaMag(1 kHz) / peak · (1 + s·T1)(1 + s·T3) / ((1 + s·T2)(s + ωh)),
// where ωh is a narrow “leaky” integrator (without it the DC component would integrate to infinity; below ≈ 4 Hz music carries nothing).
// The filter is a biquad (a bilinear transform) and is computed in sections: the groove needs the excursion only right around the stylus,
// so a window of ≈ 1 s is kept, with a lead for the filter to settle.
import { REF_V, riaaPlaybackGain } from './signals.js';

const T1 = 3180e-6, T2 = 318e-6, T3 = 75e-6;
const riaaMag = (f) => { const w = 2 * Math.PI * f; return Math.hypot(1, w * T2) / (Math.hypot(1, w * T1) * Math.hypot(1, w * T3)); };
export const RIAA_1K = riaaMag(1000);
export const LEAK_HZ = 4;
const WINDOW_SEC = 1.0, WARM_SEC = 0.5, MARGIN = 4;

// The biquad D(z) coefficients (without the gain K, which is multiplied only at the output): [b0, b1, b2, a1, a2] normalised to a0 = 1.
export function dispBiquad(sr) {
  const c = 2 * sr, wh = 2 * Math.PI * LEAK_HZ;
  const n2 = T1 * T3, n1 = T1 + T3, n0 = 1;                       // (1 + sT1)(1 + sT3)
  const d2 = T2, d1 = 1 + T2 * wh, d0 = wh;                       // (1 + sT2)(s + ωh)
  const f = (k2, k1, k0) => [k2 * c * c + k1 * c + k0, -2 * k2 * c * c + 2 * k0, k2 * c * c - k1 * c + k0];
  const [b0, b1, b2] = f(n2, n1, n0), [a0, a1, a2] = f(d2, d1, d0);
  return [b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0];
}

// The filter gain [µm per unit of signal] at the frequency f (for a test): |D(jω)| according to the analytical formula.
export function dispGainAnalytic(f, vCut = 1, peak = 1) {
  const w = 2 * Math.PI * f, wh = 2 * Math.PI * LEAK_HZ;
  return ((vCut * 1e4 * RIAA_1K) / peak) * (Math.hypot(1, w * T1) * Math.hypot(1, w * T3)) / (Math.hypot(1, w * T2) * Math.hypot(w, wh));
}

// Catmull-Rom (4 points) - a smooth excursion between the samples; the groove is finer than the sampling (a 1.6 µm step ≈ 5 µs at 330 mm/s)
const cr = (p0, p1, p2, p3, u) => p1 + 0.5 * u * (p2 - p0 + u * (2 * p0 - 5 * p1 + 4 * p2 - p3 + u * (3 * (p1 - p2) + p3 - p0)));

export class FileSignal {
  // L, R: Float32Array (mono: R = L); sr: the sampling frequency; vCut: the peak groove velocity [cm/s]
  constructor({ L, R = L, sr, vCut = 10, name = '' }) {
    this.L = L; this.R = R; this.sr = sr; this.n = L.length; this.name = name;
    this.durS = this.n / sr;
    let pk = 0;
    for (let i = 0; i < this.n; i++) { const a = Math.abs(L[i]), b = Math.abs(R[i]); if (a > pk) pk = a; if (b > pk) pk = b; }
    this.peak = Math.max(pk, 1e-4);
    this.coef = dispBiquad(sr);
    this.vCut = vCut;
    this.win = null;
    this.raw = { latPk: 0, vertPk: 0, vPk: 0, ddd: 0 };           // the peaks for vCut = 1 (scales linearly)
    this.analyzed = false;
    this.comps = this._asComps(false);
    this.inward = this._asComps(true);
    this.comps.inward = this.inward;                                // inwardComps(comps) → the right wall along the inward normal
  }

  get gain() { return (this.vCut * 1e4 * RIAA_1K) / this.peak; }   // µm per unit of the sample

  setVCut(v) { if (v > 0 && v !== this.vCut) { this.vCut = v; this.win = null; } }

  _asComps(inward) {
    const self = this;
    const sampled = {
      disp: (t) => { const d = self.disp(t); return inward ? { L: d.L, R: -d.R } : d; },
      get stats() { return self.stats; },
      minCurvatureRadius: (V) => self.minCurvatureRadius(V),
      file: self,
    };
    return Object.assign([], { sampled });
  }

  // the peak values of the excursion [µm], the velocity [cm/s] and the extreme frequencies (the same shape as signals.signalStats)
  get stats() {
    const k = this.vCut;
    return { latPk: this.raw.latPk * k, vertPk: this.raw.vertPk * k, vPk: this.raw.vPk * k, fMin: 20, fMax: Math.min(20000, 0.45 * this.sr) };
  }

  // The smallest radius of curvature of the modulation [µm] at the groove velocity V [mm/s] (from the largest second derivative of the excursion)
  minCurvatureRadius(V) {
    const dd = this.raw.ddd * this.vCut;
    return dd > 0 ? (V * 1000) ** 2 / dd : Infinity;
  }

  // A biquad over the section [i0 − warm, i1) of one channel; returns the excursion [µm] for i0 … i1 − 1.
  _run(x, i0, i1) {
    const [b0, b1, b2, a1, a2] = this.coef, g = this.gain, warm = Math.round(WARM_SEC * this.sr);
    const s = Math.max(0, i0 - warm);
    const out = new Float32Array(i1 - i0);
    let z1 = 0, z2 = 0;
    for (let i = s; i < i1; i++) {
      const xi = x[i];
      const y = b0 * xi + z1;
      z1 = b1 * xi - a1 * y + z2;
      z2 = b2 * xi - a2 * y;
      if (i >= i0) out[i - i0] = y * g;
    }
    return out;
  }

  _window(i) {
    const w = this.win;
    if (w && i - MARGIN >= w.i0 && i + MARGIN < w.i0 + w.len) return w;
    const len = Math.round(WINDOW_SEC * this.sr);
    const i0 = Math.max(0, Math.min(Math.max(0, this.n - len), Math.floor(i) - Math.round(0.12 * this.sr)));
    const i1 = Math.min(this.n, i0 + len);
    this.win = { i0, len: i1 - i0, L: this._run(this.L, i0, i1), R: this.R === this.L ? null : this._run(this.R, i0, i1) };
    if (!this.win.R) this.win.R = this.win.L;
    return this.win;
  }

  // The wall excursions at the time t [s from the start of the file] (µm along the normal): outside the file the groove is unmodulated.
  disp(t) {
    const f = t * this.sr;
    if (!(f > -1) || f >= this.n) return { L: 0, R: 0 };
    const i = Math.floor(f), u = f - i;
    const w = this._window(Math.max(0, i));
    const at = (a, k) => { const j = i + k - w.i0; return j < 0 || j >= w.len ? 0 : a[j]; };
    return {
      L: cr(at(w.L, -1), at(w.L, 0), at(w.L, 1), at(w.L, 2), u),
      R: cr(at(w.R, -1), at(w.R, 0), at(w.R, 1), at(w.R, 2), u),
    };
  }

  // The whole-file peaks (one pass through the filter in blocks; it waits between the blocks so that the page does not freeze).
  // onProgress(0..1); returns this. The peaks are for vCut = 1 (setVCut scales them linearly).
  async analyze(onProgress, { block = 1 << 20, pause = () => new Promise((r) => setTimeout(r, 0)) } = {}) {
    const [b0, b1, b2, a1, a2] = this.coef, sr = this.sr;
    const g = (1e4 * RIAA_1K) / this.peak;                      // for vCut = 1
    let zL1 = 0, zL2 = 0, zR1 = 0, zR2 = 0, lat = 0, vert = 0, vel = 0, ddd = 0;
    let dm1L = 0, dm2L = 0, dm1R = 0, dm2R = 0;
    for (let s = 0; s < this.n; s += block) {
      const e = Math.min(this.n, s + block);
      for (let i = s; i < e; i++) {
        const xl = this.L[i], xr = this.R[i];
        const yl = b0 * xl + zL1; zL1 = b1 * xl - a1 * yl + zL2; zL2 = b2 * xl - a2 * yl;
        const yr = b0 * xr + zR1; zR1 = b1 * xr - a1 * yr + zR2; zR2 = b2 * xr - a2 * yr;
        const dl = yl * g, dr = yr * g;
        const la = Math.abs(dl + dr) * Math.SQRT1_2, ve = Math.abs(dl - dr) * Math.SQRT1_2;
        if (la > lat) lat = la;
        if (ve > vert) vert = ve;
        if (i >= 2) {
          const v1 = Math.abs(dl - dm2L), v2 = Math.abs(dr - dm2R);
          const w = Math.max(v1, v2) * sr * 0.5 * 1e-4;          // cm/s (the central difference)
          if (w > vel) vel = w;
          const c1 = Math.abs(dl - 2 * dm1L + dm2L), c2 = Math.abs(dr - 2 * dm1R + dm2R);
          const c = Math.max(c1, c2) * sr * sr;                   // µm/s²
          if (c > ddd) ddd = c;
        }
        dm2L = dm1L; dm1L = dl; dm2R = dm1R; dm1R = dr;
      }
      onProgress?.(e / this.n);
      if (e < this.n) await pause();
    }
    this.raw = { latPk: lat, vertPk: vert, vPk: vel, ddd };
    this.analyzed = true;
    return this;
  }
}

// From an AudioBuffer (or an object with numberOfChannels, getChannelData, sampleRate)
export function fromAudioBuffer(buf, opts = {}) {
  const L = buf.getChannelData(0), R = buf.numberOfChannels > 1 ? buf.getChannelData(1) : L;
  return new FileSignal({ L, R, sr: buf.sampleRate, ...opts });
}

export { REF_V, riaaPlaybackGain };
