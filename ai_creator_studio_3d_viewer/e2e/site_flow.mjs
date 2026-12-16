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


  // ---------- the pictures a static host has to answer ----------
  // The site asks for its pictures as /_blob/<hash> (the demo server answers those addresses itself). A static host has no code to do that, so
  // site/_redirects and site/vercel.json carry the mapping (tools/pages/gen_blob_routes.py). This is the step whose absence left the models
  // blank on a static host: 36 model entries pointed at an address that no folder answered, because the full-size pictures live in _blob_hires.
  await run('every /_blob/ picture address maps to a file the copy really has (the 36 model photos included)', async () => {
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
    assert.equal(models.length, 36, 'the library should list 36 models');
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
  });

  // ---------- 3D studio ----------
  await run('3D studio opens with a session: stage, canvas, library tabs, no script error', async () => {
    await page.goto(`${ORIGIN}/en/studio-3d.html`);
    await attached(page.locator('#lp3 .lp-tab'));
    assert.equal(await page.locator('#lp3 .lp-tab').count(), 5);
    assert.ok(await page.locator('#lp3 .lp-card').count() >= 1, 'the library lists models');
    assert.equal(await $('cv3').count(), 1);
    assert.equal(await $('msg').innerText(), '');
    assert.deepEqual(pageErrors, [], 'script errors on load: ' + pageErrors.join(' | '));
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
  });

  // ---------- connecting an engine server from the public pages ----------
  // On a static host there is no engine behind the pages, so the person using the site puts the server's https address in themselves. This
  // checks that the panel on the try-on page saves it to this browser and that "test connection" really reaches a server (a stub here).
  await run('try-on page: an engine server address is saved in this browser and the connection test reaches it', async () => {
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
      await page.goto(`${ORIGIN}/ko/tryon-studio.html`);
      await page.evaluate(() => { try { localStorage.removeItem('ais_engine_conn'); } catch (e) {} });
      await page.goto(`${ORIGIN}/ko/tryon-studio.html`);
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
      await panel.locator('button').nth(2).evaluate(e => e.click());      // and clearing it leaves no setting behind
      assert.equal(await page.evaluate(() => localStorage.getItem('ais_engine_conn')), null);
      assert.equal(await page.evaluate(() => window.AIS_LIVE_CONFIG), null);
    } finally { stub.close(); }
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
