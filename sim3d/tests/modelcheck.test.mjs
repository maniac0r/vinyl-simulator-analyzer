// Custom model check: the validator, text upload, assembling parts, the storage. Run: node --test tests/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import * as C from '../web/js/modelcheck.js';
import { UserModels, memoryBackend, USER_FILE } from '../web/js/usermodels.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const readDir = (d) => fs.readdirSync(d).filter((f) => f.endsWith('.json')).map((f) => JSON.parse(fs.readFileSync(path.join(d, f), 'utf8')));
const builtin = fs.readdirSync(path.join(here, '../models'), { withFileTypes: true }).filter((d) => d.isDirectory()).flatMap((d) => readDir(path.join(here, '../models', d.name)));
const examples = readDir(path.join(here, '../web/docs/examples'));
const clone = (x) => JSON.parse(JSON.stringify(x));
const ex = (cat) => clone(examples.find((m) => m.category === cat));
const has = (list) => (c, i) => list.some((m) => m.category === c && m.id === i);
const paths = (r, lvl) => r.issues.filter((i) => i.level === lvl).map((i) => i.path);

test('all built-in models pass the validator without errors and warnings', () => {
  assert.ok(builtin.length >= 40);
  for (const m of builtin) {
    const r = C.validateModel(m, { has: has(builtin) });
    assert.deepEqual(r.issues, [], `${m.category}/${m.id}`);
  }
});

test('the example set (web/docs/examples) is valid and coherent', () => {
  assert.equal(examples.length, 5);
  for (const m of examples) assert.deepEqual(C.validateModel(m, { has: has(examples) }).issues, [], m.id);
  assert.deepEqual(C.checkSetup(ex('setup'), examples), []);
});

test('validator: missing required fields and wrong types are reported with a path', () => {
  const t = ex('turntable'); delete t.physics.floorZ; t.physics.matThickness = 'three';
  const r = C.validateModel(t);
  assert.ok(!r.ok);
  assert.ok(paths(r, 'error').includes('$.physics.floorZ') && paths(r, 'error').includes('$.physics.matThickness'));
  const bad = C.validateModel({ format: 'x', category: 'tonearm' });
  assert.ok(paths(bad, 'error').includes('$.format') && paths(bad, 'error').includes('$.id') && paths(bad, 'error').includes('$.name'));
  assert.ok(paths(C.validateModel({ format: 'vsa3d-model/1', category: 'robot', id: 'a', name: 'b' }), 'error').includes('$.category'));
  assert.ok(!C.validateModel(null).ok);
});

test('validator: parts - an unknown type, missing and wrong parameters, unknown keys, units', () => {
  const t = ex('turntable');
  t.groups.plinth.push({ type: 'dodecahedron' }, { type: 'box', size: [1, 2], mat: 'wood' }, { type: 'cylinder', r: 5, h: 3, colour: 'red', at: [0, 0, 99999] },
    { type: 'ring', r1: 9, r2: 5, h: 1 }, { type: 'tube', points: [[0, 0, 0]], r: 1 }, { type: 'mesh', v: [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], f: [[0, 1, 9], [0, 1, 2], [0, 2, 3], [1, 2, 3]] });
  t.groups.nonsense = [{ type: 'box', size: [1, 1, 1] }];
  const r = C.validateModel(t);
  const e = paths(r, 'error'), w = paths(r, 'warn');
  const n = t.groups.plinth.length;
  assert.ok(e.includes(`$.groups.plinth[${n - 6}].type`));          // dodecahedron
  assert.ok(e.includes(`$.groups.plinth[${n - 5}].size`));
  assert.ok(e.includes(`$.groups.plinth[${n - 4}].at`));            // 99999 mm
  assert.ok(w.includes(`$.groups.plinth[${n - 4}].colour`));
  assert.ok(e.includes(`$.groups.plinth[${n - 3}].r1`));
  assert.ok(e.includes(`$.groups.plinth[${n - 2}].points`));
  assert.ok(e.includes(`$.groups.plinth[${n - 1}].f`));             // index outside the vertices
  assert.ok(w.includes('$.groups.nonsense'));
});

