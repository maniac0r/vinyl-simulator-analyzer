// The physics core of the simulation (pure functions, the only dependency is i18n.js for the texts - it is tested in tests/physics.test.mjs).
//
// Coordinates (the chassis frame): the origin = the spindle axis at the record surface level, x to the right, y to the back, z up; units mm.
// The platter turns clockwise (seen from above), the arm pivot axis is at the right back.
// The cartridge frame: x forward (the groove travel direction), y to the left (= towards the record edge), z up.
// Signs (the same as in the calibrator):
//   azimuth θ > 0  = the top of the cartridge tilted towards the record edge
//   SRA 92°        = the top of the stylus tilted forward (in the groove travel direction); raising the arm increases SRA
//   TAE δ > 0      = the cartridge needs to be turned clockwise
//   H > 0          = the groove pushes the stylus towards the edge (the more loaded inner wall = the left channel)

import { t as tl, decLoc } from './i18n.js';

export const GRAV = 9.80665;
export const DEG = Math.PI / 180;
export const R_OUT = 146.05;
export const R_IN = 60.325;
export const PIVOT_AZIMUTH_DEG = 27;          // the default direction from the spindle to the arm axis (Signature 12); other turntables have it in the model (pivotAzimuthDeg)
export const E_STAR_PA = 3.57e9;              // the diamond-vinyl contact module (E of vinyl ≈ 3 GPa, ν ≈ 0.4)
export const GROOVE_TOP_HALF = 28;            // µm - half of the groove width at the top (width ≈ 56 µm, 90°)
export const CONTACT_S = 25;                  // µm - the distance of the contact from the groove bottom along the wall

// ---------------------------------------------------------------- vectors and 3×3 matrices (row by row)
export const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
export const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const scale = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
export const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export const norm = (a) => Math.hypot(a[0], a[1], a[2]);
export const unit = (a) => { const n = norm(a) || 1; return [a[0] / n, a[1] / n, a[2] / n]; };
export const I3 = () => [1, 0, 0, 0, 1, 0, 0, 0, 1];
export const Rx = (a) => [1, 0, 0, 0, Math.cos(a), -Math.sin(a), 0, Math.sin(a), Math.cos(a)];
export const Ry = (a) => [Math.cos(a), 0, Math.sin(a), 0, 1, 0, -Math.sin(a), 0, Math.cos(a)];
export const Rz = (a) => [Math.cos(a), -Math.sin(a), 0, Math.sin(a), Math.cos(a), 0, 0, 0, 1];
export function mm(...ms) {
  return ms.reduce((A, B) => {
    const C = new Array(9);
    for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) C[3 * i + j] = A[3 * i] * B[j] + A[3 * i + 1] * B[3 + j] + A[3 * i + 2] * B[6 + j];
    return C;
  });
}
export const mv = (M, v) => [M[0] * v[0] + M[1] * v[1] + M[2] * v[2], M[3] * v[0] + M[4] * v[1] + M[5] * v[2], M[6] * v[0] + M[7] * v[1] + M[8] * v[2]];
export const tr = (M) => [M[0], M[3], M[6], M[1], M[4], M[7], M[2], M[5], M[8]];

// ---------------------------------------------------------------- the arm geometry (identical to vsa/geometry.py)
export function nullsToGeometry(L, r1, r2) {
  const s = (r1 + r2) / (2 * L);
  const beta = Math.asin(s) / DEG;
  const d = Math.sqrt(L * L - r1 * r2);
  return { d, beta, overhang: L - d };
}

