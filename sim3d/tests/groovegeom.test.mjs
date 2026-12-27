// 3D geometry of the groove and the stylus: the stylus touches the walls and nowhere passes through them.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../web/js/physics.js';
import { stylusShape, stylusRing, stylusLevels, stations, grooveSection, tipPosition, neighbourPitch, TOP } from '../web/js/groovegeom.js';
import { makeConfig, stateAt } from '../web/js/groovemodel.js';
import { SIGNALS, signalStats } from '../web/js/signals.js';

const S2 = Math.SQRT1_2;
const close = (a, b, tol = 1e-6) => assert.ok(Math.abs(a - b) <= tol, `${a} ≠ ${b}`);
const params = (extra = {}) => ({ ...P.defaultParams(), ...extra });
const comps = (s) => s.comps({ level: s.level?.def });

// the stylus surface points rotated by the azimuth and shifted to the tip position (the groove coordinate system, the section x = 0)
function stylusPoints(shape, azimuthDeg, tip) {
  const a = (azimuthDeg * Math.PI) / 180;
  const out = [];
  const oy = tip.y - shape.zMin * Math.sin(a), oz = tip.z - shape.zMin * Math.cos(a);
  for (const [y, z] of shape.front) if (z < 120) out.push([y * Math.cos(a) + z * Math.sin(a) + oy, -y * Math.sin(a) + z * Math.cos(a) + oz]);
  return out;
}

test('the seated stylus touches both walls and does not penetrate them (also with azimuth and modulation)', () => {
  for (const type of ['microline', 'elliptical', 'spherical']) {
    const shape = stylusShape(params({ stylusType: type }));
    for (const az of [-2, 0, 1.5]) for (const [cl, cr] of [[0, 0], [6, -4], [-8, -8]]) {
      const tip = tipPosition(shape, az, cl, cr);
      let gl = Infinity, gr = Infinity;
      for (const [y, z] of stylusPoints(shape, az, tip)) {
        gl = Math.min(gl, S2 * (y + z) - cl);          // the distance from the left wall, + = above the wall
        gr = Math.min(gr, S2 * (z - y) - cr);
      }
      assert.ok(gl > -0.15 && gl < 0.15, `${type} az ${az} left gap${gl}`);
      assert.ok(gr > -0.15 && gr < 0.15, `${type} az ${az} right gap${gr}`);
    }
  }
});

test('modulated track: the state from the groove model → the stylus above the walls in the section under it', () => {
  const p = params();
  const sol = P.solve(p, { r: 96 });
  const shape = stylusShape(p);
  for (const s of SIGNALS) {
    const c = comps(s);
    const cfg = makeConfig(c, sol, p);
    for (const t of [0, 0.0000731, 0.000419, 0.00137]) {
      const st = stateAt(cfg, t);
      if (st.lost) continue;
      const sec = grooveSection(cfg, t, 0, 96);
      const tip = tipPosition(shape, sol.azimuth, st.cL, st.cR);
      // the stylus bottom is above the groove bottom and between the top edges
      assert.ok(tip.z > sec.b[1] - 0.2, `${s.id}: the stylus below the groove bottom`);
      assert.ok(tip.y > sec.eL[0] - 5 && tip.y < sec.eR[0] + 5, `${s.id}: the stylus outside the groove`);
    }
  }
});

test('the stylus section profile: the width grows with the height and the edge has the radius rScan', () => {
  const shape = stylusShape(params());
  let prev = 0;
  for (const z of stylusLevels(shape)) {
    const ring = stylusRing(shape, z);
    assert.equal(ring.length, 32);
    const w = Math.max(...ring.map((q) => q[1]));
    assert.ok(w >= prev - 1e-6, 'the width does not decrease');
    close(w, shape.halfW(z), 0.05 + 0.02 * shape.halfW(z));
    prev = w;
  }
  function close(a, b, tol) { assert.ok(Math.abs(a - b) <= tol, `${a} ≠ ${b}`); }
});

test('groove section: the bottom lies on both walls, an unmodulated groove is a symmetric V', () => {
  const p = params();
  const cfg = makeConfig([], P.solve(p, { r: 96 }), p);
  const s = grooveSection(cfg, 0, 0, 96);
  assert.deepEqual([Math.round(s.eL[0]), Math.round(s.b[0]), Math.round(s.eR[0])], [-TOP, 0, TOP]);
  assert.ok(Math.abs(s.b[1]) < 1e-9);
  const far = grooveSection(cfg, 0, 3000, 96);
  assert.ok(far.yc < -40 && far.yc > -55, 'the groove curvature around the spindle');
});

test('the stations are increasing and the neighboring grooves do not overlap', () => {
  const x = stations();
  for (let i = 1; i < x.length; i++) assert.ok(x[i] > x[i - 1]);
  for (const s of SIGNALS) {
    const st = signalStats(comps(s));
    const lat = st.latPk ?? 0;
    assert.ok(neighbourPitch(lat) >= 2 * (lat + TOP), s.id);
  }
});

test('nude shank 0.1 × 0.2 mm: the section above the stylus is a rectangle, the stylus seats the same as with an ordinary shank', () => {
  const base = params({ stylusType: 'elliptical', rScan: 8, rSide: 18 });
  const nude = { ...base, shankW: 200, shankD: 100, shankLen: 520 };
  const a = stylusShape(base), b = stylusShape(nude);
  assert.equal(b.top, 520);
  const lv = stylusLevels(b);
  assert.ok(Math.abs(lv.at(-1) - 520) < 1e-9, 'the diamond ends at the height shankLen');
  for (let i = 1; i < lv.length; i++) assert.ok(lv[i] > lv[i - 1], 'the levels grow');
  const top = stylusRing(b, 520);
  const xs = top.map((q) => q[0]), ys = top.map((q) => q[1]);
  close(Math.max(...xs), 50, 1e-6); close(Math.min(...xs), -50, 1e-6);       // the thickness along the groove 0.1 mm
  close(Math.max(...ys), 100, 1e-6); close(Math.min(...ys), -100, 1e-6);     // the width across the groove 0.2 mm
  assert.ok(top.some((q) => Math.abs(Math.abs(q[0]) - 50) < 1e-6 && Math.abs(Math.abs(q[1]) - 100) < 1e-6), 'sharp corners of the rectangle');
  for (const q of stylusRing(b, 30)) assert.ok(Math.abs(q[0]) < 20 && Math.abs(q[1]) < 30, 'the stylus bottom stays narrow');
  // the contact with the walls does not depend on the shank
  for (const [cl, cr] of [[0, 0], [6, -4]]) {
    const ta = tipPosition(a, 1, cl, cr), tb = tipPosition(b, 1, cl, cr);
    close(ta.y, tb.y, 1e-9); close(ta.z, tb.z, 1e-9);
  }
  // the original shank (without shank parameters) did not change
  assert.equal(stylusShape(base).rect, false);
  assert.equal(stylusLevels(a).at(-1), 390);
});
