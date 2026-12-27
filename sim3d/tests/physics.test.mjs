// Run: node --test tests/
import test from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../web/js/physics.js';

const close = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg || ''} ${a} ≠ ${b} (±${tol})`);
const base = () => P.defaultParams();
const flat = () => ({ ...base(), vtf: 2.0, compliance: 0.0001, sraDesign: 90 });   // without the cantilever deflection and the SRA tilt

test('the standard geometries match vsa/geometry.py', () => {
  const b = P.presetGeometry(304.8, 'baerwald');
  close(b.d, 291.4166089981832, 1e-9); close(b.beta, 17.854117880303754, 1e-9);
  const s = P.presetGeometry(304.8, 'stevenson');
  close(s.d, 292.95201825554983, 1e-9); close(s.beta, 16.950393828288323, 1e-9);
  close(P.taeDeg(96.15, 304.8, 291.6, 18), -1.0199234112013755, 1e-9);
  close(P.taeDeg(146.05, 304.8, 291.4166089981832, 17.854117880303754), 1.3665454513077755, 1e-9);
  const n = P.nullRadii(304.8, 291.6, 18);
  close(n[0], 62.581878885654135, 1e-9); close(n[1], 125.7948808853138, 1e-9);
});

test('the cartridge shift in the headshell as in vsa/geometry.py', () => {
  const a = P.shiftCartridge(304.8, 291.6, 18, 3);
  close(a.L, 307.6545662866075, 1e-9); close(a.beta, 17.827351208371983, 1e-9);
});

test('the 3D kinematics gives the same tangential error as the formula δ(r)', () => {
  const p = flat();
  for (const r of [60.5, 80, 96.15, 120, 146]) {
    const s = P.solve(p, { r });
    close(s.tae, P.taeDeg(r, p.L, p.d, p.beta), 0.004, `r=${r}`);
    close(s.arm.tip[2], 0, 1e-6, 'the stylus on the record');
    close(s.azimuth, 0, 0.002, 'azimut');
    close(s.sra, 90, 0.01, 'SRA');
  }
});

test('3D kinematics with a shift, a rotation and another axis-spindle distance', () => {
  const p = { ...flat(), shift: 2, d: 293.0, beta: 17.2 };
  const g = P.shiftCartridge(p.L, p.d, p.beta, p.shift);
  const s = P.solve(p, { r: 100 });
  close(s.tae, P.taeDeg(100, g.L, g.d, g.beta), 0.01);
  close(s.Leff, g.L, 0.01);
});

test('overhang: entering the overhang sets the cartridge shift and back (d and β stay)', () => {
  for (const [d, beta, oh] of [[291.6, 18, 13.2], [293, 18, 12.8], [292, 17.8, 13.8], [290, 18.4, 11]]) {
    const p = { ...base(), d, beta, shift: P.shiftForOverhang(base().L, d, beta, oh) };
    close(P.overhangOf(p), oh, 1e-9, `d=${d}`);
    assert.equal(P.effectiveGeometry(p).d, d);
  }
  close(P.shiftForOverhang(304.8, 291.6, 18, 13.2), 0, 1e-9, 'manufacturer = no shift');
  assert.ok(Number.isNaN(P.shiftForOverhang(304.8, 291.6, 18, -400)), 'impossible overhang');
});

test('real d = 293 mm and the overhang ≈ 12.8 mm: δ(101.3 mm) ≈ −1.1…−1.2° (not −1.7° as with L = 304.8)', () => {
  const none = { ...base(), d: 293, beta: 18, shift: 0 };
  close(P.taeDeg(101.3, none.L, none.d, none.beta), -1.72, 0.02, 'no shift');
  const p = { ...none, shift: P.shiftForOverhang(none.L, 293, 18, 12.8) };
  const g = P.effectiveGeometry(p);
  close(P.taeDeg(101.3, g.L, g.d, g.beta), -1.12, 0.02, 'with a shift');
  // decreasing d by 0.5 mm with an unchanged cartridge lowers |δ| by ≈ 0.28°
  const back = { ...p, d: 292.5 };
  const gb = P.effectiveGeometry(back);
  close(Math.abs(P.taeDeg(101.3, g.L, g.d, g.beta)) - Math.abs(P.taeDeg(101.3, gb.L, gb.d, gb.beta)), 0.28, 0.03, 'sensitivity to d');
});

test('without anti-skating the groove pushes the stylus to the edge (the inner wall loaded more)', () => {
  const s = P.solve({ ...base(), asOn: 0 });
  assert.ok(s.forces.H > 1.5 && s.forces.H < 4.5, 'H=' + s.forces.H);
  assert.ok(s.Ni > s.No);
  assert.ok(s.trackL > s.trackR, 'the right channel (the outer wall) fails sooner');
  close((s.Ni + s.No) / Math.SQRT2, s.vtf_mN, 1e-9, 'vertical balance');
  close((s.Ni - s.No) / Math.SQRT2, s.forces.H, 1e-9, 'horizontal balance');
});

test('a strong anti-skating reverses the imbalance', () => {
  const s = P.solve({ ...base(), asLevel: 2.0 });
  assert.ok(s.forces.H < 0 && s.No > s.Ni);
});

test('azimuth: the headshell screw changes only the azimuth, +1 = the top toward the edge', () => {
  const p = flat();
  const a = P.solve(p), b = P.solve({ ...p, hsAzimuth: 1 });
  close(b.azimuth - a.azimuth, 1, 0.01);
  close(b.sra - a.sra, 0, 0.025);   // a small remainder from the tangential error (≈1°)
});

test('tube rotation: ≈95 % into azimuth and ≈31 % into SRA (as in the calibrator README)', () => {
  const p = flat();
  const a = P.solve(p), b = P.solve({ ...p, tubeRoll: 1 });
  close(b.azimuth - a.azimuth, Math.cos(18 * P.DEG), 0.03);
  close(b.sra - a.sra, -Math.sin(18 * P.DEG), 0.03);
});

test('raising the post increases both SRA and VTA and slightly changes the azimuth', () => {
  const p = flat();
  const a = P.solve(p), b = P.solve({ ...p, pillar: 5.32 });
  close(b.sra - a.sra, 1.0 * Math.cos(18 * P.DEG), 0.07, 'SRA');
  close(b.vta - a.vta, b.sra - a.sra, 0.03, 'VTA');
  assert.ok(Math.abs(b.azimuth - a.azimuth) > 0.2 && Math.abs(b.azimuth - a.azimuth) < 0.4);
});

test('a larger tracking force bends the cantilever: both VTA and SRA drop by ΔF·C/ℓ', () => {
  const p = base();
  const a = P.solve(p), b = P.solve({ ...p, vtf: p.vtf + 0.2 });
  const expected = Math.atan((0.2 * P.GRAV * p.compliance / 1000) / p.cantileverLen) / P.DEG;
  close(a.sra - b.sra, expected, 0.02);
  close(a.vta - b.vta, expected, 0.03);
});

test('tilting the chassis: a unipivot keeps the vertical → an azimuth error appears; a fixed bearing does not', () => {
  const p = flat();
  const free = P.solve({ ...p, tiltLR: 1 }), fixed = P.solve({ ...p, tiltLR: 1, kappa: 0 });
  assert.ok(Math.abs(free.azimuth) > 0.5 && Math.abs(free.azimuth) < 1.01, 'az=' + free.azimuth);
  close(fixed.azimuth, 0, 0.01);
});

test('the platter tilt relative to the pivot: changes azimuth/SRA, independently of the unipivot', () => {
  const p = flat();
  const s = P.solve({ ...p, platterTiltLR: 0.5 });
  assert.ok(Math.hypot(s.azimuth, s.sra - 90) > 0.4);
  close(s.arm.tip[0] * s.n[0] + s.arm.tip[1] * s.n[1] + s.arm.tip[2] * s.n[2], 0, 1e-6);
});

test('the resonance and the Hertz contact within reasonable limits', () => {
  close(P.resonanceHz(30.3, 10), 9.14, 0.01);
  const h = P.hertz(14, 2.5, 75);
  assert.ok(h.a > 6 && h.a < 13 && h.b > 0.7 && h.b < 1.6 && h.p > 400 && h.p < 1100, JSON.stringify(h));
});

test('the stylus in the groove: it touches both walls, not the bottom; the azimuth shifts the contact points', () => {
  const prof = P.stylusFrontProfile({});
  const s0 = P.seatProfile(prof, 0);
  close(s0.contactL[0], -s0.contactR[0], 0.2);
  close(s0.contactR[1], P.CONTACT_S / Math.SQRT2, 1.0);
  assert.ok(Math.min(...s0.pts.map((q) => q[1])) > 2, 'the groove bottom free');
  const s2 = P.seatProfile(prof, 2);
  assert.ok(s2.contactR[1] > s2.contactL[1] + 1, 'the top toward the edge → the right face “rolls” higher up the wall, the left lower');
});

test('a lateral modulation shifts the stylus sideways, a vertical one upward', () => {
  const prof = P.stylusFrontProfile({});
  const m = P.seatProfile(prof, 0, 7, -7), z = P.seatProfile(prof, 0, 7, 7);
  const ref = P.seatProfile(prof, 0);
  close(m.ty - ref.ty, 7 * Math.SQRT2, 1e-9); close(m.tz - ref.tz, 0, 1e-9);
  close(z.tz - ref.tz, 7 * Math.SQRT2, 1e-9); close(z.ty - ref.ty, 0, 1e-9);
});

test('anti-skate: the roller position 1 → 3 raises the force continuously, without the weight it is zero', () => {
  const f = (o) => P.solve({ ...base(), ...o }).forces.antiskate;
  const v = [1, 1.5, 2, 2.5, 3].map((asPos) => f({ asPos }));
  for (let i = 1; i < v.length; i++) assert.ok(v[i] > v[i - 1], String(v));
  close(v[2] / v[4], 15.5 / 21.5, 1e-9);
  close(f({ asPos: 9 }), v[4], 1e-9, 'beyond the rod it is clipped');
  close(f({ asOn: 0 }), 0, 1e-9);
  const g = [11.5, 16, 22];
  assert.deepEqual([1, 1.5, 3].map((x) => P.asByGroove(x, g)), [11.5, 13.75, 22]);
});

test('the standard geometries have a zero zenith at their null points', () => {
  for (const [id, pr] of Object.entries(P.ALIGN_PRESETS)) {
    if (!pr.nulls) continue;
    for (const L of [222, 239, 304.8]) {
      const g = P.presetGeometry(L, id);
      for (const r of pr.nulls) close(P.taeDeg(r, L, g.d, g.beta), 0, 1e-9, `${id} L=${L} r=${r}`);
    }
  }
  // the Löfgren B has the inner null point farther from the center than the Baerwald, the Stevenson closer; the DIN variants are shifted inward
  const n = (id) => P.ALIGN_PRESETS[id].nulls;
  assert.ok(n('stevenson')[0] < n('baerwald_din')[0] && n('baerwald_din')[0] < n('baerwald')[0] && n('baerwald')[0] < n('lofgren_b')[0]);
  assert.ok(n('baerwald_din')[0] < n('baerwald')[0] && n('lofgren_b_din')[0] < n('lofgren_b')[0]);
});

test('reference zenith curve: the manufacturer by default, the choice of a standard geometry, “all” and an invalid id', () => {
  const L = 239;
  try {
    P.setManufacturer({ name: 'Test', d: 222.0, beta: 22.5 }, L);
    P.setReference('project');
    close(P.refGeometry(L).d, 222.0, 1e-12); assert.equal(P.refName(), 'Test');
    P.setReference('lofgren_b');
    const g = P.presetGeometry(L, 'lofgren_b');
    close(P.refGeometry(L).beta, g.beta, 1e-12); assert.equal(P.refName(), 'Löfgren B');
    P.setReference('all');
    assert.equal(P.REF.id, 'all'); close(P.refGeometry(L).d, 222.0, 1e-12);       // “all” draws only the graph; elsewhere the manufacturer applies
    P.setReference('does not exist'); assert.equal(P.REF.id, 'project');
  } finally { P.setReference('project'); }
});

test('Hertz: the elliptical contact agrees with the exact solution (elliptic integrals) and with the literature for a spherical stylus', () => {
  // the exact solution (K, E) for N = 14.1 mN per wall, E* = 3.57 GPa: Umami 2.5 × 75 µm → a = 9.02, b = 1.02 µm, p0 = 735 MPa
  const u = P.hertz(14.1, 2.5, 75);
  assert.ok(Math.abs(u.p - 735.1) / 735.1 < 0.01, `p=${u.p}`);
  assert.ok(Math.abs(u.a - 9.02) < 0.2 && Math.abs(u.b - 1.02) < 0.05);
  const e = P.hertz(14.1, 8, 18);                                  // a classic elliptical stylus: exactly 634 MPa
  assert.ok(Math.abs(e.p - 634.0) / 634.0 < 0.01, `p=${e.p}`);
  // a spherical stylus 17.8 µm at 2 g (14 mN per wall): the peak pressure ≈ 468 MPa, the mean 2/3 → ≈ 312 MPa ≈ 4.5·10⁴ psi (Bastiaans 1967: 4.8·10⁴ psi)
  const s = P.hertz(14.1, 17.8, 17.8);
  assert.ok(Math.abs(s.p - 468.3) / 468.3 < 0.01 && Math.abs((2 / 3) * s.p * 145.038 - 4.5e4) < 1.5e3);
});

// ---------- linear tracking arm (Technics SL-DL1) ----------
const lin = (extra = {}) => ({ ...flat(), linear: true, L: 105, d: 105, beta: 0, ...extra });

test('linear arm: overhang 0 → zero tangential error over the whole range, the stylus on the record, the carriage follows the radius', () => {
  P.setLinear(true);
  try {
    const p = lin();
    for (const r of [60, 80, 96, 120, 146]) {
      const s = P.solve(p, { r });
      close(s.tae, 0, 1e-6, `TAE r=${r}`);
      close(s.arm.tip[0], r, 1e-6, 'the stylus at the radius');
      close(s.arm.tip[2], 0, 1e-6, 'the stylus on the record');
      close(s.arm.P[0], r, 1e-6, 'the carriage is above the stylus');
      close(s.arm.P[1], 105, 1e-9, 'the carriage on the rail');
      close(s.azimuth, 0, 0.002, 'azimut');
      assert.equal(P.antiSkateForce_mN(p, r), 0, 'a linear arm has no skating');
      assert.equal(P.nullRadii(105, 105, 0), null, 'no null points');
    }
  } finally { P.setLinear(false); }
});

test('linear arm: an overhang ≠ 0 gives the error δ = asin(overhang / r) − β and the overhang is computed from d', () => {
  P.setLinear(true);
  try {
    const p = lin({ d: 103, beta: 0.3 });                        // the rail closer to the spindle → overhang +2 mm
    for (const r of [60, 100, 140]) {
      const want = Math.asin(2 / r) * 180 / Math.PI - 0.3;
      close(P.taeDeg(r, 105, 103, 0.3), want, 1e-9, `formula r=${r}`);
      close(P.solve(p, { r }).tae, want, 0.004, `3D r=${r}`);
    }
    close(P.shiftForOverhang(105, 103, 0, 0), -2, 1e-9, 'stylus shift for overhang 0 (d = 103)');
    close(P.shiftForOverhang(105, 105, 0, 0), 0, 1e-9, 'ideal: shift 0');
    const g = P.presetGeometry(105, 'baerwald');                  // linear arm: always the manufacturer's geometry
    close(g.overhang, 105 - g.d, 1e-9, 'overhang from the preset');
  } finally { P.setLinear(false); }
});

test('after the linear mode is turned off the standard (pivoted) geometries return', () => {
  P.setLinear(true); P.setLinear(false);
  const b = P.presetGeometry(304.8, 'baerwald');
  close(b.d, 291.4166089981832, 1e-9);
  assert.ok(P.nullRadii(304.8, 291.6, 18).length === 2);
});
