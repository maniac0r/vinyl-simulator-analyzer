// Shared models on the server: publishing, updating, removing, the protections. It starts the real server.py (Python 3) on a free port.
// Run: node --test tests/*.test.mjs   (without Python the test is skipped)
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import { spawn, spawnSync } from 'node:child_process';
import { ShareClient, ShareTokens } from '../web/js/share.js';

const here = path.dirname(new URL(import.meta.url).pathname);
const root = path.join(here, '..');
const PY = process.env.PYTHON || 'python3';
const havePy = spawnSync(PY, ['--version']).status === 0;
const ex = (cat) => JSON.parse(fs.readFileSync(path.join(root, 'web/docs/examples', `${cat}-example.json`), 'utf8'));
const clone = (x) => JSON.parse(JSON.stringify(x));

async function start(env = {}) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'vsa3d-share-'));
  const dir = path.join(tmp, 'users');
  const cfg = path.join(tmp, 'cfg');
  fs.mkdirSync(cfg);
  const p = spawn(PY, [path.join(root, 'server.py'), '--no-browser', '--port', '0'],
    { env: { ...process.env, VSA_CONFIG_DIR: cfg, VSA3D_USER_MODELS: dir, PYTHONUNBUFFERED: '1', ...env }, stdio: ['ignore', 'pipe', 'pipe'] });
  let out = '', err = '';
  p.stderr.on('data', (d) => { err += d; });
  const base = await new Promise((res, rej) => {
    const t = setTimeout(() => rej(new Error('the server did not start: ' + out + err)), 8000);
    p.stdout.on('data', (d) => { out += d; const m = /http:\/\/127\.0\.0\.1:(\d+)\//.exec(out); if (m) { clearTimeout(t); res(`http://127.0.0.1:${m[1]}`); } });
    p.on('exit', (c) => rej(new Error('the server exited' + c + ' ' + out + err)));
  });
  return { base, dir, tmp, log: () => err, stop: () => { p.kill(); fs.rmSync(tmp, { recursive: true, force: true }); } };
}

const H = { 'Content-Type': 'application/json', 'X-VSA3D': '1' };
const post = (s, model, headers = {}) => fetch(s.base + '/api/user-models', { method: 'POST', headers: { ...H, ...headers }, body: JSON.stringify({ model }) });
const put = (s, cat, id, model, token) => fetch(`${s.base}/api/user-models/${cat}/${id}`, { method: 'PUT', headers: { ...H, 'X-Owner-Token': token || '' }, body: JSON.stringify({ model }) });
const del = (s, cat, id, token) => fetch(`${s.base}/api/user-models/${cat}/${id}`, { method: 'DELETE', headers: { 'X-VSA3D': '1', 'X-Owner-Token': token || '' } });
const models = async (s) => (await (await fetch(s.base + '/api/models')).json());
const find = (info, cat, id) => info.models.find((m) => m.category === cat && m.id === id);

test('without VSA3D_USER_MODELS nothing can be published', { skip: !havePy }, async () => {
  const s = await start({ VSA3D_USER_MODELS: '' });
  try {
    const info = await models(s);
    assert.equal(info.publish.enabled, false);
    assert.match(info.publish.reason, /VSA3D_USER_MODELS/);
    const r = await post(s, ex('cartridge'));
    assert.equal(r.status, 403);
    assert.equal((await r.json()).error, 'disabled');
  } finally { s.stop(); }
});

test('publishing → it is shown to everybody → updating and removing only with the token', { skip: !havePy }, async () => {
  const s = await start();
  try {
    const info0 = await models(s);
    assert.equal(info0.publish.enabled, true);
    assert.equal(info0.publish.passwordRequired, false);
    const n0 = info0.models.length;

    const m = ex('cartridge');
    m._poznamka = 'a field with _ is dropped';
    const r = await post(s, m);
    assert.equal(r.status, 201);
    const j = await r.json();
    assert.equal(j.key, 'cartridge/example-cartridge');
    assert.match(j.token, /^[0-9a-f]{32}$/);

    const info = await models(s);
    assert.equal(info.models.length, n0 + 1);
    const got = find(info, 'cartridge', 'example-cartridge');
    assert.equal(got._shared, true);
    assert.ok(got._added > 0);
    assert.equal(got._poznamka, undefined);
    assert.equal(got.physics.mass_g, m.physics.mass_g);

    // on disk: the model + meta only with the token hash
    const meta = JSON.parse(fs.readFileSync(path.join(s.dir, 'cartridge/example-cartridge.meta'), 'utf8'));
    assert.match(meta.owner, /^[0-9a-f]{64}$/);
    assert.ok(!fs.readFileSync(path.join(s.dir, 'cartridge/example-cartridge.meta'), 'utf8').includes(j.token));
    assert.ok(!fs.readdirSync(path.join(s.dir, 'cartridge')).some((f) => f.startsWith('.tmp-')));

    // duplicita
    assert.equal((await post(s, m)).status, 409);
    assert.equal((await (await post(s, m)).json()).error, 'exists');

    // update: a bad token / the right token / a bad id
    const m2 = clone(m); m2.name = 'Changed name'; m2.physics.mass_g = 7.5;
    assert.equal((await put(s, 'cartridge', 'example-cartridge', m2, 'f'.repeat(32))).status, 403);
    assert.equal((await put(s, 'cartridge', 'example-cartridge', m2, '')).status, 403);
    assert.equal((await put(s, 'cartridge', 'example-cartridge', m2, j.token)).status, 200);
    assert.equal(find(await models(s), 'cartridge', 'example-cartridge').name, 'Changed name');
    const m3 = clone(m2); m3.id = 'iny-model';
    assert.equal((await put(s, 'cartridge', 'example-cartridge', m3, j.token)).status, 400);
    assert.equal((await put(s, 'cartridge', 'nonexistent', { ...m2, id: 'nonexistent' }, j.token)).status, 404);

    // removal
    assert.equal((await del(s, 'cartridge', 'example-cartridge', 'a'.repeat(32))).status, 403);
    assert.equal((await del(s, 'cartridge', 'example-cartridge', j.token)).status, 200);
    assert.equal(find(await models(s), 'cartridge', 'example-cartridge'), undefined);
    assert.equal((await del(s, 'cartridge', 'example-cartridge', j.token)).status, 404);
    assert.match(s.log(), /Published model cartridge\/example-cartridge/);
  } finally { s.stop(); }
});

test('a built-in model cannot be replaced; invalid models and requests are rejected', { skip: !havePy }, async () => {
  const s = await start();
  try {
    const builtin = ex('cartridge'); builtin.id = 'hana-umami-blue';
    const r = await post(s, builtin);
    assert.equal(r.status, 409);
    assert.equal((await r.json()).error, 'builtin_id');

    const bad = (mut) => { const m = ex('cartridge'); mut(m); return m; };
    for (const [desc, m, code] of [
      ['bad id', bad((m) => { m.id = 'Bad ID/../x'; }), 422],
      ['bad format', bad((m) => { m.format = 'x'; }), 422],
      ['bad category', bad((m) => { m.category = 'robot'; }), 422],
      ['unknown part type', bad((m) => { m.groups.body.push({ type: 'virus', mat: 'x' }); }), 422],
      ['groups is not an object', bad((m) => { m.groups = []; }), 422],
      ['the number is too large', bad((m) => { m.physics.mass_g = 1e12; }), 422],
      ['the text is too long', bad((m) => { m.notes = 'x'.repeat(30000); }), 422],
      ['a mesh with too many vertices', bad((m) => { m.groups.body.push({ type: 'mesh', v: new Array(30001).fill([0, 0, 0]), f: [[0, 1, 2]], mat: 'body' }); }), 422],
      ['accessory without a role', { format: 'vsa3d-model/1', category: 'accessory', id: 'x', name: 'x', groups: {} }, 422],
    ]) {
      const rr = await post(s, m);
      assert.equal(rr.status, code, desc);
    }
    // NaN in JSON
    const nan = await fetch(s.base + '/api/user-models', { method: 'POST', headers: H, body: '{"model":{"format":"vsa3d-model/1","x":NaN}}' });
    assert.equal(nan.status, 400);
    assert.equal((await fetch(s.base + '/api/user-models', { method: 'POST', headers: H, body: '{zle' })).status, 400);
    assert.equal((await fetch(s.base + '/api/user-models', { method: 'POST', headers: H, body: '[]' })).status, 400);
    // the content type, the header, the size
    assert.equal((await fetch(s.base + '/api/user-models', { method: 'POST', headers: { 'X-VSA3D': '1', 'Content-Type': 'text/plain' }, body: '{}' })).status, 415);
    assert.equal((await fetch(s.base + '/api/user-models', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model: ex('cartridge') }) })).status, 403);
    const big = await fetch(s.base + '/api/user-models', { method: 'POST', headers: H, body: JSON.stringify({ model: ex('cartridge'), vata: 'x'.repeat(3_100_000) }) }).catch((e) => ({ status: 413, e }));
    assert.equal(big.status, 413);
    // the write left nothing behind
    assert.deepEqual(fs.existsSync(s.dir) ? fs.readdirSync(s.dir).flatMap((d) => fs.readdirSync(path.join(s.dir, d))) : [], []);
    // a path outside the folder
    for (const u of ['/api/user-models/cartridge/..%2f..%2fserver', '/api/user-models/../server', '/api/user-models/robot/x', '/api/user-models/cartridge/A']) {
      const rr = await fetch(s.base + u, { method: 'DELETE', headers: { 'X-VSA3D': '1', 'X-Owner-Token': 'x' } });
      assert.ok([404, 400].includes(rr.status), u + ' → ' + rr.status);
    }
    assert.ok(fs.existsSync(path.join(root, 'server.py')));
  } finally { s.stop(); }
});

