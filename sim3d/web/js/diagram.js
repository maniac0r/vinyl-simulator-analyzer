// The “Diagram” view - a 2D layer over a black-and-white render: colored axes, live dimensions (distances and angles), the track ranges on the LP,
// the cut-outs (azimuth, VTA/SRA, the tracking error along the LP) and the lower left panel of the deviations of the current setup from the ideal.
import * as THREE from 'three';
import * as P from './physics.js';
import { layoutForSignal, bandAt, liveMetrics, fmtNum, trackingThdPct, bandsVisible } from './diagram_metrics.js';
import { taeColor, TAE_FULL, MAP as TAE_MAP } from './taeoverlay.js';
import { diagramTheme } from './theme.js';
import { t as tl } from './i18n.js';

const DEG = Math.PI / 180;
const DRY = new Proxy({}, { get: () => () => {}, set: () => true });   // “drawing a draft” - only finds out where the panels will be
const FONT = '11px -apple-system, "Segoe UI", Helvetica, Arial, sans-serif';
const FONT_B = '600 11.5px -apple-system, "Segoe UI", Helvetica, Arial, sans-serif';
// Two drawing palettes: light (paper) and dark (light ink on a dark background). COL and TH are overwritten when the theme changes (setDiagramDark).
const THEMES = {
  light: {
    col: { ink: '#101216', dim: '#555a64', arm: '#d4001a', pd: '#0057d9', cart: '#0a8f3c', tan: '#e07000', nul: '#a000a0', piv: '#7a28d8',
      ok: '#0a8f3c', warn: '#d98200', bad: '#d4001a', band: '#ffb000' },
    th: { halo: 'rgba(255,255,255,0.92)', panel: 'rgba(255,255,255,0.93)', shade: 'rgba(0,0,0,0.06)', shade2: 'rgba(0,0,0,0.05)', bandLine: 'rgba(0,0,0,0.55)',
      activeText: '#8a4b00', activeStroke: '#d98200', track: '#e4e6ea', axis: '#7fa6ee', L: '#2a62c8', P: '#c83a2a', azFill: 'rgba(212,0,26,0.18)', taeA: 0.6 },
  },
  dark: {
    col: { ink: '#dde1ea', dim: '#98a0b0', arm: '#ff6176', pd: '#5ea2ff', cart: '#43d77e', tan: '#ffa638', nul: '#e070e8', piv: '#a98aff',
      ok: '#43d77e', warn: '#ffb84d', bad: '#ff6b6b', band: '#ffb000' },
    th: { halo: 'rgba(19,21,26,0.9)', panel: 'rgba(24,27,34,0.93)', shade: 'rgba(255,255,255,0.07)', shade2: 'rgba(255,255,255,0.06)', bandLine: 'rgba(255,255,255,0.5)',
      activeText: '#ffcf8a', activeStroke: '#ffb84d', track: '#2c3140', axis: '#6a92e0', L: '#6aa5ff', P: '#ff8a78', azFill: 'rgba(255,107,107,0.24)', taeA: 0.55 },
  },
};
const COL = { ...THEMES.light.col };
const GRADE = { ok: COL.ok, warn: COL.warn, bad: COL.bad };
let TH = THEMES.light.th;
export function setDiagramDark(dark) {
  const t = THEMES[dark ? 'dark' : 'light'];
  Object.assign(COL, t.col);
  GRADE.ok = COL.ok; GRADE.warn = COL.warn; GRADE.bad = COL.bad;
  TH = t.th;
}
const rgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
const UN = (a) => { const l = Math.hypot(a[0], a[1]) || 1; return [a[0] / l, a[1] / l]; };
const ADD = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k];
const SUB = (a, b) => [a[0] - b[0], a[1] - b[1]];
const DOT = (a, b) => a[0] * b[0] + a[1] * b[1];
const f2 = (v, d = 2) => fmtNum(v, d, false);
const fs = (v, d = 2) => fmtNum(v, d, true);

export class DiagramOverlay {
  constructor() { this.items = new Map(); this.pvm = new THREE.Matrix4(); }

  entry(view) {
    let e = this.items.get(view.i);
    if (!e) {
      const cv = document.createElement('canvas');
      cv.className = 'diagram-ov';
      view.el.insertBefore(cv, view.el.firstChild);
      e = { cv, g: cv.getContext('2d') };
      this.items.set(view.i, e);
    }
    return e;
  }

  hide(view) { const e = this.items.get(view.i); if (e && !e.cv.hidden) e.cv.hidden = true; }

  // c: { scene (Scene3D), sig: { id, latPk } }
  draw(view, c) {
    const e = this.entry(view);
    const [, , W, H] = view.rect;
    const dpr = window.devicePixelRatio || 1;
    e.cv.hidden = false;
    setDiagramDark(diagramTheme.dark);
    if (e.cv.width !== Math.round(W * dpr) || e.cv.height !== Math.round(H * dpr)) {
      e.cv.width = Math.round(W * dpr); e.cv.height = Math.round(H * dpr);
      e.cv.style.width = W + 'px'; e.cv.style.height = H + 'px';
    }
    const g = e.g;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    const sc = c.scene;
    if (!sc.sol || !sc.real) return;
    new Frame(g, W, H, view, sc, c, this.pvm).run();
  }
}

class Frame {
  constructor(g, W, H, view, sc, c, pvm) {
    Object.assign(this, { g, W, H, view, sc, c });
    this.sol = sc.sol;
    this.p = sc.real.p; this.s = sc.real.s;
    this.z0 = this.sol.arm.tip[2];
    view.camera.updateMatrixWorld();
    pvm.multiplyMatrices(view.camera.projectionMatrix, view.camera.matrixWorldInverse).multiply(sc.table.matrix);
    this.e = pvm.elements;
    this.small = W < 560 || H < 360;
    // the tracks on the LP: always on, off only up to the highest zoom on the stylus in the groove (the camera close and the stylus in the frame)
    const dist = view.camera.position.distanceTo(view.controls.target);
    const tip = this.pt(sc.sol.arm.tip[0], sc.sol.arm.tip[1]);
    const tipIn = tip[2] && tip[0] >= 0 && tip[0] <= W && tip[1] >= 0 && tip[1] <= H;
    this.showBands = bandsVisible(view.bands, dist, tipIn);
  }

