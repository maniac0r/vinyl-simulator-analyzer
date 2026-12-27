// The check of vsa3d-model/1 models when custom files are uploaded (a pure module without the DOM and Three.js, so it can be tested in Node).
// The same rules apply to the built-in models (a test runs them all without an error). The rules correspond to what modelbuilder.js,
// scene.js and main.js read; the format is described in models/MODELS.md and in web/docs/model-spec-llm.md.
import { t as tl } from './i18n.js';

export const FORMAT_PREFIX = 'vsa3d-model/';
export const CATEGORIES = ['setup', 'turntable', 'tonearm', 'headshell', 'cartridge', 'accessory'];
export const SLOT_CATEGORY = { turntable: 'turntable', tonearm: 'tonearm', headshell: 'headshell', cartridge: 'cartridge', psu: 'accessory', socket: 'accessory' };

// the groups the scene uses (others are ignored); accessory: any
export const GROUPS = {
  turntable: ['plinth', 'motorPulleys', 'belts', 'motor', 'flywheel', 'platter', 'mat', 'spindle', 'clamp'],
  tonearm: ['base', 'pillar', 'lift', 'antiskate', 'frame', 'yoke', 'pivot', 'counterweight', 'collar', 'asRotor', 'asDial', 'asWeight'],
  headshell: ['shell', 'screws', 'wires'],
  cartridge: ['body', 'cantilever', 'stylus'],
  accessory: null,
};
const REQUIRED_GROUPS = { turntable: ['platter'], headshell: ['shell'], cartridge: ['body'], tonearm: [] };

// protection against files that would burden the browser
export const MAX = { bytes: 3_000_000, parts: 4000, points: 3000, meshVerts: 30000, meshFaces: 60000, dots: 200000, segments: 256, coord: 5000, text: 80 };

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const isObj = (v) => !!v && typeof v === 'object' && !Array.isArray(v);

// ---------------------------------------------------------------- predicates (return an error text or null)
const P = {
  num: (v) => (isNum(v) ? null : tl('must be a number')),
  pos: (v) => (isNum(v) && v > 0 ? null : tl('must be a number > 0')),
  nonneg: (v) => (isNum(v) && v >= 0 ? null : tl('must be a number ≥ 0')),
  bool: (v) => (typeof v === 'boolean' ? null : tl('must be true or false')),
  str: (v) => (typeof v === 'string' && v.length ? null : tl('must be a non-empty string')),
  obj: (v) => (isObj(v) ? null : tl('must be an object { … }')),
  range: (lo, hi) => (v) => (isNum(v) && v >= lo && v <= hi ? null : tl('must be a number in the range {0} to {1}', lo, hi)),
  int: (lo, hi) => (v) => (Number.isInteger(v) && v >= lo && v <= hi ? null : tl('must be an integer from {0} to {1}', lo, hi)),
  oneOf: (...o) => (v) => (o.includes(v) ? null : tl('must be one of the values: {0}', o.map((x) => JSON.stringify(x)).join(', '))),
  vec: (n) => (v) => (Array.isArray(v) && v.length === n && v.every(isNum) ? null : tl('must be an array of {0} numbers [{1}]', n, Array(n).fill('…').join(', '))),
  vecPos: (n) => (v) => (Array.isArray(v) && v.length === n && v.every((x) => isNum(x) && x > 0) ? null : tl('must be an array of {0} positive numbers', n)),
  pts: (n, min = 2, max = MAX.points) => (v) => (Array.isArray(v) && v.length >= min && v.length <= max && v.every((p) => Array.isArray(p) && p.length === n && p.every(isNum))
    ? null : tl('must be an array of {0}-{1} points, each [{2}]', min, max, Array(n).fill('…').join(', '))),
};
const AXIS = P.oneOf('x', 'y', 'z');
const SEG = P.int(3, MAX.segments);

const holesPred = (v) => {
  if (!Array.isArray(v)) return tl('must be an array of holes');
  for (const [i, h] of v.entries()) {
    if (!isObj(h)) return tl('hole {0} must be an object', i);
    const k = ['circle', 'ellipse', 'slot', 'poly'].filter((x) => x in h);
    if (k.length !== 1) return tl('hole {0}: exactly one of the keys circle, ellipse, slot, poly is expected', i);
    const bad = k[0] === 'poly' ? P.pts(2, 3)(h.poly)
      : (Array.isArray(h[k[0]]) && h[k[0]].every(isNum) && ({ circle: [3], ellipse: [4, 5], slot: [4, 5] })[k[0]].includes(h[k[0]].length) ? null : tl('wrong count of numbers'));
    if (bad) return tl('hole {0} ({1}): {2}', i, k[0], bad);
  }
  return null;
};
const trianglesPred = (v) => (Array.isArray(v) && v.length >= 4 && v.length <= MAX.meshFaces && v.every((t) => Array.isArray(t) && t.length === 3 && t.every((i) => Number.isInteger(i) && i >= 0))
  ? null : tl('must be an array of integer index triples [i, j, k] (≥ 0)'));
const rowsPred = (v) => (Array.isArray(v) && v.length && v.every((r) => isObj(r) && isNum(r.r) && Number.isInteger(r.n) && r.n > 0 && isNum(r.d0) && isNum(r.d1))
  ? null : tl('must be an array of rows { r, n, d0, d1 }'));

const sectionsPred = (v) => (Array.isArray(v) && v.length >= 2 && v.length <= 24 && v.every((q) => isObj(q) && (isNum(q.s) || isNum(q.e)) && isNum(q.a) && q.a > 0 && isNum(q.b) && q.b > 0 && (q.n === undefined || (isNum(q.n) && q.n >= 1.2 && q.n <= 20)) && (q.dz === undefined || isNum(q.dz)))
  ? null : tl('must be an array of 2-24 sections { s or e (position in mm from the start or from the end), a, b, n?, dz? }'));
