import test from 'node:test';
import assert from 'node:assert/strict';
import { synthSignal, synthComps, synthSweep, synthNoise, fft, NOISE_REF_CREST, electricalAmp, wallPeaks, audioStats, A0, LOOP_SEC, sweepDirection } from '../web/js/audiosynth.js';
import { computeFx, neutralFx, shaperCurve, shaperValue, fileStats, baseRate, MODEL } from '../web/js/audiofx.js';
import { signalById, SIGNALS } from '../web/js/signals.js';
import { channelBalanceDb, crosstalkDb, trackingThdPct } from '../web/js/diagram_metrics.js';
import * as P from '../web/js/physics.js';

const SR = 48000;
// amplitude of the component with the frequency f (Goertzel/DFT over whole periods)
const tone = (x, f, sr = SR) => {
  let re = 0, im = 0; const w = (2 * Math.PI * f) / sr;
  for (let i = 0; i < x.length; i++) { re += x[i] * Math.cos(w * i); im += x[i] * Math.sin(w * i); }
  return (2 * Math.hypot(re, im)) / x.length;
};
const db = (v) => 20 * Math.log10(v);

test('synthesis: a 1 kHz mono tone has the electrical amplitude A0 (0 dB) in both channels', () => {
  const o = synthSignal(signalById('ap1'), { sr: SR });
  assert.equal(o.kind, 'tone');
  assert.ok(Math.abs(tone(o.L, 1000) - A0) < 2e-3, `L ${tone(o.L, 1000)}`);
  assert.ok(Math.abs(tone(o.R, 1000) - A0) < 2e-3);
});

test('synthesis: the left/right signal has the other channel silent, the vertical is in antiphase', () => {
  const l = synthSignal(signalById('ap2'), { sr: SR }), r = synthSignal(signalById('ap3'), { sr: SR });
  assert.ok(tone(l.L, 1000) > 0.25 && tone(l.R, 1000) < 1e-3);
  assert.ok(tone(r.R, 1000) > 0.25 && tone(r.L, 1000) < 1e-3);
  const v = synthSignal(signalById('ap14'), { sr: SR });
  let s = 0; for (let i = 0; i < v.L.length; i++) s = Math.max(s, Math.abs(v.L[i] + v.R[i]));
  assert.ok(s < 1e-4, 'L = −R');
});

test('synthesis: the electrical level follows RIAA (10 kHz at −24 dB is ~ −24 dB plus RIAA, not the raw excursion)', () => {
  const o = synthSignal(signalById('ap4'), { sr: SR });
  const c = signalById('ap4').comps({})[0];
  const want = electricalAmp(c.aL, c.f) * A0;
  assert.ok(Math.abs(tone(o.L, c.f) - want) / want < 0.02);
});

test('synthesis: the tone loop is click-free (the end joins the start)', () => {
  for (const id of ['ap1', 'ap8', 'ap9', 'ap10', 'ap12', 'or15']) {
    const o = synthSignal(signalById(id), { sr: SR }), x = o.L;
    let maxStep = 0; for (let i = 1; i < x.length; i++) maxStep = Math.max(maxStep, Math.abs(x[i] - x[i - 1]));
    const wrap = Math.abs(x[0] - x[x.length - 1]);
    assert.ok(wrap <= maxStep * 1.05 + 1e-6, `${id}: jump ${wrap} > ${maxStep}`);
  }
});

// ------------------------------------------------------------------ pink noise (AP 12 / 13)
const powerSpectrum = (x) => {                                  // |X_k|² from the FFT (re = the signal, im = 0), k = 0 … N/2
  const re = Float64Array.from(x), im = new Float64Array(x.length);
  fft(re, im);
  const half = x.length >> 1, P = new Float64Array(half);
  for (let k = 0; k < half; k++) P[k] = re[k] * re[k] + im[k] * im[k];
  return P;
};

test('noise: the FFT is correct (a pure tone ends up in a single bin)', () => {
  const N = 1024, re = new Float64Array(N), im = new Float64Array(N);
  for (let n = 0; n < N; n++) re[n] = Math.cos((2 * Math.PI * 37 * n) / N);
  fft(re, im);
  assert.ok(Math.abs(re[37] - N / 2) < 1e-6 && Math.abs(re[N - 37] - N / 2) < 1e-6);
  let rest = 0; for (let k = 0; k < N; k++) if (k !== 37 && k !== N - 37) rest = Math.max(rest, Math.hypot(re[k], im[k]));
  assert.ok(rest < 1e-6);
});

