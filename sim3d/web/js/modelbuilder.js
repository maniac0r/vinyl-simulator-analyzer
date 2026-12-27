// Building three.js objects from declarative models (the format vsa3d-model/1, described in models/MODELS.md).
// Units mm, the z axis up. No code from the model is run - only geometric primitives.
import * as THREE from 'three';
import { RoundedBoxGeometry } from '../vendor/addons/RoundedBoxGeometry.js';
import { strobeMesh } from './strobe.js';

const DEG = Math.PI / 180;

// A procedural wood drawing (grain along the u axis). Deterministic, without images.
function woodTexture(base = '#a8651f', grain = '#5e3209') {
  const c = document.createElement('canvas');
  c.width = 1024; c.height = 1024;
  const g = c.getContext('2d');
  g.fillStyle = base; g.fillRect(0, 0, c.width, c.height);
  let seed = 7;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  for (let i = 0; i < 230; i++) {
    const y = rnd() * c.height, amp = 2 + rnd() * 10, len = 300 + rnd() * 900, phase = rnd() * 6, x0 = rnd() * c.width - 200;
    g.strokeStyle = rnd() < 0.8 ? grain : '#d98f35';
    g.globalAlpha = 0.05 + rnd() * rnd() * 0.4;
    g.lineWidth = 2 + rnd() * rnd() * 16;
    g.beginPath();
    for (let x = 0; x <= len; x += 24) g.lineTo(x0 + x, y + amp * Math.sin(x / 170 + phase));
    g.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 12;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

// The wood drawing: UV by the vertex position so that the grain runs horizontally on the side walls of the box too.
function planarUV(geo, sx, sy) {
  const p = geo.attributes.position, n = geo.attributes.normal;
  const uv = new Float32Array(p.count * 2);
  for (let i = 0; i < p.count; i++) {
    const ax = Math.abs(n.getX(i)), ay = Math.abs(n.getY(i)), az = Math.abs(n.getZ(i));
    let u = p.getX(i), v = p.getY(i);
    if (ax >= ay && ax >= az) { u = p.getY(i); v = p.getZ(i); } else if (ay >= az) v = p.getZ(i);
    uv[i * 2] = u / sx + 0.5; uv[i * 2 + 1] = v / sy + 0.5;
  }
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
}

// A 2/2 twill carbon fabric: 4 × 4 threads in one tile image; the gloss is added by the clearcoat of the material.
function carbonTexture(base = '#17181c', hi = '#575b64') {
  const S = 512, C = 4, c = S / C;
  const cv = document.createElement('canvas');
  cv.width = cv.height = S;
  const g = cv.getContext('2d');
  g.fillStyle = '#040405'; g.fillRect(0, 0, S, S);
  for (let i = 0; i < C; i++) {
    for (let j = 0; j < C; j++) {
      const warp = ((i + j) % 4) < 2;                       // which thread is on top
      const x0 = i * c, y0 = j * c;
      const side = warp ? g.createLinearGradient(x0, 0, x0 + c, 0) : g.createLinearGradient(0, y0, 0, y0 + c);
      side.addColorStop(0, '#07070a'); side.addColorStop(0.2, base); side.addColorStop(0.5, hi); side.addColorStop(0.8, base); side.addColorStop(1, '#07070a');
      g.fillStyle = side; g.fillRect(x0 + 2, y0 + 2, c - 4, c - 4);
      const along = warp ? g.createLinearGradient(0, y0, 0, y0 + c) : g.createLinearGradient(x0, 0, x0 + c, 0);   // the thread dips under the crossing one at the ends
      along.addColorStop(0, 'rgba(0,0,0,0.6)'); along.addColorStop(0.3, 'rgba(0,0,0,0)'); along.addColorStop(0.7, 'rgba(0,0,0,0)'); along.addColorStop(1, 'rgba(0,0,0,0.6)');
      g.fillStyle = along; g.fillRect(x0 + 2, y0 + 2, c - 4, c - 4);
    }
  }
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 12;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

// Marbled resin (Denon DL-110): a dark red base with pearly swirls.
function marbleTexture(base = '#6a0c18', light = '#c01f33', dark = '#33050b') {
  const S = 512;
  const cv = document.createElement('canvas');
  cv.width = cv.height = S;
  const g = cv.getContext('2d');
  g.fillStyle = base; g.fillRect(0, 0, S, S);
  let seed = 11;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  for (let i = 0; i < 170; i++) {
    const col = rnd() < 0.5 ? light : (rnd() < 0.6 ? dark : '#e8909c');
    g.strokeStyle = col; g.globalAlpha = 0.03 + rnd() * 0.1; g.lineWidth = 3 + rnd() * 20; g.lineCap = 'round';
    const x = rnd() * S, y = rnd() * S, a = rnd() * 6.28, l = 160 + rnd() * 420;
    for (const [ox, oy] of [[0, 0], [S, 0], [-S, 0], [0, S], [0, -S]]) {          // tileable
      g.beginPath();
      g.moveTo(x + ox, y + oy);
      g.bezierCurveTo(x + ox + Math.cos(a) * l * 0.4 + rnd() * 60, y + oy + Math.sin(a) * l * 0.4 + rnd() * 60,
        x + ox + Math.cos(a + 0.8) * l * 0.8, y + oy + Math.sin(a + 0.8) * l * 0.8, x + ox + Math.cos(a + 0.4) * l, y + oy + Math.sin(a + 0.4) * l);
      g.stroke();
    }
  }
  g.globalAlpha = 1;
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

// UV by the vertex position and the dominant normal axis (mm / tile); diag = 45° (the fabric threads diagonal).
function projectUV(geo, tile, diag = false) {
  if (!geo.attributes.normal) geo.computeVertexNormals();
  const p = geo.attributes.position, n = geo.attributes.normal, uv = new Float32Array(p.count * 2);
  for (let i = 0; i < p.count; i++) {
    const ax = Math.abs(n.getX(i)), ay = Math.abs(n.getY(i)), az = Math.abs(n.getZ(i));
    let a, b;
    if (az >= ax && az >= ay) { a = p.getX(i); b = p.getY(i); } else if (ax >= ay) { a = p.getY(i); b = p.getZ(i); } else { a = p.getX(i); b = p.getZ(i); }
    a /= tile; b /= tile;
    if (diag) { const u = a + b; b = a - b; a = u; }
    uv[i * 2] = a; uv[i * 2 + 1] = b;
  }
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
}

export function makeMaterials(defs = {}) {
  const out = new Map();
  for (const [name, d] of Object.entries(defs)) {
    const m = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(d.color || '#888888'),
      metalness: d.metalness ?? 0,
      roughness: d.roughness ?? 0.5,
      clearcoat: d.clearcoat ?? 0,
      clearcoatRoughness: 0.08,
      specularIntensity: d.specular ?? 1,
    });
    if (d.texture === 'wood') { m.map = woodTexture(d.base, d.grain); m.userData.wood = true; }
    if (d.texture === 'flake') m.map = flakeTexture();
    if (d.texture === 'carbon') {
      m.map = carbonTexture(d.base, d.hi); m.bumpMap = m.map; m.bumpScale = d.bump ?? 1.2;
      m.userData.uvTile = d.tile || 6; m.userData.uvDiag = true;
    }
    if (d.texture === 'marble') {
      m.map = marbleTexture(d.base, d.light, d.dark);
      m.userData.uvTile = d.tile || 20; m.userData.uvDiag = false;
    }
    if (d.emissive) { m.emissive = new THREE.Color(d.emissive); m.emissiveIntensity = 1.5; }
    if (d.opacity != null && d.opacity < 1) { m.transparent = true; m.opacity = d.opacity; }
    out.set(name, m);
  }
  return out;
}

const fallback = new THREE.MeshPhysicalMaterial({ color: 0x999999, roughness: 0.5 });

// Rotates a geometry with the Y axis (three.js) to the given model axis.
function orientAxis(geo, axis) {
  if (axis === 'x') geo.rotateZ(-Math.PI / 2);
  else if (axis === 'y') { /* already is */ } else geo.rotateX(Math.PI / 2);
  return geo;
}

export function textMesh(text, w, h, color = '#ffffff', opts = {}) {
  const c = document.createElement('canvas');
  const px = Math.min(1024, Math.max(128, Math.round(w * 12)));
  c.width = px; c.height = Math.max(24, Math.round((px * h) / w));
  const g = c.getContext('2d');
  if (opts.bg) { g.fillStyle = opts.bg; g.fillRect(0, 0, c.width, c.height); }
  let fs = c.height * 0.82;
  const font = (s) => `${opts.weight || 600} ${s}px "Helvetica Neue", Arial, "Hiragino Sans", "Noto Sans CJK JP", sans-serif`;
  g.font = font(fs);
  const tw = g.measureText(text).width;
  if (tw > c.width * 0.96) { fs *= (c.width * 0.96) / tw; g.font = font(fs); }
  g.fillStyle = color; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, c.width / 2, c.height / 2);
  const tex = new THREE.CanvasTexture(c);
  tex.anisotropy = 8; tex.colorSpace = THREE.SRGBColorSpace;
  return new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false }));
}