const secsPred = (v) => (Array.isArray(v) && v.length >= 2 && v.length <= 40 && v.every((q) => Array.isArray(q) && q.length >= 2 && q.length <= 3 && isNum(q[0]) && q[0] > 0 && isNum(q[1]) && q[1] > 0 && (q[2] === undefined || (isNum(q[2]) && q[2] >= 1.2 && q[2] <= 20)))
  ? null : tl('must be an array of sections [a, b, n?] (semi-axes in mm, shape exponent 1.2 - 20)'));

const strobeRowsPred = (v) => (Array.isArray(v) && v.length >= 1 && v.length <= 6 && v.every((r) => isObj(r) && isNum(r.r) && r.r > 0 && Number.isInteger(r.n) && r.n >= 3 && r.n <= 2000 && isNum(r.d) && r.d > 0)
  ? null : tl('must be an array of 1-6 rows { r, n, d, nominal? } (n = integer number of dots 3-2000, d = dot diameter in mm)'));

// the part type → the required and optional parameters (besides the common type, mat, at, rot, name)
const SPECS = {
  box: { req: { size: P.vecPos(3) }, opt: { radius: P.nonneg } },
  cylinder: { req: { r: P.pos, h: P.pos }, opt: { r2: P.nonneg, axis: AXIS, segments: SEG, open: P.bool } },
  sphere: { req: { r: P.pos }, opt: { scale: P.vecPos(3) } },
  torus: { req: { R: P.pos, r: P.pos }, opt: { axis: AXIS, arc: P.range(0, 360) } },
  lathe: { req: { profile: P.pts(2, 2) }, opt: { segments: SEG, axis: AXIS, flat: P.bool, angle: P.range(0, 180) } },
  ring: { req: { r1: P.nonneg, r2: P.pos, h: P.pos }, opt: { axis: AXIS, segments: SEG }, check: (p, e) => { if (!(p.r1 < p.r2)) e('r1', tl('the inner radius r1 must be smaller than r2')); } },
  extrude: { req: { outline: P.pts(2, 3), depth: P.pos }, opt: { holes: holesPred, bevel: P.nonneg, plane: P.oneOf('xy', 'xz', 'yz') },
    check: (p, e) => { if (isNum(p.bevel) && isNum(p.depth) && p.bevel * 2 >= p.depth) e('bevel', tl('the edge bevel must be smaller than half the thickness depth')); } },
  tube: { req: { points: P.pts(3, 2), r: P.pos }, opt: { straight: P.bool, caps: P.bool } },
  sweep: { req: { path: P.pts(3, 2), secs: secsPred }, opt: { steps: P.int(8, 400), radial: P.int(8, 96) },
    check: (p, e) => { if (Array.isArray(p.path) && Array.isArray(p.secs) && p.path.length !== p.secs.length) e('secs', tl('the number of sections in secs must equal the number of points in path')); } },
  knurl: { req: { r: P.pos, h: P.pos }, opt: { n: P.int(3, 400), depth: P.nonneg, axis: AXIS } },
  screw: { req: { r: P.pos }, opt: { axis: AXIS } },
  belt: { req: { a: P.vec(3), b: P.vec(3), z: P.num }, opt: { h: P.nonneg, t: P.nonneg, round: P.pos },
    check: (p, e) => { if (!isNum(p.round) && !(p.h > 0 && p.t > 0)) e('round', tl('the belt needs either round (round cross-section) or h and t (flat)')); } },
  wall: { req: { top: P.pts(2, 2), bottom: P.pts(2, 2), inner: P.num, outer: P.num }, opt: { side: P.oneOf(1, -1), facets: P.obj, dish: P.obj },
    check: (p, e) => { if (isNum(p.inner) && isNum(p.outer) && !(p.outer > p.inner)) e('outer', tl('outer (|y| of the outer side) must be greater than inner')); } },
  scallop: { req: { r: P.pos, h: P.pos }, opt: { n: P.int(1, 64), depth: P.nonneg, w: P.pos, dh: P.pos, zc: P.num, chamfer: P.nonneg } },
  frustum: { req: { top: P.vec(4), bottom: P.vec(4), z: P.vec(2) } },
  mesh: { req: { v: P.pts(3, 4, MAX.meshVerts), f: trianglesPred }, opt: { smooth: P.range(0, 180) },
    check: (p, e) => { if (Array.isArray(p.v) && Array.isArray(p.f) && p.f.some((t) => Array.isArray(t) && t.some((i) => i >= p.v.length))) e('f', tl('a triangle refers to a non-existent vertex (index ≥ number of vertices v)')); } },
  dots: { req: { rows: rowsPred }, opt: { h: P.pos, seg: P.int(3, 32) },
    check: (p, e) => { if (Array.isArray(p.rows) && p.rows.reduce((s, r) => s + (r?.n || 0), 0) > MAX.dots) e('rows', tl('too many dots (max {0})', MAX.dots)); } },
  strobe: { req: { r1: P.nonneg, r2: P.pos, rows: strobeRowsPred }, opt: { light: P.str, dot: P.str },
    check: (p, e) => { if (isNum(p.r1) && isNum(p.r2) && !(p.r1 < p.r2)) e('r1', tl('the inner radius r1 must be smaller than r2')); } },
  text: { req: { text: (v) => (typeof v === 'string' && v.length > 0 && v.length <= MAX.text ? null : tl('must be a string of length 1-{0}', MAX.text)), size: P.vecPos(2) }, opt: { color: P.str, bg: P.str, face: P.str, weight: P.num } },
};
const COMMON = { type: 1, mat: 1, at: 1, rot: 1, name: 1 };

// ---------------------------------------------------------------- helpers
export const levelOrder = { error: 0, warn: 1 };