  // a point in the table coordinates → the screen
  pt(x, y, z = this.z0) {
    const e = this.e;
    const w = e[3] * x + e[7] * y + e[11] * z + e[15];
    const cx = e[0] * x + e[4] * y + e[8] * z + e[12], cy = e[1] * x + e[5] * y + e[9] * z + e[13];
    return [(cx / w * 0.5 + 0.5) * this.W, (-cy / w * 0.5 + 0.5) * this.H, w > 0];
  }

  px(v) { return this.pt(v[0], v[1]); }

  // ---------------------------------------------------------------- basic drawing
  line(a, b, color, w = 1, dash = null) {
    const g = this.g, A = this.px(a), B = this.px(b);
    if (!A[2] || !B[2]) return;
    g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0], B[1]);
    g.strokeStyle = color; g.lineWidth = w; g.setLineDash(dash || []); g.stroke(); g.setLineDash([]);
  }

  poly(points, color, w = 1, dash = null, close = false) {
    const g = this.g;
    g.beginPath();
    let started = false;
    for (const q of points) {
      const A = this.px(q);
      if (!A[2]) { started = false; continue; }
      if (started) g.lineTo(A[0], A[1]); else { g.moveTo(A[0], A[1]); started = true; }
    }
    if (close) g.closePath();
    g.strokeStyle = color; g.lineWidth = w; g.setLineDash(dash || []); g.stroke(); g.setLineDash([]);
  }

  circle(r, color, w = 1, dash = null, c = [0, 0]) {
    const pts = [];
    for (let a = 0; a <= 360; a += 3) pts.push([c[0] + r * Math.cos(a * DEG), c[1] + r * Math.sin(a * DEG)]);
    this.poly(pts, color, w, dash);
  }

  text(str, x, y, { color = COL.ink, align = 'left', font = FONT, halo = true, base = 'middle', clamp = true } = {}) {
    const g = this.g;
    g.font = font; g.textAlign = align; g.textBaseline = base;
    if (clamp && !this.dry) {                                 // a label must not leave the view
      const w = g.measureText(str).width, l = align === 'center' ? x - w / 2 : align === 'right' ? x - w : x;
      if (l + w > this.W - 4) x -= l + w - (this.W - 4);
      else if (l < 4) x += 4 - l;
    }
    if (halo) { g.lineWidth = 3.2; g.lineJoin = 'round'; g.strokeStyle = TH.halo; g.strokeText(str, x, y); }
    g.fillStyle = color; g.fillText(str, x, y);
  }

  // text parallel to the segment A→B (rotated so that it can be read)
  textAlong(str, A, B, off, opts = {}) {
    const g = this.g;
    let ang = Math.atan2(B[1] - A[1], B[0] - A[0]);
    if (ang > Math.PI / 2 || ang < -Math.PI / 2) ang += Math.PI;
    const mx = (A[0] + B[0]) / 2, my = (A[1] + B[1]) / 2;
    g.save(); g.translate(mx, my); g.rotate(ang);
    this.text(str, 0, -off, { align: 'center', clamp: false, ...opts });
    g.restore();
  }

  arrow(A, B, color, size = 7, w = 1.2) {
    const g = this.g, d = Math.atan2(B[1] - A[1], B[0] - A[0]);
    g.beginPath(); g.moveTo(B[0], B[1]);
    g.lineTo(B[0] - size * Math.cos(d - 0.32), B[1] - size * Math.sin(d - 0.32));
    g.lineTo(B[0] - size * Math.cos(d + 0.32), B[1] - size * Math.sin(d + 0.32));
    g.closePath(); g.fillStyle = color; g.fill();
    g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0] - size * 0.8 * Math.cos(d), B[1] - size * 0.8 * Math.sin(d));
    g.strokeStyle = color; g.lineWidth = w; g.stroke();
  }

  // a dimension: a, b in the plane of the record (table coordinates), the offset `off` perpendicular to the measured segment
  dim(a, b, off, label, color = COL.ink, { ext = true } = {}) {
    const a2 = ADD(a, off), b2 = ADD(b, off);
    const o = UN(off), over = ADD([0, 0], o, 3.5);
    if (ext) { this.line(a, ADD(a2, over), COL.dim, 0.7); this.line(b, ADD(b2, over), COL.dim, 0.7); }
    const A = this.px(a2), B = this.px(b2);
    if (!A[2] || !B[2]) return;
    const g = this.g;
    g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0], B[1]); g.strokeStyle = color; g.lineWidth = 1; g.stroke();
    if (Math.hypot(B[0] - A[0], B[1] - A[1]) > 16) { this.arrow(B, A, color, 6, 0); this.arrow(A, B, color, 6, 0); }
    this.textAlong(label, A, B, 8, { color, font: FONT_B });
  }

  // an angle arc around the point c from the direction u0 to u1 (unit vectors in the plane), the radius in mm
  arc(c, u0, u1, r, color, w = 1.2) {
    const a0 = Math.atan2(u0[1], u0[0]);
    let da = Math.atan2(u1[1], u1[0]) - a0;
    while (da > Math.PI) da -= 2 * Math.PI;
    while (da < -Math.PI) da += 2 * Math.PI;
    const pts = [];
    const n = Math.max(2, Math.ceil(Math.abs(da) / (3 * DEG)));
    for (let i = 0; i <= n; i++) { const a = a0 + (da * i) / n; pts.push([c[0] + r * Math.cos(a), c[1] + r * Math.sin(a)]); }
    this.poly(pts, color, w);
    const am = a0 + da / 2;
    return [c[0] + (r + 7) * Math.cos(am), c[1] + (r + 7) * Math.sin(am)];
  }

  centerMark(c, color, label, rpx = 6, below = false) {
    const A = this.px(c);
    if (!A[2]) return A;
    const g = this.g;
    g.beginPath(); g.arc(A[0], A[1], rpx, 0, 2 * Math.PI); g.moveTo(A[0] - rpx - 4, A[1]); g.lineTo(A[0] + rpx + 4, A[1]); g.moveTo(A[0], A[1] - rpx - 4); g.lineTo(A[0], A[1] + rpx + 4);
    g.strokeStyle = color; g.lineWidth = 1.4; g.stroke();
    if (label) this.text(label, A[0] + rpx + 6, A[1] + (below ? 12 : -10), { color });
    return A;
  }

  // ---------------------------------------------------------------- the whole drawing
  run() {
    const { g, W, H, p, s, sol } = this;
    const sig = this.c.sig || {};
    const lay = layoutForSignal(sig.id);
    this.lay = lay;
    const eg = P.effectiveGeometry(p);
    const C = [0, 0];
    const Pp = [sol.arm.P[0], sol.arm.P[1]];
    const T = [sol.arm.tip[0], sol.arm.tip[1]];
    const u = UN(SUB(T, Pp)), v = UN(SUB(C, Pp));
    const fwd = UN(P.mv(sol.cartW, [1, 0, 0]));
    const tHat = UN(sol.tHat), rHat = UN(sol.rHat);
    const away = UN(SUB(Pp, C));                              // from the spindle to the pivot
    const rayA = Math.atan2(-away[1], -away[0]);              // the track labels on the opposite side of the LP from the pivot
    const rayU = [Math.cos(rayA), Math.sin(rayA)];
    const tipTrack = bandAt(lay, sol.r ?? s.r);

    this.drawTae();
    if (this.showBands) this.drawBands(lay, tipTrack, rayA);
    this.taeLegend();

    // the groove boundaries, the null points, the stylus path
    this.circle(P.R_OUT, COL.ink, 0.8, [5, 4]);
    this.circle(P.R_IN, COL.ink, 0.8, [5, 4]);
    this.circle(Math.hypot(T[0], T[1]), COL.dim, 0.8, [1.5, 3]);
    if (eg.nulls) {
      eg.nulls.forEach((n, i) => {
        this.circle(n, COL.nul, 0.9, [7, 3]);
        const a = rayA + (i ? -1 : 1) * 24 * DEG;
        const q = this.px([n * Math.cos(a), n * Math.sin(a)]);
        if (q[2]) this.text(`N${i + 1} ${f2(n, 1)} mm`, q[0], q[1], { color: COL.nul, align: 'center' });
      });
    }
    for (const [r, t] of [[P.R_OUT, `R ${f2(P.R_OUT, 2)}`], [P.R_IN, `R ${f2(P.R_IN, 2)}`]]) {
      const a2 = rayA + 14 * DEG, q = this.px([r * Math.cos(a2), r * Math.sin(a2)]);
      if (q[2]) this.text(t, q[0], q[1] + (r > 100 ? -9 : 9), { color: COL.dim, align: 'center' });
    }

    // the axes (dash-dot, colored)
    const DD = [14, 3, 2, 3];
    this.line([-(P.R_OUT + 8), 0], [P.R_OUT + 8, 0], TH.axis, 0.7, DD);
    this.line([0, -(P.R_OUT + 8)], [0, P.R_OUT + 8], TH.axis, 0.7, DD);
    const A = ADD(Pp, v, Math.max(s.Leff, s.dEff) + 30);
    this.line(ADD(Pp, v, -14), A, COL.pd, 1.5, DD);                         // pivot - spindle
    this.line(ADD(Pp, u, -14), ADD(T, u, 22), COL.arm, 1.7, DD);            // the arm axis (pivot - stylus)
    this.line(ADD(T, fwd, -62), ADD(T, fwd, 16), COL.cart, 1.7, DD);        // the cartridge axis
    this.line(ADD(T, tHat, -62), ADD(T, tHat, 62), COL.tan, 1.4, DD);       // the tangent of the groove
    this.line(C, T, COL.ink, 0.8, [3, 3]);                                   // the radius r
    this.centerMark(C, COL.pd, tl('LP spindle (record axis)'), 5, true);
    const pa = this.centerMark(Pp, COL.piv, tl('pivot (tonearm rotation axis)'), 6);
    const ta = this.px(T);

    // the distance dimensions
    const side = (dirv, ref) => { const d = UN(dirv), n = [-d[1], d[0]]; return DOT(n, ref) > 0 ? n : [-n[0], -n[1]]; };
    const toT = SUB(T, Pp), toC = SUB(C, Pp);
    this.dim(Pp, C, ADD([0, 0], side(v, toT), -20), `d = ${f2(s.dEff)} mm`, COL.pd);
    this.dim(Pp, T, ADD([0, 0], side(u, toC), -20), tl('Lef = {0} mm', f2(s.Leff)), COL.arm);
    if (Math.abs(s.overhang) > 0.04) {
      const Ao = ADD(Pp, v, s.Leff);
      const pts = []; const a0 = Math.atan2(T[1] - Pp[1], T[0] - Pp[0]), a1 = Math.atan2(Ao[1] - Pp[1], Ao[0] - Pp[0]);
      let da = a1 - a0; while (da > Math.PI) da -= 2 * Math.PI; while (da < -Math.PI) da += 2 * Math.PI;
      for (let i = 0; i <= 24; i++) { const a = a0 + (da * i) / 24; pts.push([Pp[0] + s.Leff * Math.cos(a), Pp[1] + s.Leff * Math.sin(a)]); }
      this.poly(pts, COL.dim, 0.8, [3, 3]);
      this.dim(C, Ao, ADD([0, 0], side(v, toT), -20), tl('overhang {0} mm', fs(s.overhang)), COL.ink);
    }
    this.dim(C, T, ADD([0, 0], side(SUB(T, C), SUB(Pp, C)), -16), `r = ${f2(s.r)} mm`, COL.ink);

    // the angles at the stylus: the cartridge offset relative to the arm axis and the zenith (TAE) relative to the tangent
    const back = [-fwd[0], -fwd[1]], toP = UN(SUB(Pp, T));
    const offDeg = Math.acos(Math.max(-1, Math.min(1, DOT(back, toP)))) / DEG;
    const q1 = this.arc(T, back, toP, 40, COL.arm);
    const qa = this.px(q1);
    if (qa[2]) this.text('β', qa[0], qa[1], { color: COL.arm, align: 'center', font: FONT_B });
    const tg = DOT(fwd, tHat) >= 0 ? tHat : [-tHat[0], -tHat[1]];
    const q2 = this.arc(T, tg, fwd, 70, COL.tan, 1.6);
    const qb = this.px(q2);
    if (qb[2]) this.text('TAE', qb[0], qb[1], { color: COL.tan, align: 'center', font: FONT_B });

    // the forces at the stylus: skate (inwards), anti-skate (outwards), VTF (perpendicular to the record)
    const F = s.forces;
    const lenOf = (mN) => Math.max(10, Math.min(70, 9 * Math.abs(mN)));
    const sOff = ADD(T, tHat, 5), aOff = ADD(T, tHat, -5);
    const sTip = ADD(sOff, rHat, -lenOf(F.skate)), aTip = ADD(aOff, rHat, lenOf(F.asEquiv || F.antiskate));
    for (const [a, b, col] of [[sOff, sTip, COL.bad], [aOff, aTip, COL.pd]]) {
      const A1 = this.px(a), B1 = this.px(b);
      if (A1[2] && B1[2]) this.arrow(A1, B1, col, 8, 2);
    }
    if (ta[2]) {
      g.beginPath(); g.arc(ta[0], ta[1], 6, 0, 2 * Math.PI); g.moveTo(ta[0] - 2, ta[1]); g.arc(ta[0], ta[1], 1.8, 0, 2 * Math.PI);
      g.strokeStyle = COL.ink; g.lineWidth = 1.4; g.stroke(); g.fillStyle = COL.ink; g.fill();
    }

    // the panels: first as a draft (so that the block at the stylus does not cover the panels), then for real
    const rows = liveMetrics(s, p, sig);
    const real = this.g;
    this.g = DRY; this.dry = true; this.reserved = [];
    this.panels(rows, eg, lay, tipTrack);
    this.g = real; this.dry = false;
    this.kotaPrepare();                                       // the space for the labels of the cartridge-front dimensions (the block at the stylus avoids them)
    const vtfT = tl('VTF {0} g ({1} mN)', f2(s.vtf_mN / P.GRAV), f2(s.vtf_mN, 1)), hT = tl('residual H {0} mN', fs(Math.abs(F.H) < 0.005 ? 0 : F.H));
    const compact = this.W < 560 || this.H < 460;
    this.tipBlock(ta, T, rHat, compact ? [
      { t: vtfT, c: COL.ink, b: true },
      { t: tl('skate {0} · anti-skate {1} mN', f2(F.skate), f2(F.antiskate)), c: COL.pd },
      { t: tl('β {0}° · TAE {1}°', f2(offDeg), fs(s.tae)), c: COL.tan, b: true },
    ] : [
      { t: vtfT, c: COL.ink, b: true },
      { t: tl('skate {0} mN (inward, red)', f2(F.skate)), c: COL.bad },
      { t: tl('anti-skate {0} mN = {1} g (outward, blue)', f2(F.antiskate), f2(F.antiskate / P.GRAV)), c: COL.pd },
      { t: hT, c: COL.dim },
      { t: tl('offset β = {0}°', f2(offDeg)), c: COL.arm, b: true },
      { t: tl('zenith TAE = {0}°', fs(s.tae)), c: COL.tan, b: true },
    ]);
    this.panels(rows, eg, lay, tipTrack);
    this.drawKota();
    this.footer(lay, tipTrack);
  }

  // ---------------------------------------------------------------- the dimensions of the cartridge front relative to the headshell front (View → Cartridge front dimensions)
  // Three measuring points (the left corner, the center, the right corner of the cartridge front) and the headshell front as the guide line. The sign + = the cartridge protrudes in front of the headshell.
  // The values and the rotation of the cartridge are in the block at the cartridge front (readable at every zoom), only the letters L / C / R stand at the points.
  kotaPrepare() {
    this.kd = null;
    const kd = this.sc.kotaForDiagram?.();
    if (!kd) return;
    const items = kd.items.map((it) => ({ ...it, A: this.px(it.a), B: this.px(it.b) }));
    if (items.some((it) => !it.A[2] || !it.B[2])) return;
    const [L, S, R] = items;
    const f1 = this.px(ADD(S.b, UN(kd.fwd), 1));
    let fs_ = [f1[0] - S.B[0], f1[1] - S.B[1]];
    const fl = Math.hypot(fs_[0], fs_[1]) || 1;
    fs_ = [fs_[0] / fl, fs_[1] / fl];                         // the “forward” direction (towards the stylus) on the screen
    const val = (it) => (it.gap >= 0 || Math.abs(it.gap) < 0.005 ? '+' : '−') + Math.abs(it.gap).toFixed(2);
    const ang = (Math.abs(kd.angle) < 0.005 ? '' : kd.angle > 0 ? '+' : '−') + Math.abs(kd.angle).toFixed(2);
    const lines = [
      { t: tl('L {0} · C {1} · R {2} mm', val(L), val(S), val(R)), c: COL.cart, b: true },
      { t: tl('cartridge rotation {0}°', ang), c: COL.cart, b: true },
    ];
    const letter = (k) => (k === 'L' ? tl('L {0}', '') : k === 'S' ? tl('C {0}', '') : tl('R {0}', '')).trim();
    const rect = this.blockRect(S.B, fs_, lines);
    this.reserved.push(rect);                                 // the block at the stylus and the panels avoid it
    this.kd = { items, lines, rect, anchor: S.B, fs: fs_, kd, letter };
  }

  drawKota() {
    const K = this.kd;
    if (!K) return;
    const col = COL.cart, g = this.g, { items, kd } = K;
    const [L, , R] = items;
    this.line(kd.ref[0], kd.ref[1], col, 1.2, [6, 3]);                            // the headshell front
    this.poly(items.map((it) => it.b), col, 1.6);                                 // the cartridge front (between the measuring points)
    let lx = R.A[0] - L.A[0], ly = R.A[1] - L.A[1];                               // the lateral direction on the screen (for the stops)
    const ll = Math.hypot(lx, ly) || 1; lx /= ll; ly /= ll;
    for (const it of items) {
      const A = it.A, B = it.B;
      g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0], B[1]); g.strokeStyle = col; g.lineWidth = 2; g.stroke();
      g.beginPath();
      for (const P_ of [A, B]) { g.moveTo(P_[0] - lx * 4.5, P_[1] - ly * 4.5); g.lineTo(P_[0] + lx * 4.5, P_[1] + ly * 4.5); }
      g.lineWidth = 1.3; g.stroke();
      g.beginPath(); g.arc(B[0], B[1], 2.4, 0, 2 * Math.PI); g.fillStyle = col; g.fill();   // a measuring point on the cartridge front
      this.text(K.letter(it.k), B[0] + K.fs[0] * 13, B[1] + K.fs[1] * 13, { color: col, align: 'center', font: FONT_B, clamp: false });
    }
    this.drawBlock(K.rect, K.anchor, K.lines);
  }

  panels(rows, eg, lay, tipTrack) {
    this.legendAxes();
    this.deltaPanel(rows);
    if (!this.small && this.showBands) this.trackLegend(lay, tipTrack);
    if (!this.small && this.W >= 820 && this.H >= 330) this.insets(rows, eg);
  }

  // the block with the values at the stylus: finds a free place outside the panels, joins it to the stylus with a thin line
  tipBlock(ta, T, rHat, lines) {
    if (!ta[2] || ta[0] < -10 || ta[0] > this.W + 10 || ta[1] < -10 || ta[1] > this.H + 10) return;     // the stylus is outside the frame
    const out = this.px(ADD(T, rHat, 10));
    this.drawBlock(this.blockRect(ta, [out[0] - ta[0], out[1] - ta[1]], lines), ta, lines);
  }

  // finds a free place for a block of text at the point `ta` (the screen), preferably in the direction `dir`; it avoids the places already taken (this.reserved)
  blockRect(ta, dir, lines) {
    const g = this.g;
    g.font = FONT_B;
    const w = Math.max(...lines.map((l) => g.measureText(l.t).width)) + 12, h = lines.length * 14 + 8;
    const dl = Math.hypot(dir[0], dir[1]) || 1;
    const base = Math.atan2(dir[1] / dl, dir[0] / dl);
    const hit = (r) => this.reserved.some(([x, y, ww, hh]) => r[0] < x + ww + 6 && r[0] + r[2] > x - 6 && r[1] < y + hh + 6 && r[1] + r[3] > y - 6);
    let best = null;
    for (const D of [44, 70, 110, 160]) {
      for (const da of [0, 45, -45, 90, -90, 135, -135, 180]) {
        const a = base + da * DEG, dx = Math.cos(a), dy = Math.sin(a);
        const r = [ta[0] + dx * D - (dx < -0.3 ? w : dx > 0.3 ? 0 : w / 2), ta[1] + dy * D - (dy < -0.3 ? h : dy > 0.3 ? 0 : h / 2), w, h];
        if (r[0] < 4 || r[1] < 4 || r[0] + w > this.W - 4 || r[1] + h > this.H - 4 || hit(r)) continue;
        best = r; break;
      }
      if (best) break;
    }
    return best || [Math.max(4, Math.min(this.W - w - 4, ta[0] + 30)), Math.max(4, Math.min(this.H - h - 4, ta[1] + 30)), w, h];
  }

  drawBlock([x, y, w, h], ta, lines) {
    const g = this.g;
    g.fillStyle = TH.panel; g.fillRect(x, y, w, h);
    g.strokeStyle = COL.ink; g.lineWidth = 1; g.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
    const cx = Math.max(x, Math.min(x + w, ta[0])), cy = Math.max(y, Math.min(y + h, ta[1]));
    g.beginPath(); g.moveTo(ta[0], ta[1]); g.lineTo(cx, cy); g.strokeStyle = COL.ink; g.lineWidth = 0.8; g.stroke();
    lines.forEach((l, i) => this.text(l.t, x + 6, y + 11 + i * 14, { color: l.c, halo: false, font: l.b ? FONT_B : FONT }));
  }

  // ---------------------------------------------------------------- the track ranges on the LP
  // two circles (r0, r1) into the current path; the 'evenodd' fill gives a ring
  ringPath(r0, r1) {
    const g = this.g;
    for (const r of [r0, r1]) {
      let on = false;
      for (let a = 0; a <= 360; a += 3) {
        const q = this.pt(r * Math.cos(a * DEG), r * Math.sin(a * DEG));
        if (!q[2]) { on = false; continue; }
        if (on) g.lineTo(q[0], q[1]); else { g.moveTo(q[0], q[1]); on = true; }
      }
      g.closePath();
    }
  }

  // the “TAE on the LP” layer: 1 mm rings colored according to |TAE(r)| (the same map as in the 3D views: purple = 0, green = TAE_FULL and more)
  drawTae() {
    const sw = this.sc.taeSweep;
    if (!this.view.tae || !sw?.length) return;
    const g = this.g;
    for (let i = 0; i + 1 < sw.length; i++) {
      const c = taeColor((sw[i].tae + sw[i + 1].tae) / 2);
      if (!c) continue;
      g.beginPath(); this.ringPath(sw[i].r, sw[i + 1].r + 0.05);
      g.fillStyle = `rgba(${c[0]},${c[1]},${c[2]},${TH.taeA})`; g.fill('evenodd');
    }
  }

  // a small scale of the TAE layer at the bottom center: 0° … TAE_FULL
  taeLegend() {
    if (!this.view.tae || this.small || !this.sc.taeSweep) return;
    const g = this.g, w = 110, h = 8, x = this.W / 2 - w / 2, y = this.H - 34;
    const grad = g.createLinearGradient(x, 0, x + w, 0);
    for (const [k, c] of TAE_MAP) grad.addColorStop(k, `rgb(${c[0]},${c[1]},${c[2]})`);
    g.fillStyle = grad; g.fillRect(x, y, w, h);
    g.strokeStyle = COL.dim; g.lineWidth = 0.7; g.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
    this.text(tl('|TAE| on LP'), this.W / 2, y - 6, { color: COL.ink, align: 'center', font: FONT_B });
    this.text('0°', x - 4, y + h / 2, { color: COL.dim, align: 'right', halo: false });
    this.text(`${TAE_FULL}°+`, x + w + 4, y + h / 2, { color: COL.dim, halo: false });
  }

  drawBands(lay, tipTrack, rayA) {
    const g = this.g;
    const ringPath = (r0, r1) => this.ringPath(r0, r1);
    for (const b of lay.bands) {
      const active = lay.active.includes(b.n);
      g.beginPath(); ringPath(b.r0, b.r1);
      g.fillStyle = active ? 'rgba(255,176,0,0.38)' : b.n % 2 ? TH.shade : 'rgba(0,0,0,0)';
      g.fill('evenodd');
      g.strokeStyle = active ? TH.activeStroke : TH.bandLine; g.lineWidth = active ? 1.5 : 0.7; g.stroke();
      if (tipTrack && tipTrack.n === b.n) {
        g.beginPath(); ringPath(b.r0, b.r1); g.strokeStyle = COL.bad; g.lineWidth = 2; g.setLineDash([6, 3]); g.stroke(); g.setLineDash([]);
      }
    }
    // the track numbers (on a ray from the spindle, opposite to the pivot); with a larger zoom also the name
    const ux = Math.cos(rayA), uy = Math.sin(rayA);
    for (const b of lay.bands) {
      const q0 = this.px([b.r0 * ux, b.r0 * uy]), q1 = this.px([b.r1 * ux, b.r1 * uy]);
      if (!q0[2] || !q1[2]) continue;
      const wpx = Math.hypot(q0[0] - q1[0], q0[1] - q1[1]);
      if (wpx < 9) continue;
      const mid = [(q0[0] + q1[0]) / 2, (q0[1] + q1[1]) / 2];
      const active = lay.active.includes(b.n);
      if (wpx >= 60 && !this.small) this.textAlong(`${b.n} · ${b.name}`, q0, q1, 0, { color: active ? TH.activeText : COL.ink, font: active ? FONT_B : FONT });
      else this.text(String(b.n), mid[0], mid[1], { color: active ? TH.activeText : COL.ink, align: 'center', font: active ? FONT_B : FONT });
    }
  }

  legendAxes() {
    const items = [[tl('arm axis (pivot-stylus)'), COL.arm], [tl('pivot-spindle'), COL.pd], [tl('cartridge axis'), COL.cart], [tl('groove tangent'), COL.tan], [tl('null points'), COL.nul]];
    if (this.small || this.W < 700 || this.H < 400) return;
    const g = this.g, x = this.W - 8, y = 36;
    if (this.dry) this.reserved.push([x - 190, y, 190, items.length * 14 + 4]);
    items.forEach(([t, c], i) => {
      const yy = y + i * 14 + 7;
      this.text(t, x - 40, yy, { align: 'right' });
      g.beginPath(); g.moveTo(x - 34, yy); g.lineTo(x, yy); g.strokeStyle = c; g.lineWidth = 2; g.setLineDash([10, 3, 2, 3]); g.stroke(); g.setLineDash([]);
    });
  }

  panel(x, y, w, h) {
    if (this.dry) this.reserved.push([x, y, w, h]);
    const g = this.g;
    g.fillStyle = TH.panel; g.fillRect(x, y, w, h);
    g.strokeStyle = COL.ink; g.lineWidth = 1; g.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
  }

  trackLegend(lay, tipTrack) {
    const rowH = 13.5, x = 8, y = 38;
    const room = this.H - y - (this.rowsH || 170) - 18;
    const maxRows = Math.floor((room - 30) / rowH);
    let bands = lay.bands;
    let note = '';
    if (maxRows < 4) return;
    if (bands.length > maxRows) {
      bands = bands.filter((b) => lay.active.includes(b.n) || (tipTrack && tipTrack.n === b.n));
      note = tl('only the selected track and the track under the stylus are shown');
    }
    const w = 232, h = 34 + bands.length * rowH + (note ? 13 : 0);
    this.panel(x, y, w, h);
    this.text(lay.title, x + 6, y + 10, { font: FONT_B, halo: false });
    this.text(lay.radii ? tl('groove ranges [mm] (from photo, ±1.5)') : tl('approximate groove ranges [mm]'), x + 6, y + 23, { color: COL.dim, halo: false });
    bands.forEach((b, i) => {
      const yy = y + 36 + i * rowH + 3;
      const act = lay.active.includes(b.n), tip = tipTrack && tipTrack.n === b.n;
      if (act) { this.g.fillStyle = 'rgba(255,176,0,0.38)'; this.g.fillRect(x + 2, yy - 7, w - 4, rowH); }
      if (tip) { this.g.strokeStyle = COL.bad; this.g.lineWidth = 1.2; this.g.strokeRect(x + 2.5, yy - 6.5, w - 5, rowH - 1); }
      this.text(`${b.n}`, x + 14, yy, { align: 'right', halo: false });
      this.text(b.name, x + 20, yy, { halo: false });
      this.text(`${f2(b.r0, lay.radii ? 1 : 0)}-${f2(b.r1, lay.radii ? 1 : 0)}`, x + w - 6, yy, { align: 'right', halo: false, color: COL.dim });
    });
    if (note) this.text(note, x + 6, y + h - 7, { color: COL.dim, halo: false, font: '10px sans-serif' });
  }

  footer(lay, tipTrack) {
    const sig = this.c.sig || {};
    const t = tipTrack ? tl('stylus is in track {0} ({1}) · ', tipTrack.n, tipTrack.name) : tl('stylus is between tracks · ');
    const msg = `${t}${lay.radii ? tl('track radii are measured from a photo of the record (±1.5 mm)') : tl('track ranges are estimated from track lengths, not measured')}`;
    this.text(msg, this.W / 2, this.H - 9, { color: COL.dim, align: 'center', font: '10.5px sans-serif' });
    void sig; void lay;
  }

  // ---------------------------------------------------------------- the deviation panel (bottom left)
  deltaPanel(rows) {
    const g = this.g, narrow = this.W < 520;
    const maxRows = Math.max(3, Math.min(9, Math.floor((this.H * 0.3 - 30) / 15)));
    const show = rows.slice(0, Math.min(rows.length, maxRows));
    const w = narrow ? 266 : 356, rowH = 15, h = 30 + show.length * rowH + 4;
    this.rowsH = h;
    const x = 8, y = this.H - h - 22;
    this.panel(x, y, w, h);
    const c1 = x + 6, c2 = x + (narrow ? 170 : 180), c3 = x + (narrow ? 216 : 236), c4 = x + (narrow ? 260 : 290);
    this.text(tl('Current vs ideal (live)'), c1, y + 10, { font: FONT_B, halo: false });
    for (const [t, cx] of [[tl('now'), c2], [tl('ideal'), c3], ['Δ', c4]]) this.text(t, cx, y + 22, { align: 'right', color: COL.dim, halo: false });
    show.forEach((r, i) => {
      const yy = y + 36 + i * rowH;
      const d = r.unit === '%' ? 2 : 2;
      this.text(r.label, c1, yy, { halo: false });
      this.text(`${fmtNum(r.now, d, r.signed)} ${r.unit}`, c2, yy, { align: 'right', halo: false });
      this.text(fmtNum(r.ideal, d, r.signed), c3, yy, { align: 'right', halo: false, color: COL.dim });
      this.text(fs(r.delta, d), c4, yy, { align: 'right', halo: false, color: GRADE[r.grade], font: FONT_B });
      if (!narrow) {
        const bx = x + 298, bw = 52, warn = { ok: 1, warn: 2, bad: 3 };
        g.fillStyle = TH.track; g.fillRect(bx, yy - 4, bw, 8);
        const k = Math.min(1, Math.abs(r.delta) / ({ bal: 1.6, az: 1.2, xtLR: 10, xtRL: 10, xtD: 10, thd: 1, tae: 1.6, sra: 4, vtf: 0.3 }[r.id] || 1));
        g.fillStyle = GRADE[r.grade]; g.fillRect(bx + bw / 2 + (r.delta < 0 ? -k * bw / 2 : 0), yy - 4, k * bw / 2, 8);
        g.fillStyle = COL.ink; g.fillRect(bx + bw / 2 - 0.5, yy - 6, 1, 12);
        void warn;
      }
    });
  }

  // ---------------------------------------------------------------- the cut-outs (right)
  insets(rows, eg) {
    const w = 204, x = this.W - w - 8;
    const hs = [132, 132, 122];
    const order = ['vta', 'az', 'tae'];
    const bottom = this.H - 26, top = 36 + (this.W >= 700 && this.H >= 400 ? 84 : 0);
    let n = 3;
    while (n > 0 && hs.slice(0, n).reduce((a, b) => a + b, 0) + (n - 1) * 6 > bottom - top) n--;
    let y = bottom - (hs.slice(0, n).reduce((a, b) => a + b, 0) + (n - 1) * 6);
    for (let i = 0; i < n; i++) {
      const id = order[i];
      this.panel(x, y, w, hs[i]);
      if (id === 'vta') this.insetVta(x, y, w, hs[i]);
      else if (id === 'az') this.insetAzimuth(x, y, w, hs[i], rows);
      else this.insetTae(x, y, w, hs[i], eg);
      y += hs[i] + 6;
    }
  }

  insetAzimuth(x, y, w, h, rows) {
    const g = this.g, az = this.s.azimuth;
    this.text(tl('Azimuth - front view'), x + 6, y + 10, { font: FONT_B, halo: false });
    const cx = x + w / 2, y0 = y + h * 0.66, gd = 15;
    g.strokeStyle = COL.ink; g.lineWidth = 1.5;
    g.beginPath(); g.moveTo(x + 8, y0); g.lineTo(cx - gd, y0); g.lineTo(cx, y0 + gd); g.lineTo(cx + gd, y0); g.lineTo(x + w - 8, y0); g.stroke();
    g.lineWidth = 0.7;
    for (let k = x + 12; k < x + w - 10; k += 7) { if (Math.abs(k - cx) < gd + 4) continue; g.beginPath(); g.moveTo(k, y0); g.lineTo(k - 5, y0 + 6); g.stroke(); }
    const m = Math.min(20, Math.max(1, 7 / Math.max(Math.abs(az), 0.05)));
    const ang = az * m * DEG;
    const dir = [Math.sin(ang), -Math.cos(ang)];
    const tip = [cx, y0 + gd];
    // the ideal and the actual stylus axis
    this.g.setLineDash([4, 3]); g.strokeStyle = COL.cart; g.lineWidth = 1.2;
    g.beginPath(); g.moveTo(tip[0], tip[1]); g.lineTo(tip[0], tip[1] - 76); g.stroke(); g.setLineDash([]);
    g.strokeStyle = COL.bad; g.lineWidth = 2;
    g.beginPath(); g.moveTo(tip[0], tip[1]); g.lineTo(tip[0] + dir[0] * 76, tip[1] + dir[1] * 76); g.stroke();
    // the stylus cone
    const nrm = [dir[1], -dir[0]];
    g.beginPath(); g.moveTo(tip[0], tip[1]);
    g.lineTo(tip[0] + dir[0] * 26 + nrm[0] * 5, tip[1] + dir[1] * 26 + nrm[1] * 5); g.lineTo(tip[0] + dir[0] * 26 - nrm[0] * 5, tip[1] + dir[1] * 26 - nrm[1] * 5); g.closePath();
    g.fillStyle = TH.azFill; g.fill(); g.strokeStyle = COL.bad; g.lineWidth = 1; g.stroke();
    this.text('L', cx - gd - 6, y0 + 8, { color: TH.L, align: 'center', font: FONT_B, halo: false });
    this.text('R', cx + gd + 6, y0 + 8, { color: TH.P, align: 'center', font: FONT_B, halo: false });
    this.text(tl('inner'), cx - gd - 20, y0 + 20, { color: COL.dim, align: 'center', halo: false, font: '9.5px sans-serif' });
    this.text(tl('outer'), cx + gd + 22, y0 + 20, { color: COL.dim, align: 'center', halo: false, font: '9.5px sans-serif' });
    const bal = rows.find((r) => r.id === 'bal'), xd = rows.find((r) => r.id === 'xtD');
    this.text(tl('azimuth {0}°{1}', fs(az), m > 1.05 ? tl(' (drawn ×{0})', f2(m, 0)) : ''), x + 6, y + 23, { color: COL.bad, halo: false, font: FONT_B });
    this.text(tl('L−R balance {0} dB · Δ crosstalk {1} dB', fs(bal.now), fs(xd.now)), x + 6, y + h - 8, { color: COL.dim, halo: false, font: '10px sans-serif' });
  }

  insetVta(x, y, w, h) {
    const g = this.g, s = this.s;
    this.text(tl('VTA · SRA · VTF - side view'), x + 6, y + 10, { font: FONT_B, halo: false });
    const y0 = y + h - 38, tx = x + w * 0.42;
    g.strokeStyle = COL.ink; g.lineWidth = 1.5;
    g.beginPath(); g.moveTo(x + 8, y0); g.lineTo(x + w - 8, y0); g.stroke();
    g.lineWidth = 0.7;
    for (let k = x + 12; k < x + w - 10; k += 7) { g.beginPath(); g.moveTo(k, y0); g.lineTo(k - 5, y0 + 6); g.stroke(); }
    const L = 78;
    // the stylus axis: the SRA angle from the horizontal left half-line (towards the pivot); the cantilever: VTA
    const lean = (s.sra - 90) * DEG, vta = s.vta * DEG;
    const ax = [Math.sin(lean), -Math.cos(lean)], cl = [-Math.cos(vta), -Math.sin(vta)];
    g.setLineDash([4, 3]); g.strokeStyle = COL.dim; g.lineWidth = 1;
    g.beginPath(); g.moveTo(tx, y0); g.lineTo(tx, y0 - L); g.stroke(); g.setLineDash([]);
    g.strokeStyle = COL.cart; g.lineWidth = 2;
    g.beginPath(); g.moveTo(tx, y0); g.lineTo(tx + ax[0] * L * 0.85, y0 + ax[1] * L * 0.85); g.stroke();
    g.strokeStyle = COL.arm; g.lineWidth = 2;
    g.beginPath(); g.moveTo(tx, y0); g.lineTo(tx + cl[0] * L, y0 + cl[1] * L); g.stroke();
    const arc = (r, a0, a1, col) => { g.beginPath(); g.arc(tx, y0, r, a0, a1, a1 < a0); g.strokeStyle = col; g.lineWidth = 1; g.stroke(); };
    // the angles measured upwards from the left half-line (π on the screen)
    const aAx = Math.atan2(ax[1], ax[0]), aCl = Math.atan2(cl[1], cl[0]);
    arc(26, Math.PI, aCl + 2 * Math.PI, COL.arm);
    arc(40, Math.PI, aAx + 2 * Math.PI, COL.cart);
    this.text(tl('VTA {0}°', f2(s.vta, 1)), x + 8, y + 24, { color: COL.arm, halo: false, font: FONT_B });
    this.text(tl('SRA {0}°', f2(s.sra, 1)), x + 8, y + 37, { color: COL.cart, halo: false, font: FONT_B });
    // VTF
    this.arrow([tx + 34, y0 - 52], [tx + 34, y0 - 2], COL.ink, 8, 2);
    this.text(tl('VTF {0} g', f2(s.vtf_mN / P.GRAV)), tx + 40, y0 - 36, { halo: false, font: FONT_B });
    this.text(tl('← toward pivot'), x + 8, y0 + 17, { color: COL.dim, halo: false, font: '9.5px sans-serif' });
    this.text(tl('groove direction →'), x + w - 8, y0 + 17, { color: COL.dim, halo: false, font: '9.5px sans-serif', align: 'right' });
  }

  insetTae(x, y, w, h, eg) {
    const g = this.g, s = this.s, p = this.p;
    this.text(tl('Tracking error (zenith) along the LP'), x + 6, y + 10, { font: FONT_B, halo: false });
    const px0 = x + 30, px1 = x + w - 8, py0 = y + 22, py1 = y + h - 18;
    const rMin = 55, rMax = 150;
    const cur = [], ref = [], rg = P.refGeometry(p.L);
    let mx = 1;
    for (let r = rMin; r <= rMax; r += 1.5) {
      const a = P.taeDeg(r, eg.L, eg.d, eg.beta), b = P.taeDeg(r, p.L, rg.d, rg.beta);
      cur.push([r, a]); ref.push([r, b]);
      if (Number.isFinite(a)) mx = Math.max(mx, Math.abs(a));
      if (Number.isFinite(b)) mx = Math.max(mx, Math.abs(b));
    }
    mx = Math.min(8, Math.max(1, Math.ceil(mx * 2) / 2, Math.abs(s.tae) * 1.1));
    const X = (r) => px0 + ((r - rMin) / (rMax - rMin)) * (px1 - px0), Y = (v) => (py0 + py1) / 2 - (Math.max(-mx, Math.min(mx, v)) / mx) * ((py1 - py0) / 2);
    g.fillStyle = TH.shade2; g.fillRect(X(P.R_IN), py0, X(P.R_OUT) - X(P.R_IN), py1 - py0);
    g.strokeStyle = COL.dim; g.lineWidth = 0.7;
    g.beginPath(); g.moveTo(px0, Y(0)); g.lineTo(px1, Y(0)); g.moveTo(px0, py0); g.lineTo(px0, py1); g.stroke();
    this.text(`+${f2(mx, 1)}°`, px0 - 3, py0 + 3, { align: 'right', halo: false, color: COL.dim, font: '9.5px sans-serif' });
    this.text(`−${f2(mx, 1)}°`, px0 - 3, py1 - 3, { align: 'right', halo: false, color: COL.dim, font: '9.5px sans-serif' });
    this.text('0', px0 - 3, Y(0), { align: 'right', halo: false, color: COL.dim, font: '9.5px sans-serif' });
    const draw = (pts, col, wd, dash) => {
      g.beginPath(); let on = false;
      for (const [r, v] of pts) { if (!Number.isFinite(v)) { on = false; continue; } if (on) g.lineTo(X(r), Y(v)); else { g.moveTo(X(r), Y(v)); on = true; } }
      g.strokeStyle = col; g.lineWidth = wd; g.setLineDash(dash || []); g.stroke(); g.setLineDash([]);
    };
    draw(ref, COL.dim, 1, [4, 3]);
    draw(cur, COL.tan, 1.8);
    for (const nr of eg.nulls || []) { g.beginPath(); g.arc(X(nr), Y(0), 3, 0, 2 * Math.PI); g.strokeStyle = COL.nul; g.lineWidth = 1.2; g.stroke(); }
    const xr = X(Math.max(rMin, Math.min(rMax, s.r)));
    g.setLineDash([2, 2]); g.strokeStyle = COL.ink; g.lineWidth = 0.8;
    g.beginPath(); g.moveTo(xr, py0); g.lineTo(xr, py1); g.stroke(); g.setLineDash([]);
    g.beginPath(); g.arc(xr, Y(s.tae), 3.6, 0, 2 * Math.PI); g.fillStyle = COL.bad; g.fill();
    this.text(`r ${f2(s.r, 0)} mm: ${fs(s.tae)}°`, Math.min(xr + 6, px1 - 4), py0 + 6, { halo: false, font: FONT_B, align: xr > (px0 + px1) / 2 ? 'right' : 'left' });
    this.text(tl('setting'), x + 6, y + h - 7, { color: COL.tan, halo: false, font: '10px sans-serif' });
    this.text(P.refName(), x + 66, y + h - 7, { color: COL.dim, halo: false, font: '10px sans-serif' });
    this.text('r [mm] → 55 … 150', x + w - 6, y + h - 7, { color: COL.dim, halo: false, font: '10px sans-serif', align: 'right' });
  }
}

export { trackingThdPct };
