// Platter mat, puck/clamp, record format and plinth - data and calculations without the DOM (tested in Node: tests/accessories.test.mjs).
//
// Vertical coordinates: the record (its top surface) is always at z = 0 in 3D and the physics computes the arm height relative to it. The mat changes how high the record is
// above the platter: a thicker mat = the platter (and the whole chassis) is lower relative to the record, so the arm is lower relative to it too. Hence:
//   pillar_eff = pillar − (t_now − t_base)      t_base = the mat for which the parameter `pillar` was determined (from the calibrator; otherwise the original)
//   dz3d = −(t_now − t_original)                  the shift of the chassis in 3D relative to the shape that is drawn in the model with the original mat
// The record thickness acts the same as the mat thickness: a thicker record = its surface is higher, so the arm is lower relative to it:
//   pillar_eff = pillar − (t_now − t_base) − (t_record − REF_RECORD_MM)
// A corrective shim between the headshell and the cartridge (WallyTools etc.) lowers the stylus by its thickness and tilts the cartridge by its angle (physics.js: shimT, shimAngle).

// ---------------------------------------------------------------- record formats
// R = record radius, rOut/rIn = the outermost and innermost modulated groove (typical values; pressing plants differ), labelR = the label.
import { t as tl } from './i18n.js';
export const LP_FORMATS = {
  lp12: { id: 'lp12', label: '12″ LP (30 cm)', R: 150.8, rOut: 146.05, rIn: 60.325, labelR: 50, testBands: true, title: 'LP' },
  lp10: { id: 'lp10', label: tl('10″ (25 cm) - for fun'), R: 127.0, rOut: 120.65, rIn: 57.15, labelR: 48, testBands: false, title: '10″' },
  lp7: { id: 'lp7', label: tl('7″ (single, 45 rpm) - for fun'), R: 88.9, rOut: 83.0, rIn: 53.0, labelR: 46, testBands: false, title: '45' },
};
export const lpFormat = (id) => LP_FORMATS[id] || LP_FORMATS.lp12;

// Record marks on the record (dashed circles when the layer “TAE and LP” is on): where the recording starts and ends
export const MARK_COLORS = { lp12: '#ffffff', lp10: '#ffc24d', lp7: '#5fe0ff' };
export function recordMarks(mode) {
  if (mode === 'off') return [];
  const ids = mode === 'all' ? ['lp12', 'lp10', 'lp7'] : ['lp12'];
  const out = [];
  for (const id of ids) {
    const f = LP_FORMATS[id];
    for (const [r, kind] of [[f.rOut, 'start'], [f.rIn, 'end']]) out.push({ id, r, kind, dashes: Math.max(8, Math.round((2 * Math.PI * r) / 7)), color: MARK_COLORS[id] });
  }
  return out;
}

// ---------------------------------------------------------------- platter mat
export const MATS = [
  { id: 'stock', label: tl('original (per model)'), t: null, color: null },
  { id: 'hexmat', label: tl('Hexmat Eclipse (≈ 3 mm)'), t: 3.0, color: '#1b1c1f' },
  { id: 'felt', label: tl('felt (typical, 3 mm)'), t: 3.0, color: '#6b6f77' },
  { id: 'cork', label: tl('cork (typical, 3 mm)'), t: 3.0, color: '#a77b47' },
  { id: 'rubber', label: tl('rubber (typical, 2 mm)'), t: 2.0, color: '#141416' },
  { id: 'custom', label: tl('custom (thickness below)'), t: null, color: '#3a3d44' },
];
export const MAT_MAX_MM = 15;
export const matKind = (id) => MATS.find((m) => m.id === id) || MATS[0];

