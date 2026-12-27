// ui20: Technics SL-1200G - a headshell with an arc on both sides and a bayonet at half height, a lower arm axis, a tubular pivot sleeve,
// a fixed outer C-frame (frame) and an inner gimbal (yoke) that rotates with the arm.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const model = (f) => JSON.parse(fs.readFileSync(path.join(here, '..', 'models', `${f}.json`), 'utf8'));
const arm = model('tonearm/technics-sl-1200g-arm'), hs = model('headshell/technics-sl-1200g-headshell');
const cart = model('cartridge/denon-dl-110');
const sceneSrc = fs.readFileSync(path.join(here, '..', 'web', 'js', 'scene.js'), 'utf8');
const shell = hs.groups.shell;
const walls = shell.filter((p) => p.type === 'extrude' && p.plane === 'xz');
const top = (() => { const pl = shell.find((p) => p.type === 'extrude' && p.plane === 'xy'); return pl.at[2] + pl.depth / 2; })();

test('ui20 Technics headshell: the side plates with an arc are on both sides (±y) and grow toward the rear wall', () => {
  assert.equal(walls.length, 2, 'two side plates');
  const ys = walls.map((w) => w.at[1]).sort((a, b) => a - b);
  assert.ok(ys[0] < -4 && ys[1] > 4, `side plates on the left and the right (${ys})`);
  for (const w of walls) {
    // the bottom edge (the points below the top surface): the depth from the front wall to the rear one grows and at the rear wall it is ≈ the wall height
    const low = w.outline.filter((p) => p[1] < top - 3.5);
    assert.ok(low.length >= 10, 'the arc is sampled');
    const byX = [...low].sort((a, b) => a[0] - b[0]);
    for (let i = 1; i < byX.length; i++) assert.ok(byX[i][1] >= byX[i - 1][1] - 1e-6, 'the arc rises smoothly toward the front (the depth decreases)');
    assert.ok(byX[0][1] < 0, 'at the rear wall it reaches below the bayonet axis (z < 0)');
  }
});

test('ui20 Technics headshell: the bayonet axis is at half the height of the rear wall and the flange above the cartridge', () => {
  const end = shell.find((p) => p.type === 'extrude' && p.plane === 'yz');
  const zs = end.outline.map((p) => p[1]);
  const mid = (Math.max(...zs) + Math.min(...zs)) / 2;
  assert.ok(Math.abs(mid) < 0.6, `the bayonet axis (z = 0) is at half the height of the rear wall (the center${mid.toFixed(2)})`);
  assert.ok(top > 5 && top < 7.5, 'the top plane ≈ 6 mm above the axis');
  assert.ok(hs.physics.mountingFaceZ > 2 && hs.physics.mountingFaceZ < top, 'the cartridge hangs below the flange');
  const hole = end.holes.find((h) => h.circle);
  const collar = arm.groups.collar;
  for (const c of collar) assert.ok(Math.abs(c.at[1] - hole.circle[0]) < 1e-6, 'the arm collar is coaxial with the bayonet opening');
  assert.ok(Math.abs(arm.physics.tube.nodes.at(-1).p[1] - hole.circle[0]) < 1e-6, 'the tube ends at the bayonet axis');
});

test('ui20 Technics headshell: the finger lift has an overhang at the end (the tip bent downward)', () => {
  const lift = shell.find((p) => p.type === 'sweep');
  const zs = lift.path.map((p) => p[2]);
  const zmax = Math.max(...zs), zend = zs[zs.length - 1];
  assert.ok(zmax - zend >= 2.5, `the tip drops by ≥ 2.5 mm below the highest point (${(zmax - zend).toFixed(2)})`);
  assert.ok(lift.path[lift.path.length - 1][1] > 25, 'the lift protrudes ≥ 25 mm from the axis');
  assert.ok(zmax <= top + 0.2, 'the lift does not protrude above the top plane');
});

test('ui20 Technics: the arm axis is lower, pivotHeight = collarZ and it sits at the cartridge height', () => {
  assert.equal(arm.physics.pivotHeight, arm.physics.collarZ);
  assert.ok(Math.abs(arm.physics.collarZ - (-hs.physics.mountingFaceZ - cart.physics.mount.tip[2])) < 0.2);
  assert.ok(arm.physics.pivotHeight < 17 && arm.physics.pivotHeight > 11, `pivot ${arm.physics.pivotHeight}`);
  // the tower: the knurled height disc is shorter, the superstructure does not exceed the bottom of the C-frame
  const pil = arm.groups.pillar;
  const topZ = Math.max(...pil.map((p) => p.at[2] + (p.h || 0) / 2));
  const base = arm.groups.frame.find((p) => p.type === 'cylinder' && p.r === 17);
  const frameBottom = arm.physics.pivotHeight + base.at[2] - base.h / 2;
  assert.ok(Math.abs(topZ - frameBottom) < 0.3, `the tower ends below the frame (${topZ} vs ${frameBottom})`);
  // the lift piston: the pad is under the tube with the gap `gap`
  const plate = arm.groups.lift.find((p) => p.name === 'cueBar' && p.type === 'extrude');
  const bottomOfTube = arm.physics.pivotHeight - arm.physics.tube.radius;
  const gap = bottomOfTube - (plate.at[2] + plate.depth / 2);
  assert.ok(Math.abs(gap - arm.physics.liftPiston.gap) < 0.6, `the gap under the tube${gap.toFixed(2)}`);
});