// The null points [r1, r2] in mm for a standard IEC record (R 60.325 - 146.05 mm), unless stated otherwise.
// Baerwald = Löfgren A (peak distortion equivalence), Löfgren B (minimum RMS distortion), Stevenson (the inner null point
// at 60.325 mm), UNI-DIN (63.3 / 112.5 mm). The DIN variants assume an inner groove of 57.5 mm.
// the ids 'baerwald', 'lofgren_b', 'stevenson' must stay identical to vsa/geometry.py (the calibrator).
export const ALIGN_PRESETS = {
  project: { name: 'Pro-Ject manual (291.6 mm / 18°)', short: tl('Manufacturer') },
  baerwald: { name: 'Baerwald / Löfgren A (IEC)', short: 'Baerwald', nulls: [66.0, 120.9] },
  lofgren_b: { name: 'Löfgren B (IEC)', short: 'Löfgren B', nulls: [70.3, 116.6] },
  stevenson: { name: 'Stevenson (IEC)', short: 'Stevenson', nulls: [60.325, 117.4] },
  unidin: { name: 'UNI-DIN', short: 'UNI-DIN', nulls: [63.3, 112.5] },
  baerwald_din: { name: 'Löfgren A (DIN)', short: 'Löfgren A DIN', nulls: [63.1, 119.17] },
  lofgren_b_din: { name: 'Löfgren B (DIN)', short: 'Löfgren B DIN', nulls: [67.41, 114.86] },
};

// The geometry according to the manufacturer of the current arm (set when the models are loaded, see main.js).
export const MFR = { name: 'Pro-Ject manual', d: 291.6, beta: 18.0, nulls: [62.5, 125.85], label: 'Pro-Ject manual (291.6 mm / 18°)' };
export function setManufacturer({ name, d, beta, nulls }, L) {
  MFR.name = name ? tl(name) : tl('manufacturer');
  MFR.d = d; MFR.beta = beta;
  MFR.nulls = nulls || (L ? nullRadii(L, d, beta) : null);
  MFR.label = `${MFR.name} (${decLoc(d)} mm / ${decLoc(beta)}°)`;
  ALIGN_PRESETS.project.name = MFR.label;
  ALIGN_PRESETS.project.short = MFR.name;
}

// A linear-tracking arm (Technics SL-DL1 …): the pivot (carriage) moves along a rail that is parallel to the x axis at a distance d from the spindle axis (towards the back),
// and the arm always stays perpendicular to the rail. The stylus thus follows the line y = d − L (through the spindle exactly at overhang 0). d = the distance of the rail from the spindle, overhang = L − d,
// β = the cartridge rotation relative to the arm axis. It applies to the currently loaded model (set by main.js when the models are loaded), like MFR.
export const LIN = { on: false };
export function setLinear(on) { LIN.on = !!on; if (LIN.on) REF.id = 'project'; }

export function presetGeometry(L, id) {
  if (id === 'project' || LIN.on) return { d: MFR.d, beta: MFR.beta, overhang: L - MFR.d };
  const p = ALIGN_PRESETS[id] || ALIGN_PRESETS.baerwald;
  return nullsToGeometry(L, p.nulls[0], p.nulls[1]);
}

// The zenith reference curve (the TAE(r) graph, the deviations from the ideal in the drawing): the manufacturer's geometry or one of the standard
// geometries. 'all' = all the curves are drawn at once in the TAE(r) graph; elsewhere the manufacturer's geometry is used then.
export const REF = { id: 'project' };
export function setReference(id) { REF.id = !LIN.on && (id === 'all' || ALIGN_PRESETS[id]) ? id : 'project'; }
const refId = () => (REF.id === 'all' ? 'project' : REF.id);
export function refGeometry(L) { return presetGeometry(L, refId()); }
export function refName() { return ALIGN_PRESETS[refId()].short; }

export function taeDeg(r, L, d, betaDeg) {
  if (LIN.on) {                                              // a linear arm: δ = asin(overhang / r) − β
    const q = (L - d) / r;
    return Math.abs(q) > 1 ? NaN : Math.asin(q) / DEG - betaDeg;
  }
  const s = r / (2 * L) + (L * L - d * d) / (2 * L * r);
  if (Math.abs(s) > 1) return NaN;
  return Math.asin(s) / DEG - betaDeg;
}

export function nullRadii(L, d, betaDeg) {
  if (LIN.on) return null;                                   // a linear arm has no null points (with a correct setting the error is ≈ 0 everywhere)
  const p = 2 * L * Math.sin(betaDeg * DEG);
  const q = L * L - d * d;
  const disc = p * p - 4 * q;
  if (q <= 0 || disc < 0) return null;
  const s = Math.sqrt(disc);
  return [0.5 * (p - s), 0.5 * (p + s)];
}

