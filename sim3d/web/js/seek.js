// Moving the arm over another track: after a signal is selected the stylus moves smoothly to the radius of the selected track.
// Pure logic without the DOM (tested in Node, tests/seek.test.mjs); main.js sends it the time every frame and a function `apply(r)` that writes the radius.
//
// What happens depends on the arm state:
//   static   the stylus is in the groove without advance → the stylus slides smoothly to the new radius (as when dragging the r slider)
//   raised   the arm is on the lift                      → the move in the air, the arm stays raised
//   raising  the arm is being lifted                     → it waits for the lift, moves in the air, stays raised (the user raised it himself)
//   playing / lowering  the stylus plays or drops        → lifting by the lift, the move in the air, lowering by the lift (the stylus drops and keeps playing from the new radius)
//
// Dragging the radius slider (drag): as in reality - first the cartridge lifts (accelerated), the arm moves in the air after the slider
// and after it is released the cartridge lowers quickly. A stylus that was playing keeps playing; a stylus that merely stood in the groove just stands there again after lowering.

export const SEEK_MIN_S = 0.6;                       // the shortest move [s]
export const SEEK_PER_MM_S = 0.012;                  // added for every mm of the move [s]
export const DRAG_TAU = 0.07;                        // in the air the arm follows the slider with this time constant [s]
export const DRAG_IDLE = 0.5;                        // the slider without movement this long = released [s]

const ease = (x) => x * x * (3 - 2 * x);             // smoothstep

export class Seek {
  constructor() { this.s = null; }

  get active() { return !!this.s; }
  get phase() { return this.s?.phase ?? null; }
  get target() { return this.s?.target ?? null; }

  cancel() { this.s = null; }

  get dragging() { return this.s?.kind === 'drag'; }

  // the radius slider: target = the required radius [mm]; called on every change (input)
  drag(pb, r0, target) {
    if (!Number.isFinite(target)) return false;
    const s = this.s;
    if (s?.kind === 'drag') { s.target = target; s.released = false; s.idle = 0; return true; }
    const m = pb.mode;
    const inGroove = m === 'static' || m === 'playing' || m === 'lowering';
    this.s = { kind: 'drag', target, r: r0, t: 0, idle: 0, released: false, resume: inGroove, phase: inGroove || m === 'raising' ? 'lifting' : 'moving' };
    if (inGroove) pb.liftQuick(m === 'static');
    return true;
  }

  // the slider released (change): the arm flies to the target and the cartridge is lowered
  release() { if (this.s?.kind === 'drag') this.s.released = true; }

  // pb = Playback, r0 = the current stylus radius, target = the target radius [mm]; returns true if the move started
  start(pb, r0, target) {
    if (!Number.isFinite(target)) return false;
    const prev = this.s;
    if (!prev && Math.abs(target - r0) < 0.05) return false;
    const m = pb.mode;
    const lift = m === 'playing' || m === 'lowering';
    this.s = { target, from: r0, t: 0, dur: SEEK_MIN_S + SEEK_PER_MM_S * Math.abs(target - r0), resume: lift || !!prev?.resume, phase: lift || m === 'raising' ? 'lifting' : 'moving' };
    if (lift) pb.lift();
    return true;
  }

  // dt = the real frame time [s]; returns true while the move lasts
  step(dt, pb, apply) {
    const s = this.s;
    if (!s) return false;
    if (s.kind === 'drag') return this._drag(dt, pb, apply);
    if (s.phase === 'lifting') {                       // waiting for the arm to be fully raised (the stylus out of the groove)
      if (pb.mode === 'raised') { s.phase = 'moving'; s.from = pb.r; s.t = 0; s.dur = SEEK_MIN_S + SEEK_PER_MM_S * Math.abs(s.target - pb.r); }
      else if (pb.mode === 'static') s.phase = 'moving';                          // meanwhile the stylus stopped in the groove
      return true;
    }
    s.t += dt;
    const x = Math.min(1, s.t / s.dur);
    apply(s.from + (s.target - s.from) * ease(x));
    if (x >= 1) {
      apply(s.target);
      if (s.resume && pb.mode === 'raised') pb.lower();                           // the lift lowers, the stylus drops on the new track
      this.s = null;
      return false;
    }
    return true;
  }

  _drag(dt, pb, apply) {
    const s = this.s;
    if (s.phase === 'lifting') {                       // waiting for the raised arm (the stylus out of the groove)
      if (pb.mode === 'raised') { s.phase = 'moving'; s.r = pb.r; } else if (pb.mode === 'static') { s.phase = 'moving'; s.resume = false; }
      return true;
    }
    s.idle += dt;
    if (s.idle > DRAG_IDLE) s.released = true;
    s.r += (s.target - s.r) * (1 - Math.exp(-dt / DRAG_TAU));
    apply(s.r);
    if (s.released && Math.abs(s.target - s.r) < 0.02) {
      apply(s.target);
      if (s.resume && pb.mode === 'raised') pb.lower();
      this.s = null;
      return false;
    }
    return true;
  }
}
