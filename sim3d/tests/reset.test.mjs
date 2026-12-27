// The F (factory setting) and M (measurement) reset buttons and highlighting of changed values: pure logic without the DOM.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { resetButtons, Flasher, changedRows, rangeFor } from '../web/js/reset.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

test('F and M: without a change nothing is shown', () => {
  assert.deepEqual(resetButtons(10, 10, 10, 0.05), { f: false, m: false, changed: false });
});

test('F and M: the value changed, measurement = factory setting → only F is offered (M would lead to the same place)', () => {
  const r = resetButtons(10.4, 10, 10, 0.05);
  assert.deepEqual(r, { f: true, m: false, changed: true });
});

test('F and M: the measurement differs from the factory setting → both, depending on where the value currently is', () => {
  assert.deepEqual(resetButtons(12, 10, 11, 0.05), { f: true, m: true, changed: true });       // somewhere else
  assert.deepEqual(resetButtons(11, 10, 11, 0.05), { f: true, m: false, changed: false });     // exactly at the measurement
  assert.deepEqual(resetButtons(10, 10, 11, 0.05), { f: false, m: true, changed: true });      // exactly at the factory setting
});

test('F and M: a deviation up to half a step is not counted', () => {
  assert.deepEqual(resetButtons(10.02, 10, 10, 0.05), { f: false, m: false, changed: false });
  assert.equal(resetButtons(10.03, 10, 10, 0.05).f, true);
  assert.equal(resetButtons(10.0249, 10, 10, 0.05).f, false);
});

test('F and M: a missing (NaN) value is treated as a difference', () => {
  assert.equal(resetButtons(NaN, 10, 10, 0.05).f, true);
  assert.equal(resetButtons(10, 10, NaN, 0.05).changed, true);
});

test('Flasher: the highlight lasts the given time, then it fades and is forgotten', () => {
  const f = new Flasher(1000);
  assert.equal(f.age('a', 0), null);
  f.mark('a', 100);
  assert.equal(f.age('a', 100), 0);
  assert.equal(f.age('a', 600), 500);
  assert.equal(f.age('a', 1099), 999);
  assert.equal(f.age('a', 1100), null);
  assert.equal(f.at.size, 0);
  assert.equal(f.age('a', 1200), null);
});

test('Flasher: a new change of a row restarts the highlight from the beginning', () => {
  const f = new Flasher(1000);
  f.mark('a', 0);
  assert.equal(f.age('a', 900), 900);
  f.mark('a', 900);
  assert.equal(f.age('a', 1500), 600);
});

test('changedRows: a changed signature is marked, a new or unchanged row is not', () => {
  const prev = new Map([['Azimut', '+0.10°'], ['SRA', '92.00°'], ['VTA', '20.0°']]);
  const rows = [{ name: 'Azimut', sig: '+0.35°' }, { name: 'SRA', sig: '92.00°' }, { name: 'VTA', sig: '20.5°' }, { name: 'New', sig: '1' }];
  assert.deepEqual(changedRows(prev, rows), ['Azimut', 'VTA']);
  assert.deepEqual(changedRows(new Map(), rows), []);
});

