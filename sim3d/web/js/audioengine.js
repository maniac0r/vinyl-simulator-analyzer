// The WebAudio engine of the sim3d sound: the source (a loop of a track or a custom file) → the channel matrix (azimuth) → the delay (zenith)
// → the shaper (distortion, tracking) → the treble tilt (SRA) → the volume. The pitch is controlled by the playback speed of the source
// (the platter rotation, the speed deviation, wow/flutter, eccentricity).
//
// The engine depends neither on the DOM nor on the simulation: it receives `ctx` (an AudioContext or an OfflineAudioContext for tests) and the values from audiofx.js.
import { neutralFx, shaperCurve } from './audiofx.js';

const PRE = 0.25;                                     // the signal peak before the shaper (a ×4 reserve before clipping)
const SHAPER_SCALE = 4;
const mono = (n) => { n.channelCount = 1; n.channelCountMode = 'explicit'; n.channelInterpretation = 'speakers'; return n; };

export class AudioEngine {
  constructor(ctx) {
    this.ctx = ctx;
    this.out = ctx.destination;
    this.sources = [];                                // the active sources {src, gain}
    this.rate = 1;
    this.lfoDepth = { wow: 0, flutter: 0, ecc: 0 };
    this.curveKey = { L: '', R: '' };
    this.apk = 0.3;
    this.fx = neutralFx();
    this.build();
  }

  build() {
    const c = this.ctx;
    const g = (v = 1) => { const n = c.createGain(); n.gain.value = v; return n; };
    this.pre = g(PRE / this.apk);
    this.pre.channelCount = 2; this.pre.channelCountMode = 'explicit'; this.pre.channelInterpretation = 'speakers';   // mono is split into L = R, multichannel into stereo
    this.split = c.createChannelSplitter(2);
    this.pre.connect(this.split);
    this.mLL = mono(g(1)); this.mRL = mono(g(0)); this.mLR = mono(g(0)); this.mRR = mono(g(1));
    this.sumL = mono(g(1)); this.sumR = mono(g(1));
    this.split.connect(this.mLL, 0); this.split.connect(this.mLR, 0);       // L → (L, R)
    this.split.connect(this.mRL, 1); this.split.connect(this.mRR, 1);       // R → (L, R)
    this.mLL.connect(this.sumL); this.mRL.connect(this.sumL);
    this.mLR.connect(this.sumR); this.mRR.connect(this.sumR);
    this.delayL = mono(c.createDelay(0.05)); this.delayR = mono(c.createDelay(0.05));
    this.sumL.connect(this.delayL); this.sumR.connect(this.delayR);
    this.shL = mono(c.createWaveShaper()); this.shR = mono(c.createWaveShaper());
    this.shL.oversample = '4x'; this.shR.oversample = '4x';
    this.delayL.connect(this.shL); this.delayR.connect(this.shR);
    this.postL = mono(g(this.apk / PRE)); this.postR = mono(g(this.apk / PRE));
    this.shL.connect(this.postL); this.shR.connect(this.postR);
    this.merge = c.createChannelMerger(2);
    this.postL.connect(this.merge, 0, 0); this.postR.connect(this.merge, 0, 1);
    this.hp = c.createBiquadFilter(); this.hp.type = 'highpass'; this.hp.frequency.value = 12; this.hp.Q.value = 0.5;
    this.shelf = c.createBiquadFilter(); this.shelf.type = 'highshelf'; this.shelf.frequency.value = 5000; this.shelf.gain.value = 0;
    this.trim = g(1); this.gate = g(1); this.master = g(0);
    // overload protection: linear up to 0.8, soft rounding above that (a DynamicsCompressor would add its own gain and coloration)
    this.limiter = c.createWaveShaper();
    const lc = new Float32Array(2049);
    for (let i = 0; i < lc.length; i++) { const x = -1 + (2 * i) / (lc.length - 1), a = Math.abs(x); lc[i] = a <= 0.8 ? x : Math.sign(x) * (0.8 + 0.2 * Math.tanh((a - 0.8) / 0.2)); }
    this.limiter.curve = lc; this.limiter.oversample = '2x';
    this.merge.connect(this.hp); this.hp.connect(this.shelf); this.shelf.connect(this.trim); this.trim.connect(this.gate); this.gate.connect(this.master);
    this.master.connect(this.limiter); this.limiter.connect(this.out);
    // the pitch variation (wow, flutter, eccentricity): oscillators → gain → the playbackRate of the source
    this.lfos = {};
    for (const [name, hz] of [['wow', 0.555], ['flutter', 11], ['ecc', 0.555]]) {
      const o = c.createOscillator(); o.type = 'sine'; o.frequency.value = hz;
      const gn = g(0); o.connect(gn); o.start();
      this.lfos[name] = { osc: o, gain: gn };
    }
    this.setCurves(0, 0, 0, true);
  }