function shapeFrom(outline, holes = []) {
  const s = new THREE.Shape(outline.map(([x, y]) => new THREE.Vector2(x, y)));
  for (const h of holes) {
    const path = new THREE.Path();
    if (h.circle) path.absarc(h.circle[0], h.circle[1], h.circle[2], 0, Math.PI * 2, true);
    else if (h.ellipse) { const [cx, cy, rx, ry, a] = h.ellipse; path.absellipse(cx, cy, rx, ry, 0, Math.PI * 2, true, (a || 0) * DEG); }
    else if (h.slot) {
      const [cx, cy, len, wid, ang] = h.slot;
      const r = wid / 2, half = len / 2 - r, c = Math.cos((ang || 0) * DEG), sn = Math.sin((ang || 0) * DEG);
      const pts = [];
      for (let i = 0; i <= 12; i++) { const a = -Math.PI / 2 + (Math.PI * i) / 12; pts.push([half + r * Math.cos(a), r * Math.sin(a)]); }
      for (let i = 0; i <= 12; i++) { const a = Math.PI / 2 + (Math.PI * i) / 12; pts.push([-half + r * Math.cos(a), r * Math.sin(a)]); }
      path.setFromPoints(pts.reverse().map(([x, y]) => new THREE.Vector2(cx + x * c - y * sn, cy + x * sn + y * c)));
    } else if (h.poly) path.setFromPoints(h.poly.map(([x, y]) => new THREE.Vector2(x, y)));
    s.holes.push(path);
  }
  return s;
}

export function curveThrough(points, straight = false) {
  const v = points.map((p) => new THREE.Vector3(...p));
  if (v.length === 2 || straight) {
    const path = new THREE.CurvePath();
    for (let i = 1; i < v.length; i++) path.add(new THREE.LineCurve3(v[i - 1], v[i]));
    return path;
  }
  return new THREE.CatmullRomCurve3(v, false, 'centripetal');
}

export function tubeMesh(points, r, mat, opts = {}) {
  const curve = curveThrough(points, opts.straight);
  const seg = opts.seg || Math.max(12, points.length * 20), radial = opts.radial || 24;
  const geo = new THREE.TubeGeometry(curve, seg, r, radial, false);
  // a conical tube: the radius falls smoothly from taper[0] to taper[1] (along the curve length)
  const rAt = (t) => (opts.taper ? opts.taper[0] + (opts.taper[1] - opts.taper[0]) * t : r);
  if (opts.taper) {
    const pos = geo.attributes.position, c = new THREE.Vector3(), v = new THREE.Vector3();
    for (let i = 0; i <= seg; i++) {
      curve.getPointAt(i / seg, c);
      const k = rAt(i / seg) / r;
      for (let j = 0; j <= radial; j++) {
        const idx = i * (radial + 1) + j;
        v.fromBufferAttribute(pos, idx).sub(c).multiplyScalar(k).add(c);
        pos.setXYZ(idx, v.x, v.y, v.z);
      }
    }
    pos.needsUpdate = true;
    geo.computeVertexNormals();
  }
  if (mat.userData && mat.userData.uvTile) {          // cylindrical UV: along the length and around the circumference in whole tiles
    const tile = mat.userData.uvTile, len = curve.getLength();
    const rm = opts.taper ? (opts.taper[0] + opts.taper[1]) / 2 : r;
    const N = Math.max(2, Math.round((2 * Math.PI * rm) / tile));
    const uv = geo.attributes.uv;
    for (let i = 0; i < uv.count; i++) {
      let a = uv.getX(i) * len / tile, b = uv.getY(i) * N;
      if (mat.userData.uvDiag) { const u = a + b; b = a - b; a = u; }
      uv.setXY(i, a, b);
    }
    uv.needsUpdate = true;
  }
  const g = new THREE.Group();
  g.add(new THREE.Mesh(geo, mat));
  if (opts.caps || Math.min(r, opts.taper ? Math.min(...opts.taper) : r) > 0.3) {   // capped ends (thin cantilevers only on request: caps)
    for (const [t, p] of [[0, points[0]], [1, points[points.length - 1]]]) {
      const cap = new THREE.Mesh(new THREE.CircleGeometry(rAt(t), 24), mat);
      cap.position.set(...p);
      const tan = curve.getTangent(t).multiplyScalar(t === 0 ? -1 : 1);
      cap.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), tan);
      g.add(cap);
    }
  }
  return g;
}

