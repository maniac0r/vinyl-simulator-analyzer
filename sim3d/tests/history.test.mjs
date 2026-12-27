import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { buildMeasurements, summarize, applyMeasurement, parseVtf, measurementLabel, fitShiftToTae } from '../web/js/history.js';
import * as P from '../web/js/physics.js';

const near = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg || ''} ${a} != ${b} ±${tol}`);
const rec = (track, key, extra = {}) => ({ ts: '2026-12-04 10:00:00', lp: track.split(':')[0], track, file: 'x/2026-12-04/a.flac', note: '', side: '', key, ...extra });

test('VTF from the name and the note', () => {
  assert.equal(parseVtf('VTF2,16g'), 2.16);
  assert.equal(parseVtf('vtf_lower-to-2,03g'), 2.03);
  assert.equal(parseVtf('VTA -0,4x'), null);
});

test('a measurement transfers the azimuth and the tangential error to the model', () => {
  const ms = buildMeasurements([
    rec('ap:2', { azim_deg: -0.6 }), rec('ap:3', { azim_deg: -0.7 }),
    rec('ap:9', { tae_hat_deg: -0.37, tae_sig_deg: 0.05, r_mm: 96.15, imd_pct: 2 }),
    rec('ap:1', { speed_err_pct: 1 }, { excluded: false }),
  ]);
  assert.equal(ms.length, 1);
  const p = { ...P.defaultParams() };
  for (const how of ['beta', 'd', 'shift']) {
    const res = applyMeasurement(ms[0], p, { which: 'med', taeAs: how });
    const s = P.solve(res.params, { r: 96.15 });
    near(s.azimuth, -0.65, 0.01, how);
    near(s.tae, -0.37, 0.01, how);
    assert.deepEqual(res.ranges.azim, [-0.7, -0.6]);
  }
});

test('the measured tangential error can be attributed to the overhang at a given d (AP Track 9, r = 101.3 mm)', () => {
  const ms = buildMeasurements([rec('ap:9', { tae_hat_deg: -1.18, tae_sig_deg: 0.12, r_mm: 101.3, imd_pct: 2.17 })]);
  const res = applyMeasurement(ms[0], P.defaultParams(), { which: 'med', taeAs: 'beta' });
  near(res.ranges.taeMed, -1.18, 1e-9);
  near(res.ranges.taeSig, 0.12, 1e-9);
  near(res.ranges.taeR, 101.3, 1e-9);
  // real d = 293 mm, angle 18°: the overhang comes out ≈ 12.7 mm (L ≈ 305.7 mm), δ matches the measurement
  const q = { ...P.defaultParams(), d: 293, beta: 18, shift: 0 };
  const fit = fitShiftToTae(q, res.ranges.taeR, res.ranges.taeMed);
  assert.ok(fit.ok, JSON.stringify(fit));
  near(fit.tae, -1.18, 0.01);
  near(P.overhangOf({ ...q, shift: fit.shift }), 12.72, 0.1, 'overhang');
  near(fit.shift, 0.96, 0.1, 'shift');
  // an impossible target is reported, not silently accepted
  assert.equal(fitShiftToTae(q, 101.3, 5).ok, false);
});

test('Ortofon tracking: a worse right channel means a weaker anti-skate (H > 0)', () => {
  const t = (n, um, L, R) => rec(`ortofon:${n}`, { um, bad_frac_L: L, bad_frac_R: R });
  const m = buildMeasurements([t(9, 50, 0, 0), t(10, 60, 0, 0), t(11, 70, 0, 1), t(12, 80, 1, 60), t(13, 90, 20, 90)])[0];
  const s = summarize(m.records);
  assert.equal(s.tracking.L.lo, 80);
  assert.equal(s.tracking.R.lo, 70);
  const res = applyMeasurement(m, P.defaultParams(), {});
  const H = P.solve(res.params).forces.H;
  assert.ok(H > 0.5, 'H = ' + H);
  assert.ok(res.params.asPos >= 1 && res.params.asPos < 2.7, 'the roller moves closer to the disc:' + res.params.asPos);
});

test('the record warp is only reported, the manual value stays', () => {
  const m = buildMeasurements([rec('ap:2', { warp_ver_dbfs: -52.1, warp_detected: 1 }), rec('ap:3', { warp_ver_dbfs: -55 })])[0];
  const res = applyMeasurement(m, { ...P.defaultParams(), warp: 1.25 }, {});
  assert.equal(res.params.warp, 1.25);
  const note = res.info.find((t) => t.startsWith('Record warp'));
  assert.match(note, /detected it in 1 of 2 tracks/);
  assert.match(note, /1\.25 mm/);
});

test('the resonance determines the compliance', () => {
  const m = buildMeasurements([rec('ap:0', { nd_f0_hz: 9.2 })])[0];
  const res = applyMeasurement(m, P.defaultParams(), {});
  near(P.solve(res.params).f0, 9.2, 0.01);
});

// The user's real history (if available) - nothing may crash or give NaN.
const real = process.env.VSA_HISTORY;
test('the whole real history can be used', { skip: !real || !existsSync(real) }, () => {
  const ms = buildMeasurements(JSON.parse(readFileSync(real, 'utf8')).filter((r) => !r.excluded));
  assert.ok(ms.length > 10);
  const base = P.defaultParams();
  for (const m of ms) {
    for (const how of ['beta', 'd', 'shift']) {
      const res = applyMeasurement(m, base, { fillDay: true, all: ms, taeAs: how });
      for (const [k, v] of Object.entries(res.params)) if (typeof v === 'number') assert.ok(Number.isFinite(v), `${m.name}: ${k} = ${v}`);
      const s = P.solve(res.params);
      for (const k of ['azimuth', 'sra', 'tae', 'f0']) assert.ok(Number.isFinite(s[k]), `${m.name}: ${k}`);
      assert.ok(Math.abs(res.params.hsAzimuth) < 5, `${m.name}: the screw azimuth${res.params.hsAzimuth}`);
      assert.ok(Math.abs(res.params.beta - base.beta) < 5 && Math.abs(res.params.d - base.d) < 8 && Math.abs(res.params.shift) < 8, `${m.name}geometry ${res.params.beta} ${res.params.d} ${res.params.shift}`);
      assert.ok(res.params.compliance > 3 && res.params.compliance < 30, `${m.name}: compliance${res.params.compliance}`);
    }
    assert.ok(measurementLabel(m).length > 10);
  }
});
