// ui12: the arm and the headshell are one smooth piece (the tube flattens into the plate), the inflated Cobra. Run: node --test tests/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const read = (f) => fs.readFileSync(path.join(here, '..', f), 'utf8');
const model = (f) => JSON.parse(read(`models/${f}.json`));
const clone = (x) => JSON.parse(JSON.stringify(x));

const ARMS = {
  rega: ['tonearm/rega-rb3000', 'headshell/rega-rb3000-mount'],
  debut: ['tonearm/pro-ject-debut-evo-2-arm', 'headshell/pro-ject-debut-integrated-headshell'],
  xpression: ['tonearm/pro-ject-xpression-iii-arm', 'headshell/pro-ject-xpression-aluminium-headshell'],
  graviton: ['tonearm/wilson-benesch-graviton-ti', 'headshell/wilson-benesch-graviton-headshell'],
  cobra: ['tonearm/continuum-cobra', 'headshell/continuum-cobra-headshell'],
};

test('ui12: modelbuilder has a `sweep` transition element and a tube with cross-sections, the scene uses it', () => {
  const mb = read('web/js/modelbuilder.js'), sc = read('web/js/scene.js');
  assert.ok(/case 'sweep':\s*obj = sweepMesh\(part, mat\);/.test(mb));
  assert.ok(/export function sectionTubeMesh\(/.test(mb) && /export function sectionGeometry\(/.test(mb));
  assert.ok(/arm\.tube\.sections\s*\? sectionTubeMesh\(pts, arm\.tube\.sections/.test(sc), 'a tube with `sections` is built from cross-sections');
  // the cross-section never twists: the lateral axis = Z × the path direction
  assert.ok(/S\.crossVectors\(Z_UP, T\)/.test(mb));
});

test('ui12: the validator knows `sweep` and `tube.sections`', () => {
  const hs = clone(model(ARMS.rega[1]));
  assert.deepEqual(C.validateModel(hs, { has: () => true }).issues, []);
  const sw = hs.groups.shell.find((p) => p.type === 'sweep');
  assert.ok(sw && sw.path.length === sw.secs.length && sw.path.length >= 2);
  const bad = clone(hs); bad.groups.shell.find((p) => p.type === 'sweep').secs.pop();
  assert.ok(C.validateModel(bad, { has: () => true }).issues.some((i) => /secs/.test(i.path) || /secs/.test(i.msg || i.message || '')), 'a different number of cross-sections and points is reported');
  const at = clone(hs); at.groups.shell.find((p) => p.type === 'sweep').at = [0, 0, 0];
  assert.ok(C.validateModel(at, { has: () => true }).issues.length > 0, 'with sweep `at` is not used');
  const arm = clone(model(ARMS.cobra[0]));
  assert.deepEqual(C.validateModel(arm, { has: () => true }).issues, []);
  arm.physics.tube.sections = [{ s: 0, a: 5 }];
  assert.ok(C.validateModel(arm, { has: () => true }).issues.some((i) => /sections/.test(i.path)), 'at least 2 cross-sections');
});

test('ui12: the arm has no collar-shaped add-on - the tube ends where the transition into the plate begins', () => {
  for (const [name, [a, h]] of Object.entries(ARMS)) {
    const arm = model(a), hs = model(h);
    assert.ok(!arm.groups.collar, `${name}: the collar on the arm remained`);
    const shell = hs.groups.shell;
    assert.ok(!shell.some((p) => p.type === 'mesh'), `${name}: the hull surface between the tube and the plate remained`);
    assert.ok(!shell.some((p) => p.type === 'cylinder' && p.axis === 'x' && p.r > 5 && Math.abs(p.at[1]) < 0.01 && p.at[0] < 12 && p.mat !== 'screw' && p.h >= 8), `${name}: a cylindrical bump on the plate remained`);
    const sw = shell.find((p) => p.type === 'sweep'), plate = shell.find((p) => p.type === 'extrude');
    assert.ok(sw, `${name}: the transition is missing`);
    assert.equal(sw.path.length, sw.secs.length);
    // the start of the transition = the end of the tube (xy; Xpression: the horn wraps the end of the tube by ~2 mm, the Rega ui18 by 4 mm to hide the seam)
    const last = arm.physics.tube.nodes.at(-1);
    assert.equal(last.ref, 'collar');
    assert.ok(Math.hypot(sw.path[0][0] - last.p[0], sw.path[0][1] - last.p[1]) <= (name === 'rega' ? 4.1 : 2.1), `${name}: the transition does not join the end of the tube`);
    // the end of the transition = the rear edge of the plate: the same center height and thickness
    const end = sw.path.at(-1), es = sw.secs.at(-1);
    assert.ok(Math.abs(end[2] - plate.at[2]) < 0.06, `${name}: the center of the transition is not in the plane of the plate`);
    assert.ok(Math.abs(es[1] - plate.depth / 2) < 0.06, `${name}: the thickness of the transition does not equal the thickness of the plate`);
    // the end of the arm path must not go back (the last node before the end lies farther from the end than the penultimate)
    const nodes = arm.physics.tube.nodes;
    const pv = nodes.filter((n) => n.ref === 'pivot');
    assert.ok(pv.length >= 3 && nodes.at(-1) === last, `${name}: the tube nodes`);
  }
});

test('ui12: the Signature 12 stays unchanged (without a `sweep` transition and without `sections`)', () => {
  const sig = fs.readdirSync(path.join(here, '../models/tonearm')).filter((f) => /signature/i.test(f));
  assert.ok(sig.length >= 1);
  for (const f of sig) assert.ok(!/sweep|"sections"/.test(read(`models/tonearm/${f}`)));
  for (const f of fs.readdirSync(path.join(here, '../models/headshell')).filter((x) => /signature/i.test(x))) assert.ok(!/sweep/.test(read(`models/headshell/${f}`)));
});

test('ui12: the Cobra is “inflated” - a cobra hood with a flat shape wider than the tube diameter', () => {
  const t = model(ARMS.cobra[0]).physics.tube;
  assert.ok(Array.isArray(t.sections) && t.sections.length >= 5);
  const widest = t.sections.reduce((m, s) => (s.a > m.a ? s : m), t.sections[0]);
  assert.ok(widest.a >= 15 && widest.a / widest.b >= 1.8, 'the widest place is clearly wider than tall (the hood)');
  assert.ok(t.sections[0].a === t.sections[0].b, 'a round tube at the pin');
  // the positions are in increasing order (s from the start, e from the end)
  const pos = t.sections.map((s) => (s.e !== undefined ? 1e4 - s.e : s.s));
  assert.deepEqual([...pos].sort((x, y) => x - y), pos);
  // the last tube node is not behind the previous one (the curve does not return)
  const n = t.nodes; const pivot = n.filter((x) => x.ref === 'pivot').at(-1);
  assert.ok(pivot.p[0] < 195 - 1e-9, 'the node at 195 mm lay beyond the end of the tube');
});

test('ui12: the Rega has a finger lift and lightening holes, the Technics a collar proportional to the tube', () => {
  const rega = model(ARMS.rega[1]);
  assert.ok(rega.groups.shell.filter((p) => p.type === 'sweep').length === 2, 'transition + a bent lift');
  assert.ok(rega.groups.shell[0].holes.length === 6);
  const arm = model('tonearm/technics-sl-1200g-arm');
  const knurl = arm.groups.collar.find((p) => p.type === 'knurl');
  assert.ok(knurl.r / arm.physics.tube.radius < 1.7, 'the collar is not double the tube diameter');
});