// ---- a smooth transition / a tube with a variable cross-section ---------------------------------------------
// The cross-section is a superellipse with the semi-axes a (sideways, horizontal) and b (up), the exponent n: 2 = an ellipse, n ≥ 4 ≈ a rounded rectangle (the headshell plate),
// dz = the shift of the cross-section center upwards. The z axis is “up” (the cross-section frame = the horizontal lateral axis × the path direction), so the cross-section never twists.
// It serves a tube that flattens smoothly into the headshell plate (the arm and the headshell are one piece), and “inflated” tubes (Cobra).
const Z_UP = new THREE.Vector3(0, 0, 1);
const smooth01 = (x) => x * x * (3 - 2 * x);

export function sectionGeometry(curve, secAt, { seg = 60, radial = 32, arc = true } = {}) {
  const pos = [], uv = [], idx = [];
  const T = new THREE.Vector3(), S = new THREE.Vector3(), U = new THREE.Vector3(), C = new THREE.Vector3();
  const frames = [];
  for (let i = 0; i <= seg; i++) {
    const t = i / seg;
    if (arc) { curve.getPointAt(t, C); curve.getTangentAt(t, T); } else { curve.getPoint(t, C); curve.getTangent(t, T); }
    T.normalize();
    S.crossVectors(Z_UP, T); if (S.lengthSq() < 1e-8) S.set(0, 1, 0); S.normalize();
    U.crossVectors(T, S).normalize();
    frames.push({ C: C.clone(), T: T.clone(), S: S.clone(), U: U.clone(), sec: secAt(t, i) });
  }
  for (let i = 0; i <= seg; i++) {
    const { C: c, S: s, U: u, sec } = frames[i];
    const e = 2 / Math.max(1.2, sec.n || 2), dz = sec.dz || 0;
    for (let j = 0; j <= radial; j++) {
      const th = (j / radial) * 2 * Math.PI, co = Math.cos(th), si = Math.sin(th);
      const y = sec.a * Math.sign(co) * Math.pow(Math.abs(co), e), z = sec.b * Math.sign(si) * Math.pow(Math.abs(si), e) + dz;
      pos.push(c.x + s.x * y + u.x * z, c.y + s.y * y + u.y * z, c.z + s.z * y + u.z * z);
      uv.push(i / seg, j / radial);
    }
  }
  const W = radial + 1;
  for (let i = 0; i < seg; i++) {
    for (let j = 0; j < radial; j++) {
      const a = i * W + j, b = a + 1, d = a + W, c2 = d + 1;
      idx.push(a, b, d, b, c2, d);
    }
  }
  const bodyCount = pos.length / 3;
  // capping both ends (each with its own vertices so that they have flat normals)
  const cap = (i, sign) => {
    const f = frames[i], base = pos.length / 3;
    pos.push(f.C.x + f.U.x * (f.sec.dz || 0), f.C.y + f.U.y * (f.sec.dz || 0), f.C.z + f.U.z * (f.sec.dz || 0)); uv.push(0.5, 0.5);
    for (let j = 0; j <= radial; j++) { const k = i * W + j; pos.push(pos[k * 3], pos[k * 3 + 1], pos[k * 3 + 2]); uv.push(0.5, 0.5); }
    for (let j = 0; j < radial; j++) {
      const tri = sign > 0 ? [base, base + 1 + j, base + 2 + j] : [base, base + 2 + j, base + 1 + j];
      idx.push(...tri);
    }
  };
  // the shell direction (j grows ↔ “up” at θ = 0): the end cap (sign +1) has the outer normal +T
  cap(seg, -1); cap(0, 1);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  const n = geo.attributes.normal;
  for (let i = 0; i <= seg; i++) {                              // the seam (j = 0 and j = radial are the same point) - the normals averaged
    const a = i * W, b = i * W + radial;
    const x = n.getX(a) + n.getX(b), y = n.getY(a) + n.getY(b), z = n.getZ(a) + n.getZ(b), l = Math.hypot(x, y, z) || 1;
    n.setXYZ(a, x / l, y / l, z / l); n.setXYZ(b, x / l, y / l, z / l);
  }
  n.needsUpdate = true;
  return { geo, bodyCount, frames };
}

// the arm/transition path: a curve through points, the cross-sections by the position along the curve (in mm from the start `s`, or from the end `e`)
function sectionAtFactory(list, len) {
  const L = list.map((q) => ({ at: q.e !== undefined ? len - q.e : q.s || 0, a: q.a, b: q.b, n: q.n || 2, dz: q.dz || 0 })).sort((p, q) => p.at - q.at);
  // a smooth (C1) course: Hermite interpolation, with zero slope at the ends so that no kinks or “waves” arise between the cross-sections
  const slope = (c, k) => {
    if (k <= 0 || k >= L.length - 1) return 0;
    const d = L[k + 1].at - L[k - 1].at;
    return d > 1e-6 ? (L[k + 1][c] - L[k - 1][c]) / d : 0;
  };
  const herm = (c, k, t, h) => {
    const t2 = t * t, t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * L[k][c] + (t3 - 2 * t2 + t) * h * slope(c, k) + (-2 * t3 + 3 * t2) * L[k + 1][c] + (t3 - t2) * h * slope(c, k + 1);
  };
  return (t) => {
    const x = t * len;
    if (x <= L[0].at) return L[0];
    for (let k = 1; k < L.length; k++) {
      if (x <= L[k].at) {
        const h = Math.max(1e-6, L[k].at - L[k - 1].at), f = Math.min(1, Math.max(0, (x - L[k - 1].at) / h));
        return { a: Math.max(0.05, herm('a', k - 1, f, h)), b: Math.max(0.05, herm('b', k - 1, f, h)), n: Math.max(1.2, herm('n', k - 1, f, h)), dz: herm('dz', k - 1, f, h) };
      }
    }
    return L[L.length - 1];
  };
}