test('ui20 Technics: the tube comes out of the sleeve in its axis (straight), then bends into an S and ends at the bayonet axis', () => {
  const nodes = arm.physics.tube.nodes;
  const piv = nodes.filter((n) => n.ref === 'pivot');
  assert.equal(piv[0].p[1], 0); assert.equal(piv[1].p[1], 0);
  assert.ok(piv[1].p[0] >= 30, 'a straight section of at least 30 mm from the pivot axis');
  for (const n of nodes) assert.equal(n.p[2], 0, 'the tube axis is horizontal');
  assert.ok(arm.physics.tube.taper && arm.physics.tube.taper[0] > arm.physics.tube.taper[1], 'the tube tapers toward the headshell');
  const housing = arm.groups.pivot.filter((p) => p.type === 'lathe');
  assert.ok(housing.length >= 2, 'the sleeve and the nose are turned (cylindrical) bodies');
  for (const p of housing) assert.ok(p.at.every((v) => v === 0), 'the sleeve is coaxial with the tube (the x axis, y = 0, z = 0)');
  for (const p of arm.groups.pivot) if (p.at && p.type !== 'lathe') assert.equal(p.at[1], 0, `${p.type}: coaxial with the tube`);
  const knurl = arm.groups.collar.find((p) => p.type === 'knurl');
  assert.ok(knurl.r / arm.physics.tube.radius < 1.4, 'the bayonet collar is not overexposed');
});

test('ui20 Technics: the outer C-frame (frame) is fixed, the inner frame (yoke) rotates with the arm', () => {
  assert.ok(arm.groups.frame.length >= 8, 'the C-frame has a post, an upper bar, screws and washers');
  assert.ok(arm.groups.yoke.length >= 3, 'the inner frame: a window, pins, a medallion');
  const ring = arm.groups.yoke.find((p) => p.type === 'extrude' && p.plane === 'yz');
  const column = arm.groups.frame.find((p) => p.type === 'extrude' && p.plane === 'xy' && p.depth > 30);
  assert.ok(ring && column, 'the inner frame is in the yoke, the post of the C-frame in the frame');
  // when the arm is rotated by ±12° relative to the frame, the radius of the window corner must not touch the post
  const colInner = Math.min(...column.outline.map((p) => p[1]));
  const rot = 12 * Math.PI / 180;
  const maxY = Math.max(...ring.outline.map((p) => p[0])) * Math.cos(rot) + ring.depth / 2 * Math.sin(rot);
  assert.ok(maxY < colInner - 0.3, `the gap between the frame and the post at the rotation (${(colInner - maxY).toFixed(2)} mm)`);
  assert.equal(typeof arm.physics.frameYawDeg, 'number');
  assert.ok(arm.physics.frameYawDeg > 15 && arm.physics.frameYawDeg < 40, 'the reference angle is within the range of the arm angles during playing');
  assert.ok(C.GROUPS.tonearm.includes('frame'), 'the frame group is in the list of allowed groups');
  assert.ok(/this\.frame\.rotation\.set\(0, 0, \(\(p\.pivotAz/.test(sceneSrc), 'the orientation of the C-frame does not depend on the arm yaw');
  assert.ok(/this\.yoke\.rotation\.set\(0, 0, yaw\)/.test(sceneSrc), 'the inner frame follows the arm yaw');
});

test('ui20 Technics: the validator accepts both models without warnings and the screws/wires sit below the top surface', () => {
  for (const m of [arm, hs]) { const r = C.validateModel(m); assert.equal(r.errors, 0); assert.equal(r.warnings, 0); }
  for (const p of hs.groups.screws) assert.ok(p.at[2] >= top, 'the screws sit on the top surface');
  const clips = hs.groups.wires.filter((p) => p.type === 'cylinder' && p.axis === 'x' && p.mat !== 'gold');
  assert.equal(clips.length, 4);
  for (const c of clips) assert.ok(c.at[2] < hs.physics.mountingFaceZ, 'the clips are below the flange');
  assert.equal(hs.physics.wiresFollowPins, true);
});
