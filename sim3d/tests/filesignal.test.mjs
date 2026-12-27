import test from 'node:test';
import assert from 'node:assert/strict';
import { FileSignal, dispGainAnalytic, fromAudioBuffer } from '../web/js/filesignal.js';
import { wallDisp, signalStats, minCurvatureRadius, dispUm, REF_V, registerFileSignal, signalById } from '../web/js/signals.js';
import { inwardComps } from '../web/js/groovemodel.js';
import { synthDrop, dropLevel, DROP_MAX_SEC } from '../web/js/audiodrop.js';

const SR = 48000;
const sine = (f, sec, amp = 1) => Float32Array.from({ length: Math.round(sec * SR) }, (_, i) => amp * Math.sin((2 * Math.PI * f * i) / SR));
// excursion amplitude [µm] measured via wallDisp in the steady section
function measuredAmp(sig, f, t0 = 1.0, sec = 0.5) {
  let mx = 0;
  for (let t = t0; t < t0 + sec; t += 1 / (SR * 4)) mx = Math.max(mx, Math.abs(wallDisp(sig.comps, t).L));
  return mx;
}

test('file → groove: a 1 kHz sine at full amplitude has the excursion of a tone with the peak velocity vCut', () => {
  const x = sine(1000, 2.5);
  const sig = new FileSignal({ L: x, sr: SR, vCut: REF_V, name: 'sin1k' });
  const a = measuredAmp(sig, 1000);
  const expected = dispUm(REF_V, 1000);
  assert.ok(Math.abs(a - expected) / expected < 0.01, `${a} vs ${expected}`);
});

test('file → groove: the frequency response matches the RIAA-inverse analytics (50 Hz, 100 Hz, 5 kHz)', () => {
  for (const f of [50, 100, 5000]) {
    const sig = new FileSignal({ L: sine(f, 3), sr: SR, vCut: 10 });
    const a = measuredAmp(sig, f, 1.5, 0.5);
    const want = dispGainAnalytic(f, 10, 1);
    assert.ok(Math.abs(a - want) / want < 0.03, `${f} Hz: ${a} vs ${want}`);
  }
});

test('file → groove: vCut changes the excursion linearly and the stereo channels are independent', () => {
  const L = sine(1000, 2), R = sine(1000, 2, 0.5);
  const s = new FileSignal({ L, R, sr: SR, vCut: 10 });
  let mL = 0, mR = 0;
  for (let t = 1; t < 1.5; t += 1 / 20000) { const w = wallDisp(s.comps, t); mL = Math.max(mL, Math.abs(w.L)); mR = Math.max(mR, Math.abs(w.R)); }
  assert.ok(Math.abs(mR / mL - 0.5) < 0.02, `ratio ${mR / mL}`);
  const a10 = measuredAmp(s, 1000);
  s.setVCut(5);
  const a5 = measuredAmp(s, 1000);
  assert.ok(Math.abs(a5 / a10 - 0.5) < 0.02);
});

test('file → groove: outside the file the groove is flat (zero excursion) and the result is finite', () => {
  const s = new FileSignal({ L: sine(440, 1), sr: SR, vCut: 10 });
  for (const t of [-5, -0.3, 1.5, 30]) {
    const w = wallDisp(s.comps, t);
    assert.ok(Number.isFinite(w.L) && Number.isFinite(w.R));
    assert.ok(Math.abs(w.L) < 1e-6 && Math.abs(w.R) < 1e-6, `t=${t}: ${w.L}`);
  }
});

test('file → groove: the statistics, the radius of curvature and the inner component for the right wall', async () => {
  const s = new FileSignal({ L: sine(1000, 1.2), sr: SR, vCut: 10 });
  await s.analyze(null, { pause: async () => {} });
  const st = signalStats(s.comps);
  assert.ok(st.latPk > 0 && st.vPk > 0);
  assert.ok(Math.abs(st.vPk - 10 * 1) / 10 < 0.1, `vPk ${st.vPk}`);
  const rc = minCurvatureRadius(s.comps, 20);
  assert.ok(Number.isFinite(rc) && rc > 0);
  const inc = inwardComps(s.comps);
  const t = 0.6;
  const wl = wallDisp(s.comps, t), wr = wallDisp(inc, t);
  assert.ok(Math.abs(wr.L - wl.L) < 1e-9, 'the left wall does not change');
  assert.ok(Math.abs(wr.R + wl.R) < 1e-9, 'the right wall is rotated along the inner normal');
});

test('fromAudioBuffer: mono is used for both channels', () => {
  const x = sine(1000, 1);
  const buf = { numberOfChannels: 1, sampleRate: SR, getChannelData: () => x };
  const s = fromAudioBuffer(buf, { vCut: 10, name: 'm' });
  const w = wallDisp(s.comps, 0.5);
  assert.ok(Math.abs(w.L - w.R) < 1e-9);
});

test('registerFileSignal: the signal “file” registers and unregisters', () => {
  const s = new FileSignal({ L: sine(1000, 1), sr: SR });
  registerFileSignal(s.comps, 'Custom');
  assert.equal(signalById('file').lp, 'custom');
  assert.equal(signalById('file').file, true);
  registerFileSignal(null);
  assert.notEqual(signalById('file').id, 'file');
});

test('drop sound: finite, the volume grows with the drop velocity and the decay follows the damping', () => {
  const soft = synthDrop({ speed: 1, f0: 10, zeta: 0.1, sr: SR });
  const hard = synthDrop({ speed: 6, f0: 10, zeta: 0.1, sr: SR });
  for (const d of [soft, hard]) {
    assert.equal(d.L.length, d.R.length);
    assert.ok(d.L.every(Number.isFinite) && d.R.every(Number.isFinite));
    assert.ok(d.seconds > 0 && d.seconds <= DROP_MAX_SEC + 1e-9);
  }
  assert.ok(hard.peak > soft.peak);
  assert.ok(dropLevel(6) > dropLevel(1) && dropLevel(100) <= 0.95);
  const lively = synthDrop({ speed: 3, f0: 10, zeta: 0.02, sr: SR });
  const damped = synthDrop({ speed: 3, f0: 10, zeta: 0.3, sr: SR });
  assert.ok(lively.seconds > damped.seconds, 'weak damping decays longer');
  const peak = (a) => a.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
  assert.ok(Math.abs(peak(hard.L) - hard.peak) / hard.peak < 0.35, 'the peak matches the declared value');
});
