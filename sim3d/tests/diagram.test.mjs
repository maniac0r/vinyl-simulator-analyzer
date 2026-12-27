// The “Diagram” view: the track ranges and the deviations from the ideal (pure math, no 3D).
import test from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../web/js/physics.js';
import { SIGNALS } from '../web/js/signals.js';
import { TEST_LPS, AP_RADII, ORTOFON_RADII, buildBands, layout, layoutForSignal, bandAt, channelBalanceDb, crosstalkDb, trackingThdPct, liveMetrics, gradeOf, fmtNum, signalAtRadius, bandsVisible, TIP_ZOOM_DIST } from '../web/js/diagram_metrics.js';

test('track ranges: contiguous, decreasing and within the grooved area', () => {
  for (const key of Object.keys(TEST_LPS)) {
    const { bands } = layout(key);
    assert.equal(bands.length, TEST_LPS[key].tracks.length);
    for (let i = 0; i < bands.length; i++) {
      const b = bands[i];
      assert.ok(b.r0 > b.r1, `${key} ${b.n}: the outer > the inner radius`);
      assert.ok(b.r0 <= P.R_OUT + 1 && b.r1 >= P.R_IN, `${key} ${b.n}: within the grooved area`);        // Ortofon Track 1 starts at 146.7 mm according to the photograph
      if (i) assert.ok(b.r0 < bands[i - 1].r1, `${key} ${b.n}: after the previous track`);
    }
  }
});

test('every test LP signal has its track; a silent groove does not', () => {
  for (const s of SIGNALS) {
    const lay = layoutForSignal(s.id);
    if (['ap', 'ortofon'].includes(s.lp)) assert.ok(lay.active.length >= 1, `${s.id} has no track`);
    else assert.equal(lay.active.length, 0);
  }
  assert.equal(layoutForSignal('ap12').key, 'ap2');                // the noise is on side 2
  assert.equal(layoutForSignal('ap9').key, 'ap1');
  assert.equal(layoutForSignal('or12').key, 'ortofon');
  assert.deepEqual(layoutForSignal('or1').active, [1, 3]);         // the sweep is on tracks 1 and 3
});

test('the track under the stylus', () => {
  const lay = layout('ap1');
  const b = lay.bands[8];
  assert.equal(bandAt(lay, b.mid).n, b.n);
  assert.equal(bandAt(lay, P.R_OUT + 3), null);
  assert.equal(bandAt(lay, (lay.bands[1].r1 + lay.bands[2].r0) / 2), null);   // the gap between tracks
});

test('channel balance: zero at azimuth 0, grows with the sign', () => {
  assert.equal(channelBalanceDb(0), 0);
  const d = 20 * Math.log10((1 + Math.tan(Math.PI / 180)) / (1 - Math.tan(Math.PI / 180)));
  assert.ok(Math.abs(channelBalanceDb(1) - d) < 1e-9);
  assert.ok(Math.abs(channelBalanceDb(-1) + d) < 1e-9);
});

test('crosstalk: −30 dB at azimuth 0, mirror-symmetric', () => {
  const x = crosstalkDb(0);
  assert.ok(Math.abs(x.lr + 30) < 0.02 && Math.abs(x.rl + 30) < 0.02);
  const a = crosstalkDb(0.7), b = crosstalkDb(-0.7);
  assert.ok(Math.abs(a.lr - b.rl) < 1e-9 && Math.abs(a.rl - b.lr) < 1e-9);
  assert.ok(a.lr > x.lr && a.rl < x.rl);                           // one channel gets worse, the other better
  assert.ok(crosstalkDb(1.8).rl > -61);                            // the noise floor
});

test('distortion from tracking: zero without a signal, grows with the excursion', () => {
  assert.equal(trackingThdPct(0, 70), 0);
  assert.ok(trackingThdPct(30, 70) < trackingThdPct(60, 70));
  assert.ok(trackingThdPct(60, 70) < trackingThdPct(90, 70));
  assert.ok(trackingThdPct(1e6, 70) <= 40);
});