  // the parameter value: smoothly (setTargetAtTime), immediately in the offline test
  _set(param, v, tc = 0.03) {
    if (!Number.isFinite(v)) return;
    if (tc > 0 && this.ctx.currentTime > 0) param.setTargetAtTime(v, this.ctx.currentTime, tc);
    else param.value = v;
  }

  // ---------------------------------------------------------------- source
  // buffer: AudioBuffer; opts: { loop, offset, key, peak (the peak for the level before the shaper) }
  play(buffer, { loop = true, offset = 0, peak = 0.3, fade = 0.05 } = {}) {
    this.stopSources(fade);
    const c = this.ctx, src = c.createBufferSource();
    src.buffer = buffer; src.loop = loop;
    const gn = c.createGain();
    const t = c.currentTime;
    gn.gain.setValueAtTime(0, t); gn.gain.linearRampToValueAtTime(1, t + fade);
    src.connect(gn); gn.connect(this.pre);
    src.playbackRate.value = this.rate;
    for (const l of Object.values(this.lfos)) l.gain.connect(src.playbackRate);
    this.setPeak(peak);
    src.start(t, Math.max(0, Math.min(offset, Math.max(0, buffer.duration - 0.001))));
    const rec = { src, gain: gn };
    src.onended = () => { this._drop(rec); };
    this.sources.push(rec);
    this.current = rec;
    this.startedAt = t; this.startOffset = offset;
    return rec;
  }

  _drop(rec) {
    try { for (const l of Object.values(this.lfos)) l.gain.disconnect(rec.src.playbackRate); } catch { /* already disconnected */ }
    try { rec.gain.disconnect(); } catch { /* already disconnected */ }
    this.sources = this.sources.filter((x) => x !== rec);
    if (this.current === rec) this.current = null;
  }

  stopSources(fade = 0.05) {
    const t = this.ctx.currentTime;
    for (const rec of this.sources) {
      if (rec.stopping) continue;
      rec.stopping = true;
      try {
        rec.gain.gain.cancelScheduledValues(t);
        rec.gain.gain.setValueAtTime(rec.gain.gain.value, t);
        rec.gain.gain.linearRampToValueAtTime(0, t + fade);
        rec.src.stop(t + fade + 0.01);
      } catch { /* already stopped */ }
    }
    this.current = null;
  }

  get playing() { return !!this.current; }

  // A one-off sound (the needle drop): it bypasses the channel matrix, the shaper and the gate - only through the protection, because it must sound even with a stationary platter.
  // buf: { L, R, sr } or an AudioBuffer; gain: the volume (already after raising the volume to a power)
  oneShot(buf, gain = 1) {
    const c = this.ctx;
    let ab = buf;
    if (!buf.getChannelData) { ab = c.createBuffer(2, buf.L.length, buf.sr); ab.copyToChannel(buf.L, 0); ab.copyToChannel(buf.R, 1); }
    const src = c.createBufferSource(), gn = c.createGain();
    gn.gain.value = gain;
    src.buffer = ab;
    src.connect(gn); gn.connect(this.limiter);
    const rec = { src, gn };
    this.shots = this.shots || [];
    this.shots.push(rec);
    src.onended = () => { try { gn.disconnect(); } catch { /* already disconnected */ } this.shots = this.shots.filter((x) => x !== rec); };
    src.start(c.currentTime);
    return rec;
  }

