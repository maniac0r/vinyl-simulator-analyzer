// ui14: Pro-Ject Xpression III - a straight tube with a black “horn”, the plate flush with its top, a lower pivot, a narrow finger lift.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const model = (f) => JSON.parse(fs.readFileSync(path.join(here, '..', 'models', `${f}.json`), 'utf8'));
const arm = model('tonearm/pro-ject-xpression-iii-arm'), hs = model('headshell/pro-ject-xpression-aluminium-headshell');
const cart = model('cartridge/ortofon-2m-black');
const DEG = Math.PI / 180;

const L = arm.physics.effLength, ctt = hs.physics.holeX + cart.physics.mount.tip[0], beta = arm.physics.offsetDeg * DEG;
const Cc = [L - ctt * Math.cos(beta), ctt * Math.sin(beta)];
const toPivot = (x, y) => [Cc[0] + x * Math.cos(beta) + y * Math.sin(beta), Cc[1] - x * Math.sin(beta) + y * Math.cos(beta)];
const nodes = arm.physics.tube.nodes.map((n) => (n.ref === 'collar' ? [...toPivot(n.p[0], n.p[1]), n.p[2]] : n.p));
const shell = hs.groups.shell;
const plate = shell.find((p) => p.type === 'extrude' && p.mat === 'shellblack');
const lift = shell.find((p) => p.mat === 'liftblack' && p.type === 'extrude');
const liftTip = shell.find((p) => p.mat === 'liftblack' && p.type === 'sweep');
const sw = shell.find((p) => p.type === 'sweep');

test('ui14 Xpression: the tube is straight, round, without tapering and horizontal', () => {
  const pe = nodes[nodes.length - 1];
  assert.ok(nodes.length >= 3);
  for (const n of nodes) {
    assert.equal(n[2], 0);
    assert.ok(Math.abs(n[0] * pe[1] - n[1] * pe[0]) / Math.hypot(pe[0], pe[1]) < 0.05, `node${n} lies off the line`);
  }
  for (let i = 1; i < nodes.length; i++) assert.ok(nodes[i][0] > nodes[i - 1][0], 'the nodes go forward');
  assert.ok(!arm.physics.tube.taper && !arm.physics.tube.sections);
  assert.ok(!arm.groups.collar);
});

test('ui14 Xpression: the tube axis points to the center of the screws and the plate is flush with the top of the black horn', () => {
  const pe = nodes[nodes.length - 1], Q = toPivot(hs.physics.holeX, 0);
  assert.ok(Math.abs(Q[0] * pe[1] - Q[1] * pe[0]) / Math.hypot(pe[0], pe[1]) < 0.2);
  const top = plate.at[2] + plate.depth / 2, bottom = plate.at[2] - plate.depth / 2;
  assert.ok(Math.abs(bottom - hs.physics.mountingFaceZ) < 0.05, 'the seating surface = the bottom of the plate');
  assert.ok(Math.abs(sw.secs[0][1] - top) < 0.05, 'the horn has its top in the plane of the top of the plate');
  for (let i = 0; i < sw.path.length; i++) assert.ok(Math.abs(sw.path[i][2] + sw.secs[i][1] - top) < 0.05, 'the top surface of the transition is in one plane');
  assert.ok(arm.physics.tube.radius < sw.secs[0][0], 'the black horn is thicker than the carbon tube');
  assert.ok(Math.abs(arm.physics.collarZ - (-hs.physics.mountingFaceZ - cart.physics.mount.tip[2])) < 0.5);
  assert.equal(arm.physics.pivotHeight, arm.physics.collarZ);
  assert.ok(arm.physics.pivotHeight < 18, 'the pivot is lower than the original 22 mm');
});

test('ui14 Xpression: the finger lift is an angular strip, only slightly wider than the screw heads', () => {
  const xs = lift.outline.map((p) => p[0]), ys = lift.outline.map((p) => p[1]);
  const width = Math.max(...xs) - Math.min(...xs);
  const ringD = 2 * Math.max(...hs.groups.screws.filter((s) => s.type === 'ring').map((s) => s.r2));
  assert.ok(width >= ringD && width <= ringD + 2.5, `the finger lift width${width.toFixed(1)} mm (washer Ø${ringD})`);
  assert.ok(Math.max(...ys) < 14, 'the flat part of the finger lift ends right behind the plate');
  assert.ok(lift.depth <= 1.2, 'the finger lift is a thin strip');
  assert.equal(lift.holes.length, 2, 'holes for the screws');
  assert.deepEqual(C.validateModel(arm, { has: () => true }).issues, []);
  assert.deepEqual(C.validateModel(hs, { has: () => true }).issues, []);
});

test('ui14 Xpression: the finger lift is long (≈ 16 mm beyond the plate edge), rises slightly and the end bends down', () => {
  const ys = liftTip.path.map((p) => p[1]), zs = liftTip.path.map((p) => p[2]);
  const plateEdge = Math.max(...plate.outline.map((p) => p[1]));
  assert.ok(Math.max(...ys) - plateEdge > 14 && Math.max(...ys) - plateEdge < 19, `overhang ${(Math.max(...ys) - plateEdge).toFixed(1)} mm`);
  for (let i = 1; i < ys.length; i++) assert.ok(ys[i] > ys[i - 1], 'the path goes outward');
  const zTop = Math.max(...zs);
  assert.ok(zTop > zs[0] + 0.3 && zTop < zs[0] + 1.2, 'a slight rise');
  assert.ok(zs[zs.length - 1] < zs[0] - 1, 'the end bent down');
  assert.ok(liftTip.secs.every((q) => q[0] <= 3.6 && q[1] <= 0.6), 'the same width and thickness as the flat part');
  assert.ok(Math.abs(liftTip.path[0][1] - Math.max(...lift.outline.map((p) => p[1]))) < 0.1, 'it joins the flat part');
  assert.deepEqual(C.validateModel(hs, { has: () => true }).issues, []);
});