// Shifting the cartridge in the headshell by shift mm along its longitudinal axis (+ = the stylus forward) → the new L and β.
export function shiftCartridge(L, d, betaDeg, shift) {
  const b = betaDeg * DEG;
  const ax = -Math.cos(b), ay = -Math.sin(b);
  const sx = L - shift * ax, sy = -shift * ay;
  const L2 = Math.hypot(sx, sy);
  const ux = -sx / L2, uy = -sy / L2;
  const cosb = ax * ux + ay * uy;
  const sinb = Math.abs(ax * uy - ay * ux);
  let beta2 = Math.atan2(sinb, cosb) / DEG;
  const c = ax * uy - ay * ux, c0 = ax * 0 - ay * -1;
  if (c * c0 < 0) beta2 = -beta2;
  return { L: L2, d, beta: beta2 };
}

// Overhang = the effective length − the spindle-pivot distance (after the cartridge shift in the headshell).
export function overhangOf(p) {
  const g = effectiveGeometry(p);
  return g.L - g.d;
}

// The cartridge shift [mm] (+ = the stylus forward) at which the overhang equals the given value. d and the angle β stay.
// Z L2² = (L + s·cosβ)² + (s·sinβ)² ⇒ s = −L·cosβ + √(L2² − L²·sin²β), where L2 = d + overhang.
export function shiftForOverhang(L, d, betaDeg, overhang) {
  if (LIN.on) return d + overhang - L;                       // the stylus moves along the arm axis (T4P/P-mount has no turned headshell)
  const b = betaDeg * DEG, L2 = d + overhang;
  const disc = L2 * L2 - L * L * Math.sin(b) * Math.sin(b);
  return L2 > 0 && disc >= 0 ? -L * Math.cos(b) + Math.sqrt(disc) : NaN;
}

// ---------------------------------------------------------------- resonance, contact, groove
export function resonanceHz(massG, complianceUmPerMN) {
  if (!(massG > 0) || !(complianceUmPerMN > 0)) return NaN;
  return 1 / (2 * Math.PI * Math.sqrt((massG / 1000) * (complianceUmPerMN / 1000)));
}

// The elliptical Hertz contact (Hamrock-Brewe): N [mN], the curvature radii Rx (along the groove, small) and Ry (along the wall, large) in µm.
// It returns the semi-axes a (along the wall), b (along the groove) in µm and the maximum pressure in MPa.
export function hertz(N_mN, RxUm, RyUm) {
  if (!(N_mN > 0)) return { a: 0, b: 0, p: 0 };
  const rx = Math.min(RxUm, RyUm), ry = Math.max(RxUm, RyUm);
  const ratio = ry / rx;
  const k = 1.0339 * Math.pow(ratio, 0.636);
  const E = 1.0003 + 0.5968 / ratio;
  const R = 1 / (1 / rx + 1 / ry) * 1e-6;
  const Ep = 2 * E_STAR_PA;
  const N = N_mN * 1e-3;
  const a = Math.cbrt((6 * k * k * E * N * R) / (Math.PI * Ep));
  const b = Math.cbrt((6 * E * N * R) / (Math.PI * k * Ep));
  return { a: a * 1e6, b: b * 1e6, p: (3 * N) / (2 * Math.PI * a * b) / 1e6 };
}

export const grooveSpeed = (r, rpm) => (2 * Math.PI * r * rpm) / 60;   // mm/s

