import test from 'node:test';
import assert from 'node:assert/strict';
import { makeCustomLP, timeAtRadius, radiusAtTime, inTrack, dropRadius, DROP_LEAD_S, LEAD_IN_MM, MIN_PITCH_UM } from '../web/js/customlp.js';
import { LP_FORMATS, lpFormat } from '../web/js/accessories.js';
import { setCustomLayout, layout, layoutForSignal, setLayoutHint } from '../web/js/diagram_metrics.js';
import { signalById, registerFileSignal, SIGNALS } from '../web/js/signals.js';

const lp12 = lpFormat('lp12');

test('custom record: one track with the real length (the duration × the groove advance)', () => {
  const lp = makeCustomLP({ durS: 180, name: 'pesnicka.flac', fmt: lp12, pitchUm: 100 });
  assert.equal(lp.bands.length, 1);
  assert.deepEqual(lp.bands[0].sigs, ['file']);
  assert.equal(lp.bands[0].name, 'pesnicka');
  const vT = 0.1 * (100 / 3 / 60);                                        // 0.0556 mm/s
  assert.ok(Math.abs(lp.vT - vT) < 1e-9);
  assert.ok(Math.abs((lp.r0 - lp.r1) - 180 * vT) < 1e-9);                // 10 mm for 3 minutes
  assert.ok(Math.abs(lp.r0 - (lp.fmt?.rOut ?? lp12.rOut) + LEAD_IN_MM) < 1e-9);
  assert.equal(lp.truncated, false);
  assert.equal(lp.pitchChanged, false);
});

test('custom record: time ↔ radius match and the stylus drops 0.5 - 1 s before the start', () => {
  const lp = makeCustomLP({ durS: 200, name: 'x.wav', fmt: lp12 });
  assert.ok(Math.abs(timeAtRadius(lp, lp.r0)) < 1e-9);
  assert.ok(Math.abs(timeAtRadius(lp, lp.r1) - lp.playS) < 1e-9);
  assert.ok(Math.abs(timeAtRadius(lp, radiusAtTime(lp, 37.5)) - 37.5) < 1e-9);
  const rd = dropRadius(lp);
  const td = timeAtRadius(lp, rd);
  assert.ok(td <= -0.5 && td >= -1, `drop${td} s`);
  assert.ok(Math.abs(td + DROP_LEAD_S) < 1e-9);
  assert.equal(inTrack(lp, rd), false);
  assert.equal(inTrack(lp, radiusAtTime(lp, 10)), true);
  assert.equal(inTrack(lp, lp.r1 - 0.2), false);
  assert.ok(rd < lp12.rOut && rd > lp.r0 - 0.5, 'the drop lies in the lead-in groove');
});

test('custom record: a track that is too long compresses the groove, then it is shortened', () => {
  const long = makeCustomLP({ durS: 1500, name: 'long.wav', fmt: lp12, pitchUm: 100 });
  assert.ok(long.pitchChanged && long.pitchUm < 100 && long.pitchUm >= MIN_PITCH_UM);
  assert.ok(long.r1 >= lp12.rIn, 'the band fits in before the label');
  const huge = makeCustomLP({ durS: 5000, name: 'obrovsky.wav', fmt: lp12, pitchUm: 100 });
  assert.equal(huge.pitchUm, MIN_PITCH_UM);
  assert.ok(huge.truncated && huge.playS < 5000);
  assert.ok(huge.r1 >= lp12.rIn);
  assert.ok(huge.rEnd >= lp12.rIn);
});

test('custom record: a 7″ record runs at 45 rpm', () => {
  const lp7 = lpFormat('lp7');
  const lp = makeCustomLP({ durS: 120, name: 's.wav', fmt: lp7, pitchUm: 100, rpm: 45 });
  assert.ok(Math.abs(lp.vT - 0.1 * 0.75) < 1e-9);
  assert.ok(lp.r0 <= lp7.rOut && lp.r1 >= lp7.rIn);
});

test('layout: the custom record registers as the layout “custom” and the signal “file” finds it', () => {
  const lp = makeCustomLP({ durS: 90, name: 'path.wav', fmt: lp12 });
  try {
    setCustomLayout(lp);
    registerFileSignal([], 'Custom track');
    const lay = layoutForSignal('file');
    assert.equal(lay.key, 'custom');
    assert.equal(lay.bands.length, 1);
    assert.deepEqual(lay.active, [1]);
    assert.equal(signalById('file').lp, 'custom');
    assert.equal(layout('custom').bands[0].r0, lp.r0);
  } finally {
    registerFileSignal(null);
    setCustomLayout(null);
  }
  assert.equal(SIGNALS.some((s) => s.id === 'file'), false);
  assert.notEqual(layout('ap1').key, 'custom');
});

// the sound and the stylus position in the track must advance equally fast, otherwise the sound “skips” all the time (SYNC_TOL in audioui.js):
// the stylus travels along the track at the speed travelSpeed / vT, the sound plays at the speed baseRate(speed, 1, cutting speed)
import { travelSpeed } from '../web/js/playback.js';
import { baseRate } from '../web/js/audiofx.js';
test('sound synchronization with the stylus position: for every format, cutting speed and drive speed', () => {
  const R = [100 / 3 / 2, 100 / 3, 45, 78];
  for (const id of ['lp12', 'lp10', 'lp7']) {
    for (const cut of R) {
      const lp = makeCustomLP({ durS: 120, name: 'a.wav', fmt: lpFormat(id), pitchUm: 100, rpm: cut });
      for (const drive of R) {
        const tipRate = travelSpeed({ pitchUm: lp.pitchUm, rpm: drive, speedErr: 0 }) / lp.vT;         // track seconds per second
        const audioRate = baseRate(drive, 1, cut);
        assert.ok(Math.abs(tipRate - audioRate) < 1e-9, `${id} rytie ${cut} drive${drive}: stylus${tipRate} vs sound${audioRate}`);
      }
    }
  }
  // the original bug: a 7″ was cut at 45, the sound played relative to 33⅓ → with a 33⅓ drive they diverged (0.74 vs 1)
  const old = makeCustomLP({ durS: 120, name: 'a.wav', fmt: lpFormat('lp7'), pitchUm: 100, rpm: 45 });
  assert.ok(Math.abs(travelSpeed({ pitchUm: old.pitchUm, rpm: 100 / 3 }) / old.vT - 100 / 3 / 45) < 1e-9);
  assert.ok(Math.abs(baseRate(100 / 3, 1) - 1) < 1e-12);
});

test('the cutting speed changes the band length on the record (a higher speed = a longer band), a long track is compressed', () => {
  const a = makeCustomLP({ durS: 60, name: 'a.wav', fmt: lp12, pitchUm: 100, rpm: 100 / 3 });
  const h = makeCustomLP({ durS: 60, name: 'a.wav', fmt: lp12, pitchUm: 100, rpm: 100 / 6 });
  const b = makeCustomLP({ durS: 60, name: 'a.wav', fmt: lp12, pitchUm: 100, rpm: 78 });
  assert.ok(Math.abs((h.r0 - h.r1) * 2 - (a.r0 - a.r1)) < 1e-9 && b.r0 - b.r1 > a.r0 - a.r1);
  const long = makeCustomLP({ durS: 1500, name: 'a.wav', fmt: lp12, pitchUm: 100, rpm: 78 });
  assert.ok(long.pitchUm <= 100 && long.pitchUm >= MIN_PITCH_UM && long.r1 >= lp12.rIn + 2 - 1e-6);
});
