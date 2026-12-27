// ui22: Continuum Cobra according to the SkyFi Audio photographs - the tail bent down into a fixed polished disc, a wide hood with a beak on the nose,
// an octagonal tower with a groove and two thumb screws, a bronze bearing body and a cross arm (moves with the VTA), the “cobra” logo.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const read = (f) => fs.readFileSync(path.join(here, '..', f), 'utf8');
const model = (f) => JSON.parse(read(`models/${f}.json`));
const arm = model('tonearm/continuum-cobra'), hs = model('headshell/continuum-cobra-headshell');
const g = arm.groups;

test('ui22 Cobra: both files pass the model check and stay small', () => {
  for (const [m, f] of [[arm, 'tonearm/continuum-cobra'], [hs, 'headshell/continuum-cobra-headshell']]) {
    const rep = C.validateModel(m);
    assert.deepEqual(rep.errors || [], [], `${f}: errors`);
    assert.deepEqual(rep.warnings || [], [], `${f}: warnings`);
    assert.ok(read(`models/${f}.json`).length < 40000, `${f}: size`);
  }
});

test('ui22 Cobra: the tail starts low and vertical, the tube bends up and the hood is wide', () => {
  const t = arm.physics.tube, n = t.nodes;
  assert.equal(n[0].ref, 'pivot'); assert.equal(n[n.length - 1].ref, 'collar');
  assert.ok(n[0].p[2] <= -55, 'the tail starts ≥ 55 mm below the pivot axis');
  assert.ok(Math.abs(n[0].p[0] - n[1].p[0]) < 5, 'the tail comes out vertically (the first two nodes one above the other)');
  const near = n.find((q) => q.p[0] > 5 && q.p[0] < 12);
  assert.ok(near && Math.abs(near.p[2]) < 1.5, 'behind the pivot the tube lies at the pivot height');
  const w = t.sections.map((s) => s.a), hmax = Math.max(...t.sections.map((s) => s.b));
  assert.ok(Math.max(...w) >= 25, 'the hood ≥ 50 mm wide');
  assert.ok(hmax <= 15 && Math.max(...w) / hmax >= 1.8, 'a flat hood (width ≥ 1.8 × height)');
  assert.equal(t.sections[0].a, t.sections[0].b, 'the tail is round');
  const last = t.sections[t.sections.length - 1];
  assert.ok(last.e === 0 && last.b < 9, 'the tube flattens at the end into the nose');
});

test('ui22 Cobra: the counterweight is a fixed polished disc under the tail in the pivot (it does not move with the VTF), not a counterweight group', () => {
  assert.ok(!g.counterweight, 'the Cobra has no sliding weight');
  const disc = g.pivot.find((p) => p.type === 'lathe');
  assert.ok(disc && disc.mat === 'steel', 'a polished steel disc');
  assert.ok(!disc.axis || disc.axis === 'z', 'the vertical axis of the disc');
  assert.ok(disc.at[2] < -70, 'the disc is deep below the tube (near the deck)');
  assert.ok(arm.physics.counterweight.mass_g > 0, 'the weight mass counts toward the arm mass');
});

test('ui22 Cobra: the tower has an octagonal column, a groove with a scale, two thumb screws, an upper knob and a rod', () => {
  const ex = g.base.find((p) => p.type === 'extrude');
  assert.ok(ex && ex.outline.length >= 8, 'an octagon with rounded edges');
  const xs = ex.outline.map((q) => q[0]), ys = ex.outline.map((q) => q[1]);
  assert.ok(Math.abs(Math.max(...xs) - 24.5) < 0.2 && Math.abs(Math.min(...xs) + 24.5) < 0.2 && Math.abs(Math.max(...ys) - 24.5) < 0.2, 'the dimension across the flats ≈ 49 mm');
  assert.ok(Math.hypot(Math.max(...xs), Math.max(...ys)) > 24.8 && ex.outline.every((q) => Math.hypot(q[0], q[1]) < 27), 'the octagon corners protrude only slightly');
  assert.equal(g.base.filter((p) => p.type === 'knurl').length, 3, '2 thumb screws + an upper knob');
  assert.ok(g.base.filter((p) => p.type === 'box').length >= 10, 'a groove and scale marks');
  assert.ok(g.base.some((p) => p.type === 'tube'), 'a transparent tube');
  assert.ok(g.base.some((p) => p.type === 'cylinder' && p.r <= 1.2 && p.h >= 50), 'a chrome rod');
});

test('ui22 Cobra: the bronze body and the cross arm move with the VTA (the pillar group), the gimbal has a black base', () => {
  const mats = arm.materials;
  const bronze = g.pillar.filter((p) => mats[p.mat] && /^#[a-f0-9]{6}$/i.test(mats[p.mat].color) && p.mat.startsWith('bronze'));
  assert.ok(bronze.length >= 4, 'a bronze body, a knurled ring and two cross arms');
  assert.ok(g.pillar.filter((p) => p.type === 'extrude').length === 2, 'two L-shaped cross arms');
  assert.ok(g.yoke.length >= 5 && g.yoke.some((p) => p.mat === 'matblack'), 'the inner gimbal frame with a black plate');
});

test('ui22 Cobra: the “cobra” logo is on the left side of the arm (+y)', () => {
  const t = g.pivot.filter((p) => p.type === 'text');
  assert.ok(t.some((p) => p.text === 'cobra' && p.face === '+y'), 'the inscription cobra');
  assert.ok(t.every((p) => p.at[1] > 10), 'the logo lies on the side of the hood');
});

test('ui22 Cobra: the nose - a smooth continuation of the tube, the plate ends in the nose and the finger lift is chrome', () => {
  const sw = hs.groups.shell.find((p) => p.type === 'sweep');
  const plate = hs.groups.shell.find((p) => p.type === 'extrude' && p.plane === 'xy');
  assert.ok(sw && plate, 'sweep + plate');
  const last = sw.secs[sw.secs.length - 1];
  assert.equal(sw.path[sw.path.length - 1][2], plate.at[2], 'the end of the sweep in the plane of the plate');
  assert.ok(Math.abs(last[1] - plate.depth / 2) < 1e-6, 'the last cross-section = the plate thickness');
  assert.ok(sw.path.length <= 40 && sw.secs.length <= 40, 'a limit of 40 points');
  const fin = hs.groups.shell.find((p) => p.type === 'extrude' && p.plane === 'xz');
  assert.ok(fin && fin.mat === 'chrome' && fin.at[1] > 8, 'a chrome finger lift on the side of the nose');
});