// The stylus profile in a section perpendicular to the groove (µm; the origin = the groove bottom with an ideal seating, y towards the edge, z up).
// Line contact (MicroLine/MicroRidge): two arc surfaces with a large radius R along the wall, touching the walls at the depth CONTACT_S.
export function stylusFrontProfile(stylus = {}) {
  const R = stylus.r_side_um ?? 75;
  const s = stylus.contact_s_um ?? CONTACT_S;
  const c = s / Math.SQRT2;                                  // the coordinates of the contact point on the right wall (y = z = c)
  const type = stylus.type || 'microline';
  const pts = [];
  if (type === 'spherical' || type === 'elliptical') {
    const Rs = stylus.r_front_um ?? 18;                      // the radius in the front section
    const cz = Rs * Math.SQRT2;
    for (let i = -90; i <= 90; i += 2) pts.push([Rs * Math.sin(i * DEG), cz - Rs * Math.cos(i * DEG)]);
  } else {
    // the center of the right-side arc: from the contact point by R along the normal into the groove (−1, +1)/√2
    const cy = c - R / Math.SQRT2, cz = c + R / Math.SQRT2;
    const arcZ = (y) => cz - Math.sqrt(Math.max(R * R - (y - cy) ** 2, 0));
    // the two surfaces meet at the bottom at an angle - the stylus is rounded with the radius tipR tangent to both
    const tipR = stylus.r_tip_um ?? 6;
    const a0 = Math.asin(Math.min(1, -cy / R));
    const yt = tipR * Math.sin(a0);
    const zc = arcZ(yt) + tipR * Math.cos(a0);
    const half = [];
    for (let i = 0; i <= 12; i++) { const y = (yt * i) / 12; half.push([y, zc - Math.sqrt(tipR * tipR - y * y)]); }
    const aEnd = 59 * DEG;
    const aT = Math.asin((yt - cy) / R);
    for (let i = 1; i <= 40; i++) {
      const a = aT + ((aEnd - aT) * i) / 40;
      half.push([cy + R * Math.sin(a), cz - R * Math.cos(a)]);
    }
    for (let i = half.length - 1; i > 0; i--) pts.push([-half[i][0], half[i][1]]);
    for (const q of half) pts.push(q);
  }
  // the diamond shank above the profile; a wider shank (e.g. nude 0.2 mm) widens behind the stylus to half the width shank_w_um / 2
  const last = pts[pts.length - 1], first = pts[0];
  const hw = (stylus.shank_w_um ?? 84) / 2, hw0 = Math.min(42, hw);
  pts.push([hw0, Math.max(last[1] + 30, 75)], [hw, 190], [-hw, 190], [-hw0, Math.max(first[1] + 30, 75)]);
  return pts;
}

// The seating of the profile (after the rotation by the azimuth θ, + = the top towards the edge) between the walls shifted by cl (along the normal of the left wall) and cr.
export function seatProfile(profile, thetaDeg, cl = 0, cr = 0) {
  const t = thetaDeg * DEG, ct = Math.cos(t), st = Math.sin(t);
  const rot = profile.map(([y, z]) => [y * ct + z * st, -y * st + z * ct]);
  const s2 = Math.SQRT1_2;
  let a = Infinity, b = Infinity, ia = 0, ib = 0;
  rot.forEach(([y, z], i) => {
    const l = s2 * y + s2 * z, r = -s2 * y + s2 * z;
    if (l < a) { a = l; ia = i; }
    if (r < b) { b = r; ib = i; }
  });
  const nl = cl - a, nr = cr - b;
  const ty = (nl - nr) * s2, tz = (nl + nr) * s2;
  const pts = rot.map(([y, z]) => [y + ty, z + tz]);
  return { pts, ty, tz, contactL: pts[ia], contactR: pts[ib] };
}