class Report {
  constructor() { this.issues = []; }
  error(path, msg) { this.issues.push({ level: 'error', path, msg }); }
  warn(path, msg) { this.issues.push({ level: 'warn', path, msg }); }
  need(obj, key, pred, path) {                 // a required field
    if (!isObj(obj) || !(key in obj)) { this.error(`${path}.${key}`, tl('required field is missing')); return false; }
    const bad = pred(obj[key]);
    if (bad) { this.error(`${path}.${key}`, bad); return false; }
    return true;
  }
  opt(obj, key, pred, path) {                  // an optional field (if present, it must be correct)
    if (!isObj(obj) || !(key in obj)) return false;
    const bad = pred(obj[key]);
    if (bad) { this.error(`${path}.${key}`, bad); return false; }
    return true;
  }
  range(path, v, lo, hi, what) {                // the plausibility of a value (a warning only)
    if (isNum(v) && (v < lo || v > hi)) this.warn(path, tl('{0}: {1} is outside the usual range {2} to {3} - check the units and the source of the data', what, v, lo, hi));
  }
}

const count = (r, lvl) => r.issues.filter((i) => i.level === lvl).length;

function checkMaterials(m, rep) {
  if (m.materials == null) { rep.warn('$.materials', tl('the model has no materials - all parts will be grey')); return; }
  if (!isObj(m.materials)) { rep.error('$.materials', tl('must be an object { name: {color, …} }')); return; }
  const unit = P.range(0, 1);
  for (const [name, d] of Object.entries(m.materials)) {
    const p = `$.materials.${name}`;
    if (!isObj(d)) { rep.error(p, tl('must be an object')); continue; }
    if ('color' in d && !(typeof d.color === 'string' && /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(d.color))) rep.warn(`${p}.color`, tl('the color must be in the form #rrggbb'));
    for (const k of ['metalness', 'roughness', 'clearcoat', 'specular', 'opacity']) if (k in d && unit(d[k])) rep.error(`${p}.${k}`, unit(d[k]));
    if ('texture' in d && !['wood', 'flake', 'carbon', 'marble'].includes(d.texture)) rep.error(`${p}.texture`, tl('unknown'));
  }
}

function checkPart(part, path, m, rep, seenMat) {
  if (!isObj(part)) { rep.error(path, tl('the part must be an object')); return 0; }
  const spec = SPECS[part.type];
  if (!spec) { rep.error(`${path}.type`, tl('unknown part type {0} (valid: {1})', JSON.stringify(part.type), Object.keys(SPECS).join(', '))); return 1; }
  for (const [k, pred] of Object.entries(spec.req)) rep.need(part, k, pred, path);
  for (const [k, pred] of Object.entries(spec.opt)) rep.opt(part, k, pred, path);
  rep.opt(part, 'at', P.vec(3), path); rep.opt(part, 'rot', P.vec(3), path);
  if ('name' in part && typeof part.name !== 'string') rep.error(`${path}.name`, tl('must be a string'));
  if (spec.check) spec.check(part, (k, msg) => rep.error(`${path}.${k}`, msg));
  for (const k of Object.keys(part)) if (!(k in COMMON) && !(k in spec.req) && !(k in spec.opt)) rep.warn(`${path}.${k}`, tl('the parameter is not used for type "{0}"', part.type));
  if (part.mat != null && part.type !== 'text' && m.materials && isObj(m.materials) && !(part.mat in m.materials) && !seenMat.has(part.mat)) {
    seenMat.add(part.mat); rep.warn(`${path}.mat`, tl('material "{0}" is not in materials - the part will be grey', part.mat));
  }
  // units: the coordinates are in mm, values in metres or hundreds of metres mean an error
  const big = [];
  (function walk(v, depth) { if (depth > 4) return; if (isNum(v)) { if (Math.abs(v) > MAX.coord) big.push(v); } else if (Array.isArray(v)) v.forEach((x) => walk(x, depth + 1)); })(part.at ?? [], 0);
  if (big.length) rep.error(`${path}.at`, tl('coordinate {0} mm is unreasonably large - the units are millimeters', big[0]));
  if (part.type === 'tube' && part.at) rep.warn(`${path}.at`, tl('for type "tube", at is not used, the points are absolute'));
  if (part.type === 'sweep' && part.at) rep.warn(`${path}.at`, tl('"at" is not used with type "sweep"; the path points are absolute'));
  if (part.type === 'belt' && part.at) rep.warn(`${path}.at`, tl('for type "belt", at is not used, the position is given by a, b and z'));
  return 1;
}

function checkGroups(m, rep) {
  const cat = m.category;
  if (!isObj(m.groups)) { rep.error('$.groups', tl('the groups object { group: [parts] } is missing')); return { parts: 0, groups: 0 }; }
  const allowed = GROUPS[cat];
  let parts = 0;
  const seenMat = new Set();
  for (const [g, list] of Object.entries(m.groups)) {
    if (!Array.isArray(list)) { rep.error(`$.groups.${g}`, tl('must be an array of parts')); continue; }
    if (allowed && !allowed.includes(g)) rep.warn(`$.groups.${g}`, tl('the group "{0}" is not used by the scene for category {1} (valid: {2})', g, cat, allowed.join(', ')));
    list.forEach((part, i) => { parts += checkPart(part, `$.groups.${g}[${i}]`, m, rep, seenMat); });
  }
  if (parts > MAX.parts) rep.error('$.groups', tl('too many parts ({0}, max {1})', parts, MAX.parts));
  for (const g of REQUIRED_GROUPS[cat] || []) if (!Array.isArray(m.groups[g]) || !m.groups[g].length) rep.error(`$.groups.${g}`, tl('the required group "{0}" with at least one part is missing', g));
  return { parts, groups: Object.keys(m.groups).length };
}