test('validator: arms, headshells and cartridges - physics, consistency and plausibility', () => {
  const a = ex('tonearm'); a.physics.tube.nodes.at(-1).ref = 'pivot'; a.physics.overhang = 25; a.physics.effLength = 3000;
  const ra = C.validateModel(a);
  assert.ok(paths(ra, 'error').includes('$.physics.tube.nodes'));
  assert.ok(paths(ra, 'warn').includes('$.physics.overhang') && paths(ra, 'warn').includes('$.physics.effLength'));
  const noCw = ex('tonearm'); delete noCw.physics.counterweight;
  assert.ok(paths(C.validateModel(noCw), 'error').includes('$.physics.counterweight'));
  const wt = ex('tonearm'); wt.physics.antiSkate = { mode: 'weight' };
  assert.ok(paths(C.validateModel(wt), 'error').includes('$.physics.antiSkate.axle'));
  const h = ex('headshell'); h.physics.holeSpacing = 10; delete h.groups.shell;
  const rh = C.validateModel(h);
  assert.ok(paths(rh, 'error').includes('$.groups.shell') && paths(rh, 'warn').includes('$.physics.holeSpacing'));
  const c = ex('cartridge'); c.physics.stylus.r_side_um = 2; c.physics.mount.tip[2] = 5; c.physics.cantileverLen = 9; c.physics.compliance = 300;
  const rc = C.validateModel(c);
  assert.ok(paths(rc, 'error').includes('$.physics.stylus.r_side_um') && paths(rc, 'error').includes('$.physics.mount.tip'));
  assert.ok(paths(rc, 'warn').includes('$.physics.cantileverLen') && paths(rc, 'warn').includes('$.physics.compliance'));
});

test('validator: a setup refers to existing models; the calibrator flags are cleared on saving', () => {
  const s = ex('setup'); s.slots.cartridge = 'does not exist';
  const r = C.validateModel(s, { has: has(examples) });
  assert.deepEqual(paths(r, 'error'), ['$.slots.cartridge']);
  assert.deepEqual(C.validateModel(ex('setup'), { has: has(examples) }).issues, []);
  const norm = C.normalizeModel({ ...ex('setup'), calibrator: true, default: true, _file: 'x', _user: true });
  assert.equal(norm.calibrator, false); assert.equal(norm.default, false); assert.ok(!('_file' in norm) && !('_user' in norm));
  const t = C.normalizeModel({ ...ex('turntable'), calibrator: true, default: true });
  assert.ok(!('calibrator' in t) && !('default' in t));
});

test('consistency of the parts in a setup: collar→stylus and the collar height', () => {
  const set = clone(examples); set.find((m) => m.category === 'cartridge').physics.mount.tip[0] = 12;
  const w = C.checkSetup(set.find((m) => m.category === 'setup'), set);
  assert.ok(w.some((x) => /collarToTip/.test(x.msg)));
});

test('upload: pure JSON, a ```json block with text around it, several models in a row, an array and also { models: [...] }', () => {
  const [a, b] = [ex('headshell'), ex('cartridge')];
  assert.equal(C.parseUpload(JSON.stringify(a)).models.length, 1);
  const chat = `Here is the model:\n\n\`\`\`json\n${JSON.stringify(a, null, 1)}\n\`\`\`\n\nAnd one more cartridge:\n\`\`\`json\n${JSON.stringify(b)}\n\`\`\`\nDone!`;
  const r = C.parseUpload(chat);
  assert.deepEqual(r.problems, []); assert.deepEqual(r.models.map((m) => m.id), [a.id, b.id]);
  assert.equal(C.parseUpload(JSON.stringify([a, b])).models.length, 2);
  assert.equal(C.parseUpload(JSON.stringify({ models: [a, b] })).models.length, 2);
  assert.equal(C.parseUpload('\uFEFF' + JSON.stringify(a)).models.length, 1);
  const tricky = clone(a); tricky.notes = 'brackets { } and "quotes" \\ in text }';
  assert.equal(C.parseUpload(JSON.stringify(tricky)).models[0].notes, tricky.notes);
});