// ---------------------------------------------------------------- parameters
export function defaultParams() {
  const g = presetGeometry(304.8, 'project');
  return {
    // the arm
    L: 304.8, d: g.d, beta: g.beta, betaHeadshell: 18, shift: 0,
    pivotHeight: 24, pillar: 0, hsAzimuth: 0, tubeRoll: 0, effMass: 19.5, kappa: 1, pivotAz: PIVOT_AZIMUTH_DEG,
    collarToTip: 50, collarZ: 9.8, shimT: 0, shimAngle: 0, shimAz: 0,
    // tracking force and anti-skate
    vtf: 2.03, asOn: 1, asPos: 3, asLevel: 1.0, mu: 0.3, asMode: 'weight', asEq: [11.0, 15.5, 21.5], asMin: 1, asMax: 3,
    // the cartridge
    cartMass: 10.8, hardwareMass: 0, compliance: 10, vtfRec: 2.0, trackability: 70,
    vtaDesign: 20, sraDesign: 92, stylusAzErr: 0, stylusSraErr: 0, stylusYawErr: 0,
    cantileverLen: 6, rScan: 2.5, rSide: 75, stylusType: 'microline', shankW: 0, shankD: 0, shankLen: 0, mountTipX: 7.9, mountTipZ: 15.8,
    // errors
    tiltLR: 0, tiltFB: 0, platterTiltLR: 0, platterTiltFB: 0, wobble: 0, ecc: 0, warp: 0, warpCount: 1,
    // the drive
    rpm: 33.333, speedErr: 0, wow: 0, flutter: 0,
    // playback and the stylus drop
    pitchUm: 100, cueSpeed: 3, cueHeight: 6, ndZeta: 0.1, ndF0v: 0, ndOffsetUm: 30, ndWall: 1,
    // the position on the record
    r: 96,
  };
}

export const totalMass = (p) => p.effMass + p.cartMass + p.hardwareMass;

export function tableMatrix(p) { return mm(Rx(p.tiltFB * DEG), Ry(-p.tiltLR * DEG)); }

export function recordNormal(p, phi = 0) {
  let n = mv(mm(Rx(p.platterTiltFB * DEG), Ry(-p.platterTiltLR * DEG)), [0, 0, 1]);
  if (p.wobble) {
    const w = p.wobble * DEG;
    n = unit(add(n, [Math.sin(w) * Math.cos(phi), Math.sin(w) * Math.sin(phi), 0]));
  }
  return n;
}

// The record surface height at the place (x, y) at the rotation φ relative to the horizontal chassis plane through the spindle [mm].
export function surfaceHeight(p, x, y, phi = 0) {
  const n = recordNormal(p, phi);
  const h = p.warp ? p.warp * Math.sin(p.warpCount * phi) : 0;
  return (h - n[0] * (x - p.ecc * Math.cos(phi)) - n[1] * (y - p.ecc * Math.sin(phi))) / n[2];
}

// The slope of the warp surface under the stylus in the groove travel direction [mm/mm]; positive = the surface rises ahead of the stylus.
export function warpSlope(p, r, phi = 0) { return p.warp ? (p.warp * p.warpCount * Math.cos(p.warpCount * phi)) / r : 0; }

export function pivotPosition(p, tipX) {
  if (p.linear) return [tipX ?? p.r, p.d, p.pivotHeight + p.pillar];     // the carriage under the stylus (the exact position is in the solution solve().arm.P)
  const a = (p.pivotAz ?? PIVOT_AZIMUTH_DEG) * DEG;
  return [p.d * Math.cos(a), p.d * Math.sin(a), p.pivotHeight + p.pillar];
}

// The stylus position and the cartridge orientation in the arm frame (the origin at the bearing, x along the bearing-stylus line at the nominal setting).
export function armLocal(p, defl = { lat: 0, vert: 0 }) {
  const hs = Rz(-p.betaHeadshell * DEG);
  // a corrective shim (thickness shimT [mm], angle shimAngle [°]) lowers the stylus by shimT below the headshell; the connector face (Cc) stays in place
  const sh = p.shimT || 0;
  const s0 = [p.L, 0, -(p.pivotHeight + sh)];
  const tipH = [p.collarToTip, 0, -(p.collarZ + sh)];
  const Cc = sub(s0, mv(hs, tipH));                                   // the center of the connector face (the azimuth screw axis)
  const twist = Rz(-(p.beta - p.betaHeadshell) * DEG);                // the cartridge rotation in the headshell (+ = clockwise)
  const dLocal = mv(twist, [0, defl.lat, defl.vert]);                 // the cantilever deflection in mm
  const tipLocal = add(add(tipH, [p.shift, 0, 0]), dLocal);
  const hsAz = Rx(-p.hsAzimuth * DEG);
  const T = Rx(-p.tubeRoll * DEG);                                    // the tube rotation (the axis = the bearing-stylus line)
  const tip = mv(T, add(Cc, mv(mm(hs, hsAz), tipLocal)));
  const cart = mm(T, hs, hsAz, twist, Ry((p.shimAngle || 0) * DEG), Rx(-(p.shimAz || 0) * DEG));   // the cartridge body orientation (the shim tilts it around the stylus: fore-aft + = SRA and VTA grow, sideways + = azimuth grows)
  return { tip, cart, Cc: mv(T, Cc), headshell: mm(T, hs, hsAz), tube: T };
}

