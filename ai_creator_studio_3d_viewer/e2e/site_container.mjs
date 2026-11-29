// E-0b: the engine CONTAINER (ai_creator_studio_backend_starter/Dockerfile) driven from the real 3D studio page in a real browser.
// Needs a running container and: AIS_BASE (http://localhost:8800), AIS_TOKEN, AIS_WS (an existing workspace), optional SITE_PORT (4782, must be in the server's APP_CORS_ORIGINS).
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createReadStream, existsSync, statSync, mkdirSync, writeFileSync } from 'node:fs';
import { dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from './harness.mjs';

const { AIS_BASE, AIS_TOKEN, AIS_WS } = process.env;
assert.ok(AIS_BASE && AIS_TOKEN && AIS_WS, 'set AIS_BASE, AIS_TOKEN and AIS_WS');
const SITE = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', 'site');
const PORT = Number(process.env.SITE_PORT || 4782), ORIGIN = `http://localhost:${PORT}`;
const OUT = process.env.E2E_OUT || join(process.cwd(), 'container-e2e'); mkdirSync(OUT, { recursive: true });
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.webp': 'image/webp', '.woff2': 'font/woff2' };
const web = createServer((req, res) => {
  const file = join(SITE, decodeURIComponent((req.url || '/').split('?')[0]));
  if (!file.startsWith(SITE) || !existsSync(file) || statSync(file).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': MIME[extname(file)] || 'application/octet-stream' }); createReadStream(file).pipe(res);
}).listen(PORT, '127.0.0.1');

let browser; const results = [];
const run = async (name, fn) => { const t = Date.now(); try { await fn(); results.push(true); console.log(`PASS  ${name} (${Date.now() - t} ms)`); } catch (e) { results.push(false); console.log(`FAIL  ${name}\n      ${String(e && e.message || e).split('\n').slice(0, 5).join('\n      ')}`); } };
try {
  try { browser = await chromium.launch(); } catch { browser = await chromium.launch({ channel: 'chrome' }); }   // this PC's bundled Chromium can be a different version than the installed playwright
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  await page.goto(`${ORIGIN}/ko/studio-3d.html`);
  await page.addScriptTag({ url: `${ORIGIN}/assets/ais_api_live.js` });   // the pages do not load it yet (the design window merges it)
  await page.evaluate(([base, token, ws]) => AIS_LIVE.configure({ base, token: () => token, workspaceId: ws }), [AIS_BASE, AIS_TOKEN, AIS_WS]);

  await run('connection test: reachable, signed in, workspace usable, flag open, Blender installed', async () => {
    const c = await page.evaluate(() => AIS_LIVE.check());
    assert.deepEqual(c, { reachable: true, signedIn: true, workspace: true, flagOpen: true, blender: true }, JSON.stringify(c));
  });
  await run('render (page look values, 5 angles, photo = Blender in the container) -> five real pictures', async () => {
    const t0 = Date.now();
    // the page's own controls and handlers (DOM events, not Playwright clicks: the page's WebGL loop keeps headless Chromium from ever being "stable")
    await page.evaluate(() => { const set = (id, v) => { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }; document.getElementById('fgf').click(); set('fskin', '2'); set('ftop', '#cc2222'); set('fbot', '#2244aa'); });
    const r = await page.evaluate(async () => { const hex = id => parseInt(document.getElementById(id).value.slice(1), 16); try { return await AIS_API.studio3d.render({ sex: 'female', garments: ['top', 'bottom'], pose: 'walking', angles: [0, 45, 90, 180, 270], renderer: 'photo', look: { skin: +document.getElementById('fskin').value, top: hex('ftop'), bottom: hex('fbot') } }); } catch (e) { throw new Error('LIVE ' + JSON.stringify(e && e.code ? e : String(e && e.message || e))); } });
    console.log(`      render ${Date.now() - t0} ms, renderer=${r && r.renderer}`);
    assert.equal(r.images.length, 5);
    assert.ok(r.qc.passed);
    const info = await page.evaluate(async imgs => Promise.all(imgs.map(async im => { const img = new Image(); img.src = im.url; await img.decode(); const c = document.createElement('canvas'); c.width = img.width; c.height = img.height; const g = c.getContext('2d'); g.drawImage(img, 0, 0); const d = g.getImageData(0, 0, c.width, c.height).data; let lo = 255, hi = 0; for (let i = 0; i < d.length; i += 4) { const v = d[i] + d[i + 1] + d[i + 2]; lo = Math.min(lo, v / 3); hi = Math.max(hi, v / 3); } return { w: img.width, h: img.height, spread: hi - lo, url: c.toDataURL('image/png') }; })), r.images);
    assert.ok(info.every(i => i.spread > 40), 'each picture is a real, non-flat image');
    info.forEach((i, n) => writeFileSync(join(OUT, `angle_${[0, 45, 90, 180, 270][n]}.png`), Buffer.from(i.url.split(',')[1], 'base64')));
  });
  await run('a wrong token is told apart (NOSESSION) and nothing throws', async () => {
    const c = await page.evaluate(([b, w]) => { AIS_LIVE.configure({ base: b, token: () => 'tok-wrong', workspaceId: w }); return AIS_LIVE.check(); }, [AIS_BASE, AIS_WS]);
    assert.equal(c.why, 'NOSESSION');
  });
} finally { await browser?.close(); web.close(); }
console.log(`SUMMARY ${results.filter(Boolean).length}/${results.length} container steps passed`);
process.exit(results.every(Boolean) ? 0 : 1);
