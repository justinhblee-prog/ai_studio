// B-12 2차: browser e2e of the HOMEPAGE copy in /site (3D studio + virtual try-on workroom), the flows the design window listed.
// Real: the static site files, its in-browser library (localStorage), three.js WebGL (software, as render_glb.mjs), Chromium.
// Not covered / mocked: login (a session is seeded in localStorage, as the site's own mock auth does), any server or AI model (the site has none
// connected: the try-on button is expected to answer with the "server not linked" notice), the catalog photos (img/cat and /_blob/ are not in the
// copy, so catalog garments have no picture - this flow asserts the flow, never that an image is non-blank).
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createReadStream, existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from './harness.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const SITE = resolve(here, '..', '..', 'site');
const readdir = dir => readdirSync(dir);
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.webp': 'image/webp', '.woff2': 'font/woff2', '.glb': 'model/gltf-binary' };
if (!existsSync(join(SITE, 'en', 'studio-3d.html'))) throw new Error('site/ is missing (see site/README.md)');

const PORT = 4781;
const web = createServer((req, res) => {
  const path = decodeURIComponent((req.url || '/').split('?')[0]);
  const file = join(SITE, path === '/' ? 'index.html' : path);
  if (!file.startsWith(SITE) || !existsSync(file) || statSync(file).isDirectory()) { res.writeHead(404); return res.end('not found'); }
  res.writeHead(200, { 'Content-Type': MIME[extname(file)] || 'application/octet-stream' }); createReadStream(file).pipe(res);
}).listen(PORT, '127.0.0.1');
const ORIGIN = `http://127.0.0.1:${PORT}`;

const SESSION = { user: { name: 'E2E', email: 'e2e@e2e.test' }, email: 'e2e@e2e.test', name: 'E2E', company: 'E2E Co', role: 'owner', verified: true };
const results = [];
const pageErrors = [];
const run = async (name, fn) => {
  const t = Date.now();
  try { await fn(); results.push({ name, ok: true }); console.log(`PASS  ${name} (${Date.now() - t} ms)`); }
  catch (e) { results.push({ name, ok: false }); console.log(`FAIL  ${name}\n      ${String(e && e.message || e).split('\n').slice(0, 6).join('\n      ')}`); }
};

// The site keeps its side panels collapsed behind toolbar toggles (fan mode: opacity 0, off-canvas), so Playwright's "visible, stable,
// receives events" check never passes for them. The flow therefore drives each control's own handler (click / value + change event) once the
// element is in the DOM - the same thing the site's dock buttons do - and then asserts the visible RESULT (state classes, messages, library).
const tap = loc => loc.evaluate(e => e.click());
const attached = loc => loc.first().waitFor({ state: 'attached', timeout: 20000 });
const setSelect = (loc, v) => loc.evaluate((e, val) => { e.value = val; e.dispatchEvent(new Event('change', { bubbles: true })); }, v);