test('deviations for a sample setup', () => {
  const p = P.defaultParams();
  const s = P.solve(p);
  const rows = liveMetrics(s, p, { latPk: 40 });
  const by = Object.fromEntries(rows.map((r) => [r.id, r]));
  assert.deepEqual(rows.slice(0, 3).map((r) => r.id), ['bal', 'xtD', 'thd']);      // the most important first
  assert.ok(Math.abs(by.az.delta) < 0.2 && Math.abs(by.bal.delta) < 0.2);
  assert.equal(by.vtf.ideal, p.vtfRec);
  assert.equal(by.az.ideal, 0);
  assert.equal(by.xtLR.ideal, -30);
  // a wrong azimuth worsens both the balance and the crosstalk difference
  const bad = P.solve({ ...p, stylusAzErr: 1.5 });
  const r2 = Object.fromEntries(liveMetrics(bad, { ...p, stylusAzErr: 1.5 }, { latPk: 40 }).map((r) => [r.id, r]));
  assert.ok(Math.abs(r2.bal.delta) > 0.3 && r2.bal.grade !== 'ok');
  assert.equal(r2.xtD.grade, 'bad');
  assert.ok(Math.abs(r2.xtD.now) > Math.abs(by.xtD.now));
});

test('grades: in tolerance, caution, bad', () => {
  assert.equal(gradeOf('bal', 0.1), 'ok');
  assert.equal(gradeOf('bal', -0.5), 'warn');
  assert.equal(gradeOf('bal', 1.2), 'bad');
  assert.equal(gradeOf('unknown', 5), 'ok');
});

test('number formatting: the decimal separator and the signs', () => {
  assert.equal(fmtNum(1.234, 2), '1.23');
  assert.equal(fmtNum(-1.234, 2), '−1.23');
  assert.equal(fmtNum(1.234, 2, true), '+1.23');
  assert.equal(fmtNum(-0.001, 2, true), '+0.00');                  // a negative zero is not written
  assert.equal(fmtNum(NaN), '-');
});

test('the ideal zenith follows the selected reference curve', async () => {
  const P = await import('../web/js/physics.js');
  const M = await import('../web/js/diagram_metrics.js');
  const p = { ...P.defaultParams(), L: 239 };
  P.setManufacturer({ name: 'Test', d: 222.0, beta: 22.5 }, p.L);
  try {
    P.setReference('project');
    const a = M.idealTae(p, 96);
    P.setReference('stevenson');
    const b = M.idealTae(p, 96);
    const g = P.presetGeometry(p.L, 'stevenson');
    assert.ok(Math.abs(b - P.taeDeg(96, p.L, g.d, g.beta)) < 1e-12);
    assert.ok(Math.abs(a - b) > 1e-3, 'different curves give a different ideal');
  } finally { P.setReference('project'); }
});

test('the track radii are measured from photographs (the same as in VSA lpradius), not from times', () => {
  const ap = layout('ap1'), ap2 = layout('ap2'), or = layout('ortofon');
  assert.equal(ap.bands.length, 10);
  assert.deepEqual(ap2.bands.map((b) => b.n), [11, 12, 13, 14, 15, 16]);                // numbers as on the record and in VSA
  assert.equal(or.bands.length, 15);
  const mid = (lay, n) => lay.bands.find((b) => b.n === n).mid;
  assert.ok(Math.abs(mid(ap, 9) - 101.3) < 0.01 && Math.abs(mid(ap, 10) - 93.05) < 0.01, 'AP Track 9 a 10');
  assert.ok(Math.abs(mid(ap2, 16) - 97.15) < 0.01);
  assert.ok(Math.abs(mid(or, 9) - 93.95) < 0.01 && Math.abs(mid(or, 15) - 77.9) < 0.01 && Math.abs(mid(or, 5) - 116.2) < 0.01, 'Ortofon');
  // the AP side 1 program ends at ≈ 91 mm, the Ortofon at ≈ 75 mm (the time model put them as far as 63 mm)
  assert.ok(ap.bands.at(-1).r1 > 90 && or.bands.at(-1).r1 > 74);
  // the Ortofon structure: sweeps 1-4 outside, a gap 119-136 mm without a track, tones 5-8, tracking 9-14 of ≈ 2 mm each
  assert.ok(or.bands[3].r1 > 135 && or.bands[4].r0 < 119);
  assert.ok(or.blank[0] === 118.9 && or.blank[1] === 135.7);
  for (let n = 9; n <= 14; n++) { const b = or.bands[n - 1]; assert.ok(b.r0 - b.r1 > 1.2 && b.r0 - b.r1 < 2.4, `T${n}`); }
  assert.ok(ap.radii === AP_RADII && or.radii === ORTOFON_RADII);
});