// sel = { on, kind, t, fixed } (t = the thickness of a custom mat); stockT = the thickness of the model's original mat [mm]
// fixed = the original mat is part of the platter (e.g. Pro-Ject Signature 12, 1 mm): it cannot be removed, other mats lie on top of it.
export function matThickness(sel, stockT) {
  if (sel.fixed) return stockT + extraMatThickness(sel);
  if (!sel.on) return 0;
  const k = matKind(sel.kind);
  if (k.id === 'stock') return stockT;
  if (k.id === 'custom') return clampNum(sel.t, 0, MAT_MAX_MM, stockT);
  return k.t;
}
// the additional mat on top of the fixed platter mat (0 if “original” = nothing extra is selected)
export function extraMatThickness(sel) {
  if (!sel.on) return 0;
  const k = matKind(sel.kind);
  if (k.id === 'stock') return 0;
  if (k.id === 'custom') return clampNum(sel.t, 0, MAT_MAX_MM, 0);
  return k.t;
}
const clampNum = (v, lo, hi, dflt) => (Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : dflt);

// the change of the arm height relative to the record caused by the mat (positive = thicker than the base); subtracted from `pillar`
export const pillarDelta = (sel, stockT, baseT = stockT) => matThickness(sel, stockT) - baseT;
// the shift of the chassis in 3D (negative = the chassis is lower when the mat is thicker than the original)
export const chassisDz = (sel, stockT) => stockT - matThickness(sel, stockT);

// ---------------------------------------------------------------- record thickness (weight)
// The weight is given for a 12″ LP. What matters is the thickness in the grooved area (the edge and the label are thicker). An estimate from measurements and tables (see the README):
// 120 g ≈ 1.2 mm, 140 g ≈ 1.4 mm, 180 g ≈ 1.8 mm, 200 g ≈ 2.0 mm → 0.01 mm per gram. Real pressing differs by ±0.1-0.3 mm.
export const RECORD_WEIGHTS = [120, 140, 160, 180, 200];       // the weight of a 12″ record [g]
export const MM_PER_GRAM = 0.01;
export const REF_RECORD_MM = 2.0;                                // at this record thickness (the test LP, 200 g) `pillar` = 0 is the levelled arm and the 3D model as drawn
export const RECORD_T_MIN = 0.6, RECORD_T_MAX = 3.0;
const fmtArea = (id) => (LP_FORMATS[id] || LP_FORMATS.lp12).R ** 2 / LP_FORMATS.lp12.R ** 2;

// sel = { w (the weight of a 12″ record [g] or 'custom'), t (a custom thickness [mm]) } → the thickness in the grooved area [mm]
export function recordThickness(sel) {
  if (sel?.w === 'custom') return clampNum(sel.t, RECORD_T_MIN, RECORD_T_MAX, REF_RECORD_MM);
  return Math.round((Number(sel?.w) || 200) * MM_PER_GRAM * 100) / 100;
}
// the corresponding weight of a record of the given format (the same thickness → the weight grows with the area), rounded to 5 g
export const recordWeightFor = (fmtId, thicknessMm) => Math.round((thicknessMm / MM_PER_GRAM) * fmtArea(fmtId) / 5) * 5;
// the change of the arm height relative to the record compared with the reference record (positive = the record is thicker, its surface is higher); subtracted from `pillar`
export const recordDelta = (sel, baseT = REF_RECORD_MM) => recordThickness(sel) - baseT;

