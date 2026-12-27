// The sound in sim3d: the controls (mute, volume, the Original / With defects mode, the defect gain, a custom file) and the connection
// of the simulation to the sound engine. The sound is computed (audiosynth.js → audiofx.js → audioengine.js); there are no recordings.
//
// The main loop calls update(...) in every frame. The AudioContext is created only when the sound is first turned on (the browser rule);
// the sound is muted by default and the mute state is not remembered.
import { AudioEngine } from './audioengine.js';
import { synthSignal, audioStats, isSweep, hasLevelRamp } from './audiosynth.js';
import { computeFx, neutralFx, fileStats, baseRate } from './audiofx.js';
import { fromAudioBuffer } from './filesignal.js';
import { synthDrop } from './audiodrop.js';
import { t as tl, decLoc } from './i18n.js';

const KEY = 'vsa3d.audio';
const DEFAULTS = { volume: 0.6, mode: 'defects', exag: 3, autoSweep: true, normalize: true, loop: true, cut: 10 };
const TARGET_PEAK = 0.5;                              // the peak after the loudness equalisation (before the volume)
const MAX_FILE_MB = 200, MAX_FILE_SEC = 1800;
const SYNC_TOL = 0.35;                                // by how much the sound may drift from the stylus position on the record [s] before it is set again
const MAX_BOUNCE_SOUNDS = 4;
const fmtN = (v, d = 1, sign = false) => `${sign && v > 0 ? '+' : ''}${decLoc(v.toFixed(d))}`.replace('-', '−');

const loadPrefs = () => {
  try { const o = JSON.parse(localStorage.getItem(KEY) || 'null'); return { ...DEFAULTS, ...(o && typeof o === 'object' ? o : {}) }; } catch { return { ...DEFAULTS }; }
};

export class AudioController {
  constructor(doc = document, host = {}) {
    this.d = doc; this.host = host;
    this.$ = (s) => doc.querySelector(s);
    this.prefs = loadPrefs();
    this.muted = true;
    this.ctx = null; this.eng = null;
    this.cutRpm = 100 / 3;                            // the speed for which a custom file is “cut” (at which it sounds at the original speed); 33⅓ by default
    this.source = 'track';                            // 'track' | 'file'
    this.file = null;                                 // { name, buffer, peak, dur }
    this.cache = new Map();                           // key → { buffer, peak, kind }
    this.statCache = new Map();
    this.curKey = null; this.lastCtxT = 0;
    this.fpos = 0; this.fposT = 0;                    // the position in the file [s] and the AudioContext time when it applied
    this.prev = null; this.dropSeed = 0; this.bounceSounds = 0; this.dropInfo = null;
    this.wasAudible = false; this.modeAt = -1; this.lastFx = null; this.lastUpdate = 0; this.infoAt = 0; this.status = '';
    this.lastKey = ''; this.suspendTimer = 0;
    this.wire();
    this.syncUi();
    setInterval(() => { if (this.eng && this.eng.playing && performance.now() - this.lastUpdate > 500) this.stopOutput(); }, 250);
    doc.addEventListener('visibilitychange', () => { if (doc.hidden) this.stopOutput(); });
  }

  // ---------------------------------------------------------------- controls
  save() { try { localStorage.setItem(KEY, JSON.stringify(this.prefs)); } catch { /* private mode */ } }

