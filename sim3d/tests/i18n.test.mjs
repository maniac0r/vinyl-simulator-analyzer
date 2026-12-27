// Interface languages: completeness of the dictionaries, matching placeholders, coverage of the keys in the code and the behavior of tr()/t()/translateDom.
// The source language is English (the translation key is the original English text); lang/sk.json holds the Slovak wording of the original author.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'web');
const readJson = (p) => JSON.parse(fs.readFileSync(path.join(WEB, p), 'utf8'));
const I18N_URL = pathToFileURL(path.join(WEB, 'js', 'i18n.js')).href;
const CODES = ['sk', 'de', 'es', 'hu', 'pl', 'uk', 'fr', 'it', 'ja', 'zh', 'hr', 'sl', 'bg'];     // every language with a dictionary (English needs none)
const norm = (s) => s.replace(/\s+/g, ' ').trim();
const holes = (s) => [...s.matchAll(/\{(\d+)\}/g)].map((m) => m[1]).sort().join(',');
const tags = (s) => [...s.matchAll(/<\/?[a-zA-Z][^>]*>/g)].map((m) => m[0]).sort().join('');
const MC_KEY = 'must be a non-empty string';            // a model-check message: translated into Slovak only

// In Node without a browser the language is always English (identity) - it must be loaded before the tests inject a “browser”.
const en = await import(I18N_URL);

test('without a browser: English, tr/t are the identity (without the context), decimal point', () => {
  assert.equal(en.lang, 'en');
  assert.equal(en.tr('Downforce'), 'Downforce');
  assert.equal(en.t('Overhang {0} mm', 5), 'Overhang 5 mm');
  assert.equal(en.t('Overhang {0} mm'), 'Overhang {0} mm');
  assert.equal(en.tr('left@@m.'), 'left');
  assert.equal(en.t('{0} left@@m.', 3), '3 left');
  assert.equal(en.decLoc(1.5), '1.5');
  assert.equal(en.commaDecimal, false);
});

test('language list: 14 languages, unique codes, the flags exist, English is the default and the source', () => {
  assert.equal(en.LANGS.length, 14);
  assert.deepEqual(en.LANGS.map((l) => l.code).sort(), ['en', ...CODES].sort());
  assert.equal(new Set(en.LANGS.map((l) => l.code)).size, en.LANGS.length);
  assert.equal(en.DEFAULT_LANG, 'en');
  assert.equal(en.SOURCE_LANG, 'en');
  for (const l of en.LANGS) {
    assert.ok(l.name && l.tag, `language ${l.code} has no name or tag`);
    assert.ok(fs.existsSync(path.join(WEB, 'flags', `${l.flag}.svg`)), `the flag ${l.flag}.svg for ${l.code} is missing`);
  }
  assert.ok(fs.existsSync(path.join(WEB, 'flags', 'LICENSE-flag-icons.txt')));
});

const dicts = Object.fromEntries(CODES.map((c) => [c, readJson(`lang/${c}.json`)]));
const FULL = Object.keys(dicts.de);

test('dictionaries: all languages have the same set of keys, Slovak has the model-check messages on top; there is no English dictionary', () => {
  assert.ok(FULL.length > 800, 'the full set of keys is too small');
  assert.ok(!fs.existsSync(path.join(WEB, 'lang', 'en.json')), 'English is the source and needs no dictionary');
  for (const c of CODES) {
    const keys = Object.keys(dicts[c]);
    if (c === 'sk') {
      for (const k of FULL) assert.ok(k in dicts.sk, `sk: the key is missing ${k.slice(0, 60)}`);
      assert.ok(keys.length > FULL.length, 'sk must also contain the model-check messages');
      assert.ok(MC_KEY in dicts.sk && !(MC_KEY in dicts.de));
    } else {
      assert.deepEqual(keys.slice().sort(), FULL.slice().sort(), `${c}: a different set of keys`);
    }
  }
});

test('dictionaries: no empty translation, few untranslated, matching placeholders and tags', () => {
  for (const c of CODES) {
    const d = dicts[c];
    let same = 0;
    for (const [k, v] of Object.entries(d)) {
      assert.equal(typeof v, 'string', `${c}: the value is not a text for ${k.slice(0, 50)}`);
      assert.ok(v.trim(), `${c}: an empty translation for ${k.slice(0, 50)}`);
      assert.ok(!v.includes('@@'), `${c}: a context marker in the translation of ${k.slice(0, 50)}`);
      assert.equal(holes(v), holes(k), `${c}: the placeholders {n} differ: ${k.slice(0, 50)} → ${v.slice(0, 50)}`);
      assert.equal(tags(v), tags(k), `${c}: the HTML tags differ: ${k.slice(0, 50)} → ${v.slice(0, 50)}`);
      if (v === k) same++;
    }
    assert.ok(same / Object.keys(d).length < 0.12, `${c}: too many untranslated texts (${same})`);
  }
});