  stopShots(fade = 0.03) {
    const t = this.ctx.currentTime;
    for (const rec of this.shots || []) {
      try { rec.gn.gain.setValueAtTime(rec.gn.gain.value, t); rec.gn.gain.linearRampToValueAtTime(0, t + fade); rec.src.stop(t + fade + 0.01); } catch { /* already stopped */ }
    }
  }

  // the signal level at the shaper input: the signal peak → PRE, after the shaper back
  setPeak(peak) {
    this.apk = Math.max(1e-4, peak);
    this.pre.gain.value = PRE / this.apk;
    this.postL.gain.value = this.apk / PRE; this.postR.gain.value = this.apk / PRE;
  }

  // ---------------------------------------------------------------- speed (pitch)
  // base = the playback speed (1 = nominal), the variation depths are relative (0.001 = ±0.1 %)
  setRate(base, { wow = 0, flutter = 0, ecc = 0 } = {}, tc = 0.02) {
    this.rate = Math.max(0, base);
    for (const rec of this.sources) this._set(rec.src.playbackRate, this.rate, tc);
    this._set(this.lfos.wow.gain.gain, wow * this.rate, tc);
    this._set(this.lfos.flutter.gain.gain, flutter * this.rate, tc);
    this._set(this.lfos.ecc.gain.gain, ecc * this.rate, tc);
  }
  setEccHz(hz) { this.lfos.ecc.osc.frequency.value = Math.max(0.01, hz); }

  // ---------------------------------------------------------------- defects
  setCurves(k2, rhoL, rhoR, force = false) {
    // the curve is rebuilt only when it changes by more than ~2 % (frequent replacement of the curve would crackle with animated parameters)
    const q = (x, st) => Math.round(x / st);
    const key = (x) => `${q(k2, 0.0005)}|${q(x, 0.02)}`;
    if (force || this.curveKey.L !== key(rhoL)) { this.shL.curve = shaperCurve(k2, rhoL, 4097, SHAPER_SCALE); this.curveKey.L = key(rhoL); }
    if (force || this.curveKey.R !== key(rhoR)) { this.shR.curve = shaperCurve(k2, rhoR, 4097, SHAPER_SCALE); this.curveKey.R = key(rhoR); }
  }

  applyFx(fx, tc = 0.03) {
    this.fx = fx;
    this._set(this.mLL.gain, fx.m.LL, tc); this._set(this.mRL.gain, fx.m.RL, tc);
    this._set(this.mLR.gain, fx.m.LR, tc); this._set(this.mRR.gain, fx.m.RR, tc);
    this._set(this.delayL.delayTime, Math.min(0.049, fx.delayL), tc); this._set(this.delayR.delayTime, Math.min(0.049, fx.delayR), tc);
    this.setCurves(fx.k2, fx.rhoL, fx.rhoR);
    this._set(this.shelf.gain, fx.shelfDb, tc); this._set(this.shelf.frequency, fx.shelfHz, tc);
  }

  // ---------------------------------------------------------------- output
  setGate(g, tc = 0.03) { this._set(this.gate.gain, g, tc); }
  setTrim(v, tc = 0.05) { this._set(this.trim.gain, v, tc); }
  setMaster(v, tc = 0.03) { this._set(this.master.gain, v, tc); }

  dispose() {
    this.stopSources(0.01);
    this.stopShots(0.01);
    for (const l of Object.values(this.lfos)) { try { l.osc.stop(); } catch { /* already stopped */ } }
    try { this.master.disconnect(); this.limiter.disconnect(); } catch { /* already disconnected */ }
  }
}
