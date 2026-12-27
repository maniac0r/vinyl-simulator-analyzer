// The main window: loading the models and the calibrator data, the controls, the readouts, the history, the connection with the groove window.
import * as P from './physics.js';
import { Scene3D } from './scene.js';
import { PRESETS } from './views.js';
import { buildMeasurements, measurementLabel, applyMeasurement, wowFlutterTable, fitShiftToTae } from './history.js';
import { snapHz } from './strobecalc.js';
import { LP_FORMATS, lpFormat, MATS, matKind, matThickness, extraMatThickness, pillarDelta, PUCKS, puckKind, puckSpec, platformHeight, isolationDb, MAT_MAX_MM,
  RECORD_WEIGHTS, REF_RECORD_MM, RECORD_T_MIN, RECORD_T_MAX, recordThickness, recordWeightFor, recordDelta,
  DEFAULT_SHIM, shimParams, shimMinThickness, shimFootprint, SHIM_ANGLE_MIN, SHIM_ANGLE_MAX, SHIM_AZ_MIN, SHIM_AZ_MAX, SHIM_T_MAX } from './accessories.js';
import { Playback, instantForces, travelSpeed } from './playback.js';
import { ForceMeters } from './monitors.js';
import { WarpPanel } from './warpview.js';
import { SIGNALS, signalById, signalStats, registerFileSignal } from './signals.js';
import { t as tl, decLoc, locale, mountLangPicker, onBeforeLangChange } from './i18n.js';
import { makeConfig, stateAt } from './groovemodel.js';
import { layoutForSignal, layout as layoutOf, trackRadiusForSignal, bandAt, signalAtRadius, setCustomLayout, setLayoutHint } from './diagram_metrics.js';
import { makeCustomLP, timeAtRadius, dropRadius } from './customlp.js';
import { Seek } from './seek.js';
import { UserModels, openBackend } from './usermodels.js';
import { ShareClient, ShareTokens } from './share.js';
import { validateModel } from './modelcheck.js';
import { initModelDialog } from './modeldialog.js';
import { diagramTheme, SUN_SVG, MOON_SVG, themeTitle } from './theme.js';
import { AudioController } from './audioui.js';
import { resetButtons, Flasher, changedRows, rangeFor } from './reset.js';

const $ = (s, el = document) => el.querySelector(s);
const el = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.filter((x) => x != null));
  return e;
};
const showError = (msg) => { const b = $('#error'); b.hidden = false; b.textContent = msg; };
window.addEventListener('error', (e) => showError(tl('Error: ') + e.message));
window.addEventListener('unhandledrejection', (e) => showError(tl('Error: ') + (e.reason?.message || e.reason)));

// ---------------------------------------------------------------- controls
const C = (key, label, min, max, step, unit, digits, help) => ({ key, label, min, max, step, unit, digits, help });
// derived quantities that are not in params: the value is computed from the geometry and the input is converted to the real parameter
const DERIVED = {
  overhang: {
    get: (p) => P.overhangOf(p),
    set: (p, v) => { const s = P.shiftForOverhang(p.L, p.d, p.beta, v); if (Number.isFinite(s)) p.shift = s; },
  },
};
const valueOf = (key, p) => (DERIVED[key] ? DERIVED[key].get(p) : p[key]);
// the effective arm length according to the current model and setup; it must not be taken from state.base, which is refreshed on a setup switch only after the controls are built
const nominalL = () => calibratorParams(state.baseModel, state.setup).params.L;
// The stylus position on the record (the radius): the slider is in the bottom bar right after “Stop platter” so that it is always at hand
const radiusItem = () => C('r', tl('Stylus position on the record (radius)'), Math.round(fmt().rIn - 3.3), Math.round(fmt().rOut + 1), 0.1, 'mm', 1);
function buildRadiusControl() {
  const host = $('#rBox');
  if (!host) return;
  const box = makeControl(radiusItem());
  const tip = tl('Stylus position on the record (radius)');
  box.querySelector('.head span').textContent = tl('Stylus position');
  box.title = tip;
  host.textContent = '';
  host.append(box);
}

const sections = () => [
  { title: tl('Geometry (spindle-pivot)'), open: true, items: [
    { type: 'preset' },
    C('d', P.LIN.on ? tl('Rail distance from spindle') : tl('Spindle - arm axis distance'), P.MFR.d - 6.5, P.MFR.d + 6.5, 0.05, 'mm', 2, P.LIN.on ? tl('linear-tracking arm: distance of the carriage rail from the spindle; ideal = effective arm length (overhang 0)') : undefined),
    C('beta', tl('Cartridge angle (offset)'), P.MFR.beta - 4, P.MFR.beta + 4, 0.05, '°', 2, tl('rotation of the cartridge in the headshell; + = clockwise')),
    C('shift', tl('Cartridge shift in headshell'), -3, 3, 0.05, 'mm', 2, tl('+ = stylus forward (larger overhang)')),
    C('overhang', tl('Overhang'), nominalL() - P.MFR.d - 5, nominalL() - P.MFR.d + 5, 0.05, 'mm', 2, tl('entering it sets the cartridge shift in the headshell; the spindle-pivot distance and the angle stay. Changing d with a fixed cartridge changes the overhang.')),
    { type: 'fitOverhang' },
  ] },
  { title: tl('Tonearm'), open: true, items: [
    C('pillar', tl('VTA - arm height'), -6, 8, 0.05, 'mm', 2, armInfo().vtaAdjustable === false ? tl('0 = arm parallel to the record; this arm has no height adjustment - it is used to simulate a mat or another height') : tl('0 = arm parallel to the record; + = pivot higher')),
    C('hsAzimuth', tl('Azimuth - headshell screw'), -4, 4, 0.02, '°', 2, tl('+ = top of the cartridge toward the record edge')),
    C('tubeRoll', tl('Arm (tube) rotation'), -4, 4, 0.02, '°', 2, tl('changes azimuth (≈95 %) and SRA (≈31 %)')),
    C('vtf', tl('Tracking force (VTF)'), 0.5, 3.0, 0.01, 'g', 2),
    ...antiSkateControls(),
    C('mu', tl('Stylus-vinyl friction (μ)'), 0.15, 0.5, 0.01, '', 2),
  ] },
  { title: tl('Platter mat'), open: true, items: [{ type: 'accessories', part: 'mat' }] },
  { title: tl('Correction shim (between headshell and cartridge)'), open: true, items: [{ type: 'accessories', part: 'shim' }] },
  { title: tl('Record format and thickness'), open: true, tab: 'record', items: [{ type: 'accessories', part: 'record' }] },
  { title: tl('Placement errors'), open: true, tab: 'errors', items: [
    C('tiltLR', tl('Turntable tilt left/right'), -3, 3, 0.05, '°', 2, tl('+ = right side higher')),
    C('tiltFB', tl('Turntable tilt forward/backward'), -3, 3, 0.05, '°', 2, tl('+ = rear side higher')),
    C('platterTiltLR', tl('Platter tilt relative to the pivot L/R'), -1.5, 1.5, 0.02, '°', 2, tl('+ = right side of the platter higher')),
    C('platterTiltFB', tl('Platter tilt relative to the pivot F/B'), -1.5, 1.5, 0.02, '°', 2, tl('+ = rear side of the platter higher')),
    C('wobble', tl('Platter wobble (rotating)'), 0, 1, 0.01, '°', 2),
    ...(armInfo().bearing === 'gimbal' ? [] : [C('kappa', tl('Unipivot freedom'), 0, 1, 0.05, '', 2, tl('1 = the arm levels itself by gravity, 0 = fixed bearing'))]),
  ] },
  { title: tl('Cantilever errors'), open: true, tab: 'errors', items: [
    C('stylusAzErr', tl('Stylus mounting error - azimuth'), -3, 3, 0.05, '°', 2),
    C('stylusSraErr', tl('Stylus mounting error - SRA'), -4, 4, 0.1, '°', 1),
    C('stylusYawErr', tl('Stylus mounting error - zenith'), -3, 3, 0.05, '°', 2),
  ] },
  { title: tl('Drive errors'), open: true, tab: 'errors', items: [
    C('speedErr', tl('Speed deviation'), -2, 2, 0.005, '%', 3),
    C('wow', tl('Wow'), 0, 2, 0.005, '%', 3),
    C('flutter', tl('Flutter'), 0, 1, 0.005, '%', 3),
  ] },
  { title: tl('Record errors'), open: true, tab: 'record', items: [
    C('ecc', tl('Record eccentricity'), 0, 1.5, 0.01, 'mm', 2),
    C('warp', tl('Record warp (amplitude)'), 0, 3, 0.05, 'mm', 2),
    C('warpCount', tl('Waves per revolution'), 1, 4, 1, '×', 0),
  ] },
  { title: tl('Stylus, cantilever and calibration'), items: [
    ...(armInfo().linear ? [] : [C('asLevel', tl('Anti-skate - force calibration'), 0, 3, 0.01, '×', 2, tl('does not change the arm setting; 1.00 = assumed force according to the anti-skate type'))]),
    C('sraDesign', tl('SRA with the arm parallel'), 86, 96, 0.1, '°', 1, tl('not stated by the manufacturer; 92° = typical target')),
    C('vtaDesign', tl('Cantilever VTA'), 14, 28, 0.5, '°', 1),
    C('compliance', tl('Compliance'), 5, 25, 0.1, 'µm/mN', 1),
    C('cantileverLen', tl('Effective cantilever length'), 4, 9, 0.1, 'mm', 1),
    { type: 'select', key: 'stylusType', label: tl('Stylus shape'), options: [['microline', tl('Shibata / MicroLine (contact line)')], ['elliptical', tl('elliptical')], ['spherical', tl('spherical')]] },
    C('rScan', tl('Radius along the groove'), 1.5, 20, 0.1, 'µm', 1),
    C('rSide', tl('Radius across the groove wall'), 8, 120, 1, 'µm', 0),
  ] },
  { title: tl('Drive'), items: [
    { type: 'seg', key: 'rpm', label: tl('Speed'), options: [[16.667, '16⅔'], [33.333, '33⅓'], [45, '45'], [78, '78']] },
    ...(hasStrobe() ? [
      { type: 'check', view: true, key: 'strobe', label: tl('Strobe lit (Technics)') },
      { type: 'displayHz' },
    ] : []),
  ] },
  { title: tl('Playback and stylus landing'), items: [
    C('pitchUm', tl('Groove pitch (advance per revolution)'), 50, 300, 5, 'µm', 0, tl('determines how fast the arm moves toward the spindle')),
    C('cueSpeed', tl('Lift lowering speed'), 0.5, 25, 0.5, 'mm/s', 1, tl('above ≈ 11 mm/s the stylus bounces after landing')),
    C('cueHeight', tl('Lift height (at the stylus)'), 2, 10, 0.5, 'mm', 1),
    C('ndZeta', tl('Resonance damping ζ'), 0.02, 0.4, 0.005, '', 3, tl('from the needle-drop measurement (≈ 0.1)')),
    C('ndF0v', tl('Vertical resonance'), 0, 14, 0.05, 'Hz', 2, tl('0 = calculated from mass and compliance')),
    C('ndOffsetUm', tl('Lateral offset at landing'), 0, 100, 5, 'µm', 0, tl('assumption; not measured')),
    { type: 'select', key: 'ndWall', label: tl('Which wall the stylus hits first'), options: [[1, tl('left (inner)')], [-1, tl('right (outer)')]] },
  ] },
  { title: tl('Display'), open: true, tab: 'all', items: [
    { type: 'select', view: true, key: 'exaggeration', label: tl('Highlight angular errors in 3D'), options: [[1, tl('×1 (actual)')], [5, '×5'], [10, '×10'], [20, '×20']] },
    { type: 'check', view: true, key: 'geometry', label: tl('Geometric lines and dimensions') },
    { type: 'check', view: true, key: 'forces', label: tl('Forces at the stylus') },
    { type: 'check', view: true, key: 'kota', label: tl('Cartridge front vs. headshell front dimensions (caliper; + = cartridge protrudes)') },
    { type: 'check', view: true, key: 'spin', label: tl('Platter rotation') },
    { type: 'accessories', part: 'puck' },
    { type: 'accessories', part: 'platform' },
  ] },
];

// ---------------------------------------------------------------- state
const state = {
  models: {}, all: [], selected: {}, params: P.defaultParams(), base: P.defaultParams(),
  view: { exaggeration: 1, geometry: false, forces: false, kota: false, spin: true, mat: true, strobe: true },
  displayHz: { auto: true, hz: 60, detected: 60 },
  // the record format, the mat, the puck, the plinth (the rest: see accessories.js); touched = what the user changed manually (that overrides the calibrator Setup data)
  accy: { format: 'lp12', marks: 'lp12', recW: 200, recT: REF_RECORD_MM, shim: { ...DEFAULT_SHIM }, matKind: 'stock', matT: 3, puckKind: 'model', puckOn: null, puckG: 300, puckD: 80, puckH: 22, platformId: 'none', touched: {} },
  setupAcc: null,
  preset: 'project', setup: null, setupId: null, setups: [], records: [], measurements: [], ranges: null, applied: null,
  factory: P.defaultParams(), measParams: null,             // the target of the F button (the model's factory setting) and M (the parameters after applying a measurement from the history)
  custom: null, pendingDrop: null, refocus: 0,
  signal: 'or5', layoutKey: 'ap1', followTrack: true, autoSilent: false, freq: null, level: null, slow: 3.3, paused: false, accel: 1, dropSlow: 5, startFrom: 'here', views: 1,
};
const playback = new Playback(96);
const seek = new Seek();                       // moving the arm over the track of the selected signal
let meters, tg = 0, sigCache = null, audio = null, customVer = 0;
let scene, dirty = true, chartKind = 'tae';
const controls = new Map();

// ---------------------------------------------------------------- highlighting the changed values
// After a user action (a slider, a choice, F/M, applying a measurement …) the names and values that changed because of it are highlighted for a moment:
// in the Values panel the table rows, in the left panel the controls that depend on the edited parameter (e.g. d → overhang, shift).
const FLASH_MS = 1800, FLASH_WINDOW_MS = 350, FLASH_WINDOW_R_MS = 900;
const FLASH_COLOR = 'rgba(79, 157, 255, 0.55)';
const rowFlash = new Flasher(FLASH_MS);
let rowPrev = new Map();                           // the row name → the signature (the value + the subtext) from the last rendering
let flashUntil = 0;                                // until when the changes are taken as a consequence of the user action
let editingKey = null;                             // the parameter the user is currently moving (it is not highlighted)
const flashOpen = () => performance.now() < flashUntil;
// a change caused by the user: during a short window every changed value is marked; the arm move after the radius slider lasts longer
function userChanged(ms = FLASH_WINDOW_MS) { flashUntil = Math.max(flashUntil, performance.now() + ms); dirty = true; }
function flashEl(e, age = 0) {
  if (!e?.animate) return;
  e.animate([{ backgroundColor: FLASH_COLOR, offset: 0 }, { offset: 1 }], { duration: FLASH_MS, delay: -age, easing: 'ease-out' });
}
const channel = 'BroadcastChannel' in window ? new BroadcastChannel('vsa3d') : null;

// The arm height relative to the record changes with the mat: a thicker one (or a missing mat the opposite way) shifts the platter and the chassis relative to the record; the parameter `pillar` applies to
// the mat it was determined with (the calibrator Setup, otherwise the model's original mat).
const stockMatT = () => state.models.turntable?.physics.matThickness ?? 1;
const matFixed = () => !!state.models.turntable?.physics.matFixed;          // the original mat is part of the platter (it cannot be removed)
const matSel = () => ({ on: matFixed() || state.view.mat !== false, kind: state.accy.matKind, t: state.accy.matT, fixed: matFixed() });
const baseMatT = () => { const b = state.setupAcc?.mat_mm > 0 ? state.setupAcc.mat_mm : stockMatT(); return matFixed() ? Math.max(b, stockMatT()) : b; };
const recSel = () => ({ w: state.accy.recW, t: state.accy.recT });
const curMatT = () => matThickness(matSel(), stockMatT());
const fmt = () => lpFormat(state.accy.format);
// the parameters for the calculation: the arm height relative to the record takes the mat and the record thickness into account, the shim adds the thickness and the angle under the cartridge
const effective = () => ({ ...state.params, pillar: state.params.pillar - pillarDelta(matSel(), stockMatT(), baseMatT()) - recordDelta(recSel()), ...shimParams(state.accy.shim, state.models.cartridge?.physics.mount) });