test('upload: faulty and incomplete JSON gets an understandable message with the location', () => {
  const trailing = C.parseUpload('{ "format": "vsa3d-model/1", "id": "x", }');
  assert.equal(trailing.models.length, 0);
  assert.match(trailing.problems[0], /invalid JSON/);
  assert.match(trailing.problems[0], /row 1/);
  const cut = C.parseUpload(JSON.stringify(ex('cartridge'), null, 1).slice(0, 400));
  assert.match(cut.problems[0], /incomplete/);
  assert.match(C.parseUpload('   ').problems[0], /empty/);
  assert.match(C.parseUpload('no json here').problems[0], /no JSON object/);
  assert.match(C.parseUpload('x'.repeat(C.MAX.bytes + 1)).problems[0], /too large/);
});

test('large models can be sent in parts (append) - also to an already saved model', () => {
  const t = ex('turntable');
  const part1 = { ...t, groups: { plinth: t.groups.plinth, platter: t.groups.platter } };
  const rest = { format: t.format, category: 'turntable', id: t.id, append: true, groups: { mat: t.groups.mat, spindle: t.groups.spindle, motor: t.groups.motor, belts: t.groups.belts } };
  const { models, problems } = C.assembleBatch([part1, rest]);
  assert.deepEqual(problems, []);
  assert.equal(models.length, 1);
  assert.deepEqual(Object.keys(models[0].groups).sort(), Object.keys(t.groups).sort());
  assert.deepEqual(C.validateModel(models[0]).issues, []);
  const more = { format: t.format, category: 'turntable', id: t.id, append: true, groups: { plinth: [{ type: 'box', size: [5, 5, 5], mat: 'wood' }] } };
  const again = C.assembleBatch([more], [models[0]]);
  assert.equal(again.models[0].groups.plinth.length, t.groups.plinth.length + 1);
  assert.equal(models[0].groups.plinth.length, t.groups.plinth.length, 'the original model does not change');
  assert.match(C.assembleBatch([more]).problems[0], /has no base/);
});

test('the message for the LLM contains all the errors and warnings and an instruction to return the whole file', () => {
  const t = ex('turntable'); delete t.physics.floorZ; t.groups.plinth.push({ type: 'box', size: [1, 1, 1], colour: 'x' });
  const r = C.validateModel(t);
  const txt = C.reportForLlm([{ label: `${t.category}/${t.id}`, issues: r.issues, problems: ['invalid JSON'] }]);
  assert.match(txt, /COMPLETE corrected JSON/);
  assert.match(txt, /ERROR \$\.physics\.floorZ/);
  assert.match(txt, /WARNING \$\.groups\.plinth/);
  assert.match(txt, /ERROR: invalid JSON/);
});

test('custom model storage: adding, replacing, the list with flags, removal', async () => {
  const store = new UserModels(memoryBackend());
  assert.equal((await store.load()).length, 0);
  const m = ex('cartridge');
  await store.put(m, '2026-12-17T10:00:00Z');
  await store.put({ ...m, id: 'second', name: 'Second' }, '2026-12-17T11:00:00Z');
  await store.put({ ...m, name: 'Overwritten' }, '2026-12-17T12:00:00Z');                  // the same id = replacement
  const list = store.list();
  assert.equal(list.length, 2);
  assert.deepEqual(list.map((x) => x.name), ['Overwritten', 'Second']);                       // the newest on top
  assert.ok(list.every((x) => x._user === true && x._file === USER_FILE));
  assert.ok(store.has('cartridge', m.id) && !store.has('tonearm', m.id));
  const again = new UserModels(store.backend);                                              // a fresh load from the storage
  assert.equal((await again.load()).length, 2);
  await store.remove('cartridge', 'second');
  assert.equal(store.list().length, 1);
  await store.clear();
  assert.equal(store.list().length, 0);
});

// ---------------------------------------------------------------- 0.9.0: strobe, spin-up, buttons/LEDs, platforms
const tech = () => clone(builtin.find((m) => m.id === 'technics-sl-1200g'));
const iso = () => clone(builtin.find((m) => m.id === 'isohertz-t1'));