test('a request from a foreign page (Origin) is rejected', { skip: !havePy }, async () => {
  const s = await start();
  try {
    const port = new URL(s.base).port;
    const status = (origin) => new Promise((res, rej) => {
      const body = JSON.stringify({ model: ex('cartridge') });
      const rq = http.request({ host: '127.0.0.1', port, path: '/api/user-models', method: 'POST', headers: { ...H, Origin: origin, 'Content-Length': Buffer.byteLength(body) } },
        (r) => { r.resume(); r.on('end', () => res(r.statusCode)); });
      rq.on('error', rej); rq.end(body);
    });
    assert.equal(await status('https://bad-page.example'), 403);
    assert.equal(await status(`http://127.0.0.1:${port}`), 201);
    // preflight is not allowed
    const pre = await fetch(s.base + '/api/user-models', { method: 'OPTIONS', headers: { Origin: 'https://bad-page.example', 'Access-Control-Request-Method': 'POST' } });
    assert.ok(pre.status >= 400);
    assert.equal(pre.headers.get('access-control-allow-origin'), null);
  } finally { s.stop(); }
});

test('a proxy that changes Host: X-Forwarded-Host is used only with VSA3D_TRUST_FORWARDED_HOST=1', { skip: !havePy }, async () => {
  const send = (port, headers) => new Promise((res, rej) => {
    const body = JSON.stringify({ model: ex('cartridge') });
    const rq = http.request({ host: '127.0.0.1', port, path: '/api/user-models', method: 'POST', headers: { ...H, ...headers, 'Content-Length': Buffer.byteLength(body) } },
      (r) => { let b = ''; r.on('data', (d) => { b += d; }); r.on('end', () => res({ status: r.statusCode, body: b })); });
    rq.on('error', rej); rq.end(body);
  });
  const viaProxy = { Origin: 'https://turntable.example.sk', 'X-Forwarded-Host': 'turntable.example.sk' };   // the Host stays 127.0.0.1:port as with Apache without ProxyPreserveHost
  let s = await start();
  try {
    const r = await send(new URL(s.base).port, viaProxy);
    assert.equal(r.status, 403);
    const j = JSON.parse(r.body);
    assert.equal(j.error, 'origin');
    assert.ok(j.message.includes('turntable.example.sk') && /ProxyPreserveHost/.test(j.message), 'the message states the values and the fix');
    assert.ok(/Origin/.test(s.log()), 'the reason is also in the server log');
  } finally { s.stop(); }
  s = await start({ VSA3D_TRUST_FORWARDED_HOST: '1' });
  try {
    const port = new URL(s.base).port;
    assert.equal((await send(port, viaProxy)).status, 201, 'a matching X-Forwarded-Host');
    assert.equal((await send(port, { Origin: 'https://turntable.example.sk', 'X-Forwarded-Host': 'turntable.example.sk, inner.proxy' })).status, 409, 'the first name from the list (the model already exists)');
    assert.equal((await send(port, { Origin: 'https://bad-page.example', 'X-Forwarded-Host': 'turntable.example.sk' })).status, 403, 'a foreign Origin is rejected even with the variable');
    assert.equal((await send(port, { Origin: `http://127.0.0.1:${port}` })).status, 409, 'without X-Forwarded-Host the Host applies (the model already exists)');
  } finally { s.stop(); }
});

