// Sharing models with the server (POST/PUT/DELETE /api/user-models). Ownership without logging in: when publishing, the server returns a random
// token, the browser remembers it (localStorage) and only with it can a model be changed or removed. A pure API (fetch and the storage can be
// swapped), so Node tests it against a real server too.
import { t as tl } from './i18n.js';

const LS_KEY = 'vsa3d.shareTokens';

export class ShareTokens {
  constructor(storage = globalThis.localStorage) {
    this.storage = storage;
    this.map = {};
    try { this.map = JSON.parse(storage?.getItem(LS_KEY) || '{}') || {}; } catch { this.map = {}; }
  }
  get(key) { return this.map[key] || null; }
  has(key) { return !!this.map[key]; }
  keys() { return new Set(Object.keys(this.map)); }
  set(key, token) { this.map[key] = token; this._save(); }
  remove(key) { delete this.map[key]; this._save(); }
  _save() { try { this.storage?.setItem(LS_KEY, JSON.stringify(this.map)); } catch { /* private mode: the token applies until the page is closed */ } }
}

export class ShareClient {
  // askPassword(bad): returns the password (or null = cancelled); called only when the server requires it
  constructor({ tokens, fetchFn = (...a) => globalThis.fetch(...a), base = 'api/user-models', askPassword = null } = {}) {
    this.tokens = tokens; this.fetchFn = fetchFn; this.base = base; this.askPassword = askPassword; this.password = null;
  }

  async _send(method, url, { model, token, password }) {
    const headers = { 'X-VSA3D': '1' };
    if (model) headers['Content-Type'] = 'application/json';
    if (token) headers['X-Owner-Token'] = token;
    if (password) headers['X-Publish-Password'] = password;
    let r;
    try {
      r = await this.fetchFn(url, { method, headers, body: model ? JSON.stringify({ model }) : undefined });
    } catch (e) {
      return { ok: false, status: 0, error: 'network', message: tl('Could not contact the server ({0}).', e.message || e) };
    }
    let j = {};
    try { j = await r.json(); } catch { /* the body is not JSON */ }
    if (r.ok && j.ok) return { ...j, status: r.status };
    return { ok: false, status: r.status, error: j.error || 'http', message: j.message || tl('The server responded {0}.', r.status), problems: j.problems, missing: j.missing, by: j.by };
  }

  // a new model; with a password on the server it asks once (and once more if it was wrong)
  async publish(model) {
    const key = `${model.category}/${model.id}`;
    let r = await this._send('POST', this.base, { model, password: this.password });
    if (r.status === 401 && r.error === 'password' && this.askPassword) {
      let bad = !!this.password;                       // the server has rejected the password already entered
      for (let i = 0; i < 3; i++) {
        const pw = await this.askPassword(bad);
        if (pw == null) { this.password = null; return { ...r, cancelled: true }; }
        this.password = pw;
        r = await this._send('POST', this.base, { model, password: pw });
        if (!(r.status === 401 && r.error === 'password')) break;
        bad = true;
      }
      if (r.status === 401) this.password = null;
    }
    if (r.ok) this.tokens.set(key, r.token);
    return r;
  }

  async update(model) {
    const key = `${model.category}/${model.id}`;
    const token = this.tokens.get(key);
    if (!token) return { ok: false, status: 403, error: 'owner', message: tl('You did not publish this model from this browser (the owner token is missing).') };
    return this._send('PUT', `${this.base}/${key}`, { model, token });
  }

  async remove(category, id) {
    const key = `${category}/${id}`;
    const token = this.tokens.get(key);
    if (!token) return { ok: false, status: 403, error: 'owner', message: tl('You did not publish this model from this browser (the owner token is missing).') };
    const r = await this._send('DELETE', `${this.base}/${key}`, { token });
    if (r.ok || r.status === 404) this.tokens.remove(key);
    return r;
  }
}
