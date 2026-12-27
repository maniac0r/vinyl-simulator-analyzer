// Checking the models in models/**: the structure, the setup references and the consistency of the arm geometry. Run: node --test tests/
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as P from '../web/js/physics.js';

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '../models');
const models = [];
for (const cat of fs.readdirSync(root, { withFileTypes: true }).filter((d) => d.isDirectory())) {
  for (const f of fs.readdirSync(path.join(root, cat.name)).filter((x) => x.endsWith('.json'))) {
    const m = JSON.parse(fs.readFileSync(path.join(root, cat.name, f), 'utf8'));
    models.push({ ...m, _file: f, _dir: cat.name });
  }
}
const byCat = (c) => models.filter((m) => m.category === c);
const find = (c, id) => models.find((m) => m.category === c && m.id === id);
const close = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg || ''} ${a} ≠ ${b} (±${tol})`);

test('every model has a format, a category equal to the folder and an id equal to the file name', () => {
  assert.ok(models.length >= 15);
  for (const m of models) {
    assert.equal(m.format, 'vsa3d-model/1', m._file);
    assert.equal(m.category, m._dir, m._file);
    assert.equal(m.id + '.json', m._file);
    assert.ok(m.name, m._file);
  }
  const ids = models.map((m) => `${m.category}/${m.id}`);
  assert.equal(new Set(ids).size, ids.length, 'duplicate id');
});

test('setups refer to existing models of the right categories', () => {
  const setups = byCat('setup');
  assert.ok(setups.length >= 4);
  assert.equal(setups.filter((s) => s.default).length <= 1, true);
  for (const s of setups) {
    for (const [slot, id] of Object.entries(s.slots)) {
      if (id === 'none') { assert.ok(slot === 'psu' || slot === 'socket', `${s.id}: ${slot}`); continue; }
      const cat = slot === 'psu' || slot === 'socket' ? 'accessory' : slot;
      assert.ok(find(cat, id), `${s.id}: missing${cat}/${id}`);
    }
    for (const need of ['turntable', 'tonearm', 'headshell', 'cartridge']) assert.ok(s.slots[need], `${s.id}: ${need}`);
  }
});

test('arm geometry: the effective length, the overhang and the spindle-axis distance agree; the null points come out', () => {
  for (const a of byCat('tonearm').filter((m) => !m.physics.linear)) {
    const p = a.physics;
    const L = p.effLength, d = p.mountingDistance ?? p.manufacturer?.d;
    assert.ok(L > 200 && L < 320, a.id);
    if (p.overhang != null) close(L - d, p.overhang, 0.06, `${a.id} overhang`);
    const beta = p.manufacturer?.beta ?? p.offsetDeg;
    const n = P.nullRadii(L, d, beta);
    assert.ok(n && n[0] > 55 && n[0] < 70 && n[1] > 105 && n[1] < 130, `${a.id}: null points${n}`);
    for (const r of [60.3, 100, 146]) assert.ok(Math.abs(P.taeDeg(r, L, d, beta)) < 3, `${a.id}: TAE(${r})`);
  }
});

test('new setups: the arm bend, the stylus height and the stylus position are consistent', () => {
  for (const s of byCat('setup')) {
    const arm = find('tonearm', s.slots.tonearm), cart = find('cartridge', s.slots.cartridge), hs = find('headshell', s.slots.headshell), tt = find('turntable', s.slots.turntable);
    const ap = arm.physics, cp = cart.physics, hp = hs.physics;
    close(ap.collarToTip, hp.holeX + cp.mount.tip[0], 0.05, `${s.id} collar→stylus`);
    close(ap.collarZ, -hp.mountingFaceZ - cp.mount.tip[2], 0.2, `${s.id} collar height`);
    assert.ok(tt.physics.floorZ < tt.physics.deckZ, s.id);
    assert.ok(cp.stylus.r_scan_um > 0 && cp.stylus.r_side_um >= cp.stylus.r_scan_um, `${s.id} stylus`);
    assert.ok(['weight', 'dial', 'auto', 'none'].includes(ap.antiSkate?.mode ?? 'weight'), s.id);
    // the cantilever comes out of the cartridge body and ends at the stylus
    const sus = cp.suspension, tip = cp.mount.tip;
    close(Math.hypot(tip[0] - sus[0], tip[2] - sus[2]), cp.cantileverLen, 0.05, `${s.id} cantilever`);
    // arm tube: the first node in the arm, the last in the collar
    const nodes = ap.tube.nodes;
    assert.equal(nodes.at(-1).ref, 'collar', s.id);
    assert.ok(nodes.length >= 4, s.id);
    // lift: the piston is at a distance off the platter
    if (ap.liftPiston) {
      const az = (tt.physics.pivotAzimuthDeg ?? 27) * Math.PI / 180;
      const piv = [ap.mountingDistance * Math.cos(az), ap.mountingDistance * Math.sin(az)];
      assert.ok(Math.hypot(piv[0], piv[1]) - ap.liftPiston.radius > tt.physics.platterRadius - 1 || ap.liftPiston.radius < 80, `${s.id} piston`);
    }
  }
});

test('the owner\'s setup is flagged for the calibrator, the others are not', () => {
  const owners = byCat('setup').filter((s) => s.calibrator);
  assert.equal(owners.length, 1);
  assert.equal(owners[0].id, 'signature-12-hana');
});

test('cartridge styli: nude/bonded, the shape and the shank dimensions match the specification', () => {
  const cart = (id) => find('cartridge', id).physics.stylus;
  const dl = cart('denon-dl-110'), pick = cart('pro-ject-pick-it-mm-evo'), blk = cart('ortofon-2m-black');
  // Denon DL-110: nude special elliptical, a rectangular shank 0.1 × 0.2 mm (the width across the groove)
  assert.equal(dl.mounting, 'nude'); assert.equal(dl.type, 'elliptical');
  assert.equal(dl.shank_w_um, 200); assert.equal(dl.shank_d_um, 100);
  assert.ok(dl.shank_published && !dl.published);
  // Pick it MM EVO: bonded special elliptical 8/18 µm (≈ 0.3 × 0.7 mil)
  assert.equal(pick.mounting, 'bonded'); assert.equal(pick.type, 'elliptical');
  assert.equal(pick.r_scan_um, 8); assert.equal(pick.r_side_um, 18);
  assert.ok(pick.shank_len_um < 300, 'a bonded diamond is a small chip');
  // 2M Black: nude Shibata 6/50 µm (≈ 0.24 × 2.0 mil), a line contact
  assert.equal(blk.mounting, 'nude'); assert.equal(blk.form, 'shibata'); assert.equal(blk.type, 'microline');
  assert.equal(blk.r_scan_um, 6); assert.equal(blk.r_side_um, 50);
  for (const m of byCat('cartridge')) {
    const st = m.physics.stylus;
    if (st.mounting === undefined) continue;                        // Hana: no distinction
    assert.ok(['nude', 'bonded'].includes(st.mounting), m.id);
    assert.ok(st.shank_w_um >= st.shank_d_um && st.shank_len_um > 100, `${m.id} shank`);
    // nude: a long shank without a metal pin; bonded: a metal pin under the cantilever
    const pin = (m.groups.stylus || []).filter((p) => p.name === 'stylusPin');
    assert.equal(pin.length, st.mounting === 'bonded' ? 1 : 0, `${m.id} pin`);
    assert.ok(m.notes.includes(st.mounting === 'nude' ? 'nude' : 'bonded'), `${m.id} note`);
  }
  // 1 mil = 25.4 µm
  close(0.3 * 25.4, 8, 0.5, '0,3 mil'); close(0.7 * 25.4, 18, 0.5, '0,7 mil'); close(0.24 * 25.4, 6, 0.2, '0,24 mil'); close(2.0 * 25.4, 50, 1.5, '2,0 mil');
});

test('2M Red / Blue / Bronze: the stylus, nude/bonded and the data according to the Ortofon specification', () => {
  const m = (id) => find('cartridge', id).physics;
  const red = m('ortofon-2m-red'), blue = m('ortofon-2m-blue'), bronze = m('ortofon-2m-bronze'), black = m('ortofon-2m-black');
  // Red: bonded elliptical 8/18, 70 µm, 22 dB, 1.8 g, 20 µm/mN
  assert.equal(red.stylus.mounting, 'bonded'); assert.equal(red.stylus.type, 'elliptical');
  assert.deepEqual([red.stylus.r_scan_um, red.stylus.r_side_um], [8, 18]);
  assert.deepEqual([red.trackability_um, red.separation_db, red.vtfRec_g, red.compliance], [70, 22, 1.8, 20]);
  // Blue: nude elliptical, the same radii as the Red, 80 µm, 25 dB
  assert.equal(blue.stylus.mounting, 'nude'); assert.equal(blue.stylus.type, 'elliptical');
  assert.deepEqual([blue.stylus.r_scan_um, blue.stylus.r_side_um], [8, 18]);
  assert.deepEqual([blue.trackability_um, blue.separation_db, blue.vtfRec_g, blue.compliance], [80, 25, 1.8, 20]);
  // Bronze: nude Fine Line 8/40 (a line contact), 1.5 g, 22 µm/mN, 26 dB
  assert.equal(bronze.stylus.mounting, 'nude'); assert.equal(bronze.stylus.form, 'fine-line'); assert.equal(bronze.stylus.type, 'microline');
  assert.deepEqual([bronze.stylus.r_scan_um, bronze.stylus.r_side_um], [8, 40]);
  assert.deepEqual([bronze.trackability_um, bronze.separation_db, bronze.vtfRec_g, bronze.compliance], [80, 26, 1.5, 22]);
  // all the 2M have the same body: the weight 7.2 g, the stylus and hinge position, the tracking angle
  for (const c of [red, blue, bronze]) {
    assert.equal(c.mass_g, 7.2); assert.equal(c.vtaDeg, 20);
    assert.deepEqual(c.mount, black.mount); assert.deepEqual(c.suspension, black.suspension);
  }
  // the relative order of the radii: the Shibata is sharper along the groove but longer along the wall than the Fine Line and the elliptical
  assert.ok(black.stylus.r_side_um > bronze.stylus.r_side_um && bronze.stylus.r_side_um > blue.stylus.r_side_um);
  assert.ok(find('cartridge', 'ortofon-2m-red').groups.body.some((p) => p.mat === 'unit'), 'the colored stylus unit');
});

test('cartridge swap: every cartridge fits every headshell (the hole spacing, the shift in the slots, the height)', () => {
  for (const s of byCat('setup')) {
    const hs = find('headshell', s.slots.headshell).physics, own = find('cartridge', s.slots.cartridge).physics;
    for (const c of byCat('cartridge')) {
      const q = c.physics;
      if (q.mount.mountType !== hs.mountType) continue;                          // T4P (P-mount) and two-screw cartridges are not interchangeable
      if (!hs.mountType) assert.equal(q.mount.holeSpacing, hs.holeSpacing, `${s.id} + ${c.id}: the hole spacing`);     // the T4P has no hole spacing
      assert.ok(Math.abs(q.mount.tip[0] - own.mount.tip[0]) <= hs.slotTravel_mm, `${s.id} + ${c.id}: shift in the slot`);
      assert.ok(Math.abs(q.mount.tip[2] - own.mount.tip[2]) <= 3, `${s.id} + ${c.id}: the stylus height`);
      close(Math.hypot(q.mount.tip[0] - q.suspension[0], q.mount.tip[2] - q.suspension[2]), q.cantileverLen, 0.05, `${c.id} cantilever`);
    }
  }
});

test('gimbal arms: the frame in the yoke group with the pins of the horizontal axis, a unipivot does not have it', () => {
  const arms = byCat('tonearm');
  const gim = arms.filter((m) => m.physics.bearing === 'gimbal');
  assert.deepEqual(gim.map((m) => m.id).sort(), ['continuum-cobra', 'pro-ject-debut-evo-2-arm', 'pro-ject-xpression-iii-arm', 'rega-rb3000', 'technics-sl-1200g-arm', 'technics-sl-dl1-arm', 'wilson-benesch-graviton-ti']);
  for (const m of gim) {
    const y = [...(m.groups.yoke || []), ...(m.groups.frame || [])];            // the fixed outer frame (frame) + the inner frame rotated with the arm (yoke)
    assert.ok(y.length >= 5, `${m.id}: the gimbal frame`);
    assert.ok((m.groups.pivot || []).length >= 4, `${m.id}: the tube sleeve in the pivot`);
    assert.ok(m.specs['Bearing'] && /gimbal/i.test(m.specs['Bearing']), `${m.id}: the bearing description`);
    assert.ok(/gimbal/.test(m.notes), `${m.id}: a note about the gimbal`);
  }
  for (const m of arms.filter((m) => m.physics.bearing !== 'gimbal')) assert.ok(!(m.groups.yoke || []).length && !(m.groups.frame || []).length, `${m.id}: a unipivot has no yoke`);
});

test('Hana Umami Blue / Red / Black: the body dimensions according to the manufacturer\'s drawing and the distinct data of the variants', () => {
  const ids = ['hana-umami-blue', 'hana-umami-red', 'hana-umami-black'];
  for (const id of ids) {
    const m = find('cartridge', id);
    assert.ok(m, id);
    // the drawing: body 17.4 × 22.4, screw spacing 12.7, the stylus 7.9 mm in front of the screw axis
    assert.equal(m.physics.mount.width, 17.4); assert.equal(m.physics.mount.length, 22.4);
    assert.equal(m.physics.mount.holeSpacing, 12.7); assert.equal(m.physics.mount.tip[0], 7.9);
    const walls = m.groups.body.filter((p) => p.type === 'wall');
    assert.equal(walls.length, 2, `${id}: two walls`);
    for (const w of walls) {
      close(w.outer * 2, 17.4, 0.05, `${id} body width`);
      close(w.inner * 2, 8.1, 0.05, `${id} the gap for the insert`);
      assert.ok(w.facets.barrel && w.facets.barrel.R > 10, `${id} barrel`);
      close(w.top[w.top.length - 1][0], 11.4, 1e-6, `${id} front plane`);
    }
    assert.ok(m.groups.body.some((p) => p.type === 'mesh'), `${id}: the insert on the face`);
    // the top of the body is closed (a ceiling above the insert of the same material as the walls), not an open slot
    const cap = m.groups.body.find((p) => p.name === 'slotCap');
    assert.ok(cap && cap.mat === walls[0].mat, `${id}: strop`);
    close(cap.at[2] + cap.size[2] / 2, 0, 0.01, `${id} ceiling flush with the top`); close(cap.size[1], 8.1, 0.05, `${id} the ceiling covers the slot`);
    assert.ok(m.notes && m.sources.length >= 1, id);
  }
  const [blue, red, black] = ids.map((id) => find('cartridge', id).physics);
  assert.deepEqual([blue.mass_g, red.mass_g, black.mass_g], [10.8, 10.5, 11.3]);
  assert.deepEqual([black.stylus.r_scan_um, black.stylus.r_side_um], [2.5, 70]);
  // the Hana logo is only on the Blue (U + 10 kanji rectangles), the Red/Black do not have it (not verified)
  const logo = (id) => find('cartridge', id).groups.body.filter((p) => p.name === 'logoU' || p.name === 'logoKanji').length;
  assert.equal(logo('hana-umami-blue'), 12); assert.equal(logo('hana-umami-red'), 0); assert.equal(logo('hana-umami-black'), 0);
});

test('Ortofon 2M (Red / Blue / Bronze / Black) and Pick it MM EVO: the body and the stylus according to the Ortofon drawing and the dimension table', () => {
  // Ortofon: A 12.7 (spacing), B 18.5 (width), D1 24.0 (length without pins), D2 27.5 (with pins), E 9.5 (the stylus in front of the holes), F 18.0 (the stylus below the seating surface)
  for (const id of ['ortofon-2m-red', 'ortofon-2m-blue', 'ortofon-2m-bronze', 'ortofon-2m-black', 'pro-ject-pick-it-mm-evo']) {
    const m = find('cartridge', id), ph = m.physics, body = m.groups.body;
    assert.deepEqual([ph.mount.holeSpacing, ph.mount.width, ph.mount.length], [12.7, 18.5, 24.0], `${id} mount`);
    close(ph.mount.tip[0], 9.5, 1e-9, `${id} E`); close(ph.mount.tip[2], -18.0, 1e-9, `${id} F`);
    // top plate: thickness 3.0 mm, M2.5 holes at a spacing of 12.7 mm inside the outline
    const plate = body.find((p) => p.type === 'extrude');
    close(plate.depth, 3.0, 1e-9, `${id} plate`);
    const hy = plate.holes.map((h) => h.circle[1]).sort((a, b) => a - b);
    close(hy[1] - hy[0], 12.7, 1e-9, `${id} hole spacing`);
    for (const h of plate.holes) {
      assert.equal(h.circle[0], 0, `${id} holes at the middle of the length`); close(h.circle[2], 1.27, 0.05, `${id} M2,5`);
      const ys = plate.outline.map((q) => q[1]); assert.ok(Math.abs(h.circle[1]) + h.circle[2] < Math.max(...ys), `${id} hole in the outline`);
    }
    // body (meshes): length 24.0 and width 18.5; the bottom edge of the face is 0.8 mm above the stylus and the stylus is ≈ 0.94 mm behind it
    const vs = body.filter((p) => p.type === 'mesh').flatMap((p) => p.v);
    const mn = (i) => Math.min(...vs.map((v) => v[i])), mx = (i) => Math.max(...vs.map((v) => v[i]));
    close(mx(0) - mn(0), 24.0, 0.15, `${id} length`); close(mx(1) - mn(1), 18.5, 0.1, `${id} width`);
    close(mn(2), ph.mount.tip[2] + 0.8, 0.1, `${id} stylus below the body`); close(mx(0) - ph.mount.tip[0], 0.94, 0.1, `${id} stylus behind the front edge`);
    assert.ok(mx(0) > ph.mount.tip[0] && mn(0) < -13, `${id} the body surrounds the holes, the stylus in front of the body`);
    // the V cut-out in front of the stylus (dark walls) and the colored unit
    assert.ok(vs.some((v) => Math.hypot(v[0] - 10.05, v[1], v[2] + 12.6) < 0.2), `${id} V cut-out (the vertex at x 10.05, z −12.6)`);
    assert.ok(body.some((p) => p.type === 'mesh' && (p.mat === 'unit' || p.mat === 'clear')), `${id} stylus unit (Pick it: clear)`);
    // 4 pins: Y ±1.5, Z −8.79 / −11.87, protruding 3.5 mm (D2 − D1) from the rear wall
    const pins = body.filter((p) => p.type === 'cylinder' && p.mat === 'gold');
    assert.equal(pins.length, 4, `${id} pins`);
    assert.deepEqual([...new Set(pins.map((p) => Math.abs(p.at[1])))], [1.5]);
    assert.deepEqual([...new Set(pins.map((p) => p.at[2]))].sort((a, b) => a - b), [-11.87, -8.79]);
    for (const p of pins) { close(p.at[0] - p.h / 2, mn(0) - 3.5, 0.15, `${id} pin end`); }
    assert.ok(m.sources.some((s) => /Mounting Dimension Chart/.test(s)) && /fig\. 5/.test(m.notes), `${id} sources`);
  }
  // the Pick it MM EVO has the same body geometry and stylus as the 2M (the same platform)
  assert.deepEqual(find('cartridge', 'pro-ject-pick-it-mm-evo').physics.mount, find('cartridge', 'ortofon-2m-black').physics.mount);
});

test('cartridges: the body (the body group) does not lie lower than the stylus - otherwise it would sink into the record', () => {
  for (const c of byCat('cartridge')) {
    const tipZ = c.physics.mount.tip[2];
    let low = Infinity;
    for (const p of c.groups.body || []) {
      const z0 = p.at?.[2] ?? 0;
      let m = null;
      if (p.type === 'box') m = z0 - p.size[2] / 2;
      else if (p.type === 'mesh') m = Math.min(...p.v.map((q) => q[2])) + z0;
      else if (p.type === 'extrude' && p.plane === 'xz') m = Math.min(...p.outline.map((q) => q[1])) + z0;
      if (m != null) low = Math.min(low, m);
    }
    assert.ok(low >= tipZ - 1e-6, `${c.id}: the body reaches z = ${low}, the stylus is at z = ${tipZ}`);
  }
});

test('cartridges: the cantilever ends above the stylus (the diamond is under it) - the stylus must not penetrate the cantilever', () => {
  for (const c of byCat('cartridge')) {
    const tip = c.physics.mount.tip, sus = c.physics.suspension;
    const tube = (c.groups.cantilever || []).find((p) => p.type === 'tube');
    const end = tube.points[tube.points.length - 1];
    const gap = (sus[2] + end[2]) - tip[2];                        // the height of the cantilever axis end above the stylus
    assert.ok(gap >= 0.2 && gap <= 0.8, `${c.id}: the cantilever end is${gap.toFixed(2)} mm above the stylus`);
    assert.ok(Math.abs((sus[0] + end[0]) - tip[0]) <= 0.2, `${c.id}: the cantilever end is outside the vertical of the stylus`);
  }
});