test('without measured radii the old estimate from the track lengths stays', () => {
  const def = { key: 'x', tracks: [{ n: 1, name: 'a', s: 60, sigs: [] }, { n: 2, name: 'b', s: 60, sigs: [] }] };
  const b = buildBands(def);
  assert.equal(b.length, 2);
  assert.ok(b[0].r0 < P.R_OUT && b[1].r1 > P.R_IN && b[0].r1 > b[1].r0);
});

test('the signal under the stylus: a track → its signal, a gap and a silent groove → silent, a sweep on two tracks stays', () => {
  // AP side 1: IMD (T9, 97.5-105.1), W&F (T10, 91.2-94.9), the gap between them
  assert.equal(signalAtRadius('ap1', 101.3), 'ap9');
  assert.equal(signalAtRadius('ap1', 93), 'ap10');
  assert.equal(signalAtRadius('ap1', 96), 'silent');
  assert.equal(signalAtRadius('ap1', 134.2), 'ap2');
  assert.equal(signalAtRadius('ap1', 146.5), 'silent');
  // AP side 2: T11 anti-skate, T16 a silent groove (no signal)
  assert.equal(signalAtRadius('ap2', 140), 'ap11');
  assert.equal(signalAtRadius('ap2', 97), 'silent');
  // Ortofon: sweeps 1 and 3 are the same signal or1; the unmodulated gap 118.9-135.7 is silence
  assert.equal(signalAtRadius('ortofon', 145.4, 'or5'), 'or1');
  assert.equal(signalAtRadius('ortofon', 139.7, 'or1'), 'or1');
  assert.equal(signalAtRadius('ortofon', 125, 'or1'), 'silent');
  assert.equal(signalAtRadius('ortofon', 116, 'or1'), 'or5');
  assert.equal(signalAtRadius('ortofon', 87.1, 'or5'), 'or12');
});

test('every middle of a track band gives the signal of its track', () => {
  for (const key of ['ap1', 'ap2', 'ortofon']) {
    const lay = layout(key);
    for (const b of lay.bands) {
      const want = b.sigs.length ? b.sigs[0] : 'silent';
      assert.equal(signalAtRadius(key, b.mid, want), want, `${key} T${b.n}`);
    }
  }
});

test('tracks on the LP in the Diagram: always on, off only at the highest zoom on the stylus in the frame', () => {
  assert.equal(bandsVisible(true, 2300, false), true);
  assert.equal(bandsVisible(undefined, 2300, false), true, 'on by default');
  assert.equal(bandsVisible(false, 2300, true), false, 'far away: hidden');
  assert.equal(bandsVisible(false, 300, true), false);
  assert.equal(bandsVisible(false, 30, true), true, 'the highest zoom (30 mm) with the stylus in the frame');
  assert.equal(bandsVisible(false, TIP_ZOOM_DIST, true), true);
  assert.equal(bandsVisible(false, TIP_ZOOM_DIST + 1, true), false);
  assert.equal(bandsVisible(false, 30, false), false, 'close, but the stylus out of the frame: hidden');
});
