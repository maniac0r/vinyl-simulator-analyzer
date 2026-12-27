// The “Custom models” window: uploading models (files, text pasted from an LLM), checking them, the list of stored models and the guides for working with an LLM.
// The models are stored in the browser (usermodels.js). No code from the uploaded files is run - a model is only data (JSON).
import { parseUpload, assembleBatch, normalizeModel, validateModel, checkSetup, reportForLlm, SLOT_CATEGORY } from './modelcheck.js';
import { t as tl, locale } from './i18n.js';

const CAT_NAME = { setup: tl('setup'), turntable: tl('turntable'), tonearm: tl('tonearm'), headshell: 'headshell', cartridge: tl('cartridge'), accessory: tl('accessories') };
const EXAMPLES = ['turntable', 'tonearm', 'headshell', 'cartridge', 'setup'].map((c) => `docs/examples/${c}-example.json`);
const el = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.filter((x) => x != null));
  return e;
};

export async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* below */ }
  const ta = el('textarea', { value: text, style: 'position:fixed;left:-999px;top:0' });
  document.body.append(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { /* nothing */ }
  ta.remove();
  return ok;
}

// ---------------------------------------------------------------- a small markdown to DOM converter (headings, lists, code, bold, `code`)
function inline(text) {
  const out = [];
  for (const part of text.split(/(`[^`]+`|\*\*[^*]+\*\*)/)) {
    if (!part) continue;
    if (part.startsWith('`')) out.push(el('code', {}, part.slice(1, -1)));
    else if (part.startsWith('**')) out.push(el('b', {}, part.slice(2, -2)));
    else out.push(part);
  }
  return out;
}

export function renderMarkdown(md, { copyButtons = true } = {}) {
  const root = el('div', { class: 'md' });
  const lines = md.replace(/\r/g, '').split('\n');
  let i = 0, list = null, para = [];
  const flushPara = () => { if (para.length) { root.append(el('p', {}, ...inline(para.join(' ')))); para = []; } };
  const flushList = () => { list = null; };
  while (i < lines.length) {
    const ln = lines[i];
    if (/^```/.test(ln)) {
      flushPara(); flushList();
      const buf = [];
      for (i++; i < lines.length && !/^```/.test(lines[i]); i++) buf.push(lines[i]);
      i++;
      const code = buf.join('\n');
      const pre = el('pre', {}, el('code', {}, code));
      root.append(el('div', { class: 'codebox' }, copyButtons ? el('button', { class: 'copy', type: 'button', onclick: async (ev) => {
        const b = ev.currentTarget; b.textContent = (await copyText(code)) ? tl('Copied ✓') : tl('Failed'); setTimeout(() => { b.textContent = tl('Copy'); }, 1600);
      } }, tl('Copy')) : null, pre));
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(ln);
    if (h) { flushPara(); flushList(); root.append(el('h' + Math.min(4, h[1].length + 1), {}, ...inline(h[2]))); i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(ln) && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] || '')) {              // a table: the header, the separator, the rows
      flushPara(); flushList();
      const cells = (t) => t.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
      const head = cells(ln), rows = [];
      for (i += 2; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++) rows.push(cells(lines[i]));
      root.append(el('table', {}, el('thead', {}, el('tr', {}, ...head.map((c) => el('th', {}, ...inline(c))))),
        el('tbody', {}, ...rows.map((r) => el('tr', {}, ...r.map((c) => el('td', {}, ...inline(c))))))));
      continue;
    }
    const li = /^(\s*)([-*]|\d+\.)\s+(.*)$/.exec(ln);
    if (li) {
      flushPara();
      const ordered = /\d/.test(li[2]), nested = li[1].length >= 2;
      if (!list || (!nested && list.ordered !== ordered)) { const e = el(ordered ? 'ol' : 'ul', {}); root.append(e); list = { e, ordered, last: null }; }
      const item = el('li', {}, ...inline(li[3]));
      if (nested && list.last) { let sub = list.last.querySelector(':scope > ul'); if (!sub) { sub = el('ul', {}); list.last.append(sub); } sub.append(item); } else { list.e.append(item); list.last = item; }
      i++; continue;
    }
    if (!ln.trim()) { flushPara(); flushList(); i++; continue; }
    if (list && /^\s+\S/.test(ln) && list.last) { list.last.append(' ', ...inline(ln.trim())); i++; continue; }   // the continuation of an item
    flushList(); para.push(ln.trim()); i++;
  }
  flushPara();
  return root;
}

