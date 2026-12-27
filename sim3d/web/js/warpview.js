// The embedded “Record warp” window at the groove detail: a wireframe model of the record (the height magnified), the height and tracking force
// course during one revolution and the instantaneous values under the stylus.
import * as P from './physics.js';
import { warpForce } from './playback.js';
import { t as tl, decLoc } from './i18n.js';

const W = 224, H3 = 124, HC = 84;
const EL = 32 * P.DEG;                                     // the view elevation on the wireframe model
const RINGS = [58, 80, 102, 124, 146];
const fmt = (v, d = 1) => decLoc((Number(v.toFixed(d)) === 0 ? (0).toFixed(d) : v.toFixed(d)).replace('-', '−'));
const sfmt = (v, d = 1) => (Number(v.toFixed(d)) > 0 ? '+' : '') + fmt(v, d);

// the color by the height: blue below the mid-plane, amber above it
function shade(k) {
  const mix = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));
  const mid = [122, 130, 150];
  const c = k >= 0 ? mix(mid, [240, 178, 78], Math.min(1, k)) : mix(mid, [82, 140, 232], Math.min(1, -k));
  return `rgb(${c.join(',')})`;
}

export class WarpPanel {
  constructor(el) {
    this.el = el;
    el.innerHTML = `<div class="wphead"><b>Record warp</b><span></span><button title="Collapse / expand">▾</button></div>
      <div class="wpbody"><canvas class="wp3d"></canvas><canvas class="wpchart"></canvas><div class="wptext"></div></div>`;
    this.scaleNote = el.querySelector('.wphead span');
    this.cv3 = el.querySelector('.wp3d');
    this.cvc = el.querySelector('.wpchart');
    this.text = el.querySelector('.wptext');
    this.body = el.querySelector('.wpbody');
    el.querySelector('button').addEventListener('click', (e) => {
      this.body.hidden = !this.body.hidden;
      e.target.textContent = this.body.hidden ? '▸' : '▾';
    });
    this.at = 0;
  }

  prep(cv, h) {
    const dpr = window.devicePixelRatio || 1;
    if (cv.width !== Math.round(W * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(h * dpr); cv.style.width = W + 'px'; cv.style.height = h + 'px'; }
    const g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, h);
    g.font = '9px -apple-system, "Segoe UI", sans-serif';
    return g;
  }

  // rect: the cut-out of the view with the groove detail (null = do not show); p the real parameters; s the solution in the current phase;
  // phi the record rotation; dyn the output of playback.js; omega the angular velocity [rad/s]
  update({ rect, p, s, phi, dyn, omega }) {
    const show = !!rect && (p.warp > 0 || p.wobble > 0);
    this.el.hidden = !show;
    if (!show) return;
    const scale = Math.max(0.6, Math.min(1, rect[2] / 500, rect[3] / 400));
    this.el.style.transform = `scale(${scale})`;
    this.el.style.left = `${Math.round(rect[0] + rect[2] - 8 - (W + 10))}px`;
    this.el.style.top = `${rect[1] + 34}px`;
    const now = performance.now();
    if (this.body.hidden || now - this.at < 33) return;
    this.at = now;

    const still = { ...p, warp: 0, wobble: 0 };
    const [x, y] = s.arm.tip, r = s.r, th = Math.atan2(y, x);
    const heightAt = (a) => P.surfaceHeight(p, x, y, a) - P.surfaceHeight(still, x, y, a);
    const dF = warpForce(p, omega, heightAt);
    // the height at any place of the record (the world angle t, the radius rr) at this moment
    const field = (rr, t) => {
      const warp = p.warp * Math.min(1, Math.max(0, (rr - 44) / 14)) * Math.sin(p.warpCount * (phi + th - t));
      const wob = p.wobble ? P.surfaceHeight({ ...p, warp: 0 }, rr * Math.cos(t), rr * Math.sin(t), phi) - P.surfaceHeight(still, rr * Math.cos(t), rr * Math.sin(t), phi) : 0;
      return warp + wob;
    };

    const N = 96;
    const rev = Array.from({ length: N + 1 }, (_, i) => {
      const a = phi - ((i / N) * 2 - 1) * Math.PI;           // the past on the left, on the right what comes under the stylus
      return { h: heightAt(a), f: Math.max(0, s.vtf_mN + dF(a)), raw: s.vtf_mN + dF(a) };
    });
    const amp = Math.max(...rev.map((v) => Math.abs(v.h)), 0.02);
    this.drawWire(p, field, r, th, phi, x, y, Math.max(amp, p.warp, 0.25));
    this.drawChart(rev, amp, s.vtf_mN);
    this.writeText(p, s, phi, rev, heightAt(phi), s.vtf_mN + dF(phi), dyn);
  }

