// Interface languages of sim3d.
//
// The translation key is the original English text (as in gettext): t('Vertical tracking force (VTF)') returns the text in the chosen
// language and, when a translation is missing, stays English. A text with values has placeholders {0}, {1} …: t('Overhang {0} mm', x).
// When two different source wordings would have the same English text (e.g. a masculine and a feminine form), the second one carries a
// context after "@@" (t('left@@m.')); the context is never displayed.
// The dictionaries are in lang/<code>.json ({ "English text": "translation" }); lang/sk.json holds the Slovak wording of the original author.
// Static texts (index.html, groove.html and everything the code puts into the page as text or as a title / placeholder /
// aria-label / alt attribute) are translated automatically by `translateDom` using the same keys (the text is compared after collapsing whitespace).
//
// Changing the language reloads the page (setLang), so the texts in tables and drawings need not be redrawn at run time.
// In Node (tests) and without a browser the language is always English and nothing is downloaded.

export const LANGS = [
  { code: 'sk', name: 'Slovenčina', flag: 'sk', tag: 'sk', comma: true },
  { code: 'en', name: 'English', flag: 'gb', tag: 'en', comma: false },
  { code: 'de', name: 'Deutsch', flag: 'de', tag: 'de', comma: true },
  { code: 'es', name: 'Español', flag: 'es', tag: 'es', comma: true },
  { code: 'hu', name: 'Magyar', flag: 'hu', tag: 'hu', comma: true },
  { code: 'pl', name: 'Polski', flag: 'pl', tag: 'pl', comma: true },
  { code: 'uk', name: 'Українська', flag: 'ua', tag: 'uk', comma: true },
  { code: 'fr', name: 'Français', flag: 'fr', tag: 'fr', comma: true },
  { code: 'it', name: 'Italiano', flag: 'it', tag: 'it', comma: true },
  { code: 'ja', name: '日本語', flag: 'jp', tag: 'ja', comma: false },
  { code: 'zh', name: '中文', flag: 'cn', tag: 'zh-CN', comma: false },
  { code: 'hr', name: 'Hrvatski', flag: 'hr', tag: 'hr', comma: true },
  { code: 'sl', name: 'Slovenščina', flag: 'si', tag: 'sl', comma: true },
  { code: 'bg', name: 'Български', flag: 'bg', tag: 'bg', comma: true },
];
export const SOURCE_LANG = 'en';            // the language of the source texts in the code
export const DEFAULT_LANG = 'en';           // the language for new visitors
export const STORE_KEY = 'vsa3d.lang';
const BROWSER = typeof document !== 'undefined' && typeof window !== 'undefined';

const norm = (s) => s.replace(/\s+/g, ' ').trim();
const byCode = (c) => LANGS.find((l) => l.code === c);

function chooseLang() {
  if (!BROWSER) return SOURCE_LANG;
  let c = null;
  try { c = new URLSearchParams(location.search).get('lang'); } catch { /* no address */ }
  if (c && byCode(c)) { try { localStorage.setItem(STORE_KEY, c); } catch { /* private mode */ } return c; }
  try { c = localStorage.getItem(STORE_KEY); } catch { c = null; }
  return c && byCode(c) ? c : DEFAULT_LANG;
}

export const lang = chooseLang();
export const langInfo = byCode(lang) || byCode(SOURCE_LANG);
let dict = new Map();

async function loadDict(code) {
  try {
    const r = await fetch(new URL(`../lang/${code}.json`, import.meta.url));
    if (!r.ok) return new Map();
    const o = await r.json();
    return new Map(Object.entries(o).map(([k, v]) => [norm(k), v]));
  } catch { return new Map(); }
}

if (BROWSER && lang !== SOURCE_LANG) {
  dict = await loadDict(lang);
  document.documentElement.lang = langInfo.tag;
}

const cache = new Map();
function lookup(core) { return dict.get(core); }
const bare = (s) => (s.includes('@@') ? s.replace(/@@[a-z.]{1,8}$/, '') : s);       // the text without its context

// the translation without substituting values; keeps the spaces at the edges (texts like 'Manufacturer: ')
export function tr(src) {
  if (lang === SOURCE_LANG) return bare(src);
  let o = cache.get(src);
  if (o === undefined) {
    const m = /^(\s*)([\s\S]*?)(\s*)$/.exec(src);
    const x = lookup(norm(m[2]));
    o = x == null ? bare(src) : m[1] + x + m[3];
    if (cache.size > 6000) cache.clear();               // texts with changing numbers would fill the memory endlessly
    cache.set(src, o);
  }
  return o;
}

export function t(src, ...args) {
  const o = tr(src);
  return args.length ? o.replace(/\{(\d+)\}/g, (m, i) => (args[i] !== undefined && args[i] !== null ? args[i] : m)) : o;
}

// decimal comma / point according to the language: a text with numbers from toFixed (a point) → the text in the form of the given language
export const commaDecimal = langInfo.comma;
export const locale = langInfo.tag === 'sk' ? 'sk-SK' : langInfo.tag;       // pre toLocaleString
export const decLoc = (v) => (commaDecimal ? String(v).replace(/(\d)\.(\d)/g, '$1,$2') : String(v));       // the output of toFixed has a point