// ---------------------------------------------------------------- physics by category
function checkTurntable(m, rep) {
  const p = m.physics, B = '$.physics';
  rep.need(p, 'floorZ', P.num, B); rep.need(p, 'matThickness', P.nonneg, B);
  if (!('platterRadius' in p) && !('platterDiameter' in p)) rep.error(`${B}.platterRadius`, tl('platterRadius (or platterDiameter) in mm is missing'));
  rep.opt(p, 'platterRadius', P.pos, B); rep.opt(p, 'platterDiameter', P.pos, B); rep.opt(p, 'deckZ', P.num, B);
  rep.opt(p, 'matFixed', P.bool, B);
  rep.opt(p, 'pivotAzimuthDeg', P.range(0, 90), B); rep.opt(p, 'tiltCenter', P.vec(2), B); rep.opt(p, 'flywheelCenter', P.vec(2), B);
  rep.opt(p, 'motorCenters', P.pts(2, 0, 8), B);
  rep.opt(p, 'drive', P.oneOf('belt-direct', 'direct', 'flywheel'), B);
  const R = p.platterRadius ?? p.platterDiameter / 2;
  rep.range(`${B}.platterRadius`, R, 100, 200, tl('platter radius'));
  rep.range(`${B}.matThickness`, p.matThickness, 0, 15, tl('mat thickness'));
  rep.range(`${B}.floorZ`, p.floorZ, -1500, -5, tl('floorZ (bottom of the feet below the record surface)'));
  if (isNum(p.floorZ) && isNum(p.deckZ) && !(p.floorZ < p.deckZ)) rep.error(`${B}.deckZ`, tl('deckZ (chassis surface below the record) must be above floorZ (the bottom of the feet)'));
  if (isNum(p.deckZ) && p.deckZ > -1) rep.warn(`${B}.deckZ`, tl('deckZ is a negative number (chassis surface below the record surface)'));
  if (R && R < 1) rep.error(`${B}.platterRadius`, tl('platter radius in mm (not in meters)'));
  if (!m.groups?.plinth?.length) rep.warn('$.groups.plinth', tl('the plinth group (chassis) is missing - the turntable will have no base'));
  checkTurntableMotion(m, rep);
}

// the platter spin-up/coast-down, the controls (buttons, LEDs) and the display - all optional
const WHEN = ['running', 'stopped', 'spinning', 'rpm16', 'rpm33', 'rpm45', 'rpm78'];
function checkTurntableMotion(m, rep) {
  const p = m.physics, B = '$.physics';
  if (p.spin != null) {
    if (!isObj(p.spin)) rep.error(`${B}.spin`, tl('must be an object { up33, up45, curve, stop }'));
    else {
      const S = `${B}.spin`;
      rep.opt(p.spin, 'up33', P.pos, S); rep.opt(p.spin, 'up45', P.pos, S); rep.opt(p.spin, 'stop', P.pos, S); rep.opt(p.spin, 'curve', P.oneOf('linear', 'soft'), S);
      rep.range(`${S}.up33`, p.spin.up33, 0.2, 40, tl('start-up time to 33⅓ [s]')); rep.range(`${S}.up45`, p.spin.up45, 0.2, 60, tl('start-up time to 45 [s]'));
      rep.range(`${S}.stop`, p.spin.stop, 0.3, 300, tl('coast-down time [s]'));
    }
  }
  const names = new Set();
  for (const parts of Object.values(m.groups || {})) if (Array.isArray(parts)) for (const q of parts) if (isObj(q) && typeof q.name === 'string') names.add(q.name);
  if (p.controls != null) {
    if (!isObj(p.controls)) { rep.error(`${B}.controls`, tl('must be an object { buttons: [...], leds: [...] }')); return; }
    for (const [kind, list] of [['buttons', p.controls.buttons], ['leds', p.controls.leds]]) {
      if (list == null) continue;
      if (!Array.isArray(list)) { rep.error(`${B}.controls.${kind}`, tl('must be an array')); continue; }
      list.forEach((c, i) => {
        const C = `${B}.controls.${kind}[${i}]`;
        if (!isObj(c)) { rep.error(C, tl('must be an object')); return; }
        const nm = kind === 'buttons' ? c.names : [c.name];
        if (!Array.isArray(nm) || !nm.length || !nm.every((x) => typeof x === 'string')) rep.error(`${C}.${kind === 'buttons' ? 'names' : 'name'}`, tl('is required ') + (kind === 'buttons' ? tl('array of part names (the key "name" in groups)') : tl('part name (the key "name" in groups)')));
        else for (const x of nm) if (!names.has(x)) rep.warn(C, tl('there is no part with name "{0}" in the model\'s groups', x));
        rep.need(c, 'when', P.oneOf(...WHEN), C);
        if (kind === 'buttons') rep.need(c, 'press', P.range(0, 20), C); else { rep.need(c, 'on', P.str, C); rep.need(c, 'off', P.str, C); }
      });
    }
  }
  if (p.display != null) {
    if (!isObj(p.display)) rep.error(`${B}.display`, tl('must be an object { "33": string, "45": string, "stop": string }'));
    else for (const k of ['16', '33', '45', '78', 'stop']) if (k in p.display && !(typeof p.display[k] === 'string' && p.display[k].length && p.display[k].length <= 12)) rep.error(`${B}.display.${k}`, tl('must be a short string (1-12 characters)'));
  }
}