function applyTileUV(geo, mat, len, rm, bodyCount) {
  if (!(mat.userData && mat.userData.uvTile)) return;
  const tile = mat.userData.uvTile, N = Math.max(2, Math.round((2 * Math.PI * rm) / tile));
  const uv = geo.attributes.uv;
  for (let i = 0; i < bodyCount; i++) {
    let a = uv.getX(i) * len / tile, b = uv.getY(i) * N;
    if (mat.userData.uvDiag) { const u = a + b; b = a - b; a = u; }
    uv.setXY(i, a, b);
  }
  uv.needsUpdate = true;
}

// a tube with cross-sections: `sections` = [{s|e, a, b, n, dz}], see sectionGeometry
export function sectionTubeMesh(points, sections, mat, opts = {}) {
  const curve = curveThrough(points, opts.straight);
  const len = curve.getLength();
  const { geo, bodyCount } = sectionGeometry(curve, sectionAtFactory(sections, len), { seg: opts.seg || 220, radial: opts.radial || 40 });
  const rm = sections.reduce((m, q) => m + (q.a + q.b) / 2, 0) / sections.length;
  applyTileUV(geo, mat, len, rm, bodyCount);
  const g = new THREE.Group();
  g.add(new THREE.Mesh(geo, mat));
  return g;
}

// `sweep`: a free transition - path [[x,y,z],…] and secs [[a, b, n],…] (the same count), the cross-section smooth between the points
function sweepMesh(part, mat) {
  const pts = part.path, k = pts.length;
  const curve = curveThrough(pts);
  // the cross-sections between the nodes: a cubic (Catmull-Rom) interpolation so that no steps arise between the nodes
  const sec = (i, c) => { const q = part.secs[Math.min(k - 1, Math.max(0, i))]; return c === 2 ? (q[2] ?? 2) : q[c]; };
  const cr = (c, i, f) => {
    const p0 = sec(i - 1, c), p1 = sec(i, c), p2 = sec(i + 1, c), p3 = sec(i + 2, c), f2 = f * f, f3 = f2 * f;
    return 0.5 * (2 * p1 + (p2 - p0) * f + (2 * p0 - 5 * p1 + 4 * p2 - p3) * f2 + (3 * p1 - p0 - 3 * p2 + p3) * f3);
  };
  const secAt = (t) => {
    const x = Math.min(k - 1 - 1e-9, Math.max(0, t * (k - 1))), i = Math.floor(x), f = x - i;
    return { a: Math.max(0.05, cr(0, i, f)), b: Math.max(0.05, cr(1, i, f)), n: Math.max(1.2, cr(2, i, f)), dz: 0 };
  };
  const { geo, bodyCount } = sectionGeometry(curve, secAt, { seg: part.steps || 48, radial: part.radial || 36, arc: false });
  applyTileUV(geo, mat, curve.getLength(), part.secs.reduce((m, q) => m + (q[0] + q[1]) / 2, 0) / k, bodyCount);
  return new THREE.Mesh(geo, mat);
}

// A belt: the outer tangents of two pulleys [x, y, r] in the z plane.
// With a diameter `round` it has a round cross-section (a silicone cord), otherwise a flat h × t.
function beltMesh(a, b, z, h, t, mat, round) {
  const [x1, y1, r1] = a, [x2, y2, r2] = b;
  const d = Math.hypot(x2 - x1, y2 - y1);
  const base = Math.atan2(y2 - y1, x2 - x1);
  const off = Math.acos(Math.max(-1, Math.min(1, (r1 - r2) / d)));
  const loop = (grow) => {
    const pts = [];
    const R1 = r1 + grow, R2 = r2 + grow;
    const n = 48;
    for (let i = 0; i <= n; i++) { const ang = base + off + ((2 * Math.PI - 2 * off) * i) / n; pts.push(new THREE.Vector2(x1 + R1 * Math.cos(ang), y1 + R1 * Math.sin(ang))); }
    for (let i = 0; i <= n; i++) { const ang = base - off + (2 * off * i) / n; pts.push(new THREE.Vector2(x2 + R2 * Math.cos(ang), y2 + R2 * Math.sin(ang))); }
    return pts;
  };
  if (round) {
    const v = loop(round / 2).map((p) => new THREE.Vector3(p.x, p.y, z));
    const path = new THREE.CurvePath();
    for (let i = 0; i < v.length; i++) { const q = v[(i + 1) % v.length]; if (v[i].distanceTo(q) > 1e-6) path.add(new THREE.LineCurve3(v[i], q)); }
    return new THREE.Mesh(new THREE.TubeGeometry(path, 900, round / 2, 14, true), mat);
  }
  const shape = new THREE.Shape(loop(t));
  shape.holes.push(new THREE.Path(loop(0)));
  const geo = new THREE.ExtrudeGeometry(shape, { depth: h, bevelEnabled: false, curveSegments: 4 });
  geo.translate(0, 0, z - h / 2);
  return new THREE.Mesh(geo, mat);
}

function knurlGeometry(r, h, n, depth) {
  const geo = new THREE.CylinderGeometry(r, r, h, n * 4, 1, false);
  const p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), z = p.getZ(i);
    const rr = Math.hypot(x, z);
    if (rr < r * 0.99) continue;
    const a = Math.atan2(z, x);
    const k = Math.round((a / (2 * Math.PI)) * n * 4);
    const f = (rr - (((k % 4) + 4) % 4 < 2 ? 0 : depth)) / rr;
    p.setX(i, x * f); p.setZ(i, z * f);
  }
  const g2 = geo.toNonIndexed();
  g2.computeVertexNormals();
  return g2;
}

