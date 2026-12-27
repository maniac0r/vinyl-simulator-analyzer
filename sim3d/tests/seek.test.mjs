// Moving the arm over the track of the selected signal: a state machine (seek.js) with the real Playback.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../web/js/physics.js';
import { Playback, R_LEAD } from '../web/js/playback.js';
import { Seek, SEEK_MIN_S } from '../web/js/seek.js';
import { SIGNALS } from '../web/js/signals.js';
import { trackRadiusForSignal, layoutForSignal, bandAt } from '../web/js/diagram_metrics.js';

const close = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg || ''} ${a} ≠ ${b} (±${tol})`);
const OMEGA = (33.333 / 60) * 2 * Math.PI;
const base = () => ({ ...P.defaultParams() });

// a loop as in main.js: seek.step → (static: r from the parameter) → playback.step; apply writes r into the “parameters” and into Playback
function world(mode = 'static', r0 = 100) {
  const p = base();
  const pb = new Playback(r0);
  const w = { p, pb, seek: new Seek(), r: r0, phi: 0, t: 0, trace: [] };
  w.apply = (r) => { w.r = r; pb.r = r; };
  if (mode !== 'static') pb.start(r0, p);
  w.tick = (dt = 1 / 60) => {
    w.seek.step(dt, pb, w.apply);
    if (pb.mode === 'static') pb.r = w.r;
    w.phi -= OMEGA * dt;
    pb.step(dt, { p, phi: w.phi, theta: 0, omega: OMEGA, accel: 1, dropSlow: 1 });
    if (pb.mode !== 'static') w.r = pb.r;
    w.t += dt;
    w.trace.push({ mode: pb.mode, r: w.r, contact: pb.contact });
  };
  w.run = (s) => { for (let t = 0; t < s; t += 1 / 60) w.tick(); };
  w.until = (pred, max = 20) => { for (let t = 0; t < max && !pred(); t += 1 / 60) w.tick(); return pred(); };
  return w;
}

test('the target radius: the middle of the track band; a silent groove does not move the arm', () => {
  for (const s of SIGNALS) {
    const r = trackRadiusForSignal(s.id);
    const lay = layoutForSignal(s.id);
    if (lay.active.length) {
      assert.equal(bandAt(lay, r)?.n, lay.active[0], `${s.id}: the target lies on its own track`);
      assert.ok(r >= 74 && r <= 146, `${s.id}: ${r}`);
    } else assert.equal(r, null, `${s.id}: no track`);
  }
  close(trackRadiusForSignal('ap9'), 101.3, 0.01, 'AP Track 9 (IMD) - the same radius as in VSA');
  close(trackRadiusForSignal('or5'), 116.2, 0.01, 'Ortofon Track 5');
  close(trackRadiusForSignal('or1'), 145.45, 0.01, 'a sweep is on tracks 1 and 3: the first');
  assert.equal(trackRadiusForSignal('silent'), null);
});

test('the stylus in the groove without a move (static): a smooth move, the radius decreases monotonically and ends exactly at the target', () => {
  const w = world('static', 140);
  assert.ok(w.seek.start(w.pb, w.r, 100));
  assert.equal(w.seek.phase, 'moving');
  w.run(3);
  assert.ok(!w.seek.active);
  assert.equal(w.r, 100);
  assert.equal(w.pb.mode, 'static');
  const rs = w.trace.map((x) => x.r);
  for (let i = 1; i < rs.length; i++) assert.ok(rs[i] <= rs[i - 1] + 1e-9, 'monotonic');
  const moving = rs.filter((r) => r < 140 && r > 100).length / 60;
  assert.ok(moving >= SEEK_MIN_S * 0.8, `the move lasts at least${SEEK_MIN_S} s (${moving.toFixed(2)})`);
});

test('no move if the stylus is already at the target', () => {
  const w = world('static', 100);
  assert.equal(w.seek.start(w.pb, 100.02, 100), false);
  assert.ok(!w.seek.active);
  assert.equal(w.seek.start(w.pb, 100, NaN), false);
});

test('a raised arm: a move in the air and the arm stays raised', () => {
  const w = world('lowering', 120);
  w.run(4);
  w.pb.lift();
  assert.ok(w.until(() => w.pb.mode === 'raised'));
  assert.ok(w.seek.start(w.pb, w.pb.r, 80));
  assert.equal(w.seek.phase, 'moving');
  w.run(3);
  assert.ok(!w.seek.active);
  close(w.pb.r, 80, 1e-6, 'r');
  assert.equal(w.pb.mode, 'raised');
});

test('during playing: lift → a move in the air → lowering; the stylus drops on the new track and keeps playing', () => {
  const w = world('lowering', 140);
  w.run(5);
  assert.equal(w.pb.mode, 'playing');
  const rBefore = w.pb.r;
  assert.ok(w.seek.start(w.pb, w.pb.r, 100));
  assert.equal(w.seek.phase, 'lifting');
  assert.ok(w.until(() => !w.seek.active, 30), 'the move finished');
  const modes = new Set(w.trace.map((x) => x.mode));
  for (const m of ['playing', 'raising', 'raised', 'lowering']) assert.ok(modes.has(m), `state ${m}`);
  // during the move the stylus is not in contact with the groove
  const moveFrames = w.trace.filter((x) => x.mode === 'raised');
  assert.ok(moveFrames.length > 10);
  assert.ok(moveFrames.every((x) => !x.contact));
  assert.ok(w.until(() => w.pb.mode === 'playing', 20));
  w.run(2);
  assert.ok(w.pb.r < 100 && w.pb.r > 90, `plays from the new radius (${w.pb.r.toFixed(2)}), originally${rBefore.toFixed(1)}`);
});

test('a new selection during the move: the move continues toward the new target and the lift is finally lowered', () => {
  const w = world('lowering', 140);
  w.run(5);
  w.seek.start(w.pb, w.pb.r, 110);
  assert.ok(w.until(() => w.seek.phase === 'moving'));
  w.run(0.3);
  assert.equal(w.pb.mode, 'raised');
  w.seek.start(w.pb, w.pb.r, 90);                                   // another selection in the meantime
  assert.ok(w.until(() => !w.seek.active, 30));
  assert.ok(w.until(() => w.pb.mode === 'playing', 20), 'the arm returned to the record');
  assert.ok(w.pb.r < 90.5 && w.pb.r > 85, `r = ${w.pb.r}`);
});

test('cancel: the move stops where it is', () => {
  const w = world('static', 140);
  w.seek.start(w.pb, w.r, 100);
  w.run(0.3);
  const r = w.r;
  assert.ok(r < 140 && r > 100);
  w.seek.cancel();
  w.run(1);
  assert.equal(w.r, r);
});
