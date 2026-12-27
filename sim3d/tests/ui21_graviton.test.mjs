// ui21: Wilson Benesch Graviton Ti - without a headshell: the end of the arm is a two-tined carbon fork that embraces the cartridge,
// a titanium FIN stands between the tines; on the pivot there is a titanium chalice (the “wing”) with honeycomb windows, fins, a screw and a rear wing.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const model = (f) => JSON.parse(fs.readFileSync(path.join(here, '..', 'models', `${f}.json`), 'utf8'));
const arm = model('tonearm/wilson-benesch-graviton-ti'), hs = model('headshell/wilson-benesch-graviton-headshell');
const cart = model('cartridge/wilson-benesch-tessellate-ti-s');
const shell = hs.groups.shell;
const plate = shell.find((p) => p.type === 'extrude' && p.plane === 'xy');

const inPoly = (x, y, poly) => {
  let c = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
};

test('ui21 Graviton: the arm end is a two-tined fork - the tines on both sides, a cut-out between them, a joint at the rear', () => {
  const ol = plate.outline;
  assert.ok(inPoly(0.5, 0, ol), 'the rear joint of the fork (x ≈ 0) is solid');
  for (const s of [-1, 1]) {
    assert.ok(inPoly(14, s * 6.35, ol), `tine on side ${s} (a screw at a spacing of 12.7 mm)`);
    assert.ok(inPoly(24, s * 6.5, ol), `tine on side ${s} reaches forward`);
  }
  assert.ok(!inPoly(14, 0, ol) && !inPoly(22, 0, ol) && !inPoly(25.5, 0, ol), 'there is a cut-out between the tines (the cartridge is visible from above)');
  // the cut-out is narrower than the tine spacing and is not sharp (the bottom is rounded)
  const notch = ol.filter((p) => Math.abs(p[1]) < 3.4 && p[0] > 3 && p[0] < 8);
  assert.ok(notch.length >= 8, 'the bottom of the cut-out is rounded (more points)');
  // the tines are symmetric
  const ys = ol.map((p) => p[1]);
  assert.ok(Math.abs(Math.max(...ys) + Math.min(...ys)) < 0.05, 'the outline is symmetric about the arm axis');
  // the screw holes lie in the tines (not in the cut-out) and leave ≥ 1 mm of material to the inner edge
  for (const h of plate.holes) {
    const [x, y, len, w] = h.slot;
    assert.ok(Math.abs(y) - w / 2 >= 3.3 + 1.0, `hole${y} is ≥ 1 mm from the inner edge of the tine`);
    assert.ok(x + len / 2 < 26 && x - len / 2 > 2, 'the hole is in the tine');
  }
  assert.ok(plate.depth >= 3 && plate.depth <= 4.5, 'the fork is as thick as the end of the carbon tube');
  assert.equal(plate.at[2] - plate.depth / 2, hs.physics.mountingFaceZ, 'the bottom surface of the fork = the cartridge mounting surface');
});

test('ui21 Graviton: the FIN with a honeycomb stands between the tines (it stands on the cartridge, narrower than the cut-out, taller than the fork)', () => {
  const fin = shell.find((p) => p.name === 'fin');
  assert.ok(fin && fin.plane === 'xz');
  const zs = fin.outline.map((p) => p[1]);
  assert.equal(Math.min(...zs), hs.physics.mountingFaceZ, 'the FIN foot sits on the top surface of the cartridge');
  assert.ok(Math.max(...zs) > plate.at[2] + plate.depth / 2 + 6, 'the FIN sticks out ≥ 6 mm above the fork');
  assert.ok(fin.depth < 6.4, 'the FIN is narrower than the cut-out between the tines (2 × 3.3 mm)');
  assert.ok(fin.holes.length >= 12, 'honeycomb holes');
  assert.ok(fin.holes.filter((h) => h.poly && h.poly.length === 6).length >= 10, 'hexagons');
  const bolts = shell.filter((p) => p.type === 'cylinder' && p.axis === 'y');
  assert.ok(bolts.some((b) => b.at[1] > 0) && bolts.some((b) => b.at[1] < 0), 'the FIN screws on both sides');
});

test('ui21 Graviton: the headshell is part of the arm (not a separate part) - the sweep joins the tube, nothing is glued to the axis', () => {
  assert.equal(hs.physics.integrated, true);
  assert.ok(!arm.groups.collar, 'the arm has no collar');
  const sw = shell.find((p) => p.type === 'sweep');
  assert.equal(sw.path.length, sw.secs.length);
  const last = arm.physics.tube.nodes.at(-1);
  assert.equal(last.ref, 'collar');
  assert.ok(Math.hypot(sw.path[0][0] - last.p[0], sw.path[0][1] - last.p[1]) <= 2.1);
  assert.ok(Math.abs(sw.path.at(-1)[2] - plate.at[2]) < 0.06 && Math.abs(sw.secs.at(-1)[1] - plate.depth / 2) < 0.06);
  assert.equal(sw.secs[0][0], arm.physics.tube.taper[1], 'the transition starts with the tube cross-section');
  assert.equal(hs.physics.mountingFaceZ, -7.0, 'the cartridge position did not change');
});