test('dictionaries: the keys have collapsed whitespace (as tr looks them up)', () => {
  for (const c of CODES) for (const k of Object.keys(dicts[c])) assert.equal(k, norm(k), `${c}: the key does not have collapsed whitespace: ${JSON.stringify(k.slice(0, 60))}`);
});

test('dictionaries: a context ("@@…") is used only for a text that would otherwise collide, and its bare text is never a key', () => {
  const ctx = FULL.filter((k) => k.includes('@@'));
  assert.ok(ctx.length >= 5, 'the context keys are missing');
  for (const k of ctx) assert.match(k, /@@[a-z.]{1,8}$/, `an invalid context: ${k}`);
});

test('code: every text in tl(\'…\') has a translation in the dictionaries', () => {
  const re = /\btl\(\s*(?:'((?:\\.|[^'\\\n])*)'|"((?:\\.|[^"\\\n])*)"|`((?:\\.|[^`\\$])*)`)\s*[,)]/g;
  const dir = path.join(WEB, 'js');
  let n = 0;
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith('.js'))) {
    const src = fs.readFileSync(path.join(dir, f), 'utf8');
    for (const m of src.matchAll(re)) {
      const q = m[1] !== undefined ? "'" : m[2] !== undefined ? '"' : '`';
      const body = m[1] ?? m[2] ?? m[3];
      const key = norm(new Function(`return ${q}${body}${q}`)());
      if (!key) continue;
      n++;
      if (f === 'modelcheck.js') assert.ok(key in dicts.sk, `sk: the translation for ${f} is missing: ${key.slice(0, 70)}`);
      else for (const c of CODES) assert.ok(key in dicts[c], `${c}: the translation for ${f} is missing: ${key.slice(0, 70)}`);
    }
  }
  assert.ok(n > 700, `only ${n} calls of tl() were found`);
});

test('models: the texts in the model files are English and their original Slovak wording is in sk.json', () => {
  const skRe = /[ľščťžýáíéúôäňďĺŕ]/i;
  const bad = [];
  let n = 0, inSk = 0;
  const visit = (v) => {
    if (Array.isArray(v)) v.forEach(visit);
    else if (v && typeof v === 'object') Object.values(v).forEach(visit);
    else if (typeof v === 'string') {
      if (skRe.test(v)) bad.push(v.slice(0, 70));
      if (v.length <= 400) { n++; const key = norm(v); if (key in dicts.sk && !(key in dicts.de)) inSk++; }
    }
  };
  const walk = (d) => {
    for (const f of fs.readdirSync(d)) {
      const p = path.join(d, f);
      if (fs.statSync(p).isDirectory()) walk(p);
      else if (p.endsWith('.json')) { try { visit(JSON.parse(fs.readFileSync(p, 'utf8'))); } catch { /* not a model */ } }
    }
  };
  walk(path.join(WEB, '..', 'models'));
  assert.ok(n >= 1000, `only ${n} texts were found in the models`);
  assert.deepEqual(bad, [], 'the model files must not contain Slovak text');
  assert.ok(inSk >= 400, `only ${inSk} model texts have a Slovak wording in sk.json`);
});

// ---- behavior in a “browser” (injected globals)
const GLOBALS = ['window', 'document', 'location', 'localStorage', 'MutationObserver', 'BroadcastChannel', 'fetch'];
let seq = 0;
async function loadAs({ search = '', stored = null } = {}) {
  const orig = Object.fromEntries(GLOBALS.map((g) => [g, Object.getOwnPropertyDescriptor(globalThis, g)]));
  const store = new Map(stored ? [['vsa3d.lang', stored]] : []);
  const htmlEl = { nodeType: 1, nodeName: 'HTML', lang: '', firstChild: null, getAttribute: () => null, closest: () => null };
  const put = (k, v) => Object.defineProperty(globalThis, k, { value: v, configurable: true, writable: true });
  put('window', {});
  put('document', { readyState: 'complete', documentElement: htmlEl, addEventListener() {} });
  put('location', { search, reload() {} });
  put('localStorage', { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => { store.set(k, String(v)); } });
  put('MutationObserver', class { observe() {} });
  put('BroadcastChannel', class { postMessage() {} });
  put('fetch', async (u) => {
    const p = fileURLToPath(u);
    if (!fs.existsSync(p)) return { ok: false };
    return { ok: true, json: async () => JSON.parse(fs.readFileSync(p, 'utf8')) };
  });
  try {
    const m = await import(`${I18N_URL}?case=${++seq}`);
    return { m, store, htmlEl };
  } finally {
    for (const g of GLOBALS) { if (orig[g]) Object.defineProperty(globalThis, g, orig[g]); else delete globalThis[g]; }
  }
}

