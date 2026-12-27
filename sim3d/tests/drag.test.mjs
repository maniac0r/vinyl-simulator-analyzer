// Dragging the radius slider: raise → a move in the air → lowering (accelerated), and the effect of the platter speed on the arm advance
import test from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../web/js/physics.js';
import { Playback } from '../web/js/playback.js';
import { Seek } from '../web/js/seek.js';

const OMEGA = (33.333 / 60) * 2 * Math.PI;
function world(mode = 'static', r0 = 100) {
  const p = { ...P.defaultParams() };
  const pb = new Playback(r0);
  const w = { p, pb, seek: new Seek(), r: r0, phi: 0, t: 0, trace: [], rpmFactor: 1 };
  w.apply = (r) => { w.r = r; pb.r = r; };
  if (mode !== 'static') pb.start(r0, p);
  w.tick = (dt = 1 / 120) => {
    w.seek.step(dt, pb, w.apply);
    if (pb.mode === 'static') pb.r = w.r;
    w.phi -= OMEGA * w.rpmFactor * dt;
    const d = pb.step(dt, { p, phi: w.phi, theta: 0, omega: OMEGA * w.rpmFactor, accel: 1, dropSlow: 1, rpmFactor: w.rpmFactor });
    if (pb.mode !== 'static') w.r = pb.r;
    w.t += dt;
    w.trace.push({ t: w.t, mode: pb.mode, r: w.r, tip: d.tip, contact: pb.contact });
  };
  w.run = (s) => { for (let t = 0; t < s - 1e-9; t += 1 / 120) w.tick(); };
  w.settle = (s = 12) => { w.run(s); };
  return w;
}

test('the stylus stands in the groove: when the slider is dragged it first raises, the arm moves in the air and then it is lowered accelerated', () => {
  const w = world('static', 100);
  w.run(0.5);
  assert.equal(w.pb.mode, 'static');
  w.seek.drag(w.pb, w.r, 120);
  w.run(0.05);
  assert.ok(['raising', 'raised'].includes(w.pb.mode), 'raising:' + w.pb.mode);
  // while the stylus is in the groove (tip = 0) the arm must not move
  for (const q of w.trace) if (q.contact) assert.ok(Math.abs(q.r - 100) < 1e-6, 'the arm does not move in the groove');
  w.run(0.5);
  w.seek.drag(w.pb, w.r, 80);
  w.run(0.6);
  w.seek.release();
  w.settle();
  assert.equal(w.pb.mode, 'static', 'after the drop the stylus returns to the resting state');
  assert.ok(Math.abs(w.r - 80) < 0.05, 'r = ' + w.r);
  assert.ok(!w.seek.active);
  // throughout the stylus in the groove did not move along the record (r changes only in the air)
  for (let i = 1; i < w.trace.length; i++) {
    const a = w.trace[i - 1], b = w.trace[i];
    if (Math.abs(b.r - a.r) > 0.02) assert.ok(!(a.contact && b.contact), `in contact r changed${a.r}→${b.r} v ${b.t.toFixed(2)} s (${b.mode})`);
  }
  // both raising and lowering are fast: the whole cycle without dragging takes no longer than ~2 s
  const w2 = world('static', 100);
  w2.seek.drag(w2.pb, 100, 100.2); w2.seek.release();
  let t = 0;
  while ((w2.seek.active || w2.pb.mode !== 'static') && t < 20) { w2.tick(); t += 1 / 120; }
  assert.ok(t < 2.5, 'the cycle took ' + t.toFixed(2) + ' s');
});

test('the stylus is playing: after dragging the slider it keeps playing from the new radius', () => {
  const w = world('playing', 110);
  w.run(3);
  assert.equal(w.pb.mode, 'playing');
  w.seek.drag(w.pb, w.r, 90);
  w.run(1);
  w.seek.release();
  w.run(8);
  assert.equal(w.pb.mode, 'playing');
  assert.ok(w.r < 90.01 && w.r > 85, 'r = ' + w.r);
  assert.ok(!w.seek.active);
});

test('the arm is already raised: the slider moves it in the air and it stays raised', () => {
  const w = world('playing', 100);
  w.run(2);
  w.pb.lift();
  w.run(2);
  assert.equal(w.pb.mode, 'raised');
  w.seek.drag(w.pb, w.r, 70);
  w.run(0.8);
  w.seek.release();
  w.run(1);
  assert.equal(w.pb.mode, 'raised');
  assert.ok(Math.abs(w.r - 70) < 0.05);
});

test('repeated drag calls change only the target; an idle slider releases itself after a while', () => {
  const w = world('static', 100);
  w.seek.drag(w.pb, 100, 101);
  w.run(0.4);
  w.seek.drag(w.pb, w.r, 103);
  w.seek.drag(w.pb, w.r, 105);
  assert.equal(w.seek.s.target, 105);
  w.run(1.5);                                         // without release(): it releases after DRAG_IDLE
  w.settle(8);
  assert.equal(w.pb.mode, 'static');
  assert.ok(Math.abs(w.r - 105) < 0.05);
});

test('platter speed: with a stationary platter the arm does not move toward the spindle, at half speed it goes slower', () => {
  const p = P.defaultParams();
  const run = (f) => { const w = world('playing', 120); w.rpmFactor = f; w.run(6); w.run(3); return 120 - w.r; };
  const full = run(1), half = run(0.5), none = run(0);
  assert.ok(full > 0.1, 'shift ' + full);
  assert.ok(Math.abs(half / full - 0.5) < 0.12, `ratio ${half / full}`);
  assert.ok(none < 0.005, 'stationary platter:' + none);
  void p;
});

test('the end of the grooves by the record format: a smaller format ends sooner', () => {
  const pb = new Playback(100); const p = { ...P.defaultParams() };
  pb.start(62, p);
  let t = 0;
  while (pb.mode !== 'raising' && pb.mode !== 'raised' && t < 200) { pb.step(0.01, { p, phi: 0, omega: OMEGA, accel: 300, dropSlow: 1, rIn: 70 }); t += 0.01; if (pb.mode === 'playing' && pb.r < 70) break; }
  assert.ok(pb.ended || pb.mode === 'raising' || pb.mode === 'raised');
});