const armInfo = () => state.models.tonearm?.physics || {};
const hasStrobe = () => Object.values(state.models.turntable?.groups || {}).some((g) => Array.isArray(g) && g.some((q) => q?.type === 'strobe'));

// the anti-skate controls according to the arm type: a weight on a rod, a rotary dial or an automatic one
function antiSkateControls() {
  const a = armInfo().antiSkate || {};
  const mode = a.mode || (a.axle ? 'weight' : 'auto');
  if (mode === 'none' || armInfo().linear) return [];
  if (mode === 'dial') return [
    { ...C('asPos', tl('Anti-skate - dial'), 0, a.dial?.max ?? 3, 0.01, 'g', 2, tl('value on the rotary dial; valid for force in grams, usually set to the tracking force value')), clamp: true },
    { type: 'select', key: 'asOn', label: tl('Anti-skate'), options: [[1, tl('on')], [0, tl('off (dial at 0)')]] }];
  if (mode === 'auto') return [
    { type: 'select', key: 'asOn', label: tl('Anti-skate (automatic)'), options: [[1, tl('on - force follows tracking force')], [0, tl('off (simulation only)')]] }];
  const grooves = a.grooveLabels || tl('groove 1 = at the hub (smallest), 2 = middle, 3 = end of the rod (largest)');
  return [
    { ...C('asPos', tl('Anti-skate - roller position'), 1, 3, 0.01, tl('gr.'), 2, grooves), clamp: true },
    { type: 'select', key: 'asOn', label: tl('Anti-skate - weight'), options: [[1, tl('attached')], [0, tl('detached (no anti-skate)')]] }];
}

function modelParams(m) {
  const t = m.tonearm.physics, c = m.cartridge.physics, h = m.headshell.physics;
  const tip = c.mount.tip;
  const as = t.antiSkate || {};
  const asMode = as.mode || (as.axle ? 'weight' : 'auto');
  return {
    linear: !!t.linear,
    L: t.effLength, betaHeadshell: t.offsetDeg, d: t.mountingDistance, beta: t.offsetDeg, effMass: t.effMass_g,
    pivotHeight: t.pivotHeight, kappa: t.kappa ?? (t.bearing === 'gimbal' ? 0 : 1), pivotAz: m.turntable.physics.pivotAzimuthDeg ?? P.PIVOT_AZIMUTH_DEG,
    asMode, asEq: as.eq_mN || [11.0, 15.5, 21.5], asMin: asMode === 'dial' ? 0 : 1, asMax: asMode === 'dial' ? (as.dial?.max ?? 3) : 3,
    asPos: asMode === 'dial' ? (as.dial?.default ?? 2) : 3,
    collarToTip: h.holeX + tip[0], collarZ: -h.mountingFaceZ - tip[2],
    cartMass: c.mass_g, compliance: c.compliance, vtfRec: c.vtfRec_g, trackability: c.trackability_um,
    vtaDesign: c.vtaDeg, sraDesign: c.sraDeg, cantileverLen: c.cantileverLen,
    rScan: c.stylus.r_scan_um, rSide: c.stylus.r_side_um, stylusType: c.stylus.type,
    shankW: c.stylus.shank_w_um || 0, shankD: c.stylus.shank_d_um || 0, shankLen: c.stylus.shank_len_um || 0,
    mountTipX: tip[0], mountTipZ: -tip[2],
  };
}

function calibratorParams(base, setup) {
  const q = { ...base };
  let preset = 'project';
  if (setup && !ownerSetup()) setup = null;                // the calibrator data belong to the setup they were measured on
  if (setup) {
    const L = setup.arm_eff_length_mm || q.L;
    q.L = L;
    preset = setup.align_preset || 'baerwald';
    let g = preset === 'custom' && setup.arm_pivot_dist_mm > 0 ? { d: setup.arm_pivot_dist_mm, beta: setup.arm_offset_deg } : P.presetGeometry(L, preset);
    q.d = g.d + (setup.geom_slide_mm || 0);
    q.beta = g.beta + (setup.geom_rot_deg || 0);
    q.shift = setup.geom_shift_mm || 0;
    const map = { vtf: 'vtf_set_g', effMass: 'arm_eff_mass_g', cartMass: 'cart_mass_g', hardwareMass: 'hardware_mass_g', vtfRec: 'vtf_rec_g', trackability: 'trackability_um', rpm: 'rpm' };
    for (const [k, s] of Object.entries(map)) if (typeof setup[s] === 'number' && (setup[s] > 0 || k === 'hardwareMass')) q[k] = setup[s];
  } else q.vtf = q.vtfRec;
  return { params: q, preset };
}

// ---------------------------------------------------------------- the control panel
function buildControls() {
  const left = $('#leftBody');
  left.textContent = '';
  controls.clear();
  accyParts = null;                                    // the accessories are created anew every time the panel is built
  for (const sec of sections()) {
    const d = el('details', { open: !!sec.open }, el('summary', {}, sec.title));
    d.dataset.ltab = sec.tab || 'setup';
    for (const item of sec.items) d.append(makeControl(item));
    left.append(d);
  }
  buildRadiusControl();
  showLeftTab(leftTab);
  left.append(el('div', { class: 'note', style: 'margin-top:10px' }, tl('Yellow labels = changed from the measurement (or the calibrator setup). ↺F restores the model\'s factory setting, ↺M the value from the measurement. Changed readings are briefly highlighted.')));
}

// The tabs of the left panel: Setup / Setup errors / Record; the section with the tab 'all' (View) is visible under every tab
const LEFT_TABS = ['setup', 'errors', 'record'];
let leftTab = 'setup';
try { const t = localStorage.getItem('vsa3d.leftTab'); if (LEFT_TABS.includes(t)) leftTab = t; } catch { /* private mode */ }
function showLeftTab(id) {
  if (!LEFT_TABS.includes(id)) id = 'setup';
  leftTab = id;
  for (const b of document.querySelectorAll('#leftTabs button')) b.classList.toggle('active', b.dataset.ltab === id);
  for (const d of document.querySelectorAll('#leftBody > details')) d.hidden = d.dataset.ltab !== 'all' && d.dataset.ltab !== id;
}
function wireLeftTabs() {
  for (const b of document.querySelectorAll('#leftTabs button')) b.addEventListener('click', () => {
    showLeftTab(b.dataset.ltab);
    try { localStorage.setItem('vsa3d.leftTab', leftTab); } catch { /* private mode */ }
    $('#left').scrollTop = 0;
  });
}

// the radius slider: the cartridge lifts up quickly, the arm moves in the air after the slider and when it is released it lowers quickly
function dragRadius(value) {
  const r0 = playback.mode === 'static' ? state.params.r : playback.r;
  seek.drag(playback, r0, value);
  dirty = true;
}

function setParam(key, value, isView) {
  userChanged(key === 'r' && !isView ? FLASH_WINDOW_R_MS : FLASH_WINDOW_MS);
  editingKey = key;
  try {
    if (key === 'r' && !isView) { dragRadius(value); return; }
    if (!isView && DERIVED[key]) DERIVED[key].set(state.params, value);
    else (isView ? state.view : state.params)[key] = value;
    if (key === 'd' || key === 'beta') {
      if (state.preset !== 'custom' && controls.has('preset')) flashEl(controls.get('preset').input);
      state.preset = 'custom'; if (controls.has('preset')) controls.get('preset').input.value = 'custom';
    }
    dirty = true;
    refreshControl(key);
    if (!isView && (DERIVED[key] || ['d', 'beta', 'shift', 'L'].includes(key))) { refreshControl('shift'); refreshControl('overhang'); syncFit(); }
  } finally { editingKey = null; }
}

// the target of the return buttons: F = the model's factory setting, M = the parameters after applying a measurement (without a measurement the calibrator setting);
// the stylus position r is not part of the setting - both returns lead to the initial position
const targetOf = (which, key) => {
  const src = key === 'r' ? state.base : which === 'F' ? state.factory : (state.measParams || state.base);
  return valueOf(key, src);
};
function resetParam(which, key) {
  setParam(key, targetOf(which, key));
  if (key === 'r') seek.release();
}

// the overhang from the measurement: the button is active when a measurement with a tangential error is used in the model
let fitUi = null;
function syncFit() {
  if (!fitUi) return;
  const rg = state.ranges;
  const has = !!rg && rg.taeMed != null;
  fitUi.btn.disabled = !has;
  if (!has) { fitUi.msg.textContent = tl('First select a measurement in the Measurement history tab ("Set model from measurement"), then enter the actual d here and calculate the overhang.'); return; }
  const pm = P.solve(effective(), { r: rg.taeR }).tae;
  fitUi.msg.textContent = tl('Measurement: δ = {0}° ± {1}° at r = {2} mm · model now {3}° (difference {4}°).', sf(rg.taeMed), f(rg.taeSig ?? 0), f(rg.taeR, 1), sf(pm), sf(pm - rg.taeMed));
}

function fitOverhang() {
  const rg = state.ranges;
  if (!rg || rg.taeMed == null) return;
  const keepBeta = fitUi.useBase.checked;
  const q = effective();
  if (keepBeta) q.beta = state.base.beta;
  const res = fitShiftToTae(q, rg.taeR, rg.taeMed);
  if (!res.ok) { fitUi.msg.textContent = tl('The overhang cannot be calculated for this d and angle (the cartridge shift would exceed ±8 mm). Check d and the angle.'); return; }
  state.params.shift = res.shift;
  if (keepBeta) state.params.beta = state.base.beta;
  state.preset = 'custom';
  userChanged();
  refreshAll();
  const g = P.effectiveGeometry(state.params);
  syncFit();
  fitUi.msg.textContent = tl('Calculated: overhang {0} mm (effective length {1} mm, cartridge shift {2} mm) at d = {3} mm and angle {4}° → δ({5} mm) = {6}°. ', f(g.L - g.d), f(g.L), sf(res.shift), f(state.params.d), f(state.params.beta), f(rg.taeR, 1), sf(res.tae)) + fitUi.msg.textContent;
}

function makeControl(item) {
  if (item.type === 'fitOverhang') {
    const useBase = el('input', { type: 'checkbox', checked: true });
    const btn = el('button', { class: 'primary', onclick: fitOverhang }, tl('Calculate overhang from the measurement'));
    const msg = el('div', { class: 'help' });
    fitUi = { btn, msg, useBase };
    queueMicrotask(syncFit);
    return el('div', { class: 'ctl' },
      el('div', { class: 'row' }, btn),
      el('label', { class: 'row' }, useBase, el('span', {}, tl('restore the cartridge angle to the value from the setup'))),
      msg,
      el('div', { class: 'help' }, tl('For the given d (and angle) it finds the cartridge shift at which the model gives the measured tangential error at the measurement point (AP Track 9). The sign of the error was determined by the calibrator.')));
  }
  if (item.type === 'preset') {
    const sel = el('select', { class: 'wide', onchange: () => applyPreset(sel.value) });
    for (const [id, p] of Object.entries(P.ALIGN_PRESETS)) if (!P.LIN.on || id === 'project') sel.append(el('option', { value: id }, p.name));
    sel.append(el('option', { value: 'custom' }, tl('custom values')));
    sel.value = state.preset;
    controls.set('preset', { input: sel });
    return el('div', { class: 'ctl' }, el('div', { class: 'head' }, el('span', {}, tl('Geometry setup'))), sel);
  }
  if (item.type === 'select') {
    const sel = el('select', { class: 'wide' });
    for (const [v, t] of item.options) sel.append(el('option', { value: String(v) }, t));
    const target = item.view ? state.view : state.params;
    sel.value = String(target[item.key]);
    sel.addEventListener('change', () => setParam(item.key, typeof item.options[0][0] === 'number' ? Number(sel.value) : sel.value, item.view));
    const box = el('div', { class: 'ctl' }, el('div', { class: 'head' }, el('span', {}, item.label)), sel);
    controls.set(item.key, { input: sel, box, item });
    return box;
  }
  if (item.type === 'seg') {                          // a value switch in one row: the name on the left, the buttons on the right (e.g. the speed 16⅔ / 33⅓ / 45 / 78)
    const seg = el('div', { class: 'seg' });
    const btns = item.options.map(([v, t]) => el('button', { type: 'button', title: tl('{0} rpm', t), onclick: () => setParam(item.key, v, item.view) }, t));
    seg.append(...btns);
    const near = (a, b) => Math.abs(a - b) <= 0.02 * Math.abs(b);              // the calibrator setting can be e.g. 33.3
    Object.defineProperty(seg, 'value', { set(v) { item.options.forEach(([o], i) => btns[i].classList.toggle('active', near(Number(v), o))); }, get() { return ''; } });
    const box = el('div', { class: 'ctl' }, el('div', { class: 'head' }, el('span', {}, item.label), seg));
    controls.set(item.key, { input: seg, box, item });
    seg.value = String((item.view ? state.view : state.params)[item.key]);
    return box;
  }
  if (item.type === 'displayHz') return displayHzControl();
  if (item.type === 'accessories') return accessoriesControl(item.part);
  if (item.type === 'check') {
    const target = item.view ? state.view : state.params;
    const cb = el('input', { type: 'checkbox', checked: !!target[item.key] });
    cb.addEventListener('change', () => setParam(item.key, cb.checked, item.view));
    controls.set(item.key, { input: cb, item, check: true });
    return el('label', { class: 'row' }, cb, el('span', {}, item.label));
  }
  const range = el('input', { type: 'range', min: item.min, max: item.max, step: item.step });
  const numb = el('input', { type: 'number', step: item.step });
  const rbF = el('button', { class: 'rb rbF', onclick: () => resetParam('F', item.key) }, '↺', el('small', {}, 'F'));
  const rbM = el('button', { class: 'rb rbM', onclick: () => resetParam('M', item.key) }, '↺', el('small', {}, 'M'));
  const label = el('span', {}, item.label);
  const box = el('div', { class: 'ctl' },
    el('div', { class: 'head' }, label, numb, el('i', { class: 'unit' }, item.unit)),
    el('div', { class: 'slrow' }, range, rbF, rbM),             // the return buttons stand next to the slider so that the names stay wide enough
    item.help ? el('div', { class: 'help' }, item.help) : null);
  range.addEventListener('input', () => setParam(item.key, Number(range.value)));
  if (item.key === 'r') range.addEventListener('change', () => seek.release());              // the slider released: the cartridge is lowered
  numb.addEventListener('change', () => { let v = Number(numb.value.replace(',', '.')); if (!Number.isFinite(v)) return; if (item.clamp) { v = Math.max(item.min, Math.min(item.max, v)); numb.value = v.toFixed(item.digits); } setParam(item.key, v); if (item.key === 'r') seek.release(); });
  range.addEventListener('dblclick', () => resetParam('M', item.key));
  controls.set(item.key, { input: range, numb, box, item, label, rbF, rbM });
  refreshControl(item.key);
  return box;
}

function refreshControl(key) {
  const c = controls.get(key);
  if (!c || !c.item) return;
  const target = c.item.view ? state.view : state.params;
  const v = valueOf(key, target);
  // the value changed through an intervention in another parameter (e.g. d → overhang, shift) or in bulk (a preset, a measurement, F/M): highlight briefly
  const shown = c.numb ? Number(v).toFixed(c.item.digits) : String(v);
  if (c.numb && !c.item.clamp) {                      // a value outside the slider range: the range is widened so that the thumb shows the real value
    const rg = rangeFor(c.item.min, c.item.max, v, c.item.step);                    // always from the base range: when the value returns the range returns too
    if (rg.min !== Number(c.input.min)) c.input.min = String(rg.min);
    if (rg.max !== Number(c.input.max)) c.input.max = String(rg.max);
  }
  const lit = flashOpen() && key !== editingKey && key !== 'r' && c.shown !== undefined && c.shown !== shown;
  c.shown = shown;
  if (c.check) { c.input.checked = !!v; if (lit) flashEl(c.input.parentElement); return; }
  if (c.numb) {
    c.input.value = v;
    if (document.activeElement !== c.numb) c.numb.value = shown;
    const f0 = targetOf('F', key), m0 = targetOf('M', key), st = resetButtons(v, f0, m0, c.item.step);
    c.box.classList.toggle('changed', st.changed);
    c.rbF.classList.toggle('on', st.f);
    c.rbM.classList.toggle('on', st.m);
    const unit = c.item.unit ? ' ' + c.item.unit : '';
    c.rbF.title = tl('Back to the model\'s factory setting: {0}', Number(f0).toFixed(c.item.digits) + unit);
    c.rbM.title = (state.measParams ? tl('Back to the value from the applied measurement: {0}', Number(m0).toFixed(c.item.digits) + unit) : tl('Back to the calibrator setup: {0}', Number(m0).toFixed(c.item.digits) + unit));
    if (lit) { flashEl(c.label); flashEl(c.numb); }
  } else {
    c.input.value = String(v);
    if (lit) { flashEl(c.box?.querySelector('.head span')); flashEl(c.input); }
  }
}
const refreshAll = () => { for (const k of controls.keys()) refreshControl(k); if (controls.has('preset')) controls.get('preset').input.value = state.preset; syncFit(); };

