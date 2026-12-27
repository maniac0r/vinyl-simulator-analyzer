// The motor and the platter: spin-up after switching on and coast-down after switching off. Without the DOM - tested in Node (tests/spin.test.mjs).
//
// The data are in the turntable model's `physics.spin`:
//   up33, up45   the spin-up time to 33⅓ / 45 rpm from a standing platter [s] (the manufacturers' data)
//   curve        'linear' = direct drive with a constant acceleration (Technics), 'soft' = a belt: a smooth start and approach to the speed (critically damped)
//   stop         the coast-down time from 33⅓ rpm after the motor is switched off until it stops [s] (an estimate; an electronic brake is shorter, a heavy platter longer)
//
// Coast-down: ω' = −a − ω/τ (dry friction + viscous), the stopping time from ω0 is τ·ln(1 + ω0/(aτ)); a·τ is a fixed fraction (5 %) of ω0, so
// at the stop S, τ = S / ln(21).
export const DEFAULT_SPIN = { up33: 4, up45: 5, curve: 'soft', stop: 12 };
export const RPM33 = 100 / 3;

const COULOMB = 0.05;                        // a·τ / ω0 (the dry friction relative to the spin-up speed)
const LN21 = Math.log(1 + 1 / COULOMB);

export function spinSpec(spec) {
  const s = { ...DEFAULT_SPIN, ...(spec || {}) };
  s.up33 = Math.max(0.05, Number(s.up33) || DEFAULT_SPIN.up33);
  s.up45 = Math.max(0.05, Number(s.up45) || s.up33 * 1.4);
  s.stop = Math.max(0.2, Number(s.stop) || DEFAULT_SPIN.stop);
  s.curve = s.curve === 'linear' ? 'linear' : 'soft';
  return s;
}

// the spin-up time to the target speed: below 33⅓ proportional to the speed (16⅔ = half), between 33⅓ and 45 an interpolation of the data, above 45 (78) again proportional to the speed
export function riseTime(spec, rpm) {
  if (rpm <= RPM33) return spec.up33 * (rpm / RPM33);
  if (rpm >= 45) return spec.up45 * (rpm / 45);
  return spec.up33 + (spec.up45 - spec.up33) * ((rpm - RPM33) / (45 - RPM33));
}

export class Spin {
  constructor(spec, rpm = RPM33, running = true) {
    this.spec = spinSpec(spec);
    this.running = running;                  // the START (true) / STOP (false) command
    this.target = rpm;                       // the selected speed [rpm]
    this.rpm = running ? rpm : 0;            // the actual speed
    this.acc = 0;                            // the acceleration [rpm/s] (only the “soft” curve)
  }

  setSpec(spec) { this.spec = spinSpec(spec); }
  start() { this.running = true; }
  stop() { this.running = false; }
  toggle() { this.running = !this.running; return this.running; }
  setTarget(rpm) { this.target = rpm; }

  // the actual speed as a fraction of the selected one (0 … ~1): the groove speed and the arm advance
  get ratio() { return this.target > 0 ? this.rpm / this.target : 0; }
  get stopped() { return this.rpm < 0.02 && !this.running; }
  // 'stopped' | 'rising' | 'running' | 'coasting'
  get phase() {
    if (this.running) return Math.abs(this.rpm - this.target) < 0.02 * this.target ? 'running' : 'rising';
    return this.rpm < 0.02 ? 'stopped' : 'coasting';
  }

  step(dt) {
    if (!(dt > 0)) return this.rpm;
    const sp = this.spec;
    let left = dt;
    while (left > 1e-9) {
      const h = Math.min(left, 0.01);
      left -= h;
      if (this.running) this._rise(h, sp); else this._coast(h, sp);
    }
    return this.rpm;
  }

  _rise(h, sp) {
    const T = this.target, up = riseTime(sp, T);
    if (this.rpm > T) {                                       // a lower speed selected: the coast-down to it as with the acceleration
      const rate = T / up;
      this.rpm = Math.max(T, this.rpm - rate * h); this.acc = 0; return;
    }
    if (sp.curve === 'linear') {
      this.rpm = Math.min(T, this.rpm + (T / up) * h); this.acc = 0; return;
    }
    // a critically damped start: x'' = (T − x)/τ² − 2x'/τ; 99 % of the selected speed after the time `up`
    const tau = up / 6.64;
    this.acc += (((T - this.rpm) / (tau * tau)) - (2 * this.acc) / tau) * h;
    this.rpm += this.acc * h;
    if (Math.abs(T - this.rpm) < 1e-3 * T && Math.abs(this.acc) < 1e-2) { this.rpm = T; this.acc = 0; }
  }

  _coast(h, sp) {
    this.acc = 0;
    if (this.rpm <= 0) { this.rpm = 0; return; }
    const tau = sp.stop / LN21, a = (COULOMB * RPM33) / tau;
    this.rpm = Math.max(0, this.rpm - (a + this.rpm / tau) * h);
    if (this.rpm < 0.02) this.rpm = 0;                                          // stopped (less than 1/1500 of a revolution per second)
  }
}