test('a setup: the components must be on the server; a component used by a setup cannot be removed', { skip: !havePy }, async () => {
  const s = await start();
  try {
    const setup = ex('setup'); setup.calibrator = true; setup.default = true;
    const r0 = await post(s, setup);
    assert.equal(r0.status, 422);
    assert.equal((await r0.json()).error, 'missing');

    const tok = {};
    for (const cat of ['turntable', 'tonearm', 'headshell', 'cartridge']) {
      const r = await post(s, ex(cat));
      assert.equal(r.status, 201, cat);
      tok[cat] = (await r.json()).token;
    }
    const r = await post(s, setup);
    assert.equal(r.status, 201);
    tok.setup = (await r.json()).token;
    const got = find(await models(s), 'setup', setup.id);
    assert.equal(got.calibrator, false);
    assert.equal(got.default, false);

    const blocked = await del(s, 'cartridge', 'example-cartridge', tok.cartridge);
    assert.equal(blocked.status, 409);
    assert.deepEqual((await blocked.json()).by, ['example-setup']);
    assert.equal((await del(s, 'setup', 'example-setup', tok.setup)).status, 200);
    assert.equal((await del(s, 'cartridge', 'example-cartridge', tok.cartridge)).status, 200);
  } finally { s.stop(); }
});