function applyPreset(id) {
  state.preset = id;
  if (id !== 'custom') {
    const g = P.presetGeometry(state.params.L, id);
    state.params.d = g.d; state.params.beta = g.beta; state.params.shift = 0;
  }
  userChanged();
  refreshAll();
}

// ---------------------------------------------------------------- readouts
const f = (v, d = 2) => (Number.isFinite(v) ? (Number(v.toFixed(d)) === 0 ? (0).toFixed(d) : v.toFixed(d).replace('-', '−')) : '-');
const sf = (v, d = 2) => (Number.isFinite(v) ? (v >= 0 || Number(v.toFixed(d)) === 0 ? '+' : '−') + Math.abs(v).toFixed(d) : '-');
const gradeAbs = (v, ok, warn) => (Math.abs(v) <= ok ? 'ok' : Math.abs(v) <= warn ? 'warn' : 'bad');

function renderValues(s, p) {
  const eg = P.effectiveGeometry(p);
  const rgeo = P.refGeometry(p.L);
  const refTae = P.taeDeg(s.r, p.L, rgeo.d, rgeo.beta);
  const rows = [], items = [];
  const sec = (t) => rows.push(el('tr', { class: 'sec' }, el('td', { colSpan: 2 }, t)));
  const row = (name, value, cls = '', sub = '') => {
    const tdN = el('td', {}, name, sub ? el('span', { class: 'sub' }, sub) : null), tdV = el('td', { class: 'v ' + cls }, value);
    rows.push(el('tr', {}, tdN, tdV));
    items.push({ name, sig: value + '\u0001' + sub, cells: [tdN, tdV] });
  };
  const range = state.ranges;
  // with eccentricity, warp or runout the values change during the revolution
  const rev = p.ecc || p.warp || p.wobble ? Array.from({ length: 36 }, (_, i) => {
    const phi = (2 * Math.PI * i) / 36;
    const x = P.solve(p, { phi });
    const tilt = Math.atan(P.warpSlope(p, x.r, phi)) / P.DEG;      // the inclination of the warped surface in the travel direction changes both the SRA and the VTA
    return { ...x, sra: x.sra + tilt, vta: x.vta + tilt };
  }) : null;
  const during = (key, d = 2) => {
    if (!rev) return '';
    const v = rev.map((x) => x[key]);
    const lo = Math.min(...v), hi = Math.max(...v);
    return hi - lo < Math.pow(10, -d) ? '' : tl(' · during one revolution {0} … {1}', f(lo, d), f(hi, d));
  };
  sec(tl('Stylus in the groove'));
  row(tl('Azimuth θ'), sf(s.azimuth) + '°', gradeAbs(s.azimuth, 0.5, 1.5), (range?.azim ? tl('measured: {0}° … {1}°', sf(range.azim[0]), sf(range.azim[1])) : (Math.abs(s.azimuth) < 0.05 ? tl('perpendicular to the record') : s.azimuth > 0 ? tl('top tilted toward the edge') : tl('top tilted toward the center'))) + during('azimuth'));
  row(tl('SRA (contact edge tilt)'), f(s.sra) + '°', gradeAbs(s.sra - 92, 1, 2.5), tl('target ≈ 92° (cutting stylus angle)') + during('sra'));
  row(tl('VTA (cantilever angle)'), f(s.vta, 1) + '°', '', tl('cutting VTA ≈ 20° ± 5°') + during('vta'));
  row(tl('Tangential error δ (zenith)'), sf(s.tae) + '°', gradeAbs(s.tae - refTae, 0.3, 0.8), tl('{0} at r = {1} mm: {2}°{3}{4}', P.refName(), f(s.r, 1), sf(refTae), range?.tae ? tl(' · measured {0}…{1}°', sf(range.tae[0]), sf(range.tae[1])) : '', during('tae')));
  row(tl('Channel time offset'), f(Math.abs(s.delayUs), 1) + ' µs', '', tl('from the rotation of the contact edges'));
  row(tl('Distortion from δ (2nd harm.)'), f(s.hd2) + ' %', gradeAbs(s.hd2, 0.4, 1.0), tl('at 10 cm/s, Baerwald formula'));
  row(tl('Crosstalk from azimuth (estimate)'), f(s.xtalkDb, 1) + ' dB', s.xtalkDb < -27 ? 'ok' : s.xtalkDb < -22 ? 'warn' : 'bad', tl('with 30 dB cartridge separation'));

  sec(tl('Forces'));
  row(tl('Tracking force perpendicular to the record'), `${f(s.vtf_mN / P.GRAV)} g`, '', `${f(s.vtf_mN, 1)} mN`);
  row(tl('Friction in the groove'), f(s.forces.friction, 1) + ' mN');
  row(tl('Skating / anti-skate'), `${f(s.forces.skate)} / ${f(s.forces.antiskate)} mN`, '', s.forces.tiltSide && Math.abs(s.forces.tiltSide) > 0.03 ? tl('from chassis tilt {0} mN', sf(s.forces.tiltSide)) : '');
  row(tl('Residual lateral force H'), sf(s.forces.H) + ' mN', gradeAbs(s.forces.H, 0.6, 1.5), Math.abs(s.forces.H) < 0.3 ? tl('balanced') : s.forces.H > 0 ? tl('anti-skate weak: the left (inner) wall is loaded more') : tl('anti-skate strong: the right (outer) wall is loaded more'));
  row(tl('Force on the wall L / R'), `${f(s.Ni, 1)} / ${f(s.No, 1)} mN`);
  row(tl('Lateral cantilever deflection'), sf(s.defl.lat * 1000, 0) + ' µm', gradeAbs(s.defl.lat * 1000, 8, 20), tl('+ = stylus toward the edge relative to the body'));

  // the contact pressure: one row at the very bottom of the panel (the mean and the peak), details in the tip
  {
    const pm = Math.max(s.hertzL.p, s.hertzR.p);
    const el1 = $('#pressLine');
    const html = tl('Contact pressure L / R · mean <b>{0}</b> · max. <b>{1}</b> MPa', `${f((2 / 3) * s.hertzL.p, 0)} / ${f((2 / 3) * s.hertzR.p, 0)}`, `${f(s.hertzL.p, 0)} / ${f(s.hertzR.p, 0)}`);
    if (el1.innerHTML !== html) el1.innerHTML = html;
    const tip = tl('elastic Hertz (peak; mean ≈ {0}), contact patch ≈ {1} × {2} µm · vinyl flows from ≈ 100 MPa, the actual pressure is lower', f((2 / 3) * pm, 0), f(2 * s.hertzL.a, 0), f(2 * s.hertzL.b, 1));
    if (el1.title !== tip) el1.title = tip;
  }

  sec(tl('Dynamics'));
  row(tl('Arm + cartridge resonance@@alt'), f(s.f0, 1) + ' Hz', s.f0 >= 8 && s.f0 <= 12 ? 'ok' : s.f0 >= 7 && s.f0 <= 13 ? 'warn' : 'bad', tl('mass {0} g, ideal 8-12 Hz', f(P.totalMass(p), 1)));
  row(tl('Groove tracking L / R'), `${f(s.trackL, 0)} / ${f(s.trackR, 0)} µm`, Math.min(s.trackL, s.trackR) >= 70 ? 'ok' : Math.min(s.trackL, s.trackR) >= 60 ? 'warn' : 'bad', tl('315 Hz lateral, estimated from the stated capability'));

  sec(tl('Geometry'));
  row(tl('Effective length / overhang'), `${f(s.Leff)} / ${f(s.overhang)} mm`);
  const refNulls = P.REF.id === 'project' || P.REF.id === 'all' ? P.MFR.nulls : P.ALIGN_PRESETS[P.REF.id].nulls;
  row(tl('Null points'), eg.nulls ? eg.nulls.map((x) => f(x, 1)).join(' / ') + ' mm' : '-', '', `${P.refName()}: ${refNulls ? refNulls.map((x) => f(x, 2)).join(' / ') + ' mm' : '-'}`);
  if (range?.tae && range.taeMed != null) {
    const pm = P.solve(p, { r: range.taeR }).tae, dv = pm - range.taeMed;
    row(tl('δ at the measurement point (r = {0} mm)', f(range.taeR, 1)), sf(pm) + '°', gradeAbs(dv, 0.15, 0.4), tl('measurement {0}° ± {1}° · difference model − measurement {2}°', sf(range.taeMed), f(range.taeSig ?? 0), sf(dv)));
  }
  row(tl('Arm pitch / tilt'), `${sf(s.pitchDeg, 3)}° / ${sf(s.rollDeg, 3)}°`, '', tl('relative to the chassis (+ tilt = front down)'));
  // the rows whose value changed because of a user action are highlighted for a moment (the name and the value); the table is redrawn
  // every time, so the highlight remembers the time of the last change and the animation continues from the right place
  const now = performance.now();
  if (flashOpen()) for (const nm of changedRows(rowPrev, items)) rowFlash.mark(nm, now);
  rowPrev = new Map(items.map((it) => [it.name, it.sig]));
  $('#values').replaceChildren(el('table', {}, el('tbody', {}, ...rows)));
  for (const it of items) { const age = rowFlash.age(it.name, now); if (age !== null) for (const td of it.cells) flashEl(td, age); }

  $('#hud').replaceChildren(
    ...[[tl('azimuth'), sf(s.azimuth) + '°'], ['SRA', f(s.sra) + '°'], ['VTA', f(s.vta, 1) + '°'], ['TAE', sf(s.tae) + '°'], ['H', sf(s.forces.H) + ' mN'], ['r', f(s.r, 1) + ' mm']]
      .map(([k, v]) => el('div', {}, el('span', {}, k), el('b', {}, v))));
}

function drawChart() {
  const cv = $('#chart');
  const dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = cv.clientHeight;
  if (!w) return;
  cv.width = w * dpr; cv.height = h * dpr;
  const g = cv.getContext('2d');
  g.scale(dpr, dpr);
  const radii = Array.from({ length: 46 }, (_, i) => 57 + 2 * i);
  const p = effective();
  const cur = P.sweepRadius({ ...p, wobble: 0, warp: 0, ecc: 0 }, radii);
  const rgeo = P.refGeometry(p.L);
  const refP = { ...p, d: rgeo.d, beta: rgeo.beta, shift: 0, pillar: 0, hsAzimuth: 0, tubeRoll: 0, tiltLR: 0, tiltFB: 0, platterTiltLR: 0, platterTiltFB: 0, wobble: 0, warp: 0, ecc: 0, stylusAzErr: 0, stylusSraErr: 0, stylusYawErr: 0 };
  const ref = P.sweepRadius(refP, radii);
  const key = chartKind;
  const showAll = P.REF.id === 'all' && key === 'tae';
  const all = showAll ? Object.keys(P.ALIGN_PRESETS).map((id) => {
    const gg = P.presetGeometry(p.L, id);
    return { id, data: radii.map((r) => ({ r, tae: P.taeDeg(r, p.L, gg.d, gg.beta) })) };
  }) : [];
  const vals = cur.map((x) => x[key]).concat(ref.map((x) => x[key]), ...all.map((c) => c.data.map((x) => x.tae))).filter(Number.isFinite);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (key === 'tae' || key === 'azimuth' || key === 'H') { lo = Math.min(lo, -0.2); hi = Math.max(hi, 0.2); }
  const pad = Math.max((hi - lo) * 0.12, key === 'sra' ? 0.2 : 0.05);
  lo -= pad; hi += pad;
  const X = (r) => 34 + ((r - 57) / 90) * (w - 40);
  const Y = (v) => 6 + (1 - (v - lo) / (hi - lo)) * (h - 24);
  g.font = '10px sans-serif'; g.strokeStyle = '#2c313d'; g.fillStyle = '#98a0b0';
  for (const r of [60, 80, 100, 120, 140]) { g.beginPath(); g.moveTo(X(r), 6); g.lineTo(X(r), h - 18); g.stroke(); g.fillText(r, X(r) - 8, h - 6); }
  const stepRaw = (hi - lo) / 4, mag = Math.pow(10, Math.floor(Math.log10(stepRaw)));
  const step = [1, 2, 5, 10].map((k) => k * mag).find((s) => s >= stepRaw);
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
    g.beginPath(); g.moveTo(34, Y(v)); g.lineTo(w - 6, Y(v)); g.strokeStyle = Math.abs(v) < step / 100 ? '#58607a' : '#2c313d'; g.stroke();
    g.fillText(v.toFixed(step < 0.1 ? 2 : step < 1 ? 1 : 0), 4, Y(v) + 3);
  }
  if (key === 'sra') { g.setLineDash([2, 3]); g.strokeStyle = '#4cc77a'; g.beginPath(); g.moveTo(34, Y(92)); g.lineTo(w - 6, Y(92)); g.stroke(); g.setLineDash([]); }
  const line = (data, color, dash) => {
    g.beginPath(); g.setLineDash(dash || []); g.strokeStyle = color; g.lineWidth = 1.8;
    data.forEach((x, i) => (i ? g.lineTo(X(x.r), Y(x[key])) : g.moveTo(X(x.r), Y(x[key]))));
    g.stroke(); g.setLineDash([]); g.lineWidth = 1;
  };
  const rid = showAll ? null : P.REF.id === 'all' ? 'project' : P.REF.id;
  for (const c of all) line(c.data, REF_STYLE[c.id].color, REF_STYLE[c.id].dash);
  if (!showAll) line(ref, REF_STYLE[rid].color, [5, 4]);
  line(cur, '#5aa9ff');
  const refNull = !showAll ? P.nullRadii(p.L, rgeo.d, rgeo.beta) : null;
  if (refNull) for (const nr of refNull) { g.beginPath(); g.arc(X(nr), Y(0), 3, 0, 7); g.strokeStyle = REF_STYLE[rid].color; g.lineWidth = 1.4; g.stroke(); g.lineWidth = 1; }
  g.strokeStyle = '#ff7a7a'; g.beginPath(); g.moveTo(X(p.r), 6); g.lineTo(X(p.r), h - 18); g.stroke();
  const rg = state.ranges;
  if (key === 'tae' && rg?.tae) { g.fillStyle = 'rgba(76,199,122,.9)'; g.fillRect(X(rg.taeR) - 2.5, Y(rg.tae[1]), 5, Math.max(3, Y(rg.tae[0]) - Y(rg.tae[1]))); }
  const unit = { tae: 'δ [°]', azimuth: tl('azimuth [°]'), sra: tl('SRA [°]'), H: 'H [mN]' }[key];
  const sw = (color, dash) => el('span', { class: 'sw' + (dash ? ' dash' : ''), style: `color:${color}` });
  const nullTxt = (n) => (n ? tl(' (null points {0} mm)', n.map((x) => f(x, 1)).join(' / ')) : '');
  const note = [tl('{0} by radius [mm]', unit), sw('#5aa9ff'), tl('now')];
  if (showAll) {
    for (const c of all) {
      const gg = P.presetGeometry(p.L, c.id);
      note.push(sw(REF_STYLE[c.id].color, REF_STYLE[c.id].dash.length), `${P.ALIGN_PRESETS[c.id].short}${nullTxt(P.nullRadii(p.L, gg.d, gg.beta))}`);
    }
    note.push(tl(' · curves are error-free, for the effective arm length ') + f(p.L, 1) + ' mm');
  } else {
    note.push(sw(REF_STYLE[rid].color, true), tl('{0} error-free{1}', P.refName(), key === 'tae' || key === 'H' ? nullTxt(refNull) : ''));
  }
  note.push(tl(' · red = stylus position') + (key === 'tae' && rg?.tae ? tl(' · green = measured') : ''));
  $('#chartNote').replaceChildren(...note);
}

// the colors and the dashing of the reference curves (the DIN variants: dotted, the color the same as the IEC variant)
const REF_STYLE = {
  project: { color: '#e8b53f', dash: [5, 4] },
  baerwald: { color: '#ff9f6e', dash: [] },
  baerwald_din: { color: '#ff9f6e', dash: [2, 3] },
  lofgren_b: { color: '#c58bff', dash: [] },
  lofgren_b_din: { color: '#c58bff', dash: [2, 3] },
  stevenson: { color: '#5fd6d6', dash: [] },
  unidin: { color: '#f08ad0', dash: [] },
};

