// The strobe calculations without Three.js (tested in Node: tests/strobe.test.mjs).
export const MAX_FLASH = 8;
export const MAX_AMB = 5;
export const MAX_ROWS = 6;

// The plan of one frame. t = time [s], F = the flash frequency [Hz], S = the display refresh rate [Hz], w = |the platter angular velocity| [rad/s].
// It returns the angle shifts (relative to the current platter position) for the flashes and for the ambient light smear: a point on the platter that would now be at
// the angle α was at the time t − τ at the angle α + w·τ (the platter turns towards decreasing φ), so the dot grid is seen shifted by −w·τ.
export function flashPlan(t, F, S, w) {
  const E = 1 / Math.max(1, S);                                        // the frame exposure [s]
  const P = F > 0 ? 1 / F : E;
  const tau0 = ((t % P) + P) % P;                                      // the time since the last flash
  const taus = [];
  for (let tau = tau0; tau <= E + 1e-12 && taus.length < MAX_FLASH; tau += P) taus.push(tau);
  if (!taus.length) taus.push(tau0);                                   // the display faster than the light: the last flash is visible
  const flashes = taus.map((tau) => -w * tau);
  const amb = [];
  for (let a = 0; a < MAX_AMB; a++) amb.push(-w * E * (a / (MAX_AMB - 1)));
  return { flashes, amb, E };
}

// Note: the shape of the part 'strobe' = { r1, r2, rows: [{ r, n, d, nominal?, label? }], light?, dot?, at }
//   r  the row radius [mm], n  the number of dots, d  the dot diameter [mm]; nominal: the row that stands still at the selected speed (it determines the flash frequency)
export function strobeSpec(part) {
  const rows = (part.rows || []).slice(0, MAX_ROWS).map((r) => ({ r: r.r, n: Math.max(1, Math.round(r.n)), d: r.d ?? 1.5, nominal: !!r.nominal, label: r.label || '' }));
  const ref = rows.find((r) => r.nominal) || rows[Math.floor(rows.length / 2)];
  return { rows, ref, light: part.light || '#ff2a1a', dot: part.dot || '#d7dde8' };
}

// the flash frequency [Hz] for the selected nominal speed
export const flashHz = (spec, rpm) => (spec.ref ? (spec.ref.n * rpm) / 60 : 0);


// The screen refresh rate from the measured frame interval: it snaps to common values (60, 120, 144 …), otherwise it is rounded.
export const COMMON_HZ = [24, 25, 30, 48, 50, 60, 72, 75, 90, 100, 120, 144, 165, 180, 240, 360];
export function snapHz(x) {
  if (!(x > 20 && x < 500)) return null;
  let best = x, bd = Infinity;
  for (const h of COMMON_HZ) { const d = Math.abs(h - x) / h; if (d < bd) { bd = d; best = h; } }
  return bd < 0.04 ? best : Math.round(x);
}
