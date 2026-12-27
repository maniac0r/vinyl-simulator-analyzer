// Several 3D views in one canvas (1-3), camera presets, following the stylus/pivot, smooth zoom with holds
// at the levels and a short hold of the rotation at the record level.
import * as THREE from 'three';
import { OrbitControls } from '../vendor/addons/OrbitControls.js';
import { t as tl } from './i18n.js';

const DEG = Math.PI / 180;
const v3 = (x, y, z) => new THREE.Vector3(x, y, z);

export const PRESETS = [
  ['overview', tl('Overview')], ['top', tl('Top view')], ['arm', tl('Arm from the side')], ['base', tl('Pivot and arm base')], ['cartridge', tl('Cartridge')],
  ['front', tl('Cartridge from the front')], ['side', tl('Cartridge from the side')], ['stylus', tl('Stylus in the groove')], ['cut', tl('Groove section from the front')], ['cutside', tl('Groove section from the side')], ['psu', tl('Source')], ['diagram', tl('Diagram (drawing)')],
];
// the zoom levels (from the overall view to the maximum) at which the zoom pauses for a moment; the row is chosen according to what the cursor is over
const LADDERS = { tip: ['overview', 'arm', 'cartridge', 'stylus'], base: ['overview', 'arm', 'base'], psu: ['overview', 'psu'] };
const LEVEL_OF = { overview: 0, top: 0, arm: 1, base: 2, psu: 1, cartridge: 2, front: 2, side: 2, stylus: 3, cut: 3, cutside: 3, diagram: 0 };
// the view elevation range at the given level (degrees above the horizontal plane)
const ELEV = { overview: [8, 75], arm: [6, 60], base: [6, 55], cartridge: [7, 50], stylus: [9, 28], psu: [6, 60] };

const ZOOM_RATE = 0.0022;       // the change of ln(distance) per wheel unit
const PINCH_UNITS = 1.4 / ZOOM_RATE;   // the wheel units per unit of ln(the finger distance ratio): a 1.4× amplification relative to the fingers
const SEGMENT_UNITS = 900;      // between two levels at most this many units (otherwise the last stretch would take too long)
const HOLD_MS = 350;            // the zoom hold at a level
const GAP_MS = 180;             // a pause after which it is a new gesture
const ROT_HOLD_MS = 400;        // the rotation hold at the record level
const DMIN = 0.28, DMAX = 3500;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

// In a narrow (portrait) view the field of view widens so that what is at the sides is not cropped.
const fitFov = (fov, aspect) => (2 * Math.atan(Math.tan((fov * DEG) / 2) / Math.max(0.6, Math.min(1, aspect)))) / DEG;

// The default views according to the turntable dimensions (physics.view in the model): overall = { eye, target }, from above = { target, height }.
let HINTS = {};
export function setSceneHints(h) { HINTS = h || {}; }
const hv = (a, d) => (a ? v3(a[0], a[1], a[2]) : d);