test('the strobe part: r1, r2, rows required; a wrong row and swapped radii are reported', () => {
  const m = tech();
  const part = m.groups.platter.find((p) => p.type === 'strobe');
  assert.ok(part);
  assert.deepEqual(C.validateModel(m, { has: has(builtin) }).issues, []);
  const bad = tech();
  bad.groups.platter.find((p) => p.type === 'strobe').rows = [{ r: 160, n: 2.5, d: 1 }];
  assert.ok(C.validateModel(bad).errors >= 1);
  const rev = tech();
  const sp = rev.groups.platter.find((p) => p.type === 'strobe'); sp.r1 = 170; sp.r2 = 160;
  assert.ok(paths(C.validateModel(rev), 'error').some((p) => p.endsWith('.r1')));
  const none = tech();
  delete none.groups.platter.find((p) => p.type === 'strobe').rows;
  assert.ok(paths(C.validateModel(none), 'error').some((p) => p.endsWith('.rows')));
});

test('physics.spin, controls and display.stop: valid values pass, errors are found', () => {
  const m = tech();
  assert.deepEqual(m.physics.spin, { up33: 0.7, up45: 1.0, curve: 'linear', stop: 2.0 });
  const bad = tech();
  bad.physics.spin = { up33: -1, curve: 'exponential' };
  const r = C.validateModel(bad);
  assert.ok(paths(r, 'error').some((p) => p.endsWith('spin.up33')));
  assert.ok(paths(r, 'error').some((p) => p.endsWith('spin.curve')));
  const ctl = tech();
  ctl.physics.controls.buttons[0].when = 'sometimes';
  ctl.physics.controls.leds[0].name = 'led-nonexistent';
  const r2 = C.validateModel(ctl);
  assert.ok(paths(r2, 'error').some((p) => p.includes('controls.buttons[0].when')));
  assert.ok(paths(r2, 'warn').some((p) => p.includes('controls.leds[0]')));
  const sig = clone(builtin.find((m2) => m2.id === 'pro-ject-signature-12'));
  assert.equal(sig.physics.display.stop, 'STOP');
  sig.physics.display.stop = '';
  assert.ok(paths(C.validateModel(sig), 'error').some((p) => p.endsWith('display.stop')));
});

test('platform (accessory/platform): the height, the footprint and the attenuation table are checked', () => {
  const m = iso();
  assert.deepEqual(C.validateModel(m).issues, []);
  const a = iso(); delete a.physics.height;
  assert.ok(paths(C.validateModel(a), 'error').some((p) => p.endsWith('physics.height')));
  const b = iso(); b.physics.footprint = [480];
  assert.ok(paths(C.validateModel(b), 'error').some((p) => p.endsWith('physics.footprint')));
  const c = iso(); c.physics.isolation.points[0].db = 5;
  assert.ok(paths(C.validateModel(c), 'error').some((p) => p.endsWith('isolation.points')));
  const d = iso(); d.role = 'stolik';
  assert.ok(paths(C.validateModel(d), 'error').includes('$.role'));
  const e = iso(); e.groups.body = [{ type: 'box', size: [10, 10, 10], at: [0, 0, 500], mat: 'mdf' }];
  assert.ok(paths(C.validateModel(e), 'warn').includes('$.groups'));
});

test('display and LEDs: at 16⅔ and 78 rpm the texts and the state rpm16 / rpm78 can be set', () => {
  const sig = clone(builtin.find((m2) => m2.id === 'pro-ject-signature-12'));
  sig.physics.display['16'] = '16. 7'; sig.physics.display['78'] = '78. 0';
  assert.ok(!paths(C.validateModel(sig), 'error').some((p) => p.includes('display')));
  sig.physics.display['78'] = '';
  assert.ok(paths(C.validateModel(sig), 'error').some((p) => p.endsWith('display.78')));
  const ctl = tech();
  ctl.physics.controls.leds[0].when = 'rpm78';
  assert.ok(!paths(C.validateModel(ctl), 'error').some((p) => p.includes('controls.leds[0].when')));
  ctl.physics.controls.leds[0].when = 'rpm99';
  assert.ok(paths(C.validateModel(ctl), 'error').some((p) => p.includes('controls.leds[0].when')));
});