test('a password for publishing (a new model); updating and removing go by the token', { skip: !havePy }, async () => {
  const s = await start({ VSA3D_PUBLISH_PASSWORD: 'secret password' });
  try {
    const info = await models(s);
    assert.equal(info.publish.passwordRequired, true);
    assert.equal((await post(s, ex('cartridge'))).status, 401);
    assert.equal((await post(s, ex('cartridge'), { 'X-Publish-Password': 'zle' })).status, 401);
    const ok = await post(s, ex('cartridge'), { 'X-Publish-Password': 'secret password' });
    assert.equal(ok.status, 201);
    // updating and removing go by the token (without the password)
    const { token } = await ok.json();
    assert.equal((await put(s, 'cartridge', 'example-cartridge', ex('cartridge'), token)).status, 200);
    assert.equal((await del(s, 'cartridge', 'example-cartridge', token)).status, 200);
  } finally { s.stop(); }
});

test('a damaged or foreign file in the shared models folder does not crash the server', { skip: !havePy }, async () => {
  const s = await start();
  try {
    fs.mkdirSync(path.join(s.dir, 'cartridge'), { recursive: true });
    fs.writeFileSync(path.join(s.dir, 'cartridge', 'rozbity.json'), '{not json');
    fs.writeFileSync(path.join(s.dir, 'cartridge', 'bad-name.json'), JSON.stringify({ ...ex('cartridge'), id: 'other-id' }));
    const m = ex('cartridge'); m.id = 'rucne-pridany'; m.name = 'Added manually';
    fs.writeFileSync(path.join(s.dir, 'cartridge', 'rucne-pridany.json'), JSON.stringify(m));
    const info = await models(s);
    assert.ok(info.errors.some((e) => /rozbity/.test(e)));
    assert.ok(info.errors.some((e) => /bad-name/.test(e)));
    const got = find(info, 'cartridge', 'rucne-pridany');
    assert.equal(got._shared, true);
    // without .meta a model cannot be changed or deleted via the API (nobody knows the owner)
    assert.equal((await put(s, 'cartridge', 'rucne-pridany', m, 'a'.repeat(32))).status, 403);
    assert.equal((await del(s, 'cartridge', 'rucne-pridany', 'a'.repeat(32))).status, 403);
  } finally { s.stop(); }
});

