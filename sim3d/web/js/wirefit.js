// The headshell leads with clips seated on the real pins of the mounted cartridge.
//
// A headshell with `physics.wiresFollowPins: true` has four leads (tube) in the group `wires`; each has either a clip
// (a colored sleeve = a cylinder with the x axis in the same color, possibly with a metal end `mat: "gold"` at the same (y, z)),
// or the lead is bare (Cobra, Graviton) and starts directly at the pin. The positions in the file apply to the original cartridge.
// When rendering, the whole clip (the sleeve + the end + the start of the lead) is shifted so that its front end reaches
// `physics.wireClipOverlap` mm (1.5 by default) onto the rear end of the corresponding cartridge pin; the pin is determined by the side
// (the sign of y) and the height (upper/lower) - like the original clip. The cartridge pins = gold cylinders with the x axis in the group `body`.
// A pure function without THREE - it returns a copy of the headshell model, the inputs are not changed.

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const isX = (p) => p && p.type === 'cylinder' && p.axis === 'x' && Array.isArray(p.at);
const isGoldPin = (p) => isX(p) && p.mat === 'gold';
// a cartridge pin = a thin gold cylinder with the x axis off the symmetry plane (y ≠ 0) - it excludes the gold parts of the coil housing
const isCartPin = (p) => isGoldPin(p) && Math.abs(p.at[1]) > 0.5 && (p.r || 0) <= 0.8 && (p.h || 0) >= 2.5;
const near = (a, b) => Math.abs(a - b) < 1e-3;
const r3 = (v) => +v.toFixed(3);
const WEIGHTS = [1, 1, 0.5];                                       // how far from the clip the lead moves together with it (the share of the shift)

// the cartridge pins in headshell coordinates: [{ x (center), xb (rear end), y, z, r }]
export function cartridgePins(headshell, cartridge) {
  const hp = headshell.physics, out = [];
  for (const part of (cartridge.groups?.body || [])) {
    if (!isCartPin(part)) continue;
    out.push({ x: hp.holeX + part.at[0], xb: hp.holeX + part.at[0] - (part.h || 0) / 2, y: part.at[1], z: hp.mountingFaceZ + part.at[2], r: part.r || 0.5 });
  }
  return out;
}

export function fitWires(headshell, cartridge) {
  const hp = headshell?.physics;
  if (!hp?.wiresFollowPins || !headshell.groups?.wires || !cartridge) return headshell;
  const pins = cartridgePins(headshell, cartridge);
  if (pins.length !== 4) return headshell;                                  // a cartridge without four pins (Grado, Lyra) - the original layout is kept
  const overlap = isNum(hp.wireClipOverlap) ? hp.wireClipOverlap : 1.5;
  const copy = JSON.parse(JSON.stringify(headshell));
  const W = copy.groups.wires;
  const tubes = W.filter((p) => p.type === 'tube' && p.mat !== 'rubber' && Array.isArray(p.points) && p.points.length >= 3);
  if (tubes.length !== 4) return headshell;

  // the description of each lead: the clip (the sleeve + the ends), the lead end at the clip, the reference position (y, z)
  const leads = tubes.map((t) => {
    const sleeve = W.find((p) => isX(p) && !isGoldPin(p) && p.mat === t.mat) || null;
    const pts = t.points, last = pts.length - 1;
    let e = 0;
    if (sleeve) {
      const d = (q) => Math.hypot(q[0] - sleeve.at[0], q[1] - sleeve.at[1], q[2] - sleeve.at[2]);
      e = d(pts[last]) < d(pts[0]) ? last : 0;
    }
    const y = sleeve ? sleeve.at[1] : pts[e][1], z = sleeve ? sleeve.at[2] : pts[e][2];
    const parts = sleeve ? [sleeve, ...W.filter((p) => isGoldPin(p) && near(p.at[1], y) && near(p.at[2], z))] : [];
    const front = parts.length ? Math.max(...parts.map((p) => p.at[0] + (p.h || 0) / 2)) : pts[e][0];
    return { t, e, y, z, parts, front };
  });
  // the target pin: the same side and the same height order (upper / lower) as the original clip; the order is determined before any shift
  const targets = leads.map((L) => {
    const sideLeads = leads.filter((q) => Math.sign(q.y) === Math.sign(L.y)).sort((a, b) => b.z - a.z);
    const sidePins = pins.filter((q) => Math.sign(q.y) === Math.sign(L.y)).sort((a, b) => b.z - a.z);
    return sidePins.length === sideLeads.length ? sidePins[sideLeads.indexOf(L)] : null;
  });
  if (targets.some((t) => !t)) return headshell;
  leads.forEach((L, i) => {
    const pin = targets[i];
    const d = [pin.xb + overlap - L.front, pin.y - L.y, pin.z - L.z];
    for (const p of L.parts) p.at = p.at.map((v, k) => r3(v + d[k]));
    const pts = L.t.points, dir = L.e === 0 ? 1 : -1, last = pts.length - 1;
    WEIGHTS.forEach((w, k) => {
      const idx = L.e + dir * k;
      if (idx <= 0 && L.e !== 0) return;
      if (idx >= last && L.e === 0) return;                                  // the other end of the lead (in the headshell body) does not move
      if (idx < 0 || idx > last) return;
      pts[idx] = pts[idx].map((v, c) => r3(v + w * d[c]));
    });
  });
  return copy;
}