function checkTonearm(m, rep) {
  const p = m.physics, B = '$.physics';
  rep.opt(p, 'linear', P.bool, B);
  const lin = p.linear === true;                                  // a linear-tracking arm: a carriage on a rail, mountingDistance = the distance of the rail from the spindle
  for (const k of lin ? ['effLength', 'mountingDistance', 'effMass_g', 'pivotHeight'] : ['effLength', 'mountingDistance', 'offsetDeg', 'effMass_g', 'pivotHeight']) rep.need(p, k, P.pos, B);
  if (lin) rep.need(p, 'offsetDeg', P.num, B);
  for (const k of ['overhang', 'collarToTip', 'collarZ', 'kappa']) rep.opt(p, k, P.num, B);
  rep.opt(p, 'bearing', P.oneOf('unipivot', 'gimbal'), B); rep.opt(p, 'vtaAdjustable', P.bool, B);
  rep.range(`${B}.effLength`, p.effLength, lin ? 60 : 150, lin ? 250 : 450, tl('effective length')); rep.range(`${B}.mountingDistance`, p.mountingDistance, lin ? 60 : 150, lin ? 250 : 450, tl('spindle-pivot distance@@alt'));
  rep.range(`${B}.offsetDeg`, p.offsetDeg, lin ? -10 : 5, lin ? 10 : 40, tl('offset angle')); rep.range(`${B}.effMass_g`, p.effMass_g, 2, 60, tl('effective mass'));
  rep.range(`${B}.pivotHeight`, p.pivotHeight, 5, 150, tl('pivot height above the record'));
  if (isNum(p.overhang) && isNum(p.effLength) && isNum(p.mountingDistance) && Math.abs(p.effLength - p.mountingDistance - p.overhang) > 0.3)
    rep.warn(`${B}.overhang`, tl('overhang {0} does not equal effLength − mountingDistance = {1} mm', p.overhang, (p.effLength - p.mountingDistance).toFixed(2)));
  if (!lin && isNum(p.effLength) && isNum(p.mountingDistance) && p.effLength <= p.mountingDistance) rep.error(`${B}.effLength`, tl('the effective length must be greater than the spindle-pivot distance (the overhang is positive)'));
  // the arm tube
  if (rep.need(p, 'tube', P.obj, B)) {
    const t = p.tube, T = `${B}.tube`;
    rep.need(t, 'radius', P.pos, T);
    rep.opt(t, 'taper', P.vecPos(2), T); rep.opt(t, 'mat', P.str, T); rep.opt(t, 'sections', sectionsPred, T);
    if (rep.need(t, 'nodes', (v) => (Array.isArray(v) && v.length >= 2 && v.length <= 40 ? null : tl('must be an array of 2-40 nodes { ref, p }')), T)) {
      t.nodes.forEach((n, i) => {
        if (!isObj(n) || !['pivot', 'collar'].includes(n.ref) || P.vec(3)(n.p)) rep.error(`${T}.nodes[${i}]`, tl('a node must be { "ref": "pivot" | "collar", "p": [x, y, z] }'));
      });
      if (t.nodes.at(-1)?.ref !== 'collar') rep.error(`${T}.nodes`, tl('the last node must have ref "collar" (the end of the tube at the headshell)'));
      if (t.nodes[0]?.ref !== 'pivot') rep.warn(`${T}.nodes`, tl('the first node should have ref "pivot" (the start of the tube at the bearing)'));
    }
    if (t.mat && m.materials && !(t.mat in m.materials)) rep.warn(`${T}.mat`, tl('material "{0}" is not in materials', t.mat));
  }
  // the counterweight
  if (m.groups?.counterweight?.length) {
    if (rep.need(p, 'counterweight', P.obj, B)) { rep.need(p.counterweight, 'mass_g', P.pos, `${B}.counterweight`); rep.need(p.counterweight, 'xAtZeroVtf', P.num, `${B}.counterweight`); }
  }
  // anti-skate
  const a = p.antiSkate;
  if (a != null) {
    if (!isObj(a)) rep.error(`${B}.antiSkate`, tl('must be an object'));
    else {
      rep.opt(a, 'mode', P.oneOf('weight', 'dial', 'auto', 'none'), `${B}.antiSkate`);
      const mode = a.mode || (a.axle ? 'weight' : 'auto');
      if (mode === 'weight') { rep.need(a, 'axle', P.vec(3), `${B}.antiSkate`); rep.opt(a, 'grooves', P.vec(3), `${B}.antiSkate`); rep.opt(a, 'attach', P.vec(3), `${B}.antiSkate`); rep.opt(a, 'eq_mN', P.vec(3), `${B}.antiSkate`); }
      if (mode === 'dial' && rep.need(a, 'dial', P.obj, `${B}.antiSkate`)) { rep.need(a.dial, 'at', P.vec(3), `${B}.antiSkate.dial`); rep.opt(a.dial, 'max', P.pos, `${B}.antiSkate.dial`); }
    }
  }
  rep.opt(p, 'counterweight', P.obj, B); rep.opt(p, 'liftPiston', P.obj, B); rep.opt(p, 'liftLever', P.obj, B); rep.opt(p, 'manufacturer', P.obj, B);
  if (isObj(p.manufacturer)) { rep.need(p.manufacturer, 'd', P.pos, `${B}.manufacturer`); rep.need(p.manufacturer, 'beta', P.num, `${B}.manufacturer`); }
  if (isObj(p.liftLever)) { rep.need(p.liftLever, 'pivot', P.vec(3), `${B}.liftLever`); rep.need(p.liftLever, 'downDeg', P.num, `${B}.liftLever`); }
  if (!m.groups?.pivot?.length && !m.groups?.yoke?.length && !m.groups?.base?.length) rep.warn('$.groups', tl('the arm has no base, pivot or yoke groups - only the tube will be visible in 3D'));
}

function checkHeadshell(m, rep) {
  const p = m.physics, B = '$.physics';
  rep.need(p, 'holeX', P.num, B); rep.need(p, 'mountingFaceZ', P.num, B);
  for (const k of ['holeSpacing', 'slotTravel_mm', 'mass_g']) { if (k in p) rep.opt(p, k, P.nonneg, B); else rep.warn(`${B}.${k}`, tl('missing (the default value will be used)')); }
  rep.opt(p, 'wiresFollowPins', P.bool, B); rep.opt(p, 'wireClipOverlap', P.num, B);
  rep.range(`${B}.holeX`, p.holeX, 0, 60, tl('distance of the holes from the collar')); rep.range(`${B}.mountingFaceZ`, p.mountingFaceZ, -15, 15, tl('height of the mounting face'));
  rep.range(`${B}.mass_g`, p.mass_g, 1, 30, tl('headshell weight'));
  if (isNum(p.holeSpacing) && Math.abs(p.holeSpacing - 12.7) > 0.3) rep.warn(`${B}.holeSpacing`, tl('hole spacing {0} mm - the standard (1/2″) is 12.7 mm; cartridges with a different spacing will not fit into this headshell', p.holeSpacing));
}

