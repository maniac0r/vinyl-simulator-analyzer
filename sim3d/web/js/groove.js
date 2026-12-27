// The “stylus in the groove” window: a front view, a side view, the contact detail and the time course.
import * as P from './physics.js';
import { SIGNALS, signalById, signalStats, minCurvatureRadius, registerFileSignal, FILE_SIGNAL_ID } from './signals.js';
import { makeConfig, stateAt, wallAt, equilibrium } from './groovemodel.js';
import { t as tl, locale } from './i18n.js';

const $ = (s) => document.querySelector(s);
const S2 = Math.SQRT1_2;
const COL = { L: '#5aa9ff', R: '#ff7a7a', vinyl: '#20222a', edge: '#8d93a6', dia: 'rgba(190,232,255,.82)', diaEdge: '#e8f8ff', ideal: 'rgba(120,230,150,.85)', dim: '#98a0b0', text: '#e6e8ee' };
const CZ = P.CONTACT_S * S2;                        // the height (and |y|) of the contact point above the groove bottom

const ui = { signal: 'or5', freq: null, level: null, playing: true, t: 0 };
let model = { params: P.defaultParams(), ranges: null, cartridge: 'Hana Umami Blue', applied: null };
let sol, cfg, comps, stats, profile, dirty = true, gotState = false, channel = null, fileMissing = false;
// A custom file (Custom LP) lives in the main window: the window opened by its button has direct access to it (window.opener, the same origin),
// so it takes from it the sampled groove signal and the current playback position. Without the main window (opened standalone) the file is not available.
let fileRef = null;                                  // the FileSignal from the main window (or null)
const mainWin = () => { try { return window.opener && !window.opener.closed ? window.opener : null; } catch { return null; } };
const mainFile = () => { try { return mainWin()?.vsa3d?.state?.custom?.file ?? null; } catch { return null; } };
const liveFileT = () => { try { const t = mainWin()?.vsa3d?.live?.tg; return Number.isFinite(t) ? t : null; } catch { return null; } };
function syncFile() {
  const f = mainFile();
  if (f === fileRef) return false;
  fileRef = f;
  registerFileSignal(f ? f.sig.comps : null, f ? tl('Custom track: {0}', f.name) : '');
  const sel = $('#signal');
  sel.querySelector('optgroup[data-file]')?.remove();
  if (f) {
    const og = document.createElement('optgroup'), o = document.createElement('option');
    og.label = tl('Custom file'); og.dataset.file = '1';
    o.value = FILE_SIGNAL_ID; o.textContent = tl('Custom track: {0}', f.name);
    og.append(o); sel.prepend(og);
  }
  $('#followBox').hidden = !f;
  sel.value = ui.signal;
  return true;
}
const followingPlay = () => ui.signal === FILE_SIGNAL_ID && !!fileRef && $('#followPlay').checked;

// the track selection is shared with the main window
const sendSignal = () => channel?.postMessage({ type: 'signal', id: ui.signal, freq: ui.freq, level: ui.level });
function applySignal(sig) {
  if (!sig || (sig.id === ui.signal && (sig.freq == null || Math.abs(sig.freq - ui.freq) < 0.5) && (sig.level == null || sig.level === ui.level))) return;
  ui.signal = sig.id;
  $('#signal').value = sig.id;
  signalChanged();
  const s = signalById(sig.id);
  if (s.freq && sig.freq != null) { ui.freq = sig.freq; $('#freq').value = Math.round((1000 * Math.log(sig.freq / s.freq.min)) / Math.log(s.freq.max / s.freq.min)); }
  if (s.level && sig.level != null) { ui.level = sig.level; $('#level').value = sig.level; }
}

// ---------------------------------------------------------------- controls
function fillSignals() {
  const sel = $('#signal');
  const groups = { '—': tl('Reference'), ap: 'AP Ultimate Analogue Test LP', ortofon: 'Ortofon Test Record' };
  for (const [lp, label] of Object.entries(groups)) {
    const og = document.createElement('optgroup');
    og.label = label;
    for (const s of SIGNALS.filter((x) => x.lp === lp)) {
      const o = document.createElement('option');
      o.value = s.id; o.textContent = s.label;
      og.append(o);
    }
    sel.append(og);
  }
  sel.value = ui.signal;
}

