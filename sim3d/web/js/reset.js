// The return buttons at the parameters (F = the model's factory setting, M = a measurement) and a brief highlight of the values that changed.
// Pure functions without DOM access - tested by tests/reset.test.mjs.

// Which buttons are shown at a parameter. value = the current value, factory = the factory setting, meas = the value from the measurement
// (or from the calibrator setting if no measurement is used), step = the slider step (a deviation smaller than half a step is not
// counted). M is not shown if it would lead to the same place as F; F is always shown when the value differs from the factory one.
export function resetButtons(value, factory, meas, step) {
  const far = (a, b) => !(Math.abs(a - b) <= step / 2);           // NaN counts as a difference
  const toMeas = far(value, meas);
  return { f: far(value, factory), m: far(meas, factory) && toMeas, changed: toMeas };
}

// The highlighter: it remembers when each row last changed and says how long it is still highlighted.
export class Flasher {
  constructor(ms = 1800) { this.ms = ms; this.at = new Map(); }
  mark(key, now) { this.at.set(key, now); }
  // the highlight age in ms, or null if it has already faded (or the row did not change)
  age(key, now) {
    const s = this.at.get(key);
    if (s === undefined) return null;
    const a = Math.max(0, now - s);
    if (a >= this.ms) { this.at.delete(key); return null; }
    return a;
  }
  clear() { this.at.clear(); }
}

// It compares the rows of the values table with the previous rendering. prev: Map name → signature (value + subtext); rows: [{ name, sig }].
// It returns the names of the rows that were here already and whose signature changed (a new row is not highlighted - there is nothing to compare with).
export function changedRows(prev, rows) {
  const out = [];
  for (const r of rows) if (prev.has(r.name) && prev.get(r.name) !== r.sig) out.push(r.name);
  return out;
}

// A slider range that always contains the current value. The browser silently clips a value outside the range to the edge, so the thumb
// showed a wrong place and jumped elsewhere on touch. The range is widened only by the piece needed to include the value (rounded to the step).
export function rangeFor(min, max, value, step) {
  if (!Number.isFinite(value) || !(step > 0)) return { min, max };
  const grid = (x) => Number(x.toFixed(6));
  return {
    min: value < min ? grid(Math.floor(value / step) * step - step) : min,
    max: value > max ? grid(Math.ceil(value / step) * step + step) : max,
  };
}
