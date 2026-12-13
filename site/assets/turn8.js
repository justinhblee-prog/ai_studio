/* Realistic 8-side view: the eight angle photos made in Virtual Try-on ("각도 8컷") shown as a turntable inside the 3D studio.
   The photos are AI-drawn views of the same person, not a real 3D model. The set is handed over through sessionStorage (ais_ang8). */
(function () {
  var EN = document.documentElement.lang === 'en';
  var T = EN ? {
    btn: 'Realistic 8-side view', title: 'Realistic 8-side view (from your try-on photos)',
    none: 'There is no 8-angle set yet. In Virtual Try-on, make a result and press "8 angles" first.', go: 'Go to Virtual Try-on', close: 'Close',
    hint: 'Drag left/right to rotate · wheel to zoom · double-click to reset', note: 'These are eight AI-drawn views of the same person blended while you rotate. It is not a real 3D model, so details can differ slightly between views.', play: 'Play / pause'
  } : {
    btn: '실사 8측면 보기', title: '실사 8측면 보기 (시착 사진 기반)',
    none: '만들어 둔 8측면이 아직 없습니다. 가상 착용에서 결과를 만든 뒤 "각도 8컷"을 먼저 눌러 주세요.', go: '가상 착용으로 가기', close: '닫기',
    hint: '좌우로 드래그해서 회전 · 휠로 확대 · 더블클릭으로 원래 크기', note: '같은 사람을 AI가 8방향에서 새로 그린 사진을 돌리면서 이어 붙인 것입니다. 진짜 3D 모델이 아니라서 방향마다 세부가 조금 다를 수 있습니다.', play: '재생 / 일시정지'
  };
  var ov = null, raf = 0;
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function load() { try { var o = JSON.parse(sessionStorage.getItem('ais_ang8') || 'null'); return o && o.cuts && o.cuts.length >= 4 ? o.cuts : null; } catch (e) { return null; } }
  function css() {
    if (document.getElementById('t8-css')) return;
    var s = document.createElement('style'); s.id = 't8-css';
    s.textContent = '#t8Ov{position:fixed;inset:4vh 5vw;z-index:9999;display:flex;flex-direction:column;background:var(--chip,#fff);color:var(--ink,#222);border:1px solid var(--line,#d8d4ee);border-radius:18px;box-shadow:0 20px 60px rgba(0,0,0,.35);overflow:hidden}' +
      '#t8Ov .h{display:flex;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid var(--line,#e5e2f5)}#t8Ov .h b{font-size:16px}#t8Ov .x{margin-left:auto;border:0;background:transparent;font-size:20px;cursor:pointer;color:inherit}' +
      '#t8Ov .b{flex:1;min-height:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;padding:12px;text-align:center}' +
      '#t8Ov .st{position:relative;height:min(100%,calc(86vw*4/3));max-height:100%;aspect-ratio:3/4;background:#f3f1fb;border-radius:14px;overflow:hidden;cursor:grab;touch-action:none;user-select:none}#t8Ov .st:active{cursor:grabbing}' +
      '#t8Ov .st img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;transform:scale(var(--z,1));transform-origin:var(--ox,50%) var(--oy,50%);pointer-events:none;-webkit-user-drag:none}' +
      '#t8Ov .c{display:flex;align-items:center;gap:10px;width:min(460px,90%)}#t8Ov .c input{flex:1}#t8Ov .c button{border:0;background:#eee;border-radius:999px;width:34px;height:34px;cursor:pointer}#t8Ov .c span{font:600 12.5px system-ui;min-width:150px;text-align:right}' +
      '#t8Ov .f{padding:8px 16px;font-size:11px;opacity:.7;border-top:1px solid var(--line,#e5e2f5);line-height:1.45}#t8Ov .pb{padding:10px 18px;border-radius:999px;border:0;background:#4f3fd9;color:#fff;font-weight:600;cursor:pointer;font-size:14px;text-decoration:none}';
    document.head.appendChild(s);
  }
  function close() { if (raf) cancelAnimationFrame(raf); raf = 0; document.removeEventListener('keydown', onKey, true); if (ov) { ov.remove(); ov = null; } }
  function onKey(e) { if (!ov) return; if (e.key === 'Escape') { e.stopPropagation(); close(); } }
  function open() {
    css(); close();
    ov = el('div'); ov.id = 't8Ov'; ov.setAttribute('role', 'dialog');
    var h = el('div', 'h'); h.appendChild(el('b', '', T.title)); var x = el('button', 'x', '✕'); x.type = 'button'; x.setAttribute('aria-label', T.close); x.onclick = close; h.appendChild(x);
    var body = el('div', 'b'); var f = el('div', 'f', T.note);
    ov.appendChild(h); ov.appendChild(body); ov.appendChild(f); document.body.appendChild(ov); document.addEventListener('keydown', onKey, true);
    var cuts = load();
    if (!cuts) { body.appendChild(el('div', '', T.none)); var a = el('a', 'pb', T.go); a.href = 'tryon-studio.html'; body.appendChild(a); return; }
    cuts.sort(function (p, q) { return p.d - q.d; });
    var st = el('div', 'st'), ia = el('img'), ib = el('img'); ia.alt = ''; ib.alt = ''; st.appendChild(ia); st.appendChild(ib);
    var hint = el('div', '', T.hint); hint.style.cssText = 'font-size:12px;opacity:.7';
    var c = el('div', 'c'), pl = el('button', '', '❚❚'); pl.type = 'button'; pl.title = T.play; var rg = el('input'); rg.type = 'range'; rg.min = 0; rg.max = 359; rg.value = 0; var lab = el('span');
    c.appendChild(pl); c.appendChild(rg); c.appendChild(lab); body.appendChild(st); body.appendChild(hint); body.appendChild(c);
    var ang = 0, vel = 0, play = true, zm = 1, drag = null, last = 0;
    function ss(v) { v = Math.max(0, Math.min(1, (v - .25) / .5)); return v * v * (3 - 2 * v); }
    function sw(v) { v = Math.max(0, Math.min(1, (v - .42) / .16)); return v * v * (3 - 2 * v); }
    function draw() {
      var a = ((ang % 360) + 360) % 360, i = 0, K = cuts;
      for (var j = 0; j < K.length; j++) if (K[j].d <= a) i = j;
      var cu = K[i], nx = K[(i + 1) % K.length], sp = ((nx.d - cu.d) + 360) % 360 || 360, t = (sp > 60 ? sw : ss)((((a - cu.d) + 360) % 360) / sp);
      if (ia.getAttribute('src') !== cu.u) ia.src = cu.u; if (ib.getAttribute('src') !== nx.u) ib.src = nx.u;
      ia.style.opacity = 1; ib.style.opacity = t; lab.textContent = Math.round(a) + '° · ' + (t < .5 ? cu.n : nx.n) + (zm > 1.001 ? ' · ' + Math.round(zm * 100) + '%' : '');
      rg.value = Math.round(a) % 360; st.style.setProperty('--z', zm);
    }
    function tick(ts) {
      if (!ov) return; var dt = Math.min(50, ts - (last || ts)); last = ts;
      if (!drag) { if (Math.abs(vel) > .005) { ang += vel * dt; vel *= Math.pow(.92, dt / 16); } else { vel = 0; if (play) ang += dt * .03; } }
      draw(); raf = requestAnimationFrame(tick);
    }
    st.addEventListener('pointerdown', function (e) { drag = { x: e.clientX, a: ang, lx: e.clientX, lt: e.timeStamp }; vel = 0; try { st.setPointerCapture(e.pointerId); } catch (_) { } });
    st.addEventListener('pointermove', function (e) { if (!drag) return; var w = st.clientWidth || 300; ang = drag.a + (e.clientX - drag.x) / w * 360; var dt = e.timeStamp - drag.lt; if (dt > 0) vel = (e.clientX - drag.lx) / w * 360 / dt; drag.lx = e.clientX; drag.lt = e.timeStamp; });
    function end() { if (drag && performance.now() - drag.lt > 120) vel = 0; drag = null; }
    st.addEventListener('pointerup', end); st.addEventListener('pointercancel', end);
    st.addEventListener('wheel', function (e) { e.preventDefault(); var r = st.getBoundingClientRect(); st.style.setProperty('--ox', ((e.clientX - r.left) / r.width * 100) + '%'); st.style.setProperty('--oy', ((e.clientY - r.top) / r.height * 100) + '%'); zm = Math.max(1, Math.min(6, zm * (e.deltaY < 0 ? 1.12 : 1 / 1.12))); }, { passive: false });
    st.addEventListener('dblclick', function () { zm = 1; });
    rg.addEventListener('input', function () { ang = +rg.value; vel = 0; });
    pl.onclick = function () { play = !play; pl.textContent = play ? '❚❚' : '▶'; };
    raf = requestAnimationFrame(tick);
  }
  function mount(n) {
    if (document.getElementById('t8Btn')) return;
    var cand = [].filter.call(document.querySelectorAll('button'), function (b) {
      return b.id !== 'gen' && /사진으로 3D 만들기|Make 3D from a photo|Photo to 3D/.test(b.textContent) && b.offsetParent !== null && b.getBoundingClientRect().top < 260;
    })[0];
    if (!cand) { if (n < 40) setTimeout(function () { mount(n + 1); }, 250); return; }
    css();
    var b = el('button', cand.className || ''); b.id = 't8Btn'; b.type = 'button'; b.textContent = T.btn; b.onclick = open;
    cand.parentNode.insertBefore(b, cand);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { mount(0); }); else mount(0);
  window.AISTURN8 = { open: open };
})();