// A cylinder with oval dimples around the circumference (a turntable foot for gripping with the fingers). The z axis, the center at the origin.
// n dimples of the width w and the height dh [mm], the center of the dimples at the height zc above the cylinder center, the depth depth, the edge chamfer ch.
function scallopGeometry({ r, h, n = 10, depth = 3, w = 14, dh = h * 0.6, zc = 0, chamfer = 1 }) {
  const seg = n * 24, rows = 48;
  const pos = [], idx = [];
  const radius = (a, z) => {
    const step = (2 * Math.PI) / n;
    const da = a - Math.round(a / step) * step;                   // the angular distance from the center of the nearest dimple
    const u = (da * r) / (w / 2), v = (z - zc) / (dh / 2);
    const q = 1 - u * u - v * v;
    const edge = Math.max(0, chamfer - (h / 2 - Math.abs(z)));    // the chamfered upper and lower edge
    return r - edge - (q > 0 ? depth * Math.pow(q, 0.7) : 0);
  };
  for (let j = 0; j <= rows; j++) {
    const z = -h / 2 + (h * j) / rows;
    for (let i = 0; i < seg; i++) { const a = (2 * Math.PI * i) / seg; const rr = radius(a, z); pos.push(rr * Math.cos(a), rr * Math.sin(a), z); }
  }
  for (let j = 0; j < rows; j++) for (let i = 0; i < seg; i++) {
    const k = j * seg + i, l = j * seg + ((i + 1) % seg);
    idx.push(k, l, l + seg, k, l + seg, k + seg);
  }
  const addCap = (z, up) => {                                      // separate vertices so that the edge of the lid stays sharp
    const c = pos.length / 3;
    pos.push(0, 0, z);
    for (let i = 0; i < seg; i++) { const a = (2 * Math.PI * i) / seg; const rr = radius(a, z); pos.push(rr * Math.cos(a), rr * Math.sin(a), z); }
    for (let i = 0; i < seg; i++) { const p = c + 1 + i, q = c + 1 + ((i + 1) % seg); if (up) idx.push(c, p, q); else idx.push(c, q, p); }
  };
  addCap(h / 2, true); addCap(-h / 2, false);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  return geo;
}

