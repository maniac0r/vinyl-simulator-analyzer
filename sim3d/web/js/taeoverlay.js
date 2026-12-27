// The “TAE on LP” layer: the record surface is colored by |TAE(r)| (the same curve as the TAE(r) graph in the right panel). The map like a traffic light:
// green = TAE ≈ 0 (ideal) → yellow → orange → red/purple at |TAE| ≥ TAE_FULL (bad). A pure module without Three.js (the sampling and the map can be tested);
// the texture (LUT) and the color mixing are done by scene.js / groove3d.js in the shaders.
import * as P from './physics.js';

export const TAE_FULL = 2.0;       // |TAE| in °, from which the color is fully green
export const STEP_MM = 1;
export const GOOD_RGB = [48, 208, 104];                                   // green: TAE = 0
export const BAD_RGB = [226, 40, 112];                                    // red-purple: |TAE| ≥ TAE_FULL
export const MAP = [[0, GOOD_RGB], [0.3, [196, 214, 48]], [0.58, [248, 150, 30]], [1, BAD_RGB]];   // green → yellow → orange → red

const lerp = (a, b, t) => a + (b - a) * t;

// The color [r, g, b] (0-255) for the given TAE in °; an invalid value (outside the formula's domain) → null
export function taeColor(tae) {
  if (!Number.isFinite(tae)) return null;
  const k = Math.min(1, Math.abs(tae) / TAE_FULL);
  for (let i = 1; i < MAP.length; i++) {
    if (k <= MAP[i][0]) {
      const [k0, c0] = MAP[i - 1], [k1, c1] = MAP[i], f = (k - k0) / (k1 - k0);
      return c0.map((v, j) => Math.round(lerp(v, c1[j], f)));
    }
  }
  return MAP[MAP.length - 1][1].slice();
}

// The TAE(r) curve for the whole grooved area: [{ r, tae }] in STEP_MM steps from R_IN to R_OUT. The same procedure as the graph in the right panel
// (the full model of the forces and the geometry, without the warp, eccentricity and fluctuation, which are unrelated to the radius).
export function taeSweep(params, step = STEP_MM) {
  const radii = [];
  for (let r = P.R_IN; r < P.R_OUT; r += step) radii.push(r);
  radii.push(P.R_OUT);
  return P.sweepRadius({ ...params, wobble: 0, warp: 0, ecc: 0 }, radii).map((x) => ({ r: x.r, tae: x.tae }));
}

// A key that tells whether the curve could not have changed (the stylus radius, the warp etc. do not enter it)
export function taeKey(params) { return JSON.stringify({ ...params, r: 0, wobble: 0, warp: 0, ecc: 0 }); }

// TAE linearly interpolated at the radius r (outside R_IN … R_OUT = NaN)
export function taeAt(sweep, r) {
  if (!sweep?.length || r < sweep[0].r || r > sweep[sweep.length - 1].r) return NaN;
  const k = Math.min(sweep.length - 2, Math.max(0, Math.floor((r - sweep[0].r) / (sweep[1].r - sweep[0].r))));
  const a = sweep[k], b = sweep[k + 1];
  const f = (r - a.r) / (b.r - a.r || 1);
  return a.tae + (b.tae - a.tae) * f;
}

// A 1D texture (RGBA8, n texels) for the radii rMin … rMax; outside the grooved area the alpha is 0 (the shader does not color there)
export function taeLut(sweep, rMin, rMax, n) {
  const out = new Uint8Array(n * 4);
  for (let i = 0; i < n; i++) {
    const c = taeColor(taeAt(sweep, rMin + ((i + 0.5) / n) * (rMax - rMin)));
    if (c) out.set([c[0], c[1], c[2], 255], i * 4);
  }
  return out;
}