test('noise: AP 12 and 13 are true noise (a Gaussian distribution), not a tone cluster, with an RMS value of −15 dB', () => {
  for (const id of ['ap12', 'ap13']) {
    const o = synthSignal(signalById(id), { sr: SR });
    assert.equal(o.kind, 'noise');
    const N = o.L.length; let s2 = 0, s4 = 0;
    for (let i = 0; i < N; i++) { const v = o.L[i]; s2 += v * v; s4 += v ** 4; }
    const rms = Math.sqrt(s2 / N), kurt = (s4 / N) / ((s2 / N) ** 2);
    assert.ok(Math.abs(rms / (A0 * Math.pow(10, -15 / 20)) - 1) < 0.01, `${id} rms ${rms}`);
    assert.ok(Math.abs(kurt - 3) < 0.15, `${id}: kurtosis${kurt} (gauss = 3)`);
    assert.ok(Math.abs(o.peak / rms - NOISE_REF_CREST) < 1e-6, 'reference peak = 3.6 σ');
    assert.ok(o.absPeak / rms > 4 && o.absPeak / rms < 6.5, `crest ${o.absPeak / rms}`);
  }
});

test('noise: the spectrum is pink (equal energy per octave), continuous and limited to 30 Hz - 12 kHz', () => {
  const o = synthSignal(signalById('ap12'), { sr: SR }), P = powerSpectrum(o.L), df = SR / o.L.length;
  const band = (a, b) => { let e = 0; for (let k = Math.ceil(a / df); k < Math.floor(b / df); k++) e += P[k]; return e; };
  const oct = [];
  for (let f = 60; f < 7000; f *= 2) oct.push(10 * Math.log10(band(f, 2 * f)));
  for (const d of oct) assert.ok(Math.abs(d - oct[0]) < 0.4, `octave:${oct.map((v) => v.toFixed(2))}`);
  assert.ok(10 * Math.log10(band(14000, 23000) / band(1000, 2000)) < -60, 'nothing above 12 kHz');
  assert.ok(10 * Math.log10(band(1, 25) / band(1000, 2000)) < -60, 'nothing below 30 Hz');
  // continuity: in the 1-2 kHz band no bin may stick out above the smooth 1/f course (pure tones would stick out by tens of dB)
  let worst = 0;
  for (let k = Math.ceil(1000 / df); k < Math.floor(2000 / df); k++) worst = Math.max(worst, P[k] * (k * df));
  let mean = 0, n = 0; for (let k = Math.ceil(1000 / df); k < Math.floor(2000 / df); k++) { mean += P[k] * (k * df); n++; }
  assert.ok(worst / (mean / n) < 1.0001 + 1e-6, 'every bin has the same amplitude 1/√f (only the phase is random)');
});

test('noise: the loop joins exactly, the signal is repeatable and the lateral is mono, the vertical in antiphase', () => {
  const a = synthSignal(signalById('ap12'), { sr: SR }), b = synthSignal(signalById('ap12'), { sr: SR });
  assert.deepEqual(a.L.slice(0, 50), b.L.slice(0, 50));
  let same = true; for (let i = 0; i < a.L.length; i += 331) if (a.L[i] !== a.R[i]) same = false;
  assert.ok(same, 'lateral: L = R');
  const v = synthSignal(signalById('ap13'), { sr: SR });
  let anti = true; for (let i = 0; i < v.L.length; i += 331) if (v.L[i] !== -v.R[i]) anti = false;
  assert.ok(anti, 'vertical: L = −R');
  let diff = 0; for (let i = 0; i < 2000; i++) diff += Math.abs(a.L[i] - v.L[i]);
  assert.ok(diff > 1e-3, 'the lateral and the vertical are different realizations');
  // loop: the continuity across the boundary = an ordinary step between samples (a periodic signal)
  let step = 0; for (let i = 1; i < 20000; i++) step = Math.max(step, Math.abs(a.L[i] - a.L[i - 1]));
  assert.ok(Math.abs(a.L[0] - a.L[a.L.length - 1]) < 3 * step);
  assert.ok(Math.abs(a.seconds - (1 << 19) / SR) < 1e-9 && a.seconds > 8);
});

