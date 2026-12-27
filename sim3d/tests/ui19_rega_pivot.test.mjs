// ui19: Rega RB3000 - a silver cylindrical pivot and the horn as one smooth curve.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const model = (f) => JSON.parse(fs.readFileSync(path.join(here, '..', 'models', `${f}.json`), 'utf8'));
const arm = model('tonearm/rega-rb3000'), hs = model('headshell/rega-rb3000-mount');
const SILVER = new Set(['polished', 'chrome', 'brushed']);

test('ui19 Rega: the pivot (the post, the gimbal, the sleeve, the counterweight) is silver and made of cylindrical shapes', () => {
  const parts = [...arm.groups.yoke, ...arm.groups.pivot, arm.groups.base[0], arm.groups.base[1], arm.groups.base[2], arm.groups.base[3], arm.groups.counterweight[0], arm.groups.counterweight[1]];
  for (const p of parts) assert.ok(SILVER.has(p.mat), `${p.type} has the material${p.mat}`);
  for (const p of [...arm.groups.yoke, ...arm.groups.pivot]) assert.ok(['cylinder', 'lathe', 'knurl', 'ring'].includes(p.type), `${p.type} is not a cylindrical shape`);
  const pillar = arm.groups.base[1];
  assert.equal(pillar.type, 'cylinder');
  const axle = arm.groups.yoke.find((p) => p.type === 'lathe' && p.axis === 'y');
  const rMax = Math.max(...axle.profile.map((q) => q[0])), rMid = axle.profile.find((q) => Math.abs(q[1]) < 10)[0];
  assert.ok(pillar.r > rMax && rMid < rMax, 'the vertical post is thicker than the horizontal axis, which widens toward the edges');
  assert.ok(arm.groups.yoke.some((p) => p.type === 'knurl' && p.axis === 'y'), 'a knurled ring at the end of the axis');
  const housing = arm.groups.pivot[0];
  const rs = housing.profile.filter((q) => q[1] <= 11 && q[1] >= -13).sort((a, b) => b[1] - a[1]).map((q) => q[0]);
  assert.ok(rs.at(-1) > rs[1], 'the tube sleeve widens toward the rear');
  assert.deepEqual(C.validateModel(arm, { has: () => true }).issues, []);
});

test('ui19 Rega: the horn is one smooth curve (one peak, no waviness)', () => {
  const horn = hs.groups.shell.filter((p) => p.type === 'sweep')[1];
  const z = horn.path.map((p) => p[2]), v = horn.path.map((p) => p[1]), x = horn.path.map((p) => p[0]);
  for (let i = 1; i < v.length; i++) assert.ok(v[i] > v[i - 1], 'it keeps pointing outward');
  const peak = z.indexOf(Math.max(...z));
  for (let i = 1; i <= peak; i++) assert.ok(z[i] >= z[i - 1] - 1e-9, 'it rises to the peak');
  for (let i = peak + 1; i < z.length; i++) assert.ok(z[i] <= z[i - 1] + 1e-9, 'it descends from the peak');
  // the curvature in the vertical plane always has the same sign (an arc without an “S”) - after the first few points at the plate
  const d2 = [];
  for (let i = 2; i < z.length; i++) d2.push((z[i] - 2 * z[i - 1] + z[i - 2]) / ((v[i] - v[i - 1]) * (v[i - 1] - v[i - 2])));
  assert.ok(d2.slice(3).every((q) => q < 0), 'the arc is concave downward');
  // plan: a single slight bulge
  const dx = x.map((q, i) => (i ? q - x[i - 1] : 0)).slice(1);
  let flips = 0; for (let i = 1; i < dx.length; i++) if (Math.sign(dx[i]) !== Math.sign(dx[i - 1]) && Math.abs(dx[i]) > 1e-6 && Math.abs(dx[i - 1]) > 1e-6) flips++;
  assert.ok(flips <= 1, `the plan bends${flips}×`);
  const secW = horn.secs.map((s) => s[0]);
  for (let i = 1; i < secW.length; i++) assert.ok(secW[i] <= secW[i - 1] + 1e-9, 'it tapers smoothly');
});