function buildRefSelect() {
  const sel = $('#refSel');
  const ids = Object.entries(P.ALIGN_PRESETS).filter(([id]) => !P.LIN.on || id === 'project');
  sel.replaceChildren(...ids.map(([id, pr]) => el('option', { value: id }, id === 'project' ? tl('Manufacturer: ') + pr.name : pr.name)), ...(P.LIN.on ? [] : [el('option', { value: 'all' }, tl('All curves (comparison in TAE)'))]));
  sel.value = P.REF.id;
}

function drawBubble() {
  const cv = $('#bubble'), g = cv.getContext('2d');
  const p = state.params;
  g.clearRect(0, 0, 132, 132);
  // all the tilts zero (the chassis and the platter level) = the level meter is not displayed
  const flat = [p.tiltLR, p.tiltFB, p.platterTiltLR, p.platterTiltFB].every((v) => Math.abs(v || 0) < 0.005);
  $('#level').classList.toggle('flat', flat);
  if (flat) return;
  const R = 56, cx = 66, cy = 66;
  g.fillStyle = '#20301f'; g.beginPath(); g.arc(cx, cy, R, 0, 7); g.fill();
  g.strokeStyle = '#6a7a60';
  for (const r of [R, R * 0.66, R * 0.2]) { g.beginPath(); g.arc(cx, cy, r, 0, 7); g.stroke(); }
  g.beginPath(); g.moveTo(cx - R, cy); g.lineTo(cx + R, cy); g.moveTo(cx, cy - R); g.lineTo(cx, cy + R); g.stroke();
  const k = (R - 10) / 2.0;                    // 2° = the edge
  const clampv = (x, y) => { const m = Math.hypot(x, y), M = R - 9; return m > M ? [(x * M) / m, (y * M) / m] : [x, y]; };
  const [bx, by] = clampv(p.tiltLR * k, -p.tiltFB * k);
  g.fillStyle = 'rgba(190,255,140,.85)'; g.beginPath(); g.arc(cx + bx, cy + by, 9, 0, 7); g.fill();
  const [qx, qy] = clampv((p.tiltLR + p.platterTiltLR) * k, -(p.tiltFB + p.platterTiltFB) * k);
  if (p.platterTiltLR || p.platterTiltFB) { g.strokeStyle = '#ffb14d'; g.lineWidth = 2; g.beginPath(); g.arc(cx + qx, cy + qy, 6, 0, 7); g.stroke(); g.lineWidth = 1; }
  g.fillStyle = '#98a0b0'; g.font = '9px sans-serif'; g.textAlign = 'center';
  g.fillText(tl('rear'), cx, 8); g.fillText(tl('front'), cx, 130);
  $('#levelText').innerHTML = tl('<div>chassis {0}° / {1}°</div>{2}', sf(p.tiltLR), sf(p.tiltFB), p.platterTiltLR || p.platterTiltFB ? '<div>ring = platter</div>' : '');
}

// ---------------------------------------------------------------- history
function buildHistoryTab() {
  const box = $('#tab-history');
  box.textContent = '';
  if (!ownerSetup()) {
    const mine = state.setups.find((x) => x.calibrator);
    const altOfMine = !!mine && baseSetup()?.id === mine.id && altCartridge();
    box.append(el('p', { class: 'note' }, tl('The measurement history from the calibrator belongs to the setup {0}{1}. {2}', mine ? '„' + mine.name + '“' : tl('of the owner'), altOfMine ? tl(' with its original cartridge') : '', altOfMine ? tl('It cannot be transferred to the model with another cartridge - select the original cartridge in the header.') : tl('It cannot be transferred to the model with another setup - select that setup in the header.'))));
    return;
  }
  if (!state.measurements.length) {
    box.append(el('p', { class: 'note' }, tl('Calibrator history not found (~/.vinyl-setup-analyzer/history.json). Set another folder with the VSA_CONFIG_DIR variable before starting the server.')));
    return;
  }
  const sel = el('select', { class: 'wide', size: 9 });
  let day = '', group = null;
  state.measurements.forEach((m, i) => {
    if (m.date !== day) { day = m.date; group = el('optgroup', { label: day }); sel.append(group); }
    group.append(el('option', { value: i, title: m.name }, measurementLabel(m).slice(11)));
  });
  sel.value = '0';
  const fill = el('input', { type: 'checkbox', checked: true });
  const which = el('select', {}, el('option', { value: 'med' }, tl('median')), el('option', { value: 'min' }, tl('minimum')), el('option', { value: 'max' }, tl('maximum')));
  const taeAs = el('select', {}, el('option', { value: 'beta' }, tl('cartridge rotation@@dat.')), el('option', { value: 'd' }, tl('spindle-pivot distance')), el('option', { value: 'shift' }, tl('shift in headshell@@dat.')));
  const out = el('div');
  const apply = () => {
    const m = state.measurements[Number(sel.value)];
    if (!m) return;
    const { params: calib } = calibratorParams(state.baseModel, state.setup);
    const keep = { r: state.params.r, warp: state.params.warp, warpCount: state.params.warpCount };   // the warp cannot be determined from the measurements - it stays manual
    const res = applyMeasurement(m, { ...calib, ...keep }, { which: which.value, taeAs: taeAs.value, fillDay: fill.checked, all: state.measurements, setup: state.setup });
    state.params = res.params;
    state.measParams = { ...res.params };           // the target of the M button for the parameters
    playback.r = res.params.r;
    state.preset = 'custom';
    state.ranges = res.ranges;
    state.applied = m;
    userChanged();
    refreshAll();
    const items = res.changes.map((c) => el('div', { class: 'hist-change' }, el('b', {}, c.label), el('div', { class: 'm' }, tl('measured: ') + c.measured), el('div', { class: 'a' }, 'model: ' + c.applied), c.note ? el('div', { class: 'note' }, c.note) : null));
    out.replaceChildren(
      el('p', {}, el('b', {}, tl('Used: ')), measurementLabel(m)),
      el('div', { class: 'note' }, m.name),
      ...items,
      ...res.info.map((t) => el('p', { class: 'note' }, t)),
      el('p', { class: 'note' }, tl('Quantities that were not measured (arm height, tilts) stay as set by the calibrator.')),
    );
  };
  box.append(
    el('div', { class: 'note' }, tl('{0} measurements from the calibrator history (read-only). Select a recording:', state.measurements.length)),
    sel,
    el('label', { class: 'row' }, fill, el('span', {}, tl('fill in missing quantities from measurements of the same day'))),
    el('div', { class: 'row' }, el('span', {}, tl('value from the range')), which),
    el('div', { class: 'row' }, el('span', {}, tl('attribute the angle error to')), taeAs),
    el('div', { class: 'row' },
      el('button', { class: 'primary', onclick: apply }, tl('Set model from measurement')),
      el('button', { onclick: () => { resetState(); out.replaceChildren(); } }, tl('Cancel'))),
    out,
  );
  for (const x of [which, taeAs]) x.addEventListener('change', () => { if (state.applied) apply(); });
  sel.addEventListener('dblclick', apply);
  const wf = wowFlutterTable(state.records);
  if (wf.length) {
    box.append(el('h4', {}, tl('Wow & flutter (AP Track 10) and power supply')),
      el('table', {}, el('thead', {}, el('tr', {}, ...[tl('measurements'), 'n', tl('WRMS %'), tl('wow %'), tl('flutter %')].map((t) => el('th', {}, t)))),
        el('tbody', {}, ...wf.map((x) => el('tr', {}, el('td', {}, x.name), el('td', {}, x.n), el('td', {}, f(x.wrms, 3)), el('td', {}, f(x.wow, 3)), el('td', {}, f(x.flutter, 3)))))),
      el('p', { class: 'note' }, tl('Medians from the history. The group is determined only by the note text; wow also includes the eccentricity of the specific record, so do not take it as a property of the source.')));
  }
}

// ---------------------------------------------------------------- the setup (the models)
const SLOTS = [['turntable', 'turntable', tl('Turntable')], ['tonearm', 'tonearm', tl('Tonearm')], ['headshell', 'headshell', tl('Headshell')], ['cartridge', 'cartridge', tl('Cartridge')], ['psu', 'accessory', tl('Power supply')], ['socket', 'accessory', tl('Wall socket')]];

const modelLabel = (m) => tl(m.name) + (m._user ? tl(' (custom)') : m._shared ? tl(' (shared)') : '');

function candidates(slot, cat) {
  return state.all.filter((m) => m.category === cat && (cat !== 'accessory' || m.role === slot));
}

function pickModels() {
  const m = {};
  for (const [slot, cat] of SLOTS) {
    const list = candidates(slot, cat);
    const want = state.selected[slot];
    if (want === 'none' && cat === 'accessory') continue;
    m[slot] = list.find((x) => x.id === want) || list[0];
  }
  const missing = ['turntable', 'tonearm', 'headshell', 'cartridge'].filter((k) => !m[k]);
  if (missing.length) throw new Error(tl('A model is missing in the models/ folder: ') + missing.join(', '));
  return m;
}

// The calibrator data (history.json, setup.json) belong to the owner's setup - the one the model marks with `calibrator: true`.
const baseSetup = () => state.setups.find((x) => x.id === state.setupId);
const altCartridge = () => { const su = baseSetup(); return !!su && !!state.selected.cartridge && state.selected.cartridge !== su.slots.cartridge; };
const ownerSetup = () => !!state.models.tonearm && state.models.tonearm.calibrator !== false && (baseSetup()?.calibrator ?? false) && !altCartridge();

function loadModelsIntoScene() {
  state.models = pickModels();
  const arm = state.models.tonearm.physics;
  const mf = arm.manufacturer || { name: tl('Manufacturer'), d: arm.mountingDistance, beta: arm.offsetDeg };
  P.setLinear(!!arm.linear);
  P.setManufacturer(mf, arm.effLength);
  buildRefSelect();
  state.baseModel = { ...P.defaultParams(), ...modelParams(state.models) };
  state.factory = calibratorParams(state.baseModel, null).params;
  scene.setModels(state.models);
  setupAccessories();
  applyAccessories();
}

// A setup = a ready-made combination turntable + arm + headshell + cartridge + power supply.
function selectSetup(id) {
  const su = state.setups.find((x) => x.id === id);
  if (su) {
    state.setupId = id;
    state.selected = { psu: 'none', socket: 'none', ...su.slots };
    try { localStorage.setItem('vsa3d.setup', id); localStorage.removeItem('vsa3d.models'); } catch { /* private mode */ }
  } else state.setupId = 'custom';
}

function fillSetupSelect() {
  const sel = $('#setupSel');
  sel.replaceChildren(...state.setups.map((x) => el('option', { value: x.id }, modelLabel(x))), ...(state.setupId === 'custom' ? [el('option', { value: 'custom' }, tl('custom combination'))] : []));
  sel.value = state.setupId;
  const su = state.setups.find((x) => x.id === state.setupId);
  const alt = altCartridge();
  // the setup description is not displayed in the bar, it remains only as a tip on mouse hover
  const info = su ? (alt ? tl('alternative cartridge: {0}', tl(state.models.cartridge?.name || '')) : su.summary || '') : tl('setup assembled manually in the Setup tab');
  sel.title = [sel.selectedOptions[0]?.textContent, tl('Ready-made setup: turntable + arm + headshell + cartridge + power supply. After a change the whole 3D model is redrawn.'), info].filter(Boolean).join('\n');
  fillCartridgeSelect();
}

// A quick cartridge choice in the header: it replaces only the `cartridge` slot, the other parts of the setup stay.
function fillCartridgeSelect() {
  const sel = $('#cartSel');
  const own = baseSetup()?.slots.cartridge;
  sel.replaceChildren(...candidates('cartridge', 'cartridge').map((m) => el('option', { value: m.id }, modelLabel(m) + (m.id === own ? tl(' (original)') : ''))));
  sel.value = state.models.cartridge?.id || state.selected.cartridge || '';
  sel.title = [sel.selectedOptions[0]?.textContent, tl('An alternative cartridge on the same turntable and arm. The overhang is kept (the arm is recalculated to the stylus), the arm height (VTA) is set in the controls. Data from the calibrator are not transferred to another cartridge.')].filter(Boolean).join('\n');
}

// A change of one part of the setup (the Setup tab and the header). If only the cartridge changed, the base setup stays selected.
function changeSlot(slot, value) {
  state.selected[slot] = value;
  const sameAs = (x, skip) => SLOTS.every(([k]) => k === skip || (x.slots[k] || 'none') === (state.selected[k] || 'none'));
  const base = baseSetup();
  const same = state.setups.find((x) => sameAs(x));
  if (same) state.setupId = same.id;
  else if (base && slot === 'cartridge' && sameAs(base, 'cartridge')) state.setupId = base.id;       // only an alternative cartridge
  else state.setupId = 'custom';
  try { localStorage.setItem('vsa3d.models', JSON.stringify(state.selected)); localStorage.setItem('vsa3d.setup', state.setupId); } catch { /* private mode */ }
  reloadComponents();
}

function reloadComponents() {
  loadModelsIntoScene(); buildControls(); resetState(); buildHistoryTab(); buildSetupTab(state.info); fillSetupSelect();
  scene.update(effective(), state.view);
  dirty = true;
}

// ---------------------------------------------------------------- custom and shared models
// The order: built-in (also from VSA3D_MODELS) > shared on the server > custom in the browser. An exception: a model that I published on the server myself
// (I have its token) is overridden by my local copy - it is a work-in-progress edit that I have not yet published as an update.
const keyOfModel = (m) => `${m.category}/${m.id}`;
const mergeModels = (server, mine, owned = new Set()) => {
  const out = new Map(server.map((m) => [keyOfModel(m), m]));
  for (const m of mine) {
    const k = keyOfModel(m), cur = out.get(k);
    if (!cur || (cur._shared && owned.has(k))) out.set(k, m);
  }
  return [...out.values()];
};
const builtinKeys = () => new Set(state.serverModels.filter((m) => !m._shared).map(keyOfModel));
const sharedKeys = () => new Set(state.serverModels.filter((m) => m._shared).map(keyOfModel));
const ownedKeys = () => state.shareTokens.keys();

// The shared models from other users are checked here before use (the server checks only the shape and the limits): a faulty one is hidden
// so that it neither crashes nor burdens the browser. A setup that refers to a hidden model is hidden too.
function vetShared(models) {
  let ok = models.slice(); const bad = [];
  for (let round = 0; round < 3; round++) {
    const has = (c, i) => ok.some((m) => m.category === c && m.id === i);
    const next = [];
    for (const m of ok) {
      if (!m._shared) { next.push(m); continue; }
      const r = validateModel(m, { has });
      if (r.errors) { if (!bad.some((b) => b.model === m)) bad.push({ model: m, issues: r.issues.filter((i) => i.level === 'error').slice(0, 3) }); } else next.push(m);
    }
    if (next.length === ok.length) break;
    ok = next;
  }
  for (const b of bad) console.warn(`Shared model ${keyOfModel(b.model)} is not displayed: ${b.issues.map((i) => `${i.path} ${i.msg}`).join('; ')}`);
  return { ok, bad };
}

function applyServerInfo(info) {
  const v = vetShared(info.models);
  state.serverModels = v.ok;
  state.sharedInvalid = v.bad;
  state.shareInfo = info.publish || { enabled: false, reason: tl('the server does not support model sharing') };
}

// After a model is added, replaced or deleted: it refreshes the lists; it redraws the scene only when the model that is currently in use changed.
function catalogChanged() {
  state.all = mergeModels(state.serverModels, state.userStore.list(), ownedKeys());
  state.setups = state.all.filter((x) => x.category === 'setup');
  const stale = Object.values(state.models).some((m) => (m._user || m._shared) && state.all.find((x) => x.category === m.category && x.id === m.id)?._added !== m._added);
  if (state.setupId !== 'custom' && !state.setups.some((x) => x.id === state.setupId)) selectSetup(state.setups.find((x) => x.default)?.id || state.setups[0]?.id);
  if (stale || !state.setups.some((x) => x.id === state.setupId) && state.setupId !== 'custom') reloadComponents();
  else { buildSetupTab(state.info); fillSetupSelect(); }
}

// Loads the models from the server again (after publishing, an update or a removal; possibly changes from others).
async function refreshServer() {
  applyServerInfo(await getJSON('api/models'));
  catalogChanged();
}

function useUserModel(m) {
  if (m.category === 'setup') switchSetup(m.id, state.info);
  else if (m.category === 'accessory' && m.role === 'platform') { state.accy.platformId = m.id; state.accy.touched.platform = true; saveAccy(); applyAccessories(); buildControls(); }
  else changeSlot(m.category === 'accessory' ? m.role : m.category, m.id);
}