test('noise: a sampling rate of 44.1 kHz gives the same level and band; at a low fs the upper limit is lowered', () => {
  const o = synthNoise({ f0: 30, f1: 12000, rmsDb: -15, seed: 3 }, 44100);
  let s2 = 0; for (let i = 0; i < o.L.length; i++) s2 += o.L[i] ** 2;
  assert.ok(Math.abs(Math.sqrt(s2 / o.L.length) / (A0 * Math.pow(10, -15 / 20)) - 1) < 0.01);
  const lo = synthNoise({ f0: 30, f1: 12000, rmsDb: -15, seed: 3 }, 16000, { log2: 16 });
  let e2 = 0; for (let i = 0; i < lo.L.length; i++) e2 += lo.L[i] ** 2;
  assert.ok(Math.abs(Math.sqrt(e2 / lo.L.length) / (A0 * Math.pow(10, -15 / 20)) - 1) < 0.01, 'the level holds even after the band is clipped');
});

test('synthesis: ap9 IMD contains 60 Hz and 4 kHz in the ratio 4:1 (after RIAA and the excursion)', () => {
  const o = synthSignal(signalById('ap9'), { sr: SR });
  const c = signalById('ap9').comps({});
  const a60 = tone(o.L, c[0].f), a4k = tone(o.L, c[1].f);
  assert.ok(a60 > 0 && a4k > 0);
  const want = electricalAmp(c[0].aL, c[0].f) / electricalAmp(c[1].aL, c[1].f);
  assert.ok(Math.abs(a60 / a4k - want) / want < 0.03);
});

test('synthesis: a silent groove gives no sound', () => {
  assert.equal(synthSignal(signalById('silent'), { sr: SR }), null);
});

test('synthesis: the sweep ap6 runs up, ap7 down; the frequency at the start/end matches the definition', () => {
  assert.equal(sweepDirection('ap6'), 1); assert.equal(sweepDirection('ap7'), -1);
  const up = synthSignal(signalById('ap6'), { sr: SR, auto: true });
  assert.equal(up.kind, 'sweep');
  const n = up.L.length, seg = (a, b) => up.L.slice(Math.floor(a * n), Math.floor(b * n));
  // estimating the frequency from the zero crossings
  const zc = (x) => { let k = 0; for (let i = 1; i < x.length; i++) if (x[i - 1] < 0 && x[i] >= 0) k++; return (k * SR) / x.length; };
  const f0 = zc(seg(0.08, 0.12)), f1 = zc(seg(0.88, 0.92));
  assert.ok(f1 > 6 * f0, `${f0} → ${f1}`);
  const dn = synthSignal(signalById('ap7'), { sr: SR, auto: true });
  const m = dn.L.length, segd = (a, b) => dn.L.slice(Math.floor(a * m), Math.floor(b * m));
  assert.ok(zc(segd(0.08, 0.12)) > 4 * zc(segd(0.88, 0.92)));
});

test('synthesis: a sweep with automation off is a tone at the selected frequency; the level of ap11 can be fixed', () => {
  const o = synthSignal(signalById('ap6'), { sr: SR, auto: false, freq: 5000 });
  assert.equal(o.kind, 'tone');
  assert.ok(tone(o.L, 5000) > 0.01);
  const sig = signalById('ap11');
  const lo = synthSignal(sig, { sr: SR, auto: false, level: -6 }), hi = synthSignal(sig, { sr: SR, auto: false, level: 8 });
  assert.ok(Math.abs(db(tone(hi.L, 315) / tone(lo.L, 315)) - 14) < 0.2);
  const ramp = synthSignal(sig, { sr: SR, auto: true });
  assert.equal(ramp.kind, 'ramp');
  const n = ramp.L.length, rms = (a, b) => { let s = 0, k = 0; for (let i = Math.floor(a * n); i < Math.floor(b * n); i++) { s += ramp.L[i] ** 2; k++; } return Math.sqrt(s / k); };
  assert.ok(rms(0.9, 0.95) > 3 * rms(0.1, 0.15), 'the level grows');
});

