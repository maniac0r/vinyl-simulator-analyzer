// The drawing theme and the TAE on LP layer (pure modules without Three.js). Run: node --test tests/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { DiagramTheme, THEME_KEY } from '../web/js/theme.js';
import * as T from '../web/js/taeoverlay.js';
import * as P from '../web/js/physics.js';

const mem = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), m }; };
const media = (matches) => { const l = []; return { matches, addEventListener: (_, f) => l.push(f), set(v) { this.matches = v; l.forEach((f) => f()); } }; };

test('the drawing theme: by the system by default, the button flips it and remembers it', () => {
  const st = mem(), md = media(true);
  const th = new DiagramTheme({ media: md, storage: st });
  assert.equal(th.dark, true);                         // the system dark → the drawing dark
  th.toggle();
  assert.equal(th.dark, false); assert.equal(st.getItem(THEME_KEY), '1');
  const again = new DiagramTheme({ media: media(true), storage: st });
  assert.equal(again.dark, false);                     // the negation is remembered
  th.toggle(); assert.equal(th.dark, true); assert.equal(st.getItem(THEME_KEY), '0');
});

test('the drawing theme: a change of the system theme shows and is announced; without media and storage it is light', () => {
  const md = media(false), th = new DiagramTheme({ media: md, storage: mem() });
  const seen = [];
  th.subscribe((d) => seen.push(d));
  assert.equal(th.dark, false);
  md.set(true);
  assert.equal(th.dark, true); assert.deepEqual(seen, [true]);
  th.toggle();                                        // the flip stays even after the next system change
  md.set(false);
  assert.deepEqual(seen, [true, false, true]); assert.equal(th.dark, true);
  const bare = new DiagramTheme();
  assert.equal(bare.dark, false); bare.toggle(); assert.equal(bare.dark, true);
  const broken = new DiagramTheme({ storage: { getItem() { throw new Error('x'); }, setItem() { throw new Error('x'); } } });
  broken.toggle(); assert.equal(broken.dark, true);   // private mode: without storage, but it works
});

test('the TAE layer: the map green (0°) → yellow → orange → red (TAE_FULL and more), the sign is not distinguished', () => {
  assert.deepEqual(T.taeColor(0), T.GOOD_RGB);                      // ideal = green
  assert.deepEqual(T.taeColor(T.TAE_FULL), T.BAD_RGB);
  assert.deepEqual(T.taeColor(5), T.taeColor(T.TAE_FULL));          // above TAE_FULL it no longer changes
  assert.deepEqual(T.taeColor(-1.3), T.taeColor(1.3));
  assert.deepEqual(T.taeColor(T.TAE_FULL * T.MAP[2][0]), T.MAP[2][1]);   // orange in the middle
  assert.equal(T.taeColor(NaN), null);
  const [r0, g0] = T.taeColor(0), [r1, g1] = T.taeColor(T.TAE_FULL);
  assert.ok(g0 > r0 && r1 > g1, 'green dominates at the ideal, red at a large error');
  // a smooth transition without jumps and the red component grows, the green drops from orange onward
  let prev = T.taeColor(0);
  for (let t = 0.02; t <= T.TAE_FULL + 1e-9; t += 0.02) {
    const c = T.taeColor(t);
    assert.ok(c.every((v, k) => Math.abs(v - prev[k]) <= 12), `jump at t=${t}`);
    prev = c;
  }
  const o = T.taeColor(T.TAE_FULL * T.MAP[2][0]);
  for (const [a, b] of [[1.3, 1.6], [1.6, 2.0]]) assert.ok(T.taeColor(b)[1] <= T.taeColor(a)[1] && T.taeColor(b)[1] <= o[1] + 1);
});

test('the TAE layer: the curve is the one from the TAE(r) graph and covers the whole grooved area', () => {
  const p = P.defaultParams();
  const sw = T.taeSweep(p);
  assert.equal(sw[0].r, P.R_IN); assert.equal(sw[sw.length - 1].r, P.R_OUT);
  const ref = P.sweepRadius({ ...p, wobble: 0, warp: 0, ecc: 0 }, sw.map((x) => x.r));
  sw.forEach((x, i) => assert.equal(x.tae, ref[i].tae));
  assert.ok(Math.abs(T.taeAt(sw, sw[10].r) - sw[10].tae) < 1e-12);
  const mid = T.taeAt(sw, (sw[10].r + sw[11].r) / 2);
  assert.ok(mid >= Math.min(sw[10].tae, sw[11].tae) - 1e-12 && mid <= Math.max(sw[10].tae, sw[11].tae) + 1e-12);
  assert.ok(Number.isNaN(T.taeAt(sw, 50)) && Number.isNaN(T.taeAt(sw, 150)));
});

test('the TAE layer: the LUT is transparent outside the grooved area and inside it matches the map; the key ignores the stylus radius', () => {
  const p = P.defaultParams(), sw = T.taeSweep(p);
  const n = 512, r0 = 55, r1 = 150, lut = T.taeLut(sw, r0, r1, n);
  assert.equal(lut.length, n * 4);
  const at = (r) => { const i = Math.floor(((r - r0) / (r1 - r0)) * n); return [...lut.slice(i * 4, i * 4 + 4)]; };
  assert.equal(at(57)[3], 0); assert.equal(at(148)[3], 0);          // the label and the edge outside the grooved area
  const mid = at(100), c = T.taeColor(T.taeAt(sw, r0 + ((Math.floor(((100 - r0) / (r1 - r0)) * n) + 0.5) / n) * (r1 - r0)));
  assert.deepEqual(mid, [...c, 255]);
  assert.equal(T.taeKey({ ...p, r: 70 }), T.taeKey({ ...p, r: 120, warp: 1.2, ecc: 0.3, wobble: 0.05 }));
  assert.notEqual(T.taeKey(p), T.taeKey({ ...p, d: p.d + 0.5 }));
  // with the ideal geometry the TAE at the null points is ≈ 0 → the color there is (almost) purple
  const g = P.presetGeometry(p.L, 'baerwald');
  const ideal = T.taeSweep({ ...p, d: g.d, beta: g.beta, shift: 0, hsAzimuth: 0, tubeRoll: 0, tiltLR: 0, tiltFB: 0, platterTiltLR: 0, platterTiltFB: 0, stylusAzErr: 0, stylusSraErr: 0, stylusYawErr: 0 });
  for (const r of P.nullRadii(p.L, g.d, g.beta)) assert.ok(Math.abs(T.taeAt(ideal, r)) < 0.2, `null point${r}`);
});