  drawWire(p, field, r, th, phi, x, y, amp) {
    const g = this.prep(this.cv3, H3);
    const k = (W / 2 - 6) / 150, kz = 15 / amp, cx = W / 2, cy = H3 / 2 + 2;
    const pt = (rr, t, h = field(rr, t)) => [cx + rr * Math.cos(t) * k, cy - (rr * Math.sin(t) * Math.sin(EL) * k + h * Math.cos(EL) * kz)];
    const seg = (a, b, h) => { g.strokeStyle = shade(h / amp); g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke(); };
    g.lineWidth = 1;
    for (const rr of RINGS) {
      for (let i = 0; i < 72; i++) {
        const t0 = (i / 72) * 2 * Math.PI, t1 = ((i + 1) / 72) * 2 * Math.PI;
        const h = field(rr, (t0 + t1) / 2);
        seg(pt(rr, t0), pt(rr, t1), h);
      }
    }
    for (let j = 0; j < 24; j++) {                           // the rays are fixed on the record and turn with it
      const t = (j / 24) * 2 * Math.PI + phi;
      for (let i = 0; i + 1 < RINGS.length; i++) seg(pt(RINGS[i], t), pt(RINGS[i + 1], t), field((RINGS[i] + RINGS[i + 1]) / 2, t));
    }
    // the path under the stylus and the stylus with the direction to the pivot
    g.setLineDash([2, 2]); g.strokeStyle = 'rgba(255,255,255,.55)'; g.beginPath();
    for (let i = 0; i <= 72; i++) { const q = pt(r, (i / 72) * 2 * Math.PI); if (i) g.lineTo(...q); else g.moveTo(...q); }
    g.stroke(); g.setLineDash([]);
    const tip = pt(r, th);
    const piv = P.pivotPosition(p, x);
    const end = [cx + piv[0] * k, cy - piv[1] * Math.sin(EL) * k];
    const d = [end[0] - tip[0], end[1] - tip[1] - 12], L = Math.hypot(...d) || 1, len = Math.min(L, 55);
    g.strokeStyle = '#d6dbe6'; g.lineWidth = 2; g.beginPath(); g.moveTo(tip[0], tip[1] - 5); g.lineTo(tip[0] + (d[0] / L) * len, tip[1] - 5 + (d[1] / L) * len); g.stroke();
    g.lineWidth = 1.5; g.beginPath(); g.moveTo(tip[0], tip[1]); g.lineTo(tip[0], tip[1] - 5); g.stroke();
    g.fillStyle = '#ffe27a'; g.beginPath(); g.arc(tip[0], tip[1], 2.8, 0, 7); g.fill();
    this.scaleNote.textContent = tl('height ×{0}', Math.round((kz * Math.cos(EL)) / k));
  }

  drawChart(rev, amp, vtf) {
    const g = this.prep(this.cvc, HC);
    const x0 = 30, x1 = W - 4, n = rev.length - 1;
    const X = (i) => x0 + (i / n) * (x1 - x0);
    const fAmp = Math.max(...rev.map((v) => Math.abs(v.raw - vtf)), 0.5);
    const band = (mid, half, value, color) => {
      g.strokeStyle = '#2c313d'; g.lineWidth = 1; g.beginPath(); g.moveTo(x0, mid); g.lineTo(x1, mid); g.stroke();
      g.strokeStyle = color; g.lineWidth = 1.6; g.beginPath();
      rev.forEach((v, i) => { const yy = mid - Math.max(-1, Math.min(1, value(v))) * half; if (i) g.lineTo(X(i), yy); else g.moveTo(X(i), yy); });
      g.stroke();
    };
    band(20, 15, (v) => v.h / amp, '#8fb4ff');
    band(60, 18, (v) => (v.f - vtf) / fAmp, '#ffe27a');
    g.fillStyle = '#98a0b0'; g.textAlign = 'left'; g.textBaseline = 'middle';
    g.fillText(tl('height'), 2, 20); g.fillText(tl('force'), 2, 60);
    g.strokeStyle = '#ff7a7a'; g.lineWidth = 1; g.beginPath(); g.moveTo(X(n / 2), 2); g.lineTo(X(n / 2), HC - 2); g.stroke();
    g.fillText(tl('now'), X(n / 2) + 3, HC - 5);
    const i = n / 2;
    g.fillStyle = '#8fb4ff'; g.beginPath(); g.arc(X(i), 20 - Math.max(-1, Math.min(1, rev[i].h / amp)) * 15, 2.6, 0, 7); g.fill();
    g.fillStyle = '#ffe27a'; g.beginPath(); g.arc(X(i), 60 - Math.max(-1, Math.min(1, (rev[i].f - vtf) / fAmp)) * 18, 2.6, 0, 7); g.fill();
  }

  writeText(p, s, phi, rev, h, f, dyn) {
    const now = performance.now();
    if (now - (this.textAt || 0) < 120) return;
    this.textAt = now;
    const lo = Math.min(...rev.map((v) => v.raw)), hi = Math.max(...rev.map((v) => v.raw));
    const slope = Math.atan(P.warpSlope(p, s.r, phi)) / P.DEG;
    const swing = Math.max(hi - s.vtf_mN, s.vtf_mN - lo) / s.vtf_mN;
    const state = dyn && !dyn.contact ? ['', tl('the stylus is not on the record now')] : lo <= 0 ? ['bad', tl('the stylus would jump at the peaks')] : swing > 0.3 ? ['warn', tl('tracking force varies by more than 30 %')] : ['ok', tl('tracking force varies by ±{0} %', fmt(swing * 100, 1))];
    this.text.innerHTML = tl('<div>height <b>{0} mm</b> · slope <b>{1}°</b></div>', sfmt(h, 2), sfmt(slope, 2))
      + tl('<div>force <b>{0} mN</b> (over one revolution {1} … {2})</div>', fmt(Math.max(0, f)), fmt(Math.max(0, lo)), fmt(hi))
      + `<div class="${state[0]}">${state[1]}</div>`;
  }
}
