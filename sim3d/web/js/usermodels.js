// The user's custom models: they are stored in the browser (IndexedDB), not on the server - the server app (Docker) has no login
// and nothing is written to its folder; every user thus has their own models and nobody else sees them. A pure API with a replaceable storage,
// so Node tests it too (a memory storage).
import { t as tl } from './i18n.js';

export const USER_FILE = tl('custom model (stored in this browser)');
const DB = 'vsa3d-user-models', STORE = 'models';
export const keyOf = (category, id) => `${category}/${id}`;

export function memoryBackend() {
  const m = new Map();
  return {
    kind: 'memory',
    all: async () => [...m.values()],
    put: async (rec) => { m.set(rec.key, rec); },
    del: async (key) => { m.delete(key); },
    clear: async () => { m.clear(); },
  };
}

function idbBackend(idb) {
  const open = () => new Promise((resolve, reject) => {
    const rq = idb.open(DB, 1);
    rq.onupgradeneeded = () => rq.result.createObjectStore(STORE, { keyPath: 'key' });
    rq.onsuccess = () => resolve(rq.result);
    rq.onerror = () => reject(rq.error || new Error(tl('IndexedDB cannot be opened')));
    rq.onblocked = () => reject(new Error(tl('IndexedDB is blocked')));
  });
  const run = async (mode, fn) => {
    const db = await open();
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const out = fn(tx.objectStore(STORE));
        tx.oncomplete = () => resolve(out?.result ?? out);
        tx.onerror = () => reject(tx.error);
        tx.onabort = () => reject(tx.error || new Error(tl('transaction aborted')));
      });
    } finally { db.close(); }
  };
  return {
    kind: 'indexeddb',
    all: () => run('readonly', (s) => s.getAll()),
    put: (rec) => run('readwrite', (s) => s.put(rec)),
    del: (key) => run('readwrite', (s) => s.delete(key)),
    clear: () => run('readwrite', (s) => s.clear()),
  };
}

// IndexedDB if it works (it is missing in the private mode of some browsers) - otherwise memory until the page is closed.
export async function openBackend(idb = globalThis.indexedDB) {
  if (idb) {
    try { const b = idbBackend(idb); await b.all(); return b; } catch { /* below */ }
  }
  return memoryBackend();
}

export class UserModels {
  constructor(backend) { this.backend = backend; this.items = new Map(); }
  get persistent() { return this.backend.kind !== 'memory'; }

  async load() {
    this.items = new Map();
    for (const rec of await this.backend.all()) if (rec?.model?.category && rec.model.id) this.items.set(rec.key, rec);
    return this.list();
  }

  // the models prepared for the app (the same shape as from /api/models + the origin flags)
  list() {
    return [...this.items.values()].sort((a, b) => (a.added < b.added ? 1 : -1)).map((r) => ({ ...r.model, _user: true, _file: USER_FILE, _added: r.added }));
  }
  has(category, id) { return this.items.has(keyOf(category, id)); }
  get(category, id) { return this.items.get(keyOf(category, id))?.model || null; }

  async put(model, now = new Date().toISOString()) {
    const rec = { key: keyOf(model.category, model.id), model, added: now };
    await this.backend.put(rec);
    this.items.set(rec.key, rec);
    return rec;
  }
  async remove(category, id) { const k = keyOf(category, id); await this.backend.del(k); this.items.delete(k); }
  async clear() { await this.backend.clear(); this.items.clear(); }
}