// The stylus orientation relative to the cartridge body (the cantilever deflection + the manufacturing deviations).
export function stylusLocal(p, defl) {
  const len = p.cantileverLen;
  const pitch = -Math.atan2(defl.vert, len);               // the stylus up relative to the body → the nose up → SRA falls
  const yaw = Math.atan2(defl.lat, len);                   // the stylus towards the edge → a counter-clockwise rotation
  return mm(Rz(yaw), Ry(pitch), Rz(p.stylusYawErr * DEG), Ry((p.sraDesign - 90 + p.stylusSraErr) * DEG), Rx(-p.stylusAzErr * DEG));
}

// The direction from the cantilever pivot to the stylus in the cartridge frame (before the deflection).
export function cantileverDir(p, defl) {
  const v = p.vtaDesign * DEG;
  const base = [Math.cos(v) * p.cantileverLen, 0, -Math.sin(v) * p.cantileverLen];
  return add(base, [0, defl.lat, defl.vert]);
}

// The arm position solution: the rotation (yaw) and the tilt (pitch) so that the stylus lies on the record surface at the radius r.
function solveArm(p, r, local, n, O, surfH, gP) {
  const L = p.L;
  const lin = !!p.linear;
  const Pfix = pivotPosition(p);
  // the unknown x1: a pivoted arm = the rotation (yaw) around the pivot; a linear arm = the carriage position on the rail (the arm always points to −y)
  const geom = (x1) => (lin ? { P: [x1, p.d, Pfix[2]], g: -Math.PI / 2 } : { P: Pfix, g: x1 });
  const cosA = Math.max(-1, Math.min(1, (L * L + p.d * p.d - r * r) / (2 * L * p.d)));
  let x1 = lin ? r : (p.pivotAz ?? PIVOT_AZIMUTH_DEG) * DEG + Math.PI + Math.acos(cosA);
  let pitch = Math.atan2(p.pillar, L);
  const frame = (g, q) => {
    const u = mv(Rz(-g), gP);
    const roll = p.kappa * Math.atan2(u[1], -u[2]);
    return { A: mm(Rz(g), Ry(q), Rx(roll)), roll };
  };
  const residual = (x, q) => {
    const { P, g } = geom(x);
    const { A } = frame(g, q);
    const tip = add(P, mv(A, local.tip));
    const rel = sub(tip, O);
    const h = dot(rel, n);
    const inPlane = sub(rel, scale(n, h));
    return [h - surfH, norm(inPlane) - r];
  };
  for (let it = 0; it < 30; it++) {
    const f = residual(x1, pitch);
    if (Math.abs(f[0]) < 1e-10 && Math.abs(f[1]) < 1e-9) break;
    const e = 1e-6;
    const fg = residual(x1 + e, pitch), fq = residual(x1, pitch + e);
    const a = (fg[0] - f[0]) / e, b = (fq[0] - f[0]) / e, c = (fg[1] - f[1]) / e, d = (fq[1] - f[1]) / e;
    const det = a * d - b * c;
    if (!det) break;
    x1 -= (d * f[0] - b * f[1]) / det;
    pitch -= (-c * f[0] + a * f[1]) / det;
  }
  const { P, g: gamma } = geom(x1);
  const { A, roll } = frame(gamma, pitch);
  return { P, A, gamma, pitch, roll, tip: add(P, mv(A, local.tip)) };
}