  wire() {
    const $ = this.$, pr = this.prefs;
    $('#btnMute').addEventListener('click', () => this.setMuted(!this.muted));
    $('#audVol').addEventListener('input', (e) => { pr.volume = Number(e.target.value) / 100; this.save(); });
    $('#audMode').addEventListener('change', (e) => { pr.mode = e.target.value; this.save(); this.modeAt = this.ctx ? this.ctx.currentTime : -1; this.syncUi(); });
    $('#audExag').addEventListener('change', (e) => { pr.exag = Number(e.target.value); this.save(); });
    $('#btnAudMore').addEventListener('click', () => this.togglePanel());
    $('#audPanelClose').addEventListener('click', () => this.togglePanel(false));
    $('#audAuto').addEventListener('change', (e) => { pr.autoSweep = e.target.checked; this.save(); });
    $('#audNorm').addEventListener('change', (e) => { pr.normalize = e.target.checked; this.save(); });
    $('#audLoop').addEventListener('change', (e) => { pr.loop = e.target.checked; this.save(); });
    $('#audCut').addEventListener('change', (e) => {
      const v = Math.min(30, Math.max(1, Number(e.target.value) || 10)); pr.cut = v; e.target.value = v; this.save();
      if (this.file) { this.file.sig.setVCut(v); this.host.onCut?.(); }               // the groove excursion from the velocity - it is redrawn according to it
    });
    for (const r of this.d.querySelectorAll('input[name=audSrc]')) r.addEventListener('change', (e) => { if (e.target.checked) this.setSource(e.target.value); });
    $('#audCutRpm').addEventListener('change', (e) => { this.cutRpm = Number(e.target.value) || 100 / 3; this.curKey = null; this.host.onCutRpm?.(this.cutRpm); });
    $('#audPick').addEventListener('click', () => $('#audFile').click());
    $('#audFile').addEventListener('change', (e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) this.loadFile(f); });
    $('#audClear').addEventListener('click', () => this.clearFile());
    this.d.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#audPanel').hidden) this.togglePanel(false); });
    this.d.addEventListener('pointerdown', (e) => {
      const pn = $('#audPanel');
      if (!pn.hidden && !pn.contains(e.target) && !$('#btnAudMore').contains(e.target)) this.togglePanel(false);
    });
  }

  syncUi() {
    const $ = this.$, pr = this.prefs;
    $('#btnMute').textContent = this.muted ? tl('🔇 Sound') : tl('🔊 Sound');
    $('#btnMute').classList.toggle('active', !this.muted);
    $('#btnMute').title = this.muted ? tl('Sound is off (default). Click to turn on the sound generated from the selected track.') : tl('Click to mute');
    $('#audVol').value = String(Math.round(pr.volume * 100));
    $('#audMode').value = pr.mode;
    $('#audExag').value = String(pr.exag);
    $('#audExag').disabled = pr.mode !== 'defects';
    $('#audAuto').checked = pr.autoSweep; $('#audNorm').checked = pr.normalize; $('#audLoop').checked = pr.loop; $('#audCut').value = String(pr.cut);
    const hasFile = !!this.file;
    this.d.querySelector('input[name=audSrc][value=file]').disabled = !hasFile;
    this.d.querySelector('input[name=audSrc][value=track]').checked = this.source === 'track';
    this.d.querySelector('input[name=audSrc][value=file]').checked = this.source === 'file';
    $('#audCutRpm').value = [...$('#audCutRpm').options].find((o) => Math.abs(Number(o.value) - this.cutRpm) < 0.01)?.value ?? '33.333';
    $('#audClear').disabled = !hasFile;
    $('#audLoop').disabled = hasFile && this.source === 'file';                // a custom record plays once (from the stylus position)
    $('#audFileInfo').textContent = hasFile ? `${this.file.name} · ${Math.floor(this.file.dur / 60)}:${String(Math.floor(this.file.dur % 60)).padStart(2, '0')}` : tl('no file');
  }

  togglePanel(show) {
    const pn = this.$('#audPanel');
    const want = show ?? pn.hidden;
    pn.hidden = !want;
    this.$('#btnAudMore').classList.toggle('active', want);
    if (want) {
      const b = this.$('#btnAudMore').getBoundingClientRect();
      pn.style.left = `${Math.max(6, Math.min(window.innerWidth - pn.offsetWidth - 6, b.right - pn.offsetWidth))}px`;
      if (b.top < window.innerHeight / 2) { pn.style.top = `${b.bottom + 6}px`; pn.style.bottom = 'auto'; }          // the button in the top bar: the panel opens below it
      else { pn.style.top = 'auto'; pn.style.bottom = `${Math.max(6, window.innerHeight - b.top + 6)}px`; }
    }
  }

  ensureCtx() {
    if (this.ctx) return true;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) { this.setStatus(tl('This browser does not support WebAudio.')); return false; }
    this.ctx = new AC({ latencyHint: 'interactive' });
    this.eng = new AudioEngine(this.ctx);
    this.lastCtxT = this.ctx.currentTime;
    return true;
  }

  async setMuted(m) {
    if (!m) {
      if (!this.ensureCtx()) return;
      clearTimeout(this.suspendTimer);
      try { await this.ctx.resume(); } catch { /* the browser refused */ }
    }
    this.muted = m;
    this.syncUi();
    if (m && this.ctx) {
      this.eng.setMaster(0, 0.02);
      this.stopOutput();
      clearTimeout(this.suspendTimer);
      this.suspendTimer = setTimeout(() => { if (this.muted) this.ctx.suspend().catch(() => {}); }, 400);
    }
    this.host.onChange?.();
  }

  setSource(s, notify = true) {
    if (s === 'file' && !this.file) return;
    const changed = s !== this.source;
    this.source = s;
    this.curKey = null;
    if (this.eng) this.eng.stopSources(0.05);
    this.syncUi();
    if (notify && changed) this.host.onSource?.(s);
  }

  stopOutput() {
    if (!this.eng) return;
    this.eng.stopSources(0.06);
    this.eng.stopShots(0.06);
    this.curKey = null;
  }

  setStatus(t) { this.status = t; const n = this.$('#audFileInfo'); if (n && t) n.textContent = t; }

  // ---------------------------------------------------------------- a custom file
  async loadFile(f) {
    if (f.size > MAX_FILE_MB * 1048576) { this.setStatus(tl('The file is too large (over {0} MB).', MAX_FILE_MB)); return; }
    if (!this.ensureCtx()) return;
    this.setStatus(tl('Loading {0} …', f.name));
    try {
      const ab = await f.arrayBuffer();
      const buffer = await this.ctx.decodeAudioData(ab);
      if (buffer.duration > MAX_FILE_SEC) { this.setStatus(tl('The file is too long (over {0} min).', MAX_FILE_SEC / 60)); return; }
      const sig = fromAudioBuffer(buffer, { vCut: this.prefs.cut, name: f.name });
      await sig.analyze((x) => this.setStatus(tl('Analysing {0} … {1} %', f.name, Math.round(100 * x))));
      this.file = { name: f.name, buffer, peak: sig.peak, dur: buffer.duration, sig };
      this.fpos = 0; this.curKey = null;
      if (this.muted) this.setMuted(false);                // a loaded custom track should sound at once (without waiting for the Sound button)
      this.setSource('file', false);
      this.host.onFile?.(this.file);
    } catch (e) {
      this.setStatus(tl('Could not load the file ({0}). Try FLAC, WAV or MP3.', e?.message || tl('unknown format')));
    }
    this.syncUi();
  }

  clearFile() {
    this.stopOutput();
    this.file = null; this.fpos = 0;
    if (this.source === 'file') this.source = 'track';
    this.syncUi();
    this.host.onFile?.(null);
  }

  // the playback position in the file [s] now (the same as what is heard); null when no file is playing
  grooveTime() {
    if (!this.eng || this.muted || !this.eng.current || this.source !== 'file' || !this.file) return null;
    const lat = (this.ctx.outputLatency || 0) + (this.ctx.baseLatency || 0);
    return this.fpos + (this.ctx.currentTime - this.fposT - lat) * this.eng.rate;
  }

  advanceFile() {
    const t = this.ctx.currentTime;
    this.fpos += (t - this.fposT) * this.eng.rate;
    this.fposT = t;
  }

  // ---------------------------------------------------------------- the track source
  trackKey(sig, freq, level) {
    const auto = this.prefs.autoSweep;
    const fk = isSweep(sig) && !auto ? Math.round((freq ?? sig.freq.def) * 10) : '';
    const lk = hasLevelRamp(sig) && !auto ? Math.round(level ?? sig.level.def) : '';
    return `${sig.id}|${this.ctx.sampleRate}|${auto ? 1 : 0}|${fk}|${lk}`;
  }

  trackSound(sig, freq, level) {
    const key = this.trackKey(sig, freq, level);
    let o = this.cache.get(key);
    if (!o) {
      const syn = synthSignal(sig, { freq, level, auto: this.prefs.autoSweep, sr: this.ctx.sampleRate });
      if (!syn) { o = { key, silent: true }; } else {
        const buf = this.ctx.createBuffer(2, syn.L.length, syn.sr);
        buf.copyToChannel(syn.L, 0); buf.copyToChannel(syn.R, 1);
        o = { key, buffer: buf, peak: Math.max(syn.peak, 1e-4), kind: syn.kind, stats: audioStats(sig, { freq, level, auto: this.prefs.autoSweep }) };
      }
      this.cache.set(key, o);
      if (this.cache.size > 24) this.cache.delete(this.cache.keys().next().value);
    }
    return o;
  }

  // ---------------------------------------------------------------- the needle drop
  // It looks for the drop in the change of the arm state between frames (it is also called with the sound muted so that the state does not go stale):
  // the lift is released → the first touch = the drop; further touches while playing = bounces.
  landing(dyn) {
    const pv = this.prev;
    this.prev = { contact: !!dyn.contact, mode: dyn.mode, bounces: dyn.bounces || 0 };
    if (!pv || pv.contact || !dyn.contact || dyn.mode !== 'playing') return null;
    if (pv.mode === 'lowering') { this.bounceSounds = 0; return { strength: 1, speed: dyn.touchSpeed }; }
    if (dyn.bounces > pv.bounces && this.bounceSounds < MAX_BOUNCE_SOUNDS) { this.bounceSounds++; return { strength: 0.5 / this.bounceSounds, speed: Math.max(0.6, dyn.touchSpeed * 0.6) }; }
    return null;
  }

  // the sound of the drop from the simulation values: the resonance and the damping from a needle-drop measurement (or from the ideal model), the impact speed, the lateral deviation
  playDrop(ev, f) {
    const { dyn, p } = f;
    const d = synthDrop({ speed: ev.speed, f0: dyn.f0, f0v: dyn.f0v, zeta: dyn.zeta, offsetUm: p.ndOffsetUm || 0, sr: this.ctx.sampleRate, strength: ev.strength, seed: ++this.dropSeed });
    this.eng.oneShot(d, this.prefs.volume * this.prefs.volume);
    this.dropInfo = { until: performance.now() + 4000, text: tl('touchdown {0} mm/s · resonance {1} Hz, ζ {2}', fmtN(ev.speed, 1), fmtN(d.f, 1), fmtN(d.zeta, 2)) };
  }

  // ---------------------------------------------------------------- one frame
  // f: { sig, freq, level, p, real, dyn, ratio, rpm, paused, spinOn, accel, fileT (the time in the track at the stylus [s]), playS (the track length on the record [s]) }
  update(f) {
    this.lastUpdate = performance.now();
    const { sig, p, real, dyn, ratio, rpm } = f;
    const drop = this.landing(dyn);
    if (!this.eng || this.muted) return;
    const eng = this.eng, ctx = this.ctx, pr = this.prefs;
    if (drop) this.playDrop(drop, f);

    // what should be played
    let snd = null, key = '', stats = null;
    const tF = f.fileT, onFile = this.source === 'file' && !!this.file && Number.isFinite(tF);
    if (onFile) {
      key = `file|${this.file.name}|${this.file.dur}`;
      snd = { buffer: this.file.buffer, peak: this.file.peak, kind: 'file' };
      stats = fileStats(pr.cut);
    } else {
      const o = this.trackSound(sig, f.freq, f.level);
      if (!o.silent) { snd = o; key = o.key; stats = o.stats; }
    }
    const motion = !f.paused && f.spinOn && ratio > 0.02;
    const contact = !!dyn.contact && dyn.mode !== 'raised' && dyn.mode !== 'raising';
    // the file plays only in the track band (the lead-in groove and the run-out are silent) and in real time (not with a slowed-down drop or a fast-forward)
    const inBand = !onFile || (tF >= 0 && tF < Math.min(f.playS ?? this.file.dur, this.file.dur - 0.02));
    const realTime = !onFile || (!(dyn.slow > 1.001) && (f.accel || 1) === 1);
    const audible = !!snd && motion && contact && inBand && realTime;
    this.status = !snd ? (onFile ? '' : tl('silent groove')) : !f.spinOn || ratio <= 0.02 ? tl('platter stopped') : f.paused ? tl('paused') : !contact ? tl('stylus lifted')
      : !inBand ? (tF < 0 ? tl('lead-in groove - the track has not started yet') : tl('run-out groove - the track has ended')) : !realTime ? tl('slowed / accelerated travel - sound muted') : '';

    // the source: starts and stops according to whether the stylus sits in the groove and the platter turns; the file is kept at the stylus position in the track
    if (audible) {
      if (onFile) {
        if (eng.current && this.curKey === key) {
          this.advanceFile();
          if (Math.abs(this.fpos - tF) > SYNC_TOL) this.curKey = null;                 // the sound that is playing has drifted from the stylus position: it is set again
        }
        if (!eng.current || this.curKey !== key) {
          eng.play(snd.buffer, { loop: false, offset: tF, peak: snd.peak });
          this.curKey = key; this.fpos = tF; this.fposT = ctx.currentTime;
        }
      } else if (!eng.current || this.curKey !== key) {
        eng.play(snd.buffer, { loop: true, offset: 0, peak: snd.peak });
        this.curKey = key;
      }
    } else if (eng.current) {
      eng.stopSources(0.06); this.curKey = null;
    }
    this.wasAudible = audible;
    if (!audible) { eng.setMaster(0, 0.03); this.publish(null, this.status); return; }

    // the defects according to the setup
    const defects = pr.mode === 'defects';
    const fx = defects ? computeFx(real, p, stats, { exag: pr.exag, tracking: snd.kind !== 'sweep' }) : neutralFx();
    const now = ctx.currentTime;
    const ducking = this.modeAt >= 0 && now - this.modeAt < 0.06;           // a short mute when the mode is switched (without a pop)
    if (!ducking) { if (this.modeAt >= 0) this.modeAt = -1; eng.applyFx(fx); }
    eng.setPeak(snd.peak);
    eng.setTrim(pr.normalize ? Math.min(40, TARGET_PEAK / snd.peak) : 1);
    eng.setEccHz(rpm / 60);
    eng.setRate(baseRate(rpm, fx.speed.factor, onFile ? this.cutRpm : undefined), fx.speed);        // file: relative to the cutting speed, test LP: relative to 33⅓
    eng.setMaster(ducking ? 0 : pr.volume * pr.volume, ducking ? 0.01 : 0.03);
    this.lastFx = fx;
    this.publish(defects ? fx : null, '');
  }

  publish(fx, status) {
    const now = performance.now();
    if (now - this.infoAt < 250) return;
    this.infoAt = now;
    const n = this.$('#audInfo');
    if (!n) return;
    if (this.dropInfo && this.dropInfo.until > now) { n.textContent = this.dropInfo.text; return; }
    if (status) { n.textContent = status; return; }
    if (!fx) { n.textContent = tl('original - no defects'); return; }
    const i = fx.info;
    n.textContent = tl('L−R {0} dB · crosstalk {1} / {2} dB · 2nd harm. {3} % · ρ {4} · treble {5} dB · Δt {6} µs', fmtN(i.balDb, 1, true), fmtN(i.xtLR, 0), fmtN(i.xtRL, 0), fmtN(i.hd2Pct, 2), i.tracking ? `${fmtN(i.rhoL, 2)} / ${fmtN(i.rhoR, 2)}` : '-', fmtN(i.shelfDb, 1, true), fmtN(i.delayUs, 1, true));
  }
}