function switchSetup(id, info) {
  selectSetup(id);
  loadModelsIntoScene();
  buildControls();
  resetState();
  buildHistoryTab();
  buildSetupTab(info);
  fillSetupSelect();
  scene.update(effective(), state.view);
  scene.setCamera('overview');
  dirty = true;
}

function resetState() {
  const { params, preset } = calibratorParams(state.baseModel, state.setup);
  playback.reset(params.r);
  meters?.clear();
  state.base = { ...params };
  state.params = { ...params };
  state.preset = preset;
  state.ranges = null;
  state.applied = null;
  state.measParams = null;
  refreshAll();
  dirty = true;
}

function buildSetupTab(info) {
  const box = $('#tab-setup');
  box.textContent = '';
  for (const [slot, cat, title] of SLOTS) {
    const list = candidates(slot, cat);
    const sel = el('select', { class: 'wide' }, ...list.map((m) => el('option', { value: m.id }, modelLabel(m))));
    if (cat === 'accessory') sel.append(el('option', { value: 'none' }, tl('— do not show —')));
    sel.value = state.models[slot]?.id || 'none';
    sel.addEventListener('change', () => changeSlot(slot, sel.value));
    const m = state.models[slot];
    const spec = m ? el('details', {}, el('summary', {}, tl('parameters and sources')),
      el('table', {}, el('tbody', {}, ...Object.entries(m.specs || {}).map(([k, v]) => el('tr', {}, el('td', {}, k), el('td', {}, v))))),
      m.notes ? el('p', { class: 'note' }, m.notes) : null,
      m.sources?.length ? el('p', { class: 'note' }, tl('Sources: ') + m.sources.join('; ')) : null,
      el('p', { class: 'note' }, tl('File: ') + m._file)) : null;
    box.append(el('div', { class: 'ctl' }, el('div', { class: 'head' }, el('span', {}, el('b', {}, title))), sel, spec));
  }
  box.append(el('p', { class: 'note' }, tl('The selected setup sets all parts at once (selection in the header). A manual combination of parts from different setups may not fit together - the stand heights are tied to a specific turntable.')),
    el('p', { class: 'note' }, tl('New component: the "Custom models" button in the header (uploads a model from an LLM, saves it in this browser) or a .json file in the models/ folder + page reload.')),
    el('p', { class: 'note' }, info.dirs.join(' · ')),
    ...(info.errors.length ? [el('p', { class: 'note', style: 'color:var(--bad)' }, tl('Faulty models: ') + info.errors.join(' | '))] : []));
}

// ---------------------------------------------------------------- the screen refresh rate (the strobe)
// The strobe is drawn as the eye sees it at the given display: one frame lasts 1/Hz and captures several flashes. The frequency is measured by
// requestAnimationFrame (the shortest intervals between frames); if the measurement fails (a slow computer, the GPU off, a power-saving mode),
// it can be entered manually.
const hzProbe = { last: 0, d: [], n: 0 };
function probeDisplayHz(now) {
  const p = hzProbe;
  if (p.last) { const d = now - p.last; if (d > 2 && d < 100) p.d.push(d); if (p.d.length > 180) p.d.shift(); }
  p.last = now;
  if (++p.n % 45 || p.d.length < 60) return;
  const a = [...p.d].sort((x, y) => x - y);
  const low = a.slice(0, Math.ceil(a.length / 2));                      // slow frames (the load, an accelerated response) are not counted
  const med = low[Math.floor(low.length / 2)];
  const hz = snapHz(1000 / med);
  if (hz) { state.displayHz.detected = hz; refreshDisplayHz(); }
}
function currentDisplayHz() { const h = state.displayHz; return h.auto ? h.detected : h.hz; }
let hzUi = null;
function refreshDisplayHz() {
  const h = state.displayHz;
  scene && (scene.displayHz = currentDisplayHz());
  if (!hzUi) return;
  hzUi.auto.checked = h.auto;
  if (document.activeElement !== hzUi.num) hzUi.num.value = String(currentDisplayHz());
  hzUi.num.disabled = h.auto;
  hzUi.info.textContent = tl('detected: {0} Hz{1}', h.detected, h.auto ? tl(' (used)') : tl(' - the entered number is used'));
}
function displayHzControl() {
  const num = el('input', { type: 'number', min: 24, max: 500, step: 1 });
  const auto = el('input', { type: 'checkbox', checked: state.displayHz.auto });
  const info = el('i', { class: 'unit' });
  hzUi = { num, auto, info };
  auto.addEventListener('change', () => {
    state.displayHz.auto = auto.checked;
    if (!auto.checked) state.displayHz.hz = state.displayHz.detected;
    saveDisplayHz(); refreshDisplayHz();
  });
  num.addEventListener('change', () => {
    const v = Math.round(Number(num.value.replace(',', '.')));
    if (v >= 24 && v <= 500) { state.displayHz.hz = v; state.displayHz.auto = false; saveDisplayHz(); }
    refreshDisplayHz();
  });
  queueMicrotask(refreshDisplayHz);
  return el('div', { class: 'ctl' },
    el('div', { class: 'head' }, el('span', {}, tl('Screen refresh rate (strobe)')), num, el('i', { class: 'unit' }, 'Hz')),
    el('label', { class: 'row' }, auto, el('span', {}, tl('detect automatically'))),
    el('div', { class: 'help' }, tl('The strobe dots stand still at the correct speed only when the program knows how many times per second the screen is redrawn (usually 60 Hz). If the detected value does not match your screen, turn off automatic detection and enter it manually.')),
    info);
}
function saveDisplayHz() {
  try { localStorage.setItem('vsa3d.displayHz', state.displayHz.auto ? 'auto' : String(state.displayHz.hz)); } catch { /* private mode */ }
}
function loadDisplayHz() {
  try {
    const v = localStorage.getItem('vsa3d.displayHz');
    if (v && v !== 'auto' && Number(v) >= 24 && Number(v) <= 500) state.displayHz = { ...state.displayHz, auto: false, hz: Number(v) };
  } catch { /* private mode */ }
}

// ---------------------------------------------------------------- the record format, the mat, the puck, the plinth
const hasClamp = () => !!state.models.turntable?.groups?.clamp?.length;
const platformList = () => state.all.filter((m) => m.category === 'accessory' && m.role === 'platform');
const platformModel = () => platformList().find((m) => m.id === state.accy.platformId) || null;
const accyPuckKind = () => (state.accy.puckKind === 'model' && !hasClamp() ? 'puck' : state.accy.puckKind);
const accyPuckOn = () => state.accy.puckOn ?? hasClamp();

function saveAccy() {
  const a = state.accy;
  const o = { format: a.format, marks: a.marks, rec: a.touched.rec ? { w: a.recW, t: a.recT } : null, shim: a.touched.shim ? { ...a.shim } : null,
    mat: a.touched.mat ? { on: state.view.mat !== false, kind: a.matKind, t: a.matT } : null,
    puck: a.touched.puck ? { on: a.puckOn, kind: a.puckKind, g: a.puckG, d: a.puckD, h: a.puckH } : null, platform: a.touched.platform ? a.platformId : null };
  state.accySaved = o;
  try { localStorage.setItem('vsa3d.accy', JSON.stringify(o)); } catch { /* private mode */ }
}

