// Live force meters (the “G-meter”): the horizontal forces (a top view) and the vertical forces / the wall loads (a groove section).
import { t as tl } from './i18n.js';
const COL = { ring: '#3d4658', axis: '#586175', dim: '#98a0b0', text: '#e6e8ee', dot: '#ffe27a', trail: '255,226,122', skate: '#ff6d85', as: '#4dd0ff', L: '#5aa9ff', R: '#ff7a7a', bad: '#ef6a6a' };
const SIZE = 136;
const TRAIL = 80;
const niceScale = (v) => [1, 2, 3, 5, 8, 10, 15, 20, 30, 40, 60, 80, 120].find((s) => s >= v) || Math.ceil(v / 50) * 50;
const fmt = (v, d = 1) => v.toFixed(d).replace('-', '−');

export class ForceMeters {
  constructor(cvH, cvV, textH, textV) {
    this.cv = { h: cvH, v: cvV };
    this.text = { h: textH, v: textV };
    this.trail = { h: [], v: [] };
    this.scale = { h: 5, v: 25 };
    this.textAt = 0;
  }

  clear() { this.trail.h = []; this.trail.v = []; }

  prep(cv) {
    const dpr = window.devicePixelRatio || 1;
    if (cv.width !== Math.round(SIZE * dpr)) { cv.width = cv.height = Math.round(SIZE * dpr); cv.style.width = cv.style.height = SIZE + 'px'; }
    const g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, SIZE, SIZE);
    g.font = '9px -apple-system, "Segoe UI", sans-serif';
    g.textAlign = 'center'; g.textBaseline = 'middle';
    return g;
  }

  // s: { inst (playback.instantForces), vtf, skate, antiskate, tilt, mu, paused }
  push(s) {
    if (!s.paused) {
      const { inst } = s;
      const h = { x: -inst.H, y: inst.lost === 'LR' ? 0 : inst.friction - s.mu * Math.SQRT2 * s.vtf, lost: inst.lost };
      const v = { x: -inst.H, y: inst.Fv - s.vtf, lost: inst.lost };
      for (const [k, p] of [['h', h], ['v', v]]) { this.trail[k].push(p); if (this.trail[k].length > TRAIL) this.trail[k].shift(); }
    }
    this.last = s;
    this.draw('h', s); this.draw('v', s);
    const now = performance.now();
    if (now - this.textAt > 120) { this.textAt = now; this.writeText(s); }
  }

  draw(kind, s) {
    const g = this.prep(this.cv[kind]);
    const trail = this.trail[kind];
    const c = SIZE / 2, R = SIZE / 2 - 13;
    const peak = trail.reduce((a, p) => Math.max(a, Math.hypot(p.x, p.y)), 0);
    const want = kind === 'h' ? niceScale(Math.max(1.5, peak * 1.15)) : niceScale(Math.max(s.vtf * 1.02, peak * 1.1));
    if (want > this.scale[kind] || want < this.scale[kind] * 0.55 || kind === 'v') this.scale[kind] = want;
    const S = this.scale[kind], k = R / S;
    g.fillStyle = '#161a22'; g.beginPath(); g.arc(c, c, R, 0, 7); g.fill();

    if (kind === 'v') {                                           // outside the wedge the stylus loses one of the walls
      g.save();
      g.beginPath(); g.arc(c, c, R, 0, 7); g.clip();
      const y0 = c + s.vtf * k, far = 3 * R;
      g.fillStyle = 'rgba(239,106,106,.16)';
      for (const dir of [-1, 1]) {
        g.beginPath(); g.moveTo(c, y0); g.lineTo(c + dir * far, y0 - far); g.lineTo(c + dir * far, SIZE + far); g.lineTo(c, SIZE + far); g.closePath(); g.fill();
        g.strokeStyle = dir < 0 ? COL.R : COL.L; g.lineWidth = 1.2;
        g.beginPath(); g.moveTo(c, y0); g.lineTo(c + dir * far, y0 - far); g.stroke();
      }
      g.restore();
    }
    g.lineWidth = 1; g.strokeStyle = COL.ring;
    for (const f of [1 / 3, 2 / 3, 1]) { g.beginPath(); g.arc(c, c, R * f, 0, 7); g.stroke(); }
    g.strokeStyle = COL.axis;
    g.beginPath(); g.moveTo(c - R, c); g.lineTo(c + R, c); g.moveTo(c, c - R); g.lineTo(c, c + R); g.stroke();

    if (kind === 'h') {                                           // the arm components: skating towards the spindle, anti-skate towards the edge
      const bar = (val, y, color) => {
        const len = Math.max(-R, Math.min(R, val * k));
        g.strokeStyle = color; g.lineWidth = 3; g.beginPath(); g.moveTo(c, y); g.lineTo(c + len, y); g.stroke();
        g.fillStyle = color; g.beginPath(); g.moveTo(c + len + Math.sign(len) * 4, y); g.lineTo(c + len, y - 3.5); g.lineTo(c + len, y + 3.5); g.fill();
        g.lineWidth = 1;
      };
      bar(-s.skate, c - 14, COL.skate);
      bar(s.antiskate, c + 14, COL.as);
    }

    // the trail and the point
    const px = (p) => [c + Math.max(-R, Math.min(R, p.x * k)), c - Math.max(-R, Math.min(R, p.y * k))];
    for (let i = 1; i < trail.length; i++) {
      g.strokeStyle = `rgba(${COL.trail},${(0.55 * i) / trail.length})`;
      g.beginPath(); g.moveTo(...px(trail[i - 1])); g.lineTo(...px(trail[i])); g.stroke();
    }
    const p = trail[trail.length - 1];
    if (p) { g.fillStyle = p.lost ? COL.bad : COL.dot; g.beginPath(); g.arc(...px(p), 4.5, 0, 7); g.fill(); g.strokeStyle = '#000'; g.stroke(); }

    g.fillStyle = COL.dim;
    g.fillText(kind === 'h' ? tl('HORIZONTAL · from above') : tl('VERTICAL · groove cross-section'), c, 6);
    if (kind === 'h') { g.fillText(tl('friction ±'), c, SIZE - 6); }
    else g.fillText(tl('center = tracking force {0} mN', fmt(s.vtf)), c, SIZE - 6);
    g.save(); g.translate(5, c); g.rotate(-Math.PI / 2); g.fillText(kind === 'h' ? tl('← toward the spindle') : tl('← more L wall'), 0, 0); g.restore();
    g.save(); g.translate(SIZE - 5, c); g.rotate(-Math.PI / 2); g.fillText(kind === 'h' ? tl('toward the edge →') : tl('more R wall →'), 0, 0); g.restore();
    g.textAlign = 'right'; g.fillText(`${S} mN`, SIZE - 8, SIZE - 15); g.textAlign = 'center';
  }

  // There are always three rows under every meter so that the height of the boxes does not change when the text changes.
  writeText(s) {
    const { inst } = s;
    const lines = (...l) => l.map((t) => `<div>${t || '&nbsp;'}</div>`).join('');
    const pk = this.trail.h.reduce((a, p) => Math.max(a, Math.abs(p.x)), 0);
    const side = inst.lost === 'LR' ? tl('in the air') : Math.abs(inst.H) < 0.05 ? tl('balanced') : inst.H > 0 ? tl('← toward the spindle') : tl('toward the edge →');
    this.text.h.innerHTML = lines(
      `<span style="color:${COL.skate}">skating ${fmt(s.skate, 2)}</span> · <span style="color:${COL.as}">AS ${fmt(s.antiskate, 2)}</span>`,
      tl('resultant {0} mN', fmt(Math.abs(inst.H), 2)),
      tl('{0} · pk. {1}', side, fmt(pk, 1)));
    const lost = inst.lost === 'LR' ? tl('the stylus is in the air') : inst.lost ? tl('{0} wall without contact', inst.lost === 'L' ? tl('L') : tl('R')) : '';
    this.text.v.innerHTML = lines(
      tl('<span style="color:{0}">L {1}</span> · <span style="color:{2}">R {3}</span> mN', COL.L, fmt(inst.NL), COL.R, fmt(inst.NR)),
      tl('vertically {0} mN ({1} g)', fmt(inst.Fv), fmt(inst.Fv / 9.80665, 2)),
      lost ? `<span style="color:${COL.bad}">${lost}</span>` : tl('both walls in contact'));
  }
}
