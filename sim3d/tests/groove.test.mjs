import test from 'node:test';
import assert from 'node:assert/strict';
import { equilibrium, makeConfig, stateAt } from '../web/js/groovemodel.js';
import { signalById, signalStats } from '../web/js/signals.js';
import * as P from '../web/js/physics.js';

const near = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg || ''} ${a} != ${b} ±${tol}`);
const F = { vtf: 19.6, H: 0, ks: 19.6 / 70 };

test('silent groove: the forces equal VTF/√2, the stylus at zero', () => {
  const e = equilibrium(0, 0, F);
  near(e.NL, 19.6 / Math.SQRT2, 1e-9); near(e.NR, e.NL, 1e-9);
  assert.equal(e.lost, null);
});

test('a positive H loads the left (inner) wall', () => {
  const e = equilibrium(0, 0, { ...F, H: 2 });
  assert.ok(e.NL > e.NR);
  near(e.NL - e.NR, Math.SQRT2 * 2, 1e-9);
});

test('the force components give VTF vertically and H + the spring horizontally', () => {
  const e = equilibrium(10, -6, { ...F, H: 1 });
  near((e.NL + e.NR) * Math.SQRT1_2, F.vtf + F.ks * e.z, 1e-9);
  near((e.NL - e.NR) * Math.SQRT1_2, 1 + F.ks * e.y, 1e-9);
});

test('the loss of contact occurs exactly at the stated tracking ability (70 µm at 2 g, H = 0)', () => {
  // lateral: cL = d, cR = −d, y = √2·d
  const lim = 70 / Math.SQRT2;
  assert.equal(equilibrium(lim * 0.99, -lim * 0.99, F).lost, null);
  const e = equilibrium(lim * 1.05, -lim * 1.05, F);
  assert.equal(e.lost, 'R');
  assert.equal(e.NR, 0);
  assert.ok(e.gapR > 0);
});

test('a weak anti-skate (H > 0): the right channel fails first', () => {
  const f = { ...F, H: 2 };
  const d = 65 / Math.SQRT2;                     // between the limits (vtf−H)/ks = 62.9 µm and (vtf+H)/ks = 77 µm
  assert.equal(equilibrium(d, -d, f).lost, 'R');
  assert.equal(equilibrium(-d, d, f).lost, null);
});

test('the stylus in the air when the wall runs away downward', () => {
  const e = equilibrium(-80, -80, F);
  assert.equal(e.lost, 'LR');
  assert.equal(e.NL + e.NR, 0);
});

test('the Ortofon 100 µm at 2 g loses contact, 50 µm does not', () => {
  const p = P.defaultParams();
  const sol = P.solve(p);
  const run = (id) => {
    const comps = signalById(id).comps({});
    const cfg = makeConfig(comps, sol, p);
    let lost = 0;
    for (let i = 0; i < 200; i++) if (stateAt(cfg, i / (315 * 200)).lost) lost++;
    return lost / 200;
  };
  assert.equal(run('or9'), 0);
  assert.ok(run('or14') > 0.1);
});

test('the zenith δ shifts the wall contacts against each other by the width·tan δ', () => {
  const p = { ...P.defaultParams(), stylusYawErr: 2 };
  const sol = P.solve(p);
  const cfg = makeConfig([], sol, p);
  near(cfg.uTae.R - cfg.uTae.L, cfg.width * Math.tan(sol.tae * P.DEG), 1e-9);
});

test('the AP2 1 kHz peak ≈ 11.1 µm along the normal of the left wall', () => {
  const s = signalStats(signalById('ap2').comps({}));
  near(s.vPk, 7, 0.05);
});