// ---------------------------------------------------------------- the window
export function initModelDialog({ userModels, builtinKeys, sharedKeys = () => new Set(), ownedKeys = () => new Set(), allModels, onChanged, useModel,
  share = null, shareInfo = () => ({ enabled: false, reason: '' }), sharedModels = () => [], invalidShared = () => [], reloadServer = async () => {},
  fetchText = async (u) => (await fetch(u)).text() }) {
  let dlg = null, tab = 'upload', entries = [], problems = [], note = null, mineNote = null, busy = false, docCache = {};
  const parts = {};

  const known = () => [...allModels(), ...entries.map((e) => e.model)];
  const keyOf = (m) => `${m.category}/${m.id}`;

  function revalidate() {
    const list = known();
    const has = (c, i) => list.some((m) => m && m.category === c && m.id === i);
    for (const e of entries) {
      const r = validateModel(e.model, { has });
      e.issues = r.issues.slice();
      const k = e.model && keyOf(e.model);
      if (e.model && builtinKeys().has(k)) e.issues.unshift({ level: 'error', path: '$.id', msg: tl('id "{0}" already belongs to a built-in model - change it (below) or use another', e.model.id) });
      else if (e.model && sharedKeys().has(k) && !ownedKeys().has(k)) e.issues.unshift({ level: 'error', path: '$.id', msg: tl('id "{0}" is already used by a model that someone else published on the server - change it (below)', e.model.id) });
      else if (e.model && sharedKeys().has(k)) e.issues.push({ level: 'warn', path: '$.id', msg: tl('updates your model published on the server - after adding, publish it again with the "Update on server" button in the My models tab') });
      else if (e.model && userModels.has(e.model.category, e.model.id)) e.issues.push({ level: 'warn', path: '$.id', msg: tl('replaces your already saved model with the same id') });
      if (e.model?.category === 'setup') e.issues.push(...checkSetup(e.model, list.filter((m) => m && m.category)));
      e.errors = e.issues.filter((x) => x.level === 'error').length;
      e.warnings = e.issues.filter((x) => x.level === 'warn').length;
      if (e.errors) e.include = false; else if (e.include == null) e.include = true;
    }
  }

  async function analyze(sources) {
    const docs = [];
    problems = [];
    note = null;
    for (const s of sources) {
      const r = parseUpload(s.text);
      docs.push(...r.models);
      problems.push(...r.problems.map((p) => (sources.length > 1 || s.name ? `${s.name || 'text'}: ${p}` : p)));
    }
    const asm = assembleBatch(docs, userModels.list());
    problems.push(...asm.problems);
    entries = asm.models.map((m) => (m && typeof m === 'object' && !Array.isArray(m) ? { model: normalizeModel(m), include: null } : { model: m, include: false }));
    revalidate();
    render();
  }

  function renameId(entry, newId) {
    const old = entry.model.id, cat = entry.model.category;
    entry.model.id = newId.trim();
    for (const e of entries) {                              // the setups in the same batch point to the new id
      if (e.model?.category !== 'setup' || !e.model.slots) continue;
      for (const [slot, id] of Object.entries(e.model.slots)) if (SLOT_CATEGORY[slot] === cat && id === old) e.model.slots[slot] = entry.model.id;
    }
    entry.include = null;
    revalidate(); render();
  }

  async function addSelected() {
    const todo = entries.filter((e) => e.include && !e.errors);
    for (const e of todo) await userModels.put(e.model);
    const added = todo.map((e) => e.model);
    entries = []; problems = [];
    note = { added };
    await onChanged(added);
    render();
  }

  // ------------------------------------------------------------ the model cards
  function issueList(issues) {
    const shown = issues.slice(0, 40);
    return el('ul', { class: 'issues' }, ...shown.map((i) => el('li', { class: i.level }, el('code', {}, i.path), ' ', i.msg)),
      issues.length > shown.length ? el('li', { class: 'note' }, tl('… and {0} more', issues.length - shown.length)) : null);
  }

  function card(e) {
    const m = e.model;
    if (!m || typeof m !== 'object') return el('div', { class: 'mcard bad' }, el('b', {}, tl('✕ the item is not an object')));
    const ok = !e.errors;
    const head = el('div', { class: 'mhead' },
      el('input', { type: 'checkbox', checked: !!e.include, disabled: !ok, title: ok ? tl('Add this model') : tl('A model with an error cannot be added'), onchange: (ev) => { e.include = ev.target.checked; render(); } }),
      el('span', { class: 'badge ' + (ok ? 'ok' : 'bad') }, ok ? (e.warnings ? tl('✓ with warnings') : tl('✓ OK')) : `✕ ${e.errors} ${e.errors === 1 ? tl('error') : tl('errors')}`),
      el('b', {}, m.name || tl('(untitled)')), el('span', { class: 'note' }, ` ${CAT_NAME[m.category] || m.category} · ${m.id || '?'}`),
      el('span', { class: 'note mright' }, `${e.model.groups ? Object.values(e.model.groups).reduce((s, g) => s + (Array.isArray(g) ? g.length : 0), 0) + ' ' + tl('parts') : ''}`));
    const kids = [head];
    if (builtinKeys().has(keyOf(m)) || (sharedKeys().has(keyOf(m)) && !ownedKeys().has(keyOf(m)))) {
      const inp = el('input', { type: 'text', value: `${m.id}-my`, size: 30 });
      kids.push(el('div', { class: 'rename' }, tl('New id: '), inp, el('button', { type: 'button', onclick: () => renameId(e, inp.value) }, tl('Apply'))));
    }
    if (e.issues.length) kids.push(el('details', { open: !ok }, el('summary', {}, tl('{0} errors, {1} warnings', e.errors, e.warnings)), issueList(e.issues)));
    return el('div', { class: 'mcard ' + (ok ? 'ok' : 'bad') }, ...kids);
  }

  function reportText() {
    const lab = (m) => (m && m.category ? `${m.category}/${m.id}` : 'model');
    const items = entries.filter((e) => e.errors || e.warnings).map((e) => ({ label: lab(e.model), issues: e.issues }));
    if (problems.length) items.unshift({ label: 'file', problems });
    return reportForLlm(items);
  }

  // ------------------------------------------------------------ the tabs
  function uploadTab() {
    const box = el('div', {});
    const ta = el('textarea', { class: 'paste', placeholder: tl('Paste the model JSON or the whole LLM response here (```json blocks are found automatically) …'), rows: 5 });
    const file = el('input', { type: 'file', multiple: true, accept: '.json,.txt,.md,application/json,text/plain', hidden: true, onchange: async (ev) => { await readFiles([...ev.target.files]); ev.target.value = ''; } });
    const drop = el('div', { class: 'drop', tabindex: 0, onclick: () => file.click(), onkeydown: (ev) => { if (ev.key === 'Enter' || ev.key === ' ') file.click(); } },
      tl('Drag files here '), el('b', {}, '.json'), tl(' or click and select (several at once is fine: turntable, arm, headshell, cartridge, setup).'));
    drop.addEventListener('dragover', (ev) => { ev.preventDefault(); drop.classList.add('over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('over'));
    drop.addEventListener('drop', async (ev) => { ev.preventDefault(); drop.classList.remove('over'); await readFiles([...ev.dataTransfer.files]); });
    async function readFiles(files) { if (files.length) await analyze(await Promise.all(files.map(async (f) => ({ name: f.name, text: await f.text() })))); }
    box.append(
      el('p', { class: 'note' }, tl('A model is just a JSON data file (format vsa3d-model/1) - no code is run from it. It is stored only in this browser; nobody shows it to other users of the server.')),
      drop, file,
      el('div', { class: 'pasterow' }, ta, el('div', { class: 'col' },
        el('button', { type: 'button', class: 'primary', onclick: () => analyze([{ name: '', text: ta.value }]) }, tl('Check the pasted text')),
        el('button', { type: 'button', onclick: async () => { try { await analyze(await Promise.all(EXAMPLES.map(async (u) => ({ name: u.split('/').pop(), text: await fetchText(u) })))); } catch (err) { problems = [tl('failed to load the examples: ') + err.message]; render(); } } }, tl('Load the example set')))));
    if (note?.added) {
      const a = note.added;
      box.append(el('div', { class: 'okbox' }, el('b', {}, tl('✓ Added: {0}', a.length)), ' ', a.map((m) => m.name).join(', ') + '. ',
        ...a.filter((m) => m.category === 'setup').map((m) => el('button', { type: 'button', class: 'primary', onclick: () => { useModel(m); dlg.close(); } }, tl('Show the setup "{0}"', m.name))),
        ...(a.some((m) => m.category === 'setup') ? [] : a.map((m) => el('button', { type: 'button', onclick: () => { useModel(m); } }, tl('Apply: {0}', m.name))))));
    }
    if (problems.length) box.append(el('div', { class: 'errbox' }, el('b', {}, tl('Failed to read the file:')), el('ul', {}, ...problems.map((p) => el('li', {}, p)))));
    if (entries.length) {
      box.append(...entries.map(card));
      const n = entries.filter((e) => e.include && !e.errors).length;
      const bad = entries.some((e) => e.errors) || problems.length;
      box.append(el('div', { class: 'actions' },
        el('button', { type: 'button', class: 'primary', disabled: !n, onclick: addSelected }, n ? tl('Add {0} {1}', n, n === 1 ? tl('model') : n < 5 ? tl('models@@few') : tl('models')) : tl('Nothing to add')),
        bad || entries.some((e) => e.warnings) ? el('button', { type: 'button', title: tl('Copies the list of errors and warnings; paste it into your LLM and ask for a fix'), onclick: async (ev) => { const b = ev.currentTarget; b.textContent = (await copyText(reportText())) ? tl('Copied ✓ - paste into the LLM') : tl('Failed'); } }, tl('Copy errors for the LLM')) : null));
    } else if (!problems.length && !note) box.append(el('p', { class: 'note' }, tl('Tip: first look at the "LLM materials" and "LLM specification" tabs - they explain how to get a good model from an LLM.')));
    return box;
  }

  const clean = (m) => normalizeModel(m);
  function download(m) {
    const a = el('a', { href: URL.createObjectURL(new Blob([JSON.stringify(clean(m), null, 1)], { type: 'application/json' })), download: `${m.id}.json` });
    a.click(); URL.revokeObjectURL(a.href);
  }
  const serverHas = (cat, id) => allModels().some((m) => m.category === cat && m.id === id && (m._shared || (!m._user)));
  const shortIssues = (issues) => issues.slice(0, 5).map((i) => `${i.path} ${i.msg}`).join('; ');

  // Publishing (or updating) a model on the server; for a setup also its custom components that are not yet published.
  async function publish(m) {
    const todo = [];
    if (m.category === 'setup') {
      for (const [slot, id] of Object.entries(m.slots || {})) {
        if (id === 'none') continue;
        const cat = SLOT_CATEGORY[slot], loc = userModels.get(cat, id);
        if (serverHas(cat, id) && !(loc && ownedKeys().has(`${cat}/${id}`))) continue;
        if (loc) { if (!todo.some((x) => x.category === cat && x.id === id)) todo.push(loc); } else { mineNote = { kind: 'err', msg: tl('The setup refers to the model {0}/{1}, which is neither on the server nor among your models.', cat, id) }; return render(); }
      }
    }
    todo.push(m);
    for (let i = 0; i < todo.length; i++) todo[i] = clean(todo[i]);          // without the _user/_file/_added flags
    const list = allModels();
    for (const x of todo) {
      const r = validateModel(x, { has: (c, i) => list.some((q) => q.category === c && q.id === i) });
      if (r.errors) { mineNote = { kind: 'err', msg: tl('The model "{0}" has errors and cannot be published: {1}', x.name, shortIssues(r.issues.filter((i) => i.level === 'error'))) }; return render(); }
    }
    const lines = todo.map((x) => `• ${CAT_NAME[x.category]}: ${x.name}${ownedKeys().has(keyOf(x)) ? tl(' (update)') : ''}`).join('\n');
    if (!confirm(tl('Publish on the server: {0} Everyone who uses this server will see them and be able to use them. You will be able to change or remove them only from this browser (the owner token is stored in it; if you clear the browser data you lose it, and only the administrator can then remove the model).', lines))) return;
    busy = true; mineNote = { kind: 'info', msg: tl('Publishing …') }; render();
    const done = [];
    let fail = null;
    for (const x of todo) {
      let r = ownedKeys().has(keyOf(x)) ? await share.update(x) : await share.publish(x);
      if (!r.ok && r.status === 404 && ownedKeys().has(keyOf(x))) r = await share.publish(x);          // the administrator has removed it in the meantime
      if (!r.ok) { fail = r; fail.model = x; break; }
      await userModels.remove(x.category, x.id);                                                         // the copy is now on the server
      done.push(x);
    }
    try { await reloadServer(); } catch (e) { console.warn(e); }
    busy = false;
    if (fail) {
      const extra = fail.problems?.length ? ' ' + fail.problems.slice(0, 5).join('; ') : '';
      mineNote = { kind: 'err', msg: `${fail.cancelled ? tl('Publishing was cancelled (password).') : tl('The model "{0}" was not published: {1}{2}', fail.model.name, fail.message, extra)}${done.length ? tl(' Already published: {0}.', done.map((x) => x.name).join(', ')) : ''}` };
    } else mineNote = { kind: 'ok', msg: tl('✓ Published on the server: {0}. Other users can now see them too.', done.map((x) => x.name).join(', ')) };
    render();
  }

  async function unpublish(m) {
    if (!confirm(tl('Remove the model "{0}" from the server? Other users will stop seeing it. A copy will be saved in this browser, so you can edit it and publish it again.', m.name))) return;
    const had = userModels.has(m.category, m.id);
    if (!had) await userModels.put(clean(m));
    busy = true; mineNote = { kind: 'info', msg: tl('Removing …') }; render();
    const r = await share.remove(m.category, m.id);
    if (!r.ok && r.status !== 404 && !had) await userModels.remove(m.category, m.id);                 // it failed - no duplicate
    try { await reloadServer(); } catch (e) { console.warn(e); }
    busy = false;
    mineNote = r.ok || r.status === 404 ? { kind: 'ok', msg: tl('✓ The model "{0}" has been removed from the server; the copy is among your models.', m.name) } : { kind: 'err', msg: tl('Failed to remove: {0}', r.message) };
    render();
  }

  function mineTab() {
    const info = shareInfo();
    const box = el('div', {});
    if (!userModels.persistent) box.append(el('div', { class: 'errbox' }, tl('Browser storage (IndexedDB) is not available - models last only until the page is closed (private mode?).')));
    if (mineNote) box.append(el('div', { class: mineNote.kind === 'err' ? 'errbox' : 'okbox' }, mineNote.msg));
    const list = userModels.list();
    box.append(el('h4', {}, tl('In this browser ({0})', list.length)));
    box.append(el('p', { class: 'note' }, info.enabled
      ? tl('Only you can see these models. The "Publish on server" button makes them available to all users of the server.')
      : tl('Only you can see these models. Publishing on the server is not enabled: {0}.', info.reason || tl('the server does not support it'))));
    if (!list.length) box.append(el('p', { class: 'note' }, tl('You do not have any custom models yet. You add them in the "Upload" tab.')));
    for (const m of list) {
      const k = keyOf(m), owned = ownedKeys().has(k);
      const shadowed = builtinKeys().has(k) || (sharedKeys().has(k) && !owned);
      box.append(el('div', { class: 'mcard ok' }, el('div', { class: 'mhead' },
        el('b', {}, m.name), el('span', { class: 'note' }, ` ${CAT_NAME[m.category]} · ${m.id} · ${new Date(m._added).toLocaleString(locale)} · ${(JSON.stringify(m).length / 1024).toFixed(0)} kB`),
        shadowed ? el('span', { class: 'badge bad' }, builtinKeys().has(k) ? tl('overridden by a built-in model') : tl('overridden by a shared model by another author')) : null,
        owned ? el('span', { class: 'badge ok' }, tl('edited version of your shared model')) : null,
        el('span', { class: 'mright' },
          !shadowed ? el('button', { type: 'button', onclick: () => { useModel(m); dlg.close(); } }, tl('Apply')) : null,
          !shadowed && info.enabled && share ? el('button', { type: 'button', class: 'primary', disabled: busy, onclick: () => publish(m) }, owned ? tl('Update on server') : tl('Publish on server')) : null,
          el('button', { type: 'button', onclick: () => download(m) }, tl('Download')),
          el('button', { type: 'button', onclick: async () => { if (confirm(tl('Delete the model "{0}" from this browser?', m.name))) { await userModels.remove(m.category, m.id); await onChanged([]); render(); } } }, tl('Delete'))))));
    }
    if (list.length) box.append(el('div', { class: 'actions' }, el('button', { type: 'button', onclick: async () => { if (confirm(tl('Delete all custom models from this browser? (Those published on the server will remain.)'))) { await userModels.clear(); await onChanged([]); render(); } } }, tl('Delete all mine'))));

    const shared = sharedModels();
    box.append(el('h4', {}, tl('Shared on the server ({0})', shared.length)));
    if (!shared.length) box.append(el('p', { class: 'note' }, info.enabled ? tl('Nobody has published anything yet.') : tl('There are no shared models on this server.')));
    else box.append(el('p', { class: 'note' }, tl('Everyone can see and use these models. Only their author can remove or update them.')));
    for (const m of shared.slice().sort((a, b) => (a._added < b._added ? 1 : -1))) {
      const owned = ownedKeys().has(keyOf(m));
      box.append(el('div', { class: 'mcard ok' }, el('div', { class: 'mhead' },
        el('b', {}, m.name), el('span', { class: 'note' }, ` ${CAT_NAME[m.category]} · ${m.id} · ${new Date(m._added).toLocaleString(locale)}`),
        owned ? el('span', { class: 'badge ok' }, tl('yours')) : null,
        el('span', { class: 'mright' },
          el('button', { type: 'button', onclick: () => { useModel(m); dlg.close(); } }, tl('Apply')),
          el('button', { type: 'button', onclick: () => download(m) }, tl('Download')),
          owned && share ? el('button', { type: 'button', disabled: busy, onclick: () => unpublish(m) }, tl('Remove from server')) : null))));
    }
    const bad = invalidShared();
    if (bad.length) box.append(el('details', { class: 'mcard bad' }, el('summary', {}, tl('Not shown: {0} shared models (they fail the check)', bad.length)),
      el('ul', { class: 'issues' }, ...bad.map((b) => el('li', { class: 'error' }, el('code', {}, keyOf(b.model)), ' ', shortIssues(b.issues))))));
    return box;
  }

  function docTab(file, intro, { raw }) {
    const box = el('div', {}, intro);
    const slot = el('div', { class: 'docbody' }, el('p', { class: 'note' }, tl('Loading …')));
    box.append(slot);
    (docCache[file] ? Promise.resolve(docCache[file]) : fetchText(file)).then((txt) => {
      docCache[file] = txt;
      if (raw) {
        slot.replaceChildren(el('div', { class: 'actions' },
          el('button', { type: 'button', class: 'primary', onclick: async (ev) => { const b = ev.currentTarget; b.textContent = (await copyText(txt)) ? tl('Copied ✓') : tl('Failed'); setTimeout(() => { b.textContent = tl('Copy the whole specification'); }, 1800); } }, tl('Copy the whole specification')),
          el('a', { class: 'btn', href: file, download: file.split('/').pop() }, tl('Download as .md')),
          el('span', { class: 'note' }, tl('{0} kB, ≈ {1}k tokens', (txt.length / 1024).toFixed(0), Math.round(txt.length / 3.6 / 1000)))),
          el('pre', { class: 'specpre' }, txt));
      } else slot.replaceChildren(renderMarkdown(txt));
    }).catch((err) => slot.replaceChildren(el('p', { class: 'errbox' }, tl('The document could not be loaded: ') + err.message)));
    return box;
  }

  const TABS = [
    ['upload', tl('Upload')],
    ['mine', () => tl('My and shared models ({0}/{1})', userModels.list().length, sharedModels().length)],
    ['spec', tl('LLM specification')],
    ['guide', tl('LLM materials')],
  ];

  function render() {
    if (!dlg) return;
    parts.tabs.replaceChildren(...TABS.map(([id, label]) => el('button', { type: 'button', class: tab === id ? 'active' : '', onclick: () => { tab = id; mineNote = id === 'mine' ? mineNote : null; render(); } }, typeof label === 'function' ? label() : label)));
    const body = tab === 'upload' ? uploadTab() : tab === 'mine' ? mineTab()
      : tab === 'spec' ? docTab('docs/model-spec-llm.md', el('p', { class: 'note' }, tl('This is the complete description of the format for your LLM (ChatGPT, Claude, Gemini …). Copy it into the conversation as the first message, then attach the source materials (manual, drawing, photos) and write which component it should create.')), { raw: true })
        : docTab('docs/model-materials.md', el('p', { class: 'note' }, tl('What to prepare and how to run the conversation with the LLM to get the most faithful model.')), { raw: false });
    parts.body.replaceChildren(body);
  }

  function build() {
    parts.tabs = el('div', { class: 'mtabs' });
    parts.body = el('div', { class: 'mbody' });
    dlg = el('dialog', { id: 'modelDlg' },
      el('div', { class: 'mtitle' }, el('b', {}, tl('Custom models of turntable, arm and cartridge')), el('button', { type: 'button', class: 'x', title: tl('Close (Esc)'), onclick: () => dlg.close() }, '✕')),
      parts.tabs, parts.body);
    dlg.addEventListener('click', (ev) => { if (ev.target === dlg) dlg.close(); });
    document.body.append(dlg);
  }

  return {
    open(which) {
      if (!dlg) build();
      if (which) tab = which;
      render();
      if (!dlg.open) dlg.showModal();
    },
    refresh: render,
    analyze,
  };
}