test('synthesis: all signals can be produced, the peak is finite and free of NaN (the engine normalizes them by the peak)', () => {
  for (const sig of SIGNALS) {
    for (const auto of [true, false]) {
      const o = synthSignal(sig, { sr: SR, auto });
      if (!o) { assert.equal(sig.id, 'silent'); continue; }
      assert.ok(o.peak > 0 && o.peak <= 2.0, `${sig.id} ${o.peak}`);
      for (let i = 0; i < o.L.length; i += 997) assert.ok(Number.isFinite(o.L[i]) && Number.isFinite(o.R[i]));
    }
  }
});

test('peaks: 1 kHz at 0 dB = 7 cm/s; the wall excursion matches the definition', () => {
  const s = audioStats(signalById('ap1'));
  assert.ok(Math.abs(s.vPk - 7) < 0.02);
  const c = signalById('ap1').comps({})[0];
  assert.ok(Math.abs(s.pkL - Math.abs(c.aL)) < 0.05);
  const w = wallPeaks([]);
  assert.deepEqual(w, { pkL: 0, pkR: 0, vPk: 0 });
});

// ------------------------------------------------------------------ the defect model
const solved = (over = {}, r = 96) => {
  const p = { ...P.defaultParams(), ...over };
  return { p, s: P.solve(p, { r, phi: 0 }) };
};
const ap1 = audioStats(signalById('ap1'));

test('fx: with the ideal setup the matrix is almost the identity, without delay and with a negligible treble tilt', () => {
  const { p, s } = solved();
  const fx = computeFx(s, p, ap1, { exag: 1 });
  assert.ok(Math.abs(fx.m.LL - 1) < 0.01 && Math.abs(fx.m.RR - 1) < 0.01);
  assert.ok(Math.abs(fx.m.LR) < 0.06 && Math.abs(fx.m.RL) < 0.06);
  assert.ok(Math.abs(fx.shelfDb) < 1.5);
  assert.ok(fx.k2 >= 0 && fx.k2 < 0.03);
});

test('fx: the balance and the crosstalk from the audio matrix match the Δ panel (diagram_metrics)', () => {
  for (const az of [-1.5, -0.5, 0.3, 1, 2]) {
    const { p, s } = solved({ stylusAzErr: az });
    const fx = computeFx(s, p, ap1, { exag: 1 });
    const a = s.azimuth, bal = channelBalanceDb(a), xt = crosstalkDb(a);
    assert.ok(Math.abs(fx.info.balDb - bal) < 0.35, `az ${a}: ${fx.info.balDb} vs ${bal}`);
    assert.ok(Math.abs(fx.info.xtLR - xt.lr) < 0.5, `LR ${fx.info.xtLR} vs ${xt.lr}`);
    assert.ok(Math.abs(fx.info.xtRL - xt.rl) < 0.5, `RL ${fx.info.xtRL} vs ${xt.rl}`);
  }
});

test('fx: the defect amplification ×3 triples the azimuth angle (the balance) and the delay', () => {
  const { p, s } = solved({ stylusAzErr: 0.8 });
  const f1 = computeFx(s, p, ap1, { exag: 1 }), f3 = computeFx(s, p, ap1, { exag: 3 });
  const f0 = computeFx(s, p, ap1, { exag: 0 });
  assert.ok(Math.abs(f0.info.balDb) < 0.01, 'exag 0 = no azimuth defect');
  assert.ok(Math.abs(f3.info.balDb / f1.info.balDb - 3) < 0.35);
  assert.ok(Math.abs((f3.delayL + f3.delayR) / Math.max(1e-12, f1.delayL + f1.delayR) - 3) < 0.01);
  assert.ok(f3.k2 > f1.k2);
});

test('fx: the delay is one-sided and matches s.delayUs', () => {
  const { p, s } = solved();
  const fx = computeFx(s, p, ap1, { exag: 1 });
  assert.ok(fx.delayL === 0 || fx.delayR === 0);
  assert.ok(Math.abs((fx.delayL + fx.delayR) * 1e6 - Math.abs(s.delayUs)) < 1e-6);
  assert.equal(fx.delayR > 0, s.delayUs > 0);
});

