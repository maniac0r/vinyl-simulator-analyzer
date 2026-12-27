import test from 'node:test';
import assert from 'node:assert/strict';
import { LP_FORMATS, lpFormat, recordMarks, MATS, matThickness, extraMatThickness, pillarDelta, chassisDz, puckSpec, isolationDb, platformHeight,
  RECORD_WEIGHTS, REF_RECORD_MM, recordThickness, recordWeightFor, recordDelta, shimParams, shimMinThickness, shimFootprint, DEFAULT_SHIM } from '../web/js/accessories.js';
import * as P from '../web/js/physics.js';
import { readFileSync, readdirSync } from 'node:fs';

test('record formats: 12″ matches the constants used so far (146.05 / 60.325 / R 150.8)', () => {
  const f = LP_FORMATS.lp12;
  assert.equal(f.R, 150.8); assert.equal(f.rOut, 146.05); assert.equal(f.rIn, 60.325);
  for (const x of Object.values(LP_FORMATS)) { assert.ok(x.R > x.rOut && x.rOut > x.rIn && x.rIn > x.labelR, x.id); }
  assert.equal(lpFormat('nothing').id, 'lp12');
  assert.ok(LP_FORMATS.lp10.R < LP_FORMATS.lp12.R && LP_FORMATS.lp7.R < LP_FORMATS.lp10.R);
});

test('record marks: 12″ = 2 circles (start, end); “all” = 6; off = 0', () => {
  const m = recordMarks('lp12');
  assert.deepEqual(m.map((x) => [x.kind, x.r]), [['start', 146.05], ['end', 60.325]]);
  assert.equal(recordMarks('all').length, 6);
  assert.equal(recordMarks('off').length, 0);
  for (const x of recordMarks('all')) assert.ok(Number.isInteger(x.dashes) && x.dashes >= 8);
});

test('mat thickness: original, off, preset and custom (with clamping)', () => {
  assert.equal(matThickness({ on: true, kind: 'stock' }, 1.0), 1.0);
  assert.equal(matThickness({ on: false, kind: 'stock' }, 1.0), 0);
  assert.equal(matThickness({ on: true, kind: 'hexmat' }, 1.0), 3.0);
  assert.equal(matThickness({ on: true, kind: 'custom', t: 4.5 }, 1.0), 4.5);
  assert.equal(matThickness({ on: true, kind: 'custom', t: 99 }, 1.0), 15);
  assert.equal(matThickness({ on: true, kind: 'custom', t: NaN }, 1.0), 1.0);
  assert.ok(MATS.every((m) => m.id === 'stock' || m.id === 'custom' || m.t > 0));
});

test('arm height relative to the record: without a mat like the previous matExtra, a thicker mat lowers the arm', () => {
  const stock = 3;
  assert.equal(-pillarDelta({ on: false, kind: 'stock' }, stock), stock);              // pillar_eff = pillar + matThickness (the original behavior)
  assert.equal(pillarDelta({ on: true, kind: 'stock' }, stock), 0);
  assert.equal(pillarDelta({ on: true, kind: 'custom', t: 5 }, stock), 2);             // 2 mm thicker → pillar_eff = pillar − 2
  // the base is the mat from the calibrator (Hexmat 3 mm) for a model with the original 1 mm
  assert.equal(pillarDelta({ on: true, kind: 'hexmat' }, 1, 3), 0);
  assert.equal(pillarDelta({ on: true, kind: 'stock' }, 1, 3), -2);
});

test('chassis shift in 3D: zero with the original mat, up by the thickness without a mat, down with a thicker one', () => {
  assert.equal(chassisDz({ on: true, kind: 'stock' }, 1), 0);
  assert.equal(chassisDz({ on: false, kind: 'stock' }, 1), 1);
  assert.equal(chassisDz({ on: true, kind: 'hexmat' }, 1), -2);
});

test('puck: the model is drawn from the model; the presets have a weight and dimensions; a custom one is clamped', () => {
  assert.equal(puckSpec({ kind: 'model' }), null);
  const s = puckSpec({ kind: 'puck' });
  assert.ok(s.g > 0 && s.d > 0 && s.h > 0);
  const c = puckSpec({ kind: 'custom', g: 5000, d: 10, h: 1 });
  assert.deepEqual([c.g, c.d, c.h], [3000, 30, 5]);
});

test('platform attenuation from the table: exact points, interpolation, outside the table', () => {
  const pts = [{ hz: 20, db: -8.9 }, { hz: 40, db: -22.1 }, { hz: 100, db: -34 }];
  assert.equal(isolationDb(pts, 20), -8.9);
  assert.ok(Math.abs(isolationDb(pts, 40) + 22.1) < 1e-9);
  const mid = isolationDb(pts, 28.284);                                                  // geometric center of 20 and 40 Hz
  assert.ok(Math.abs(mid - (-8.9 + -22.1) / 2) < 0.01);
  assert.equal(isolationDb(pts, 10), null);
  assert.equal(isolationDb(pts, 200), null);
  assert.equal(isolationDb([], 20), null);
});