// The camera position for a preset. w: { tip, fwd, left, up, pivot, acc } in the world.
export function presetPose(name, w) {
  const pose = (pos, target, fov, anchor, extra = {}) => ({ pos, target, fov, anchor, ...extra });
  if (name === 'overview' || !w) return pose(hv(HINTS.overview?.eye, v3(-430, -880, 560)), hv(HINTS.overview?.target, v3(95, 10, -95)), 35, null);
  const at = (a, b, c) => w.tip.clone().addScaledVector(w.fwd, a).addScaledVector(w.left, b).addScaledVector(w.up, c);
  if (name === 'top') { const t = hv(HINTS.top?.target, v3(60, 0, -40)); return pose(t.clone().add(v3(0, -2, HINTS.top?.height ?? 1190)), t, 35, null); }
  if (name === 'diagram') {                                    // the drawing: a plan from a great distance with a narrow field of view (almost parallel projection)
    const t = hv(HINTS.top?.target, v3(60, 0, -40));
    const h = (HINTS.top?.height ?? 1190) * Math.tan(17.5 * DEG) / Math.tan(8 * DEG);
    return pose(t.clone().add(v3(0, -2, h)), t, 16, null);
  }
  if (name === 'front') return pose(at(105, 0, 9), at(0, 0, 8.5), 24, 'tip');
  if (name === 'side') return pose(at(-8, w.linear ? -135 : 135, 9), at(-8, 0, 9), 28, 'tip');   // a linear arm: the camera from the spindle side (from the outside the cover wall would be in the way)
  if (name === 'arm') {
    const mid = w.tip.clone().lerp(w.pivot, 0.5);
    const side = w.pivot.clone().sub(w.tip).cross(w.up).normalize();
    if (side.y > 0) side.negate();                             // the camera from the front, the wall is at the back
    return pose(mid.clone().addScaledVector(side, 600).add(v3(0, 0, 170)), mid, 32, 'mid');
  }
  if (name === 'cartridge') return pose(at(55, 45, 32), at(-8, 0, 8), 32, 'tip');
  if (name === 'stylus') return pose(at(0.74, 0.25, 0.37), at(-0.02, 0, 0.035), 30, 'tip');
  if (name === 'cut') return pose(at(0.42, 0, 0.072), at(0, 0, 0.032), 25, 'tip', { cut: 'front' });
  if (name === 'cutside') return pose(at(-0.01, 0.46, 0.12), at(-0.01, 0, 0.02), 22, 'tip', { cut: 'side' });
  if (name === 'base') return pose(w.pivot.clone().add(v3(225, -300, 90)), w.pivot.clone().add(v3(0, 0, -50)), 30, 'pivot');
  if (name === 'psu') { const t = w.acc || v3(470, 140, -175); return pose(t.clone().add(v3(-40, -560, 265)), t, 35, null); }
  return presetPose('overview', null);
}

export class ViewManager {
  // host: { world(), anchor(kind), surface(), raycast(camera, ndc), onPreset(i, name) }
  constructor(container, host) {
    this.container = container;
    this.host = host;
    this.count = 1;
    this.views = [0, 1, 2].map((i) => this.makeView(i));
    this.views[1].preset = 'stylus';
    this.views[2].preset = 'base';
  }