function checkCartridge(m, rep) {
  const p = m.physics, B = '$.physics';
  for (const k of ['mass_g', 'compliance', 'vtfRec_g', 'trackability_um', 'vtaDeg', 'sraDeg', 'cantileverLen']) rep.need(p, k, P.pos, B);
  rep.opt(p, 'separation_db', P.pos, B);
  rep.range(`${B}.mass_g`, p.mass_g, 2, 40, tl('cartridge weight')); rep.range(`${B}.compliance`, p.compliance, 5, 60, tl('compliance [µm/mN]'));
  rep.range(`${B}.vtfRec_g`, p.vtfRec_g, 0.3, 5, tl('recommended tracking force')); rep.range(`${B}.trackability_um`, p.trackability_um, 20, 150, tl('tracking ability [µm]'));
  rep.range(`${B}.vtaDeg`, p.vtaDeg, 10, 40, 'VTA'); rep.range(`${B}.sraDeg`, p.sraDeg, 85, 95, 'SRA'); rep.range(`${B}.cantileverLen`, p.cantileverLen, 1, 10, tl('cantilever length'));
  if (rep.need(p, 'stylus', P.obj, B)) {
    const s = p.stylus, S = `${B}.stylus`;
    rep.need(s, 'type', P.oneOf('microline', 'elliptical', 'spherical'), S); rep.need(s, 'r_scan_um', P.pos, S); rep.need(s, 'r_side_um', P.pos, S);
    rep.opt(s, 'mounting', P.oneOf('nude', 'bonded'), S);
    for (const k of ['shank_w_um', 'shank_d_um', 'shank_len_um']) rep.opt(s, k, P.pos, S);
    if (isNum(s.r_scan_um) && isNum(s.r_side_um) && s.r_side_um < s.r_scan_um) rep.error(`${S}.r_side_um`, tl('the radius along the wall r_side_um must not be smaller than the radius along the groove r_scan_um'));
    rep.range(`${S}.r_scan_um`, s.r_scan_um, 1, 25, tl('stylus radius along the groove')); rep.range(`${S}.r_side_um`, s.r_side_um, 5, 200, tl('stylus radius along the wall'));
  }
  let tip = null, sus = null;
  if (rep.need(p, 'mount', P.obj, B)) {
    if (rep.need(p.mount, 'tip', P.vec(3), `${B}.mount`)) tip = p.mount.tip;
    for (const k of ['holeSpacing', 'width', 'length']) rep.opt(p.mount, k, P.pos, `${B}.mount`);
    if (tip) {
      if (!(tip[2] < 0)) rep.error(`${B}.mount.tip`, tl('the stylus must be below the mounting face (z < 0)'));
      rep.range(`${B}.mount.tip[2]`, tip[2], -30, -8, tl('stylus height below the mounting face'));
    }
  }
  if (rep.need(p, 'suspension', P.vec(3), B)) sus = p.suspension;
  if (tip && sus && isNum(p.cantileverLen) && Math.abs(Math.hypot(tip[0] - sus[0], tip[2] - sus[2]) - p.cantileverLen) > 0.15)
    rep.warn(`${B}.cantileverLen`, tl('cantilever length {0} mm does not match the suspension-stylus distance {1} mm (in the x-z plane)', p.cantileverLen, Math.hypot(tip[0] - sus[0], tip[2] - sus[2]).toFixed(2)));
  if (isNum(p.mount?.holeSpacing) && Math.abs(p.mount.holeSpacing - 12.7) > 0.3) rep.warn(`${B}.mount.holeSpacing`, tl('the cartridge mounting hole spacing is 12.7 mm as standard'));
}

function checkAccessory(m, rep) {
  if (!['psu', 'socket', 'platform'].includes(m.role)) rep.error('$.role', tl('the accessory needs a role: "psu", "socket" or "platform" (a base under the turntable)'));
  const p = m.physics ?? {};
  if (m.role === 'psu' && !(isObj(p.anchors) && (P.vec(3)(p.anchors.dcOut) === null || P.vec(3)(p.anchors.acIn) === null))) rep.warn('$.physics.anchors', tl('the power supply has no anchors.dcOut [x,y,z] - the cable to the turntable will not be drawn'));
  if (m.role === 'platform') checkPlatform(m, rep);
}

// a plinth under the turntable: the height [mm] (the chassis is that much higher), the plan [w, d] and an optional damping table. The body is drawn from z = 0 (the bottom) to z = height,
// centered at x = y = 0 (under the chassis center).
function checkPlatform(m, rep) {
  const p = m.physics, B = '$.physics';
  if (!isObj(p)) { rep.error(B, tl('the physics object { height, footprint } is missing')); return; }
  rep.need(p, 'height', P.pos, B); rep.need(p, 'footprint', P.vecPos(2), B);
  rep.opt(p, 'mass_kg', P.pos, B);
  rep.range(`${B}.height`, p.height, 10, 150, tl('base height'));
  if (Array.isArray(p.footprint)) { rep.range(`${B}.footprint[0]`, p.footprint[0], 250, 900, tl('base width')); rep.range(`${B}.footprint[1]`, p.footprint[1], 200, 700, tl('base depth')); }
  if (p.isolation != null) {
    if (!isObj(p.isolation)) rep.error(`${B}.isolation`, tl('must be an object { points: [{ hz, db }], source }'));
    else {
      const pts = p.isolation.points;
      if (pts != null && !(Array.isArray(pts) && pts.every((q) => isObj(q) && isNum(q.hz) && q.hz > 0 && isNum(q.db) && q.db <= 0))) rep.error(`${B}.isolation.points`, tl('must be an array of { hz, db } (db ≤ 0 = attenuation, hz > 0)'));
      rep.opt(p.isolation, 'source', P.str, `${B}.isolation`);
    }
  }
  const zs = Object.values(m.groups || {}).flat().filter((q) => isObj(q) && Array.isArray(q.at) && isNum(q.at[2]));
  if (isNum(p.height) && zs.some((q) => q.at[2] < -0.5 || q.at[2] > p.height + 0.5)) rep.warn('$.groups', tl('some part has its center outside 0 … height - the base is drawn from z = 0 to z = height'));
}