test('platforms built into models/accessory: height, dimensions and groups', () => {
  const dir = new URL('../models/accessory/', import.meta.url);
  const plat = readdirSync(dir).filter((f) => f.endsWith('.json')).map((f) => JSON.parse(readFileSync(new URL(f, dir)))).filter((m) => m.role === 'platform');
  assert.ok(plat.length >= 5, `at least 5 platforms expected, found${plat.length}`);
  for (const m of plat) {
    const h = platformHeight(m);
    assert.ok(h >= 20 && h <= 120, `${m.id}: height${h}`);
    assert.ok(Array.isArray(m.physics.footprint) && m.physics.footprint.length === 2, m.id);
    assert.ok(Object.values(m.groups).flat().length > 3, m.id);
    // the whole body must lie between z = 0 (the bottom) and the height
    for (const part of Object.values(m.groups).flat()) {
      const z = part.at?.[2] ?? 0;
      const hh = part.type === 'box' ? part.size[2] : part.h ?? 0;
      assert.ok(z - hh / 2 >= -0.01 && z + hh / 2 <= h + 0.01, `${m.id}: part${part.type} outside the height (${z - hh / 2} … ${z + hh / 2}, height${h})`);
    }
  }
  const iso = plat.find((m) => m.id.includes('isohertz'));
  assert.ok(iso && iso.physics.isolation.points.length >= 8);
});

test('fixed platter mat (Signature 12): it cannot be removed, another mat lies on top', () => {
  const stock = 1.0, fx = (o) => ({ fixed: true, on: true, kind: 'stock', ...o });
  assert.equal(matThickness(fx({}), stock), 1.0);
  assert.equal(matThickness(fx({ on: false }), stock), 1.0, 'even an “off” mat stays - it is part of the platter');
  assert.equal(matThickness(fx({ kind: 'hexmat' }), stock), 4.0);
  assert.equal(matThickness(fx({ kind: 'custom', t: 2.5 }), stock), 3.5);
  assert.equal(extraMatThickness(fx({ kind: 'hexmat' })), 3.0);
  assert.equal(extraMatThickness(fx({})), 0);
  assert.equal(chassisDz(fx({ kind: 'hexmat' }), stock), -3.0, 'the chassis is lower by the thickness of the additional mat');
  assert.equal(pillarDelta(fx({ kind: 'hexmat' }), stock, stock), 3.0);
  // the original behavior without `fixed` stays
  assert.equal(matThickness({ on: false, kind: 'stock' }, stock), 0);
});

test('the Signature 12 and SL-DL1 models have a fixed mat (part of the platter), the other turntables do not', () => {
  const ids = readdirSync(new URL('../models/turntable/', import.meta.url)).filter((f) => f.endsWith('.json'));
  const fixed = ids.filter((f) => JSON.parse(readFileSync(new URL(`../models/turntable/${f}`, import.meta.url), 'utf8')).physics.matFixed === true);
  assert.deepEqual(fixed, ['pro-ject-signature-12.json', 'technics-sl-dl1.json']);          // SL-DL1: the rubber surface is part of the platter
});

test('record thickness by weight: 120 g ≈ 1.2 mm … 200 g ≈ 2.0 mm; the reference 2.0 mm = zero change', () => {
  assert.deepEqual(RECORD_WEIGHTS, [120, 140, 160, 180, 200]);
  assert.equal(recordThickness({ w: 120 }), 1.2); assert.equal(recordThickness({ w: 140 }), 1.4);
  assert.equal(recordThickness({ w: 180 }), 1.8); assert.equal(recordThickness({ w: 200 }), 2.0);
  assert.equal(REF_RECORD_MM, 2.0);
  assert.equal(recordDelta({ w: 200 }), 0);
  assert.ok(Math.abs(recordDelta({ w: 120 }) + 0.8) < 1e-9, 'a thinner record → the surface lower');
  assert.equal(recordThickness({ w: 'custom', t: 1.55 }), 1.55);
  assert.equal(recordThickness({ w: 'custom', t: 9 }), 3.0, 'zovretie na 3 mm');
  assert.equal(recordThickness({ w: 'custom', t: 0.1 }), 0.6, 'zovretie na 0,6 mm');
  assert.equal(recordThickness(undefined), 2.0);
});

test('the weight of a 7″ and 10″ record at the same thickness is proportional to the area (≈ 40 g single, ≈ 85 g ten-inch at 1.2 mm)', () => {
  assert.equal(recordWeightFor('lp12', 1.8), 180);
  assert.equal(recordWeightFor('lp7', 1.2), 40);
  assert.equal(recordWeightFor('lp10', 1.2), 85);
  assert.ok(recordWeightFor('lp7', 2.0) < recordWeightFor('lp10', 2.0) && recordWeightFor('lp10', 2.0) < recordWeightFor('lp12', 2.0));
});

