// The arm dynamics during playback: lowering by the lift, the stylus drop, the ring-down at the arm-cartridge resonance,
// the excitation by warp and eccentricity and the advance towards the spindle. Without the DOM - it is tested in Node (tests/playback.test.mjs).
//
// The model: the arm = an effective mass M at the stylus, the cantilever = a spring with damping (vertically and sideways),
// the lift = a one-sided rest that moves at a constant (damped) speed.
//   z  [mm]  the cartridge body height above the playing position (0 = the steady state)
//   u  [µm]  the body displacement sideways relative to the groove (+ towards the record edge)
//   air      the lift carries the arm: it follows neither the groove nor the record; r is then the stylus distance from the spindle
//            (during playing r is the groove radius from its own, possibly eccentric, center)
import { GRAV, R_IN, totalMass } from './physics.js';

export const R_LEAD = 146.0;                 // the lowering radius “from the edge” [mm]
export const CUE_DOWN = -2.0;                // the lift rest position during playing (under the arm), converted to the stylus [mm]
const H = 0.0005;                            // the integration step [s]
const DROP_WINDOW = 1.5;                     // how long after the drop the slowed-down time applies [s]
const QUICK_MUL = 6;                         // the acceleration of the lift and the lowering when the arm is moved with the slider (nobody is interested in a slow lift there)
const QUICK_SLOW_BELOW = 1.2;                // below this lift height [mm] the lift slows to the normal speed so that the drop is not hard
const QUICK_SETTLE = 0.6;                    // after the drop during an arm move the dynamics are damped out and the arm returns to the rest state [s]

export function dynamicsOf(p) {
  const M = totalMass(p) * 1e-3;             // kg
  const wl = 1 / Math.sqrt(M * p.compliance * 1e-3);                // compliance µm/mN = 10⁻³ m/N
  const wv = p.ndF0v > 0 ? 2 * Math.PI * p.ndF0v : wl;
  const zeta = p.ndZeta ?? 0.1;
  const vtf = p.vtf * GRAV * 1e-3;           // N
  const delta0 = (vtf / (M * wv * wv)) * 1000;                       // the static compression of the cantilever [mm]
  return { M, wl, wv, zeta, vtf, delta0, f0: wl / (2 * Math.PI), f0v: wv / (2 * Math.PI) };
}

// The steady-state change of the tracking force from the vertical motion of the record (warp, runout): F = M·z'', z = H(iΩ)·s,
// where s is the surface height and H the mass-spring-damper transfer (the same model as in step()).
// height(phi) [mm] is the variable height under the stylus (period 2π), omega [rad/s]; it returns the function phi → ΔF [mN].
export function warpForce(p, omega, height, N = 64) {
  const d = dynamicsOf(p), w0 = d.wv;
  const samples = Array.from({ length: N }, (_, i) => height((2 * Math.PI * i) / N));
  const terms = [];
  for (let k = 1; k <= 8; k++) {
    let a = 0, b = 0;
    samples.forEach((h, i) => { const x = (2 * Math.PI * k * i) / N; a += h * Math.cos(x); b += h * Math.sin(x); });
    a *= 2 / N; b *= 2 / N;                                         // the height = a·cos kφ + b·sin kφ
    if (Math.hypot(a, b) < 1e-6) continue;
    const W = k * Math.abs(omega), c = 2 * d.zeta * w0 * W;
    const gain = Math.hypot(w0 * w0, c) / Math.hypot(w0 * w0 - W * W, c);
    const lag = Math.atan2(c, w0 * w0 - W * W) - Math.atan2(c, w0 * w0);
    terms.push({ k, a, b, F: d.M * W * W * gain, lag });             // kg · mm/s² = mN
  }
  // φ decreases with time (the record turns clockwise), so the delay is added to φ
  return (phi) => terms.reduce((s, t) => s - t.F * (t.a * Math.cos(t.k * phi + t.lag) + t.b * Math.sin(t.k * phi + t.lag)), 0);
}

// The arm advance speed towards the spindle [mm/s]: the groove pitch × the revolutions per second.
export const travelSpeed = (p, rpmFactor = 1) => (p.pitchUm / 1000) * ((p.rpm * (1 + (p.speedErr || 0) / 100) * rpmFactor) / 60);

export class Playback {
  constructor(r = 96) { this.reset(r); }

  // 'static' = the stylus in the groove without advance; 'lowering' → 'playing' → 'raising' → 'raised'
  reset(r = this.r) {
    this.mode = 'static'; this.r = r;
    this.z = 0; this.vz = 0; this.hp = CUE_DOWN; this.u = 0; this.vu = 0;
    this.t = 0; this.touchT = null; this.touchSpeed = 0; this.bounces = 0; this.contact = true; this.ended = false;
    this.fv = null; this.hDyn = 0; this.peakFv = 0; this.playedS = 0;
    this.air = false; this.surf = 0;
    this.quick = false; this.returnStatic = false; this.realtime = false;
  }