// The format and the marks are always remembered; the mat, the puck and the plinth only if the user changed them in the simulation himself (otherwise the calibrator Setup data apply)
function loadAccy() {
  let o = null;
  try { o = JSON.parse(localStorage.getItem('vsa3d.accy') || 'null'); } catch { /* a corrupt entry */ }
  if (o?.format && LP_FORMATS[o.format]) state.accy.format = o.format;
  if (o?.marks && ['lp12', 'all', 'off'].includes(o.marks)) state.accy.marks = o.marks;
  state.accySaved = o;
}
function setupAccessories(reset = false) {
  const a = state.accy, su = state.setup && ownerSetup() ? state.setup : null;
  state.setupAcc = su ? { mat_mm: su.mat_mm > 0 ? su.mat_mm : null, mat_name: su.mat_name || '', puck_name: su.puck_name || '', puck_g: su.puck_g > 0 ? su.puck_g : null, rack_name: su.rack_name || '' } : null;
  const sa = state.setupAcc, saved = reset ? null : state.accySaved;
  a.touched = {};
  // the mat
  const sm = sa?.mat_mm > 0 ? (/hexmat/i.test(sa.mat_name) && Math.abs(sa.mat_mm - 3) < 0.6 ? { kind: 'hexmat', t: sa.mat_mm } : { kind: 'custom', t: sa.mat_mm }) : { kind: 'stock', t: 3 };
  if (matFixed() && sm.kind !== 'stock') {                                       // the fixed platter mat: the calibrator states the total thickness, the additional one is only the difference
    const extra = sm.t - stockMatT();
    if (extra > 0.3) { sm.kind = /hexmat/i.test(sa.mat_name) && Math.abs(extra - 3) < 0.6 ? 'hexmat' : 'custom'; sm.t = extra; } else { sm.kind = 'stock'; sm.t = 3; }
  }
  a.matKind = sm.kind; a.matT = sm.t; state.view.mat = true;
  if (saved?.mat) { a.matKind = saved.mat.kind; a.matT = saved.mat.t; state.view.mat = saved.mat.on !== false; a.touched.mat = true; }
  // the record (the weight / thickness) and the corrective shim: without a stored choice the reference record and no shim
  a.recW = 200; a.recT = REF_RECORD_MM; a.shim = { ...DEFAULT_SHIM };
  if (saved?.rec) { a.recW = saved.rec.w === 'custom' ? 'custom' : (RECORD_WEIGHTS.includes(Number(saved.rec.w)) ? Number(saved.rec.w) : 200); a.recT = Number(saved.rec.t) || REF_RECORD_MM; a.touched.rec = true; }
  if (saved?.shim) { a.shim = { ...DEFAULT_SHIM, ...saved.shim, on: saved.shim.on === true }; a.touched.shim = true; }
  // puck
  a.puckKind = sa?.puck_g ? 'custom' : 'model'; a.puckOn = sa?.puck_g || sa?.puck_name ? true : null; a.puckG = sa?.puck_g || 300; a.puckD = 80; a.puckH = 22;
  if (saved?.puck) { Object.assign(a, { puckKind: saved.puck.kind, puckOn: saved.puck.on, puckG: saved.puck.g, puckD: saved.puck.d, puckH: saved.puck.h }); a.touched.puck = true; }
  // the plinth: according to the name in the Setup (rack_name), otherwise none
  const want = sa?.rack_name?.trim().toLowerCase();
  const byName = want ? platformList().find((m) => m.id === want || m.name.toLowerCase().includes(want) || want.includes(m.name.toLowerCase().replace(/ \(.*$/, ''))) : null;
  a.platformId = byName?.id || 'none';
  if (saved?.platform) { a.platformId = saved.platform; a.touched.platform = true; }
}

function applyAccessories() {
  if (!scene || !state.models.turntable) return;
  const a = state.accy, k = matKind(a.matKind);
  scene.setRecordFormat(a.format);
  scene.setTaeMarks(a.marks);
  scene.setRecordThickness(recordThickness(recSel()));
  scene.setMat({ on: matSel().on, kind: a.matKind, t: curMatT(), stockT: stockMatT(), color: k.color, fixed: matFixed() });
  const kind = accyPuckKind();
  if (!accyPuckOn()) scene.setPuck('none');
  else if (kind === 'model') scene.setPuck('model');
  else scene.setPuck('custom', puckSpec({ kind, g: a.puckG, d: a.puckD, h: a.puckH }));
  scene.setPlatform(platformModel());
  updateStartFromLabel();
  dirty = true;
}
function updateStartFromLabel() {
  const o = document.querySelector('#startFrom option[value="lead"]');
  if (o) o.textContent = tl('from the edge (r {0})', fmt().rOut.toFixed(0));
}

// A format change: the stylus returns into the record range, the range of the radius slider is rebuilt; the test LP track bands exist only on 12″
function setFormat(id) {
  state.accy.format = id;
  const f = fmt(), lo = f.rIn - 3.3, hi = f.rOut + 1;
  seek.cancel();
  const r = Math.max(lo, Math.min(hi, playback.mode === 'static' ? state.params.r : playback.r));
  state.params.r = r; state.base.r = Math.max(lo, Math.min(hi, state.base.r));
  playback.reset(r);
  meters?.clear();
  saveAccy();
  applyAccessories();
  buildControls();
  if (state.custom) { rebuildCustomLP(); startCustomPlayback(); }                   // another format = another record: the needle goes back to the start of the track
  else if (f.testBands) followTrack(state.params.r);
  dirty = true;
}

// the accessories are built at once (the parts share the calculations), they are inserted into the control panel in parts:
// 'record' = the record format, weight and marks, 'mat' = the platter mat, 'shim' = the corrective shim, 'puck' = the puck / clamp, 'platform' = the plinth under the turntable (the puck and the plinth are in the View section)
let accyParts = null;
function accessoriesControl(part) {
  if (!accyParts) accyParts = buildAccessories();
  return accyParts[part];
}
function buildAccessories() {
  const a = state.accy;
  const head = (t) => el('div', { class: 'head', style: 'margin-top:8px' }, el('span', {}, el('b', {}, t)));
  const note = (t) => el('div', { class: 'help' }, t);
  const select = (opts, value, onchange) => { const x = el('select', { class: 'wide' }); for (const [v, t] of opts) x.append(el('option', { value: v }, t)); x.value = value; x.addEventListener('change', () => onchange(x.value)); return x; };
  const numField = (label, unit, value, min, max, step, onchange) => {
    const n = el('input', { type: 'number', min, max, step, value: String(value) });
    n.addEventListener('change', () => { const v = Number(n.value.replace(',', '.')); if (Number.isFinite(v)) onchange(Math.max(min, Math.min(max, v))); });
    return el('div', { class: 'head' }, el('span', {}, label), n, el('i', { class: 'unit' }, unit));
  };
  const boxRec = el('div', {}), boxMat = el('div', {}), boxShim = el('div', {}), boxPuck = el('div', {}), boxPlat = el('div', {});

  // the record weight / thickness: a thicker record has its surface higher → the arm is lower relative to it (the same as with a thicker mat)
  const cm = (x, d = 1) => decLoc(x.toFixed(d));
  const recSelect = select([...RECORD_WEIGHTS.map((w) => {
    const t = recordThickness({ w }), g = a.format === 'lp12' ? w : recordWeightFor(a.format, t);
    return [String(w), `${g} g · ≈ ${cm(t)} mm${w === 200 ? tl(' (reference, test LP)') : ''}`];
  }), ['custom', tl('custom thickness (mm below)')]], String(a.recW), (v) => { const prevT = recordThickness(recSel()); a.recW = v === 'custom' ? 'custom' : Number(v); if (v === 'custom') a.recT = prevT; a.touched.rec = true; accyChanged(); });
  const recThick = el('input', { type: 'number', min: RECORD_T_MIN, max: RECORD_T_MAX, step: 0.05 });
  recThick.addEventListener('change', () => { const v = Number(recThick.value.replace(',', '.')); if (Number.isFinite(v)) { a.recT = Math.max(RECORD_T_MIN, Math.min(RECORD_T_MAX, v)); a.touched.rec = true; accyChanged(); } });
  const recInfo = el('div', { class: 'help' });
  // the SRA change caused by the given `pillar` shift at the current setting (computed by comparing two solutions)
  const sraEffect = (dz) => { const q = effective(), r = state.params.r; return P.solve(q, { r }).sra - P.solve({ ...q, pillar: q.pillar + dz }, { r }).sra; };
  const refreshRecInfo = () => {
    const sel = recSel(), t = recordThickness(sel), d = recordDelta(sel), isCustom = a.recW === 'custom';
    recThick.disabled = !isCustom;
    recThick.value = t.toFixed(2);
    const g = a.format === 'lp12' ? '' : tl(' (≈ {0} g for a {1} record)', recordWeightFor(a.format, t), a.format === 'lp7' ? '7″' : '10″');
    recInfo.textContent = tl('Record thickness {0} mm{1}', cm(t, 2), g) + (Math.abs(d) > 0.004
      ? tl(' · the surface is {0} mm {1} than with the reference record {2} mm, the arm is {3} relative to the record → SRA {4}{5}°', cm(Math.abs(d), 2), d > 0 ? tl('higher') : tl('lower'), cm(REF_RECORD_MM), d > 0 ? tl('lower') : tl('higher'), sraEffect(d) >= 0 ? '+' : '−', cm(Math.abs(sraEffect(d)), 2))
      : tl(' · reference record (arm height as set)'));
  };

  // the record format and the record marks
  boxRec.append(head(tl('Record')),
    select(Object.values(LP_FORMATS).map((f) => [f.id, f.label]), a.format, setFormat),
    note(tl('7″ and 10″ are just for fun: they do not have the track bands of the test LP, the stylus is dropped and ends at the typical recording radii.')),
    head(tl('Record weight / thickness')),
    recSelect,
    el('div', { class: 'head' }, el('span', {}, tl('Thickness (custom)')), recThick, el('i', { class: 'unit' }, 'mm')),
    recInfo,
    note(tl('Weight is stated for a 12″ record; 7″ and 10″ records weigh less at the same thickness (in proportion to area). What matters is the thickness in the grooved area - the edge and label are thicker. The values are typical estimates from measurements; actual pressings differ by tenths of a mm.')),
    el('div', { class: 'head' }, el('span', {}, tl('Recording markers in the "TAE and LP" layer'))),
    select([['lp12', tl('12″: start 146.05 and end 60.33 mm')], ['all', tl('12″ + 10″ + 7″ (white, yellow, blue)')], ['off', tl('no markers')]], a.marks, (v) => { a.marks = v; saveAccy(); applyAccessories(); }),
    note(tl('The dashed circles show where the recording on the record usually starts and ends.')));

  // the mat
  const matInfo = el('div', { class: 'help' });
  const matOn = el('input', { type: 'checkbox', checked: state.view.mat !== false });
  const thick = el('input', { type: 'number', min: 0, max: MAT_MAX_MM, step: 0.1 });
  const fixed = matFixed();
  const matLabel = (m) => (m.id === 'stock' ? (fixed ? tl('none additional (only the fixed platter mat)') : tl('original ({0} mm)', cm(stockMatT()))) : (fixed ? tl('{0} - on top', m.label) : m.label));
  const matSelect = select(MATS.map((m) => [m.id, matLabel(m)]), a.matKind, (v) => { a.matKind = v; a.touched.mat = true; matChanged(); });
  const refreshMatInfo = () => {
    const t = curMatT(), d = pillarDelta(matSel(), stockMatT(), baseMatT());
    thick.disabled = !(matSel().on && a.matKind === 'custom');
    thick.value = (fixed ? extraMatThickness(matSel()) : t).toFixed(1);
    matSelect.disabled = !matSel().on;
    const c = cm;
    matInfo.textContent = (fixed ? tl('Fixed platter mat {0} mm', c(stockMatT())) + (t > stockMatT() + 0.005 ? tl(' + additional {0} mm = {1} mm', c(t - stockMatT()), c(t)) : '') : tl('Mat thickness {0} mm', c(t))) + (Math.abs(d) > 0.005 ? tl(' · the arm is {0} mm {1} relative to the record than with the {2} mm mat for which the set arm height applies', c(Math.abs(d)), d > 0 ? tl('lower') : tl('higher'), c(baseMatT())) : tl(' · arm height as set'));
  };
  const matChanged = () => accyChanged();
  matOn.addEventListener('change', () => { state.view.mat = matOn.checked; a.touched.mat = true; matChanged(); });
  thick.addEventListener('change', () => { const v = Number(thick.value.replace(',', '.')); if (Number.isFinite(v)) { a.matT = Math.max(0, Math.min(MAT_MAX_MM, v)); a.touched.mat = true; matChanged(); } });
  boxMat.append(
    fixed ? note(tl('The mat is a fixed part of this turntable\'s platter - it cannot be removed. Another mat can be placed on top.')) : el('label', { class: 'row' }, matOn, el('span', {}, tl('mat on the platter'))),
    matSelect,
    el('div', { class: 'head' }, el('span', {}, fixed ? tl('Thickness (custom additional)') : tl('Thickness (custom mat)')), thick, el('i', { class: 'unit' }, 'mm')),
    matInfo,
    note(fixed ? tl('An additional mat raises the record, and the arm is lower relative to it - the arm height (VTA) must be adjusted when changing it.')
      : tl('A thicker mat shifts the platter down relative to the record, so the arm is lower relative to it (and vice versa) - the arm height (VTA) must be adjusted when changing the mat. Without a mat the record lies directly on the platter.')));

  // the corrective shim between the headshell and the cartridge (e.g. WallyTools Corrective Shim): it corrects the angle at which the cantilever with the stylus is mounted
  const sh = a.shim;
  const shimOn = el('input', { type: 'checkbox', checked: sh.on });
  const shimBody = el('div', {});
  const shimInfo = el('div', { class: 'help' });
  const shimField = (label, unit, key, min, max, step) => {
    const n = el('input', { type: 'number', min, max, step, value: String(sh[key]) });
    n.addEventListener('change', () => { const v = Number(n.value.replace(',', '.')); if (Number.isFinite(v)) { sh[key] = Math.max(min, Math.min(max, v)); n.value = String(sh[key]); a.touched.shim = true; accyChanged(); } });
    return el('div', { class: 'head' }, el('span', {}, label), n, el('i', { class: 'unit' }, unit));
  };
  shimBody.append(shimField(tl('Correction angle (SRA/VTA)'), '°', 'angle', SHIM_ANGLE_MIN, SHIM_ANGLE_MAX, 0.1), shimField(tl('Azimuth (sideways tilt)'), '°', 'az', SHIM_AZ_MIN, SHIM_AZ_MAX, 0.05), shimField(tl('Thickness (medium)'), 'mm', 't', 0, SHIM_T_MAX, 0.1));
  shimOn.addEventListener('change', () => { sh.on = shimOn.checked; a.touched.shim = true; accyChanged(); });
  const refreshShimInfo = () => {
    shimBody.hidden = !sh.on;
    if (!sh.on) { shimInfo.textContent = tl('Without a shim the cartridge sits directly on the headshell (default).'); return; }
    const mount = state.models.cartridge?.physics.mount, sp = shimParams(sh, mount), q = effective(), q0 = { ...q, shimT: 0, shimAngle: 0, shimAz: 0 }, r = state.params.r;
    const s1 = P.solve(q, { r }), s0 = P.solve(q0, { r });
    const sg = (x) => `${x >= 0 ? '+' : '−'}${cm(Math.abs(x), 2)}`;
    const grown = sp.shimT > Math.max(0, Math.min(SHIM_T_MAX, Number(sh.t))) + 1e-9;
    shimInfo.textContent = tl('The stylus is {0} mm lower relative to the headshell{1}, the cartridge is tilted by {2}° (SRA/VTA) and {3}° (azimuth) · SRA {4}° → {5}° ({6}°), VTA {7}°, azimuth {8}° → {9}°', cm(sp.shimT), grown ? tl(' (a wedge with this tilt cannot be thinner than {0} mm)', cm(shimMinThickness(sp.shimAngle, sp.shimAz, shimFootprint(mount)))) : '', sg(sp.shimAngle), sg(sp.shimAz), cm(s0.sra, 2), cm(s1.sra, 2), sg(s1.sra - s0.sra), sg(s1.vta - s0.vta), sg(s0.azimuth), sg(s1.azimuth));
  };
  boxShim.append(
    el('label', { class: 'row' }, shimOn, el('span', {}, tl('use a correction shim'))),
    shimBody, shimInfo,
    note(tl('A shim (e.g. WallyTools, a resin wedge, angle +3 to −10°) corrects an inaccurately mounted cantilever or cartridge stylus: by tilting the whole cartridge it changes SRA and VTA without changing the arm height. A negative angle = the same direction as if the arm were lowered (SRA decreases). Azimuth (sideways tilt, ±3°) is the second axis of the wedge: a positive value increases the azimuth by this angle, so an error of −0.2° is corrected by +0.2°. The shim thickness lowers the stylus, so it also has the effect of lowering the arm. The manufacturer does not state the thickness - enter it according to your piece.')));

  const accyInfos = () => { refreshRecInfo(); refreshMatInfo(); refreshShimInfo(); };
  function accyChanged() { userChanged(); saveAccy(); applyAccessories(); accyInfos(); const q = effective(); renderValues(P.solve(q), q); drawChart(); broadcast(); }
  accyInfos();

  // the puck / clamp
  const puckOn = el('input', { type: 'checkbox', checked: accyPuckOn() });
  const kinds = PUCKS.filter((x) => x.id !== 'model' || hasClamp());
  const custom = el('div', { class: 'ctl' });
  const puckInfo = el('div', { class: 'help' });
  const refreshPuck = () => {
    const kd = accyPuckKind(), spec = kd === 'model' ? null : puckSpec({ kind: kd, g: a.puckG, d: a.puckD, h: a.puckH });
    custom.hidden = kd !== 'custom' || !accyPuckOn();
    puckInfo.textContent = !accyPuckOn() ? tl('The record lies without a puck.') : spec ? tl('Puck ≈ {0} g, Ø {1} mm, height {2} mm. Appearance only for now - the effect on vibration damping and flattening a warped record will be added to the calculation later.', Math.round(spec.g), spec.d.toFixed(0), spec.h.toFixed(0)) : tl('Clamp according to the turntable model.');
  };
  const puckChanged = () => { a.touched.puck = true; saveAccy(); applyAccessories(); refreshPuck(); };
  puckOn.addEventListener('change', () => { a.puckOn = puckOn.checked; puckChanged(); });
  custom.append(numField(tl('Weight'), 'g', a.puckG, 0, 3000, 10, (v) => { a.puckG = v; puckChanged(); }), numField(tl('Diameter'), 'mm', a.puckD, 30, 140, 1, (v) => { a.puckD = v; puckChanged(); }), numField(tl('Height'), 'mm', a.puckH, 5, 80, 1, (v) => { a.puckH = v; puckChanged(); }));
  boxPuck.append(
    el('label', { class: 'row' }, puckOn, el('span', {}, tl('puck or clamp on the record'))),
    select(kinds.map((x) => [x.id, x.id === 'model' ? tl('original clamp of the model') : x.label]), accyPuckKind(), (v) => { a.puckKind = v; puckChanged(); }),
    custom, puckInfo);
  refreshPuck();

  // the plinth
  const plat = platformList();
  const platInfo = el('div', { class: 'help' });
  const platTable = el('div', {});
  const refreshPlat = () => {
    const m = platformModel();
    platTable.textContent = '';
    if (!m) { platInfo.textContent = tl('The turntable stands directly on the shelf.'); return; }
    const pts = m.physics.isolation?.points || [];
    platInfo.textContent = tl('Height {0} mm - the chassis is that much higher above the shelf.', m.physics.height) + (m.physics.mass_kg ? tl(' Weight ≈ {0} kg.', decLoc(m.physics.mass_kg)) : '') + (pts.length ? '' : tl(' The manufacturer does not publish the vibration damping.'));
    if (pts.length) {
      platTable.append(el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, 'f [Hz]'), el('th', {}, tl('transmission')), el('th', {}, tl('attenuation')))),
        el('tbody', {}, ...pts.map((q) => el('tr', {}, el('td', {}, q.hz), el('td', {}, q.transmissibility_pct != null ? q.transmissibility_pct + ' %' : ''), el('td', {}, `${decLoc(q.db.toFixed(1))} dB`))))),
        el('div', { class: 'help' }, tl('{0}. The data are for comparison; the simulation and analysis results do not change.', m.physics.isolation.source)));
    }
  };
  boxPlat.append(el('div', { class: 'head', style: 'margin-top:8px' }, el('span', {}, tl('Stand under the turntable'))),
    select([['none', tl('— no stand —')], ...plat.map((m) => [m.id, modelLabel(m)])], a.platformId, (v) => { a.platformId = v; a.touched.platform = true; saveAccy(); applyAccessories(); refreshPlat(); }),
    platInfo, platTable);
  refreshPlat();
  return { record: boxRec, mat: boxMat, shim: boxShim, puck: boxPuck, platform: boxPlat };
}

// ---------------------------------------------------------------- the platter motor (Play / Stop)
function toggleMotor() {
  const sp = scene.spin;
  if (!sp) return;
  sp.toggle();
  state.view.spin = true; refreshControl('spin');
  updateMotorUi(true);
}
const motorText = (sp) => {
  const f1 = (x) => decLoc(x.toFixed(1));
  const ph = sp.phase;
  if (ph === 'running') return tl('{0} rpm', f1(sp.rpm));
  if (ph === 'rising') return tl('spinning up {0} / {1} rpm', f1(sp.rpm), f1(sp.target));
  if (ph === 'coasting') return tl('coasting down {0} rpm', f1(sp.rpm));
  return tl('platter stopped');
};
let motorUiKey = '';
function updateMotorUi(force = false) {
  const sp = scene?.spin;
  if (!sp) return;
  const b = $('#btnMotor');
  const run = sp.running;
  const key = `${run}|${sp.phase}|${Math.round(sp.rpm * 10)}`;
  if (!force && key === motorUiKey) return;
  motorUiKey = key;
  b.textContent = run ? tl('■ Stop platter') : tl('▶ Play platter');
  b.classList.toggle('active', !run);
  b.title = run ? tl('Turns off the motor: the platter with the record gradually coasts to a stop (as on a real turntable). Pressing again spins it up to the selected speed.')
    : tl('Turns on the motor: the platter spins up to the selected speed according to the start-up of the selected turntable.');
  $('#motorInfo').textContent = motorText(sp);
}

// ---------------------------------------------------------------- the connection with the groove window
function broadcast() {
  channel?.postMessage({ type: 'state', params: effective(), ranges: state.ranges, cartridge: state.models.cartridge?.name, applied: state.applied ? measurementLabel(state.applied) : null, spin: scene?.spin ? scene.spin.ratio : 1, signal: { id: state.signal, freq: state.freq, level: state.level } });
}
if (channel) channel.onmessage = (e) => {
  if (e.data?.type === 'hello') broadcast();
  if (e.data?.type === 'signal') { setSignal(e.data.id, e.data.freq, e.data.level, false); }
};

// ---------------------------------------------------------------- test track
const kHz = (v) => (v >= 1000 ? (v / 1000).toFixed(2) + ' kHz' : Math.round(v) + ' Hz');
// A signal = a track on the record: the record in 3D shows the layout of the side the track is on, and the arm moves over its band.
// The frequency/level sliders call setSignal with the same id - then the arm does not move. move = false: without moving (the first setting at start).
function setSignal(id, freq = null, level = null, send = true, move = true, auto = false) {
  let s = signalById(id);
  // the user chose another test LP track: the custom record is cancelled and the sound returns to the generated track
  if (state.custom && s.id !== 'file' && s.id !== 'silent' && !auto) { deactivateCustomLP({ restore: false }); s = signalById(id); }
  const changed = s.id !== state.signal;
  state.signal = s.id;
  state.autoSilent = auto && s.id === 'silent';                        // a silent groove was chosen automatically according to the stylus position
  const lay = layoutForSignal(s.id);
  if (lay.active.length) { scene?.setRecordLayout(lay); state.layoutKey = lay.key; setLayoutHint(lay.key); }                  // a silent groove stays on the side shown so far
  if (changed && move) seekToSignal(s.id);
  state.freq = s.freq ? freq ?? s.freq.def : null;
  state.level = s.level ? level ?? s.level.def : null;
  sigCache = null;
  meters?.clear();
  $('#signal').value = s.id;
  $('#freqBox').hidden = !s.freq;
  $('#levelBox').hidden = !s.level;
  if (s.freq) { $('#freq').value = Math.round((1000 * Math.log(state.freq / s.freq.min)) / Math.log(s.freq.max / s.freq.min)); $('#freqVal').textContent = kHz(state.freq); }
  if (s.level) { Object.assign($('#lvl'), { min: s.level.min, max: s.level.max, value: state.level }); $('#levelVal').textContent = `${state.level > 0 ? '+' : ''}${state.level} dB`; }
  if (send) broadcast();
}
function seekToSignal(id) {
  if (!fmt().testBands && !state.custom) { seek.cancel(); return; }    // the test LP track bands exist only on a 12″ record
  const target = state.custom && id === 'file' ? dropRadius(state.custom.lp) : trackRadiusForSignal(id);
  if (target == null) { seek.cancel(); return; }                       // a silent groove: the arm stays where it is
  const lay = layoutForSignal(id);
  const r = playback.mode === 'static' ? state.params.r : playback.r;
  const here = bandAt(lay, r);
  if (here && lay.active.includes(here.n) && !seek.active) return;     // the stylus is already on a track with this signal (e.g. a sweep is on two tracks)
  seek.start(playback, r, target);
}
// Following the stylus position: after the stylus is moved (the radius slider, playback) the track the stylus is over is selected (the signal, the record side
// does not change); a gap between tracks = a silent groove. It is not selected for the reference signals (except an automatically chosen silent groove)
// nor during an automatic arm move (the target was determined by the track selection) and it can be turned off with the “by stylus position” checkbox.
function followTrack(r) {
  if (!state.followTrack || (!fmt().testBands && !state.custom) || (seek.active && !seek.dragging) || !Number.isFinite(r)) return;
  if (signalById(state.signal).lp === '—' && !state.autoSilent) return;
  const id = signalAtRadius(state.layoutKey, r, state.signal);
  if (id !== state.signal) setSignal(id, null, null, true, false, true);
}
function applyR(r) {                                                    // writing the radius during the arm move
  state.params.r = r; playback.r = r;
  if (seek.dragging) {                                                  // the user is holding the slider: it does not move, only the number is updated; the track under the stylus is selected continuously
    const n = controls.get('r')?.numb;
    if (n && document.activeElement !== n) n.value = r.toFixed(controls.get('r').item.digits);
    followTrack(r);
  } else refreshControl('r');
  dirty = true;
}
function signalData() {
  if (!sigCache) {
    const comps = signalById(state.signal).comps({ freq: state.freq, level: state.level });
    sigCache = { comps, latPk: signalStats(comps).latPk };
  }
  return sigCache;
}