// Anti-skate: the moment of the weight (constant) expressed as a force at the stylus that it balances in the middle of the record.
// asMode: 'weight' = a roller on a rod (positions 1-3), 'dial' = a rotary dial, 'auto' = automatic (the force follows the set tracking force).
// asEq = the tracking force [mN] that positions 1, 2, 3 correspond to (not used for auto).
export const AS_GROOVE_VTF_MN = { 1: 11.0, 2: 15.5, 3: 21.5 };
// The roller position on the rod in the “grooves”: 1 = near the hub (the smallest), 3 = the end of the rod (the largest).
// Between the grooves the value is interpolated linearly; at = the values for the grooves 1, 2, 3.
export function asByGroove(pos, at) {
  const x = Math.max(1, Math.min(3, pos));
  const i = x < 2 ? 0 : 1;
  return at[i] + (at[i + 1] - at[i]) * (x - 1 - i);
}
export function antiSkateForce_mN(p) {
  if (!p.asOn || p.linear) return 0;                         // a linear arm is perpendicular to the groove - there is no skating
  const rMid = 100;
  const s = rMid / (2 * p.L) + (p.L * p.L - p.d * p.d) / (2 * p.L * rMid);
  const tanPhi = Math.tan(Math.asin(Math.min(0.99, s)));
  const vtfEq = p.asMode === 'auto' ? p.vtf * GRAV : p.asMode === 'dial' ? p.asPos * GRAV : asByGroove(p.asPos, p.asEq || Object.values(AS_GROOVE_VTF_MN));
  return 0.30 * Math.SQRT2 * vtfEq * tanPhi * p.asLevel;
}