  // lowering the needle from the upper position at the radius r
  // realtime: the drop in real time (without the slowed-down drop) - the sound and the groove of a custom file thus stay in step with the stylus
  start(r, p, { realtime = false } = {}) {
    this.reset(r);
    this.realtime = realtime;
    this.mode = 'lowering';
    this.z = this.hp = p.cueHeight;
    this.contact = false;
    this.air = true;
  }

  // the stylus above the groove at the radius r, the arm on the lift (waiting to be lowered: lower())
  hold(r, p) {
    this.reset(r);
    this.mode = 'raised';
    this.z = this.hp = p.cueHeight;
    this.contact = false;
    this.air = true;
  }

  lift() {
    if (this.mode === 'raised' || this.mode === 'raising') return;
    this.mode = 'raising';
    this.touchT = null;
  }

  // Moving the arm with the slider: the lifting and the lowering are accelerated and without the slowed-down drop. returnStatic: after the drop the arm returns to the rest
  // state (the stylus stands in the groove without advance), otherwise it keeps playing.
  liftQuick(returnStatic = false) {
    this.quick = true;
    this.returnStatic = returnStatic;
    this.lift();
  }

  lower() { if (this.mode === 'raised' || this.mode === 'raising') { this.mode = 'lowering'; this.touchT = null; this.bounces = 0; this.peakFv = 0; this.ended = false; } }

  get inDrop() { return !this.quick && (this.mode === 'lowering' || (this.mode === 'playing' && this.touchT !== null && this.t - this.touchT < DROP_WINDOW)); }

  // dt: the real time [s]. env: { p, phi (the record angle), theta (the stylus angle on the record), omega (rad/s), accel, dropSlow,
  //   surf(phi): the variable record height under the stylus (warp, runout) [mm], on the lift the arm does not follow it }
  step(dt, env) {
    const { p } = env;
    const d = dynamicsOf(p);
    const slow = this.inDrop && !this.realtime ? env.dropSlow || 1 : 1;
    const simDt = dt / slow;
    const n = Math.max(0, Math.ceil(simDt / H - 1e-9));
    const h = n ? simDt / n : 0;
    const w = env.omega ?? 0;
    const rpmF = env.rpmFactor ?? 1;                                 // the actual / chosen speed (the platter spin-up and coast-down)
    const rIn = env.rIn ?? R_IN;                                     // the end of the grooves (a smaller record format ends earlier)
    let fv = this.fv ?? d.vtf * 1000, hDyn = this.hDyn;
    for (let i = 0; i < n; i++) {
      const phi = (env.phi ?? 0) + w * h * (n - 1 - i);              // the record turns in the direction of decreasing φ
      const raising = this.mode === 'raising' || this.mode === 'raised';
      const lowering = !raising && this.hp > CUE_DOWN;
      let vp = 0;
      const v = this.quick && (raising || this.hp > QUICK_SLOW_BELOW) ? p.cueSpeed * QUICK_MUL : p.cueSpeed;      // mm/s
      if (raising && this.hp < p.cueHeight) { this.hp = Math.min(p.cueHeight, this.hp + v * h); vp = v; } else if (lowering) { this.hp = Math.max(CUE_DOWN, this.hp - v * h); vp = -v; }

      // the vertical direction
      const was = this.contact;
      const contact = this.z < d.delta0;
      const k = d.M * d.wv * d.wv;                                   // N/m
      const c = 2 * d.zeta * d.wv * d.M;                             // N·s/m
      const Fs = contact ? Math.max(0, (k * (d.delta0 - this.z) - c * this.vz) / 1000) : 0;      // N
      let az = ((-d.vtf + Fs) / d.M) * 1000;                         // mm/s²
      if (contact) {                                                                                     // −s̈ of the surface motion
        if (env.surf) { const e = 1e-3; az -= (w * w * (env.surf(phi + e) - 2 * env.surf(phi) + env.surf(phi - e))) / (e * e); }   // both warp and runout
        else if (p.warp) az += p.warp * p.warpCount ** 2 * w * w * Math.sin(p.warpCount * phi);
      }
      this.vz += az * h;
      this.z += this.vz * h;
      // the rest is fixed relative to the chassis, the height z is counted from the record surface, which moves under it
      const surf = env.surf ? env.surf(phi) : 0;
      // a fully lowered lift is deep under the arm and does not catch it even with a large warp
      const floor = this.hp > CUE_DOWN ? this.hp - surf : -Infinity;
      if (this.z < floor) {                                                              // the arm lies on the rest
        this.z = floor;
        const vf = vp - (env.surf ? (surf - env.surf(phi + w * h)) / h : 0);
        if (this.vz < vf) this.vz = vf;
      }
      this.surf = surf;
      this.contact = this.z < d.delta0;
      fv = this.contact ? Math.max(0, (k * (d.delta0 - this.z) - c * this.vz) / 1000) * 1000 : 0;
      if (this.contact && !was) {
        if (this.mode === 'lowering') {                              // the first contact
          this.mode = 'playing';
          this.touchT = this.t;
          this.touchSpeed = Math.max(0, -this.vz);
          this.u = -(p.ndWall || 1) * (p.ndOffsetUm || 0);           // ndWall +1: it hits the inner (left) wall first
          this.vu = 0;
        } else if (this.mode === 'playing') this.bounces++;
      }

      // the transition between the groove and the lift: the stylus stays where it is, only what r is measured from changes
      const lifted = this.mode === 'raising' || this.mode === 'raised';
      if (!this.air && lifted && !this.contact) {
        this.r += (p.ecc || 0) * Math.cos(phi - (env.theta ?? 0)) + this.u / 1000;
        this.u = 0; this.vu = 0; this.air = true;
      } else if (this.air && !lifted && this.contact) {
        this.r -= (p.ecc || 0) * Math.cos(phi - (env.theta ?? 0)) + this.u / 1000;      // u: the drop off the groove center
        this.air = false;
      }

      // sideways: only while the stylus is held by the groove
      if (this.contact && !raising) {
        let au = -d.wl * d.wl * this.u - 2 * d.zeta * d.wl * this.vu;
        if (p.ecc) au += p.ecc * 1000 * w * w * Math.cos(phi - (env.theta ?? 0));        // −g̈ of the eccentric groove
        this.vu += au * h;
        this.u += this.vu * h;
        hDyn = -(d.M * (d.wl * d.wl * this.u + 2 * d.zeta * d.wl * this.vu)) * 1e-6 * 1000;       // mN, + = loads the inner wall more
      } else {
        hDyn = 0;
        if (raising) { this.u *= Math.exp(-h / 0.15); this.vu = 0; }
      }

      if (this.mode === 'lowering' && this.contact && this.hp <= CUE_DOWN) this.mode = 'playing';      // the lift returned before the stylus left the groove
      if (this.mode === 'raising' && this.hp >= p.cueHeight - 1e-3 && !this.contact) this.mode = 'raised';
      if (this.mode === 'playing' && this.contact && !this.returnStatic) {
        this.r -= travelSpeed(p, rpmF) * (env.accel || 1) * h;
        this.playedS += (env.accel || 1) * rpmF * h;
        if (this.r <= rIn) { this.r = rIn; this.ended = true; this.lift(); }
      }
      if (this.quick && this.mode === 'playing' && this.touchT !== null && this.t - this.touchT > QUICK_SETTLE) {      // after an accelerated drop: damped, further normal
        this.quick = false;
        if (this.returnStatic) { const r = this.r; this.reset(r); continue; }
      }
      this.peakFv = Math.max(this.peakFv, this.mode === 'playing' ? fv : 0);
      this.t += h;
    }
    this.fv = fv; this.hDyn = hDyn;
    return this.output(d, slow);
  }