test('language choice: English by default, ?lang= takes precedence and is stored, a stored language, an invalid code', async () => {
  assert.equal((await loadAs()).m.lang, 'en');
  const a = await loadAs({ search: '?lang=de', stored: 'ja' });
  assert.equal(a.m.lang, 'de');
  assert.equal(a.store.get('vsa3d.lang'), 'de');
  assert.equal((await loadAs({ stored: 'ja' })).m.lang, 'ja');
  assert.equal((await loadAs({ search: '?lang=xx' })).m.lang, 'en');
  assert.equal((await loadAs({ search: '?lang=xx', stored: 'bg' })).m.lang, 'bg');
  assert.equal((await loadAs({ search: '?lang=sk' })).m.lang, 'sk');
  assert.equal((await loadAs({ search: '?lang=en', stored: 'sk' })).m.lang, 'en');
});

test('English in a browser: nothing is downloaded or translated, the context is stripped', async () => {
  const { m, htmlEl } = await loadAs({ search: '?lang=en' });
  assert.equal(m.lang, 'en');
  assert.equal(m.tr('Overhang'), 'Overhang');
  assert.equal(m.tr('left@@m.'), 'left');
  assert.equal(m.tr('  Manufacturer: '), '  Manufacturer: ');
  assert.equal(m.commaDecimal, false);
  assert.equal(htmlEl.lang, '', 'the page language is left as it is for the source language');
});

for (const code of CODES) {
  test(`language ${code}: tr/t, spaces at the edges, the English fallback, the decimal separator, the language tag, the context`, async () => {
    const { m, htmlEl } = await loadAs({ search: `?lang=${code}` });
    assert.equal(m.lang, code);
    assert.equal(htmlEl.lang, m.langInfo.tag);
    const d = dicts[code];
    const plain = FULL.find((k) => !k.includes('{') && !k.includes('@@') && d[k] !== k && k.length > 6);
    assert.equal(m.tr(plain), d[plain]);
    assert.equal(m.tr(`  ${plain} `), `  ${d[plain]} `);
    const withHole = FULL.find((k) => k.includes('{0}') && !k.includes('{1}') && !k.includes('@@'));
    const out = m.t(withHole, 'ZZ');
    assert.ok(out.includes('ZZ') && !out.includes('{0}'), `t() did not insert the value: ${out}`);
    assert.equal(m.t('A nonexistent key xyz {0}', 7), 'A nonexistent key xyz 7');
    assert.equal(m.tr('A nonexistent key xyz'), 'A nonexistent key xyz');
    assert.equal(m.tr('A nonexistent key xyz@@m.'), 'A nonexistent key xyz', 'a missing translation shows the text without its context');
    assert.equal(m.tr(MC_KEY), code === 'sk' ? dicts.sk[MC_KEY] : MC_KEY);        // model-check messages: Slovak, otherwise English
    const ctxKey = FULL.find((k) => k.includes('@@') && d[k] !== k);
    assert.equal(m.tr(ctxKey), d[ctxKey]);
    assert.equal(m.commaDecimal, m.LANGS.find((l) => l.code === code).comma);
    assert.equal(m.decLoc(1.5), m.commaDecimal ? '1,5' : '1.5');
  });
}

test('translateDom: translates the text and the attributes, skips [data-notr] and scripts', async () => {
  const { m } = await loadAs({ search: '?lang=de' });
  const key = FULL.find((k) => !k.includes('{') && !k.includes('@@') && dicts.de[k] !== k && k.length > 6);
  const text = (data, parent = 'DIV') => ({ nodeType: 3, data, parentNode: { nodeName: parent } });
  const el = (nodeName, attrs = {}, kids = [], notr = false) => {
    const e = { nodeType: 1, nodeName, attrs: { ...attrs }, firstChild: null, nextSibling: null,
      getAttribute(a) { return this.attrs[a] ?? null; }, setAttribute(a, v) { this.attrs[a] = v; },
      closest(sel) { return sel === '[data-notr]' && notr ? this : null; } };
    let prev = null;
    for (const k of kids) { k.parentNode = e; if (prev) prev.nextSibling = k; else e.firstChild = k; prev = k; }
    return e;
  };
  const t1 = text(key), t2 = text(key), t3 = text(` ${key} `);
  const root = el('DIV', { title: key }, [t1, el('SCRIPT', {}, [t2]), el('SPAN', {}, [t3]), el('UL', {}, [text(key, 'UL')], true)]);
  m.translateDom(root);
  assert.equal(t1.data, dicts.de[key]);
  assert.equal(t2.data, key, 'the content of <script> must not be translated');
  assert.equal(t3.data, ` ${dicts.de[key]} `);
  assert.equal(root.attrs.title, dicts.de[key]);
  assert.equal(root.firstChild.nextSibling.nextSibling.nextSibling.firstChild.data, key, '[data-notr] must not be translated');
});
