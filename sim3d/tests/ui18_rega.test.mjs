// ui18: Rega RB3000 - a straight conical tube, a shank → the plate flush (+1 mm) with the top of the tube, a thin bent horn, a lower pivot.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const model = (f) => JSON.parse(fs.readFileSync(path.join(here, '..', 'models', `${f}.json`), 'utf8'));
const arm = model('tonearm/rega-rb3000'), hs = model('headshell/rega-rb3000-mount');
const cart = model('cartridge/rega-aphelion-2');
const DEG = Math.PI / 180;

const L = arm.physics.effLength, ctt = hs.physics.holeX + cart.physics.mount.tip[0], beta = arm.physics.offsetDeg * DEG;
const Cc = [L - ctt * Math.cos(beta), ctt * Math.sin(beta)];
const toPivot = (x, y) => [Cc[0] + x * Math.cos(beta) + y * Math.sin(beta), Cc[1] - x * Math.sin(beta) + y * Math.cos(beta)];
const T = arm.physics.tube;
const nodes = T.nodes.map((n) => (n.ref === 'collar' ? [...toPivot(n.p[0], n.p[1]), n.p[2]] : n.p));
const shell = hs.groups.shell;
const plate = shell.find((p) => p.type === 'extrude');
const sweeps = shell.filter((p) => p.type === 'sweep');
const neck = sweeps[0], horn = sweeps[1];

test('ui18 Rega: the tube is straight, conical (Ø ≈ 15 → 12 mm) and horizontal', () => {
  const pe = nodes[nodes.length - 1];
  for (const n of nodes) {
    assert.equal(n[2], 0);
    assert.ok(Math.abs(n[0] * pe[1] - n[1] * pe[0]) / Math.hypot(pe[0], pe[1]) < 0.05, `node${n} lies off the line`);
  }
  for (let i = 1; i < nodes.length; i++) assert.ok(nodes[i][0] > nodes[i - 1][0], 'the nodes go forward');
  assert.ok(Math.abs(2 * T.taper[0] - 15.2) < 0.5 && Math.abs(2 * T.taper[1] - 11.8) < 0.5, 'diameter 15.2 → 11.8 mm');
  assert.ok(Math.abs(Math.atan2(pe[1], pe[0])) < 1.0 * DEG, 'the tube axis lies on the pivot-stylus line');
  assert.ok(!arm.groups.collar);
});

test('ui18 Rega: the plate is ≈ 1 mm above the top of the tube, the pivot is low and nothing sticks out above it', () => {
  const top = plate.at[2] + plate.depth / 2, bottom = plate.at[2] - plate.depth / 2;
  assert.ok(Math.abs(bottom - hs.physics.mountingFaceZ) < 0.05, 'the seating surface = the bottom of the plate');
  assert.ok(Math.abs(top - (T.taper[1] + 1.0)) < 0.2, `the top of the plate${top} is ≈ 1 mm above the top of the tube`);
  assert.ok(plate.depth >= 2.5 && plate.depth <= 3.5);
  for (let i = 0; i < neck.path.length; i++) assert.ok(neck.path[i][2] + neck.secs[i][1] <= top + 0.001);
  assert.ok(Math.abs(neck.secs[0][0] - T.taper[1]) < 0.1 && Math.abs(neck.secs[0][1] - T.taper[1]) < 0.1, 'the transition starts with a circular cross-section like the tube');
  assert.ok(Math.abs(arm.physics.collarZ - (-hs.physics.mountingFaceZ - cart.physics.mount.tip[2])) < 0.5);
  assert.equal(arm.physics.pivotHeight, arm.physics.collarZ);
  assert.ok(arm.physics.pivotHeight < 18, 'the pivot is lower than the original 26 mm');
  const base = arm.groups.base.find((p) => p.type === 'cylinder' && p.r === 11.5);
  assert.ok(base.at[2] + base.h / 2 < arm.physics.pivotHeight - 17, 'the post above the plate does not reach into the gimbal');
});

test('ui18 Rega: the plate has a shield shape, oval recesses and 3 holes; the horn is thin, tall and bent downward', () => {
  const xs = plate.outline.map((p) => p[0]), ys = plate.outline.map((p) => p[1]);
  assert.ok(Math.max(...xs) - hs.physics.holeX > 13 && Math.max(...xs) - hs.physics.holeX < 16, 'the front edge ≈ 14 mm in front of the rear screws');
  assert.ok(Math.max(...ys) - Math.min(...ys) > 21 && Math.max(...ys) - Math.min(...ys) < 27, 'the width ≈ 21 mm at the screws, ≈ 25 mm with the shank');
  assert.equal(plate.holes.filter((h) => h.slot).length, 2);
  assert.ok(plate.holes.filter((h) => h.circle).length >= 4);
  assert.ok(horn && horn.path.length >= 10);
  const ys2 = horn.path.map((p) => p[1]), zs = horn.path.map((p) => p[2]);
  const top = plate.at[2] + plate.depth / 2;
  assert.ok(Math.max(...ys2) > 28 && Math.max(...ys2) < 33, 'the horn extends ≈ 21 mm beyond the plate edge');
  assert.ok(Math.max(...zs) - top > 6 && Math.max(...zs) - top < 10, 'the horn rises ≈ 7-10 mm above the plate');
  assert.ok(zs[zs.length - 1] < Math.max(...zs) - 4, 'the tip is bent downward');
  assert.ok(Math.max(...horn.secs.map((s) => 2 * s[0])) <= 3.2, 'the horn is thin (≤ 3 mm)');
  assert.ok(2 * horn.secs[horn.secs.length - 1][0] <= 1.2, 'the tip is ≈ 1 mm');
});

test('ui18 Rega: the lift and the wires sit at the new height', () => {
  const cue = arm.groups.lift.find((p) => p.name === 'cueBar' && p.type === 'extrude');
  const tubeBottom = arm.physics.collarZ - (T.taper[0] - (T.taper[0] - T.taper[1]) * (arm.physics.liftPiston.radius - 14) / (nodes[nodes.length - 1][0] - 14));
  assert.ok(Math.abs((tubeBottom - (cue.at[2] + cue.depth / 2)) - arm.physics.liftPiston.gap) < 0.3, 'the gap under the tube = liftPiston.gap');
  assert.equal(hs.physics.wiresFollowPins, true);
  const w = hs.groups.wires;
  assert.equal(w.filter((p) => p.type === 'tube' && p.mat !== 'rubber').length, 4);
  assert.equal(w.filter((p) => p.type === 'tube' && p.mat === 'rubber').length, 1, 'the wire bundle in a black grommet');
  assert.ok(hs.materials.rubber);
  assert.deepEqual(C.validateModel(arm, { has: () => true }).issues, []);
  assert.deepEqual(C.validateModel(hs, { has: () => true }).issues, []);
});
