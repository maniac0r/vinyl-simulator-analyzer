import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const views = fs.readFileSync(new URL('../web/js/views.js', import.meta.url), 'utf8');
const PRESET_KEYS = [...views.slice(views.indexOf('export const PRESETS'), views.indexOf('];', views.indexOf('export const PRESETS'))).matchAll(/\['(\w+)', tl\(/g)].map((m) => m[1]);

const html = fs.readFileSync(new URL('../web/index.html', import.meta.url), 'utf8');
const header = html.slice(html.indexOf('<header>'), html.indexOf('</header>'));

test('the top bar: without the words Setup / Cartridge and without the setup description', () => {
  assert.ok(!/>\s*Setup\s*</.test(header) && !/Setup\s*<select/.test(header));
  assert.ok(!/Cartridge\s*<select/.test(header) && !/>\s*Cartridge\s*</.test(header));
  assert.ok(!header.includes('setupInfo'));
  assert.ok(header.includes('id="setupSel"') && header.includes('id="cartSel"'));
});

test('the top bar: the views are in a single pull-down menu instead of buttons', () => {
  assert.ok(header.includes('<select id="viewSel"'));
  assert.ok(!header.includes('id="cameras"') && !header.includes('data-cam='));
  assert.ok(PRESET_KEYS.length >= 10 && PRESET_KEYS.includes('diagram') && PRESET_KEYS.includes('stylus'), PRESET_KEYS.join());
});

test('the top bar on the right: the actions are in the ☰ menu, “Hide panels” is gone (the panels have a switch in the view and the F key)', () => {
  assert.ok(!header.includes('id="btnPanels"'));
  const right = header.slice(header.indexOf('<nav class="right">'));
  for (const id of ['btnGroove', 'btnMenu', 'mainMenu']) assert.ok(right.includes(`id="${id}"`), id);
  const menu = right.slice(right.indexOf('id="mainMenu"'));
  for (const id of ['btnModels', 'btnSave', 'fileLoad', 'btnReset', 'btnFullscreen']) assert.ok(menu.includes(`id="${id}"`), id);
  const before = right.slice(0, right.indexOf('id="mainMenu"'));
  for (const id of ['btnModels', 'btnSave', 'btnReset', 'btnFullscreen']) assert.ok(!before.includes(`id="${id}"`), `${id} outside the menu`);
});

test('the level meter hides when both the chassis and the platter are level', () => {
  const main = fs.readFileSync(new URL('../web/js/main.js', import.meta.url), 'utf8');
  assert.ok(/function drawBubble\(\)[\s\S]*?flat[\s\S]*?classList\.toggle\('flat'/.test(main));
  assert.ok(fs.readFileSync(new URL('../web/css/style.css', import.meta.url), 'utf8').includes('#level.flat { display: none; }'));
});

// ---- ui3: the pressure under the curve, the bottom bar, the buttons 1/2/3 in the 3D window ----
const transport = html.slice(html.indexOf('<div id="transport"'), html.indexOf('id="stage"') > html.indexOf('<div id="transport"') ? html.indexOf('id="stage"') : undefined);
const tabValues = html.slice(html.indexOf('id="tab-values"'));

test('contact pressure: a single row (mean + max.) at the very bottom under the curve, not a row in Forces', () => {
  const main = fs.readFileSync(new URL('../web/js/main.js', import.meta.url), 'utf8');
  assert.ok(!/row\(tl\('Max\. contact pressure L \/ R'\)/.test(main));
  assert.ok(main.includes("Contact pressure L / R · mean <b>{0}</b> · max. <b>{1}</b> MPa"));
  const i = tabValues.indexOf('id="pressLine"');
  assert.ok(i > 0 && tabValues.indexOf('chartbox') < i, 'pressLine is below the graph');
  assert.ok(!tabValues.slice(i).includes('class="sec"') && !tabValues.slice(i + 10).includes('<div class="chartbox'), 'pressLine is the last');
});

test('the bottom bar: the buttons 1/2/3 are in the 3D window at the bottom right without the “views” label', () => {
  assert.ok(!/data-views=/.test(html.slice(html.indexOf('id="transport"'), html.indexOf('id="viewCount"'))), 'they are not in the bar');
  const vc = html.slice(html.indexOf('id="viewCount"'));
  const box = vc.slice(0, vc.indexOf('</div>'));
  for (const n of [1, 2, 3]) assert.ok(box.includes(`data-views="${n}"`), String(n));
  assert.ok(!/views/i.test(box.replace(/<[^>]*>/g, '')), 'without a caption');
  const css = fs.readFileSync(new URL('../web/css/style.css', import.meta.url), 'utf8');
  const rule = (css.match(/#viewCount\s*\{[^}]*\}/) || [''])[0];
  assert.ok(/position:\s*absolute/.test(rule) && /bottom:\s*8px/.test(rule) && /right:\s*8px/.test(rule), rule);
});

test('the bottom bar: the start settings are in the ⏱ pop-up panel, the sound mode in ⚙', () => {
  const bar = html.slice(html.indexOf('id="transport"'), html.indexOf('id="viewCount"'));
  for (const id of ['startFrom', 'accel', 'dropSlow']) assert.ok(!bar.includes(`id="${id}"`) || bar.indexOf('id="simPanel"') >= 0 && bar.indexOf(`id="${id}"`) > bar.indexOf('id="simPanel"'), `${id} is not in the bar`);
  const sim = html.slice(html.indexOf('id="simPanel"'), html.indexOf('id="simPanel"') + 1800);
  for (const id of ['startFrom', 'accel', 'dropSlow', 'simPanelClose']) assert.ok(sim.includes(`id="${id}"`), id);
  const aud = html.slice(html.indexOf('id="audPanel"'), html.indexOf('id="audPanel"') + 900);
  assert.ok(aud.includes('id="audMode"') && aud.includes('id="audExag"'));
  assert.ok(html.includes('id="btnSimOpts"'));
});

// ---- ui4: Other…, the sound in the top bar, the ⏱ icon, the left panel cards ----
const mainSrc = fs.readFileSync(new URL('../web/js/main.js', import.meta.url), 'utf8');
const css = fs.readFileSync(new URL('../web/css/style.css', import.meta.url), 'utf8');

test('right panel: the pressure row has a blue heading “Other…”', () => {
  const box = html.slice(html.indexOf('id="pressBox"'));
  assert.ok(box.includes('<div class="sechead">Other…</div>') && box.indexOf('id="pressLine"') > box.indexOf('sechead'));
  assert.ok(/\.sechead\s*\{[^}]*color:\s*var\(--accent\)/.test(css));
});

test('the sound is in the top bar: Sound, the volume and a prominent “Sound settings” button; the bottom bar keeps only the info', () => {
  const head = html.slice(html.indexOf('<header>'), html.indexOf('</header>'));
  const box = head.slice(head.indexOf('id="audioBox"'));
  for (const id of ['btnMute', 'audVol', 'btnAudMore']) assert.ok(box.includes(`id="${id}"`), id);
  const more = box.slice(box.indexOf('id="btnAudMore"'), box.indexOf('</button>', box.indexOf('id="btnAudMore"')));
  assert.ok(more.includes('<svg') && more.includes('>Sound settings</span>'), 'icon + text');
  const bar = html.slice(html.indexOf('id="transport"'), html.indexOf('id="viewCount"') > 0 ? html.indexOf('<aside id="right">') : undefined);
  for (const id of ['btnMute', 'audVol', 'btnAudMore']) assert.ok(!bar.includes(`id="${id}"`), `${id} is not in the bottom bar`);
  assert.ok(bar.includes('id="audInfo"'));
  const au = fs.readFileSync(new URL('../web/js/audioui.js', import.meta.url), 'utf8');
  assert.ok(au.includes('b.bottom + 6'), 'the sound panel opens from the top bar under the button');
});

test('the ⏱ icon is larger (SVG 22 px) and prominent', () => {
  const b = html.slice(html.indexOf('id="btnSimOpts"'), html.indexOf('</button>', html.indexOf('id="btnSimOpts"')));
  assert.ok(b.includes('<svg') && /width="22"/.test(b) && !b.includes('⏱'));
});

test('left panel: the cards Setup / Setup errors / Record and the split of the sections', () => {
  const tabs = html.slice(html.indexOf('id="leftTabs"'), html.indexOf('id="leftBody"'));
  for (const [t, label] of [['setup', 'Setup'], ['errors', 'Setup errors'], ['record', 'Record']]) assert.ok(tabs.includes(`data-ltab="${t}"`) && tabs.includes(`>${label}</button>`), t);
  const secs = mainSrc.slice(mainSrc.indexOf('const sections = () => ['), mainSrc.indexOf('// ---------------------------------------------------------------- state'));
  const block = (title) => { const i = secs.indexOf(`title: tl('${title}')`); assert.ok(i >= 0, title); const j = secs.indexOf('\n  { title:', i + 1); return secs.slice(i, j < 0 ? undefined : j); };
  // Setup: the platter mat and the correction shim are separate sections (the stand is in Display)
  assert.ok(block('Platter mat').includes("part: 'mat'") && !block('Platter mat').includes('tab:'));
  assert.ok(block('Correction shim (between headshell and cartridge)').includes("part: 'shim'") && !block('Correction shim (between headshell and cartridge)').includes('tab:'));
  // the cantilever errors (stylus gluing) and the drive errors (wow, flutter) are on the Setup errors card
  const cant = block('Cantilever errors'); assert.ok(cant.includes("tab: 'errors'") && ['stylusAzErr', 'stylusSraErr', 'stylusYawErr'].every((k) => cant.includes(`'${k}'`)));
  const drv = block('Drive errors'); assert.ok(drv.includes("tab: 'errors'") && ['speedErr', 'wow', 'flutter'].every((k) => drv.includes(`'${k}'`)));
  assert.ok(!block('Stylus, cantilever and calibration').includes('stylusAzErr') && !['speedErr', 'wow', 'flutter'].some((k) => block('Drive').includes(`'${k}'`)));
  // speed: one row with the buttons 16⅔ / 33⅓ / 45 / 78
  const drive = block('Drive');
  assert.ok(/type: 'seg', key: 'rpm'/.test(drive) && ["'16⅔'", "'33⅓'", "'45'", "'78'"].every((t) => drive.includes(t)) && !/type: 'select', key: 'rpm'/.test(drive));
  // Setup errors
  const err = block('Placement errors'); assert.ok(err.includes("tab: 'errors'") && err.includes("'tiltLR'") && err.includes("'wobble'") && !err.includes("'ecc'"));
  // Record
  assert.ok(block('Record format and thickness').includes("tab: 'record'") && block('Record format and thickness').includes("part: 'record'"));
  const rec = block('Record errors'); assert.ok(rec.includes("tab: 'record'") && ['ecc', 'warp', 'warpCount'].every((k) => rec.includes(`'${k}'`)));
  // Puck / clamp: at the bottom of the Display section (visible under every card)
  const zob = block('Display'); assert.ok(zob.includes("tab: 'all'") && zob.trimEnd().endsWith("{ type: 'accessories', part: 'puck' },\n  ] },") || zob.includes("part: 'puck' }"));
  assert.ok(zob.lastIndexOf("part: 'puck'") > zob.lastIndexOf("key: 'spin'"));
  assert.ok(zob.indexOf("part: 'platform'") > zob.indexOf("part: 'puck'"), 'the stand behind the puck, also in Display');
  assert.ok(!/part: '(puck|platform)'/.test(secs.replace(zob, '')));
  // the accessories are split into parts
  assert.ok(/return \{ record: boxRec, mat: boxMat, shim: boxShim, puck: boxPuck, platform: boxPlat \}/.test(mainSrc));
  // neither the puck nor the stand has its own section heading: they are directly among the Display controls
  assert.ok(!mainSrc.includes("head(tl('Puck / clamp on the record'))") && !mainSrc.includes("head(tl('Stand under the turntable'))"));
});

test('ui6: the captions next to the accessories are small gray text like the other controls', () => {
  assert.ok(/\.ctl \.help, #leftBody \.help\s*\{[^}]*color:\s*var\(--dim\)[^}]*font-size:\s*11px/.test(css));
  assert.ok(/#leftBody \.head\s*\{[^}]*display:\s*flex/.test(css) && /#leftBody \.head input\[type=number\]\s*\{[^}]*width:\s*70px/.test(css));
});

test('ui8: the speeds 16⅔ / 78 - the machine state, the display and the switch in one row', () => {
  const scene = fs.readFileSync(new URL('../web/js/scene.js', import.meta.url), 'utf8');
  assert.ok(/rpm16: t < 25, rpm33: t >= 25 && t < 40, rpm45: t >= 40 && t < 60, rpm78: t >= 60/.test(scene));
  assert.ok(/for \(const k of \[16, 33, 45, 78\]\) d\[k\]\.visible = k === key && !stopped/.test(scene));
  assert.ok(/\.ctl \.seg\s*\{[^}]*display:\s*inline-flex/.test(css));
  assert.ok(/Object\.defineProperty\(seg, 'value'/.test(mainSrc), 'the switch is synchronized via refreshControl');
});

test('ui9: the stylus position (radius) slider is in the bottom bar right after “Stop platter”', () => {
  const iMotor = html.indexOf('id="btnMotor"'), iBox = html.indexOf('id="rBox"'), iOpts = html.indexOf('id="btnSimOpts"');
  assert.ok(iMotor > 0 && iBox > iMotor && iOpts > iBox, 'rBox stands between Stop platter and ⏱');
  assert.ok(html.indexOf('id="rBox"') < html.indexOf('id="signal"'), 'rBox is in the first group of the bar');
  // it is no longer in the left panel (no section has an item 'r'); the control is built into #rBox
  const secs = mainSrc.slice(mainSrc.indexOf('const sections = () => ['), mainSrc.indexOf('function buildControls'));
  assert.ok(!/C\('r',/.test(secs), 'the left panel sections do not contain C(\'r\')');
  assert.ok(/const radiusItem = \(\) => C\('r', tl\('Stylus position on the record \(radius\)'\)/.test(mainSrc));
  assert.ok(/buildRadiusControl\(\);\s*\n\s*showLeftTab\(leftTab\)/.test(mainSrc), 'buildControls builds it on every rebuild of the panel');
  assert.ok(/#rBox \.head, #rBox \.slrow\s*\{[^}]*display:\s*contents/.test(css) && /#rBox \.rb\s*\{[^}]*display:\s*none/.test(css));
  // bottom bar: the state group is after the signal selection group so that the bar fits in two rows at 1500 px
  assert.ok(html.indexOf('id="signal"') < html.indexOf('class="tgroup status"'));
});

test('ui10: the recording speed option (a custom file) in the Sound panel and the custom record according to it', () => {
  const audioSrc = fs.readFileSync(new URL('../web/js/audioui.js', import.meta.url), 'utf8');
  assert.ok(/<select id="audCutRpm">.*value="33\.333" selected/.test(html.replace(/\n/g, ' ')), 'predvolene 33⅓');
  for (const v of ['16.667', '45', '78']) assert.ok(html.includes(`<option value="${v}">`));
  assert.ok(/this\.cutRpm = 100 \/ 3/.test(audioSrc) && /baseRate\(rpm, fx\.speed\.factor, onFile \? this\.cutRpm : undefined\)/.test(audioSrc));
  assert.ok(/rpm: audio\?\.cutRpm \|\| 100 \/ 3/.test(mainSrc) && !/f\.id === 'lp7' \? 45/.test(mainSrc), 'the cutting according to the option, not according to the format');
  assert.ok(/onCutRpm: \(\) => \{ if \(state\.custom\) \{ rebuildCustomLP\(\); startCustomPlayback\(\); \} \}/.test(mainSrc));
});

test('ui11: a custom track turns the sound on and the “View into the groove” window sees it and follows the playback', () => {
  const audioSrc = fs.readFileSync(new URL('../web/js/audioui.js', import.meta.url), 'utf8');
  const grooveSrc = fs.readFileSync(new URL('../web/js/groove.js', import.meta.url), 'utf8');
  const grooveHtml = fs.readFileSync(new URL('../web/groove.html', import.meta.url), 'utf8');
  // loading a file turns the sound on before the custom record is activated
  const iLoad = audioSrc.indexOf('async loadFile'), iMute = audioSrc.indexOf('if (this.muted) this.setMuted(false)', iLoad), iHost = audioSrc.indexOf('this.host.onFile?.(this.file)', iLoad);
  assert.ok(iLoad > 0 && iMute > iLoad && iMute < iHost, 'unmute pred onFile');
  // the groove window: the file from the main window via window.opener, the signal “file” is registered, the groove follows live.tg
  assert.ok(/window\.opener/.test(grooveSrc) && /registerFileSignal\(f \? f\.sig\.comps : null/.test(grooveSrc) && /vsa3d\?\.live\?\.tg/.test(grooveSrc));
  assert.ok(/id="followPlay" checked/.test(grooveHtml) && /id="followBox" hidden/.test(grooveHtml));
  assert.ok(/if \(follow\) \{ if \(ui\.playing\) \{ const t = liveFileT\(\); if \(t != null\) ui\.t = t; \} \}/.test(grooveSrc));
  assert.ok(/comps\.sampled \? \(stats\.latPk \+ stats\.vertPk\) \* S2/.test(grooveSrc), 'the groove magnifier uses the peaks of the sampled signal');
  // the main window exposes everything the groove window reads
  assert.ok(/window\.vsa3d = \{ state,/.test(mainSrc) && /window\.vsa3d\.live = \{ dyn, inst, st, tg: tgUse \}/.test(mainSrc));
});