function signalChanged() {
  const s = signalById(ui.signal);
  $('#freqBox').hidden = !s.freq;
  $('#levelBox').hidden = !s.level;
  if (s.freq) { ui.freq = s.freq.def; $('#freq').value = Math.round((1000 * Math.log(s.freq.def / s.freq.min)) / Math.log(s.freq.max / s.freq.min)); }
  if (s.level) { ui.level = s.level.def; Object.assign($('#level'), { min: s.level.min, max: s.level.max, value: s.level.def }); }
  dirty = true;
}

const spanUm = () => 40 * Math.pow(60, Number($('#span').value) / 1000);       // 40 … 2400 µm
const scrollUm = () => (spanUm() / 5) * Math.pow(10, Number($('#speed').value));   // µm of groove per second on the screen
const stepTime = () => (spanUm() / 60) / (sol.V * 1000);

function rebuild() {
  const s = signalById(ui.signal);
  comps = s.comps({ freq: ui.freq, level: ui.level });
  stats = signalStats(comps);
  const p = model.params;
  sol = P.solve(p);
  cfg = makeConfig(comps, sol, p);
  profile = P.stylusFrontProfile({ type: p.stylusType, r_side_um: p.rSide, shank_w_um: p.shankW || undefined });
  $('#freqVal').textContent = s.freq ? `${ui.freq >= 1000 ? (ui.freq / 1000).toFixed(2) + ' kHz' : Math.round(ui.freq) + ' Hz'}` : '';
  $('#levelVal').textContent = s.level ? `${ui.level > 0 ? '+' : ''}${ui.level} dB` : '';
  $('#source').textContent = (gotState ? `${model.cartridge}${model.applied ? tl(' · measurement ') + model.applied : ''}` : tl('not connected to the main window - default values'))
    + (fileMissing ? ' · ' + tl('the custom file is only available in the window opened with the “View into the groove” button in the main window') : '');
  dirty = false;
}

// ---------------------------------------------------------------- drawing - helpers
function prep(id) {
  const cv = $(id);
  const dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  g.font = '11px -apple-system, "Segoe UI", sans-serif';
  g.textAlign = 'left'; g.setLineDash([]); g.lineWidth = 1;
  return { g, w, h };
}
const poly = (g, pts, close = true) => { g.beginPath(); pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); if (close) g.closePath(); };
function arrow(g, x0, y0, x1, y1, color) {
  const a = Math.atan2(y1 - y0, x1 - x0);
  g.strokeStyle = color; g.fillStyle = color; g.lineWidth = 2;
  g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke();
  g.beginPath(); g.moveTo(x1, y1); g.lineTo(x1 - 8 * Math.cos(a - 0.4), y1 - 8 * Math.sin(a - 0.4)); g.lineTo(x1 - 8 * Math.cos(a + 0.4), y1 - 8 * Math.sin(a + 0.4)); g.fill();
  g.lineWidth = 1;
}
const sf = (v, d = 2) => (v >= 0 ? '+' : '−') + Math.abs(v).toFixed(d);
const pressureColor = (p) => (p < 600 ? '#4cc77a' : p < 900 ? '#e8b53f' : '#ef6a6a');