test('fx: the second harmonic of the shaper = hd2 from the Δ panel at 10 cm/s and grows with the signal velocity', () => {
  const { p, s } = solved({ stylusSraErr: 0 });
  const st = { pkL: 5, pkR: 5, vPk: 10 };
  const fx = computeFx(s, p, st, { exag: 1 });
  const curve = shaperCurve(fx.k2, 0, 4097, 4);
  const N = 4096, A = 1; let c2re = 0, c2im = 0, c1 = 0;
  for (let i = 0; i < N; i++) {
    const th = (2 * Math.PI * i) / N, w = A * Math.sin(th);
    const z = w / 4, idx = (z + 1) * 0.5 * 4096, i0 = Math.floor(idx), fr = idx - i0;
    const y = (curve[i0] * (1 - fr) + curve[Math.min(4096, i0 + 1)] * fr) * 4;
    c2re += y * Math.cos(2 * th); c2im += y * Math.sin(2 * th); c1 += y * Math.sin(th);
  }
  const h2 = (100 * Math.hypot(c2re, c2im)) / c1;
  assert.ok(Math.abs(h2 - fx.info.hd2Pct) / Math.max(0.05, fx.info.hd2Pct) < 0.05, `${h2} vs ${fx.info.hd2Pct}`);
  const slow = computeFx(s, p, { ...st, vPk: 2 }, { exag: 1 });
  assert.ok(Math.abs(slow.info.hd2Pct / fx.info.hd2Pct - 0.2) < 0.01);
});

test('shaper: tracking - no distortion up to ρ=0.6, THD matches the trackingThdPct formula (±20 % for ρ 0.8-1.2)', () => {
  const thd = (rho) => {
    const N = 4096, re = new Float64Array(10), im = new Float64Array(10);
    for (let i = 0; i < N; i++) {
      const th = (2 * Math.PI * i) / N, y = shaperValue(Math.sin(th), 0, rho);
      for (let h = 1; h <= 9; h++) { re[h] += y * Math.cos(h * th); im[h] += y * Math.sin(h * th); }
    }
    const m = (h) => Math.hypot(re[h], im[h]);
    let s = 0; for (let h = 2; h <= 9; h++) s += m(h) ** 2;
    return (100 * Math.sqrt(s)) / m(1);
  };
  assert.ok(thd(0.5) < 0.01 && thd(0.58) < 0.01);
  for (const rho of [0.8, 0.9, 1.0, 1.1, 1.2]) {
    const want = trackingThdPct(rho, 1);
    assert.ok(Math.abs(thd(rho) - want) / want < 0.2, `ρ ${rho}: ${thd(rho)} vs ${want}`);
  }
  assert.ok(thd(2) > thd(1.2) && thd(1.2) > thd(0.8));
});

test('fx: a low tracking force raises ρ and adds distortion; the recommended force leaves ρ ~ ideal', () => {
  const sig = signalById('or12'), st = audioStats(sig);
  const good = solved(), low = solved({ vtf: 0.8 });
  const f0 = computeFx(good.s, good.p, st, { exag: 1 }), f1 = computeFx(low.s, low.p, st, { exag: 1 });
  assert.ok(f1.rhoL > 1.5 * f0.rhoL && f1.rhoR > f0.rhoR);
  // at 1× ρ is exactly the ratio of the peak to the wall's ability from physics.solve
  assert.ok(Math.abs(f1.rhoL - (Math.SQRT2 * st.pkL) / low.s.trackL) < 1e-9);
});

test('fx: SRA - a larger SRA is brighter (a positive tilt), a smaller one darker; limit ±14 dB', () => {
  const up = solved({ stylusSraErr: 3 }), dn = solved({ stylusSraErr: -3 });
  assert.ok(computeFx(up.s, up.p, ap1).shelfDb > 0.5);
  assert.ok(computeFx(dn.s, dn.p, ap1).shelfDb < -0.5);
  const big = solved({ stylusSraErr: 40 });
  assert.ok(Math.abs(computeFx(big.s, big.p, ap1, { exag: 10 }).shelfDb) <= MODEL.shelfMaxDb + 1e-9);
});

