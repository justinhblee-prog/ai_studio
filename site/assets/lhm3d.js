/* Realistic-face 3D (LHM++) — NON-COMMERCIAL local demo only.
   LHMPP weights CC BY-NC 4.0, EG3D research-only, SMPL-X non-commercial -> must never ship in a commercial service.
   The button only appears when the page is served by tools/run_demo.py (it answers /__lhm/status/*). */
(function () {
  var EN = document.documentElement.lang === 'en';
  var T = EN ? {
    btn: 'Realistic face 3D', badge: 'non-commercial',
    title: 'Realistic face 3D (LHM++)', tag: 'Non-commercial demo only',
    pick: 'Choose a full-body photo', rights: 'I have the right to use this photo',
    hint: 'One front-facing full-body photo. The first run switches the GPU engine and can take a few minutes; later runs take about 30 seconds.',
    need: 'Please check the box above first.',
    swap: 'Switching the GPU to the 3D engine…', load: 'Loading the LHM++ model… (first run takes minutes)', run: 'Building the 3D model… (about 30 s)',
    sec: ' s', done: 'Done', err: 'Failed: ', retry: 'Try again', again: 'Make another', dl: 'Download PLY', close: 'Close', busy: 'Another job is already running. Try again in a minute.',
    note: 'This feature uses research / non-commercial licensed models (LHM++ weights CC BY-NC 4.0, EG3D research-only, SMPL-X non-commercial). It is a demo and cannot be used in a commercial service. The result is AI-generated.'
  } : {
    btn: '실사 얼굴 3D', badge: '비상업',
    title: '실사 얼굴 3D (LHM++)', tag: '비상업 · 시연 전용',
    pick: '전신 사진 선택', rights: '이 사진을 사용할 권리가 있습니다',
    hint: '정면 전신 사진 1장. 첫 실행은 GPU 엔진 전환 때문에 몇 분 걸릴 수 있고, 이후에는 약 30초입니다.',
    need: '먼저 위 체크박스를 선택해 주세요.',
    swap: 'GPU를 3D 엔진으로 전환하는 중…', load: 'LHM++ 모델을 불러오는 중… (첫 실행은 몇 분)', run: '3D 모델을 만드는 중… (약 30초)',
    sec: '초', done: '완료', err: '실패: ', retry: '다시 시도', again: '다른 사진으로', dl: 'PLY 내려받기', close: '닫기', busy: '다른 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.',
    note: '이 기능은 연구·비상업 라이선스 모델(LHM++ 가중치 CC BY-NC 4.0, EG3D 연구용, SMPL-X 비상업)을 쓰는 시연용이며 상용 서비스에는 사용할 수 없습니다. 결과는 AI로 생성된 3D입니다.'
  };
  var ov, body, jobId = null, timer = null;

  function css() {
    if (document.getElementById('lhm-css')) return;
    var s = document.createElement('style');
    s.id = 'lhm-css';
    s.textContent = '.lhm-btn{display:inline-flex;align-items:center;gap:6px}.lhm-btn i{font-style:normal;font-size:10px;padding:1px 6px;border-radius:999px;background:#fde68a;color:#7a4b00}' +
      '#lhmOv{position:fixed;inset:4vh 5vw;z-index:9999;display:flex;flex-direction:column;background:var(--chip,#fff);color:var(--ink,#222);border:1px solid var(--line,#d8d4ee);border-radius:18px;box-shadow:0 20px 60px rgba(0,0,0,.35);overflow:hidden}' +
      '#lhmOv .lh{display:flex;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid var(--line,#e5e2f5)}#lhmOv .lh b{font-size:16px}' +
      '#lhmOv .tag{font-size:11px;padding:2px 8px;border-radius:999px;background:#fde68a;color:#7a4b00;font-weight:600}#lhmOv .x{margin-left:auto;border:0;background:transparent;font-size:20px;cursor:pointer;color:inherit}' +
      '#lhmOv .lb{flex:1;min-height:0;position:relative;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:12px;padding:16px;text-align:center}' +
      '#lhmOv .lb iframe{position:absolute;inset:0;width:100%;height:100%;border:0;background:#fff}' +
      '#lhmOv .lf{padding:8px 16px;font-size:11px;opacity:.7;border-top:1px solid var(--line,#e5e2f5);line-height:1.45}' +
      '#lhmOv .pb{padding:10px 18px;border-radius:999px;border:0;background:#4f3fd9;color:#fff;font-weight:600;cursor:pointer;font-size:14px}#lhmOv .pb[disabled]{opacity:.45;cursor:not-allowed}' +
      '#lhmOv .sb{padding:7px 14px;border-radius:999px;border:1px solid var(--line,#d8d4ee);background:var(--chip,#fff);color:inherit;cursor:pointer;font-size:13px;text-decoration:none}' +
      '#lhmOv .bar{position:absolute;left:12px;bottom:12px;z-index:3;display:flex;gap:8px}#lhmOv .sp{width:34px;height:34px;border:4px solid #d8d4ee;border-top-color:#4f3fd9;border-radius:50%;animation:lhs 1s linear infinite}@keyframes lhs{to{transform:rotate(360deg)}}';
    document.head.appendChild(s);
  }
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function close() { if (timer) { clearInterval(timer); timer = null; } if (ov) { ov.remove(); ov = null; } }

  function open() {
    css();
    close();
    ov = el('div'); ov.id = 'lhmOv'; ov.setAttribute('role', 'dialog');
    var h = el('div', 'lh'); h.appendChild(el('b', '', T.title)); h.appendChild(el('span', 'tag', T.tag));
    var x = el('button', 'x', '✕'); x.type = 'button'; x.setAttribute('aria-label', T.close); x.onclick = close; h.appendChild(x);
    body = el('div', 'lb');
    var f = el('div', 'lf', T.note);
    ov.appendChild(h); ov.appendChild(body); ov.appendChild(f); document.body.appendChild(ov);
    idle();
  }
  function idle(note) {
    body.innerHTML = '';
    var lab = el('label'); lab.style.cssText = 'display:flex;gap:8px;align-items:center;font-size:14px';
    var cb = el('input'); cb.type = 'checkbox'; lab.appendChild(cb); lab.appendChild(el('span', '', T.rights));
    var pick = el('button', 'pb', T.pick); pick.type = 'button';
    var msg = el('div', '', note || ''); msg.style.cssText = 'font-size:13px;color:#c0392b;min-height:18px';
    var hint = el('div', '', T.hint); hint.style.cssText = 'font-size:12px;opacity:.7;max-width:520px';
    var fi = el('input'); fi.type = 'file'; fi.accept = 'image/*'; fi.style.display = 'none';
    pick.onclick = function () { if (!cb.checked) { msg.textContent = T.need; return; } msg.textContent = ''; fi.click(); };
    fi.onchange = function () { if (fi.files && fi.files[0]) start(fi.files[0]); };
    body.appendChild(lab); body.appendChild(pick); body.appendChild(msg); body.appendChild(hint); body.appendChild(fi);
  }
  function progress(txt) {
    body.innerHTML = '';
    body.appendChild(el('div', 'sp')); var t = el('div', '', txt); t.id = 'lhmTxt'; t.style.fontSize = '15px'; body.appendChild(t);
  }
  function fail(m, busy) {
    body.innerHTML = '';
    var t = el('div', '', busy ? T.busy : T.err + m); t.style.cssText = 'color:#c0392b;font-size:14px;max-width:560px;word-break:break-word';
    var b = el('button', 'pb', T.retry); b.type = 'button'; b.onclick = function () { idle(); };
    body.appendChild(t); body.appendChild(b);
  }
  function show(id) {
    body.innerHTML = '';
    var fr = el('iframe'); fr.src = '/lhm-viewer.html?lang=' + (EN ? 'en' : 'ko') + '&ply=' + encodeURIComponent('/__lhm/ply/' + id);
    fr.title = T.title; body.appendChild(fr);
    var bar = el('div', 'bar');
    var dl = el('a', 'sb', T.dl); dl.href = '/__lhm/ply/' + id; dl.download = 'model.ply';
    var again = el('button', 'sb', T.again); again.type = 'button'; again.onclick = function () { idle(); };
    bar.appendChild(dl); bar.appendChild(again); body.appendChild(bar);
  }
  function start(file) {
    progress(T.swap);
    fetch('/__lhm/new', { method: 'POST', headers: { 'X-Ais-Demo': '1' }, body: file }).then(function (r) {
      return r.json().then(function (j) { return { s: r.status, j: j }; });
    }).then(function (o) {
      if (o.s === 409) return fail('', true);
      if (o.s !== 200 || !o.j.id) return fail((o.j && o.j.error) || String(o.s));
      jobId = o.j.id; poll();
    }).catch(function (e) { fail(String(e)); });
  }
  function poll() {
    if (timer) clearInterval(timer);
    var id = jobId;
    timer = setInterval(function () {
      fetch('/__lhm/status/' + id).then(function (r) { return r.json(); }).then(function (j) {
        if (!ov || id !== jobId) { clearInterval(timer); timer = null; return; }
        var t = document.getElementById('lhmTxt');
        if (j.state === 'done') { clearInterval(timer); timer = null; return show(id); }
        if (j.state === 'error') { clearInterval(timer); timer = null; return fail(j.msg || 'error'); }
        var base = j.state === 'running' ? T.run : (j.state === 'loading' ? T.load : T.swap);
        if (t) t.textContent = base + ' ' + (j.elapsed || 0) + T.sec;
      }).catch(function () { });
    }, 2000);
  }

  function mount(n) {
    if (document.getElementById('lhmBtn')) return;
    var cand = [].filter.call(document.querySelectorAll('button'), function (b) {
      return b.id !== 'gen' && /사진으로 3D 만들기|Make 3D from a photo|Photo to 3D/.test(b.textContent) && b.offsetParent !== null && b.getBoundingClientRect().top < 260;
    })[0];
    if (!cand) { if (n < 40) setTimeout(function () { mount(n + 1); }, 250); return; }
    css();
    var b = el('button', (cand.className || '') + ' lhm-btn'); b.id = 'lhmBtn'; b.type = 'button';
    b.appendChild(document.createTextNode(T.btn)); b.appendChild(el('i', '', T.badge));
    b.onclick = open;
    cand.parentNode.insertBefore(b, cand);
  }
  function probe() {
    fetch('/__lhm/status/000000000000', { cache: 'no-store' }).then(function (r) {
      var ct = r.headers.get('content-type') || '';
      if (r.status !== 404 || ct.indexOf('json') < 0) return null;
      return r.json();
    }).then(function (j) { if (j && j.error === 'no such job') mount(0); }).catch(function () { });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', probe); else probe();
})();
