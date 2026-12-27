/* Try-on stage: 2D / 3D view of whatever is on the stage (a library model or a finished result).
   2D = the picture as it is (free zoom and pan).
   3D = the angle photos (made by the engine from this picture) turn like a 3D model:
        drag the picture, camera panel (dial, left / right, auto turn to the left or to the right, zoom, back to front).
   The pictures come from the angle set that the module in tryon-studio.html and assets/angauto.js build (window.__ang). */
(function () {
  var EN = document.documentElement.lang === 'en';
  function T(ko, en) { return EN ? en : ko; }
  var NAMES = { 0: T('정면', 'Front'), 45: T('우 45°', 'Right 45°'), 90: T('우측면', 'Right'), 135: T('우 뒤 45°', 'Back-right'), 180: T('뒷면', 'Back'), 225: T('좌 뒤 45°', 'Back-left'), 270: T('좌측면', 'Left'), 315: T('좌 45°', 'Left 45°') };
  function boot() {
    var pm = document.getElementById('pm');
    if (!pm || !window.__tryonLast || !window.__ang || !window.__ang.cuts) return setTimeout(boot, 600);
    if (document.getElementById('avMode')) return;
    // the zoom layer (.tz-in inside .tz-frame) wraps the stage picture a moment after load: put the overlay into it so it zooms with the picture
    if (!(pm.parentElement && pm.parentElement.classList.contains('tz-in')) && (boot.n = (boot.n || 0) + 1) < 24) return setTimeout(boot, 500);
    var tin = pm.parentElement, frame = pm.closest('.tz-frame') || tin.parentElement;
    if (getComputedStyle(frame).position === 'static') frame.style.position = 'relative';
    var css = document.createElement('style');
    css.textContent = '.av-i{position:absolute;object-fit:contain;pointer-events:none;opacity:0;display:none;user-select:none;-webkit-user-drag:none}' +
      '.av-grab{cursor:grab!important}.av-grab:active{cursor:grabbing!important}' +
      '.av-mode{position:absolute;top:12px;right:14px;z-index:7;display:none;background:rgba(255,255,255,.94);border:1px solid rgba(0,0,0,.12);border-radius:999px;padding:3px;box-shadow:0 2px 10px rgba(0,0,0,.14)}' +
      '.av-mode button{border:0;background:transparent;font:700 12.5px system-ui,"Malgun Gothic",sans-serif;padding:6px 14px;border-radius:999px;cursor:pointer;color:#3b3560}.av-mode button.on{background:#5b3df5;color:#fff}' +
      '.av-cam{position:absolute;right:14px;bottom:14px;z-index:7;display:none;width:148px;background:rgba(255,255,255,.95);border:1px solid rgba(0,0,0,.12);border-radius:16px;padding:8px 8px 9px;box-shadow:0 2px 12px rgba(0,0,0,.16);font:600 12px system-ui,"Malgun Gothic",sans-serif;color:#2a2548;text-align:center}' +
      '.av-cam .hd{display:flex;justify-content:space-between;align-items:center;padding:0 3px 2px;font-size:12px}.av-cam .hd span{color:#5b3df5}' +
      '.av-cam svg{display:block;margin:0 auto;width:84px!important;height:84px!important;max-width:none}.av-cam .dot{cursor:pointer}' +
      '.av-cam .row{display:flex!important;flex-wrap:nowrap!important;gap:4px;margin-top:5px}' +
      '.av-cam button{display:inline-flex!important;align-items:center;justify-content:center;flex:1;min-width:0!important;height:27px!important;min-height:0!important;padding:0 4px!important;border:0;border-radius:9px;background:#efedf7;color:#3b3560;font:700 11.5px system-ui,"Malgun Gothic",sans-serif!important;cursor:pointer;line-height:1;white-space:nowrap}' +
      '.av-cam button.on{background:#5b3df5;color:#fff}.av-cam .mk{width:100%;margin-top:5px;background:#5b3df5;color:#fff}.av-cam .fr,.av-cam .o3{width:100%;margin-top:5px}' +
      '.av-cam .st{margin-top:5px;font-weight:500;opacity:.78;font-size:11px;line-height:1.35}' +
      '.av-cam button[hidden]{display:none!important}#aisFloat3d{display:none!important}';
    document.head.appendChild(css);
    function mk(cls) { var i = document.createElement('img'); i.className = 'av-i ' + cls; i.alt = ''; i.draggable = false; tin.appendChild(i); return i; }
    var A = mk('a'), Bm = mk('b');
    var mode = document.createElement('div'); mode.id = 'avMode'; mode.className = 'av-mode';
    mode.innerHTML = '<button type="button" class="on" data-m="2d">2D</button><button type="button" data-m="3d">3D</button>'; frame.appendChild(mode);
    var cam = document.createElement('div'); cam.className = 'av-cam'; frame.appendChild(cam);
    var R = 30, C = 42, dotsHtml = '';
    [0, 45, 90, 135, 180, 225, 270, 315].forEach(function (d) {
      var r = d * Math.PI / 180; dotsHtml += '<circle class="dot" data-d="' + d + '" cx="' + (C + R * Math.sin(r)).toFixed(1) + '" cy="' + (C + R * Math.cos(r)).toFixed(1) + '" r="5.5"><title>' + NAMES[d] + '</title></circle>';
    });
    cam.innerHTML = '<div class="hd"><b>' + T('카메라', 'Camera') + '</b><span class="deg">0°</span></div>' +
      '<svg viewBox="0 0 84 84"><circle cx="42" cy="42" r="30" fill="none" stroke="#cfc9ee" stroke-width="2"/><circle cx="42" cy="42" r="4" fill="#cfc9ee"/>' + dotsHtml +
      '<line class="nd" x1="42" y1="42" x2="42" y2="72" stroke="#5b3df5" stroke-width="2.5" stroke-linecap="round"/></svg>' +
      '<div class="row"><button type="button" class="pv" title="' + T('왼쪽 방향 한 칸', 'One step to the left') + '">&#9664; ' + T('좌', 'L') + '</button><button type="button" class="nx" title="' + T('오른쪽 방향 한 칸', 'One step to the right') + '">' + T('우', 'R') + ' &#9654;</button></div>' +
      '<div class="row"><button type="button" class="al" title="' + T('왼쪽으로 계속 돌기', 'Keep turning to the left') + '">&#9664;&#9664; ' + T('자동', 'auto') + '</button><button type="button" class="ar" title="' + T('오른쪽으로 계속 돌기', 'Keep turning to the right') + '">' + T('자동', 'auto') + ' &#9654;&#9654;</button></div>' +
      '<div class="row"><button type="button" class="zm" title="' + T('축소', 'Zoom out') + '">&minus;</button><button type="button" class="zp" title="' + T('확대', 'Zoom in') + '">+</button><button type="button" class="fr">' + T('정면', 'Front') + '</button></div>' +
      '<button type="button" class="o3">' + T('3D 스튜디오에서 열기', 'Open in 3D studio') + '</button><div class="st"></div>';
    var deg = cam.querySelector('.deg'), st = cam.querySelector('.st'), nd = cam.querySelector('.nd');
    var ang = 0, drag = null, tween = 0, auto = 0, autoRaf = 0, readyDeg = {}, view = '2d';
    function sig(s) { s = s || ''; return s.length + ':' + s.slice(-64); }
    function shownSrc() { return pm.getAttribute('src') || ''; }
    function onStage() { return !pm.hidden && !!shownSrc(); }
    function matches() { try { var s = window.__ang.src ? window.__ang.src() : ''; return !!s && sig(s) === sig(shownSrc()); } catch (e) { return false; } }
    function sameAsResult() { try { var r = window.__tryonLast && window.__tryonLast.get(); return !!r && sig(r) === sig(shownSrc()); } catch (e) { return false; } }
 function cuts() { if (!matches()) return []; try { return window.__ang.cuts().filter(function (c) { return c.d >= 0 && c.u; }).sort(function (x, y) { return x.d - y.d; }); } catch (e) { return []; } }
    function ss(x) { x = Math.max(0, Math.min(1, (x - .3) / .4)); return x * x * (3 - 2 * x); }     // blend only in the middle: most of the time one clean view
    function sw(x) { x = Math.max(0, Math.min(1, (x - .36) / .28)); return x * x * (3 - 2 * x); }
    function norm(a) { return ((a % 360) + 360) % 360; }
    function ease(k) { return k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2; }
    var lastDir = 1, autoTimer = 0;
    function active() { return view === '3d' && onStage() && cuts().length >= 2; }
    function place(i) { i.style.left = pm.offsetLeft + 'px'; i.style.top = pm.offsetTop + 'px'; i.style.width = pm.offsetWidth + 'px'; i.style.height = pm.offsetHeight + 'px'; }
    function render() {
      var K = cuts(), a = ((ang % 360) + 360) % 360;
      if (view !== '3d' || K.length < 2 || !onStage()) { A.style.display = Bm.style.display = 'none'; A.style.opacity = Bm.style.opacity = 0; }
      else {
        var i = 0; for (var j = 0; j < K.length; j++) if (K[j].d <= a) i = j;
        var c = K[i], n = K[(i + 1) % K.length], sp = ((n.d - c.d) + 360) % 360 || 360, t = (sp > 60 ? sw : ss)((((a - c.d) + 360) % 360) / sp);
        place(A); place(Bm); if (A.getAttribute('src') !== c.u) A.src = c.u; if (Bm.getAttribute('src') !== n.u) Bm.src = n.u;
        var sq = (1 - 0.06 * Math.sin(Math.PI * t)).toFixed(4); A.style.transform = Bm.style.transform = 'scaleX(' + sq + ')';   // a little narrower while it turns
        A.style.display = Bm.style.display = 'block'; A.style.opacity = 1; Bm.style.opacity = t;
      }
      deg.textContent = Math.round(a) + '° ' + (NAMES[Math.round(a / 45) * 45 % 360] || '');
      var r = a * Math.PI / 180; nd.setAttribute('x2', (C + R * Math.sin(r)).toFixed(1)); nd.setAttribute('y2', (C + R * Math.cos(r)).toFixed(1));
      [].forEach.call(cam.querySelectorAll('.dot'), function (d) { var on = !!readyDeg[+d.getAttribute('data-d')]; d.setAttribute('fill', on ? '#5b3df5' : '#fff'); d.setAttribute('stroke', '#5b3df5'); d.setAttribute('stroke-width', on ? 0 : 1.5); d.style.opacity = on ? 1 : .55; });
    }
    function stopAuto() { auto = 0; cancelAnimationFrame(autoRaf); clearTimeout(autoTimer); cam.querySelector('.al').classList.remove('on'); cam.querySelector('.ar').classList.remove('on'); }
    function go(to, ms) {   // shortest way (a half turn goes on in the direction it was turning), eased, longer for longer ways
      stopAuto(); var from = norm(ang), d = ((to - from + 540) % 360) - 180, t0 = performance.now(); cancelAnimationFrame(tween);
      if (Math.abs(Math.abs(d) - 180) < .5) d = 180 * lastDir; if (d) lastDir = d > 0 ? 1 : -1;
      var dur = ms || Math.max(320, Math.min(950, 260 + Math.abs(d) * 3.4));
      (function s(t) { var k = Math.min(1, (t - t0) / dur); ang = from + d * ease(k); render(); if (k < 1) tween = requestAnimationFrame(s); else ang = norm(to); })(t0);
    }
    function step(dir) { var K = cuts(), a = ((ang % 360) + 360) % 360, ds = K.map(function (c) { return c.d; }); if (!ds.length) return; var best = null;
      for (var i = 0; i < ds.length; i++) { var diff = ((ds[i] - a) * dir + 720) % 360; if (diff > 1 && (best === null || diff < best.diff)) best = { diff: diff, d: ds[i] }; } if (best) go(best.d); }
    function nextCut(a, dir) { var best = null; cuts().forEach(function (c) { var diff = ((c.d - a) * dir + 720) % 360; if (diff > 1 && (best === null || diff < best.diff)) best = { diff: diff, d: c.d }; }); return best; }
    function startAuto(dir) {   // turntable: move to the next view, rest a moment on it, go on
      if (auto === dir) return stopAuto(); stopAuto(); if (!active()) return; auto = dir; lastDir = dir; cam.querySelector(dir > 0 ? '.al' : '.ar').classList.add('on');
      (function next() {
        if (!auto) return; var a = norm(ang), b = nextCut(a, dir); if (!b) return stopAuto();
        var from = a, d = dir * b.diff, t0 = performance.now(), dur = Math.max(800, Math.min(1400, b.diff * 18));
        (function s(t) { if (!auto) return; var k = Math.min(1, (t - t0) / dur); ang = from + d * ease(k); render(); if (k < 1) autoRaf = requestAnimationFrame(s); else { ang = norm(b.d); render(); autoTimer = setTimeout(next, 650); } })(t0);
      })();
    }
    tin.addEventListener('pointerdown', function (e) {
      var t = e.target; if (e.button || (t !== pm && !(t.classList && t.classList.contains('av-i')))) return;
      if (!active()) return;
      stopAuto(); drag = { x: e.clientX, a: ang }; cancelAnimationFrame(tween); try { tin.setPointerCapture(e.pointerId); } catch (_) { } e.stopPropagation(); e.preventDefault();
    }, true);
    tin.addEventListener('pointermove', function (e) { if (!drag) return; ang = drag.a - (e.clientX - drag.x) * 0.45; render(); e.stopPropagation(); }, true);
    function end(e) {   // let go: settle on the nearest view (in between there are two pictures on top of each other)
      if (!drag) return; var moved = ang - drag.a; drag = null; try { tin.releasePointerCapture(e.pointerId); } catch (_) { }
      if (moved) lastDir = moved > 0 ? 1 : -1; var a = norm(ang), best = null; cuts().forEach(function (c) { var dd = Math.abs(((c.d - a + 540) % 360) - 180); if (best === null || dd < best.dd) best = { dd: dd, d: c.d }; });
      if (best && best.dd > 1.5) go(best.d, 360);
    }
    tin.addEventListener('pointerup', end, true); tin.addEventListener('pointercancel', end, true);
    tin.addEventListener('dblclick', function (e) { if (active()) { go(0); e.stopPropagation(); } }, true);
    document.addEventListener('keydown', function (e) {
      if (!active() || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target.tagName || '')) || e.target.isContentEditable) return;
      if (e.key === 'ArrowLeft') { step(1); e.preventDefault(); } else if (e.key === 'ArrowRight') { step(-1); e.preventDefault(); }
    });
    function zoomBtn(k) { var b = document.querySelector('.ch-zoom [data-z="' + k + '"]'); if (b) b.click(); }
    cam.addEventListener('click', function (e) {
      var d = e.target.closest && e.target.closest('.dot'); if (d) return go(+d.getAttribute('data-d'));
      if (e.target.closest('.pv')) { stopAuto(); return step(1); } if (e.target.closest('.nx')) { stopAuto(); return step(-1); }
      if (e.target.closest('.al')) return startAuto(1); if (e.target.closest('.ar')) return startAuto(-1);
      if (e.target.closest('.zp')) return zoomBtn('+'); if (e.target.closest('.zm')) return zoomBtn('-'); if (e.target.closest('.fr')) return go(0);
      if (e.target.closest('.o3')) { var f = document.getElementById('aisFloat3d'); if (f) f.click(); else location.href = 'studio-3d.html'; }
    });
    mode.addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return; view = b.getAttribute('data-m') === '3d' ? '3d' : '2d'; ang = 0; stopAuto(); cancelAnimationFrame(tween);
      [].forEach.call(mode.querySelectorAll('button'), function (x) { x.classList.toggle('on', x === b); });
      refresh();
    });
    function refresh() {
      rebind();
      var has = onStage(), K = cuts(), m = matches(); readyDeg = {}; K.forEach(function (c) { readyDeg[c.d] = 1; });
      var res = has && (m || sameAsResult()); mode.style.display = res ? 'block' : 'none'; cam.style.display = res && view === '3d' ? 'block' : 'none';
      var n = 0; try { n = m ? window.__ang.count() : 0; } catch (e) { } var tot = (window.__angMode && window.__angMode() === '4') ? 4 : 8;
      var gen = m && n > 0 && n < tot;
      st.textContent = K.length >= 2 ? (gen ? T('각도 컷 만드는 중 ', 'Making views ') + n + '/' + tot : T('끌어서 돌려 보세요', 'Drag to turn')) : (gen ? T('각도 컷 만드는 중 ', 'Making views ') + n + '/' + tot : T('이 사진은 각도 컷이 없어요. 시착을 만들면 함께 만들어져요', 'No angle views for this picture. They are made together with a try-on'));
      storeCuts();
      pm.classList.toggle('av-grab', active()); if (!has) { ang = 0; stopAuto(); } render();
    }
    var curId = null, savedSig = '', stored = {};
    function storeCuts() {   // the views of a result that is saved in the library are kept with it
      if (!curId || stored[curId] || !window.AISLIB || !AISLIB.cutsPut || sig(shownSrc()) !== savedSig || !matches()) return;
      var tot = (window.__angMode && window.__angMode() === '4') ? 4 : 8; if (window.__ang.count() < tot) return;
      var o = null; try { o = JSON.parse(sessionStorage.getItem('ais_ang8') || 'null'); } catch (e) { } if (!o || !o.cuts || o.cuts.length < 4) return;
      stored[curId] = 1; AISLIB.cutsPut(curId, o.cuts);
    }
    window.addEventListener('ais-render-saved', function (e) { var id = e.detail && e.detail.id; if (!id) return; curId = id; savedSig = sig(shownSrc()); storeCuts(); });
    window.__angOpenSaved = function (id) {   // a saved result was opened: its angle views come back with it
      curId = id; stored[id] = 0; savedSig = '';
      setTimeout(function () { savedSig = sig(shownSrc()); if (!window.AISLIB || !AISLIB.cutsGet) return; AISLIB.cutsGet(id).then(function (c) { if (c && c.length >= 2 && curId === id) { stored[id] = 1; window.__ang.load(c, shownSrc()); } }); }, 900);
    };
    // a saved result chosen from the library (Ours / All -> Model) is the current result too: regenerate, video, angles, export and Photo work on it
    function restoreRecipe(it, lp) { var a = it.attrs || {}, say = function (t) { var m = document.getElementById('msg'); if (m) m.textContent = t; }; function ids(s) { return String(s || '').split(',').filter(function (x) { return x && AISLIB.get(x); }); } var M = ids(a.rM), G = ids(a.rG); if (!M.length || !G.length) { say(T('이 저장 결과에는 만든 모델·의류 정보가 없어요. 다시 만들려면 모델과 의류를 골라 주세요.', 'This saved result has no record of its model and clothes. Pick a model and clothes to make it again.')); return; } setTimeout(function () { try { lp.setSel('model', M); lp.setSel('garment', G); lp.setSel('prop', ids(a.rP)); lp.setSel('bg', ids(a.rB)); lp.setSel('pose', ids(a.rO)); } catch (e) { } say(T('이 결과를 만든 모델과 의류를 불러왔어요. “다시 생성”으로 새로 만들 수 있어요.', 'The model and clothes that made this result are back. Use Regenerate to make a new one.')); }, 150); }
 var lpm = document.getElementById('lpmount'), seenModel = null;
    setInterval(function () {
      var lp = lpm && lpm._lp; if (!lp || !window.AISLIB) return;
      var id = (lp.sel.model || [])[0] || ''; if (seenModel === null) { seenModel = id; return; } if (id === seenModel) return; seenModel = id;
      if (window.__keepRes) return;   // a restore after a menu trip brings back its own result
      var it = id && AISLIB.get(id); if (it && it.kind === 'render') { var src = it.full || it.src; if (src && window.__tryonShowResult) { window.__tryonShowResult(src); window.__angOpenSaved(id); restoreRecipe(it, lp); } }
    }, 400);
    /* back from another menu: the result is put back in a moment (full size), after the views were attached to the picture shown first; attach them to the final picture */
    var restoredAt = 0; window.addEventListener('ais-result-restored', function () { restoredAt = Date.now(); });
    function rebind() {
      if (!restoredAt || Date.now() - restoredAt > 30000 || matches() || !onStage()) return;
      var im = document.getElementById('resimg'); if (!im || !im.getAttribute('src') || sig(im.getAttribute('src')) !== sig(shownSrc())) return;   // only while the result is on the stage
      var o = null; try { o = JSON.parse(sessionStorage.getItem('ais_ang8') || 'null'); } catch (e) { } if (!o || !o.cuts || o.cuts.length < 2) return;
      try { window.__ang.load(o.cuts, shownSrc()); } catch (e) { }
    }
    /* sending the result to the 3D studio switches the engine and stops the angle views that are still being made: ask for a second press */
    var guardAt = 0;
    document.addEventListener('click', function (e) {
      var tg = e.target.closest && e.target.closest('#to3d,#aisFloat3d'); if (!tg || !window.__angBusy || !window.__angBusy()) return;
      if (Date.now() - guardAt < 8000) return;   // second press: go on
      guardAt = Date.now(); e.stopImmediatePropagation(); e.preventDefault();
      var m = document.getElementById('msg'), n = 0; try { n = window.__ang.count(); } catch (x) { }
      if (m) m.textContent = T('각도 컷을 아직 만드는 중이에요(' + n + '장). 3D로 보내면 남은 컷이 만들어지지 않아요. 그래도 보내려면 한 번 더 누르세요.', 'The angle views are still being made (' + n + '). Sending to 3D now stops the rest. Press again to send anyway.');
    }, true);
    window.addEventListener('ais-lib-changed', refresh); setInterval(refresh, 500); refresh();
    window.__angView = { go: go, angle: function () { return ((ang % 360) + 360) % 360; }, view: function () { return view; } };
  }
  boot();
})();