// ---------------------------------------------------------------- a custom record from an uploaded file
// The file becomes the only track of a custom record (customlp.js): the band has the real length, the needle drops ≈ 0.75 s before its start,
// the sound plays from the stylus position and the groove is cut from the file samples (filesignal.js).
const fileLabel = (name) => tl('Custom track: {0}', name);
function syncFileOption() {
  const sel = $('#signal');
  sel.querySelector('optgroup[data-file]')?.remove();
  if (!state.custom) return;
  const og = el('optgroup', { label: tl('Custom file'), 'data-file': '1' }, el('option', { value: 'file' }, fileLabel(state.custom.file.name)));
  sel.prepend(og);
}
function rebuildCustomLP() {
  const c = state.custom, f = fmt();
  const lp = makeCustomLP({ durS: c.file.dur, name: c.file.name, fmt: f, pitchUm: state.params.pitchUm, rpm: audio?.cutRpm || 100 / 3,
    titles: { title: tl('Custom record'), short: tl('custom track {0}', clock(c.file.dur)), labelTitle: 'CUSTOM LP' } });
  lp.ver = ++customVer;
  c.lp = lp; c.fmtId = f.id;
  setCustomLayout(lp);
  if (Math.abs(lp.pitchUm - state.params.pitchUm) > 0.5) { state.params.pitchUm = lp.pitchUm; refreshControl('pitchUm'); }     // a long track: the groove is compressed so that it fits
  const lay = layoutForSignal('file');
  scene?.setRecordLayout(lay); state.layoutKey = lay.key; setLayoutHint(lay.key);
  dirty = true;
  return lp;
}
function activateCustomLP(file) {
  if (!file) return;
  const prev = state.custom?.prev ?? { signal: state.signal, freq: state.freq, level: state.level, layoutKey: state.layoutKey };
  state.custom = { file, prev, lp: null, fmtId: null };
  registerFileSignal(file.sig.comps, fileLabel(file.name));
  rebuildCustomLP();
  syncFileOption();
  sigCache = null;
  setSignal('file', null, null, true, false);
  startCustomPlayback();
}
function deactivateCustomLP({ restore = true } = {}) {
  const c = state.custom;
  if (!c) return;
  state.custom = null; state.pendingDrop = null;
  registerFileSignal(null); setCustomLayout(null); sigCache = null;
  syncFileOption();
  if (audio && audio.source === 'file') audio.setSource('track', false);
  const pv = c.prev;
  state.layoutKey = pv.layoutKey; setLayoutHint(pv.layoutKey);
  scene?.setRecordLayout({ ...layoutOf(pv.layoutKey), active: [] });
  if (restore) setSignal(pv.signal, pv.freq, pv.level, true, true);
  dirty = true;
}
const customDropR = () => {
  const pe = effective();
  return dropRadius(state.custom.lp) - (pe.ndWall || 1) * (pe.ndOffsetUm || 0) / 1000;
};
// the stylus to the start of the track: the drop 0.75 s before the music, in real time; if the platter is not yet at full speed, the needle waits above the groove
function startCustomPlayback() {
  const c = state.custom;
  if (!c) return;
  // the needle drops off the groove center (ndOffsetUm); the arm is lowered that much further so that the drop comes ≈ 0.75 s before the start of the track
  const r = customDropR();
  seek.cancel(); state.pendingDrop = null;
  state.params.r = r; refreshControl('r');
  playback.hold(r, effective());
  state.view.spin = true; refreshControl('spin');
  scene.spin?.start();
  if ((scene.spin ? scene.spin.ratio : 1) >= 0.985) releaseDrop(); else state.pendingDrop = { r };
  setPaused(false);
  meters?.clear();
  followTrack(r);
  state.refocus = 3;                                                  // the views that do not follow the stylus move to it after the position is recomputed
  dirty = true;
}
function releaseDrop() {
  state.pendingDrop = null;
  playback.realtime = true;
  playback.lower();
}
// the views of the stylus (magnification, cartridge, the stylus in the groove …) that do not follow the tracked point return to the stylus at the new position
function refocusViews() {
  const vs = scene.views;
  for (let i = 0; i < vs.count; i++) {
    const v = vs.views[i];
    if (v.anchorKind === 'tip' && !v.follow) vs.setPreset(i, v.preset, { animate: true });
  }
}

// ---------------------------------------------------------------- playback
function dropNeedle(e) {
  state.pendingDrop = null;
  if (seek.active) applyR(seek.target);                                // the arm was still moving: the move over the track is completed
  seek.cancel();
  const r = state.custom && state.startFrom === 'lead' ? customDropR() : state.startFrom === 'lead' ? fmt().rOut - 0.05 : state.params.r;
  if (state.custom) { state.params.r = r; refreshControl('r'); }
  playback.start(r, effective(), { realtime: e?.realtime === true || !!state.custom });     // a custom file: the drop in real time (the drop sound and the music must not drift apart)
  state.params.r = r;
  followTrack(r);
  state.view.spin = true; refreshControl('spin');
  scene.spin?.start();                                                  // lowering the needle also turns the motor on
  setPaused(false);
  meters.clear();
  dirty = true;
}
function toggleCue() {
  seek.cancel();
  state.pendingDrop = null;
  if (playback.mode === 'raised' || playback.mode === 'raising') playback.lower();
  else playback.lift();
  setPaused(false);
}
function setPaused(v) {
  state.paused = v;
  $('#btnPause').textContent = v ? tl('▶ Resume') : tl('⏸ Pause');
  $('#btnPause').classList.toggle('active', v);
}
function setViews(n) {
  state.views = n;
  scene.setViewCount(n);
  for (const b of document.querySelectorAll('#viewCount button[data-views]')) b.classList.toggle('active', Number(b.dataset.views) === n);
  try { localStorage.setItem('vsa3d.views', String(n)); } catch { /* private mode */ }
}

const clock = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
function playInfo(dyn, p) {
  const r = `r ${p.r.toFixed(1)} mm`;
  if (state.paused) return tl('paused · {0}', r);
  if (dyn.mode === 'static') return tl('stylus stands at {0} (no advance)', r);
  if (dyn.mode === 'lowering') return tl('lift descending · stylus {0} mm above the groove{1}', Math.max(0, dyn.tip).toFixed(2), dyn.slow > 1 ? tl(' · slowed down {0}×', dyn.slow) : '');
  if (dyn.mode === 'raising') return dyn.ended ? tl('end of side · arm is lifting') : tl('arm is lifting');
  if (dyn.mode === 'raised') return tl('{0}needle lifted · {1}', dyn.ended ? tl('end of side · ') : '', r);
  if (playback.inDrop) return tl('impact {0} mm/s · ring-down {1} / {2} Hz, ζ {3}{4}{5}', dyn.touchSpeed.toFixed(1), dyn.f0v.toFixed(1), dyn.f0.toFixed(1), dyn.zeta.toFixed(2), dyn.bounces ? tl(' · bounces {0}', dyn.bounces) : '', dyn.slow > 1 ? tl(' · slowed down {0}×', dyn.slow) : '');
  if (state.custom) {
    const t = timeAtRadius(state.custom.lp, p.r);
    return tl('playing · {0} · track {1} / {2} · advance {3} µm/s{4}', r, t < 0 ? `−${clock(-t)}` : clock(t), clock(state.custom.lp.playS), (travelSpeed(p) * 1000).toFixed(0), state.accel > 1 ? ` ×${state.accel}` : '');
  }
  return tl('playing · {0} · time on record {1} · advance {2} µm/s{3}', r, clock(dyn.playedS), (travelSpeed(p) * 1000).toFixed(0), state.accel > 1 ? ` ×${state.accel}` : '');
}

// ---------------------------------------------------------------- start
async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

