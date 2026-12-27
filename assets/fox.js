/* Desert-fox guide: roams the whole screen, click to ask. Pre-written answers (no AI backend). */
(function () {
  if (window.top !== window || /[?&]embed=1/.test(location.search)) return;
  try { if (!localStorage.getItem('ais_session')) return; } catch (e) { return; }
  var pg = (document.body && document.body.getAttribute('data-page')) || '';
  if (/^ops/.test(pg)) return;
  var off = false; try { off = sessionStorage.getItem('ais_fox_off') === '1'; } catch (e) {}
  var ALL = window.AIS_FOX_DATA; if (!ALL) return;
  var D = ALL[/^en/i.test(document.documentElement.lang || '') ? 'en' : 'ko'];
  var BASE = ((document.currentScript && document.currentScript.src) || '').replace(/[^\/]*$/, '');
  var lk = document.createElement('link'); lk.rel = 'stylesheet'; lk.href = BASE + 'fox.css'; document.head.appendChild(lk);
  function backBtn() {
    var b = document.createElement('button'); b.type = 'button'; b.id = 'foxBack'; b.setAttribute('aria-label', D.show); b.title = D.show;
    b.innerHTML = '<img alt="" src="' + BASE + '../img/fox-1.webp"><span>' + D.show + '</span>';
    b.addEventListener('click', function () { try { sessionStorage.removeItem('ais_fox_off'); } catch (e) {} b.remove(); boot(); });
    document.body.appendChild(b);
  }
  if (off) { backBtn(); return; }
  boot();
  function boot() {
  var calm = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var IMG = { idle: BASE + '../img/fox-2.webp', hi: BASE + '../img/fox-1.webp', run: BASE + '../img/fox-run.webp' };
  var fox = document.createElement('button');
  fox.id = 'fox'; fox.type = 'button'; fox.setAttribute('aria-label', D.aria);
  fox.innerHTML = '<img alt="" draggable="false" src="' + IMG.idle + '">';
  var img = fox.firstChild;
  var bub = document.createElement('div'); bub.id = 'foxBub'; bub.setAttribute('aria-hidden', 'true');
  var pan = document.createElement('section'); pan.id = 'foxPan'; pan.hidden = true;
  pan.setAttribute('role', 'dialog'); pan.setAttribute('aria-label', D.title);
  pan.innerHTML = '<div class="fp-h"><b></b><span><button type="button" class="fp-off">' + D.hide + '</button><button type="button" class="fp-x" aria-label="' + D.close + '">×</button></span></div>' +
    '<div class="fp-log" role="log" aria-live="polite"></div><div class="fp-chips"></div>' +
    '<form class="fp-f" autocomplete="off"><input type="text" maxlength="120" aria-label="' + D.label + '" placeholder="' + D.ph + '"><button class="btn btn-primary" type="submit">' + D.send + '</button></form>' +
    '<p class="fp-n"></p>';
  pan.querySelector('b').textContent = D.title; pan.querySelector('.fp-n').textContent = D.note;
  document.body.appendChild(fox); document.body.appendChild(bub); document.body.appendChild(pan);
  var log = pan.querySelector('.fp-log'), chips = pan.querySelector('.fp-chips'), form = pan.querySelector('form'), inp = form.querySelector('input');

  var W = 118, H = 105, x = 0, y = 0, open = false, timer = null, bt = null, moving = false;
  function size() { W = innerWidth < 600 ? 92 : 118; H = Math.round(W * 0.89); fox.style.width = W + 'px'; fox.style.height = H + 'px'; }
  function pos(nx, ny, dur) {
    fox.style.transition = dur ? 'transform ' + dur + 's linear' : 'none';
    fox.style.transform = 'translate3d(' + Math.round(nx) + 'px,' + Math.round(ny) + 'px,0)';
    x = nx; y = ny; bubPos();
  }
  function bubPos() {
    var bx = Math.min(Math.max(8, x + W / 2 - 110), innerWidth - 228), by = y - 46;
    if (by < 8) by = y + H + 6;
    bub.style.transform = 'translate3d(' + Math.round(bx) + 'px,' + Math.round(by) + 'px,0)';
  }
  function say(t, ms) { bub.textContent = t; bub.classList.add('on'); clearTimeout(bt); bt = setTimeout(function () { bub.classList.remove('on'); }, ms || 4500); }
  function rnd(a, b) { return a + Math.random() * (b - a); }
  function wander() {
    clearTimeout(timer);
    if (open || calm) return;
    var tx = rnd(8, Math.max(9, innerWidth - W - 8)), ty = rnd(76, Math.max(77, innerHeight - H - 8));
    go(tx, ty, function () { timer = setTimeout(wander, rnd(2500, 6000)); if (Math.random() < .35) say(D.idleLines[Math.floor(Math.random() * D.idleLines.length)]); });
  }
  var doneCb = null;
  function go(tx, ty, cb) {
    var d = Math.hypot(tx - x, ty - y), dur = Math.max(.5, d / 110);
    img.src = IMG.run; img.style.transform = tx < x - 4 ? 'scaleX(-1)' : 'none'; moving = true;
    pos(tx, ty, dur); doneCb = cb;
    clearTimeout(go.t); go.t = setTimeout(function () { moving = false; img.src = IMG.idle; img.style.transform = 'none'; if (doneCb) { var c = doneCb; doneCb = null; c(); } }, dur * 1000 + 30);
  }
  function addMsg(cls, txt, links) {
    var d = document.createElement('div'); d.className = 'fp-m ' + cls; d.textContent = txt;
    if (links && links.length) { var p = document.createElement('div'); p.className = 'fp-l'; links.forEach(function (l) { var a = document.createElement('a'); a.href = l[1]; a.target = '_blank'; a.rel = 'noopener'; a.textContent = l[0]; p.appendChild(a); }); d.appendChild(p); }
    log.appendChild(d); log.scrollTop = log.scrollHeight;
  }
  function find(t) {
    t = ' ' + t.toLowerCase() + ' '; var best = null, bs = 0;
    D.kb.forEach(function (e) { var s = 0; e.k.forEach(function (k) { if (t.indexOf(k.toLowerCase()) > -1) s += k.length > 2 ? 2 : 1; }); if (s > bs) { bs = s; best = e; } });
    return best;
  }
  function ask(t) {
    t = (t || '').trim(); if (!t) return; addMsg('u', t);
    if (!calm) img.src = IMG.run;
    setTimeout(function () {
      var e = find(t);
      if (e) { addMsg('b', e.a, e.l); if (!calm && !moving) img.src = IMG.hi; } else { addMsg('b', D.fallback, D.fallbackLinks); if (!moving) img.src = IMG.idle; }
      setTimeout(function () { if (!moving) img.src = IMG.idle; }, 4000);
    }, 600);
  }
  D.chips.forEach(function (c) { var b = document.createElement('button'); b.type = 'button'; b.textContent = c; b.onclick = function () { ask(c); }; chips.appendChild(b); });
  form.addEventListener('submit', function (ev) { ev.preventDefault(); var v = inp.value; inp.value = ''; ask(v); });
  addMsg('b', D.bubble);

  function openPan() {
    if (open) return; open = true; pan.hidden = false; clearTimeout(timer); bub.classList.remove('on');
    var r = pan.getBoundingClientRect();
    var tx = innerWidth < 600 ? innerWidth - W - 10 : Math.max(8, r.left - W - 6), ty = innerWidth < 600 ? Math.max(76, r.top - H - 4) : Math.max(76, r.bottom - H);
    go(tx, ty, function () { img.src = IMG.hi; }); inp.focus({ preventScroll: true });
  }
  function closePan() { if (!open) return; open = false; pan.hidden = true; img.src = IMG.idle; fox.focus({ preventScroll: true }); timer = setTimeout(wander, 1500); }
  var drag = null, moved = false;
  fox.addEventListener('pointerdown', function (e) {
    if (e.button > 0) return;
    var r = fox.getBoundingClientRect();
    drag = { sx: e.clientX, sy: e.clientY, ox: r.left, oy: r.top, on: false, id: e.pointerId };
    try { fox.setPointerCapture(e.pointerId); } catch (er) {}
  });
  fox.addEventListener('pointermove', function (e) {
    if (!drag) return;
    var dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
    if (!drag.on) {
      if (Math.hypot(dx, dy) < 6) return;
      drag.on = true; moved = true; clearTimeout(timer); clearTimeout(go.t); doneCb = null; moving = false;
      img.src = IMG.hi; img.style.transform = 'none'; fox.classList.add('drag'); bub.classList.remove('on');
    }
    pos(Math.min(Math.max(0, drag.ox + dx), innerWidth - W), Math.min(Math.max(0, drag.oy + dy), innerHeight - H), 0);
  });
  function endDrag() {
    if (!drag) return; var was = drag.on; drag = null; fox.classList.remove('drag');
    if (was) { img.src = IMG.idle; if (!open) timer = setTimeout(wander, 30000); setTimeout(function () { moved = false; }, 0); } else moved = false;
  }
  fox.addEventListener('pointerup', endDrag); fox.addEventListener('pointercancel', endDrag);
  fox.addEventListener('click', function () { if (moved) { moved = false; return; } open ? closePan() : openPan(); });
  pan.querySelector('.fp-x').addEventListener('click', closePan);
  pan.querySelector('.fp-off').addEventListener('click', function () { try { sessionStorage.setItem('ais_fox_off', '1'); } catch (e) {} clearTimeout(timer); fox.remove(); bub.remove(); pan.remove(); backBtn(); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closePan(); });
  addEventListener('resize', function () { size(); var nx = Math.min(x, Math.max(8, innerWidth - W - 8)), ny = Math.min(y, Math.max(76, innerHeight - H - 8)); pos(nx, ny, 0); });

  size();
  var sx = innerWidth - W - 24, sy = innerHeight - H - 24;
  try { var sv = JSON.parse(sessionStorage.getItem('ais_fox_pos') || 'null'); if (sv) { sx = sv[0]; sy = sv[1]; } } catch (e) {}
  pos(Math.min(Math.max(8, sx), Math.max(8, innerWidth - W - 8)), Math.min(Math.max(76, sy), Math.max(76, innerHeight - H - 8)), 0);
  addEventListener('pagehide', function () { try { sessionStorage.setItem('ais_fox_pos', JSON.stringify([x, y])); } catch (e) {} });
  setTimeout(function () { say(D.hello, 6000); }, 800);
  if (!calm) timer = setTimeout(wander, 3500);
  }
})();
