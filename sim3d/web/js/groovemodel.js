// A quasi-static model of the stylus in a modulated groove (without the DOM - it can be tested in Node).
//
// The section planes: y towards the record edge, z up (µm), the origin = the bottom of the unmodulated groove.
// The wall displacements along the inward normal: cL = d_L (the left channel = the inner wall), cR = −d_R (the outer wall),
// so a signal in both channels in phase (mono) moves the groove sideways and out of phase vertically.
import { tracedDisp, wallDisp } from './signals.js';

const S2 = Math.SQRT1_2;

// The components for the right wall expressed along its inward normal.
export const inwardComps = (comps) => (comps.sampled ? comps.inward : comps.map((c) => ({ ...c, aR: -c.aR })));

/**
 * The equilibrium of the stylus for the given wall displacements.
 * f: { vtf [mN], H [mN], ks [mN/µm] }
 * Returns the position (y,z) of the stylus “apex”, the forces on the walls and the gaps when contact is lost. */
export function equilibrium(cL, cR, f) {
  const { vtf, H, ks } = f;
  let y = S2 * (cL - cR), z = S2 * (cL + cR);
  let NL = S2 * (vtf + ks * z + H + ks * y);
  let NR = S2 * (vtf + ks * z - H - ks * y);
  let lost = null;
  if (NR < 0 && NL >= 0) {                    // the right wall runs away: the stylus rests only on the left one (and climbs it)
    const k = (vtf - H) / ks;                 // y − z = k
    y = (k + cL / S2) / 2; z = (cL / S2 - k) / 2;
    NL = (vtf + ks * z) / S2; NR = 0; lost = 'R';
  } else if (NL < 0 && NR >= 0) {
    const k = -(vtf + H) / ks;                // y + z = k
    z = (k + cR / S2) / 2; y = k - z;
    NR = (vtf + ks * z) / S2; NL = 0; lost = 'L';
  }
  if ((NL < 0 && NR <= 0) || (NR < 0 && NL <= 0)) {   // neither wall holds the stylus: it is in the air
    y = -H / ks; z = -vtf / ks; NL = 0; NR = 0; lost = 'LR';
  }
  const gapL = Math.max(0, S2 * (y + z) - cL), gapR = Math.max(0, S2 * (z - y) - cR);
  return { y, z, NL: Math.max(0, NL), NR: Math.max(0, NR), lost, gapL: lost && lost.includes('L') ? gapL : 0, gapR: lost && lost.includes('R') ? gapR : 0, cLeff: S2 * (y + z), cReff: S2 * (z - y) };
}

/**
 * The state at the time t. cfg: { comps, compsIn, V [mm/s], rScan [µm], uTae: {L,R} [µm against the groove travel direction], vtf, H, ks } */
export function stateAt(cfg, t) {
  const v = cfg.V * 1000;
  const tL = t + cfg.uTae.L / v, tR = t + cfg.uTae.R / v;
  const trL = tracedDisp(cfg.comps, tL, 'L', cfg.V, cfg.rScan);
  const trR = tracedDisp(cfg.compsIn, tR, 'R', cfg.V, cfg.rScan);
  const eq = equilibrium(trL.d, trR.d, cfg);
  return { ...eq, cL: trL.d, cR: trR.d, uL: cfg.uTae.L + trL.u, uR: cfg.uTae.R + trR.u, tL, tR };
}

// The wall displacement along the inward normal at the place u [µm from the stylus axis against the groove travel direction].
export function wallAt(cfg, ch, t, u) {
  const d = wallDisp(ch === 'L' ? cfg.comps : cfg.compsIn, t + u / (cfg.V * 1000));
  return d[ch];
}

// Builds the configuration from the result of physics.solve().
export function makeConfig(comps, sol, params) {
  const w = Math.abs(sol.contactR[0] - sol.contactL[0]);
  const half = (w / 2) * Math.tan((sol.tae * Math.PI) / 180);
  // δ > 0: the contact on the outer (right) wall is closer to the pivot (against the travel)
  return { comps, compsIn: inwardComps(comps), V: sol.V, rScan: params.rScan, uTae: { L: -half, R: half }, vtf: sol.vtf_mN, H: sol.forces.H, ks: sol.ks, width: w };
}