// ---------------------------------------------------------------- corrective shim between the headshell and the cartridge
// WallyTools Corrective Shim: a resin wedge, a correction angle of +3 to −10° only in the SRA/VTA axis (front-back); a negative number = the same direction as if the arm were lowered.
// The manufacturer does not state the thickness - the user enters it (typically 0.5-2 mm). Only the cartridge geometry changes, the tracking force and the overhang do not.
export const SHIM_ANGLE_MIN = -10, SHIM_ANGLE_MAX = 3, SHIM_T_MIN = 0, SHIM_T_MAX = 5;
export const SHIM_AZ_MIN = -3, SHIM_AZ_MAX = 3;                  // the sideways tilt (azimuth) [°]; + = the azimuth increases by this angle
export const SHIM_L = 24, SHIM_W = 17;                          // the wedge dimensions [mm], if the cartridge model has no `mount.length` / `mount.width`
// the wedge area = the top surface of the cartridge (from the model), 0.4 mm smaller so that the wedge does not stick out beyond the body
export const shimFootprint = (mount) => ({ len: Math.max(8, (mount?.length > 0 ? mount.length : SHIM_L) - 0.4), wid: Math.max(8, (mount?.width > 0 ? mount.width : SHIM_W) - 0.4) });
// a wedge with the angle α (front-back) and γ (sideways) has the thickness t − (L/2)·tan α − (W/2)·tan γ at its thinner edge; it cannot be negative
export const shimMinThickness = (angleDeg, azDeg = 0, fp = { len: SHIM_L, wid: SHIM_W }) => {
  const tg = (d) => Math.abs(Math.tan((d * Math.PI) / 180));
  return (fp.len / 2) * tg(angleDeg) + (fp.wid / 2) * tg(azDeg);
};
export const DEFAULT_SHIM = { on: false, angle: 0, az: 0, t: 1.0 };
// mount = the physics.mount of the cartridge (the wedge dimensions)
export function shimParams(sel, mount) {
  if (!sel?.on) return { shimT: 0, shimAngle: 0, shimAz: 0 };
  const shimAngle = clampNum(sel.angle, SHIM_ANGLE_MIN, SHIM_ANGLE_MAX, 0), shimAz = clampNum(sel.az, SHIM_AZ_MIN, SHIM_AZ_MAX, 0);
  return { shimT: Math.max(clampNum(sel.t, SHIM_T_MIN, SHIM_T_MAX, DEFAULT_SHIM.t), shimMinThickness(shimAngle, shimAz, shimFootprint(mount))), shimAngle, shimAz };
}

// ---------------------------------------------------------------- puck / clamp (appearance only for now; the influence on the sound will come later)
export const PUCKS = [
  { id: 'model', label: tl('original (per model)@@m.'), g: null, d: null, h: null, color: null },
  { id: 'puck', label: tl('puck (typical, 300 g)'), g: 300, d: 80, h: 22, color: '#b9bdc6', metal: 0.9 },
  { id: 'heavy', label: tl('heavy puck (typical, 600 g)'), g: 600, d: 84, h: 30, color: '#c9a36a', metal: 0.9 },
  { id: 'clamp', label: tl('threaded clamp (typical, 450 g)'), g: 450, d: 62, h: 36, color: '#2a2c31', metal: 0.7, knob: true },
  { id: 'custom', label: tl('custom (weight, dimensions below)'), g: 300, d: 80, h: 22, color: '#9aa0ab', metal: 0.85 },
];
export const puckKind = (id) => PUCKS.find((p) => p.id === id) || PUCKS[0];
// sel = { kind, g, d, h }; returns the dimensions and the weight that are used (model → null, the model draws it)
export function puckSpec(sel) {
  const k = puckKind(sel.kind);
  if (k.id === 'model') return null;
  if (k.id === 'custom') return { ...k, g: clampNum(sel.g, 0, 3000, k.g), d: clampNum(sel.d, 30, 140, k.d), h: clampNum(sel.h, 5, 80, k.h) };
  return { ...k };
}

// ---------------------------------------------------------------- plinths (accessory models with the role "platform")
// height = the plinth height [mm] (the chassis is that much higher above the shelf); isolation = { points: [{ hz, transmissibility_pct?, db }], source }
export const platformHeight = (m) => (m?.physics?.height > 0 ? m.physics.height : 0);

// The damping of the plinth from a published table (linear interpolation in dB vs log f); null outside the table
export function isolationDb(points, hz) {
  const p = (points || []).filter((x) => Number.isFinite(x.hz) && Number.isFinite(x.db)).sort((a, b) => a.hz - b.hz);
  if (p.length < 2 || hz < p[0].hz || hz > p[p.length - 1].hz) return null;
  for (let i = 1; i < p.length; i++) {
    if (hz <= p[i].hz) {
      const k = (Math.log(hz) - Math.log(p[i - 1].hz)) / (Math.log(p[i].hz) - Math.log(p[i - 1].hz));
      return p[i - 1].db + k * (p[i].db - p[i - 1].db);
    }
  }
  return null;
}
