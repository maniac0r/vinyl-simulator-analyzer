// The theme of the “Diagram” view: by default according to the system (prefers-color-scheme), the ☀/☾ button in the header flips it
// (the negation is remembered in the browser; when the system theme changes, the drawing stays “opposite” to the system).
// A pure module without a dependency on Three.js and the DOM (media and storage can be substituted in tests).
import { t as tl } from './i18n.js';
export const THEME_KEY = 'vsa3d.diagramInvert';

export class DiagramTheme {
  constructor({ media = null, storage = null } = {}) {
    this.media = media;
    this.storage = storage;
    this.listeners = new Set();
    this.invert = false;
    try { this.invert = storage?.getItem(THEME_KEY) === '1'; } catch { /* private mode: without memory */ }
    media?.addEventListener?.('change', () => this.emit());
  }

  get system() { return !!this.media?.matches; }
  get dark() { return this.system !== this.invert; }

  toggle() {
    this.invert = !this.invert;
    try { this.storage?.setItem(THEME_KEY, this.invert ? '1' : '0'); } catch { /* without memory */ }
    this.emit();
  }

  subscribe(fn) { this.listeners.add(fn); return () => this.listeners.delete(fn); }
  emit() { for (const fn of this.listeners) fn(this.dark); }
}

const safeStorage = () => { try { return globalThis.localStorage || null; } catch { return null; } };
export const diagramTheme = new DiagramTheme({
  media: typeof globalThis.matchMedia === 'function' ? globalThis.matchMedia('(prefers-color-scheme: dark)') : null,
  storage: safeStorage(),
});

// The header button icons: the current mode (☀ light, ☾ dark)
export const SUN_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.6M12 18.9v2.6M2.5 12h2.6M18.9 12h2.6M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/></svg>';
export const MOON_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M20.5 14.2A8.6 8.6 0 0 1 9.8 3.5a8.6 8.6 0 1 0 10.7 10.7z"/></svg>';
export function themeTitle(dark, invert) {
  return tl('Drawing (Diagram): {0} mode{1}. Click to switch to {2}.', dark ? tl('dark') : tl('light'), invert ? tl(' (inverted relative to the system)') : tl(' (follows the system)'), dark ? tl('light') : tl('dark'));
}