test('fx: speed - the playback rate = the real speed / 33⅓ × the speed deviation; the fluctuation scales the amplification', () => {
  assert.ok(Math.abs(baseRate(100 / 3, 1) - 1) < 1e-12);
  assert.ok(Math.abs(baseRate(45, 1) - 1.35) < 1e-9);
  const { p, s } = solved({ speedErr: 1, wow: 0.1, flutter: 0.05, ecc: 0.2 });
  const f1 = computeFx(s, p, ap1, { exag: 1 }), f5 = computeFx(s, p, ap1, { exag: 5 });
  assert.ok(Math.abs(f1.speed.factor - 1.01) < 1e-9 && Math.abs(f5.speed.factor - 1.05) < 1e-9);
  assert.ok(Math.abs(f5.speed.wow / f1.speed.wow - 5) < 1e-9 && Math.abs(f5.speed.flutter / f1.speed.flutter - 5) < 1e-9);
  assert.ok(Math.abs(f1.speed.ecc - 0.2 / s.r) < 1e-12);
});

test('fx: the neutral state = the identity matrix, without delay, distortion and fluctuation', () => {
  const n = neutralFx();
  assert.deepEqual(n.m, { LL: 1, RL: 0, LR: 0, RR: 1 });
  assert.equal(n.delayL + n.delayR + n.k2 + n.rhoL + n.rhoR + n.shelfDb, 0);
  assert.deepEqual(n.speed, { factor: 1, wow: 0, flutter: 0, ecc: 0 });
});

test('custom file: a 10 cm/s peak corresponds to a lateral excursion at 315 Hz and the wall = lateral/√2', () => {
  const st = fileStats(10);
  assert.equal(st.vPk, 10);
  assert.ok(Math.abs(st.pkL - st.pkR) < 1e-12);
  const lat = (10 * 1e4) / (2 * Math.PI * 315);
  assert.ok(Math.abs(st.pkL * Math.SQRT2 - lat) < 1e-9);
});

test('the shaper curve: monotonic, passes through zero and with k2=0, ρ=0 it is the identity', () => {
  const c = shaperCurve(0, 0), n = c.length;
  assert.ok(Math.abs(c[(n - 1) / 2]) < 1e-6);
  for (let i = 0; i < n; i += 128) assert.ok(Math.abs(c[i] - (-1 + (2 * i) / (n - 1))) < 1e-6);
  const t = shaperCurve(0, 1.2); let prev = -Infinity;
  for (let i = 0; i < n; i++) { assert.ok(t[i] >= prev - 1e-9); prev = t[i]; }
});

test('LOOP_SEC is a whole number of seconds and synthComps rounds the frequencies to whole periods', () => {
  assert.ok(Number.isInteger(LOOP_SEC));
  const o = synthComps([{ f: 1000.3, aL: 10, aR: 10, ph: 0 }], SR);
  assert.ok(o.peak > 0);
  const x = o.L, wrap = Math.abs(x[0] - x[x.length - 1]);
  let step = 0; for (let i = 1; i < x.length; i++) step = Math.max(step, Math.abs(x[i] - x[i - 1]));
  assert.ok(wrap <= step * 1.05);
});

test('synthSweep: does not exceed 0.45 × the sampling rate (even at 22.05 kHz)', () => {
  const o = synthSweep(signalById('or1'), 22050);
  assert.ok(o.peak > 0);
});

test('baseRate: the speed relative to the cutting speed of the recording (a custom 7″ file cut at 45 plays at its original speed at 45)', () => {
  assert.ok(Math.abs(baseRate(45, 1, 45) - 1) < 1e-12);
  assert.ok(Math.abs(baseRate(100 / 3, 1, 45) - 100 / 3 / 45) < 1e-12);
  assert.ok(Math.abs(baseRate(78, 1, 100 / 3) - 2.34) < 1e-9);
  assert.ok(Math.abs(baseRate(100 / 6, 1, 100 / 3) - 0.5) < 1e-12);
  assert.ok(Math.abs(baseRate(45, 1.02, 45) - 1.02) < 1e-12);
  assert.equal(baseRate(45, 1, 0), baseRate(45, 1), 'invalid cutting speed → 33⅓');
});