// ---------------------------------------------------------------- the front view
function drawFront(st) {
  const { g, w, h } = prep('#front');
  const follow = $('#follow').checked;
  const zoom = Number($('#zoom').value);                 // µm per half width
  // without tracking the frame widens so that the whole groove movement fits in it
  const half = follow ? zoom : Math.max(zoom, stats.latPk + 34);
  const k = Math.min(w / (2 * half), h / (1.75 * half));
  const center = follow ? st.y : 0;
  const X = (y) => w / 2 + (y - center) * k;
  const Y = (z) => h * 0.72 - (z - (follow ? st.z : 0)) * k;
  const top = P.GROOVE_TOP_HALF;
  const { cL, cR } = st;
  const vy = S2 * (cL - cR), vz = S2 * (cL + cR);
  const eL = cL / S2 - top, eR = top - cR / S2;           // y of the groove edges at the surface
  const far = w / k + Math.abs(center) + stats.latPk + 60;

  // vinyl
  g.fillStyle = COL.vinyl;
  poly(g, [[X(-far), Y(top)], [X(eL), Y(top)], [X(vy), Y(vz)], [X(eR), Y(top)], [X(far), Y(top)], [X(far), h], [X(-far), h]]);
  g.fill();
  g.lineWidth = 2;
  g.strokeStyle = COL.edge; poly(g, [[X(-far), Y(top)], [X(eL), Y(top)]], false); g.stroke(); poly(g, [[X(eR), Y(top)], [X(far), Y(top)]], false); g.stroke();
  g.strokeStyle = COL.L; poly(g, [[X(eL), Y(top)], [X(vy), Y(vz)]], false); g.stroke();
  g.strokeStyle = COL.R; poly(g, [[X(vy), Y(vz)], [X(eR), Y(top)]], false); g.stroke();
  g.lineWidth = 1;
  // the unmodulated groove
  g.setLineDash([3, 4]); g.strokeStyle = '#555b6e';
  poly(g, [[X(-top), Y(top)], [X(0), Y(0)], [X(top), Y(top)]], false); g.stroke(); g.setLineDash([]);

  // the stylus
  const seat = P.seatProfile(profile, sol.azimuth, st.cLeff, st.cReff);
  const grad = g.createLinearGradient(X(seat.ty - 40), 0, X(seat.ty + 40), 0);
  grad.addColorStop(0, 'rgba(120,175,215,.80)'); grad.addColorStop(0.45, 'rgba(230,248,255,.88)'); grad.addColorStop(1, 'rgba(110,160,205,.80)');
  g.fillStyle = grad; g.strokeStyle = COL.diaEdge;
  poly(g, seat.pts.map(([y, z]) => [X(y), Y(z)])); g.fill(); g.stroke();

  // the ideal and the measured positions
  if ($('#showIdeal').checked) {
    const ideal = P.seatProfile(profile, 0, cL, cR);
    g.setLineDash([5, 4]); g.strokeStyle = COL.ideal; g.lineWidth = 1.4;
    poly(g, ideal.pts.map(([y, z]) => [X(y), Y(z)])); g.stroke(); g.setLineDash([]); g.lineWidth = 1;
  }
  if (model.ranges?.azim) {
    g.setLineDash([1, 3]); g.strokeStyle = '#ffd24d';
    for (const th of model.ranges.azim) { poly(g, P.seatProfile(profile, th, cL, cR).pts.map(([y, z]) => [X(y), Y(z)])); g.stroke(); }
    g.setLineDash([]);
  }

  // the stylus axis and the vertical
  const t = (sol.azimuth * Math.PI) / 180;
  const base = [seat.ty, seat.tz + 4];
  const len = Math.min(half * 1.05, (h * 0.72) / k - 6);
  g.setLineDash([6, 4]);
  g.strokeStyle = COL.ideal; poly(g, [[X(base[0]), Y(base[1])], [X(base[0]), Y(base[1] + len)]], false); g.stroke();
  g.strokeStyle = '#ffffff'; poly(g, [[X(base[0]), Y(base[1])], [X(base[0] + len * Math.sin(t)), Y(base[1] + len * Math.cos(t))]], false); g.stroke();
  g.setLineDash([]);

  // the contact patches and the forces
  const sides = [
    { ch: 'L', pt: seat.contactL, N: st.NL, gap: st.gapL, nrm: [S2, S2], tan: [-S2, S2] },
    { ch: 'R', pt: seat.contactR, N: st.NR, gap: st.gapR, nrm: [-S2, S2], tan: [S2, S2] },
  ];
  for (const s of sides) {
    const [cy, cz] = s.pt;
    const hz = P.hertz(s.N, model.params.rScan, model.params.rSide);
    if (s.N > 0) {
      g.strokeStyle = pressureColor(hz.p); g.lineWidth = 6; g.lineCap = 'round';
      poly(g, [[X(cy - s.tan[0] * hz.a), Y(cz - s.tan[1] * hz.a)], [X(cy + s.tan[0] * hz.a), Y(cz + s.tan[1] * hz.a)]], false); g.stroke();
      g.lineWidth = 1; g.lineCap = 'butt';
      if ($('#showForces').checked) {
        const L = (s.N / 14) * 70;                    // 14 mN ≈ 70 px
        arrow(g, X(cy) - s.nrm[0] * L, Y(cz) + s.nrm[1] * L, X(cy), Y(cz), COL[s.ch]);
      }
    } else {
      g.fillStyle = '#ef6a6a'; g.font = 'bold 12px sans-serif'; g.textAlign = 'center';
      const text = tl('loss of contact ({0} µm)', s.gap.toFixed(1)), tw = g.measureText(text).width / 2 + 6;
      g.fillText(text, Math.max(tw, Math.min(w - tw, X(cy) + (s.ch === 'L' ? -60 : 60))), Math.max(60, Math.min(h - 56, Y(cz) - 8)));
      g.font = '11px sans-serif'; g.textAlign = 'left';
    }
    g.textAlign = s.ch === 'L' ? 'left' : 'right';
    const tx = s.ch === 'L' ? 8 : w - 8;
    g.fillStyle = COL[s.ch];
    g.fillText(s.ch === 'L' ? tl('Left channel - inner wall') : tl('Right channel - outer wall'), tx, h - 38);
    g.fillStyle = COL.text;
    g.fillText(`N = ${s.N.toFixed(1)} mN`, tx, h - 23);
    g.fillText(s.N > 0 ? tl('p_max = {0} MPa · contact {1} µm above the bottom', hz.p.toFixed(0), (cz - vz).toFixed(1)) : '—', tx, h - 8);
    g.textAlign = 'left';
  }
  g.fillStyle = COL.text;
  g.fillText(tl('azimuth {0}°', sf(sol.azimuth)), 8, 15);
  g.fillStyle = COL.ideal; g.fillText(tl('- - ideal position (azimuth 0°)'), 8, 30);
  if (model.ranges?.azim) { g.fillStyle = '#ffd24d'; g.fillText(tl('····· measured {0}° … {1}°', sf(model.ranges.azim[0]), sf(model.ranges.azim[1])), 8, 45); }
  // the scale
  g.strokeStyle = COL.text; poly(g, [[w - 14 - 10 * k, 14], [w - 14, 14]], false); g.stroke();
  g.fillStyle = COL.text; g.textAlign = 'right'; g.fillText('10 µm', w - 14, 28); g.textAlign = 'left';
}

