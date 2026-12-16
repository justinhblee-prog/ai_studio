/* AIS 엔진 서버 연결 — 정적 사이트(Cloudflare Pages·GitHub Pages 등)에서 쓸 엔진 서버 주소를 넣고 저장·시험하는 작은 패널.
   원칙: 이 파일은 주소·토큰을 갖지 않는다. 값은 쓰는 사람의 브라우저(localStorage 'ais_engine_conn')에만 남고, 서버 주소를 정하는 것은
   그 화면을 쓰는 사람이다. 저장한 값은 window.AIS_LIVE_CONFIG 로 올려, 화면이 이미 쓰고 있는 라이브 연결(AIS_API·AIS_LIVE)이 그대로 쓴다.

   - 이 스크립트는 페이지의 다른 스크립트보다 먼저 실행되어야 한다(<head> 안). 그래야 화면이 AIS_LIVE_CONFIG 를 읽는 시점에 값이 있다.
   - 패널을 붙이려면 페이지에 <div data-ais-engine-conn></div> 를 둔다(없으면 저장된 설정만 올리고 조용히 끝난다).
   - 연결 시험은 GET /health 로 서버가 닿는지, 토큰이 있으면 GET /v1/auth/me 로 토큰이 통하는지까지 본다. 브라우저에서 다른 주소로
     fetch 하므로 서버의 APP_CORS_ORIGINS 에 이 사이트 주소가 있어야 한다(없으면 "닿지 않음"으로 보인다 — docs/EXTERNAL_DEPLOYMENT_GUIDE.md). */