  output(d, slow = 1) {
    const tip = Math.max(0, this.z - d.delta0);
    return {
      mode: this.mode, r: this.r, z: this.z, tip, u: this.u, contact: this.contact, air: this.air, surf: this.surf,
      fv: this.fv ?? d.vtf * 1000, hDyn: this.hDyn, vtf: d.vtf * 1000,
      cue: this.hp, delta0: d.delta0, slow, touchSpeed: this.touchSpeed, bounces: this.bounces, ended: this.ended, playedS: this.playedS,
      f0: d.f0, f0v: d.f0v, zeta: d.zeta,
    };
  }
}

// The instantaneous forces on the stylus: the quasi-static wall forces from the signal (groovemodel.stateAt) + the arm dynamics.
// It returns the forces on the L/R walls, the vertical force Fv, the lateral H (+ = the groove pushes the stylus towards the edge) and the friction.
export function instantForces(st, dyn, p, H0) {
  const S2 = Math.SQRT1_2;
  if (!dyn.contact) return { NL: 0, NR: 0, Fv: 0, H: 0, friction: 0, lost: 'LR' };
  const dFv = dyn.fv - dyn.vtf, dH = dyn.hDyn;
  let NL = st.NL + S2 * (dFv + dH);
  let NR = st.NR + S2 * (dFv - dH);
  const Fv = Math.max(0, dyn.vtf + dFv + (S2 * (st.NL + st.NR) - dyn.vtf));
  const H = S2 * (st.NL - st.NR) + dH;
  let lost = null;
  if (NL <= 0 && NR <= 0) { NL = 0; NR = 0; lost = 'LR'; } else if (NL <= 0) { NL = 0; NR = Fv / S2; lost = 'L'; } else if (NR <= 0) { NR = 0; NL = Fv / S2; lost = 'R'; }
  return { NL, NR, Fv, H: lost ? S2 * (NL - NR) : H, friction: p.mu * (NL + NR), lost, H0 };
}