test('main.js: the F/M buttons and the highlighting are wired up (two buttons replaced the single ↺ button)', () => {
  const src = fs.readFileSync(path.join(ROOT, 'web', 'js', 'main.js'), 'utf8');
  assert.ok(src.includes("from './reset.js'"));
  assert.ok(src.includes("resetParam('F', item.key)") && src.includes("resetParam('M', item.key)"));
  assert.ok(!/class: 'reset'/.test(src), 'the old reset button should no longer be here');
  assert.ok(src.includes("range.addEventListener('dblclick', () => resetParam('M', item.key))"), 'a double-click on the slider restores the measurement');
  assert.ok(/state\.measParams = \{ \.\.\.res\.params \}/.test(src), 'after a measurement is applied its parameters are remembered for M');
  assert.ok(/state\.measParams = null/.test(src), 'canceling the measurement clears the M target');
  const css = fs.readFileSync(path.join(ROOT, 'web', 'css', 'style.css'), 'utf8');
  assert.ok(/\.ctl \.rb\.on \{ visibility: visible/.test(css) && /\.rbF/.test(css) && /\.rbM/.test(css));
});

test('rangeFor: a value within the range does not change it, outside the range it widens it to contain the value', () => {
  assert.deepEqual(rangeFor(8.2, 18.2, 13.2, 0.05), { min: 8.2, max: 18.2 });
  const hi = rangeFor(-78.1, -68.1, 13.2, 0.05);
  assert.equal(hi.min, -78.1);
  assert.ok(hi.max >= 13.2 && hi.max <= 13.4, `max ${hi.max}`);
  const lo = rangeFor(10, 20, 3.33, 0.1);
  assert.equal(lo.max, 20);
  assert.ok(lo.min <= 3.33 && lo.min >= 3.1, `min ${lo.min}`);
  assert.deepEqual(rangeFor(1, 2, NaN, 0.1), { min: 1, max: 2 });
});

test('main.js: the overhang slider range is taken from state.base (which is refreshed on a setup switch only after the controls are built)', () => {
  const src = fs.readFileSync(path.join(ROOT, 'web', 'js', 'main.js'), 'utf8');
  assert.ok(/C\('overhang'[^\n]*nominalL\(\) - P\.MFR\.d - 5, nominalL\(\) - P\.MFR\.d \+ 5/.test(src));
  assert.ok(!/state\.base\.L - P\.MFR\.d/.test(src));
  assert.ok(src.includes('rangeFor(c.item.min, c.item.max, v, c.item.step)'));
});

test('cartridge face dimensions against the headshell face: the Display option, three measuring points in the scene, the Diagram, translations in all languages', () => {
  const main = fs.readFileSync(path.join(ROOT, 'web', 'js', 'main.js'), 'utf8');
  assert.ok(/view: \{[^}]*kota: false/.test(main), 'off by default');
  assert.ok(/type: 'check', view: true, key: 'kota', label: tl\('Cartridge front vs\. headshell front dimensions \(caliper; \+ = cartridge protrudes\)'\)/.test(main));
  const scene = fs.readFileSync(path.join(ROOT, 'web', 'js', 'scene.js'), 'utf8');
  assert.ok(scene.includes('kotaData()') && scene.includes('kotaState()') && scene.includes('updateKota()') && scene.includes('kotaForDiagram()'));
  assert.ok(/this\.updateShim\(p\);\s*this\.updateKota\(\);/.test(scene), 'the dimension is recomputed with every pose');
  assert.ok(scene.includes('>= zTop - 1'), 'the cartridge face is measured in the upper 1 mm');
  assert.ok(/\['L', 'S', 'P'\]\.map/.test(scene), 'three measuring points: the left corner, the middle, the right corner');
  assert.ok(/this\.forceGroup, this\.kotaGroup/.test(scene), 'the 3D dimension is not drawn into the Diagram drawing (which has its own 2D layer)');
  const diag = fs.readFileSync(path.join(ROOT, 'web', 'js', 'diagram.js'), 'utf8');
  assert.ok(diag.includes('kotaPrepare()') && diag.includes('drawKota()') && diag.includes('kotaForDiagram'));
  const keys = ['Cartridge front vs. headshell front dimensions (caliper; + = cartridge protrudes)', 'L {0}', 'C {0}', 'R {0}',
    'cartridge rotation {0}°', 'L {0} · C {1} · R {2} mm'];
  for (const f of fs.readdirSync(path.join(ROOT, 'web', 'lang')).filter((x) => x.endsWith('.json'))) {
    const d = JSON.parse(fs.readFileSync(path.join(ROOT, 'web', 'lang', f), 'utf8'));
    for (const k of keys) assert.ok(typeof d[k] === 'string' && d[k].length > 0, `${f}: missing translation “${k}”`);
    assert.ok(!('Dimension: cartridge face - headshell face (caliper)' in d), `${f}: the old key remained`);
  }
});

test('a checkbox with a long label: the label wraps next to the checkbox (not under it)', () => {
  const css = fs.readFileSync(path.join(ROOT, 'web', 'css', 'style.css'), 'utf8');
  assert.ok(/label\.row \{[^}]*flex-wrap: nowrap/.test(css));
  assert.ok(/label\.row > span \{[^}]*min-width: 0/.test(css));
  assert.ok(/label\.row > input\[type=checkbox\] \{[^}]*flex: none/.test(css));
});