// A fine “flaky” drawing of the metallic paint (deterministic); the map changes the color brightness only slightly.
function flakeTexture() {
  const c = document.createElement('canvas');
  c.width = 256; c.height = 256;
  const g = c.getContext('2d'), img = g.createImageData(256, 256);
  let seed = 11;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  for (let i = 0; i < 256 * 256; i++) {
    const q = rnd(), v = q > 0.965 ? 255 : 196 + Math.round(rnd() * 30);
    img.data[i * 4] = v; img.data[i * 4 + 1] = v; img.data[i * 4 + 2] = v; img.data[i * 4 + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

// the value of a polyline [[x, z], …] (x grows) at the point x
function polyAt(line, x) {
  if (x <= line[0][0]) return line[0][1];
  for (let i = 1; i < line.length; i++) if (x <= line[i][0]) {
    const [x0, z0] = line[i - 1], [x1, z1] = line[i];
    return z0 + ((z1 - z0) * (x - x0)) / (x1 - x0 || 1);
  }
  return line[line.length - 1][1];
}

// The depth of a round depression (a “fingerprint”): rounded at the top, from the height mid downwards it widens and runs out
// over the lower edge (skew tilts it forward). The cross-section is an arc (round: smaller = steeper walls), soft = the rounding of the edge.
// The depth grows from the edge to the axis without a break, so the surface is dished everywhere.
export function dishDepth({ x: cx, top, mid, halfWidth, flare = 0, skew = 0, depth, soft = 0.04, round = 0.35 }, x, z) {
  const low = Math.max(0, mid - z), w = halfWidth + flare * low * low;
  const t = Math.max(0, z - mid) / (top - mid), s = (x - cx - skew * (top - z)) / w;   // skew: the tilt of the depression axis (mm forward per mm of height downwards)
  const q = 1 - s * s - t * t;
  if (q <= 0) return 0;
  const arc = (Math.sqrt(q + round) - Math.sqrt(round)) / (Math.sqrt(1 + round) - Math.sqrt(round));
  return (depth * arc * (1 + soft) * q) / (q + soft);
}

// A side wall with a relief: the outline in the xz plane (the upper and lower polyline), the thickness from |y| = inner to outer
// on the side side (±1), chamfered edges (facets) and a round depression (dish, see dishDepth).
export function wallGeometry({ top, bottom, inner, outer, side = 1, facets = {}, dish, res = 0.11 }) {
  const x0 = bottom[0][0], x1 = bottom[bottom.length - 1][0];
  const { front, rear, topEdge, bottomEdge, taper, barrel } = facets;
  // Optional: `barrel {x, R}` = the side wall in plan is an arc of the radius R with the apex at x (a barrel-shaped body; beyond `front.from`
  // the arc is replaced by a flat facet), `taper {from, k}` = below the height `from` the wall narrows smoothly downwards (by k·(from − z)²).
  const xs = new Set([x0, x1, ...bottom.map((q) => q[0]), ...top.map((q) => q[0])]);
  for (const f of [front, rear]) if (f) xs.add(f.from);
  const nx = Math.ceil((x1 - x0) / res);
  for (let i = 1; i < nx; i++) xs.add(x0 + ((x1 - x0) * i) / nx);
  const cols = [...xs].filter((x) => x >= x0 && x <= x1).sort((a, b) => a - b);
  const wt = topEdge?.width || 0, wb = bottomEdge?.width || 0;
  const hMax = Math.max(...cols.map((x) => polyAt(top, x) - polyAt(bottom, x)));
  const segs = [wt ? 8 : 0, Math.ceil((hMax - wt - wb) / res), wb ? 10 : 0];
  const column = (x) => {
    const zt = polyAt(top, x), zb = polyAt(bottom, x);
    const marks = [zt, zt - wt, zb + wb, zb], out = [zt];
    for (let s = 0; s < 3; s++) for (let k = 1; k <= segs[s]; k++) out.push(marks[s] + ((marks[s + 1] - marks[s]) * k) / segs[s]);
    if (taper) { out.push(Math.max(zb, Math.min(zt, taper.from))); out.sort((a, b) => b - a); }   // the narrowing break lies on a grid line
    return out;
  };
  const base = (x, z) => {                                        // the outer surface with chamfered edges
    let y = outer;                                                // the chamfers add up: the edges stay on the grid lines
    if (barrel) y -= ((front && x > front.from ? front.from : x) - barrel.x) ** 2 / (2 * barrel.R);
    if (front && x > front.from) y -= (x - front.from) * front.slope;
    if (rear && x < rear.from) y -= (rear.from - x) * rear.slope;
    if (taper && z < taper.from) y -= taper.k * (taper.from - z) ** 2;
    const dt = polyAt(top, x) - z, db = z - polyAt(bottom, x);
    if (wt && dt < wt) y -= (wt - dt) * topEdge.slope;
    if (wb && db < wb) y -= (wb - db) * bottomEdge.slope;
    return y;
  };
  // in the depression the lower chamfer vanishes smoothly; the surface only falls with the growing depth of the dimple (no bump)
  const sink = (x, z) => (dish ? dishDepth(dish, x, z) : 0);
  const dent = (x, z) => {
    const d = sink(x, z);
    if (d <= 0) return 0;
    const db = z - polyAt(bottom, x);
    if (!wb || db >= wb) return d;
    const cut = (wb - db) * bottomEdge.slope, fade = Math.max(0, 1 - d / (2 * wb * bottomEdge.slope));
    return d - cut * (1 - fade * fade);
  };
  const yAt = (x, z) => Math.max(inner + 0.05, base(x, z) - dent(x, z));
  const grid = cols.map((x) => column(x).map((z) => [x, side * yAt(x, z), z]));
  const pos = [], nor = [];
  const flatNormal = (a, b, c) => new THREE.Vector3().fromArray(c).sub(new THREE.Vector3().fromArray(b))
    .cross(new THREE.Vector3().fromArray(a).sub(new THREE.Vector3().fromArray(b))).normalize().toArray();
  const tri = (a, b, c, normals) => {
    const v = side > 0 ? [a, b, c] : [a, c, b];
    const n = normals ? v.map(normals) : Array(3).fill(flatNormal(...v));
    for (let i = 0; i < 3; i++) { pos.push(...v[i]); nor.push(...n[i]); }
  };
  // The chamfered edges lie on the grid lines → outside the depression the slope from the triangle centroid gives a sharp edge.
  // In the depression the normal is computed at the vertex, so the surface is smooth.
  const diff = (f, x, z, h) => [(f(x + h, z) - f(x - h, z)) / (2 * h), (f(x, z + h) - f(x, z - h)) / (2 * h)];
  const total = (x, z) => base(x, z) - dent(x, z);
  const unit = (fx, fz) => { const l = Math.hypot(fx, 1, fz); return [-fx / l, side / l, -fz / l]; };
  const cache = new Map();
  const smoothNormal = (q) => {
    const key = q[0].toFixed(4) + ',' + q[2].toFixed(4);
    let n = cache.get(key);
    if (!n) cache.set(key, (n = unit(...diff(total, q[0], q[2], 0.05))));
    return n;
  };
  const face = (a, b, c) => {
    if ([a, b, c].some((q) => sink(q[0], q[2]) > 0)) { tri(a, b, c, smoothNormal); return; }
    if (barrel) {                                                 // a round surface: the normal at the vertex; the chamfered edges (top/bottom) stay sharp
      const zc = (a[2] + b[2] + c[2]) / 3, xc = (a[0] + b[0] + c[0]) / 3;
      const bevel = (wt && polyAt(top, xc) - zc < wt - 1e-6) || (wb && zc - polyAt(bottom, xc) < wb - 1e-6);
      const crease = front && Math.min(a[0], b[0], c[0]) < front.from && Math.max(a[0], b[0], c[0]) > front.from;
      if (!bevel && !crease) { tri(a, b, c, smoothNormal); return; }
    }
    const n = unit(...diff(base, (a[0] + b[0] + c[0]) / 3, (a[2] + b[2] + c[2]) / 3, 1e-4));
    tri(a, b, c, () => n);
  };
  const quad = (a, b, c, d) => { tri(a, b, c); tri(a, c, d); };
  const ni = cols.length, nj = grid[0].length;
  for (let i = 0; i < ni - 1; i++) for (let j = 0; j < nj - 1; j++) {
    face(grid[i][j], grid[i + 1][j], grid[i + 1][j + 1]);
    face(grid[i][j], grid[i + 1][j + 1], grid[i][j + 1]);
  }
  const loop = [];                                                // the circumference in one direction
  for (let i = 0; i < ni; i++) loop.push(grid[i][0]);
  for (let j = 1; j < nj; j++) loop.push(grid[ni - 1][j]);
  for (let i = ni - 2; i >= 0; i--) loop.push(grid[i][nj - 1]);
  for (let j = nj - 2; j >= 0; j--) loop.push(grid[0][j]);
  const back = (q) => [q[0], side * inner, q[2]];
  for (let k = 0; k < loop.length - 1; k++) quad(loop[k], back(loop[k]), back(loop[k + 1]), loop[k + 1]);
  for (let i = 0; i < ni - 1; i++) quad(back(grid[i][0]), back(grid[i][nj - 1]), back(grid[i + 1][nj - 1]), back(grid[i + 1][0]));
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  const uv = new Float32Array((pos.length / 3) * 2);
  for (let i = 0; i < pos.length / 3; i++) { uv[i * 2] = (pos[i * 3] + Math.abs(pos[i * 3 + 1])) / 12; uv[i * 2 + 1] = (pos[i * 3 + 2] + Math.abs(pos[i * 3 + 1]) * 0.37) / 12; }
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  // a slight darkening with depth (less light falls into a dimple) so that the eye does not read it as a bulge
  const col = new Float32Array(pos.length);
  for (let i = 0; i < pos.length / 3; i++) {
    let k = 1;
    if (dish && Math.abs(pos[i * 3 + 1]) > inner + 0.01) {
      const x = pos[i * 3], z = pos[i * 3 + 2], up = Math.max(0, Math.min(1, (z - dish.mid + 3) / (dish.top - dish.mid + 3)));
      k = 1 - (dish.shade ?? 0.5) * Math.sqrt(sink(x, z) / dish.depth) * (0.5 + 0.5 * up);
    }
    col[i * 3] = col[i * 3 + 1] = col[i * 3 + 2] = k;
  }
  geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
  return geo;
}

// A truncated cuboid: the upper and lower rectangle [x0, x1, y0, y1] at the heights z = [upper, lower] (a cartridge body tapering towards the stylus).
function frustumGeometry(top, bottom, [zt, zb]) {
  const [a0, a1, b0, b1] = top, [c0, c1, d0, d1] = bottom;
  const v = [[a0, b0, zt], [a1, b0, zt], [a1, b1, zt], [a0, b1, zt], [c0, d0, zb], [c1, d0, zb], [c1, d1, zb], [c0, d1, zb]];
  const cen = v.reduce((s, p) => [s[0] + p[0] / 8, s[1] + p[1] / 8, s[2] + p[2] / 8], [0, 0, 0]);
  const quads = [[0, 1, 2, 3], [7, 6, 5, 4], [0, 4, 5, 1], [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]];
  const pos = [];
  const tri = (p, q, r) => {
    const u = new THREE.Vector3(...q).sub(new THREE.Vector3(...p)), w = new THREE.Vector3(...r).sub(new THREE.Vector3(...p));
    const n = u.cross(w);
    const mid = [(p[0] + q[0] + r[0]) / 3 - cen[0], (p[1] + q[1] + r[1]) / 3 - cen[1], (p[2] + q[2] + r[2]) / 3 - cen[2]];
    const out = n.x * mid[0] + n.y * mid[1] + n.z * mid[2] >= 0;      // turn the vertices so that the normal points out of the body
    pos.push(...p, ...(out ? q : r), ...(out ? r : q));
  };
  for (const [i, j, k, l] of quads) { tri(v[i], v[j], v[k]); tri(v[i], v[k], v[l]); }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.computeVertexNormals();
  return geo;
}

// A free triangle surface: v = [[x, y, z], …], f = [[i, j, k], …] (the outer side = counter-clockwise).
// Face normals (sharp facets) - for cartridge bodies composed of flat faces.
function meshGeometry(part) {
  const pos = [];
  for (const [i, j, k] of part.f) pos.push(...part.v[i], ...part.v[j], ...part.v[k]);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.computeVertexNormals();
  if (part.smooth) smoothByAngle(geo, part.smooth);   // 'smooth' = the angle [°] below which the normals of the adjacent facets are smoothed (a smooth surface)
  return geo;
}

// The dots of the strobe ring (SL-1200G): rows [{r, n, d0, d1, k, ph}] - n dots at the radius r, the diameter varies around the circumference
// from d0 to d1 with k periods and the phase ph [rad]; h = the dot height. One InstancedMesh, so cheap even for hundreds of thousands of triangles.
function dotsMesh(part, mat) {
  const seg = part.seg || 10, h = part.h || 0.4;
  const geo = new THREE.CylinderGeometry(0.5, 0.5, h, seg).rotateX(Math.PI / 2);
  const total = part.rows.reduce((s, r) => s + r.n, 0);
  const mesh = new THREE.InstancedMesh(geo, mat, total);
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), p = new THREE.Vector3(), sc = new THREE.Vector3();
  let idx = 0;
  for (const row of part.rows) {
    for (let i = 0; i < row.n; i++) {
      const a = (2 * Math.PI * i) / row.n;
      const d = row.d0 + (row.d1 - row.d0) * (0.5 + 0.5 * Math.sin((row.k || 1) * a + (row.ph || 0)));
      p.set(row.r * Math.cos(a), row.r * Math.sin(a), 0); sc.set(d, d, 1);
      mesh.setMatrixAt(idx++, m.compose(p, q, sc));
    }
  }
  mesh.instanceMatrix.needsUpdate = true;
  mesh.computeBoundingSphere();
  return mesh;
}

function screwObject(r, mat) {
  const g = new THREE.Group();
  const head = new THREE.Mesh(new THREE.CylinderGeometry(r, r, r * 0.9, 32).rotateX(Math.PI / 2), mat);
  const socket = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.5, r * 0.5, r * 0.15, 6).rotateX(Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x15151a, roughness: 0.6 }));
  socket.position.z = r * 0.46;
  g.add(head, socket);
  return g;
}

