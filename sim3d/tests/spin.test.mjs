// The motor and the platter: spin-up and coast-down (spin.js)
import test from 'node:test';
import assert from 'node:assert/strict';
import { Spin, spinSpec, riseTime, RPM33 } from '../web/js/spin.js';

const run = (sp, s, dt = 1 / 100) => { for (let t = 0; t < s - 1e-9; t += dt) sp.step(dt); return sp.rpm; };
const timeTo = (sp, frac, tmax = 120) => { let t = 0; while (sp.rpm < frac * sp.target && t < tmax) { sp.step(0.005); t += 0.005; } return t; };
const stopTime = (sp, tmax = 300) => { let t = 0; while (sp.rpm > 0.02 && t < tmax) { sp.step(0.01); t += 0.01; } return t; };

test('direct drive (Technics): a linear spin-up 0.7 s to 33⅓ and 1.0 s to 45', () => {
  const spec = { up33: 0.7, up45: 1.0, curve: 'linear', stop: 2 };
  const a = new Spin(spec, RPM33, false);
  a.start();
  assert.ok(Math.abs(timeTo(a, 0.9999) - 0.7) < 0.02);
  const b = new Spin(spec, 45, false);
  b.start();
  assert.ok(Math.abs(timeTo(b, 0.9999) - 1.0) < 0.02);
  const c = new Spin(spec, RPM33, false); c.start(); run(c, 0.35);
  assert.ok(Math.abs(c.rpm - RPM33 / 2) < 0.6, 'at half the time it is half the speed');
});

test('belt drive: a smooth ramp, 99 % of the speed after the stated time, no overshoot', () => {
  for (const [spec, rpm] of [[{ up33: 10, up45: 15, stop: 35 }, RPM33], [{ up33: 10, up45: 15, stop: 35 }, 45], [{ up33: 3, up45: 5 }, RPM33], [{ up33: 2.5, up45: 3.5 }, 45]]) {
    const sp = new Spin(spec, rpm, false);
    sp.start();
    const want = riseTime(spinSpec(spec), rpm);
    let t = 0, max = 0, prev = 0;
    while (t < want * 2) {
      sp.step(0.005); t += 0.005;
      max = Math.max(max, sp.rpm);
      assert.ok(sp.rpm >= prev - 1e-9, 'the speed does not drop');
      prev = sp.rpm;
      if (Math.abs(t - want) < 0.003) assert.ok(sp.rpm / rpm > 0.985 && sp.rpm / rpm < 0.995, `po ${want} s ${(sp.rpm / rpm).toFixed(4)}`);
    }
    assert.ok(max <= rpm * 1.0001, 'no overshoot');
    assert.ok(sp.rpm / rpm > 0.9999);
  }
});

test('coast-down: the platter gradually stops in the time `stop` after the motor is turned off, the speed decreases monotonically', () => {
  for (const stop of [2, 12, 35, 60]) {
    const sp = new Spin({ up33: 4, stop }, RPM33, true);
    assert.equal(sp.phase, 'running');
    sp.stop();
    const t = stopTime(sp);
    assert.ok(Math.abs(t - stop) / stop < 0.03, `stop ${stop} s → ${t.toFixed(2)} s`);
    assert.equal(sp.phase, 'stopped');
    assert.equal(sp.rpm, 0);
  }
  const sp = new Spin({ stop: 20 }, RPM33, true);
  sp.stop();
  let prev = sp.rpm, early = 0;
  for (let i = 0; i < 4000; i++) { sp.step(0.005); assert.ok(sp.rpm <= prev + 1e-12); prev = sp.rpm; if (i === 400) early = sp.rpm; }
  assert.ok(early < RPM33 && early > RPM33 * 0.5, 'after 2 s it is still running fast:' + early);
});

test('stop in the middle of a spin-up and a restart: a smooth change without a jump', () => {
  const sp = new Spin({ up33: 10, up45: 15, stop: 30 }, RPM33, false);
  sp.start(); run(sp, 3);
  const mid = sp.rpm;
  assert.ok(mid > 1 && mid < RPM33);
  sp.stop(); run(sp, 1);
  assert.ok(sp.rpm < mid + 1);
  const low = sp.rpm;
  sp.start(); run(sp, 0.02);
  assert.ok(Math.abs(sp.rpm - low) < 1, 'no jump');
  run(sp, 30);
  assert.ok(Math.abs(sp.rpm - RPM33) < 0.01);
});

test('changing the speed 33⅓ → 45 while running: it spins up; 45 → 33⅓: it slows down', () => {
  const sp = new Spin({ up33: 3, up45: 5 }, RPM33, true);
  sp.setTarget(45);
  assert.equal(sp.phase, 'rising');
  run(sp, 20);
  assert.ok(Math.abs(sp.rpm - 45) < 0.05);
  sp.setTarget(RPM33);
  run(sp, 20);
  assert.ok(Math.abs(sp.rpm - RPM33) < 0.05);
});

test('ratio and the defaults for models without data', () => {
  const sp = new Spin(undefined, RPM33, false);
  assert.equal(sp.ratio, 0);
  sp.start(); run(sp, 40);
  assert.ok(Math.abs(sp.ratio - 1) < 1e-3);
  const s = spinSpec({});
  assert.ok(s.up33 > 0 && s.up45 > s.up33 && s.stop > 0 && s.curve === 'soft');
});

test('spin-up to 16⅔ (proportional to the speed) and to 78 (proportional from 45)', () => {
  const spec = spinSpec({ up33: 4, up45: 6 });
  assert.ok(Math.abs(riseTime(spec, RPM33 / 2) - 2) < 1e-9, '16⅔ = half the time of 33⅓');
  assert.ok(Math.abs(riseTime(spec, 45) - 6) < 1e-9);
  assert.ok(Math.abs(riseTime(spec, 78) - 6 * 78 / 45) < 1e-9, '78 = 6 · 78/45');
  const grid = [10, 16.667, 25, RPM33, 40, 45, 60, 78];
  for (let i = 1; i < grid.length; i++) assert.ok(riseTime(spec, grid[i]) > riseTime(spec, grid[i - 1]), 'the spin-up time grows with the speed');
  const sp = new Spin({ up33: 4, up45: 6, curve: 'linear' }, 78, false); sp.start();
  for (let i = 0; i < 2000 && sp.rpm < 78; i++) sp.step(0.01);
  assert.ok(Math.abs(sp.rpm - 78) < 1e-6 && sp.phase === 'running', 'reaches 78 rpm');
});
