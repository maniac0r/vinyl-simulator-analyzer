// The historical measurements of the calibrator (history.json) → a summary and the transfer to the 3D model parameters.
import * as P from './physics.js';
import { t as tl } from './i18n.js';

const num = (v) => typeof v === 'number' && Number.isFinite(v);
const median = (a) => { const s = [...a].sort((x, y) => x - y); const n = s.length; return n ? (s[(n - 1) >> 1] + s[n >> 1]) / 2 : NaN; };
const range = (a) => (a.length ? { min: Math.min(...a), max: Math.max(...a), med: median(a), n: a.length } : null);
const PASS_BAD_PCT = 3.0;                       // as in the calibrator: < 3 % of distorted frames = clean
const LP_NAME = { ap: 'AP Ultimate', ortofon: 'Ortofon' };

export function parseVtf(text) {
  const m = /vtf[\s_\-]*(?:lower[\s_\-]*to[\s_\-]*)?[:=]?\s*(\d[.,]\d{1,3})\s*g?/i.exec(text || '');
  if (!m) return null;
  const v = parseFloat(m[1].replace(',', '.'));
  return v >= 0.5 && v <= 3.5 ? v : null;
}

// One “measurement” = all the tracks from one recording file.
export function buildMeasurements(records) {
  const map = new Map();
  for (const r of records) {
    const k = r.file || r.ts.slice(0, 16);
    if (!map.has(k)) map.set(k, []);
    map.get(k).push(r);
  }
  const out = [];
  for (const [file, recs] of map) {
    // when the same file is analysed repeatedly, the last record of each track applies
    const last = new Map();
    for (const r of recs.sort((a, b) => a.ts.localeCompare(b.ts))) last.set(`${r.track}|${r.side || ''}`, r);
    const list = [...last.values()];
    const ts = list.map((r) => r.ts).sort();
    const base = file.split(/[\\/]/).pop();
    const notes = [...new Set(list.map((r) => r.note).filter(Boolean))];
    out.push({ file, name: base, ts: ts[ts.length - 1], date: ts[ts.length - 1].slice(0, 10), lp: list[0].lp, note: notes.join('; '), records: list });
  }
  return out.sort((a, b) => b.ts.localeCompare(a.ts));
}

export function measurementLabel(m) {
  const tail = m.note || m.name.replace(/\.(flac|wav)$/i, '');
  return `${m.date} ${m.ts.slice(11, 16)} · ${LP_NAME[m.lp] || m.lp} · ${m.records.length} tr. · ${tail.length > 46 ? tail.slice(0, 44) + '…' : tail}`;
}

