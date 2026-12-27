// ui15: the headshell wire clips fit onto the rear ends of the pins of the mounted cartridge (web/js/wirefit.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fitWires, cartridgePins } from '../web/js/wirefit.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const model = (f) => JSON.parse(fs.readFileSync(path.join(here, '..', 'models', `${f}.json`), 'utf8'));
const CASES = [
  ['headshell/pro-ject-debut-integrated-headshell', 'cartridge/pro-ject-pick-it-mm-evo'],
  ['headshell/pro-ject-xpression-aluminium-headshell', 'cartridge/ortofon-2m-black'],
  ['headshell/pro-ject-xpression-aluminium-headshell', 'cartridge/rega-ania'],        // another cartridge = other pin positions
  ['headshell/pro-ject-debut-integrated-headshell', 'cartridge/hana-umami-blue'],
];

for (const [hf, cf] of CASES) {
  const hs = model(hf), ct = model(cf);
  test(`ui15 wirefit ${hf.split('/')[1]} + ${cf.split('/')[1]}: the gold clip embraces the rear end of the pin`, () => {
    assert.equal(hs.physics.wiresFollowPins, true);
    const out = fitWires(hs, ct);
    const pins = cartridgePins(hs, ct);
    assert.equal(pins.length, 4);
    const golds = out.groups.wires.filter((p) => p.type === 'cylinder' && p.mat === 'gold');
    assert.equal(golds.length, 4);
    const used = new Set();
    for (const g of golds) {
      const pin = pins.find((q) => Math.abs(q.y - g.at[1]) < 1e-3 && Math.abs(q.z - g.at[2]) < 1e-3);
      assert.ok(pin, `the clip at (${g.at}) has no pin`);
      used.add(pin);
      // the clip (h = 1.6) reaches 1.5 mm onto the pin from its rear end
      assert.ok(Math.abs((g.at[0] + g.h / 2) - (pin.xb + 1.5)) < 0.01, 'the clip does not sit at the end of the pin');
    }
    assert.equal(used.size, 4, 'every pin has exactly one clip');
    // the colored sleeve and the start of the wire go with the clip
    for (const t of out.groups.wires.filter((p) => p.type === 'tube' && p.mat !== 'rubber')) {
      const g = golds.find((q) => Math.abs(q.at[1] - t.points[0][1]) < 1e-3 && Math.abs(q.at[2] - t.points[0][2]) < 1e-3);
      assert.ok(g, 'the wire starts at the clip');
      assert.ok(Math.abs(t.points[0][0] - (g.at[0] - 0.8 - 3.4)) < 0.01, 'the wire starts at the rear end of the colored sleeve');
    }
  });
}

test('ui15 wirefit: the sides and the order (upper/lower) stay - blue top left, white under it', () => {
  const hs = model('headshell/pro-ject-xpression-aluminium-headshell'), ct = model('cartridge/ortofon-2m-black');
  const out = fitWires(hs, ct);
  const at = (mat) => out.groups.wires.find((p) => p.type === 'cylinder' && p.axis === 'x' && p.mat === mat && p.h > 3).at;
  assert.ok(at('blue')[1] > 0 && at('white')[1] > 0 && at('green')[1] < 0 && at('red')[1] < 0);
  assert.ok(at('blue')[2] > at('white')[2] && at('green')[2] > at('red')[2]);
});

test('ui15 wirefit: without the flag or without four pins the model does not change; the input never changes', () => {
  const hs = model('headshell/pro-ject-xpression-aluminium-headshell');
  const before = JSON.stringify(hs);
  fitWires(hs, model('cartridge/ortofon-2m-black'));
  assert.equal(JSON.stringify(hs), before, 'the input unchanged');
  assert.equal(fitWires(hs, model('cartridge/grado-epoch3')), hs, 'a cartridge without pins - the original model');
  const other = model('headshell/pro-ject-signature-headshell');
  other.physics.wiresFollowPins = false;
  assert.equal(fitWires(other, model('cartridge/ortofon-2m-black')), other, 'without the wiresFollowPins flag nothing changes');
});

test('ui15 wirefit: the model files already have the clips on the pins of the default cartridge', () => {
  for (const [hf, cf] of CASES.slice(0, 2)) {
    const hs = model(hf), ct = model(cf);
    const a = fitWires(hs, ct).groups.wires, b = hs.groups.wires;
    const flat = (v) => (Array.isArray(v) ? v.flatMap(flat) : typeof v === 'number' ? [v] : []);
    a.forEach((p, i) => {
      assert.equal(p.type, b[i].type);
      const x = flat(p.points || p.at), y = flat(b[i].points || b[i].at);
      assert.equal(x.length, y.length);
      x.forEach((v, k) => assert.ok(Math.abs(v - y[k]) < 0.005, `part${i}: ${v} ≠ ${y[k]}`));
    });
  }
});

// --- all headshells with wires: the clips fit onto the pins of every cartridge at run time and with the original cartridge the positions from the file are unchanged
const FLAT = (v) => (Array.isArray(v) ? v.flatMap(FLAT) : typeof v === 'number' ? [v] : []);
const ALL_HS = fs.readdirSync(path.join(here, '..', 'models', 'headshell')).map((f) => f.replace('.json', ''));
const ALL_CT = fs.readdirSync(path.join(here, '..', 'models', 'cartridge')).map((f) => f.replace('.json', ''));

test('ui15 wirefit: every setup - the default cartridge does not change the clip positions from the file (a difference < 0.01 mm)', () => {
  for (const f of fs.readdirSync(path.join(here, '..', 'models', 'setup'))) {
    const s = JSON.parse(fs.readFileSync(path.join(here, '..', 'models', 'setup', f), 'utf8')).slots;
    const hs = model(`headshell/${s.headshell}`), ct = model(`cartridge/${s.cartridge}`);
    if (!hs.physics.wiresFollowPins) { assert.ok(!(hs.groups.wires || []).length, `${s.headshell} has wires but no wiresFollowPins`); continue; }
    const out = fitWires(hs, ct);
    (hs.groups.wires || []).forEach((p, i) => {
      const a = FLAT(p.points || p.at), b = FLAT(out.groups.wires[i].points || out.groups.wires[i].at);
      a.forEach((v, k) => assert.ok(Math.abs(v - b[k]) < 0.01, `${s.headshell} + ${s.cartridge}: part${i} differs by${Math.abs(v - b[k])}`));
    });
  }
});

test('ui15 wirefit: all headshell × cartridge combinations - with four pins it fits, without them the model stays', () => {
  for (const h of ALL_HS) {
    const hs = model(`headshell/${h}`);
    if (!hs.physics.wiresFollowPins) continue;
    for (const c of ALL_CT) {
      const ct = model(`cartridge/${c}`), pins = cartridgePins(hs, ct), out = fitWires(hs, ct);
      if (pins.length === 4) {
        assert.notEqual(out, hs, `${h} + ${c}`);
        assert.ok(!JSON.stringify(out.groups.wires).includes('null'), `${h} + ${c}: invalid number`);
        // gold clips / the starts of bare wires: the front end ‘overlap’ mm onto the rear end of the pin (for clips)
      } else assert.equal(out, hs, `${h} + ${c}`);
    }
  }
});
