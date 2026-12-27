// ui13: Pro-Ject Debut Evo 2 - a straight round tube, the plate flush with its top, a lower pivot, a large “ear” for grasping.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const model = (f) => JSON.parse(fs.readFileSync(path.join(here, '..', 'models', `${f}.json`), 'utf8'));
const arm = model('tonearm/pro-ject-debut-evo-2-arm'), hs = model('headshell/pro-ject-debut-integrated-headshell');
const cart = model('cartridge/pro-ject-pick-it-mm-evo');
const DEG = Math.PI / 180;

// the tube nodes within the pivot (the collar nodes are recomputed as in scene.buildTube)
const L = arm.physics.effLength, ctt = hs.physics.holeX + cart.physics.mount.tip[0], beta = arm.physics.offsetDeg * DEG;
const Cc = [L - ctt * Math.cos(beta), ctt * Math.sin(beta)];
const toPivot = (x, y) => [Cc[0] + x * Math.cos(beta) + y * Math.sin(beta), Cc[1] - x * Math.sin(beta) + y * Math.cos(beta)];
const nodes = arm.physics.tube.nodes.map((n) => (n.ref === 'collar' ? [...toPivot(n.p[0], n.p[1]), n.p[2]] : n.p));

test('ui13 Debut: the tube is straight (all nodes on one line in plan and in side view), round and without tapering', () => {
  const [p0, , , , pe] = [nodes[0], nodes[1], nodes[2], nodes[3], nodes[nodes.length - 1]];
  assert.ok(nodes.length >= 4);
  for (const n of nodes) {
    assert.equal(n[2], 0, 'the tube axis is horizontal (z = 0)');
    // the distance of a node from the line pivot (0,0) → the last node
    const dist = Math.abs(n[0] * pe[1] - n[1] * pe[0]) / Math.hypot(pe[0], pe[1]);
    assert.ok(dist < 0.05, `node${n} lies off the line (${dist.toFixed(3)} mm)`);
  }
  for (let i = 1; i < nodes.length; i++) assert.ok(nodes[i][0] > nodes[i - 1][0], 'the nodes go forward (no curve returning)');
  assert.ok(!arm.physics.tube.taper && !arm.physics.tube.sections, 'a constant diameter');
  assert.ok(arm.physics.tube.radius > 5.0 && arm.physics.tube.radius < 5.8, 'Ø ≈ 10,8 mm');
  assert.ok(!arm.groups.collar, 'without a special add-on');
});

test('ui13 Debut: the tube axis points to the center of the headshell screws', () => {
  const pe = nodes[nodes.length - 1];
  const Q = toPivot(hs.physics.holeX, 0);
  const dist = Math.abs(Q[0] * pe[1] - Q[1] * pe[0]) / Math.hypot(pe[0], pe[1]);
  assert.ok(dist < 0.2, `the tube axis misses the screw center by${dist.toFixed(2)} mm`);
});

test('ui13 Debut: the top surface of the plate is flush with the top of the tube and the pivot/collar heights agree', () => {
  const plate = hs.groups.shell.find((p) => p.type === 'extrude');
  const top = plate.at[2] + plate.depth / 2, bottom = plate.at[2] - plate.depth / 2;
  assert.ok(Math.abs(top - arm.physics.tube.radius) < 0.05, `the top of the plate${top} ≠ the top of the tube${arm.physics.tube.radius}`);
  assert.ok(Math.abs(bottom - hs.physics.mountingFaceZ) < 0.05, 'the seating surface = the bottom of the plate');
  assert.ok(hs.physics.mountingFaceZ > 0, 'the plate is above the tube axis');
  assert.ok(Math.abs(arm.physics.collarZ - (-hs.physics.mountingFaceZ - cart.physics.mount.tip[2])) < 0.5);
  assert.equal(arm.physics.pivotHeight, arm.physics.collarZ, 'a horizontal arm');
  assert.ok(arm.physics.pivotHeight < 18, 'the pivot is lower than the original 22 mm');
  // the transition (sweep) starts with a round cross-section like the tube and ends with the plate shape
  const sw = hs.groups.shell.find((p) => p.type === 'sweep');
  assert.ok(Math.abs(sw.secs[0][0] - arm.physics.tube.radius) < 0.01 && Math.abs(sw.secs[0][1] - arm.physics.tube.radius) < 0.01);
  const last = sw.secs[sw.secs.length - 1], lp = sw.path[sw.path.length - 1];
  assert.ok(Math.abs(last[1] - plate.depth / 2) < 0.1, 'the thickness of the end of the transition = the plate thickness');
  assert.ok(Math.abs((lp[2] + last[1]) - top) < 0.05, 'the top surface of the transition flush with the plate');
  for (let i = 0; i < sw.path.length; i++) assert.ok(Math.abs(sw.path[i][2] + sw.secs[i][1] - top) < 0.05, 'the top surface of the transition is still in the plane of the top');
});

test('ui13 Debut: the “ear” for grasping protrudes ≥ 20 mm beyond the plate edge and the validator accepts the model', () => {
  const plate = hs.groups.shell.find((p) => p.type === 'extrude');
  const ys = plate.outline.map((p) => p[1]);
  assert.ok(Math.max(...ys) > 26, `the ear reaches only to y = ${Math.max(...ys).toFixed(1)} mm`);
  assert.ok(Math.max(...ys) - hs.physics.holeSpacing / 2 > 20);
  assert.deepEqual(C.validateModel(arm, { has: () => true }).issues, []);
  assert.deepEqual(C.validateModel(hs, { has: () => true }).issues, []);
});