export function solve(p, opt = {}) {
  const r = opt.r ?? p.r;
  const phi = opt.phi ?? 0;                                      // the platter revolution phase (eccentricity, warp)
  const n = recordNormal(p, phi);
  const O = [p.ecc * Math.cos(phi), p.ecc * Math.sin(phi), 0];
  const surfH = p.warp ? p.warp * Math.sin(p.warpCount * phi) : 0;
  const Rt = tableMatrix(p);
  const gP = mv(tr(Rt), [0, 0, -1]);
  const vtfSet = p.vtf * GRAV;                                   // mN
  const vtfN = vtfSet * Math.max(0, -dot(gP, n));
  const asF = antiSkateForce_mN(p);
  let H = 0;
  let defl = { lat: 0, vert: 0 };
  let arm, local, tHat, rHat, forces;
  for (let it = 0; it < 4; it++) {
    defl = { lat: (H * p.compliance) / 1000, vert: ((vtfN - p.vtfRec * GRAV) * p.compliance) / 1000 };
    local = armLocal(p, defl);
    arm = solveArm(p, r, local, n, O, surfH, gP);
    const rel = sub(arm.tip, O);
    rHat = unit(sub(rel, scale(n, dot(rel, n))));                 // outwards from the record center
    tHat = unit(cross(rHat, n));                                  // the groove travel direction
    // the moments about the vertical arm axis (the chassis axis)
    const lever = sub(arm.tip, arm.P);
    const Mz = (F) => cross(lever, F)[2];
    const Ffric = p.mu * Math.SQRT2 * vtfN;
    const Mfric = Mz(scale(tHat, Ffric));
    const Mgrav = Mz(scale(gP, vtfSet));
    const rMid = 100;
    const sMid = rMid / (2 * p.L) + (p.L * p.L - p.d * p.d) / (2 * p.L * rMid);
    const leverMid = p.L * Math.sqrt(Math.max(0, 1 - sMid * sMid));
    const Mas = -Math.sign(Mfric || 1) * asF * leverMid;
    const MperH = Mz(rHat);
    H = -(Mfric + Mgrav + Mas) / MperH;
    forces = {
      friction: Ffric, antiskate: asF, H,
      skate: -Mfric / MperH, tiltSide: -Mgrav / MperH, asEquiv: Mas / MperH,
    };
  }

  const cartW = mm(arm.A, local.cart);
  const styW = mm(cartW, stylusLocal(p, defl));
  const u = mv(styW, [0, 0, 1]), f = mv(styW, [1, 0, 0]);
  const cf = mv(cartW, [1, 0, 0]), cu = mv(cartW, [0, 0, 1]);
  const lean = (v, a, b) => Math.atan2(dot(v, a), dot(v, b)) / DEG;
  const azimuth = lean(u, rHat, n);
  const sra = 90 + lean(u, tHat, n);
  const fp = sub(f, scale(n, dot(f, n)));
  const tae = Math.atan2(dot(cross(tHat, fp), n), dot(tHat, fp)) / DEG;
  const cfp = sub(cf, scale(n, dot(cf, n)));
  const taeBody = Math.atan2(dot(cross(tHat, cfp), n), dot(tHat, cfp)) / DEG;
  const dc = unit(mv(cartW, cantileverDir(p, defl)));
  const vta = Math.atan2(-dot(dc, n), norm(sub(dc, scale(n, dot(dc, n))))) / DEG;
  const bodyAz = lean(cu, rHat, n);
  const bodyPitch = lean(cu, tHat, n);

  // the horizontal distances
  const toTip = sub(arm.tip, arm.P);
  const Leff = Math.hypot(toTip[0], toTip[1]);
  const dEff = p.linear ? p.d : Math.hypot(arm.P[0], arm.P[1]);

  // the forces on the walls
  const Ni = (vtfN + H) / Math.SQRT2, No = (vtfN - H) / Math.SQRT2;
  const hL = hertz(Math.max(0, Ni), p.rScan, p.rSide), hR = hertz(Math.max(0, No), p.rScan, p.rSide);

  // groove tracking: the effective stiffness from the stated ability at the recommended tracking force
  const ks = (p.vtfRec * GRAV) / p.trackability;                   // mN/µm (lateral)
  const trackL = Math.max(0, (vtfN + H) / ks), trackR = Math.max(0, (vtfN - H) / ks);

  // the stylus seating in the groove (static)
  const seat = seatProfile(stylusFrontProfile({ type: p.stylusType, r_side_um: p.rSide }), azimuth);
  const wContact = Math.abs(seat.contactR[0] - seat.contactL[0]);
  const V = grooveSpeed(r, p.rpm * (1 + p.speedErr / 100));        // mm/s
  const delayUs = (wContact * 1e-3 * Math.tan(tae * DEG)) / V * 1e6;
  const hd2 = (100 / V) * Math.tan(Math.abs(tae) * DEG) * 100;      // % at a peak velocity of 10 cm/s (100 mm/s)
  const x0 = Math.pow(10, -30 / 20);
  const xtalkDb = 20 * Math.log10(Math.hypot(x0, Math.tan(azimuth * DEG)));

  return {
    r, phi, n, O, tHat, rHat, gP,
    arm, local, defl, cartW, styW,
    azimuth, sra, tae, taeBody, vta, bodyAz, bodyPitch,
    pitchDeg: arm.pitch / DEG, rollDeg: arm.roll / DEG, yawDeg: arm.gamma / DEG,
    Leff, dEff, overhang: Leff - dEff,
    vtf_mN: vtfN, forces, Ni, No, hertzL: hL, hertzR: hR,
    trackL, trackR, ks,
    contactL: seat.contactL, contactR: seat.contactR, seat,
    V, delayUs, hd2, xtalkDb,
    f0: resonanceHz(totalMass(p), p.compliance),
  };
}

// The course of the quantities over the whole record (for the graphs δ(r), azimuth(r) …).
export function sweepRadius(p, radii) {
  return radii.map((r) => {
    const s = solve(p, { r });
    return { r, tae: s.tae, azimuth: s.azimuth, sra: s.sra, H: s.forces.H };
  });
}

// The effective geometry parameters (after the cartridge shift) for the formula δ(r).
export function effectiveGeometry(p) {
  if (p.linear) return { L: p.L + (p.shift || 0) * Math.cos((p.betaHeadshell || 0) * DEG), d: p.d, beta: p.beta, nulls: null };
  const g = p.shift ? shiftCartridge(p.L, p.d, p.beta, p.shift) : { L: p.L, d: p.d, beta: p.beta };
  return { L: g.L, d: g.d, beta: g.beta, nulls: nullRadii(g.L, g.d, g.beta) };
}