async function start() {
  loadDisplayHz();
  loadAccy();
  const [info, hist] = await Promise.all([getJSON('api/models'), getJSON('api/history')]);
  state.shareTokens = new ShareTokens();
  applyServerInfo(info);
  state.userStore = new UserModels(await openBackend());
  try { await state.userStore.load(); } catch (e) { console.warn('The custom models could not be loaded:', e); }
  state.all = mergeModels(state.serverModels, state.userStore.list(), ownedKeys());
  state.setup = hist.setup;
  state.records = hist.records;
  state.measurements = buildMeasurements(hist.records);
  state.setups = state.all.filter((x) => x.category === 'setup');
  let savedSetup = null;
  try { P.setReference(localStorage.getItem('vsa3d.ref') || 'project'); } catch { /* private mode */ }
  try { savedSetup = localStorage.getItem('vsa3d.setup'); state.selected = JSON.parse(localStorage.getItem('vsa3d.models') || '{}'); } catch { state.selected = {}; }
  const savedSel = state.selected;
  state.info = info;
  if (savedSetup === 'custom' && Object.keys(state.selected).length) state.setupId = 'custom';
  else {
    selectSetup(state.setups.find((x) => x.id === savedSetup)?.id || state.setups.find((x) => x.default)?.id || state.setups[0]?.id);
    // only the cartridge swap is remembered (the other parts belong to the setup)
    const alt = savedSel?.cartridge;
    if (alt && state.setupId !== 'custom' && alt !== state.selected.cartridge && state.all.some((m) => m.category === 'cartridge' && m.id === alt)) {
      state.selected.cartridge = alt;
      try { localStorage.setItem('vsa3d.models', JSON.stringify(state.selected)); } catch { /* private mode */ }
    }
  }

  mountLangPicker($('#langHost'));
  onBeforeLangChange(() => { try { sessionStorage.setItem('vsa3d.langState', JSON.stringify(captureState())); } catch { /* private mode */ } });
  scene = new Scene3D($('#view3d'));
  loadModelsIntoScene();
  const init = calibratorParams(state.baseModel, state.setup);
  state.base = { ...init.params }; state.params = { ...init.params }; state.preset = init.preset;
  buildControls();
  buildHistoryTab();
  buildSetupTab(info);
  fillSetupSelect();
  $('#setupSel').addEventListener('change', (e) => switchSetup(e.target.value, info));
  $('#cartSel').addEventListener('change', (e) => changeSlot('cartridge', e.target.value));
  wire();
  wireLayout();
  const share = new ShareClient({ tokens: state.shareTokens, askPassword: async (bad) => {
    let pw = null;
    try { pw = sessionStorage.getItem('vsa3d.publishPw'); } catch { /* private mode */ }
    if (pw && !bad) return pw;
    pw = prompt(bad ? tl('Wrong password. Enter the password for publishing models:') : tl('The server requires a password for publishing models:'));
    try { if (pw) sessionStorage.setItem('vsa3d.publishPw', pw); else sessionStorage.removeItem('vsa3d.publishPw'); } catch { /* private mode */ }
    return pw || null;
  } });
  const modelDlg = initModelDialog({
    userModels: state.userStore, builtinKeys, sharedKeys, ownedKeys, allModels: () => state.all, onChanged: async () => catalogChanged(), useModel: useUserModel,
    share, shareInfo: () => state.shareInfo, sharedModels: () => state.serverModels.filter((m) => m._shared), invalidShared: () => state.sharedInvalid, reloadServer: refreshServer,
  });
  $('#btnModels').addEventListener('click', () => modelDlg.open());
  scene.update(effective(), state.view);
  scene.setCamera('overview');
  window.vsa3d = { state, scene, modelDlg, P, playback, seek, setViews, setSignal, dropNeedle, setPaused, setDirty: () => { dirty = true; refreshAll(); } };

  meters = new ForceMeters($('#gH'), $('#gV'), $('#gHText'), $('#gVText'));
  audio = new AudioController(document, {
    onFile: (file) => (file ? activateCustomLP(file) : deactivateCustomLP()),
    onSource: (src) => (src === 'file' ? activateCustomLP(audio.file) : deactivateCustomLP()),
    onCut: () => { sigCache = null; dirty = true; },
    onCutRpm: () => { if (state.custom) { rebuildCustomLP(); startCustomPlayback(); } },        // a different cutting speed = a different band length on the record: the needle goes back to the start of the track
  });
  window.vsa3d.audio = audio;
  const warpPanel = new WarpPanel($('#warppanel'));
  let saved = 1;
  try { saved = Number(localStorage.getItem('vsa3d.views')) || 1; } catch { /* private mode */ }
  setViews(Math.max(1, Math.min(3, saved)));
  setSignal(state.signal, null, null, false, false);
  playback.reset(state.params.r);
  try {                                                                   // the state stored before the language change
    const raw = sessionStorage.getItem('vsa3d.langState');
    if (raw) { sessionStorage.removeItem('vsa3d.langState'); applyState(JSON.parse(raw)); }
  } catch { /* the stored state cannot be used - it starts from scratch */ }

  let last = performance.now(), chartTimer = 0, slowTimer = 0, overlayAt = 0, overlayR = 0, prevMode = 'static', ratioSent = 1, wasDragging = false;
  const frame = (now) => {
    const dtReal = Math.min(0.05, (now - last) / 1000);
    last = now;
    const dt = state.paused ? 0 : dtReal;
    let p = effective();
    probeDisplayHz(now);
    scene.tick(dt, p, dtReal);
    const ratio = scene.spin ? scene.spin.ratio : 1;                        // the actual / chosen speed: they determine the groove speed and the arm advance

    // the arm dynamics (the drop, the oscillation, the advance towards the spindle)
    const phi = state.view.spin ? scene.phi : 0;
    const tip = scene.sol ? scene.sol.arm.tip : [p.r, 0, 0];
    if (state.custom) {                                                      // a custom record: it follows the format and the groove pitch; the needle waits for full speed
      const c = state.custom;
      if (c.fmtId !== fmt().id || Math.abs(c.lp.pitchUm - p.pitchUm) > 0.5) rebuildCustomLP();
      if (state.pendingDrop && ratio >= 0.985) releaseDrop();
    }
    seek.step(dtReal, playback, applyR);
    if (wasDragging && !seek.active) { followTrack(state.params.r); refreshControl('r'); dirty = true; }
    wasDragging = seek.dragging;
    if (playback.mode === 'static') playback.r = state.params.r;
    const still = { ...p, warp: 0, wobble: 0 };
    const surf = p.warp || p.wobble ? (a) => P.surfaceHeight(p, tip[0], tip[1], a) - P.surfaceHeight(still, tip[0], tip[1], a) : null;
    const dyn = playback.step(dt, { p, phi, theta: Math.atan2(tip[1], tip[0]), omega: state.view.spin ? scene.omega || 0 : 0, rpmFactor: ratio, rIn: state.custom ? Math.max(fmt().rIn, state.custom.lp.rEnd) : fmt().rIn, accel: state.accel, dropSlow: state.dropSlow, surf });
    if (playback.mode !== 'static') { state.params.r = playback.r; p = effective(); }
    if (playback.mode === 'playing') followTrack(playback.r);
    if (state.view.spin) tg += (dt * ratio) / Math.pow(10, state.slow);       // the groove time (slowed down, proportional to the speed)
    if (Math.abs(ratio - ratioSent) > 0.004 || (ratio === 0) !== (ratioSent === 0)) { ratioSent = ratio; channel?.postMessage({ type: 'spin', ratio }); }
    updateMotorUi();

    const sig = signalData();
    // a custom file: the groove shows exactly what is playing (the sound position); without sound the position comes from the stylus radius. It runs in real time (the slow-down does not apply).
    let tgUse = tg;
    if (state.custom && state.signal === 'file') tgUse = audio?.grooveTime() ?? timeAtRadius(state.custom.lp, p.r);
    const moved = Math.abs(p.r - overlayR) > 0.05 || p.ecc || p.warp || p.wobble;
    const overlay = dirty || (moved && now - overlayAt > 200);
    if (overlay) { overlayAt = now; overlayR = p.r; }
    scene.update(p, state.view, { skipOverlay: !overlay, dyn, groove: { comps: sig.comps, t: tgUse, latPk: sig.latPk } });
    scene.diagSig = { id: state.signal, latPk: sig.latPk };
    if (state.refocus > 0 && --state.refocus === 0) refocusViews();

    // the instantaneous forces (always from the real, non-highlighted values)
    const real = P.solve(p, { phi });
    const st = stateAt(makeConfig(sig.comps, real, p), tgUse);
    const inst = instantForces(st, dyn, p);
    meters.push({ inst, vtf: real.vtf_mN, skate: dyn.contact ? real.forces.skate : 0, antiskate: real.forces.antiskate, mu: p.mu, paused: state.paused || dt === 0 });
    window.vsa3d.live = { dyn, inst, st, tg: tgUse };
    audio.update({ sig: signalById(state.signal), freq: state.freq, level: state.level, p, real, dyn, ratio, rpm: scene.spin ? scene.spin.rpm : p.rpm, paused: state.paused, spinOn: !!state.view.spin,
      accel: state.accel, fileT: state.custom ? timeAtRadius(state.custom.lp, p.r) : null, playS: state.custom?.lp.playS });

    const modeChanged = dyn.mode !== prevMode;
    prevMode = dyn.mode;
    if (dirty) {
      dirty = false;
      renderValues(P.solve(p), p);
      drawBubble();
      const ex = state.view.exaggeration;
      $('#banner').hidden = ex === 1;
      $('#banner').textContent = tl('Angular errors are highlighted ×{0} in 3D (the numbers are real)', ex);
      clearTimeout(chartTimer);
      chartTimer = setTimeout(drawChart, 60);
      broadcast();
    }
    if (now - slowTimer > 250 || modeChanged) {                              // the data that change during playback
      slowTimer = now;
      $('#playInfo').textContent = playInfo(dyn, p);
      $('#slowVal').textContent = state.custom && state.signal === 'file' ? tl('real time (custom file)') : `${Math.round(Math.pow(10, state.slow)).toLocaleString(locale)}×`;       // a short entry; the meaning is in the slider tip
      $('#btnCue').textContent = dyn.mode === 'raised' || dyn.mode === 'raising' ? tl('⤓ Lower lift') : tl('⤒ Raise');
      scene.views.setNote(dyn.mode !== 'static' && dyn.tip > 0.02 ? tl('stylus {0} mm above the groove', dyn.tip.toFixed(2)) : '');
      if ((dyn.mode === 'playing' || modeChanged) && dyn.mode !== 'static' && !seek.dragging && Math.abs(Number(controls.get('r')?.numb?.value) - p.r) >= 0.1) {
        refreshControl('r'); renderValues(P.solve(p), p); drawChart(); broadcast();
      }
    }
    scene.render();
    const dv = scene.detailView == null ? null : scene.views.views[scene.detailView];      // a view with the groove detail
    warpPanel.update({ rect: dv?.rect, p, s: real, phi, dyn, omega: state.view.spin ? scene.omega || 0 : 0 });
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

function wireTransport() {
  const sel = $('#signal');
  const groups = { '—': tl('Reference'), ap: 'AP Ultimate Analogue Test LP', ortofon: 'Ortofon Test Record' };
  for (const [lp, label] of Object.entries(groups)) {
    const og = el('optgroup', { label });
    for (const s of SIGNALS.filter((x) => x.lp === lp)) og.append(el('option', { value: s.id }, s.label));
    sel.append(og);
  }
  sel.addEventListener('change', () => setSignal(sel.value));
  const fol = $('#followTrack');
  try { state.followTrack = localStorage.getItem('vsa3d.follow') !== '0'; } catch { /* private mode */ }
  fol.checked = state.followTrack;
  fol.addEventListener('change', () => {
    state.followTrack = fol.checked;
    try { localStorage.setItem('vsa3d.follow', fol.checked ? '1' : '0'); } catch { /* private mode */ }
    if (fol.checked) followTrack(playback.mode === 'static' ? state.params.r : playback.r);
  });
  $('#freq').addEventListener('input', (e) => { const s = signalById(state.signal); setSignal(s.id, s.freq.min * Math.pow(s.freq.max / s.freq.min, Number(e.target.value) / 1000), null); });
  $('#lvl').addEventListener('input', (e) => setSignal(state.signal, null, Number(e.target.value)));
  $('#slow').value = state.slow;
  $('#slow').addEventListener('input', (e) => { state.slow = Number(e.target.value); });
  $('#btnDrop').addEventListener('click', dropNeedle);
  $('#btnPause').addEventListener('click', () => setPaused(!state.paused));
  $('#btnCue').addEventListener('click', toggleCue);
  $('#btnMotor').addEventListener('click', toggleMotor);
  $('#startFrom').addEventListener('change', (e) => { state.startFrom = e.target.value; });
  $('#accel').addEventListener('change', (e) => { state.accel = Number(e.target.value); });
  $('#dropSlow').addEventListener('change', (e) => { state.dropSlow = Number(e.target.value); });
  for (const b of document.querySelectorAll('#viewCount button[data-views]')) b.addEventListener('click', () => setViews(Number(b.dataset.views)));
  $('#monToggle').addEventListener('click', () => {
    const m = $('#monitors');
    m.classList.toggle('collapsed');
    $('#monToggle').textContent = m.classList.contains('collapsed') ? tl('▴ meters') : '▾';
  });
  window.addEventListener('keydown', (e) => {
    if (e.code !== 'Space' || ['SELECT', 'INPUT', 'BUTTON', 'SUMMARY'].includes(e.target.tagName)) return;
    e.preventDefault();
    setPaused(!state.paused);
  });
}

// The list of the main window views in the top bar: one pull-down menu, it shows only the name of the selected view.
// The last selected view also changes with zoom (the levels), so it is kept by the hook scene.views.host.onPreset.
function wireViewSelect() {
  const sel = $('#viewSel');
  sel.replaceChildren(...PRESETS.map(([k, label]) => el('option', { value: k }, label)));
  const sync = () => { const p = scene.views?.views[0]?.preset; if (p && sel.value !== p) sel.value = p; };
  sel.addEventListener('change', () => scene.setCamera(sel.value));
  const host = scene.views.host, prev = host.onPreset;
  host.onPreset = (i, name) => { prev?.(i, name); if (i === 0) sync(); };
  sync();
}

function wire() {
  wireTransport();
  wireViewSelect();
  wireSimPanel();
  wireLeftTabs();
  for (const b of document.querySelectorAll('.tabs button')) b.addEventListener('click', () => {
    for (const x of document.querySelectorAll('.tabs button')) x.classList.toggle('active', x === b);
    for (const t of document.querySelectorAll('.tab')) t.hidden = t.id !== 'tab-' + b.dataset.tab;
    if (b.dataset.tab === 'values') drawChart();
  });
  for (const b of document.querySelectorAll('.chartsel button')) b.addEventListener('click', () => {
    chartKind = b.dataset.chart;
    for (const x of document.querySelectorAll('.chartsel button')) x.classList.toggle('active', x === b);
    drawChart();
  });
  $('#refSel').addEventListener('change', () => {
    P.setReference($('#refSel').value);
    try { localStorage.setItem('vsa3d.ref', P.REF.id); } catch { /* private mode */ }
    dirty = true;                                                          // it recomputes the readouts and the drawing
    drawChart();
  });
  window.addEventListener('resize', drawChart);
  $('#btnReset').addEventListener('click', () => { userChanged(); setupAccessories(true); applyAccessories(); resetState(); buildControls(); });
  $('#btnGroove').addEventListener('click', () => {
    const w = window.open('groove.html', 'vsa3d-groove', 'width=1280,height=900');
    if (!w) showError(tl('The browser blocked the new window - allow pop-ups for this page.'));
    else setTimeout(broadcast, 600);
  });
  $('#btnSave').addEventListener('click', () => {
    const blob = new Blob([JSON.stringify(captureState(), null, 1)], { type: 'application/json' });
    const a = el('a', { href: URL.createObjectURL(blob), download: `turntable3d-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.json` });
    a.click();
    URL.revokeObjectURL(a.href);
  });
  $('#fileLoad').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      applyState(JSON.parse(await file.text()));
    } catch (err) { showError(tl('Loading failed: ') + err.message); }
    e.target.value = '';
  });
}

// the stored simulation state (the Save state file and the deferral on a language change)
function captureState() {
  return { format: 'vsa3d-state/1', models: Object.fromEntries(Object.entries(state.models).map(([k, m]) => [k, m.id])), params: state.params, preset: state.preset, view: state.view, signal: state.signal };
}
function applyState(d) {
  if (d.format !== 'vsa3d-state/1') throw new Error(tl('this is not a saved simulation state'));
  Object.assign(state.selected, d.models);
  selectSetup(state.setups.find((x) => SLOTS.every(([k]) => (x.slots[k] || 'none') === (state.selected[k] || 'none')))?.id);
  loadModelsIntoScene();
  buildControls(); buildHistoryTab(); fillSetupSelect();
  // the dimensions given by the model files are not taken from the stored state (an older version of the model would bring them back)
  const fromModel = ['pivotHeight', 'collarToTip', 'collarZ', 'mountTipX', 'mountTipZ', 'betaHeadshell'];
  for (const k of Object.keys(state.params)) if (!fromModel.includes(k) && k in d.params && typeof d.params[k] === typeof state.params[k]) state.params[k] = d.params[k];
  for (const k of fromModel) state.params[k] = state.baseModel[k];
  if ('asGroove' in d.params) {                     // a state stored by version ≤ 0.2.5
    state.params.asOn = d.params.asGroove > 0 ? 1 : 0;
    state.params.asPos = d.params.asGroove || 3;
  }
  Object.assign(state.view, d.view);
  state.preset = d.preset || 'custom';
  playback.reset(state.params.r);
  refreshAll(); dirty = true;

  if (d.signal && signalById(d.signal)?.id === d.signal) setSignal(d.signal, null, null, false, false);
}

// ---------------------------------------------------------------- the side panels and the whole area for the 3D view
// A wide screen: the panels are next to the 3D view (Hide panels / the F key), after hiding they can be slid out via Parameters / Values.
// A narrow screen (a phone, a tablet in portrait): the panels are always slide-out only, the 3D view has the whole area.
const NARROW = '(max-width: 900px), (pointer: coarse) and (max-height: 520px)';
const layout = { hidden: false, drawer: null };
function applyLayout() {
  const narrow = window.matchMedia(NARROW).matches;
  const hidden = narrow || layout.hidden;
  const cl = document.body.classList;
  if (!hidden) layout.drawer = null;
  cl.toggle('narrow', narrow);
  cl.toggle('fs', hidden);
  cl.toggle('drawL', hidden && layout.drawer === 'L');
  cl.toggle('drawR', hidden && layout.drawer === 'R');
  const chk = $('#chkPanels');
  if (chk) chk.checked = !hidden;
  $('#btnDrawL')?.classList.toggle('active', layout.drawer === 'L');
  $('#btnDrawR')?.classList.toggle('active', layout.drawer === 'R');
  if (!hidden || layout.drawer === 'R') requestAnimationFrame(drawChart);     // a graph in a panel that was hidden has to be redrawn
}
function setPanelsHidden(h) {
  layout.hidden = h; layout.drawer = null;
  try { localStorage.setItem('vsa3d.panels', h ? 'hidden' : 'shown'); } catch { /* private mode */ }
  applyLayout();
}
function setDrawer(side) { layout.drawer = layout.drawer === side ? null : side; applyLayout(); }

// The ☰ menu in the top bar: custom models, saving / loading the state, resetting to the calibrator values, full screen.
// The “Start and advance” panel (⏱): where to lower the needle, the acceleration of the arm advance, the slow-down of the drop.
function wireSimPanel() {
  const btn = $('#btnSimOpts'), pn = $('#simPanel');
  const toggle = (show) => {
    const want = show ?? pn.hidden;
    pn.hidden = !want;
    if (want) {
      const b = btn.getBoundingClientRect();
      pn.style.left = `${Math.max(6, Math.min(window.innerWidth - pn.offsetWidth - 6, b.left))}px`;
      pn.style.bottom = `${Math.max(6, window.innerHeight - b.top + 6)}px`;
    }
    btn.classList.toggle('active', want);
  };
  btn.addEventListener('click', (e) => { e.stopPropagation(); toggle(); });
  $('#simPanelClose').addEventListener('click', () => toggle(false));
  document.addEventListener('click', (e) => { if (!pn.hidden && !pn.contains(e.target)) toggle(false); });
  window.addEventListener('keydown', (e) => { if (e.code === 'Escape' && !pn.hidden) toggle(false); });
}

function wireMainMenu() {
  const btn = $('#btnMenu'), menu = $('#mainMenu');
  const set = (open) => { menu.hidden = !open; btn.setAttribute('aria-expanded', String(open)); };
  btn.addEventListener('click', (e) => { e.stopPropagation(); set(menu.hidden); });
  menu.addEventListener('click', () => setTimeout(() => set(false), 0));          // after an item is chosen the menu closes
  document.addEventListener('click', (e) => { if (!menu.hidden && !menu.contains(e.target)) set(false); });
  window.addEventListener('keydown', (e) => { if (e.code === 'Escape' && !menu.hidden) { set(false); btn.focus(); } });
}

function wireLayout() {
  try { layout.hidden = localStorage.getItem('vsa3d.panels') === 'hidden'; } catch { /* private mode */ }
  const bar = scene.views.views[0].el.querySelector('.mainbar');
  const chk = el('input', { type: 'checkbox', id: 'chkPanels', checked: true, onchange: (e) => setPanelsHidden(!e.target.checked) });
  bar.prepend(
    el('label', { class: 'panelsw', title: tl('Side panels (key F). Without them the 3D view uses the full window width.') }, chk, tl('panels')),
    el('button', { id: 'btnDrawL', class: 'drawbtn', title: tl('Slide out the parameters panel'), onclick: () => setDrawer('L') }, tl('Parameters')),
    el('button', { id: 'btnDrawR', class: 'drawbtn', title: tl('Slide out the values and history panel'), onclick: () => setDrawer('R') }, tl('Values')),
  );
  wireMainMenu();
  // ☀/☾ in the header: the drawing theme (Diagram) - by default according to the system, a click flips it; the button is visible only when one of the views is a Diagram
  const themeBtn = $('#btnDiagTheme');
  const showTheme = () => {
    const dark = diagramTheme.dark;
    themeBtn.innerHTML = dark ? MOON_SVG : SUN_SVG;
    themeBtn.title = themeTitle(dark, diagramTheme.invert);
    themeBtn.setAttribute('aria-label', themeBtn.title);
  };
  themeBtn.addEventListener('click', () => diagramTheme.toggle());
  diagramTheme.subscribe(showTheme);
  showTheme();
  for (const b of document.querySelectorAll('.drawclose')) b.addEventListener('click', () => { layout.drawer = null; applyLayout(); });
  window.addEventListener('keydown', (e) => {
    const t = e.target, typing = t.tagName === 'SELECT' || t.tagName === 'TEXTAREA' || (t.tagName === 'INPUT' && !['checkbox', 'range', 'button'].includes(t.type));
    if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.code === 'KeyF' && !window.matchMedia(NARROW).matches) { e.preventDefault(); setPanelsHidden(!layout.hidden); }
    else if (e.code === 'Escape' && layout.drawer) { layout.drawer = null; applyLayout(); }
  });
  window.matchMedia(NARROW).addEventListener('change', applyLayout);
  // the browser full screen (where the browser supports it - e.g. not on iPhone)
  const fsBtn = $('#btnFullscreen');
  if (document.fullscreenEnabled) {
    fsBtn.hidden = false;
    fsBtn.addEventListener('click', () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen({ navigationUI: 'hide' }).catch(() => {});
    });
    document.addEventListener('fullscreenchange', () => { fsBtn.textContent = document.fullscreenElement ? tl('Exit full screen') : tl('Full screen'); });
  }
  if (window.matchMedia(NARROW).matches) {                          // on a small screen start with the bundled meters
    $('#monitors').classList.add('collapsed');
    $('#monToggle').textContent = tl('▴ meters');
  }
  applyLayout();
}

start().catch((e) => { console.error(e); showError(tl('Start failed: ') + e.message); });