// ---------------------------------------------------------------- the main entry
// ctx.has(category, id) → whether a model is available (built-in, already uploaded or in the same batch); it is used for setups.
export function validateModel(m, ctx = {}) {
  const rep = new Report();
  let stats = { parts: 0, groups: 0 };
  if (!isObj(m)) { rep.error('$', tl('the model must be an object { … }')); return result(rep, stats); }
  if (typeof m.format !== 'string' || !m.format.startsWith(FORMAT_PREFIX)) rep.error('$.format', tl('"{0}1" is expected', FORMAT_PREFIX));
  else if (m.format !== FORMAT_PREFIX + '1') rep.warn('$.format', tl('the format {0} is not recognized, trying to load it as {1}1', m.format, FORMAT_PREFIX));
  if (!CATEGORIES.includes(m.category)) { rep.error('$.category', tl('invalid category (valid: {0})', CATEGORIES.join(', '))); return result(rep, stats); }
  if (typeof m.id !== 'string' || !/^[a-z0-9][a-z0-9._-]{0,63}$/.test(m.id)) rep.error('$.id', tl('the id must consist of lowercase letters, digits and hyphens (e.g. "my-turntable-v1"), max 64 characters'));
  if (typeof m.name !== 'string' || !m.name.trim() || m.name.length > 140) rep.error('$.name', tl('the name is missing (text of up to 140 characters)'));
  for (const k of ['notes', 'summary']) if (k in m && typeof m[k] !== 'string') rep.error(`$.${k}`, tl('must be a string'));
  if ('sources' in m && !(Array.isArray(m.sources) && m.sources.every((s) => typeof s === 'string'))) rep.error('$.sources', tl('must be an array of strings'));
  if ('specs' in m && !isObj(m.specs)) rep.error('$.specs', tl('must be an object { name: value }'));
  if (m.category === 'setup') {
    if (rep.need(m, 'slots', P.obj, '$')) {
      for (const need of ['turntable', 'tonearm', 'headshell', 'cartridge']) {
        if (typeof m.slots[need] !== 'string' || !m.slots[need]) rep.error(`$.slots.${need}`, tl('the model id is missing'));
      }
      for (const [slot, id] of Object.entries(m.slots)) {
        const cat = SLOT_CATEGORY[slot];
        if (!cat) { rep.warn(`$.slots.${slot}`, tl('unknown slot (valid: turntable, tonearm, headshell, cartridge, psu, socket)')); continue; }
        if (id === 'none' && (slot === 'psu' || slot === 'socket')) continue;
        if (typeof id === 'string' && ctx.has && !ctx.has(cat, id)) rep.error(`$.slots.${slot}`, tl('model {0}/{1} does not exist (upload it together with the setup)', cat, id));
      }
    }
    rep.opt(m, 'summary', P.str, '$');
    return result(rep, stats);
  }
  checkMaterials(m, rep);
  stats = checkGroups(m, rep);
  if (m.category === 'accessory') checkAccessory(m, rep);
  else if (!isObj(m.physics)) rep.error('$.physics', tl('the physics object is missing'));
  else ({ turntable: checkTurntable, tonearm: checkTonearm, headshell: checkHeadshell, cartridge: checkCartridge })[m.category](m, rep);
  return result(rep, stats);
}

function result(rep, stats) {
  rep.issues.sort((a, b) => levelOrder[a.level] - levelOrder[b.level]);
  return { ok: count(rep, 'error') === 0, errors: count(rep, 'error'), warnings: count(rep, 'warn'), issues: rep.issues, stats };
}

// The consistency of the parts in one setup (warnings only - the app takes the values from the headshell and the cartridge, the arm only records them).
export function checkSetup(setup, models) {
  const out = [];
  const g = (cat, id) => models.find((x) => x.category === cat && x.id === id);
  const arm = g('tonearm', setup.slots?.tonearm), hs = g('headshell', setup.slots?.headshell), ct = g('cartridge', setup.slots?.cartridge), tt = g('turntable', setup.slots?.turntable);
  const w = (msg) => out.push({ level: 'warn', path: `setup ${setup.id}`, msg });
  if (arm && hs && ct) {
    const a = arm.physics, h = hs.physics, c = ct.physics;
    if (isNum(a.collarToTip) && isNum(h.holeX) && isNum(c.mount?.tip?.[0]) && Math.abs(a.collarToTip - (h.holeX + c.mount.tip[0])) > 0.2)
      w(tl('tonearm.collarToTip {0} ≠ headshell.holeX + cartridge.mount.tip[0] = {1}', a.collarToTip, (h.holeX + c.mount.tip[0]).toFixed(2)));
    if (isNum(a.collarZ) && isNum(h.mountingFaceZ) && isNum(c.mount?.tip?.[2]) && Math.abs(a.collarZ - (-h.mountingFaceZ - c.mount.tip[2])) > 0.5)
      w(tl('tonearm.collarZ {0} ≠ −headshell.mountingFaceZ − cartridge.mount.tip[2] = {1}', a.collarZ, (-h.mountingFaceZ - c.mount.tip[2]).toFixed(2)));
    if (isNum(c.mount?.holeSpacing) && isNum(h.holeSpacing) && c.mount.holeSpacing !== h.holeSpacing) w(tl('the cartridge and headshell hole spacings differ'));
  }
  if (arm && tt) {
    const d = arm.physics.mountingDistance, R = tt.physics.platterRadius ?? (tt.physics.platterDiameter / 2);
    if (isNum(d) && isNum(R) && d < R) w(tl('the arm pivot ({0} mm from the spindle) lies above the platter (radius {1} mm)', d, R));
  }
  return out;
}