(function () {
  var KEY = 'ais_engine_conn';
  var EN = (document.documentElement.lang || '').indexOf('en') === 0;
  function L(a, b) { return EN ? b : a; }

  function load() {
    try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { return null; }
  }
  function apply(c) {
    if (!c || !c.base) return false;
    window.AIS_LIVE_CONFIG = { base: c.base, workspaceId: c.workspaceId, token: c.token };
    if (window.AIS_LIVE && window.AIS_LIVE.configure) { try { window.AIS_LIVE.configure(window.AIS_LIVE_CONFIG); } catch (e) {} }
    return true;
  }

  // 1) 저장된 설정을 화면 스크립트보다 먼저 올린다(로컬 시연 서버가 이미 넣어 둔 값이 있으면 그쪽을 존중한다).
  if (!window.AIS_LIVE_CONFIG) apply(load());

  function build() {
    var mount = document.querySelector('[data-ais-engine-conn]');
    if (!mount || mount.getAttribute('data-ready')) return;
    mount.setAttribute('data-ready', '1');
    var d = document.createElement('details');
    d.style.cssText = 'margin:10px 0;font-size:13px';
    var s = document.createElement('summary');
    s.textContent = L('엔진 서버 연결 (외부 서버 주소 넣기)', 'Engine server (connect a server address)');
    s.style.cursor = 'pointer';
    d.appendChild(s);
    var p = document.createElement('p');
    p.style.cssText = 'margin:6px 0;opacity:.75';
    p.textContent = L('이 사이트는 정적 웹입니다. 시착·3D를 실제로 만들려면 엔진 서버(예: Render에 올린 API, 또는 내 PC를 터널로 연 주소)의 https 주소를 넣으세요. 값은 이 브라우저에만 저장됩니다.',
                       'This site is only the web pages. Real try-on and 3D need the engine server (an API on Render, or a tunnel to the PC): put its https address here. The value stays in this browser.');
    d.appendChild(p);
    var row = document.createElement('div');
    row.className = 'row'; row.style.cssText = 'gap:6px;flex-wrap:wrap';
    function input(ph, type) {
      var i = document.createElement('input');
      i.type = type || 'text'; i.placeholder = ph; i.autocomplete = 'off';
      i.style.cssText = 'flex:2;min-width:180px';
      if (type === 'password') i.style.flex = '1';
      return i;
    }
    var base = input('https://ai-studio-api.onrender.com');
    var ws = input(L('작업공간 ID (예: ws-demo)', 'workspace id (e.g. ws-demo)'));
    var tok = input(L('토큰 (선택)', 'token (optional)'), 'password');
    row.appendChild(base); row.appendChild(ws); row.appendChild(tok);
    d.appendChild(row);
    var row2 = document.createElement('div');
    row2.className = 'row'; row2.style.cssText = 'gap:6px;margin-top:6px';
    function button(label) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'btn btn-ghost sm'; b.textContent = label;
      return b;
    }
    var save = button(L('저장', 'Save')), test = button(L('연결 시험', 'Test connection')), clear = button(L('지움', 'Clear'));
    var st = document.createElement('span');
    st.setAttribute('role', 'status');
    row2.appendChild(save); row2.appendChild(test); row2.appendChild(clear); row2.appendChild(st);
    d.appendChild(row2);
    mount.appendChild(d);

    var saved = load();
    if (saved) { base.value = saved.base || ''; ws.value = saved.workspaceId || ''; tok.value = saved.token || ''; }

    function say(t) { st.textContent = t; }
    function value() {
      var v = { base: base.value.trim().replace(/\/+$/, ''), workspaceId: ws.value.trim(), token: tok.value.trim() };
      if (!/^https?:\/\//.test(v.base)) { say(L('주소는 http:// 또는 https:// 로 시작해야 합니다.', 'The address must start with http:// or https://')); return null; }
      if (!v.workspaceId) { say(L('작업공간 ID도 넣어 주세요.', 'The workspace id is needed too.')); return null; }
      return v;
    }
    save.onclick = function () {
      var v = value(); if (!v) return;
      try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) { say(L('이 브라우저에 저장할 수 없습니다.', 'This browser would not store it.')); return; }
      apply(v);
      say(L('저장했습니다. 새로고침하면 모든 작업실에 적용됩니다.', 'Saved. Reload the page to use it in every workroom.'));
    };
    clear.onclick = function () {
      try { localStorage.removeItem(KEY); } catch (e) {}
      window.AIS_LIVE_CONFIG = null;
      if (window.AIS_LIVE && window.AIS_LIVE.configure) { try { window.AIS_LIVE.configure(null); } catch (e) {} }
      base.value = ws.value = tok.value = '';
      say(L('지웠습니다.', 'Cleared.'));
    };
    test.onclick = function () {
      var v = value(); if (!v) return;
      var ctl = window.AbortController ? new AbortController() : null;
      var timer = setTimeout(function () { if (ctl) ctl.abort(); }, 8000);
      say(L('확인 중…', 'Checking…'));
      fetch(v.base + '/health', ctl ? { signal: ctl.signal } : {}).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      }).then(function (j) {
        var ver = j && j.version ? ' (v' + j.version + ')' : '';
        if (!v.token) { say(L('서버에 닿았습니다' + ver + '. 토큰을 넣으면 작업실 연결까지 확인합니다.', 'Server reachable' + ver + '. Add a token to check the workroom too.')); return; }
        return fetch(v.base + '/v1/auth/me', { headers: { Authorization: 'Bearer ' + v.token }, signal: ctl ? ctl.signal : undefined }).then(function (r2) {
          if (r2.status === 401 || r2.status === 403) { say(L('서버에 닿았지만 토큰이 거절되었습니다.', 'Reached the server, but it refused the token.')); return; }
          if (!r2.ok) { say(L('서버에 닿았습니다' + ver + ', 작업실 확인은 HTTP ' + r2.status + ' 입니다.', 'Server reachable' + ver + ', the workroom check answered HTTP ' + r2.status + '.')); return; }
          save.onclick();                                      // 통하는 설정은 바로 저장해 둔다
          say(L('연결되었습니다' + ver + '. 이제 만들기 버튼이 서버로 갑니다.', 'Connected' + ver + '. The make button now goes to the server.'));
        });
      }).catch(function () {
        say(L('서버에 닿지 못했습니다. 주소가 맞는지, 서버가 켜져 있는지, 서버의 APP_CORS_ORIGINS 에 이 사이트 주소가 들어 있는지 확인하세요.',
              'Could not reach the server. Check the address, that the server is running, and that this site\'s address is in the server\'s APP_CORS_ORIGINS.'));
      }).then(function () { clearTimeout(timer); });
    };
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build); else build();
})();
