// Stylus drop, the lift and the arm advance toward the spindle.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../web/js/physics.js';
import { Playback, dynamicsOf, travelSpeed, instantForces, warpForce, R_LEAD } from '../web/js/playback.js';

const close = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg || ''} ${a} ≠ ${b} (±${tol})`);
const base = (extra = {}) => ({ ...P.defaultParams(), ...extra });
const OMEGA = (33.333 / 60) * 2 * Math.PI;

// runs the simulation in steps like the render loop; returns a record of the outputs
function run(pb, p, seconds, { accel = 1, dt = 1 / 60, omega = OMEGA, phi0 = 0 } = {}) {
  const log = [];
  let phi = phi0;
  for (let t = 0; t < seconds; t += dt) {
    phi -= omega * dt;
    log.push(pb.step(dt, { p, phi, theta: 0, omega, accel, dropSlow: 1 }));
  }
  return log;
}

test('the arm-cartridge resonance corresponds to the mass and the compliance', () => {
  const p = base();
  const d = dynamicsOf(p);
  close(d.f0, P.resonanceHz(P.totalMass(p), p.compliance), 0.05, 'f0');
  close(d.delta0, 0.2, 0.15, 'static compression of the cantilever');
});

test('after the drop the force settles at the set tracking force and the stylus is in the groove', () => {
  const p = base();
  const pb = new Playback();
  pb.start(R_LEAD, p);
  assert.equal(pb.mode, 'lowering');
  const log = run(pb, p, 7);
  const last = log.at(-1);
  assert.equal(last.mode, 'playing');
  assert.ok(last.contact);
  close(last.fv, last.vtf, 0.05 * last.vtf, 'the settled vertical force');
  close(last.z, 0, 0.01, 'body height');
  const first = log.find((s) => s.contact);
  assert.ok(first, 'contact occurred');
  assert.ok(last.touchSpeed > 0.2 && last.touchSpeed <= p.cueSpeed * 2.5, 'contact velocity' + last.touchSpeed);
  assert.ok(Math.max(...log.map((s) => s.fv)) > last.vtf, 'drop overshoot');
});

test('the stylus does not stick in the air before contact and the lift raises it back', () => {
  const p = base();
  const pb = new Playback();
  pb.start(R_LEAD, p);
  const before = run(pb, p, 0.5);
  assert.ok(before.every((s) => !s.contact && s.fv === 0), 'still in the air');
  run(pb, p, 6);
  pb.lift();
  const log = run(pb, p, 4);
  assert.equal(log.at(-1).mode, 'raised');
  close(log.at(-1).z, p.cueHeight, 0.05, 'raised');
  assert.ok(!log.at(-1).contact);
  pb.lower();
  assert.equal(run(pb, p, 7).at(-1).mode, 'playing');
});

test('decay at the natural frequency (sideways after the contact with the wall)', () => {
  const p = base({ ndOffsetUm: 60, ndZeta: 0.05 });
  const pb = new Playback();
  pb.start(R_LEAD, p);
  const log = run(pb, p, 5, { dt: 1 / 500, omega: 0 });
  const i0 = log.findIndex((s) => s.contact && s.mode === 'playing');
  const u = log.slice(i0, i0 + 500).map((s) => s.u);                 // 1 s after contact
  const up = [];
  for (let i = 1; i < u.length; i++) if (u[i - 1] < 0 && u[i] >= 0) up.push(i / 500);
  assert.ok(up.length >= 4, 'oscillates');
  const f = (up.length - 1) / (up.at(-1) - up[0]);
  close(f, dynamicsOf(p).f0, 0.6, 'frequency');
});

test('a fast lift causes a larger impact than a slow one', () => {
  const peak = (cueSpeed) => { const p = base({ cueSpeed }); const pb = new Playback(); pb.start(R_LEAD, p); return Math.max(...run(pb, p, 12, { dt: 1 / 200 }).map((s) => s.fv)); };
  assert.ok(peak(20) > peak(1.5) + 1, `${peak(20)} vs ${peak(1.5)}`);
});

test('the advance toward the spindle = the groove pitch × the speed; 45 rpm is faster; at the end the arm raises', () => {
  const p = base();
  close(travelSpeed(p), 0.1 * (33.333 / 60), 1e-6, 'mm/s');
  close(travelSpeed({ ...p, rpm: 45 }) / travelSpeed(p), 45 / 33.333, 1e-6);
  const pb = new Playback();
  pb.start(R_LEAD, p);
  run(pb, p, 6);
  const r0 = pb.r;
  run(pb, p, 10, { accel: 20 });
  close(r0 - pb.r, travelSpeed(p) * 20 * 10, 0.05, 'path');
  const log = run(pb, p, 120, { accel: 60, dt: 1 / 20 });
  const last = log.at(-1);
  assert.ok(last.ended);
  close(last.r, P.R_IN, 1e-6, 'the final radius');
  assert.equal(last.mode, 'raised');
});

test('eccentricity excites a lateral force at the rotation frequency', () => {
  const amp = (ecc) => {
    const p = base({ ecc, ndOffsetUm: 0 });
    const pb = new Playback();
    pb.start(R_LEAD, p);
    const log = run(pb, p, 12);                       // one run so that the rotation phase stays continuous
    return Math.max(...log.slice(-240).map((s) => Math.abs(s.hDyn)));
  };
  assert.ok(amp(0) < 0.05, 'no eccentricity: quiet');
  // the inertial force M·e·ω²
  const p = base();
  const expect = P.totalMass(p) * 1e-3 * 0.3e-3 * OMEGA ** 2 * 1000;
  close(amp(0.3), expect, 0.35 * expect, 'mN');
});

test('instantaneous forces: without contact zero, in contact the sum of the walls holds the vertical balance', () => {
  const st = { NL: 15, NR: 14 };
  const p = base();
  assert.equal(instantForces(st, { contact: false }, p).Fv, 0);
  const f = instantForces(st, { contact: true, fv: 19.9, vtf: 19.9, hDyn: 0 }, p);
  close(f.NL, 15, 1e-9); close(f.NR, 14, 1e-9); close(f.friction, p.mu * 29, 1e-9);
  const g = instantForces(st, { contact: true, fv: 19.9, vtf: 19.9, hDyn: 40 }, p);
  assert.equal(g.lost, 'R');
  assert.equal(g.NR, 0);
});

// a run with a warped and an eccentric record; surf is the record height under the stylus
function runBumpy(pb, p, seconds, phi, dt = 1 / 60) {
  const surf = (a) => (p.warp || 0) * Math.sin(p.warpCount * a);
  const log = [];
  for (let t = 0; t < seconds; t += dt) {
    phi.v -= OMEGA * dt;
    log.push({ ...pb.step(dt, { p, phi: phi.v, theta: 0, omega: OMEGA, accel: 1, dropSlow: 1, surf }), phi: phi.v });
  }
  return log;
}

test('a raised arm does not follow the record warp or eccentricity', () => {
  const p = base({ warp: 0.8, warpCount: 2, ecc: 0.2 });
  const pb = new Playback();
  const phi = { v: 0 };
  runBumpy(pb, p, 3, phi);                       // static → it plays after being dropped
  pb.start(R_LEAD, p);
  runBumpy(pb, p, 8, phi);
  assert.equal(pb.mode, 'playing');
  pb.lift();
  runBumpy(pb, p, 4, phi);
  assert.equal(pb.mode, 'raised');
  const log = runBumpy(pb, p, 4, phi);           // more than two revolutions on the lift
  const high = log.map((s) => s.z + s.surf), r = log.map((s) => s.r);
  close(Math.min(...high), p.cueHeight, 0.01, 'height above the mean plane');
  close(Math.max(...high), p.cueHeight, 0.01, 'height above the mean plane');
  close(Math.max(...r) - Math.min(...r), 0, 1e-9, 'the arm does not move sideways');
  assert.ok(log.every((s) => s.air && s.mode === 'raised'));
  assert.ok(Math.max(...log.map((s) => s.z)) - Math.min(...log.map((s) => s.z)) > 1.4, 'the record undulates under the stylus');
});

test('when raising and dropping the stylus does not jump sideways', () => {
  const p = base({ ecc: 0.2 });
  const pb = new Playback();
  const phi = { v: 0.4 };
  pb.start(R_LEAD, p);
  runBumpy(pb, p, 8, phi);
  // the stylus position relative to the spindle: the groove radius + the eccentricity (in the groove), or directly r (on the lift)
  const pos = (s) => (s.air ? s.r : s.r + p.ecc * Math.cos(s.phi) + s.u / 1000);
  pb.lift();
  const up = runBumpy(pb, p, 4, phi, 1 / 1000);
  pb.lower();
  const down = runBumpy(pb, p, 8, phi, 1 / 1000);
  for (const log of [up, down]) {
    const i = log.findIndex((s, k) => k && s.air !== log[k - 1].air);
    assert.ok(i > 0, 'the transition occurred');
    close(pos(log[i]), pos(log[i - 1]), 0.002, 'a continuous position at the transition');
  }
});

test('tracking force from the warp: with a slow wave F = m·s̈, smaller at the crest', () => {
  const p = base({ warp: 1.25, warpCount: 1 });
  const f = warpForce(p, OMEGA, (a) => p.warp * Math.sin(a));
  const quasi = dynamicsOf(p).M * p.warp * OMEGA ** 2;                 // kg · mm/s² = mN
  close(f(Math.PI / 2), -quasi, 0.03 * quasi, 'crest');
  close(f(-Math.PI / 2), quasi, 0.03 * quasi, 'valley');
});

test('the tracking force prediction from the warp and runout agrees with the arm simulation', () => {
  for (const [count, extra] of [[1, 0], [4, 0], [4, 0.6]]) {
    const p = base({ warp: 1.0, warpCount: count });
    const height = (a) => p.warp * Math.sin(p.warpCount * a) + extra * Math.cos(a);
    const f = warpForce(p, OMEGA, height);
    const pb = new Playback(96);
    let phi = 0, worst = 0, span = 0;
    for (let i = 0; i < 60 * 8; i++) {
      phi -= OMEGA / 60;
      const o = pb.step(1 / 60, { p, phi, theta: 0, omega: OMEGA, surf: height });
      if (i < 60 * 4) continue;                                        // after the settling
      worst = Math.max(worst, Math.abs(o.fv - o.vtf - f(phi)));
      span = Math.max(span, Math.abs(f(phi)));
    }
    assert.ok(worst < 0.05 * span + 0.05, `n=${count} runout${extra}: deviation${worst.toFixed(3)} mN z ${span.toFixed(2)} mN`);
  }
});

test('the slope of the warped surface under the stylus', () => {
  const p = base({ warp: 1.25, warpCount: 2 });
  close(P.warpSlope(p, 100, 0), 0.025, 1e-12);
  close(P.warpSlope(p, 100, Math.PI / 4), 0, 1e-12);
  assert.equal(P.warpSlope(base(), 100, 0), 0);
});

test('even with a large warp a lowered lift does not catch the arm', () => {
  const p = base({ warp: 3 });
  const pb = new Playback(96);
  const height = (a) => p.warp * Math.sin(a);
  let phi = 0;
  for (let i = 0; i < 60 * 8; i++) {
    phi -= OMEGA / 60;
    const o = pb.step(1 / 60, { p, phi, theta: 0, omega: OMEGA, surf: height });
    if (i > 60 * 3) assert.ok(o.contact && Math.abs(o.fv - o.vtf) < 0.15 * o.vtf, `contact loss or force${o.fv}`);
  }
});