// ---------------------------------------------------------------- uploading: text → models
// The input can be pure JSON, JSON in a ```json … ``` block, several models in a row, an array of models or { "models": [...] }; the text around is ignored.
export function splitJsonDocs(text) {
  const docs = [];
  let depth = 0, start = -1, inStr = false, esc = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inStr) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === '"') inStr = false; continue; }
    if (c === '"' && depth > 0) { inStr = true; continue; }
    if (c === '{') { if (depth === 0) start = i; depth++; } else if (c === '}' && depth > 0) { depth--; if (depth === 0) docs.push({ text: text.slice(start, i + 1), at: start }); }
  }
  if (depth > 0 && start >= 0) docs.push({ text: text.slice(start), at: start, truncated: true });
  return docs;
}

const lineCol = (s, pos, gen = false) => { const a = s.slice(0, pos).split('\n'); return gen ? tl('row {0}, column {1}', a.length, a.at(-1).length + 1) : tl('row {0}, column {1}@@nom.', a.length, a.at(-1).length + 1); };

// → { models: [objects], problems: [text] }
export function parseUpload(text) {
  const problems = [], models = [];
  const clean = String(text ?? '').replace(/^\uFEFF/, '');
  if (!clean.trim()) return { models, problems: [tl('the file or text is empty')] };
  if (clean.length > MAX.bytes) return { models, problems: [tl('the file is too large ({0} MB, max {1} MB)', (clean.length / 1e6).toFixed(1), MAX.bytes / 1e6)] };
  const docs = splitJsonDocs(clean);
  if (!docs.length) return { models, problems: [tl('no JSON object { … } was found in the text')] };
  for (const d of docs) {
    if (d.truncated) { problems.push(tl('the JSON starting at {0} is incomplete - the closing brace } is missing (the LLM\'s reply probably ended prematurely; ask it to continue or to split the model)', lineCol(clean, d.at, true))); continue; }
    let obj;
    try { obj = JSON.parse(d.text); } catch (e) {
      const m = /position (\d+)/.exec(e.message || '');
      const where = m ? lineCol(clean, d.at + Number(m[1])) : '';
      const ex = m ? clean.slice(Math.max(0, d.at + Number(m[1]) - 30), d.at + Number(m[1]) + 30).replace(/\s+/g, ' ') : '';
      problems.push(tl('invalid JSON{0}: {1}{2}. A common cause: a comma after the last element, a // comment, or apostrophes instead of quotation marks.', where ? ' (' + where + ')' : '', e.message, ex ? ` … «${ex}»` : ''));
      continue;
    }
    if (Array.isArray(obj?.models)) models.push(...obj.models); else models.push(obj);
  }
  return { models, problems };
}

// A clean copy of a model for saving: without internal keys; the user's setups and models never carry the calibrator flags.
export function normalizeModel(raw) {
  const m = JSON.parse(JSON.stringify(raw));
  for (const k of Object.keys(m)) if (k.startsWith('_')) delete m[k];
  if (typeof m.id === 'string') m.id = m.id.trim();
  if (typeof m.name === 'string') m.name = m.name.trim();
  delete m.calibrator; delete m.default;
  if (m.category === 'setup') { m.calibrator = false; m.default = false; }
  return m;
}

// Joins the partial files of a big model: { "append": true, category, id, groups: {…}, materials: {…} } is attached to the model with the same id.
// base = the user's models already stored (for attaching in the next step). → { models, problems }
export function assembleBatch(docs, base = []) {
  const out = [], problems = [];
  for (const raw of docs) {
    if (!isObj(raw) || raw.append !== true) { out.push(raw); continue; }
    const target = out.find((x) => isObj(x) && x.category === raw.category && x.id === raw.id && x.append !== true)
      ?? (() => { const b = base.find((x) => x.category === raw.category && x.id === raw.id); if (b) { const c = JSON.parse(JSON.stringify(b)); out.push(c); return c; } return null; })();
    if (!target) { problems.push(tl('the partial file {0}/{1} (append) has no base - first upload the first part with the same id', raw.category, raw.id)); continue; }
    target.groups = target.groups || {};
    for (const [g, list] of Object.entries(raw.groups || {})) target.groups[g] = [...(target.groups[g] || []), ...(Array.isArray(list) ? list : [])];
    if (isObj(raw.materials)) target.materials = { ...(target.materials || {}), ...raw.materials };
    if (isObj(raw.physics)) target.physics = { ...(target.physics || {}), ...raw.physics };
  }
  return { models: out, problems };
}

// The error report text for an LLM (so that it fixes the model and returns the whole file).
export function reportForLlm(entries) {
  const lines = ['The VSA 3D app rejected the model file(s). Fix ALL listed errors (and, where sensible, the warnings) and return the COMPLETE corrected JSON in a single ```json block, with no other text. Keep every other value unchanged.', ''];
  for (const e of entries) {
    lines.push(`## ${e.label}`);
    for (const p of e.problems || []) lines.push(`- ERROR: ${p}`);
    for (const i of e.issues || []) lines.push(`- ${i.level === 'error' ? 'ERROR' : 'WARNING'} ${i.path}: ${i.msg}`);
    lines.push('');
  }
  return lines.join('\n').trim();
}