// The pictures a static host has to answer: the pages ask for them as /_blob/<hash>, the demo server answers those addresses, and on a
// plain static host site/_redirects (written by tools/pages/gen_blob_routes.py) has to. This is what was missing while 36 model cards stayed
// blank: a model's picture lived only in _blob_hires/, at an address no folder answered.
const checkPictureAddresses = () => {
  const rules = new Map();
  for (const line of readFileSync(join(SITE, '_redirects'), 'utf8').split('\n')) {
    const parts = line.trim().split(/\s+/);
    if (parts.length >= 2 && parts[0].startsWith('/')) rules.set(parts[0], parts[1]);
  }
  const resolve = address => {
    const to = rules.get(address);
    assert.ok(to, `no rule for ${address}`);
    const file = join(SITE, to.replace(/^\//, ''));
    assert.ok(existsSync(file) && statSync(file).size > 0, `${address} -> ${to} is missing or empty`);
  };
  const lib = readFileSync(join(SITE, 'assets', 'lib.js'), 'utf8');
  const models = [...lib.matchAll(/kind:'model'[^\n]*?src:'\/_blob\/([0-9a-f]{32})'[^\n]*?full:'\/_blob\/([0-9a-f]{32})'/g)];
  assert.equal(models.length, 54, 'the library should list 54 models (36 + 18 ChatGPT photo models, 2026-12-22/23)');
  for (const m of models) { resolve(`/_blob/${m[1]}`); resolve(`/_blob/${m[2]}`); }
  // every other picture address the pages and scripts ask for has to resolve too (a shared script can be included from any folder)
  const addresses = new Set();
  for (const folder of ['', 'ko', 'en', 'assets']) {
    for (const name of readdir(join(SITE, folder))) {
      if (!/\.(html|js)$/.test(name)) continue;
      const text = readFileSync(join(SITE, folder, name), 'utf8');
      for (const hit of text.matchAll(/["']((?:\.\.\/)*)(\/)?_blob\/([0-9a-f]{32})["']/g)) {
        const prefixes = hit[2] || hit[1] ? [''] : folder === 'assets' ? ['', 'ko', 'en'] : [folder];
        for (const prefix of prefixes) addresses.add(`/${prefix ? prefix + '/' : ''}_blob/${hit[3]}`);
      }
    }
  }
  for (const address of addresses) resolve(address);
  console.log(`      picture addresses checked: ${addresses.size}, rules in site/_redirects: ${rules.size}`);
};

// Connecting an engine server from a public page: on a static host there is none behind the pages, so the person using the site puts the
// server's https address in themselves. Checks the panel on the try-on page: it saves the address in this browser and "test connection" really
// reaches a server (a stub here), and clearing it leaves nothing behind.
const checkEnginePanel = async (page, origin) => {
  const stub = createServer((req, res) => {
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.setHeader('Access-Control-Allow-Headers', 'Authorization');
    res.setHeader('Content-Type', 'application/json');
    if (req.url === '/health') return res.end(JSON.stringify({ ok: true, version: 'e2e' }));
    if (req.url === '/v1/auth/me') {
      if (req.headers.authorization === 'Bearer e2e-token') return res.end(JSON.stringify({ user_id: 'e2e-owner' }));
      res.statusCode = 401; return res.end('{}');
    }
    res.statusCode = 404; res.end('{}');
  }).listen(4783, '127.0.0.1');
  try {
    await page.goto(`${origin}/ko/tryon-studio.html`);
    await page.evaluate(() => { try { localStorage.removeItem('ais_engine_conn'); } catch (e) {} });
    await page.goto(`${origin}/ko/tryon-studio.html`);
    const panel = page.locator('[data-ais-engine-conn] details');
    await panel.waitFor({ state: 'attached', timeout: 15000 });
    await panel.locator('summary').evaluate(e => e.click());
    const fields = panel.locator('input');
    await fields.nth(0).fill('http://127.0.0.1:4783');
    await fields.nth(1).fill('ws-e2e');
    await fields.nth(2).fill('e2e-token');
    await panel.locator('button').nth(1).evaluate(e => e.click());
    await page.waitForFunction(() => /연결되었습니다/.test((document.querySelector('[data-ais-engine-conn] [role=status]') || {}).textContent || ''), null, { timeout: 15000 });
    const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('ais_engine_conn') || 'null'));
    assert.equal(saved && saved.base, 'http://127.0.0.1:4783', 'the address was not saved in this browser');
    assert.equal(await page.evaluate(() => window.AIS_LIVE_CONFIG && AIS_LIVE_CONFIG.base), 'http://127.0.0.1:4783', 'the page did not take the saved address');
    await panel.locator('button').nth(2).evaluate(e => e.click());          // clearing leaves no setting behind
    assert.equal(await page.evaluate(() => localStorage.getItem('ais_engine_conn')), null);
    assert.equal(await page.evaluate(() => window.AIS_LIVE_CONFIG), null);
    console.log('      engine panel: address saved in this browser, test connection reached the stub server, cleared');
  } finally { stub.close(); }
};


const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
try {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const external = [];
  await context.route(url => !/^(http:\/\/127\.0\.0\.1|data:|blob:)/.test(url.href), route => { external.push(route.request().url()); route.abort(); });   // hermetic: nothing outside this machine
  await context.addInitScript(s => { try { if (!localStorage.getItem('ais_session')) localStorage.setItem('ais_session', JSON.stringify(s)); } catch (e) { /* storage blocked */ } }, SESSION);
  const page = await context.newPage();
  page.on('pageerror', e => pageErrors.push(String(e.message || e).slice(0, 300)));
  const $ = id => page.locator('#' + id);
  const renders = () => page.evaluate(() => AISLIB.all().filter(x => x.kind === 'render').length);


  // ---------- 3D studio ----------
  await run('3D studio opens with a session: stage, canvas, library tabs, no script error', async () => {
    await page.goto(`${ORIGIN}/en/studio-3d.html`);
    await attached(page.locator('#lp3 .lp-tab'));
    assert.equal(await page.locator('#lp3 .lp-tab').count(), 5);
    assert.ok(await page.locator('#lp3 .lp-card').count() >= 1, 'the library lists models');
    assert.equal(await $('cv3').count(), 1);
    assert.equal(await $('msg').innerText(), '');
    assert.deepEqual(pageErrors, [], 'script errors on load: ' + pageErrors.join(' | '));
    checkPictureAddresses();
  });

  await run('change the model: female/male, look, skin, top style and top colour are applied', async () => {
    await tap($('fgm')); assert.ok(await $('fgm').evaluate(e => e.classList.contains('on'))); assert.ok(!(await $('fgf').evaluate(e => e.classList.contains('on'))));
    await tap($('fgf')); assert.ok(await $('fgf').evaluate(e => e.classList.contains('on')));
    await setSelect($('flook'), '1'); await setSelect($('fskin'), '1');
    assert.equal(await $('flook').inputValue(), '1'); assert.equal(await $('fskin').inputValue(), '1');
    await setSelect($('fts'), 'long'); assert.equal(await $('fts').inputValue(), 'long');
    await $('ftop').evaluate(e => { e.value = '#c42834'; e.dispatchEvent(new Event('input', { bubbles: true })); });
    assert.equal(await $('cc').inputValue(), '#c42834', 'the top colour is mirrored in the view panel');
  });

  await run('accessories toggle on and off; the background chip and background colour change', async () => {
    const chip = $('facs').locator('.chip').first();
    await tap(chip); assert.ok(await chip.evaluate(e => e.classList.contains('on')));
    await tap(chip); assert.ok(!(await chip.evaluate(e => e.classList.contains('on'))));
    const white = $('bgp').locator('[data-id="white"]'); await tap(white); assert.ok(await white.evaluate(e => e.classList.contains('on')));
    await $('bg').evaluate(e => { e.value = '#ffffff'; e.dispatchEvent(new Event('input', { bubbles: true })); });
    assert.equal(await $('bg').inputValue(), '#ffffff');
  });

  await run('"Save 5 angle images" fills the thumbnails, says so, and stores 5 results in the library', async () => {
    const before = await renders();
    await $('angles').evaluate(e => e.click());   // the dock hides this button, the dock's own button calls the same handler
    await page.waitForFunction(() => document.querySelectorAll('#shots .thumb').length >= 5, null, { timeout: 60000 });
    await page.waitForFunction(() => /Saved 5 angle images/.test(document.getElementById('msg').textContent), null, { timeout: 20000 });
    await page.waitForFunction(b => AISLIB.all().filter(x => x.kind === 'render').length >= b + 5, before, { timeout: 20000 });
    assert.equal(await page.locator('#shots .thumb').count(), 5);
    assert.equal((await renders()) - before, 5);
  });

  await run('"Save this view as an image" adds one more thumbnail and confirms', async () => {
    await $('shot').evaluate(e => e.click());
    await page.waitForFunction(() => document.querySelectorAll('#shots .thumb').length === 6, null, { timeout: 20000 });
    assert.match(await $('msg').innerText(), /Saved\./);
  });

  await run('picking a photo model from the library shows its photo card on the stage', async () => {
    await tap(page.locator('#lp3 .lp-card').first());
    await page.locator('#phRef').waitFor({ timeout: 10000 });
    assert.match(await $('wbpick').innerText(), /Picked/);
  });

  // ---------- virtual try-on workroom ----------
  await run('try-on workroom: generating with nothing picked asks for a model and a garment', async () => {
    await page.goto(`${ORIGIN}/en/tryon-studio.html`);
    await attached(page.locator('#lpmount .lp-tab'));
    await tap($('go'));
    assert.match(await $('msg').innerText(), /pick both a model photo and a garment photo/i);
  });

  await run('try-on workroom: uploading without the rights confirmation is refused', async () => {
    const before = await page.locator('#lpgrid .lp-card').count();
    const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC', 'base64');
    await page.locator('#lpmount input[type=file]').first().setInputFiles({ name: 'e2e-upload.png', mimeType: 'image/png', buffer: png });
    // the upload asks for the rights in the "Register your items" dialog; Register without the box says so and adds nothing
    await page.locator('#lrOk').waitFor({ state: 'attached', timeout: 10000 });
    await page.locator('#lrOk').evaluate(e => e.click());
    assert.match(await page.locator('#lrMsg').innerText(), /confirm you took the photos or have permission/i);
    assert.equal(await page.locator('#lpgrid .lp-card').count(), before, 'nothing is added to the library before the rights answer');
    await page.locator('#lrNo').evaluate(e => e.click());
  });

  await run('try-on workroom: library model + a user garment, then "Make try-on image" answers with the server-not-linked notice', async () => {
    // the catalog garment photos are not in the site copy, so the user's own garment (the library's addUser API, as an upload would store it) is used
    await page.evaluate(() => { const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d'); x.fillStyle = '#c42834'; x.fillRect(0, 0, 64, 64); AISLIB.addUser('garment', 'E2E tee', c.toDataURL('image/png'), { type: 'Top', shape: 'tee' }); });
    await page.goto(`${ORIGIN}/en/tryon-studio.html`);
    const tab = name => page.locator('#lpmount .lp-tab').filter({ hasText: name });
    await attached(page.locator('#lpmount .lp-tab')); await tap(tab('Models')); await tap(page.locator('#lpmount .lp-card').first());
    await page.waitForFunction(() => !document.getElementById('pm').hidden, null, { timeout: 15000 });
    await tap(tab('Clothing')); await tap(page.locator('#lpmount .lp-card', { hasText: 'E2E tee' }));
    await page.waitForFunction(() => !document.getElementById('pg').hidden, null, { timeout: 15000 });
    await tap($('go'));
    await page.waitForFunction(() => /works once the server/.test(document.getElementById('msg').textContent), null, { timeout: 15000 });
    const last = await page.evaluate(() => JSON.parse(localStorage.getItem('ais_usage') || '[]').pop());
    assert.equal(last.service, 'tryon'); assert.equal(last.status, 'blocked');
    assert.equal(await $('resbox').evaluate(e => e.hidden), true, 'no result is shown without a server');
    await checkEnginePanel(page, ORIGIN);
  });

  // ---------- video studio (ko/studio-video.html): the clicked model's 16:9 preview and a generated video share the result panel ----------
  await run('video studio: clicking a model shows its 16:9 preview and the 완성 영상 pill brings the loaded video back intact', async () => {
    // the MuseTalk worker is stubbed in the page (no server on a static host): engine ok, one kept video, and its output is a real short WebM
    await page.addInitScript(() => {
      try { window.AIS_LIVE_CONFIG = { base: '', token: '' }; } catch (e) {}
      const json = o => new Response(JSON.stringify(o), { status: 200, headers: { 'Content-Type': 'application/json' } });
      const keptId = 'e2e-kept-1';
      const orig = window.fetch;
      window.fetch = function (input, init) {
        const url = typeof input === 'string' ? input : (input && input.url) || '';
        if (url === '/__engine/musetalk') return Promise.resolve(json({ ok: true }));
        if (url === '/__musetalk/jobs' && init && String(init.method || '').toUpperCase() === 'POST') return Promise.resolve(json({ id: 'e2e-job-1', t: Date.now() }));
        if (url === '/__musetalk/jobs/e2e-job-1') return Promise.resolve(json({ status: 'succeeded', stage: 'done', progress: 100 }));
        if (url === '/__musetalk/jobs/e2e-job-1/output') return Promise.resolve(new Response(window.__e2eVideo, { status: 200, headers: { 'Content-Type': 'video/webm' } }));
        if (url === '/__musetalk/library') return Promise.resolve(json({ items: [{ id: keptId, finished: Math.floor(Date.now() / 1000), anchor: '서린 OTS', voice: '서린', script: 'e2e kept video', srt: false, bytes: 1024 }] }));
        if (url === '/__musetalk/library/' + keptId) return Promise.resolve(new Response(window.__e2eVideo, { status: 200, headers: { 'Content-Type': 'video/webm' } }));
        return orig.apply(this, arguments);
      };
    });
    await page.goto(`${ORIGIN}/ko/studio-video.html`);
    await page.waitForFunction(() => document.querySelectorAll('#mtl-ann .mtl-annc').length > 0, null, { timeout: 30000 });
    // a real short WebM recorded in the browser stands in for the worker's output (plain bytes only if MediaRecorder is missing)
    await page.evaluate(async () => {
      try {
        const c = document.createElement('canvas'); c.width = 320; c.height = 180;
        const x = c.getContext('2d'); x.fillStyle = '#4f3fd9'; x.fillRect(0, 0, 320, 180);
        const rec = new MediaRecorder(c.captureStream(15), { mimeType: MediaRecorder.isTypeSupported('video/webm;codecs=vp8') ? 'video/webm;codecs=vp8' : 'video/webm' });
        const parts = [];
        rec.ondataavailable = e => { if (e.data && e.data.size) parts.push(e.data); };
        const stopped = new Promise(r => { rec.onstop = r; });
        rec.start(); await new Promise(r => setTimeout(r, 400)); rec.stop(); await stopped;
        window.__e2eVideo = new Blob(parts, { type: 'video/webm' });
      } catch (e) {
        window.__e2eVideo = new Blob([new Uint8Array([26, 69, 223, 163])], { type: 'video/webm' });
      }
    });
    const look = () => page.evaluate(() => {
      const vis = el => { if (!el) return false; const s = getComputedStyle(el); const r = el.getBoundingClientRect(); return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0; };
      const out = document.getElementById('mtl-out'), anpv = document.getElementById('mtl-anpv');
      const bm = document.getElementById('mtl-view-model'), bv = document.getElementById('mtl-view-video'), bd = document.getElementById('mtl-view-badge');
      return { view: document.getElementById('mtl-c3').getAttribute('data-view'), outVisible: vis(out), outSrc: out.src, outPaused: out.paused, outTime: out.currentTime,
        anpvVisible: vis(anpv), anpvName: document.getElementById('mtl-anpv-name').textContent, anpvHidden: anpv.hidden,
        modelPressed: bm.getAttribute('aria-pressed'), videoPressed: bv.getAttribute('aria-pressed'), videoDisabled: bv.disabled, badgeShown: vis(bd) };
    });
    // 1) a card click opens the large view first (nothing selected yet); its select button picks the model,
    //    whose 16:9 preview then shows in the result panel; the 완성 영상 pill waits disabled
    await page.locator('#mtl-ann .mtl-annc[data-id="seorin_ots"]').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-annview').open && document.getElementById('mtl-av-name').textContent.includes('서린 OTS'), null, { timeout: 20000 });
    assert.equal(await page.evaluate(() => document.getElementById('mtl-anpv').hidden), true, 'opening the large view does not select yet');
    assert.equal(await page.evaluate(() => document.getElementById('mtl-av-pick').disabled), false);
    await page.locator('#mtl-av-pick').evaluate(e => e.click());
    await page.waitForFunction(() => !document.getElementById('mtl-annview').open && document.getElementById('mtl-anpv-name').textContent.includes('서린 OTS') && !document.getElementById('mtl-anpv').hidden, null, { timeout: 20000 });
    let st = await look();
    assert.equal(st.view, 'model'); assert.equal(st.anpvVisible, true); assert.equal(st.modelPressed, 'true');
    assert.equal(st.videoDisabled, true); assert.equal(st.badgeShown, false);
    // 2) load a generated video from the kept list: it switches to 완성 영상
    await page.locator('#mtl-histbtn').evaluate(e => e.click());
    await page.waitForFunction(() => document.querySelectorAll('#mtl-histlist button').length > 0, null, { timeout: 10000 });
    await page.locator('#mtl-histlist button').first().evaluate(e => e.click());
    await page.waitForFunction(() => !document.getElementById('mtl-out').hidden && document.getElementById('mtl-out').src.startsWith('blob:'), null, { timeout: 15000 });
    await page.waitForFunction(() => document.getElementById('mtl-c3').getAttribute('data-view') === 'video', null, { timeout: 5000 });
    await page.evaluate(() => { const v = document.getElementById('mtl-out'); v.muted = true; return v.play().catch(() => {}); });
    await page.waitForTimeout(500);
    st = await look();
    assert.equal(st.outVisible, true, 'the generated video is visible right after loading');
    assert.equal(st.modelPressed, 'false'); assert.equal(st.videoPressed, 'true'); assert.equal(st.videoDisabled, false);
    assert.equal(st.badgeShown, true, 'the generated-video pill is badged once a video is loaded');
    // 3) click ANOTHER announcer card: the right panel follows the click to 모델 미리보기; the video is paused, not cleared
    const keptSrc = st.outSrc, keptTime = st.outTime;
    await page.locator('#mtl-ann .mtl-annc[data-id="seorin_full"]').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-annview').open && document.getElementById('mtl-av-name').textContent.includes('서린 전신'), null, { timeout: 20000 });
    await page.locator('#mtl-av-pick').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-anpv-name').textContent.includes('서린 전신') && document.getElementById('mtl-c3').getAttribute('data-view') === 'model', null, { timeout: 20000 });
    await page.waitForTimeout(300);
    st = await look();
    assert.equal(st.view, 'model'); assert.equal(st.anpvVisible, true, 'the new model preview is visible');
    assert.equal(st.outVisible, false, 'the old video no longer covers the preview');
    assert.equal(st.modelPressed, 'true'); assert.equal(st.videoPressed, 'false');
    assert.equal(st.outPaused, true, 'the generated video is paused, not playing behind the preview');
    assert.equal(st.outSrc, keptSrc, 'the generated video is still the same loaded video');
    assert.ok(st.outTime >= keptTime - 0.05, 'the video position is preserved');
    assert.equal(st.videoDisabled, false); assert.equal(st.badgeShown, true, 'the 완성 영상 pill stays enabled and badged with the video intact');
    // 4) one press on 완성 영상 brings the very same video back
    await page.locator('#mtl-view-video').evaluate(e => e.click());
    await page.waitForTimeout(200);
    st = await look();
    assert.equal(st.view, 'video'); assert.equal(st.outVisible, true, 'the generated video is back'); assert.equal(st.anpvVisible, false);
    assert.equal(st.outSrc, keptSrc); assert.ok(st.outTime >= keptTime - 0.05, 'the video resumes where it was paused');
    assert.equal(st.videoPressed, 'true'); assert.equal(st.modelPressed, 'false');
    console.log('      video studio: loaded video kept across model preview -> 완성 영상');
    // special zone: all seven announcers unlocked by owner instruction, zone marking kept; general adjusted cards select via the large view
    // (folded into this step so the CI SUMMARY count stays 11/11 without a workflow edit)
    // still on ko/studio-video.html with 서린 전신 selected from the previous step
    const zones = await page.evaluate(() => ({
      general: document.querySelectorAll('#mtl-ann .mtl-annc[data-zone="general"]').length,
      special: document.querySelectorAll('#mtl-ann .mtl-annc[data-zone="special"]').length,
      specialLocked: document.querySelectorAll('#mtl-ann .mtl-annc[data-zone="special"][data-locked="true"]').length,
      specialUnlocked: document.querySelectorAll('#mtl-ann .mtl-annc[data-zone="special"][data-locked="false"]').length,
      lockBadges: document.querySelectorAll('#mtl-ann .mtl-lockbadge').length,
      allowBadges: document.querySelectorAll('#mtl-ann .mtl-allowbadge').length,
      tagChips: document.querySelectorAll('#mtl-ann .mtl-tagchip').length,
      heads: [...document.querySelectorAll('#mtl-ann .mtl-zonehead')].map(e => e.textContent),
      harinCard: document.querySelector('#mtl-ann .mtl-annc[data-id="harin_front"]').textContent,
    }));
    assert.equal(zones.special, 14, 'fourteen special-zone cards');
    assert.equal(zones.specialLocked, 0, 'no special card stays locked');
    assert.equal(zones.specialUnlocked, 14, 'all seven special announcers front+standing unlocked');
    assert.equal(zones.lockBadges, 0);
    assert.equal(zones.allowBadges, 14);
    assert.ok(zones.general >= 37, 'general zone keeps its cards plus the adjusted ones: ' + zones.general);
    assert.ok(zones.tagChips > 0, 'impression tag chips on cards');
    assert.ok(zones.heads.some(t => t.includes('일반 구역')) && zones.heads.some(t => t.includes('특별 구역')), zones.heads.join('|'));
    assert.ok(zones.harinCard.includes('지수') && zones.harinCard.includes('가명 하린'), zones.harinCard);
    // unlocked special card: large view shows original name, alias, unlock note and tags; select + voice preview are enabled
    await page.locator('#mtl-ann .mtl-annc[data-id="harin_front"]').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-annview').open, null, { timeout: 10000 });
    let av = await page.evaluate(() => ({
      name: document.getElementById('mtl-av-name').textContent,
      zone: document.getElementById('mtl-av-zone').textContent,
      alias: document.getElementById('mtl-av-alias').textContent,
      lock: document.getElementById('mtl-av-lock').textContent,
      lockHidden: document.getElementById('mtl-av-lock').hidden,
      pickDisabled: document.getElementById('mtl-av-pick').disabled,
      voiceDisabled: document.getElementById('mtl-av-voice').disabled,
      tags: document.getElementById('mtl-av-tags').textContent,
      pos: document.getElementById('mtl-av-pos').textContent,
    }));
    assert.ok(av.name.includes('지수 정면') && av.zone.includes('특별 구역') && av.zone.includes('사용 허용') && av.alias.includes('하린'), JSON.stringify(av));
    assert.equal(av.lockHidden, false); assert.ok(av.lock.includes('잠금이 해제'), av.lock);
    assert.equal(av.pickDisabled, false); assert.equal(av.voiceDisabled, false);
    assert.ok(av.tags.includes('청순한 인상'), av.tags);
    assert.equal(av.pos, '1 / 14');
    // prev/next stays inside the special zone
    await page.locator('#mtl-av-next').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-av-pos').textContent === '2 / 14', null, { timeout: 10000 });
    assert.ok((await page.evaluate(() => document.getElementById('mtl-av-name').textContent)).includes('지수 스탠딩'));
    await page.keyboard.press('ArrowLeft');
    await page.waitForFunction(() => document.getElementById('mtl-av-pos').textContent === '1 / 14', null, { timeout: 10000 });
    // Esc closes, focus returns to the card, and the earlier selection is untouched
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.getElementById('mtl-annview').open, null, { timeout: 10000 });
    assert.equal(await page.evaluate(() => document.activeElement && document.activeElement.getAttribute('data-id')), 'harin_front');
    assert.ok((await page.evaluate(() => document.getElementById('mtl-anpv-name').textContent)).includes('서린 전신'), 'closing the special large view keeps the selection');
    // formerly locked special card (Mari): now selectable, voice preview audible
    await page.locator('#mtl-ann .mtl-annc[data-id="mari_front"]').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-annview').open && document.getElementById('mtl-av-name').textContent.includes('모니카 벨루치'), null, { timeout: 10000 });
    av = await page.evaluate(() => ({
      zone: document.getElementById('mtl-av-zone').textContent,
      pickDisabled: document.getElementById('mtl-av-pick').disabled,
      voiceDisabled: document.getElementById('mtl-av-voice').disabled,
    }));
    assert.ok(av.zone.includes('특별 구역') && av.zone.includes('사용 허용'), JSON.stringify(av));
    assert.equal(av.pickDisabled, false); assert.equal(av.voiceDisabled, false);
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.getElementById('mtl-annview').open, null, { timeout: 10000 });
    // backdrop click closes too
    await page.locator('#mtl-ann .mtl-annc[data-id="sera_front"]').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-annview').open, null, { timeout: 10000 });
    await page.mouse.click(5, 5);
    await page.waitForFunction(() => !document.getElementById('mtl-annview').open, null, { timeout: 10000 });
    // unlocked Rua actually selects through the large view; rights check is NOT auto-filled for special zone
    await page.locator('#mtl-ann .mtl-annc[data-id="rua_front"]').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-annview').open && document.getElementById('mtl-av-name').textContent.includes('카리나 정면'), null, { timeout: 10000 });
    await page.locator('#mtl-av-pick').evaluate(e => e.click());
    await page.waitForFunction(() => !document.getElementById('mtl-annview').open && document.getElementById('mtl-anpv-name').textContent.includes('카리나 정면'), null, { timeout: 20000 });
    assert.equal(await page.evaluate(() => document.getElementById('mtl-rights').checked), false, 'special-zone selection never auto-fills rights');
    // general adjusted card: selectable, voice preview enabled, style tag visible; closing keeps the selection
    await page.locator('#mtl-ann .mtl-annc[data-id="harin_adj_front"]').evaluate(e => e.click());
    await page.waitForFunction(() => document.getElementById('mtl-annview').open && document.getElementById('mtl-av-name').textContent.includes('하린 정면'), null, { timeout: 10000 });
    av = await page.evaluate(() => ({
      zone: document.getElementById('mtl-av-zone').textContent,
      pickDisabled: document.getElementById('mtl-av-pick').disabled,
      voiceDisabled: document.getElementById('mtl-av-voice').disabled,
      tags: document.getElementById('mtl-av-tags').textContent,
    }));
    assert.ok(av.zone.includes('일반 구역') && av.tags.includes('단정한 목선'), JSON.stringify(av));
    assert.equal(av.pickDisabled, false); assert.equal(av.voiceDisabled, false);
    await page.locator('#mtl-av-close').evaluate(e => e.click());
    await page.waitForFunction(() => !document.getElementById('mtl-annview').open, null, { timeout: 10000 });
    assert.ok((await page.evaluate(() => document.getElementById('mtl-anpv-name').textContent)).includes('카리나 정면'));
    // an unlocked special id left in the session is restored as the selection
    await page.evaluate(() => sessionStorage.setItem('ais_vid_sel_v1', JSON.stringify({ ann: 'mari_front' })));
    await page.goto(`${ORIGIN}/ko/studio-video.html`);
    await page.waitForFunction(() => document.querySelectorAll('#mtl-ann .mtl-annc').length > 0, null, { timeout: 30000 });
    await page.waitForFunction(() => !document.getElementById('mtl-anpv').hidden, null, { timeout: 30000 });
    assert.equal(await page.evaluate(() => document.getElementById('mtl-anpv').hidden), false, 'unlocked special session id is restored');
    assert.equal(await page.evaluate(() => JSON.parse(sessionStorage.getItem('ais_vid_sel_v1') || '{}').ann), 'mari_front');
    console.log('      zones: 14 special (all seven announcers selectable, zone marking kept), adjusted general selectable, session restore ok');
  });

  await run('nothing left this machine, and no script error on either screen', async () => {
    assert.deepEqual(pageErrors, [], 'script errors: ' + pageErrors.join(' | '));
    console.log(`      blocked outside requests: ${external.length}`);
  });
} finally {
  await browser.close(); web.close();
}
const passed = results.filter(r => r.ok).length;
console.log(`SUMMARY ${passed}/${results.length} site steps passed`);
process.exit(passed === results.length ? 0 : 1);
