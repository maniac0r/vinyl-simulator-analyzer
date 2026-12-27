// The pure geometry of the 3D groove and the diamond stylus (µm). Without the DOM and without three.js - tested in Node.
// The frame: x in the groove travel direction, y towards the record edge, z up; the origin = the bottom of the unmodulated groove under the stylus.
import * as P from './physics.js';
import { wallDisp } from './signals.js';

const S2 = Math.SQRT1_2;
export const TOP = P.GROOVE_TOP_HALF;

const interp = (tab, x) => {
  if (x <= tab[0][0]) return tab[0][1];
  for (let i = 1; i < tab.length; i++) if (x <= tab[i][0]) {
    const [x0, y0] = tab[i - 1], [x1, y1] = tab[i];
    return x1 === x0 ? y1 : y0 + ((y1 - y0) * (x - x0)) / (x1 - x0);
  }
  return tab[tab.length - 1][1];
};

// The front half profile (the width as a function of height) and the side half profile (the depth in the groove direction).
// params.shankW / shankD [µm] = the shank width perpendicular to the groove and the thickness along the groove (a nude diamond 0.2 × 0.1 mm), shankLen [µm] = the diamond height;
// without them the original 88 × 88 µm shank is drawn.
export function stylusShape(params) {
  const sw = params.shankW > 0 ? params.shankW : 0, sd = params.shankD > 0 ? params.shankD : 0, sl = params.shankLen > 0 ? params.shankLen : 0;
  const front = P.stylusFrontProfile({ type: params.stylusType, r_side_um: params.rSide, shank_w_um: sw || undefined });
  const right = front.filter(([y, z]) => y >= -1e-9 && z <= 190 + 1e-9).sort((a, b) => a[1] - b[1] || a[0] - b[0]);
  const zMin = right[0][1];
  const top = sl || 390;
  const hw = sw ? sw / 2 : 44, hd = sd ? sd / 2 : 44;
  const tail = (tab, z, v) => { if (z > tab[tab.length - 1][0] + 1e-9) tab.push([z, v]); };
  const wTab = [[zMin, 0], ...right.slice(1).map(([y, z]) => [z, y])];
  tail(wTab, 200, hw); tail(wTab, top, hw);
  const dTab = [[0, 0], [1, 2.5], [17, 9], [51, 21], [91, 34], [131, 42]].map(([z, d]) => [z + zMin, d]);
  if (sd) { tail(dTab, 200, hd); tail(dTab, top, hd); } else { tail(dTab, 195 + zMin, 42); tail(dTab, 390, 44); }
  return { front, zMin, halfW: (z) => interp(wTab, z), halfD: (z) => interp(dTab, z), rScan: params.rScan, top, rect: !!(sw || sd) };
}

// A horizontal section through the stylus at the height z: 32 points [x, y]; the ±y edges (the contact ones) are rounded with the radius rScan.
// For an edge with a rectangular shank (shape.rect) the section above the tip changes smoothly into a rectangle.
export function stylusRing(shape, z) {
  const w = shape.halfW(z), d = shape.halfD(z);
  const rho = Math.max(0.01, Math.min(shape.rScan, 0.45 * w, 0.45 * d));
  const R = Math.hypot(d, w - rho);
  const a = R > rho ? Math.atan2(w - rho, d) + Math.asin(rho / R) : 0;
  const q = [];                                                  // a quadrant from the edge (0, w) to (d, 0)
  for (let i = 0; i <= 5; i++) { const t = (a * i) / 5; q.push([rho * Math.sin(t), w - rho + rho * Math.cos(t)]); }
  const [x0, y0] = q[5];
  for (let i = 1; i <= 3; i++) q.push([x0 + ((d - x0) * i) / 3, y0 * (1 - i / 3)]);
  const s = shape.rect ? smooth((z - 80) / 120) : 0;
  if (s > 0) {                                                   // the rectangle: the corners at the 4th point of the quadrant, the side midpoints at the 0th and 8th
    const k = (i) => (i <= 4 ? [(d * i) / 4, w] : [d, (w * (8 - i)) / 4]);
    for (let i = 0; i <= 8; i++) { const [rx, ry] = k(i); q[i] = [q[i][0] + (rx - q[i][0]) * s, q[i][1] + (ry - q[i][1]) * s]; }
  }
  const ring = [...q];
  for (let i = 7; i >= 0; i--) ring.push([q[i][0], -q[i][1]]);
  for (let i = 1; i <= 8; i++) ring.push([-q[i][0], -q[i][1]]);
  for (let i = 7; i >= 1; i--) ring.push([-q[i][0], q[i][1]]);
  return ring;
}
const smooth = (t) => { const u = Math.min(1, Math.max(0, t)); return u * u * (3 - 2 * u); };

// The stylus height levels (denser near the tip); top = the diamond height above the groove bottom [µm].
export function stylusLevels(shape, top = shape.top ?? 390) {
  const out = [];
  for (let i = 1; i <= 24; i++) out.push(shape.zMin + 45 * (i / 24) ** 1.7);
  for (const z of [60, 75, 95, 120, 150, 190, 200, 260, 320]) if (z > out[out.length - 1] && z < top - 1e-9) out.push(z);
  if (top > out[out.length - 1]) out.push(top);
  return out;
}

// The stations along the groove: dense at the stylus, sparse further away.
export function stations() {
  const x = [];
  const push = (from, to, step) => { for (let v = from; v < to - 1e-6; v += step) x.push(v); };
  push(-3000, -800, 25); push(-800, -200, 5); push(-200, 200, 1.6); push(200, 800, 5); push(800, 3000, 25);
  x.push(3000);
  return Float64Array.from(x);
}

// A section through the groove at the station x at the time t: the wall displacements along the inward normal and three boundary points.
// cfg from groovemodel.makeConfig; r the radius on the record [mm] (the groove curvature).
export function grooveSection(cfg, t, x, r) {
  const d = wallDisp(cfg.comps, t - x / (cfg.V * 1000));
  const cL = d.L, cR = -d.R;
  const yc = -(x * x) / (2 * r * 1000);                          // a circle around the spindle curves inwards
  return {
    cL, cR, yc,
    eL: [cL / S2 - TOP + yc, TOP],
    b: [S2 * (cL - cR) + yc, S2 * (cL + cR)],
    eR: [TOP - cR / S2 + yc, TOP],
  };
}

// The spacing of the neighbouring grooves for display (larger with strong modulation so that the grooves do not overlap).
export const neighbourPitch = (latPk) => Math.max(92, Math.ceil((2 * (latPk + TOP) + 16) / 4) * 4);

// The position of the lowest point of the stylus in the groove frame after it settles between the displaced walls (µm).
export function tipPosition(shape, azimuthDeg, cl, cr) {
  const seat = P.seatProfile(shape.front, azimuthDeg, cl, cr);
  const a = (azimuthDeg * Math.PI) / 180;
  return { y: shape.zMin * Math.sin(a) + seat.ty, z: shape.zMin * Math.cos(a) + seat.tz, seat };
}
