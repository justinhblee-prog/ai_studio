/* Angle views behind a finished try-on / character result: a setting (off / 4 views / 8 views) and the automatic generation.
   The viewer itself lives in the module of the page (tryon-studio.html: #ang5js, character studio: assets/ang8-*.js), which exposes window.__ang. */
(function () {
  var EN = document.documentElement.lang === 'en', K = 'ais_ang_mode';
  function T(ko, en) { return EN ? en : ko; }
  function mode() { try { var v = localStorage.getItem(K); return (v === 'off' || v === '4' || v === '8') ? v : '8'; } catch (e) { return '8'; } }
  window.__angMode = mode;
  var css = document.createElement('style');
  css.textContent = '.ang-mode{width:100%;box-sizing:border-box;margin-top:-1px;font:600 12px system-ui,sans-serif;padding:5px 6px;border-radius:9px;border:1px solid rgba(0,0,0,.15);background:#fff;color:#1a1735;cursor:pointer}' +
    '.ang-float+.ang-mode{position:absolute;right:18px;top:116px;z-index:7;width:auto;box-shadow:0 2px 8px rgba(0,0,0,.15)}' +
    '.ang-btn[data-p]::after{content:" (" attr(data-p) ")";font-weight:600;opacity:.85}';
  document.head.appendChild(css);
  function lbl() {
    var b = document.querySelector('.ang-btn'); if (!b) return; var m = mode();
    var n = b.lastChild; if (n && n.nodeType === 3) n.textContent = m === '4' ? T('각도 4컷', '4 angles') : (m === 'off' ? T('각도 보기', 'Angles') : T('각도 8컷', '8 angles'));
  }
  function mount() {
    var b = document.querySelector('.ang-btn');
    if (!b) return setTimeout(mount, 500);
    if (document.getElementById('angMode')) return;
    var s = document.createElement('select'); s.id = 'angMode'; s.className = 'ang-mode';
    s.title = T('시착이 끝나면 여러 각도의 사진을 자동으로 만들어 돌려볼 수 있게 합니다', 'Make the angle pictures automatically after a result so you can rotate it');
    [['8', T('각도 자동: 8컷', 'Angles: 8 views')], ['4', T('각도 자동: 4컷', 'Angles: 4 views')], ['off', T('각도 자동: 끄기', 'Angles: off')]].forEach(function (o) {
      var op = document.createElement('option'); op.value = o[0]; op.textContent = o[1]; s.appendChild(op);
    });
    s.value = mode();
    s.onchange = function () { try { localStorage.setItem(K, s.value); } catch (e) { } lbl(); if (s.value === 'off' && window.__ang) window.__ang.cancel(); };
    var dopt = document.querySelector('.dopt');   // try-on: the setting lives in 'Create settings' next to the other options
    if (dopt) {
      var lab = document.createElement('label'); lab.className = 'fld'; lab.innerHTML = '<span>' + T('각도 자동 생성', 'Automatic angle views') + '</span>'; lab.appendChild(s);
      var fine = dopt.querySelector(':scope > .fine'); dopt.insertBefore(lab, fine || null);
      [].forEach.call(s.options, function (o) { o.textContent = o.value === 'off' ? T('끄기', 'Off') : (o.value === '4' ? T('4컷', '4 views') : T('8컷', '8 views')); });   // the row already says what it is
    } else b.parentNode.insertBefore(s, b.nextSibling);   // character studio: under the floating button
    lbl();
  }
  // a finished result: forget the previous set, then build the new one behind the scenes (unless it is switched off)
  var busyFrom = 0;
  window.addEventListener('ais-tryon-done', function (e) {
    var src = e.detail && e.detail.src;
    try { sessionStorage.removeItem('ais_ang8'); } catch (_) { }
    if (window.__ang) window.__ang.cancel();
    if (!src || mode() === 'off') return;
    setTimeout(function () { if (window.__ang && mode() !== 'off') window.__ang.auto(src); }, 1500);
    busyFrom = Date.now();
  });
  // true while the angle views of the newest result are still being made (the 3D hand-off waits for them)
  window.__angBusy = function () { if (!busyFrom || mode() === 'off') return false; var tot = mode() === '4' ? 4 : 8, n = window.__ang ? window.__ang.count() : 0; if (n >= tot || Date.now() - busyFrom > 900000) { busyFrom = 0; return false; } return true; };
  // the user's own try-on has priority over the angle views: stop queueing angle work when a new one is started
  document.addEventListener('click', function (e) {
    var t = e.target;
    if (t && t.closest && t.closest('#go,.sd-shut') && window.__ang) window.__ang.cancel();
  }, true);
  window.__angUpd = function (n) {
    var b = document.querySelector('.ang-btn'); if (!b) return;
    var tot = mode() === '4' ? 4 : 8;
    if (n >= 2 && n < tot) b.setAttribute('data-p', n + '/' + tot); else b.removeAttribute('data-p');
  };
  // coming back from another menu: the finished set is still in this tab
  window.addEventListener('ais-result-restored', function () {
    try {
      var o = JSON.parse(sessionStorage.getItem('ais_ang8') || 'null');
      if (o && o.cuts && o.cuts.length >= 4 && window.__ang) { var im = document.getElementById('resimg'); window.__ang.load(o.cuts, im && im.getAttribute('src')); window.__angUpd(o.cuts.length); }
    } catch (_) { }
  });
  mount();
})();