// ---------------------------------------------------------------- the page translator
const ATTRS = ['title', 'placeholder', 'aria-label', 'alt'];
const SKIP = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'CODE', 'PRE']);
const done = new WeakSet();

function trTextNode(n) {
  const v = n.data;
  if (!v || !/[A-Za-zÀ-ž]{2}/.test(v)) return;
  const o = tr(v);
  if (o !== v) n.data = o;
}
function trAttrs(el) {
  for (const a of ATTRS) {
    const v = el.getAttribute?.(a);
    if (v && /[A-Za-zÀ-ž]{2}/.test(v)) { const o = tr(v); if (o !== v) el.setAttribute(a, o); }
  }
}
export function translateDom(root = document.documentElement) {
  if (lang === SOURCE_LANG) return;
  if (root.nodeType === 3) { if (!root.parentNode || !SKIP.has(root.parentNode.nodeName)) trTextNode(root); return; }
  if (root.nodeType !== 1 || SKIP.has(root.nodeName) || root.closest?.('[data-notr]')) return;
  trAttrs(root);
  for (let c = root.firstChild; c; c = c.nextSibling) translateDom(c);
}

if (BROWSER && lang !== SOURCE_LANG) {
  const start = () => {
    translateDom();
    new MutationObserver((muts) => {
      for (const m of muts) {
        if (m.type === 'childList') m.addedNodes.forEach((n) => translateDom(n));
        else if (m.type === 'characterData') translateDom(m.target);
        else if (m.type === 'attributes') trAttrs(m.target);
      }
    }).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true }); else start();
}

// ---------------------------------------------------------------- changing the language
const hooks = [];
export const onBeforeLangChange = (fn) => { hooks.push(fn); };
export function setLang(code) {
  if (!BROWSER || !byCode(code) || code === lang) return;
  for (const h of hooks) { try { h(code); } catch { /* the state could not be stored */ } }
  try { localStorage.setItem(STORE_KEY, code); } catch { /* private mode */ }
  try { new BroadcastChannel('vsa3d-lang').postMessage(code); } catch { /* no BroadcastChannel */ }
  location.reload();
}
if (BROWSER) {
  try { new BroadcastChannel('vsa3d-lang').onmessage = (e) => { if (e.data && e.data !== lang && byCode(e.data)) location.reload(); }; } catch { /* no BroadcastChannel */ }
}

// The language picker: a flag with a drop-down list. host = the element the button is inserted into (in the header after the logo).
export function mountLangPicker(host) {
  const wrap = document.createElement('div');
  wrap.className = 'langpick';
  const btn = document.createElement('button');
  btn.type = 'button'; btn.className = 'langbtn';
  btn.title = `${tr('Language')} / Language: ${langInfo.name}`;
  btn.setAttribute('aria-haspopup', 'listbox'); btn.setAttribute('aria-expanded', 'false');
  const flag = (l) => { const i = document.createElement('img'); i.src = `flags/${l.flag}.svg`; i.alt = ''; i.className = 'flag'; i.width = 24; i.height = 18; i.draggable = false; return i; };
  btn.append(flag(langInfo), Object.assign(document.createElement('span'), { className: 'caret', textContent: '▾' }));
  const menu = document.createElement('ul');
  menu.className = 'langmenu'; menu.hidden = true; menu.setAttribute('role', 'listbox'); menu.setAttribute('data-notr', '');
  for (const l of LANGS) {
    const li = document.createElement('li');
    li.setAttribute('role', 'option'); li.tabIndex = 0; li.dataset.code = l.code; li.lang = l.tag;
    if (l.code === lang) li.classList.add('on');
    li.setAttribute('aria-selected', String(l.code === lang));
    li.append(flag(l), Object.assign(document.createElement('span'), { className: 'nm', textContent: l.name }), Object.assign(document.createElement('span'), { className: 'cd', textContent: l.code === 'uk' ? 'UA' : l.code === 'ja' ? 'JP' : l.code === 'zh' ? 'CN' : l.code === 'sl' ? 'SLO' : l.code.toUpperCase() }));
    li.addEventListener('click', () => { close(); setLang(l.code); });
    li.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); li.click(); } else if (e.key === 'Escape') { close(); btn.focus(); } else if (e.key === 'ArrowDown') { e.preventDefault(); li.nextElementSibling?.focus(); } else if (e.key === 'ArrowUp') { e.preventDefault(); li.previousElementSibling?.focus(); } });
    menu.append(li);
  }
  const close = () => { menu.hidden = true; btn.setAttribute('aria-expanded', 'false'); };
  const open = () => { menu.hidden = false; btn.setAttribute('aria-expanded', 'true'); menu.querySelector('.on')?.focus(); };
  btn.addEventListener('click', (e) => { e.stopPropagation(); if (menu.hidden) open(); else close(); });
  document.addEventListener('click', (e) => { if (!wrap.contains(e.target)) close(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !menu.hidden) close(); });
  wrap.append(btn, menu);
  host.append(wrap);
  return wrap;
}