// ---------------------------------------------------------------- the side view
function drawSide(st) {
  const { g, w, h } = prep('#side');
  const span = spanUm();
  const k = w / span;
  const mirror = $('#mirror').checked ? -1 : 1;
  const X = (u) => w / 2 + mirror * u * k;                       // u = against the groove travel direction (towards the pivot)
  const zTop = P.GROOVE_TOP_HALF;
  const Y = (z) => h * 0.70 - z * k;
  const N = Math.min(900, Math.round(w));
  const us = Array.from({ length: N + 1 }, (_, i) => -span / 2 + (span * i) / N);
  const cLu = us.map((u) => wallAt(cfg, 'L', ui.t, u));
  const cRu = us.map((u) => wallAt(cfg, 'R', ui.t, u));
  const bottom = us.map((u, i) => S2 * (cLu[i] + cRu[i]));

  g.fillStyle = COL.vinyl; g.fillRect(0, Y(zTop), w, h - Y(zTop));
  g.strokeStyle = COL.edge; g.lineWidth = 2; poly(g, [[0, Y(zTop)], [w, Y(zTop)]], false); g.stroke(); g.lineWidth = 1;
  g.fillStyle = COL.dim; g.fillText(tl('record surface'), 8, Y(zTop) - 4);

  // the modulation crests as cut by the cutting stylus (the 92° angle)
  const rake = Math.tan((2 * Math.PI) / 180);
  for (const [arr, color] of [[cLu, COL.L], [cRu, COL.R]]) {
    const amp = Math.max(...arr) - Math.min(...arr);
    if (amp < 0.05) continue;
    g.strokeStyle = color; g.globalAlpha = 0.85; g.lineWidth = 2;
    for (let i = 1; i < N; i++) {
      if (!(arr[i] > arr[i - 1] && arr[i] >= arr[i + 1] && arr[i] > Math.max(...[0]) + amp * 0.18)) continue;
      const u = us[i];
      poly(g, [[X(u + CZ * rake), Y(0)], [X(u - (zTop - CZ) * rake), Y(zTop)]], false); g.stroke();
    }
    g.globalAlpha = 1; g.lineWidth = 1;
  }
  // the groove bottom (the vertical modulation)
  g.strokeStyle = '#c9cfe0'; poly(g, us.map((u, i) => [X(u), Y(bottom[i])]), false); g.stroke();
  g.fillStyle = COL.dim; g.fillText(tl('groove bottom'), 8, Y(bottom[0]) + 13);
  // a section through the walls at the contact depth (the wall displacement converted to height)
  for (const [arr, color, sgnY] of [[cLu, COL.L, -1], [cRu, COL.R, 1]]) {
    const yc = sgnY * CZ + st.y;
    g.strokeStyle = color; g.globalAlpha = 0.8;
    poly(g, us.map((u, i) => [X(u), Y(arr[i] / S2 + sgnY * yc)]), false); g.stroke();
    g.globalAlpha = 1;
  }

  // the stylus from the side (the same scale on both axes)
  const a = ((sol.sra - 90) * Math.PI) / 180;                    // + = the top forward (in the groove travel direction = −u)
  const cz = CZ + st.z;
  const shape = [[-2.5, -10], [0, -11], [2.5, -10], [9, 6], [21, 40], [34, 80], [42, 120], [42, 175], [-42, 175], [-42, 120], [-34, 80], [-21, 40], [-9, 6]];
  const rot = ([u, z]) => [u * Math.cos(a) - z * Math.sin(a), u * Math.sin(a) + z * Math.cos(a)];
  const pts = shape.map(rot).map(([u, z]) => [X(u), Y(cz + z)]);

  // the cantilever (schematic) - towards the suspension towards the pivot and upwards at the VTA angle
  const v = (sol.vta * Math.PI) / 180;
  const [mu, mz] = rot([0, 150]);
  const reach = span;
  g.strokeStyle = 'rgba(150,158,175,.75)'; g.lineWidth = Math.max(6, 55 * k); g.lineCap = 'round';
  poly(g, [[X(mu - 25), Y(cz + mz - 25 * Math.tan(v))], [X(mu + reach), Y(cz + mz + reach * Math.tan(v))]], false); g.stroke();
  g.lineWidth = 1; g.lineCap = 'butt';

  g.fillStyle = 'rgba(190,232,255,.55)'; g.strokeStyle = COL.diaEdge;
  poly(g, pts); g.fill(); g.stroke();

  // the contact edge vs. the cutting angle
  const hzL = P.hertz(st.NL, model.params.rScan, model.params.rSide);
  const hzR = P.hertz(st.NR, model.params.rScan, model.params.rSide);
  const edge = Math.max(hzL.a, hzR.a, 5) * S2;
  const long = 70;
  g.setLineDash([5, 4]); g.strokeStyle = COL.ideal; g.lineWidth = 1.4;
  poly(g, [[X(long * rake), Y(cz - long)], [X(-long * rake), Y(cz + long)]], false); g.stroke();
  g.strokeStyle = '#ffffff';
  const tn = Math.tan(a);
  poly(g, [[X(long * tn), Y(cz - long)], [X(-long * tn), Y(cz + long)]], false); g.stroke();
  g.setLineDash([]);
  g.strokeStyle = '#ffb14d'; g.lineWidth = 4;
  poly(g, [[X(edge * tn), Y(cz - edge)], [X(-edge * tn), Y(cz + edge)]], false); g.stroke(); g.lineWidth = 1;

  g.fillStyle = COL.text; g.fillText(tl('SRA {0}° (cut 92°, difference {1}°)', sol.sra.toFixed(2), sf(sol.sra - 92)), 8, 15);
  g.fillText(tl('VTA {0}° zenith (δ) {1}°', sol.vta.toFixed(1), sf(sol.tae)), 8, 30);
  g.fillStyle = COL.ideal; g.fillText(tl('- - tilt of the groove recording (cutting stylus 92°)'), 8, 45);
  g.fillStyle = '#ffffff'; g.fillText(tl('- - contact edge of the stylus'), 8, 60);
  // the groove travel direction and the pivot
  arrow(g, w / 2 + mirror * 60, h - 16, w / 2 - mirror * 60, h - 16, COL.text);
  g.textAlign = 'center'; g.fillStyle = COL.text; g.fillText(tl('groove travel direction'), w / 2, h - 24); g.textAlign = 'left';
  g.fillStyle = COL.dim; g.fillText(mirror > 0 ? tl('pivot →') : tl('← pivot'), mirror > 0 ? w - 54 : 8, h - 12);
  const bar = [10, 20, 50, 100, 200, 500].filter((x) => x * k <= w / 4).pop() || 10;
  g.strokeStyle = COL.text; poly(g, [[w - 14 - bar * k, 14], [w - 14, 14]], false); g.stroke();
  g.textAlign = 'right'; g.fillStyle = COL.text; g.fillText(`${bar} µm`, w - 14, 28); g.textAlign = 'left';
}

