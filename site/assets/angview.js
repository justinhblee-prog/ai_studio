/* Try-on stage: turn the finished result right on the stage (like the 3D studio).
   - drag the picture sideways to turn it; it stays where you leave it (no auto-spin)
   - camera dial (bottom right): jump to a view, step with the arrows, "front" brings it back
   - 2D / 3D switch (top right): 2D = the result as it is (free zoom and pan); 3D = the angle photos turn like a 3D model (drag, camera dial)
   The pictures come from the angle set that assets/angauto.js and the module in tryon-studio.html build (window.__ang.cuts()). */
(function () {
  var EN = document.documentElement.lang === 'en';
  function T(ko, en) { return EN ? en : ko; }
  var NAMES = { 0: T('정면', 'Front'), 45: T('우 45°', 'Right 45°'), 90: T('우측면', 'Right'), 135: T('우 뒤 45°', 'Back-right'), 180: T('뒷면', 'Back'), 225: T('좌 뒤 45°', 'Back-left'), 270: T('좌측면', 'Left'), 315: T('좌 45°', 'Left 45°') };
  function boot() {
    var pm = document.getElementById('pm');
    if (!pm || !window.__tryonLast || !window.__ang || !window.__ang.cuts) return setTimeout(boot, 600);
    if (document.getElementById('avMode')) return;
    // the zoom layer (.tz-in inside .tz-frame) wraps the stage picture a moment after load: put the overlay into it so it zooms and pans with the picture
    if (!(pm.parentElement && pm.parentElement.classList.contains('tz-in')) && (boot.n = (boot.n || 0) + 1) < 24) return setTimeout(boot, 500);
    var tin = pm.parentElement, frame = pm.closest('.tz-frame') || tin.parentElement;
    if (getComputedStyle(frame).position === 'static') frame.style.position = 'relative';
    var css = document.createElement('style');
    css.textContent = '.av-i{position:absolute;object-fit:contain;pointer-events:none;opacity:0;display:none;user-select:none;-webkit-user-drag:none}' +
      '.av-grab{cursor:grab!important}.av-grab:active{cursor:grabbing!important}' +
      '.av-mode{position:absolute;top:12px;right:14px;z-index:7;display:none;background:rgba(255,255,255,.94);border:1px solid rgba(0,0,0,.12);border-radius:999px;padding:3px;box-shadow:0 2px 10px rgba(0,0,0,.14)}' +
      '.av-mode button{border:0;background:transparent;font:700 12.5px system-ui,"Malgun Gothic",sans-serif;padding:6px 14px;border-radius:999px;cursor:pointer;color:#3b3560}.av-mode button.on{background:#5b3df5;color:#fff}' +
      '.av-cam{position:absolute;right:14px;bottom:14px;z-index:7;display:none;width:128px;background:rgba(255,255,255,.94);border:1px solid rgba(0,0,0,.12);border-radius:16px;padding:8px 8px 9px;box-shadow:0 2px 12px rgba(0,0,0,.16);font:600 12px system-ui,"Malgun Gothic",sans-serif;color:#2a2548;text-align:center}' +
      '.av-cam svg{display:block;margin:0 auto;width:84px!important;height:84px!important;max-width:none}.av-cam .dot{cursor:pointer}.av-cam .row{display:flex;align-items:center;justify-content:space-between;gap:4px;margin-top:2px}' +
      '.av-cam .row button,.av-cam .fr{border:0;background:#efedf7;color:#3b3560;border-radius:9px;font:700 12px system-ui,"Malgun Gothic",sans-serif;padding:5px 9px;cursor:pointer}.av-cam .fr{width:100%;margin-top:6px}' +
      '.av-cam .row{display:flex!important;flex-wrap:nowrap!important;align-items:center}.av-cam .row button{display:inline-flex!important;align-items:center;justify-content:center;width:26px!important;height:26px!important;min-width:0!important;padding:0!important;flex:none;line-height:1}.av-cam .mk,.av-cam .o3{width:100%;margin-top:5px;height:28px!important;min-height:0!important;padding:0 6px!important;font-size:11.5px!important;border:0;background:#efedf7;color:#3b3560;border-radius:9px;cursor:pointer}.av-cam .mk{background:#5b3df5;color:#fff}.av-cam .fr{height:28px!important;min-height:0!important;padding:0 9px!important}' +
      '.av-cam .lab{flex:1;white-space:nowrap;font-size:11.5px;min-width:0}.av-cam .st{margin-top:4px;font-weight:500;opacity:.75;font-size:11px}' +
      '#aisFloat3d{display:none!important}';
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
    cam.innerHTML = '<svg viewBox="0 0 84 84" width="84" height="84"><circle cx="42" cy="42" r="30" fill="none" stroke="#cfc9ee" stroke-width="2"/><circle cx="42" cy="42" r="4" fill="#cfc9ee"/>' + dotsHtml +
      '<line class="nd" x1="42" y1="42" x2="42" y2="72" stroke="#5b3df5" stroke-width="2.5" stroke-linecap="round"/></svg>' +
      '<div class="row"><button type="button" class="pv" aria-label="prev">&#9664;</button><span class="lab"></span><button type="button" class="nx" aria-label="next">&#9654;</button></div>' +
      '<button type="button" class="fr">' + T('정면으로', 'Back to front') + '</button><button type="button" class="mk" style="display:none">' + T('각도 컷 지금 만들기', 'Make the views now') + '</button><button type="button" class="o3">' + T('3D 스튜디오에서 열기', 'Open in 3D studio') + '</button><div class="st"></div>';
    var lab = cam.querySelector('.lab'), st = cam.querySelector('.st'), nd = cam.querySelector('.nd');
    var ang = 0, drag = null, tween = 0, readyDeg = {}, view = '2d';
    function cuts() { try { return window.__ang.cuts().filter(function (c) { return c.d >= 0 && c.u; }).sort(function (x, y) { return x.d - y.d; }); } catch (e) { return []; } }
    function last() { try { return window.__tryonLast.get(); } catch (e) { return null; } }
    function resultTab() { var b = [].filter.call(document.querySelectorAll('button'), function (x) { return /^(결과|Result)$/i.test((x.textContent || '').trim()); })[0]; return !b || b.getAttribute('aria-pressed') !== 'false'; }
    function zoomed() { var m = /matrix\(([-\d.]+)/.exec(getComputedStyle(tin).transform || ''); return !!m && Math.abs(+m[1] - 1) > 0.02; }
    function ss(x) { x = Math.max(0, Math.min(1, (x - .25) / .5)); return x * x * (3 - 2 * x); }
    function sw(x) { x = Math.max(0, Math.min(1, (x - .42) / .16)); return x * x * (3 - 2 * x); }
    function active() { return view === '3d' && !!last() && resultTab() && cuts().length >= 2; }
    function place(i) { i.style.left = pm.offsetLeft + 'px'; i.style.top = pm.offsetTop + 'px'; i.style.width = pm.offsetWidth + 'px'; i.style.height = pm.offsetHeight + 'px'; }
    function render() {
      var K = cuts(), a = ((ang % 360) + 360) % 360;
      if (view !== '3d' || K.length < 2 || !last() || !resultTab() || a < .4 || a > 359.6) { A.style.display = Bm.style.display = 'none'; A.style.opacity = Bm.style.opacity = 0; }
      else {
        var i = 0; for (var j = 0; j < K.length; j++) if (K[j].d <= a) i = j;
        var c = K[i], n = K[(i + 1) % K.length], sp = ((n.d - c.d) + 360) % 360 || 360, t = (sp > 60 ? sw : ss)((((a - c.d) + 360) % 360) / sp);
        place(A); place(Bm); if (A.getAttribute('src') !== c.u) A.src = c.u; if (Bm.getAttribute('src') !== n.u) Bm.src = n.u;
        A.style.display = Bm.style.display = 'block'; A.style.opacity = 1; Bm.style.opacity = t;
      }
      var shown = a < .5 || a > 359.5 ? 0 : Math.round(a / 45) * 45 % 360, near = Math.round(a);
      lab.textContent = near + '° ' + (NAMES[Math.round(a / 45) * 45 % 360] || '');
      var r = a * Math.PI / 180; nd.setAttribute('x2', (C + R * Math.sin(r)).toFixed(1)); nd.setAttribute('y2', (C + R * Math.cos(r)).toFixed(1));
      [].forEach.call(cam.querySelectorAll('.dot'), function (d) { var on = !!readyDeg[+d.getAttribute('data-d')]; d.setAttribute('fill', on ? '#5b3df5' : '#fff'); d.setAttribute('stroke', '#5b3df5'); d.setAttribute('stroke-width', on ? 0 : 1.5); d.style.opacity = on ? 1 : .55; });
    }
    function go(to) {
      var from = ((ang % 360) + 360) % 360, d = ((to - from + 540) % 360) - 180, t0 = performance.now(), dur = 260; cancelAnimationFrame(tween);
      (function step(t) { var k = Math.min(1, (t - t0) / dur); k = k * k * (3 - 2 * k); ang = from + d * k; render(); if (k < 1) tween = requestAnimationFrame(step); else ang = ((to % 360) + 360) % 360; })(t0);
    }
    function step(dir) { var K = cuts(), a = ((ang % 360) + 360) % 360, ds = K.map(function (c) { return c.d; }); if (!ds.length) return; var best = null;
      for (var i = 0; i < ds.length; i++) { var diff = ((ds[i] - a) * dir + 720) % 360; if (diff > 1 && (best === null || diff < best.diff)) best = { diff: diff, d: ds[i] }; } if (best) go(best.d); }
    tin.addEventListener('pointerdown', function (e) {
      var t = e.target; if (e.button || (t !== pm && !(t.classList && t.classList.contains('av-i')))) return;
      if (!active() || zoomed()) return;
      drag = { x: e.clientX, a: ang }; cancelAnimationFrame(tween); try { tin.setPointerCapture(e.pointerId); } catch (_) { } e.stopPropagation(); e.preventDefault();
    }, true);
    tin.addEventListener('pointermove', function (e) { if (!drag) return; ang = drag.a + (e.clientX - drag.x) * 0.45; render(); e.stopPropagation(); }, true);
    function end(e) { if (drag) { drag = null; try { tin.releasePointerCapture(e.pointerId); } catch (_) { } } }
    tin.addEventListener('pointerup', end, true); tin.addEventListener('pointercancel', end, true);
    tin.addEventListener('dblclick', function (e) { if (active()) { go(0); e.stopPropagation(); } }, true);
    cam.addEventListener('click', function (e) {
      var d = e.target.closest && e.target.closest('.dot'); if (d) return go(+d.getAttribute('data-d'));
      if (e.target.closest('.pv')) return step(-1); if (e.target.closest('.nx')) return step(1); if (e.target.closest('.fr')) return go(0);
    });
    mode.addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return; view = b.getAttribute('data-m') === '3d' ? '3d' : '2d'; ang = 0; cancelAnimationFrame(tween);
      [].forEach.call(mode.querySelectorAll('button'), function (x) { x.classList.toggle('on', x === b); }); refresh();
    });
    cam.querySelector('.o3').addEventListener('click', function () { var f = document.getElementById('aisFloat3d'); if (f) f.click(); else location.href = 'studio-3d.html'; });
    cam.querySelector('.mk').addEventListener('click', function () { try { window.__ang.auto(); } catch (e) { } });
    function refresh() {
      var K = cuts(), has = !!last() && resultTab(); readyDeg = {}; K.forEach(function (c) { readyDeg[c.d] = 1; });
      mode.style.display = has ? 'block' : 'none'; cam.style.display = has && view === '3d' ? 'block' : 'none';
      var n = 0; try { n = window.__ang.count(); } catch (e) { } var tot = (window.__angMode && window.__angMode() === '4') ? 4 : 8, off = window.__angMode && window.__angMode() === 'off';
      st.textContent = K.length >= 2 ? (n < tot && !off ? T('각도 컷 만드는 중 ', 'Making views ') + n + '/' + tot : T('끌어서 돌려 보세요', 'Drag to turn')) : (off ? T('각도 자동 생성이 꺼져 있어요', 'Automatic angle views are off') : (n ? T('각도 컷 만드는 중 ', 'Making views ') + n + '/' + tot : T('각도 컷은 시착 직후 만들어져요', 'Views are made right after a result')));
      cam.querySelector('.mk').style.display = (K.length < 2 && !n) ? 'block' : 'none';
      pm.classList.toggle('av-grab', active());
      if (!has) ang = 0; render();
    }
    window.addEventListener('ais-lib-changed', refresh); setInterval(refresh, 500); refresh();
    // a saved result chosen from the library (Ours / All -> Model) is the current result too: regenerate, video, angles, export and Photo all work on it
    var lpm = document.getElementById('lpmount'), seenModel = null;
    setInterval(function () {
      var lp = lpm && lpm._lp; if (!lp || !window.AISLIB) return;
      var id = (lp.sel.model || [])[0] || ''; if (seenModel === null) { seenModel = id; return; } if (id === seenModel) return; seenModel = id;
      if (window.__keepRes) return;   // a restore after a menu trip brings back its own result
      var it = id && AISLIB.get(id); if (it && it.kind === 'render') { var src = it.full || it.src; if (src && window.__tryonShowResult) window.__tryonShowResult(src); }
    }, 400);
    window.__angView = { go: go, angle: function () { return ((ang % 360) + 360) % 360; } };
  }
  boot();
})();