export function buildPart(part, mats) {
  const mat = mats.get(part.mat) || fallback;
  let obj;
  switch (part.type) {
    case 'box': {
      const [x, y, z] = part.size;
      const rad = Math.min(part.radius || 0, x / 2 - 0.01, y / 2 - 0.01, z / 2 - 0.01);
      obj = new THREE.Mesh(rad > 0 ? new RoundedBoxGeometry(x, y, z, 4, rad) : new THREE.BoxGeometry(x, y, z), mat);
      if (mat.map) planarUV(obj.geometry, x, y);
      break;
    }
    case 'cylinder': {
      const geo = new THREE.CylinderGeometry(part.r2 ?? part.r, part.r, part.h, part.segments || 48, 1, !!part.open);
      obj = new THREE.Mesh(orientAxis(geo, part.axis || 'z'), mat);
      break;
    }
    case 'sphere':
      obj = new THREE.Mesh(new THREE.SphereGeometry(part.r, 32, 20), mat);
      if (part.scale) obj.scale.set(...part.scale);
      break;
    case 'torus': {
      const geo = new THREE.TorusGeometry(part.R, part.r, 16, 64, (part.arc ?? 360) * DEG);
      if (part.axis === 'x') geo.rotateY(Math.PI / 2); else if (part.axis === 'y') geo.rotateX(Math.PI / 2);
      obj = new THREE.Mesh(geo, mat);
      break;
    }
    case 'lathe': {
      const pts = part.profile.map(([r, z]) => new THREE.Vector2(r, z));
      let geo = new THREE.LatheGeometry(pts, part.segments || 72);
      geo = geo.toNonIndexed();
      // sharp edges between the profile segments
      geo.computeVertexNormals();
      if (!part.flat) smoothByAngle(geo, part.angle ?? 35);   // 'angle' = from what break the edge stays sharp
      obj = new THREE.Mesh(orientAxis(geo, part.axis || 'z'), mat);
      break;
    }
    case 'ring': {
      const h = part.h / 2;
      const pts = [[part.r1, -h], [part.r2, -h], [part.r2, h], [part.r1, h], [part.r1, -h]].map(([r, z]) => new THREE.Vector2(r, z));
      const geo = new THREE.LatheGeometry(pts, part.segments || 96).toNonIndexed();
      geo.computeVertexNormals(); smoothByAngle(geo, 35);
      obj = new THREE.Mesh(orientAxis(geo, part.axis || 'z'), mat);
      break;
    }
    case 'extrude': {
      const bevel = part.bevel || 0;
      const depth = Math.max(0.01, part.depth - 2 * bevel);
      const geo = new THREE.ExtrudeGeometry(shapeFrom(part.outline, part.holes), {
        depth, bevelEnabled: bevel > 0, bevelThickness: bevel, bevelSize: bevel, bevelOffset: -bevel, bevelSegments: 3, curveSegments: 32,
      });
      geo.translate(0, 0, -depth / 2);
      if (mat.userData && mat.userData.wood && (!part.plane || part.plane === 'xy')) {                // wood on a moulding: UV by the outline dimensions (otherwise the grain is microscopic)
        geo.computeBoundingBox();
        const bb = geo.boundingBox;
        planarUV(geo, Math.max(1, bb.max.x - bb.min.x), Math.max(1, bb.max.y - bb.min.y));
      }
      if (part.plane === 'xz') geo.rotateX(Math.PI / 2);            // the shape (x, z), the thickness along y
      else if (part.plane === 'yz') { geo.rotateX(Math.PI / 2); geo.rotateZ(Math.PI / 2); }
      obj = new THREE.Mesh(geo, mat);
      break;
    }
    case 'tube':
      obj = tubeMesh(part.points, part.r, mat, { straight: part.straight, caps: part.caps, radial: part.r < 1 ? 12 : 24 });
      break;
    case 'sweep':
      obj = sweepMesh(part, mat);
      break;
    case 'knurl':
      obj = new THREE.Mesh(orientAxis(knurlGeometry(part.r, part.h, part.n || 60, part.depth || 0.4), part.axis || 'z'), mat);
      break;
    case 'screw': {
      obj = screwObject(part.r, mat);
      if (part.axis === 'x') obj.rotation.y = Math.PI / 2; else if (part.axis === 'y') obj.rotation.x = -Math.PI / 2;
      break;
    }
    case 'belt':
      obj = beltMesh(part.a, part.b, part.z, part.h, part.t, mat, part.round);
      break;
    case 'wall': {
      const m = mat.clone(); m.vertexColors = true;
      obj = new THREE.Mesh(wallGeometry(part), m);
      obj.userData.noReceive = true;                // the shadow map is coarse for such a small part (“jagged” shadows)
      break;
    }
    case 'scallop':
      obj = new THREE.Mesh(scallopGeometry(part), mat);
      break;
    case 'frustum':
      obj = new THREE.Mesh(frustumGeometry(part.top, part.bottom, part.z), mat);
      break;
    case 'dots':
      obj = dotsMesh(part, mat);
      break;
    case 'strobe':                                   // the rows of dots that stand still or move under a flickering light (strobe.js)
      obj = strobeMesh(part, mat);
      break;
    case 'mesh':
      obj = new THREE.Mesh(meshGeometry(part), mat);
      break;
    case 'text': {
      const m = textMesh(part.text, part.size[0], part.size[1], part.color, { bg: part.bg, weight: part.weight });
      obj = new THREE.Group();
      if (part.face === '+x') { m.rotation.set(Math.PI / 2, Math.PI / 2, 0, 'YXZ'); m.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, 1), new THREE.Vector3(1, 0, 0))); }
      else if (part.face === '+y') m.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3(-1, 0, 0), new THREE.Vector3(0, 0, 1), new THREE.Vector3(0, 1, 0)));
      else if (part.face === '-y') m.rotation.x = Math.PI / 2;
      obj.add(m);
      break;
    }
    default:
      console.warn('Unknown part type in the model:', part.type);
      obj = new THREE.Group();
  }
  if (mat.userData && mat.userData.uvTile && part.type !== 'tube' && part.type !== 'sweep') {
    obj.traverse((o) => { if (o.isMesh && !o.isInstancedMesh && o.geometry) projectUV(o.geometry, mat.userData.uvTile, mat.userData.uvDiag); });
  }
  const w = new THREE.Group();
  w.add(obj);
  if (part.at && part.type !== 'tube' && part.type !== 'belt' && part.type !== 'sweep') w.position.set(...part.at);
  if (part.rot) w.rotation.set(part.rot[0] * DEG, part.rot[1] * DEG, part.rot[2] * DEG);
  if (part.name) w.name = part.name;
  return w;
}