// ---------------------------------------------------------------- the contact detail
function drawClose(st) {
  const { g, w, h } = prep('#close3');
  const r = model.params.rScan;
  const peak = comps.sampled ? (stats.latPk + stats.vertPk) * S2 : comps.reduce((a, c) => a + Math.max(Math.abs(c.aL), Math.abs(c.aR)), 0);        // a custom file: according to the excursion peaks
  const amp = Math.max(1.5, Math.min(peak, stats.latPk * S2 + stats.vertPk * S2 || peak));
  const hh = h / 2;
  // scale 1:1; with large excursions the magnifier stays zoomed in and moves vertically with the stylus
  const kFit = (hh - 18) / (2 * amp + 3 * r);
  const k = Math.max(kFit, w / 220);
  const follow = k > kFit * 1.001;
  const span = w / k;
  const mirror = $('#mirror').checked ? -1 : 1;
  const X = (u) => w / 2 + mirror * u * k;
  const N = Math.min(900, Math.round(w));
  [['L', 0, st.cL, st.uL, cfg.uTae.L], ['R', 1, st.cR, st.uR, cfg.uTae.R]].forEach(([ch, row, tr, uc, u0]) => {
    const mid = hh * row + hh / 2 + r * k * 0.8;
    const Y = (z) => mid - (z - (follow ? tr : 0)) * k;
    const pts = [];
    for (let i = 0; i <= N; i++) { const u = -span / 2 + (span * i) / N; pts.push([X(u), Y(wallAt(cfg, ch, ui.t, u))]); }
    if (mirror < 0) pts.reverse();
    g.save();
    g.beginPath(); g.rect(0, hh * row, w, hh); g.clip();
    g.fillStyle = ch === 'L' ? 'rgba(90,169,255,.16)' : 'rgba(255,122,122,.16)';
    poly(g, [...pts, [w, hh * (row + 1)], [0, hh * (row + 1)]]); g.fill();
    g.strokeStyle = COL[ch]; g.lineWidth = 1.6; poly(g, pts, false); g.stroke(); g.lineWidth = 1;
    g.setLineDash([2, 4]); g.strokeStyle = '#4a5064'; poly(g, [[0, Y(0)], [w, Y(0)]], false); g.stroke(); g.setLineDash([]);
    const lost = ch === 'L' ? st.gapL : st.gapR;
    const zc = tr + r + lost;
    g.fillStyle = 'rgba(190,232,255,.7)'; g.strokeStyle = COL.diaEdge;
    g.beginPath(); g.arc(X(u0), Y(zc), r * k, 0, 7); g.fill(); g.stroke();
    // the shank of the nose at the angle SRA
    const a = ((sol.sra - 90) * Math.PI) / 180;
    g.beginPath(); g.moveTo(X(u0), Y(zc)); g.lineTo(X(u0 - 30 * Math.sin(a)), Y(zc + 30 * Math.cos(a))); g.stroke();
    if (!lost) { g.fillStyle = '#ffb14d'; g.beginPath(); g.arc(X(uc), Y(wallAt(cfg, ch, ui.t, uc)), 3.5, 0, 7); g.fill(); }
    g.restore();
    g.fillStyle = COL[ch]; g.fillText(`${ch === 'L' ? tl('Left wall') : tl('Right wall')}: ${tr >= 0 ? '+' : '−'}${Math.abs(tr).toFixed(2)} µm${lost ? tl('  — gap {0} µm', lost.toFixed(1)) : ''}`, 8, hh * row + 13);
    g.fillStyle = COL.dim; g.fillText(tl('contact shift from the stylus axis: {0} µm', sf(uc - u0, 2)), 250, hh * row + 13);
  });
  g.strokeStyle = '#323744'; poly(g, [[0, hh], [w, hh]], false); g.stroke();
  g.textAlign = 'right'; g.fillStyle = COL.text;
  g.fillText(tl('{0}view {1} µm · shift between channels {2} µm (zenith)', follow ? tl('follows the stylus vertically · ') : '', span.toFixed(0), (cfg.uTae.R - cfg.uTae.L).toFixed(2)), w - 8, h - 6);
  g.textAlign = 'left';
}