test('ui21 Graviton: the cartridge sits under the fork - the screws on the tines, the top of the cartridge touches the bottom of the tines', () => {
  assert.ok(cart.physics.mount.holeSpacing === 12.7);
  for (const s of hs.groups.screws) {
    assert.ok(Math.abs(Math.abs(s.at[1]) - 6.35) < 1e-6 && s.at[0] === 14, 'a screw in the tine');
    assert.ok(s.at[2] > plate.at[2] && s.at[2] < plate.at[2] + plate.depth, 'the screw head lies on the top surface of the tine');
  }
  assert.ok(hs.groups.wires.length >= 4 && hs.physics.wiresFollowPins === true);
});

test('ui21 Graviton: the chalice (the “wing”) - a thin titanium shell around the tube with honeycomb windows on both sides', () => {
  const piv = arm.groups.pivot;
  const spoon = piv.find((p) => p.type === 'mesh' && p.name === 'spoon');
  assert.ok(spoon, 'the chalice is in the pivot group');
  assert.ok(spoon.v.length <= C.MAX.meshVerts && spoon.f.length <= C.MAX.meshFaces);
  assert.ok(spoon.f.every((t) => t.every((i) => i < spoon.v.length)));
  const xs = spoon.v.map((v) => v[0]);
  assert.ok(Math.min(...xs) < 20 && Math.max(...xs) > 140, 'from the pivot up to ≈ 150 mm');
  const ys = spoon.v.map((v) => v[1]);
  assert.ok(Math.max(...ys) - Math.min(...ys) > 30, 'the widest part ≈ 32 mm');
  // windows: a perforated sheet on both the right and the left side, the same x position, the same holes
  const hc = piv.filter((p) => p.name === 'honeycomb');
  assert.equal(hc.length, 2);
  assert.ok(hc.some((p) => p.at[1] > 0) && hc.some((p) => p.at[1] < 0));
  for (const w of hc) assert.ok(w.holes.length >= 30 && w.holes.every((h) => h.poly && h.poly.length === 6));
  // the tube at the chalice has a larger diameter (≈ 17 mm) and tapers toward the headshell (7.6 mm); there is a gap between the shell and the tube
  const T = arm.physics.tube;
  assert.ok(T.taper[0] >= 8 && Math.abs(T.taper[1] - 3.8) < 1e-9);
  const n0 = T.nodes[0];
  assert.ok(n0.ref === 'pivot' && n0.p[0] >= 20, 'the tube starts only in the chalice');
  const pv = T.nodes.filter((n) => n.ref === 'pivot');
  const yc = (x) => { for (let i = 1; i < pv.length; i++) if (x <= pv[i].p[0]) return pv[i - 1].p[1] + ((pv[i].p[1] - pv[i - 1].p[1]) * (x - pv[i - 1].p[0])) / (pv[i].p[0] - pv[i - 1].p[0]); return pv.at(-1).p[1]; };
  const R = (x) => T.taper[0] - ((T.taper[0] - T.taper[1]) * (Math.max(x, n0.p[0]) - n0.p[0])) / 231;
  let worst = 1e9;
  for (const [x, y, z] of spoon.v) if (x > n0.p[0] + 3 && x < 150) worst = Math.min(worst, Math.hypot(y - yc(x), z) - R(x));
  assert.ok(worst > 0.3, `the shell does not touch the tube (the smallest gap${worst.toFixed(2)} mm)`);
});

test('ui21 Graviton: the fins on the pivot - a honeycomb fin, a point, a knurled screw and a rear wing (xz profiles)', () => {
  const piv = arm.groups.pivot;
  const fin = piv.find((p) => p.name === 'finTop');
  assert.ok(fin && fin.plane === 'xz' && fin.depth < 3 && fin.holes.length >= 20);
  assert.ok(Math.max(...fin.outline.map((p) => p[1])) > 12, 'the fin protrudes above the sleeve');
  assert.ok(piv.some((p) => p.type === 'knurl'), 'a knurled screw head');
  assert.ok(piv.some((p) => p.type === 'cylinder' && p.r2 < p.r && p.at[0] > 15), 'a conical point in front of the fin');
  const wing = piv.find((p) => p.name === 'wing');
  assert.ok(wing && wing.plane === 'xz' && Math.max(...wing.outline.map((p) => p[0])) < -15, 'the rear wing is behind the pivot');
});

test('ui21 Graviton: the models pass the validator without errors and warnings and the files are compact', () => {
  for (const [m, f] of [[arm, 'tonearm/wilson-benesch-graviton-ti'], [hs, 'headshell/wilson-benesch-graviton-headshell']]) {
    const r = C.validateModel(JSON.parse(JSON.stringify(m)), { has: () => true });
    assert.deepEqual(r.issues, [], `${f}: ${JSON.stringify(r.issues)}`);
    assert.ok(fs.statSync(path.join(here, '..', 'models', `${f}.json`)).size < C.MAX.bytes / 3, 'file ≪ the limit');
  }
});