const fakeStorage = () => { const m = new Map(); return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v), dump: () => [...m] }; };

test('ShareClient (the browser side): publish → the token is remembered → update → remove', { skip: !havePy }, async () => {
  const s = await start();
  try {
    const store = fakeStorage();
    const tokens = new ShareTokens(store);
    const c = new ShareClient({ tokens, base: s.base + '/api/user-models' });
    const m = ex('cartridge');
    const r = await c.publish(m);
    assert.equal(r.ok, true);
    assert.ok(tokens.has('cartridge/example-cartridge'));
    assert.ok(store.dump()[0][1].includes(r.token));
    assert.deepEqual([...new ShareTokens(store).keys()], ['cartridge/example-cartridge']);   // survives a page reload

    const dup = await c.publish(m);
    assert.equal(dup.ok, false); assert.equal(dup.error, 'exists');
    assert.equal(tokens.get('cartridge/example-cartridge'), r.token);                      // a duplicate does not overwrite the token

    m.name = 'New name';
    assert.equal((await c.update(m)).ok, true);
    assert.equal(find(await models(s), 'cartridge', 'example-cartridge').name, 'New name');

    // another browser (without the token) changes and removes nothing
    const other = new ShareClient({ tokens: new ShareTokens(fakeStorage()), base: s.base + '/api/user-models' });
    assert.equal((await other.update(m)).error, 'owner');
    assert.equal((await other.remove('cartridge', 'example-cartridge')).error, 'owner');

    const bad = ex('cartridge'); bad.id = 'zle';  bad.groups.body.push({ type: 'virus' });
    const inv = await c.publish(bad);
    assert.equal(inv.error, 'invalid'); assert.ok(inv.problems.length >= 1);

    assert.equal((await c.remove('cartridge', 'example-cartridge')).ok, true);
    assert.equal(tokens.has('cartridge/example-cartridge'), false);
    assert.equal(find(await models(s), 'cartridge', 'example-cartridge'), undefined);
    const offline = await new ShareClient({ tokens, base: 'http://127.0.0.1:1/api/user-models' }).publish(m);
    assert.equal(offline.error, 'network');
  } finally { s.stop(); }
});

test('ShareClient: the password is requested, a wrong password is asked for again, canceling publishes nothing', { skip: !havePy }, async () => {
  const s = await start({ VSA3D_PUBLISH_PASSWORD: 'abc' });
  try {
    const asked = [];
    const mk = (answers) => new ShareClient({ tokens: new ShareTokens(fakeStorage()), base: s.base + '/api/user-models', askPassword: async (bad) => { asked.push(bad); return answers.shift() ?? null; } });
    const cancel = await mk([null]).publish(ex('cartridge'));
    assert.equal(cancel.cancelled, true);
    assert.deepEqual(find(await models(s), 'cartridge', 'example-cartridge'), undefined);

    asked.length = 0;
    const c = mk(['zle', 'abc']);
    const r = await c.publish(ex('cartridge'));
    assert.equal(r.ok, true);
    assert.deepEqual(asked, [false, true]);
    // another model in the same session does not ask for the password again
    asked.length = 0;
    assert.equal((await c.publish(ex('headshell'))).ok, true);
    assert.deepEqual(asked, []);
  } finally { s.stop(); }
});