// ---------------------------------------------------------------- the time course
function drawScope() {
  const { g, w, h } = prep('#scope');
  const fRef = comps.length ? Math.max(stats.fMin, 60) : 315;
  const T = 3 / fRef;
  const N = Math.min(700, Math.round(w));
  const data = [];
  for (let i = 0; i <= N; i++) {
    const t = ui.t - T / 2 + (T * i) / N;
    const s = stateAt(cfg, t);
    const dl = wallAt(cfg, 'L', t, 0), dr = wallAt(cfg, 'R', t, 0);
    data.push({ gy: S2 * (dl - dr), gz: S2 * (dl + dr), y: s.y, z: s.z, NL: s.NL, NR: s.NR });
  }
  const lanes = [
    { title: tl('sideways (+ toward the edge)'), keys: [['gy', '#6d7488'], ['y', '#ffffff']], unit: 'µm' },
    { title: tl('vertical (+ up)'), keys: [['gz', '#6d7488'], ['z', '#ffffff']], unit: 'µm' },
    { title: tl('forces on walls L / R'), keys: [['NL', COL.L], ['NR', COL.R]], unit: 'mN' },
  ];
  const lw = w / 3;
  lanes.forEach((lane, j) => {
    const vals = data.flatMap((d) => lane.keys.map(([key]) => d[key]));
    let max = Math.max(1, ...vals.map(Math.abs)) * 1.1;
    const forces = lane.unit === 'mN';
    const Y = forces ? (v) => h - 12 - (v / max) * (h - 36) : (v) => h / 2 + 6 - (v / max) * (h / 2 - 18);
    const X = (i) => j * lw + 6 + (i / N) * (lw - 12);
    g.strokeStyle = '#3a4052'; poly(g, [[X(0), Y(0)], [X(N), Y(0)]], false); g.stroke();
    poly(g, [[X(N / 2), 18], [X(N / 2), h - 4]], false); g.stroke();
    for (const [key, color] of lane.keys) {
      g.strokeStyle = color; g.lineWidth = key.startsWith('g') ? 3 : 1.5;
      poly(g, data.map((d, i) => [X(i), Y(d[key])]), false); g.stroke();
    }
    g.lineWidth = 1;
    g.fillStyle = COL.text; g.fillText(`${lane.title}  ±${(max / 1.1).toFixed(max < 5 ? 2 : 1)} ${lane.unit}`, j * lw + 8, 13);
  });
  g.textAlign = 'right'; g.fillStyle = COL.dim; g.fillText(tl('window {0} ms', (T * 1000).toFixed(2)), w - 8, h - 4); g.textAlign = 'left';
  const lostFrac = data.filter((d) => d.NL <= 0 || d.NR <= 0).length / data.length;
  return { lostL: data.filter((d) => d.NL <= 0).length / data.length, lostR: data.filter((d) => d.NR <= 0).length / data.length, lostFrac, minL: Math.min(...data.map((d) => d.NL)), minR: Math.min(...data.map((d) => d.NR)) };
}