test('record thickness changes SRA like the arm height: a thinner record → SRA grows', () => {
  const sra = (rec) => P.solve({ ...P.defaultParams(), pillar: -recordDelta({ w: rec }) }, { r: 100 }).sra;
  assert.ok(sra(120) > sra(200) && sra(200) > 0);
  const perMm = (sra(120) - sra(200)) / 0.8;
  assert.ok(perMm > 0.1 && perMm < 0.4, `SRA per mm of thickness${perMm}`);
});

test('shim: off by default, changes both the thickness and the angle', () => {
  assert.equal(DEFAULT_SHIM.on, false);
  assert.deepEqual(shimParams(DEFAULT_SHIM), { shimT: 0, shimAngle: 0, shimAz: 0 });
  assert.deepEqual(shimParams({ on: true, angle: -4, t: 1.5 }), { shimT: 1.5, shimAngle: -4, shimAz: 0 });
  assert.equal(shimParams({ on: true, angle: 0, az: 9, t: 1.5 }).shimAz, 3, 'the azimuth is clamped to ±3°');
  assert.equal(shimParams({ on: true, angle: 0, az: -9, t: 1.5 }).shimAz, -3);
  assert.equal(shimParams({ on: true, angle: -99, t: 1.5 }).shimAngle, -10, 'the WallyTools range +3 to −10°');
  assert.equal(shimParams({ on: true, angle: 99, t: 1.5 }).shimAngle, 3);
  const thin = shimParams({ on: true, angle: -10, t: 0.2 });
  assert.ok(Math.abs(thin.shimT - shimMinThickness(-10, 0, shimFootprint())) < 1e-9 && thin.shimT > 2, 'a wedge with a 10° slope cannot have a negative thinner edge');
  const m = { length: 22.4, width: 17.4 }, fp = shimFootprint(m);
  assert.ok(Math.abs(fp.len - 22.0) < 1e-9 && Math.abs(fp.wid - 17.0) < 1e-9, 'the wedge is 0.4 mm smaller than the top surface of the cartridge');
  assert.ok(shimMinThickness(-4, 2, fp) > shimMinThickness(-4, 0, fp), 'a sideways tilt increases the minimum thickness');
  assert.ok(shimParams({ on: true, angle: -4, az: 3, t: 0.1 }, m).shimT >= shimMinThickness(-4, 3, fp) - 1e-9);
});

test('shim in the physics: a negative angle = SRA and VTA decrease (like a lower arm); the shim thickness = a lower arm', () => {
  const b = P.defaultParams(), at = (o) => P.solve({ ...b, ...o }, { r: 100 });
  const s0 = at({});
  for (const a of [-4, -10, 3]) { const s = at({ shimAngle: a }); assert.ok(Math.abs(s.sra - s0.sra - a) < 0.01, `SRA ${a}`); assert.ok(Math.abs(s.vta - s0.vta - a) < 0.01, `VTA ${a}`); }
  const t1 = at({ shimT: 1 }), p1 = at({ pillar: -1 });
  assert.ok(Math.abs(t1.sra - p1.sra) < 1e-3 && t1.sra < s0.sra, 'a 1 mm shim ≈ an arm 1 mm lower');
  assert.ok(Math.abs(at({ shimAngle: -4 }).tae - s0.tae) < 1e-3, 'tilting about the stylus changes neither the stylus position nor the TAE');
});

test('shim: azimuth - a positive value increases the azimuth by exactly that angle, SRA/VTA and the stylus position stay', () => {
  const b = P.defaultParams(), at = (o) => P.solve({ ...b, ...o }, { r: 100 });
  const s0 = at({});
  for (const a of [-2, -0.5, 1.5]) {
    const s = at({ shimAz: a });
    assert.ok(Math.abs(s.azimuth - s0.azimuth - a) < 0.005, `azimuth${a}`);
    assert.ok(Math.abs(s.sra - s0.sra) < 0.05 && Math.abs(s.vta - s0.vta) < 0.02, 'SRA/VTA practically do not change');
    assert.ok(Math.abs(s.arm.tip[0] - s0.arm.tip[0]) < 1e-9 && Math.abs(s.arm.tip[1] - s0.arm.tip[1]) < 1e-9, 'the stylus stays in place');
  }
  const both = at({ shimAngle: -4, shimAz: 1 });
  assert.ok(Math.abs(both.sra - s0.sra + 4) < 0.05 && Math.abs(both.azimuth - s0.azimuth - 1) < 0.1, 'the two axes are almost independent (the coupling ≈ sin(cartridge rotation) · slope)');
});
