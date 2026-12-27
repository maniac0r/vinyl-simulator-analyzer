import test from 'node:test';
import assert from 'node:assert/strict';
import { flashPlan, strobeSpec, flashHz, snapHz, MAX_FLASH } from '../web/js/strobecalc.js';
import { readFileSync } from 'node:fs';

const model = JSON.parse(readFileSync(new URL('../models/turntable/technics-sl-1200g.json', import.meta.url)));
const part = model.groups.platter.find((p) => p.type === 'strobe');
const spec = strobeSpec(part);
const TAU = 2 * Math.PI;
const wrap = (x, pitch) => ((x % pitch) + pitch * 1.5) % pitch - pitch / 2;           // do (−pitch/2, pitch/2]

// the angle (in the screen system) at which dot no. 0 of a row with n dots appears at flash j: α0 + (−shift) + φ(t), φ(t) = −w·t
function screenPos(plan, n, w, t, j) { return -plan.flashes[j] - w * t; }

test('the Technics model has 4 strobe rows and the nominal one has 330 dots', () => {
  assert.equal(spec.rows.length, 4);
  assert.equal(spec.ref.n, 330);
  assert.deepEqual(spec.rows.map((r) => r.n), [311, 319, 330, 341]);
  const d = spec.rows.map((r) => r.d);
  assert.ok(d[2] > Math.max(d[0], d[1], d[3]), 'the nominal row has the largest dots');
});

test('flash frequency: 330 dots × the speed; 45 rpm is 1.35× higher', () => {
  assert.ok(Math.abs(flashHz(spec, 100 / 3) - 330 * (100 / 3) / 60) < 1e-9);
  assert.ok(Math.abs(flashHz(spec, 45) / flashHz(spec, 100 / 3) - 1.35) < 1e-9);
});

for (const [rpm, label] of [[100 / 3, '33⅓'], [45, '45']]) {
  test(`at the correct speed (${label}) the nominal row stands still - the flashes in the image match the dots in every frame`, () => {
    const w = (rpm / 60) * TAU, F = flashHz(spec, rpm), S = 60, pitch = TAU / spec.ref.n;
    let base = null;
    for (let k = 0; k < 40; k++) {
      const t = k * 0.0137 + 0.3;
      const plan = flashPlan(t, F, S, w);
      for (let j = 0; j < plan.flashes.length; j++) {
        const pos = wrap(screenPos(plan, spec.ref.n, w, t, j), pitch);
        if (base === null) base = pos;
        assert.ok(Math.abs(wrap(pos - base, pitch)) < 1e-6, `t=${t} j=${j}: the dot moved by ${pos - base}`);
      }
    }
  });

  test(`at the correct speed (${label}) the +6 % row drifts backward and the −3.3 % row forward`, () => {
    const w = (rpm / 60) * TAU, F = flashHz(spec, rpm);
    // the apparent shift per flash: the platter rotates by w·P (in the direction of rotation = a negative angle) and the pattern wraps to the row pitch
    const app = (n) => wrap(-w / F, TAU / n);
    assert.ok(Math.abs(app(330)) < 1e-9, 'the 0 % row stands still');
    assert.ok(app(311) > 0, 'the +6 % row: the pattern drifts against the rotation direction (backward)');
    assert.ok(app(319) > 0 && app(319) < app(311), 'the +3.3 % row: slower backward');
    assert.ok(app(341) < 0, '−3.3 % row: forward');
  });
}

test('the +6 % row stands still at a speed 6 % higher (33.33 → 35.33)', () => {
  const rpm = 100 / 3, F = flashHz(spec, rpm), w = ((rpm * 1.0610) / 60) * TAU;           // 330/311 = 1.0611
  const pitch = TAU / 311;
  const app = wrap(-w / F, pitch);
  assert.ok(Math.abs(app) < 0.003 * pitch, `the residual shift${app / pitch} rozstupu`);
});

test('frame plan: the number of flashes ≈ F / S, the blur of the surroundings covers the whole exposure', () => {
  const w = (100 / 3 / 60) * TAU, F = flashHz(spec, 100 / 3);
  for (const S of [50, 60, 120, 144]) {
    const plan = flashPlan(0.123, F, S, w);
    const exp = F / S;
    assert.ok(plan.flashes.length >= Math.floor(exp) && plan.flashes.length <= Math.ceil(exp) + 1, `S=${S}: ${plan.flashes.length} vs ${exp}`);
    assert.ok(Math.abs(plan.amb.at(-1) + w / S) < 1e-9);
    assert.ok(plan.flashes.length <= MAX_FLASH);
  }
});

test('a stopped platter: the flashes do not drift; a zero light frequency does not crash', () => {
  const plan = flashPlan(1.0, flashHz(spec, 33.3), 60, 0);
  assert.ok(plan.flashes.every((v) => v === 0));
  const p0 = flashPlan(1.0, 0, 60, 1);
  assert.ok(p0.flashes.length >= 1);
});

test('screen Hz detection: 16.7 ms → 60, 8.33 ms → 120, 6.94 ms → 144, 20 ms → 50, an unusual value is rounded', () => {
  assert.equal(snapHz(1000 / 16.67), 60);
  assert.equal(snapHz(1000 / 8.333), 120);
  assert.equal(snapHz(1000 / 6.94), 144);
  assert.equal(snapHz(1000 / 20.0), 50);
  assert.equal(snapHz(1000 / 9.0), 111);
  assert.equal(snapHz(5), null);
});