function drawValues(sc) {
  const V = sol.V;
  const f0 = comps.length ? comps.reduce((a, c) => (Math.abs(c.aL) + Math.abs(c.aR) > Math.abs(a.aL) + Math.abs(a.aR) ? c : a)).f : 0;
  const rc = minCurvatureRadius(comps, V);
  const items = [
    [tl('radius on the record'), `${sol.r.toFixed(1)} mm`],
    [tl('groove velocity'), `${V.toFixed(0)} mm/s`],
    [tl('wavelength'), f0 ? `${((V * 1000) / f0).toFixed(0)} µm (${f0 >= 1000 ? (f0 / 1000).toFixed(2) + ' kHz' : f0.toFixed(0) + ' Hz'})` : '-'],
    [tl('peak lateral / vertical'), `${stats.latPk.toFixed(1)} / ${stats.vertPk.toFixed(1)} µm`],
    [tl('peak wall velocity'), `${stats.vPk.toFixed(1)} cm/s`],
    [tl('min. radius of curvature'), Number.isFinite(rc) ? `${rc > 999 ? '>999' : rc.toFixed(1)} µm (stylus${model.params.rScan} µm)${rc < model.params.rScan ? tl(' ⚠ untraceable') : ''}` : '-'],
    [tl('tracking'), sc.lostFrac > 0 ? tl('⚠ loss of contact: L {0} %, R {1} % of the time', (sc.lostL * 100).toFixed(0), (sc.lostR * 100).toFixed(0)) : tl('holds both walls')],
    [tl('minimum force L / R'), `${sc.minL.toFixed(1)} / ${sc.minR.toFixed(1)} mN`],
    [tl('VTF / H'), `${(sol.vtf_mN / P.GRAV).toFixed(2)} g / ${sf(sol.forces.H)} mN`],
    [tl('channel shift'), `${Math.abs(sol.delayUs).toFixed(1)} µs`],
  ];
  $('#vals').replaceChildren(...items.map(([k, v]) => {
    const d = document.createElement('div');
    const s = document.createElement('span');
    s.textContent = k;
    d.append(s, v);
    return d;
  }));
}