  makeView(i) {
    const el = document.createElement('div');
    el.className = 'view' + (i ? ' sub' : ' main');
    this.container.appendChild(el);
    const camera = new THREE.PerspectiveCamera(35, 1, 0.05, 20000);
    camera.up.set(0, 0, 1);
    const controls = new OrbitControls(camera, el);
    controls.enableDamping = true;
    controls.dampingFactor = 0.12;
    controls.enableZoom = false;                                // the zoom is handled by onWheel
    controls.minDistance = DMIN; controls.maxDistance = DMAX;
    const view = { i, el, camera, controls, preset: 'overview', level: 0, follow: true, anchor: null, anchorKind: null, tween: null, cut: null, rect: null, wheel: {}, rotate: { down: false, up: -1e9, moved: -1e9, t0: null, push: 0 }, above: false, touch: new Map(), pinch: null, tae: false, bands: true };
    el.addEventListener('wheel', (e) => this.onWheel(view, e), { passive: false });
    // the drag state (for the rotation hold at the record level); the right button and Shift/Ctrl pan, they do not rotate
    const stopTurn = () => { if (view.rotate.down) Object.assign(view.rotate, { down: false, up: performance.now(), t0: null, push: 0 }); };
    el.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'touch' && !e.target.closest?.('.viewbar')) {
        view.touch.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (view.touch.size === 2) { view.pinch = { dist: this.touchSpan(view) }; stopTurn(); return; }   // two fingers: zoom (and pan), not rotation
        if (view.touch.size > 2) return;
      }
      const turn = e.pointerType === 'touch' || (e.button === 0 && !e.shiftKey && !e.ctrlKey && !e.metaKey);
      Object.assign(view.rotate, { down: turn, up: -1e9, moved: -1e9, t0: null, push: 0 });
    }, true);
    el.addEventListener('pointermove', (e) => {
      const t = view.touch.get(e.pointerId);
      if (t) {
        t.x = e.clientX; t.y = e.clientY;
        if (view.pinch) { this.pinchMove(view); return; }
      }
      if (view.rotate.down) view.rotate.moved = performance.now();
    }, true);
    for (const type of ['pointerup', 'pointercancel']) el.addEventListener(type, (e) => {
      const had = view.touch.delete(e.pointerId);
      if (had && view.touch.size < 2) view.pinch = null;
      stopTurn();
      if (had && view.touch.size === 1) Object.assign(view.rotate, { down: true, up: -1e9, moved: performance.now(), t0: null, push: 0 });   // one finger left: rotation again
    }, true);
    // iOS Safari: a two-finger gesture would otherwise zoom the whole page
    for (const g of ['gesturestart', 'gesturechange', 'gestureend']) el.addEventListener(g, (e) => e.preventDefault());
    const bar = document.createElement('div');
    bar.className = i ? 'viewbar' : 'viewbar mainbar';              // the main view has its presets in the window top bar
    const lab = document.createElement('label');
    lab.title = tl('The camera follows the tracked point (stylus, pivot). Off: the camera stays still and the movement is seen in the picture.');
    const chk = document.createElement('input');
    chk.type = 'checkbox'; chk.checked = true;
    lab.append(chk, tl('follow'));
    // the “TAE on LP” layer (the record surface colored by |TAE(r)|) - independently in every view
    const labT = document.createElement('label');
    labT.className = 'taesw';
    labT.title = tl('The record surface is colored by |tangential error (TAE)| at the given radius: green = 0° (ideal), through yellow and orange to red/purple at 2° and more (bad). It is the TAE(r) curve from the right panel spread over the LP; at high magnification the grooves are colored by it as well (the groove being tracked only lightly).');
    const chkT = document.createElement('input');
    chkT.type = 'checkbox'; chkT.checked = view.tae;
    const lp = document.createElement('span');
    lp.className = 'lp'; lp.textContent = ' on LP';
    labT.append(chkT, 'TAE', lp);
    labT.classList.toggle('on', view.tae);
    chkT.addEventListener('change', () => { view.tae = chkT.checked; labT.classList.toggle('on', chkT.checked); });
    view.taeChk = chkT;
    // Diagram: the tracks on the LP. Off = they are drawn only at the highest zoom on the stylus in the groove (fewer distracting elements when studying the dimensions)
    const labB = document.createElement('label');
    labB.className = 'taesw bandsw';
    labB.title = tl('Diagram: tracks on the LP - bands, numbers, names and the color highlight of the track currently playing. Off: the tracks are drawn only at the highest zoom on the stylus in the groove, otherwise nothing covers the drawing and the dimensions are clearer.');
    const chkB = document.createElement('input');
    chkB.type = 'checkbox'; chkB.checked = view.bands;
    const lpB = document.createElement('span');
    lpB.className = 'lp'; lpB.textContent = ' on LP';
    labB.append(chkB, tl('Tracks'), lpB);
    labB.classList.toggle('on', view.bands);
    labB.hidden = true;
    chkB.addEventListener('change', () => { view.bands = chkB.checked; labB.classList.toggle('on', chkB.checked); });
    view.bandsLab = labB;
    for (const t of ['pointerdown', 'wheel', 'dblclick']) bar.addEventListener(t, (e) => e.stopPropagation());
    chk.addEventListener('change', () => this.setFollow(view, chk.checked));
    if (i) {
      const sel = document.createElement('select');
      for (const [k, label] of PRESETS) { const o = document.createElement('option'); o.value = k; o.textContent = label; sel.append(o); }
      sel.addEventListener('change', () => this.setPreset(view.i, sel.value));
      bar.append(sel, lab, labT, labB);
      const caption = document.createElement('div');
      caption.className = 'viewcap';
      el.append(bar, caption);
      view.select = sel; view.caption = caption;
    } else {
      bar.append(lab, labT, labB);
      el.append(bar);
    }
    return view;
  }

  // Switching off: the camera stays put. Switching on: it returns to the followed point at the same distance as when it was switched off.
  setFollow(view, on) {
    const a = view.anchorKind ? this.host.anchor(view.anchorKind) : null;
    if (!on) view.offset = a ? view.controls.target.clone().sub(a) : null;
    else if (a && view.offset) {
      const d = a.clone().add(view.offset).sub(view.controls.target);
      view.camera.position.add(d);
      view.controls.target.add(d);
    }
    view.follow = on;
    view.anchor = on && a ? a.clone() : null;
  }

  setCount(n) {
    this.count = n;
    this.layout();
    for (let i = 1; i < n; i++) this.setPreset(i, this.views[i].preset);
  }

  layout() {
    const W = this.container.clientWidth || 800, H = this.container.clientHeight || 600;
    const g = 2;
    let rects;
    if (this.count === 1) rects = [[0, 0, W, H]];
    else if (W < H * 0.85) {                                    // portrait (mobile): the main view on top, the others below it
      const a = Math.round(H * (this.count === 2 ? 0.56 : 0.5)), b = H - a - g;
      if (this.count === 2) rects = [[0, 0, W, a], [0, a + g, W, b]];
      else { const w = Math.round((W - g) / 2); rects = [[0, 0, W, a], [0, a + g, w, b], [w + g, a + g, W - w - g, b]]; }
    }
    else if (this.count === 2) { const a = Math.round(W * 0.58); rects = [[0, 0, a, H], [a + g, 0, W - a - g, H]]; }
    else { const a = Math.round(W * 0.6), h = Math.round(H / 2); rects = [[0, 0, a, H], [a + g, 0, W - a - g, h], [a + g, h + g, W - a - g, H - h - g]]; }
    this.size = [W, H];
    this.views.forEach((view, i) => {
      const r = rects[i];
      view.el.hidden = !r;
      view.rect = r || null;
      if (!r) return;
      Object.assign(view.el.style, { left: r[0] + 'px', top: r[1] + 'px', width: r[2] + 'px', height: r[3] + 'px' });
      view.camera.aspect = r[2] / Math.max(1, r[3]);
      view.camera.fov = fitFov(view.fov ?? 35, view.camera.aspect);
      view.camera.updateProjectionMatrix();
    });
  }

  apply(view, pose) {
    view.camera.position.copy(pose.pos);
    view.controls.target.copy(pose.target);
    view.fov = pose.fov;
    view.camera.fov = fitFov(pose.fov, view.camera.aspect);
    view.camera.updateProjectionMatrix();
  }

  // a notice in the small views up close (e.g. the stylus is still above the groove, and thus out of the frame)
  setNote(text) {
    for (const view of this.views) {
      if (!view.caption) continue;
      const near = view.anchorKind === 'tip' && view.camera.position.distanceTo(view.controls.target) < 8;
      const t = (near && text) || view.base || '';
      if (view.caption.textContent !== t) view.caption.textContent = t;
    }
  }

  setPreset(i, name, { animate = false, pose = null } = {}) {
    const view = this.views[i];
    const p = pose || presetPose(name, this.host.world());
    view.preset = name;
    view.diagram = name === 'diagram';
    if (view.bandsLab) view.bandsLab.hidden = !view.diagram;
    view.level = LEVEL_OF[name] ?? 0;
    view.cut = presetPose(name, this.host.world()).cut || null;
    view.anchorKind = p.anchor;
    // the position of the followed point at the moment the framing is computed: if it moves before the next frame (the needle lowered elsewhere), the camera goes with it
    view.anchor = p.anchor ? this.host.anchor(p.anchor)?.clone() ?? null : null;
    if (view.select) view.select.value = name;
    view.base = name === 'cut' ? tl('left (inner) wall blue · right (outer) red') : name === 'cutside' ? tl('← groove travel direction · pivot →') : '';
    if (view.caption) view.caption.textContent = view.base;
    view.pick = null; view.ladder = null; view.wheel.hold = null; view.above = false; view.offset = null;
    if (animate) {
      view.tween = { t0: performance.now(), dur: 380, fromT: view.controls.target.clone(), fromP: view.camera.position.clone(), fromF: view.fov ?? p.fov, to: p, a0: view.anchor };
      view.controls.enabled = false;
    } else {
      view.tween = null; view.controls.enabled = true;
      this.apply(view, p);
      view.controls.update();
    }
    this.host.onPreset?.(i, name);
  }

  // ------------------------------------------------------------ zoom
  onWheel(view, e) {
    e.preventDefault();
    const unit = e.deltaMode === 1 ? 30 : e.deltaMode === 2 ? 600 : 1;
    const free = e.shiftKey || e.altKey;                        // without holds at the levels
    const d = ((free ? e.deltaY || e.deltaX : e.deltaY) || 0) * unit * (e.ctrlKey ? 6 : 1);   // ctrlKey = pinch (small deltas)
    this.gesture(view, d, e, free);
  }

  // The distance of two fingers and its change: spreading = zooming in. The zoom goes through the same path as the wheel
  // (levels with a hold, protection against zooming under the record), only the units are derived from the ratio of the finger distances.
  touchSpan(view) {
    const [a, b] = [...view.touch.values()];
    return Math.hypot(a.x - b.x, a.y - b.y);
  }

  pinchMove(view) {
    const st = view.pinch, [a, b] = [...view.touch.values()];
    if (!st || !b) return;
    const dist = this.touchSpan(view);
    if (dist < 12 || st.dist < 12) { st.dist = dist; return; }   // the fingers almost on each other: the ratio would be unreliable
    const d = -Math.log(dist / st.dist) * PINCH_UNITS;
    st.dist = dist;
    if (Math.abs(d) < 0.4) return;                                // the sensor noise
    this.gesture(view, d, { clientX: (a.x + b.x) / 2, clientY: (a.y + b.y) / 2 }, false);
  }

  // one zoom step in “wheel units” (negative = zoom in); free = without holds at the levels
  gesture(view, d, e, free) {
    if (!d) return;
    const now = performance.now(), w = view.wheel;
    const gap = now - (w.last ?? -1e9);
    w.last = now;
    w.peak = Math.max(Math.abs(d), gap > GAP_MS ? 0 : (w.peak || 0) * 0.85);
    if (w.hold) {
      // it lets through: the opposite direction, or after a while another active movement (the fading touchpad inertia is absorbed)
      const t = now - w.hold.t0;
      const go = free || Math.sign(d) !== w.hold.sign || (t >= HOLD_MS && (gap > GAP_MS || Math.abs(d) >= 0.5 * w.hold.ref)) || t >= 1200;
      if (!go) return;
      w.hold = null;
    }
    this.zoom(view, d, e, !free);
  }

  zoom(view, delta, e, detent) {
    const c = view.controls, cam = view.camera;
    if (view.tween) { view.tween = null; c.enabled = true; }
    const off = cam.position.clone().sub(c.target);
    const d0 = off.length();
    const inward = delta < 0;                                   // up / spreading = zoom in
    const step = (rate) => d0 * Math.exp(clamp(delta * rate, -0.45, 0.45));
    const floor = this.host.surface ? this.host.surface() + 0.04 : null;
    const wasAbove = floor !== null && view.preset !== 'psu' && cam.position.z >= floor - 0.005 && view.ladder !== LADDERS.psu;
    const place = (target, dir, dist, fov) => {
      if (wasAbove && target.z + dir.z * dist < floor) {      // the zoom alone does not get the camera under the record
        const el = Math.asin(clamp((floor - target.z) / dist, -1, 1)), h = Math.hypot(dir.x, dir.y) || 1;
        dir = v3((dir.x / h) * Math.cos(el), (dir.y / h) * Math.cos(el), Math.sin(el));
      }
      cam.position.copy(target).addScaledVector(dir, dist);
      c.target.copy(target);
      view.fov = fov;
      cam.fov = fitFov(fov, cam.aspect);
      cam.updateProjectionMatrix();
      view.anchor = view.anchorKind ? this.host.anchor(view.anchorKind)?.clone() ?? null : null;
      c.update();
      view.above = false;                                       // the zoom is not a rotation
    };
    const dirv = off.clone().divideScalar(d0 || 1);
    const fov0 = view.fov ?? 35;
    if (view.diagram) {                                         // the drawing: free zooming without levels, towards the point under the cursor on the record plane
      const k = clamp(d0 * Math.exp(clamp(delta * ZOOM_RATE, -0.45, 0.45)), 30, DMAX) / d0;
      let q = c.target.clone();
      if (e && e.clientX !== undefined) {
        const r = view.el.getBoundingClientRect();
        const ray = new THREE.Raycaster();
        ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), cam);
        const hit = ray.ray.intersectPlane(new THREE.Plane(v3(0, 0, 1), -(this.host.surface ? this.host.surface() : 0)), new THREE.Vector3());
        if (hit && hit.distanceTo(cam.position) < 9000) q = hit;
      }
      const dc = cam.position.clone().sub(q), dt = c.target.clone().sub(q);      // the distances from the point under the cursor change k times
      cam.position.copy(q).addScaledVector(dc, k);
      c.target.copy(q).addScaledVector(dt, k);
      view.anchor = null;
      c.update();
      return;
    }
    if (view.cut) {                                             // the groove section: up close only the distance changes
      const dist = Math.max(0.3, step(ZOOM_RATE));
      if (dist <= 3) { place(c.target.clone(), dirv, dist, fov0); return; }
      view.cut = null; view.base = ''; view.preset = 'stylus'; view.level = 3;
      if (view.caption) view.caption.textContent = '';
    }
    const ladder = inward ? this.ladderFor(view, e) : view.ladder || this.ladderFor(view, null);
    view.ladder = ladder;
    const world = this.host.world();
    const levels = ladder.map((name) => { const p = presetPose(name, world); return { name, p, dist: p.pos.distanceTo(p.target) }; });
    const next = inward ? levels.find((l) => l.dist < d0 * (1 - 1e-6)) : [...levels].reverse().find((l) => l.dist > d0 * (1 + 1e-6));
    const dmin = ladder === LADDERS.tip ? DMIN : Math.min(d0, 40);        // very close it is possible only to the stylus
    if (!next) { place(c.target.clone(), dirv, clamp(step(ZOOM_RATE), dmin, DMAX), fov0); return; }   // beyond the last level

    const prev = levels[levels.indexOf(next) + (inward ? -1 : 1)];
    const rate = Math.max(ZOOM_RATE, prev ? Math.abs(Math.log(prev.dist / next.dist)) / SEGMENT_UNITS : 0);
    let dist = step(rate);
    const arrived = inward ? dist <= next.dist * 1.0001 : dist >= next.dist * 0.9999;   // tolerance: the step must not end just before a level
    if (arrived) dist = next.dist;
    // the fraction of the way that still remains to the level (1 → 0)
    const restLin = arrived ? 0 : (dist - next.dist) / (d0 - next.dist);
    const restLog = arrived ? 0 : Math.log(dist / next.dist) / Math.log(d0 / next.dist);
    const target = next.p.target.clone().lerp(c.target, restLin);       // the level target stays in the frame in place
    let elev = Math.asin(clamp(dirv.z, -1, 1));
    const [lo, hi] = ELEV[next.name] || [5, 80];
    if (elev > 0) { const goal = clamp(elev, lo * DEG, hi * DEG); elev = goal + (elev - goal) * restLog; }   // the view from under the record does not change
    let az = Math.atan2(dirv.y, dirv.x);
    if (Math.hypot(dirv.x, dirv.y) < 0.12) { const o = next.p.pos.clone().sub(next.p.target); az = Math.atan2(o.y, o.x); }
    const dir = v3(Math.cos(elev) * Math.cos(az), Math.cos(elev) * Math.sin(az), Math.sin(elev));
    if (arrived || inward) view.anchorKind = next.p.anchor ?? (arrived ? null : view.anchorKind);
    place(target, dir, dist, next.p.fov + (fov0 - next.p.fov) * restLog);

    if (!arrived) return;
    view.preset = next.name;
    view.level = LEVEL_OF[next.name] ?? 0;
    view.base = '';
    if (view.select) view.select.value = next.name;
    if (next.name === 'overview') { view.pick = null; view.ladder = null; }
    this.host.onPreset?.(view.i, next.name);
    if (detent) view.wheel.hold = { t0: performance.now(), sign: Math.sign(delta), ref: view.wheel.peak };
  }

  ladderFor(view, e) {
    if (view.preset === 'base') return LADDERS.base;
    if (view.preset === 'psu') return LADDERS.psu;
    if (view.level >= 2 || !e) return LADDERS.tip;
    // until the cursor moves, the target chosen at the start of the zoom applies (the camera has moved under it meanwhile)
    const p = view.pick;
    if (p && Math.hypot(e.clientX - p.x, e.clientY - p.y) < 40) return p.ladder;
    const r = view.el.getBoundingClientRect();
    const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    const ladder = LADDERS[this.host.raycast(view.camera, ndc)] || LADDERS.tip;
    view.pick = { x: e.clientX, y: e.clientY, ladder };
    return ladder;
  }

  // ------------------------------------------------------------ rotating below the record level
  // At the record level the rotation stops for a moment; if the user keeps dragging, the camera continues below it.
  floorDetent(view, now) {
    if (!this.host.surface || view.preset === 'psu') return;
    const cam = view.camera.position, tgt = view.controls.target, st = view.rotate;
    const zs = this.host.surface() + 0.04;
    const below = cam.z < zs - 0.005;
    const turning = st.down || now - st.up < 900;               // also the coasting (damping) after release
    if (below && view.above && turning) {
      const off = cam.clone().sub(tgt), len = off.length();
      const lim = Math.asin(clamp((zs - tgt.z) / len, -1, 1));
      if (st.down) { st.t0 ??= now; st.push += (lim - Math.asin(clamp(off.z / len, -1, 1))) / DEG; }
      if (st.down && now - st.t0 >= ROT_HOLD_MS && st.push >= 3 && now - st.moved < 120) { view.above = false; return; }
      const az = Math.atan2(off.y, off.x);
      cam.set(Math.cos(lim) * Math.cos(az), Math.cos(lim) * Math.sin(az), Math.sin(lim)).multiplyScalar(len).add(tgt);
      view.camera.lookAt(tgt);
      if (!st.down && view.controls._sphericalDelta) view.controls._sphericalDelta.phi = 0;   // after release it no longer coasts
      return;
    }
    view.above = !below;
  }

  // ------------------------------------------------------------ after the scene update, before rendering
  update() {
    const now = performance.now();
    for (let i = 0; i < this.count; i++) {
      const view = this.views[i];
      const a = view.anchorKind ? this.host.anchor(view.anchorKind) : null;
      if (view.tween) {
        const tw = view.tween;
        const k = Math.min(1, (now - tw.t0) / tw.dur), s = k * k * (3 - 2 * k);
        const to = tw.to;
        const shift = a && tw.a0 && view.follow ? a.clone().sub(tw.a0) : new THREE.Vector3();      // the followed point moves during the jump
        const target = tw.fromT.clone().lerp(to.target, s);
        const o0 = tw.fromP.clone().sub(tw.fromT), o1 = to.pos.clone().sub(to.target);
        const l = Math.exp(Math.log(o0.length()) * (1 - s) + Math.log(o1.length()) * s);       // the distance logarithmically
        const q = new THREE.Quaternion().setFromUnitVectors(o0.clone().normalize(), o1.clone().normalize());
        const off = o0.clone().normalize().applyQuaternion(new THREE.Quaternion().slerp(q, s)).multiplyScalar(l);
        target.add(shift);
        view.camera.position.copy(target).add(off);
        view.controls.target.copy(target);
        view.fov = tw.fromF + (to.fov - tw.fromF) * s;
        view.camera.fov = fitFov(view.fov, view.camera.aspect);
        view.camera.updateProjectionMatrix();
        view.camera.lookAt(target);
        if (k >= 1) { view.tween = null; view.controls.enabled = true; view.anchor = a ? a.clone() : null; view.controls.update(); }
        continue;
      }
      if (a && view.follow) {
        if (view.anchor) {
          const d = a.clone().sub(view.anchor);
          view.camera.position.add(d);
          view.controls.target.add(d);
        }
        view.anchor = a.clone();
      } else view.anchor = null;
      view.controls.update();
      this.floorDetent(view, now);
    }
  }
}