export function summarize(records) {
  const pick = (tracks, key) => records.filter((r) => (!tracks || tracks.includes(r.track)) && num(r.key?.[key])).map((r) => r.key[key]);
  const s = {};
  s.azim = range(pick(['ap:2', 'ap:3', 'ortofon:5', 'ortofon:6', 'ortofon:7', 'ortofon:8'], 'azim_deg'));
  const tae = records.filter((r) => num(r.key?.tae_hat_deg) && num(r.key?.r_mm));
  if (tae.length) {
    s.tae = range(tae.map((r) => r.key.tae_hat_deg));
    s.tae.r = median(tae.map((r) => r.key.r_mm));
    s.tae.sig = median(tae.map((r) => r.key.tae_sig_deg ?? 0.05));
  }
  s.f0 = range(pick(null, 'nd_f0_hz'));
  s.ndZeta = range(pick(null, 'nd_zeta'));
  s.ndF0v = range(pick(null, 'nd_f0_vert_hz'));
  const nd = records.filter((r) => num(r.key?.nd_peak_L_dbfs) && num(r.key?.nd_peak_R_dbfs));
  s.ndPeakDiff = range(nd.map((r) => r.key.nd_peak_L_dbfs - r.key.nd_peak_R_dbfs));
  s.speed = range(pick(['ap:10'], 'speed_err_pct').concat(pick(['ortofon:5', 'ortofon:6'], 'speed_err_pct')));
  s.speedRef = pick(['ap:10'], 'speed_err_pct').length ? tl('AP Track 10') : tl('1 kHz tone');
  s.wow = range(pick(['ap:10'], 'wow_pct'));
  s.flutter = range(pick(['ap:10'], 'flutter_pct'));
  s.wrms = range(pick(['ap:10'], 'wrms_pct'));
  s.eccMm = range(pick(null, 'ecc_mm'));
  s.imd = range(pick(['ap:9'], 'imd_pct'));
  s.imdAm = range(pick(['ap:9'], 'imd_am_pct'));
  s.imdPm = range(pick(['ap:9'], 'imd_pm_pct'));
  s.xtalk = range(pick(['ap:2', 'ap:3', 'ortofon:5', 'ortofon:6', 'ortofon:7', 'ortofon:8'], 'xtalk_db'));

  const trk = records.filter((r) => /^ortofon:(9|1[0-4])$/.test(r.track) && num(r.key?.um) && num(r.key?.bad_frac_L));
  if (trk.length) {
    const ch = (name) => {
      const pts = trk.map((r) => ({ um: r.key.um, bad: r.key[name] })).sort((a, b) => a.um - b.um);
      const fail = pts.find((p) => p.bad >= PASS_BAD_PCT);
      const passed = pts.filter((p) => p.bad < PASS_BAD_PCT && (!fail || p.um < fail.um));
      const lo = passed.length ? passed[passed.length - 1].um : (fail ? Math.max(0, fail.um - 10) : 0);
      const hi = fail ? fail.um : lo + 10;
      return { lo, hi, mid: (lo + hi) / 2, open: !fail, any: pts };
    };
    s.tracking = { L: ch('bad_frac_L'), R: ch('bad_frac_R') };
  }
  return s;
}

// A value from the range according to the choice 'min' | 'med' | 'max'
const at = (rg, which) => (which === 'min' ? rg.min : which === 'max' ? rg.max : rg.med);

// Looks for the parameter value at which fn(params) = the target (the secant method).
function fit(params, key, fn, target, step = 0.2, lim = 12) {
  const q = { ...params };
  let x0 = q[key], f0 = fn(q) - target;
  let x1 = x0 + step;
  for (let i = 0; i < lim; i++) {
    q[key] = x1;
    const f1 = fn(q) - target;
    if (Math.abs(f1) < 1e-4 || f1 === f0) break;
    const x2 = x1 - (f1 * (x1 - x0)) / (f1 - f0);
    x0 = x1; f0 = f1; x1 = x2;
  }
  return x1;
}

// The cartridge shift in the headshell (i.e. the overhang) at which the model at the radius r gives the measured tangential error.
// d and β are taken as they are in params. Returns { shift, tae, ok }.
export function fitShiftToTae(params, r, target) {
  const fn = (p) => P.solve(p, { r }).tae;
  const shift = fit(params, 'shift', fn, target, 0.5, 40);
  const tae = fn({ ...params, shift });
  return { shift, tae, ok: Number.isFinite(shift) && Math.abs(shift) < 8 && Math.abs(tae - target) < 0.01 };
}

// The residual force H is first reached by the position of the roller; if the rod does not cover it, the remainder is made up by the force calibration.
function fitAntiSkate(q, H) {
  q.asOn = 1;
  if (q.asMode === 'auto') {                                    // an automatic anti-skate has no position, it is made up only by the force calibration
    q.asLevel = Math.max(0, Math.min(3, fit(q, 'asLevel', (p) => P.solve(p).forces.H, H, 0.2)));
    return true;
  }
  const at = (pos) => P.solve({ ...q, asPos: pos }).forces.H;    // with a stronger anti-skate H decreases
  const a0 = q.asMin ?? 1, a1 = q.asMax ?? 3;
  if (H <= at(a0) && H >= at(a1)) {
    let lo = a0, hi = a1;
    for (let i = 0; i < 30; i++) { const m = (lo + hi) / 2; if (at(m) > H) lo = m; else hi = m; }
    q.asPos = (lo + hi) / 2;
    return false;
  }
  q.asPos = H > at(a0) ? a0 : a1;
  q.asLevel = Math.max(0, Math.min(3, fit(q, 'asLevel', (p) => P.solve(p).forces.H, H, 0.2)));
  return true;
}