// Smoothing the normals for adjacent faces that enclose a smaller angle than `deg`.
export function smoothByAngle(geo, deg, precision = 1000) {
  const p = geo.attributes.position, n = geo.attributes.normal;
  const map = new Map();
  const q = (v) => Math.round(v * precision) + 0;     // “+ 0” unifies −0 and 0 (otherwise a seam stays visible on a body of revolution)
  const key = (i) => `${q(p.getX(i))},${q(p.getY(i))},${q(p.getZ(i))}`;
  for (let i = 0; i < p.count; i++) { const k = key(i); if (!map.has(k)) map.set(k, []); map.get(k).push(i); }
  const orig = Float32Array.from(n.array);
  const cos = Math.cos(deg * DEG);
  const a = new THREE.Vector3(), b = new THREE.Vector3(), sum = new THREE.Vector3();
  for (const ids of map.values()) {
    for (const i of ids) {
      a.fromArray(orig, i * 3); sum.set(0, 0, 0);
      for (const j of ids) { b.fromArray(orig, j * 3); if (b.lengthSq() > 0 && a.dot(b) >= cos) sum.add(b); }
      if (sum.lengthSq() > 0) { sum.normalize(); n.setXYZ(i, sum.x, sum.y, sum.z); }
    }
  }
}

// All the groups of the model → { name: THREE.Group }
export function buildModel(model) {
  const mats = makeMaterials(model.materials);
  const groups = {};
  for (const [name, parts] of Object.entries(model.groups || {})) {
    const g = new THREE.Group();
    g.name = name;
    for (const part of parts) {
      try { g.add(buildPart(part, mats)); } catch (e) { console.error('Part error', model.id, name, part, e); }
    }
    groups[name] = g;
  }
  return { groups, mats };
}