// ---------------------------------------------------------------- the loop
let last = performance.now(), frameNo = 0, scopeStats = null;
let spinRatio = 1;                                   // the actual / chosen platter speed (the spin-up, the coast-down) from the main window
function frame(now) {
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  const changed = dirty;
  if (dirty) rebuild();
  const um = scrollUm();
  const follow = followingPlay();
  $('#speed').disabled = follow;
  if (follow) { if (ui.playing) { const t = liveFileT(); if (t != null) ui.t = t; } }                // a custom file: the groove corresponds to the place that is currently playing in the main window
  else if (ui.playing) ui.t += (dt * um * spinRatio) / (sol.V * 1000);
  $('#speedVal').textContent = follow ? tl('real time (custom file)') : tl('slowed {0}×', Math.round((sol.V * 1000) / um).toLocaleString(locale));
  $('#spanVal').textContent = `${spanUm().toFixed(0)} µm`;
  const st = stateAt(cfg, ui.t);
  drawFront(st);
  drawSide(st);
  drawClose(st);
  if (changed || frameNo % 3 === 0) { scopeStats = drawScope(); drawValues(scopeStats); }
  frameNo++;
  window.vsaGroove = { ui, st, sol, cfg, scopeStats };
  requestAnimationFrame(frame);
}

function wire() {
  fillSignals();
  syncFile();
  $('#followPlay').addEventListener('change', () => { dirty = true; });
  signalChanged();
  $('#signal').addEventListener('change', (e) => { ui.signal = e.target.value; signalChanged(); sendSignal(); });
  $('#freq').addEventListener('input', (e) => { const s = signalById(ui.signal); ui.freq = s.freq.min * Math.pow(s.freq.max / s.freq.min, Number(e.target.value) / 1000); dirty = true; sendSignal(); });
  $('#level').addEventListener('input', (e) => { ui.level = Number(e.target.value); dirty = true; sendSignal(); });
  const toggle = () => { ui.playing = !ui.playing; $('#play').textContent = ui.playing ? tl('⏸ Pause') : tl('▶ Start'); };
  const step = (d) => { if (ui.playing) toggle(); ui.t += d * stepTime(); dirty = true; };
  $('#play').addEventListener('click', toggle);
  $('#stepB').addEventListener('click', () => step(-1));
  $('#stepF').addEventListener('click', () => step(1));
  window.addEventListener('keydown', (e) => {
    if (e.target.tagName === 'SELECT' || e.target.type === 'range') return;
    if (e.code === 'Space') { e.preventDefault(); toggle(); }
    if (e.code === 'ArrowLeft') step(-1);
    if (e.code === 'ArrowRight') step(1);
  });
  for (const id of ['#span', '#zoom', '#follow', '#showForces', '#showIdeal', '#mirror']) $(id).addEventListener('input', () => { dirty = true; });
  window.addEventListener('resize', () => { dirty = true; });
  if ('BroadcastChannel' in window) {
    const ch = new BroadcastChannel('vsa3d');
    channel = ch;
    ch.onmessage = (e) => {
      if (e.data?.type === 'spin') { spinRatio = e.data.ratio; return; }
      if (e.data?.type !== 'state') return;
      spinRatio = e.data.spin ?? 1;
      model = { params: e.data.params, ranges: e.data.ranges, cartridge: e.data.cartridge, applied: e.data.applied };
      gotState = true;
      if (syncFile()) dirty = true;
      fileMissing = e.data.signal?.id === FILE_SIGNAL_ID && !fileRef;                 // the main window plays a custom file, but this window has no access to it
      if (!fileMissing) applySignal(e.data.signal);
      dirty = true;
    };
    ch.postMessage({ type: 'hello' });
  }
}

wire();
requestAnimationFrame(frame);