const fmt = (v, d = 2) => (v >= 0 ? '+' : '−') + Math.abs(v).toFixed(d);
const n2 = (v, d) => v.toFixed(d).replace('-', '−');
const rtxt = (rg, d = 2, unit = '') => (rg.n > 1 && rg.max - rg.min > Math.pow(10, -d) ? `${n2(rg.min, d)} … ${n2(rg.max, d)}${unit} (n=${rg.n})` : `${n2(rg.med, d)}${unit}${rg.n > 1 ? ` (n=${rg.n})` : ''}`);

/**
 * Transfers a measurement to the parameters.
 * opts: { which: 'min'|'med'|'max', taeAs: 'beta'|'d'|'shift', fillDay: bool, all: [measurement…], setup } */
export function applyMeasurement(m, params, opts = {}) {
  const which = opts.which || 'med';
  const own = summarize(m.records);
  const filled = {};
  if (opts.fillDay && opts.all) {
    const day = opts.all.filter((x) => x.date === m.date && x !== m);
    day.sort((a, b) => Math.abs(Date.parse(a.ts.replace(' ', 'T')) - Date.parse(m.ts.replace(' ', 'T'))) - Math.abs(Date.parse(b.ts.replace(' ', 'T')) - Date.parse(m.ts.replace(' ', 'T'))));
    for (const other of day) {
      const s = summarize(other.records);
      for (const k of Object.keys(s)) if (s[k] && !own[k]) { own[k] = s[k]; filled[k] = other; }
    }
  }
  const src = (k) => (filled[k] ? tl(' — from measurement {0}', filled[k].ts.slice(11, 16)) : '');
  const q = { ...params };
  const changes = [];
  const add = (label, measured, applied, note = '') => changes.push({ label, measured, applied, note });

  const vtf = parseVtf(m.note) ?? parseVtf(m.name);
  if (vtf) { q.vtf = vtf; add(tl('Tracking force VTF'), tl('{0} g (from name/note)', vtf.toFixed(2)), `${vtf.toFixed(2)} g`); }
  else add(tl('Tracking force VTF'), tl('not in the measurement'), tl('{0} g (kept)', q.vtf.toFixed(2)));

  const geom = m.records.map((r) => r.geom).find((g) => g && num(g.d));
  if (geom) {
    q.d = geom.d0 + (geom.slide || 0); q.beta = geom.b0 + (geom.rot || 0); q.shift = geom.shift || 0;
    add(tl('Geometry entered at measurement'), tl('{0}, pivot-spindle {1} mm, β {2}°', geom.preset, geom.d.toFixed(2), geom.beta.toFixed(2)), tl('adopted'));
  }

  if (own.f0) {
    const f0 = at(own.f0, which);
    q.compliance = 1000 / (Math.pow(2 * Math.PI * f0, 2) * (P.totalMass(q) / 1000));
    add(tl('Arm + cartridge resonance'), rtxt(own.f0, 2, ' Hz') + src('f0'), tl('compliance {0} µm/mN', q.compliance.toFixed(1)));
  }

  if (own.ndZeta || own.ndPeakDiff || own.ndF0v) {
    const parts = [], set = [];
    if (own.ndZeta) { q.ndZeta = at(own.ndZeta, which); parts.push(`ζ ${rtxt(own.ndZeta, 3)}`); set.push(`ζ = ${q.ndZeta.toFixed(3)}`); }
    // the vertical resonance is only indicative in the calibrator - it is taken over only if it is close to the lateral one
    if (own.ndF0v) {
      const fv = at(own.ndF0v, which), fl = own.f0 ? at(own.f0, which) : fv;
      parts.push(tl('vertical {0}', rtxt(own.ndF0v, 2, ' Hz')));
      if (Math.abs(fv - fl) <= 2.5) { q.ndF0v = fv; set.push(tl('vertical {0} Hz', fv.toFixed(2))); } else q.ndF0v = 0;
    }
    if (own.ndPeakDiff) {
      const d = at(own.ndPeakDiff, which);
      q.ndWall = d >= 0 ? 1 : -1;
      parts.push(tl('peak L−R {0} dB', fmt(d, 1)));
      set.push(tl('first {0} wall', d >= 0 ? tl('left') : tl('right')));
    }
    add(tl('Stylus landing (needle-drop)'), parts.join(' · ') + src('ndZeta'), set.join(', '), tl('used by the "Drop needle" button'));
  }

  if (own.speed) { q.speedErr = at(own.speed, which); add(tl('Speed deviation'), rtxt(own.speed, 3, ' %') + src('speed'), `${fmt(q.speedErr, 3)} % (${own.speedRef})`); }
  if (own.wow) { q.wow = at(own.wow, which); q.flutter = own.flutter ? at(own.flutter, which) : 0; add(tl('Wow / flutter'), `${rtxt(own.wow, 3)} / ${own.flutter ? rtxt(own.flutter, 3) : '-'} %${src('wow')}`, tl('into platter rotation')); }
  if (own.eccMm) { q.ecc = at(own.eccMm, which); add(tl('LP eccentricity'), rtxt(own.eccMm, 2, ' mm') + src('eccMm'), `${q.ecc.toFixed(2)} mm`, tl('a property of the specific record, not of the setup')); }

  if (own.tracking) {
    const { L, R } = own.tracking;
    const vtfN = q.vtf * P.GRAV;
    const aL = L.mid, aR = R.mid;
    if (aL + aR > 0) {
      const H = (vtfN * (aL - aR)) / (aL + aR);
      q.trackability = Math.round((((aL + aR) / 2) * q.vtfRec) / q.vtf);
      const asClamped = fitAntiSkate(q, H);
      const t = (c) => (c.open ? tl('clean even at {0} µm', c.lo) : tl('clean at {0} µm, fails at {1} µm', c.lo, c.hi));
      add(tl('Groove tracking (Ortofon 9-14)'), `L: ${t(L)} · R: ${t(R)}${src('tracking')}`,
        tl('residual force H ≈ {0} mN, {1}, capability ≈ {2} µm/2 g', fmt(H, 1), q.asMode === 'auto' ? tl('automatic anti-skate adjusted by calibration ×{0}', q.asLevel.toFixed(2)) : tl('{0} at position {1}{2}', q.asMode === 'dial' ? tl('anti-skate dial') : tl('anti-skate roller'), q.asPos.toFixed(2), asClamped ? tl(' (out of range, compensated by calibration ×{0})', q.asLevel.toFixed(2)) : ''), q.trackability),
        tl('estimate from coarse 10 µm steps - take only the direction and order of magnitude'));
    }
  }

  let taeTarget = null, taeKey = null, taeFn = null, taeChange = null, taeText = null;
  if (own.tae) {
    taeTarget = at(own.tae, which);
    q.r = own.tae.r;
    const rm = own.tae.r;
    taeFn = (p) => P.solve(p, { r: rm }).tae;
    const how = opts.taeAs || 'beta';
    taeKey = how === 'd' ? 'd' : how === 'shift' ? 'shift' : 'beta';
    const before = q[taeKey];
    q[taeKey] = fit(q, taeKey, taeFn, taeTarget, 0.2);
    const names = { beta: [tl('cartridge rotation'), '°'], d: [tl('pivot-spindle@@alt'), ' mm'], shift: [tl('shift in headshell'), ' mm'] };
    taeText = () => `${names[taeKey][0]} ${fmt(q[taeKey] - before)}${names[taeKey][1]} → δ = ${fmt(taeTarget)}°`;
    add(tl('Tangential error (AP Track 9)'), tl('{0} ± {1}° at r = {2} mm{3}', rtxt(own.tae, 2, '°'), own.tae.sig.toFixed(2), own.tae.r.toFixed(1), src('tae')),
      taeText(), tl('the sign is determined by the calibrator (closer to the entered geometry); the cause cannot be distinguished from a single radius'));
    taeChange = changes[changes.length - 1];
  }

  if (own.azim) {
    const th = at(own.azim, which);
    const azFn = (p) => P.solve(p).azimuth;
    q.hsAzimuth = fit(q, 'hsAzimuth', azFn, th, 0.3);
    // the azimuth and the zenith influence each other slightly - to match both quantities at once
    if (taeTarget !== null) {
      for (let i = 0; i < 2; i++) {
        q[taeKey] = fit(q, taeKey, taeFn, taeTarget, 0.2);
        q.hsAzimuth = fit(q, 'hsAzimuth', azFn, th, 0.3);
      }
      taeChange.applied = taeText();
    }
    add(tl('Azimuth (crosstalk)'), rtxt(own.azim, 2, '°') + src('azim'), `θ = ${fmt(th)}° (${th > 0 ? tl('top toward the edge') : tl('top toward the center')})`,
      tl('electrical azimuth also includes generator error; the mechanical tilt of the stylus may differ'));
  }

  const info = [];
  const sub = m.records.filter((r) => num(r.key?.warp_ver_dbfs) && r.key.warp_ver_dbfs > -150);
  if (sub.length) {
    const found = sub.filter((r) => r.key.warp_detected).length;
    info.push(tl('Record warp: in this recording the calibrator {0} (vertical subsonic {1}). The height in mm cannot be derived from this, so the manually set value stays: {2} mm.', found ? tl('detected it in {0} of {1} tracks', found, sub.length) : tl('did not detect it'), rtxt(range(sub.map((r) => r.key.warp_ver_dbfs)), 0, ' dBFS'), (params.warp || 0).toFixed(2)));
  }
  if (own.imd) info.push(tl('IMD {0}{1} - SRA in degrees cannot be determined from IMD, set the arm height manually{2}', rtxt(own.imd, 2, ' %'), own.imdAm ? ` (AM ${own.imdAm.med.toFixed(2)} %, PM ${own.imdPm.med.toFixed(2)} %)` : '', src('imd')));
  if (own.wrms) info.push(tl('W&F weighted {0}', rtxt(own.wrms, 3, ' %')));
  if (own.xtalk) info.push(tl('Crosstalk {0}', rtxt(own.xtalk, 1, ' dB')));
  if (/vta/i.test(m.note + m.name)) info.push(tl('The note contains VTA changes - the step unit is not known, the app does not change the pillar height.'));

  return {
    params: q, changes, info, summary: own,
    ranges: {
      azim: own.azim ? [own.azim.min, own.azim.max] : null,
      tae: own.tae ? [own.tae.min - own.tae.sig, own.tae.max + own.tae.sig] : null,
      taeR: own.tae ? own.tae.r : null,
      taeMed: taeTarget,
      taeSig: own.tae ? own.tae.sig : null,
    },
  };
}

// W&F according to the notes (e.g. battery vs. mains power supply)
export function wowFlutterTable(records) {
  const rows = records.filter((r) => r.track === 'ap:10' && num(r.key?.wrms_pct));
  const groups = new Map();
  for (const r of rows) {
    const k = /batt|bater|batér/i.test(r.note || '') || /batt|bater/i.test(r.file || '') ? tl('battery (per note)') : tl('other');
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(r.key);
  }
  return [...groups].map(([name, ks]) => ({ name, n: ks.length, wrms: median(ks.map((k) => k.wrms_pct)), wow: median(ks.map((k) => k.wow_pct)), flutter: median(ks.map((k) => k.flutter_pct)) }));
}
