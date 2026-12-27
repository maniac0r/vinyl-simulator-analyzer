// ui15: the wires of the Pro-Ject Debut Evo 2 / Xpression III converge into a grommet recessed into the headshell body (they no longer hang in the air).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const model = (f) => JSON.parse(fs.readFileSync(path.join(here, '..', 'models', `${f}.json`), 'utf8'));
const HS = ['headshell/pro-ject-debut-integrated-headshell', 'headshell/pro-ject-xpression-aluminium-headshell'];

const distToSegment = (p, a, b) => {
  const ab = b.map((v, i) => v - a[i]), ap = p.map((v, i) => v - a[i]);
  const t = Math.max(0, Math.min(1, ap.reduce((s, v, i) => s + v * ab[i], 0) / ab.reduce((s, v) => s + v * v, 0)));
  return Math.hypot(...p.map((v, i) => v - (a[i] + t * ab[i])));
};

for (const f of HS) {
  const hs = model(f);
  const wires = hs.groups.wires;
  const sleeve = wires.find((p) => p.type === 'tube' && p.mat === 'rubber');
  const leads = wires.filter((p) => p.type === 'tube' && p.mat !== 'rubber');
  const sw = hs.groups.shell.find((p) => p.type === 'sweep');

  test(`ui15 ${f}: four wires and one grommet`, () => {
    assert.ok(sleeve && sleeve.caps && sleeve.r >= 1.5, 'the grommet (the bundle) exists');
    assert.equal(leads.length, 4);
    assert.deepEqual(C.validateModel(hs, { has: () => true }).issues, []);
  });

  test(`ui15 ${f}: every wire ends inside the grommet and the grommet is recessed into the body`, () => {
    const [ein, eout] = sleeve.points;
    for (const w of leads) {
      const end = w.points[w.points.length - 1];
      assert.ok(distToSegment(end, ein, eout) < sleeve.r, `the wire end${w.mat} is outside the grommet`);
      assert.ok(w.points.length >= 5);
    }
    // the inner end of the grommet lies inside the cross-section of the transition (the tube/horn) - above its bottom surface and below the top
    let best = 0;
    sw.path.forEach((p, i) => { if (Math.hypot(p[0] - ein[0], p[1] - ein[1]) < Math.hypot(sw.path[best][0] - ein[0], sw.path[best][1] - ein[1])) best = i; });
    const [a, b] = sw.secs[best], c = sw.path[best];
    assert.ok(Math.hypot(ein[0] - c[0], ein[1] - c[1]) < a, 'the grommet is recessed into the body laterally');
    assert.ok(ein[2] > c[2] - b && ein[2] < c[2] + b, 'the grommet is recessed into the body vertically');
    // the outer end is below the body
    assert.ok(eout[2] < c[2] - b + 0.5, 'the grommet protrudes downward');
  });

  test(`ui15 ${f}: the wires start at the cartridge connectors (the clip axis in the x direction)`, () => {
    for (const w of leads) {
      const [p0, p1] = w.points;
      assert.ok(Math.abs(p0[1] - p1[1]) < 0.01 && Math.abs(p0[2] - p1[2]) < 0.01 && p1[0] < p0[0], 'first straight back');
    }
  });
}
