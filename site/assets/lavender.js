/* AI CREATOR STUDIO — 라벤더 스튜디오 셸 동작 (tryon-studio.html 전용)
   모델/의상 카드·스타일 그리드·조명/색감 프리셋·3면 참조·원본 보기(라이트박스)를
   기존 작업실 코드 위에 연결한다. 기존 id·API·저장 방식은 건드리지 않는다.
   공통 사이드바·상단바의 계정 표시는 lavender-shell.js가 맡는다. */
(function(){
  'use strict';
  var KO=(document.documentElement.lang||'ko')==='ko';
  var $=function(id){return document.getElementById(id)};
  var $$=function(sel,root){return [].slice.call((root||document).querySelectorAll(sel))};
  function t(ko,en){return KO?ko:en}

  function lvMsg(s){
    var m=$('msg'); if(m) m.textContent=s||'';
    var el=$('aisToast');
    if(el&&s){
      el.textContent=s; el.classList.remove('warn'); el.style.display='block';
      clearTimeout(el._lvT); el._lvT=setTimeout(function(){el.style.display='none';},5000);
    }
  }
  window.__lvMsg=lvMsg;

  // the legacy "shutter dock" hides #go when it mounts; the lavender job bar always shows it
  var goBtn=$('go');
  if(goBtn){
    goBtn.classList.remove('sd-hidden');
    try{ new MutationObserver(function(){ if(goBtn.classList.contains('sd-hidden')) goBtn.classList.remove('sd-hidden'); }).observe(goBtn,{attributes:true,attributeFilter:['class']}); }catch(e){}
  }

  /* ---------------- 라이브러리 서랍 (기존 .dctl·#lpmount를 그대로 담는다) ---------------- */
  var drawer=$('lvLib');
  function openDrawer(tab){
    if(!drawer) return;
    drawer.hidden=false;
    document.body.classList.add('lv-drawer-open');
    var title=$('lvLibTitle'); if(title) title.textContent = tab===1?t('의상 선택','Choose a garment'):t('모델 이미지 선택','Choose a model image');
    if(tab!=null) setTimeout(function(){
      var tabs=$$('#lpmount .lp-tab');
      if(tabs[tab]) tabs[tab].click();
    },40);
    var c=$('lvLibClose'); if(c) c.focus();
  }
  function closeDrawer(){ if(!drawer) return; drawer.hidden=true; document.body.classList.remove('lv-drawer-open'); }
  if($('lvPickModel')) $('lvPickModel').onclick=function(){openDrawer(0);};
  if($('lvPickGarment')) $('lvPickGarment').onclick=function(){openDrawer(1);};
  if($('lvMoreStyles')) $('lvMoreStyles').onclick=function(){openDrawer(1);};
  if($('lvLibClose')) $('lvLibClose').onclick=closeDrawer;
  if(drawer) drawer.addEventListener('click',function(e){ if(e.target===drawer) closeDrawer(); });
  document.addEventListener('keydown',function(e){ if(e.key==='Escape'&&drawer&&!drawer.hidden) closeDrawer(); });

  /* ---------------- 크기 표시 ---------------- */
  function fmtBytes(n){
    if(!n||n<0) return '—';
    if(n>=1048576) return (n/1048576).toFixed(1)+'MB';
    if(n>=1024) return Math.round(n/1024)+'KB';
    return n+'B';
  }
  function dataUrlBytes(src){
    if(!/^data:/.test(src||'')) return null;
    var i=src.indexOf(','); if(i<0) return null;
    var b=src.slice(i+1); var pad=/=+$/.exec(b); return Math.floor(b.length*3/4)-(pad?pad[0].length:0);
  }
  var sizeCache={};
  function updateSize(src,outId){
    var out=$(outId); if(!out) return;
    if(!src){ out.textContent='—'; return; }
    var db=dataUrlBytes(src);
    if(db!=null){ out.textContent=fmtBytes(db); return; }
    if(sizeCache[src]!=null){ out.textContent=sizeCache[src]; return; }
    out.textContent='—';
    try{
      fetch(src).then(function(r){return r.blob();}).then(function(b){ sizeCache[src]=fmtBytes(b.size); if(out._src===src) out.textContent=sizeCache[src]; }).catch(function(){});
    }catch(e){}
    out._src=src;
  }

  /* ---------------- 선택한 모델·의상 카드 / 스타일 그리드 / 3면·프리셋 이미지 미러링 ---------------- */
  var lastModelSrc='', lastGarmentSrc='';
  function syncThumbs(){
    var pm=$('pm'), pg=$('pg');
    var mok=!!(pm&&!pm.hidden&&pm.getAttribute('src'));
    var gok=!!(pg&&!pg.hidden&&pg.getAttribute('src'));
    var mt=$('lvModelThumb'), gt=$('lvGarmentThumb');
    if(mt&&mok&&mt.getAttribute('src')!==pm.src) mt.src=pm.src;
    if(gt&&gok&&gt.getAttribute('src')!==pg.src) gt.src=pg.src;
    var mc=$('lvModelCard'), gc=$('lvGarmentCard');
    if(mc) mc.classList.toggle('is-sample',!mok);
    if(gc) gc.classList.toggle('is-sample',!gok);
    var pv=$('lvPreview'); if(pv) pv.classList.toggle('has-image',mok);
    // 모델·의상이 모두 골라지기 전에는 AI 생성하기 버튼을 비활성(흐린 회색)처럼 보이게 한다.
    // 실제 disabled 속성은 쓰지 않는다: 눌렀을 때 무엇이 빠졌는지 안내 문구를 보여 주기 때문이다.
    var gob=$('go');
    if(gob){
      var ready=!!(mok&&gok);
      gob.classList.toggle('is-inactive', !ready);
      gob.setAttribute('aria-disabled', ready?'false':'true');
    }
    if(mok!==!!(lastModelSrc&&pm&&pm.getAttribute('src')===lastModelSrc)){ updateSize(mok?pm.src:'', 'lvModelMeta'); }
    if(gok!==!!(lastGarmentSrc&&pg&&pg.getAttribute('src')===lastGarmentSrc)){ updateSize(gok?pg.src:'', 'lvGarmentMeta'); }
    if(mok) lastModelSrc=pm.src; else lastModelSrc='';
    if(gok) lastGarmentSrc=pg.src; else lastGarmentSrc='';
    // 조명·색감 미리보기: 고른 모델 사진이 있으면 그 사진으로
    var pi=$('lvPresetImg');
    if(pi){
      var target=mok?pm.src:(pi.getAttribute('data-default')||'');
      if(target&&pi.getAttribute('src')!==target&&!pi._own) pi.src=target;
    }
    syncStyleTiles();
  }
  function observe(el,attr){ if(!el) return; try{ new MutationObserver(function(){syncThumbs();}).observe(el,{attributes:true,attributeFilter:[attr||'src']}); }catch(e){} }
  var pmEl=$('pm'), pgEl=$('pg');
  if(pmEl){ observe(pmEl,'src'); observe(pmEl,'hidden'); }
  if(pgEl){ observe(pgEl,'src'); observe(pgEl,'hidden'); }
  var resEl=$('resimg'); if(resEl){ observe(resEl,'src'); try{new MutationObserver(function(){updatePager();}).observe($('jobs'),{childList:true,subtree:true});}catch(e){} }
  try{ new MutationObserver(function(){updatePager();}).observe($('jobs'),{childList:true,subtree:true}); }catch(e){}
  syncThumbs();
  setInterval(syncThumbs,700);

  /* ---------------- 다양한 스타일로 변환 (실제 의상 선택과 연결) ---------------- */
  function lp(){ var m=$('lpmount'); return m&&m._lp; }
  function libAll(){ try{ return (window.AISLIB&&AISLIB.all)?(typeof AISLIB.all==='function'?AISLIB.all():[]):[]; }catch(e){ return []; } }
  function findGarment(nameSpec){
    if(!nameSpec) return null;
    var names=nameSpec.split('|').map(function(s){return s.trim().toLowerCase();}).filter(Boolean);
    var list=libAll(); if(!Array.isArray(list)) list=[];
    for(var i=0;i<list.length;i++){
      var x=list[i]; if(!x||x.kind!=='garment') continue;
      var hay=((x.name||'')+' '+(x.en||'')+' '+(x.enNm||'')).toLowerCase();
      for(var j=0;j<names.length;j++){ if(hay.indexOf(names[j])>=0) return x; }
    }
    return null;
  }
  function selectGarment(tile){
    var g=findGarment(tile.getAttribute('data-g'));
    var L=lp();
    if(g&&L&&L.setSel){
      var cur=(L.sel&&L.sel.garment)||[];
      if(cur.length===1&&cur[0]===g.id){ L.setSel('garment',[]); }
      else { L.setSel('garment',[g.id]); }
      setTimeout(syncStyleTiles,60);
    } else {
      // 라이브러리에 없으면 추가 요청에 스타일 이름을 적어 준다
      var pr=$('prompt'); if(pr) pr.value=[pr.value,tile.getAttribute('data-prompt')||tile.getAttribute('data-label')||''].filter(Boolean).join('; ').slice(0,500);
      $$('.lv-style').forEach(function(b){b.setAttribute('aria-pressed', b===tile?'true':'false');});
      lvMsg(t('라이브러리에서 의상을 찾지 못해 추가 요청에 스타일을 적었습니다.','Garment not found in the library; added the style to the extra request.'));
    }
  }
  function syncStyleTiles(){
    var L=lp(); if(!L) return;
    var gid=(L.sel&&L.sel.garment&&L.sel.garment.length===1)?L.sel.garment[0]:null;
    var cur=gid?findGarmentById(gid):null;
    $$('.lv-style').forEach(function(b){
      var g=findGarment(b.getAttribute('data-g'));
      b.setAttribute('aria-pressed', !!(cur&&g&&cur.id===g.id));
    });
  }
  function findGarmentById(id){ var l=libAll(); for(var i=0;i<l.length;i++) if(l[i]&&l[i].id===id) return l[i]; return null; }
  $$('.lv-style').forEach(function(b){ b.addEventListener('click',function(){ selectGarment(b); }); });

  /* ---------------- 결과 후보 넘기기 · 원본 보기 · 전체화면 · 각도 8컷 ---------------- */
  var curIdx=1;
  function resultList(){
    var out=[], seen={};
    function add(s){ if(s&&!seen[s]){ seen[s]=1; out.push(s); } }
    var b=$('resbox'), ri=$('resimg');
    if(b&&!b.hidden&&ri&&ri.getAttribute('src')) add(ri.getAttribute('src'));
    $$('#jobs li img').forEach(function(im){ add(im.getAttribute('src')); });
    return out;
  }
  function totalSlots(){ var n=resultList().length; return n||4; }
  function updatePager(){
    var list=resultList(); var total=list.length||4;
    if(curIdx>total) curIdx=total;
    var p=$('lvPage'); if(p) p.textContent=curIdx+' / '+total;
  }
  function showResult(i){
    var list=resultList();
    if(!list.length){ lvMsg(t('결과를 만들면 후보를 넘겨볼 수 있어요.','Generate a result first, then you can flip through the candidates.')); return; }
    curIdx=((i-1)%list.length+list.length)%list.length+1;
    if(window.__tryonShowResult) window.__tryonShowResult(list[curIdx-1]);
    updatePager();
  }
  if($('lvPrev')) $('lvPrev').onclick=function(){ var list=resultList(); if(!list.length){showResult(0);}else{showResult(curIdx-1||list.length);} };
  if($('lvNext')) $('lvNext').onclick=function(){ var list=resultList(); if(!list.length){showResult(0);}else{showResult(curIdx+1>list.length?1:curIdx+1);} };
  updatePager();

  function hasResult(){ var b=$('resbox'), i=$('resimg'); return !!(b&&!b.hidden&&i&&i.getAttribute('src')); }
  function currentView(){ var b=document.querySelector('#vw .chip[aria-pressed="true"]'); return b?b.dataset.v:'in'; }
  function syncOrig(){
    var b=$('lvOrig'), tx=$('lvOrigTx'); if(!b) return;
    var showingOrig = currentView()==='in' && hasResult();
    b.setAttribute('aria-pressed', showingOrig?'true':'false');
    if(tx) tx.textContent = showingOrig?t('결과 보기','View result'):t('원본 보기','View original');
  }
  /* ---------------- 전체 이미지 라이트박스 (원본 보기: 잘림 0%) ---------------- */
  var lb=$('lvLightbox'), lbImg=$('lvLbImg'), lbCap=$('lvLbCap');
  function openLb(src,cap){
    if(!src){ lvMsg(t('표시할 사진이 없습니다. 먼저 모델 사진을 골라 주세요.','No photo to show. Pick a model photo first.')); return; }
    if(!lb||!lbImg) return;
    lbImg.setAttribute('src',src);
    if(lbCap) lbCap.textContent=cap||'';
    lb.hidden=false;
    document.body.classList.add('lv-lb-open');
    var c=$('lvLbClose'); if(c) c.focus();
  }
  function closeLb(){
    if(!lb) return;
    lb.hidden=true; document.body.classList.remove('lv-lb-open');
    if(lbImg) lbImg.removeAttribute('src');
  }
  if($('lvLbClose')) $('lvLbClose').onclick=closeLb;
  if(lb) lb.addEventListener('click',function(e){ if(e.target===lb||e.target===lbImg) closeLb(); });
  document.addEventListener('keydown',function(e){ if(e.key==='Escape'&&lb&&!lb.hidden) closeLb(); });
  // 원본 보기: 입력 사진 화면으로 바꾸면서 전체 이미지를 라이트박스로 연다(잘림 0%).
  // 결과 화면에서는 버튼이 '결과 보기'로 바뀌어 결과로 돌아간다. (사진 자체 클릭은 기존 부위 선택이 쓰므로 가로채지 않는다.)
  if($('lvOrig')) $('lvOrig').onclick=function(){
    var pm=$('pm');
    if(!hasResult()){
      if(pm&&!pm.hidden&&pm.getAttribute('src')) openLb(pm.src, t('원본 이미지 전체 보기','Full original image'));
      else lvMsg(t('아직 결과가 없습니다. 먼저 모델 사진을 고르거나 AI 생성하기를 눌러 주세요.','No result yet. Pick a model photo or press Generate with AI first.'));
      return;
    }
    if(currentView()==='in'){
      var chipRes=document.querySelector('#vw .chip[data-v="res"]'); if(chipRes) chipRes.click();
      setTimeout(syncOrig,30);
      return;
    }
    var chipIn=document.querySelector('#vw .chip[data-v="in"]'); if(chipIn) chipIn.click();
    if(pm&&pm.getAttribute('src')) openLb(pm.src, t('원본 이미지 전체 보기','Full original image'));
    setTimeout(syncOrig,30);
  };
  setInterval(syncOrig,600);
  if($('lvFull')) $('lvFull').onclick=function(){ var b=document.querySelector('.ws-fsb'); if(b){ b.click(); return; } try{ if(!document.fullscreenElement&&document.documentElement.requestFullscreen) document.documentElement.requestFullscreen(); }catch(e){} };
  if($('lvAngles')) $('lvAngles').onclick=function(){
    var b=document.querySelector('.fn-lft .ang-btn');
    if(b&&!b.disabled){ b.click(); return; }
    if(!hasResult()){ lvMsg(t('각도 8컷은 결과를 만든 뒤에 사용할 수 있어요.','The 8-angle cuts are available after you generate a result.')); return; }
    var f=document.querySelector('.fn-lft .ang-btn'); if(f) f.click();
  };

  /* ---------------- 다시 선택 ---------------- */
  if($('lvReset')) $('lvReset').onclick=function(){
    try{
      var L=lp();
      if(L&&typeof L.clear==='function'){ L.clear(); }
      else if(L&&L.setSel){ ['model','garment','prop','bg','pose'].forEach(function(k){ try{ L.setSel(k,[]); }catch(e){} }); }
      var pr=$('prompt'); if(pr) pr.value='';
      var chip=document.querySelector('#vw .chip[data-v="in"]'); if(chip&&hasResult()) chip.click();
      $$('.lv-style').forEach(function(b){b.setAttribute('aria-pressed','false');});
      lvMsg(t('선택을 비웠습니다. 모델과 의상을 다시 골라 주세요.','Cleared. Pick a model and a garment again.'));
    }catch(e){}
  };

  /* ---------------- 조명 · 색감 프리셋 ---------------- */
  var PK='ais_lv_preset_v1';
  var PRESETS={
    clean:  {key:'left45', fill:'right45', back:'top', ratio:'1:0.7:0.5', temp:5600, tone:'natural', sat:'soft'},
    natural:{key:'left45', fill:'left45',  back:'top', ratio:'1:0.5:0.3', temp:5200, tone:'natural', sat:'calm'},
    bold:   {key:'right45',fill:'left45',  back:'low', ratio:'1:1:0.8',   temp:6200, tone:'cool',    sat:'vivid'}
  };
  var P={preset:'clean', key:'left45', fill:'right45', back:'top', ratio:'1:0.7:0.5', temp:5600, tone:'natural', sat:'soft', on:true};
  try{ var sv=JSON.parse(localStorage.getItem(PK)||'null'); if(sv&&typeof sv==='object'){ Object.keys(P).forEach(function(k){ if(sv[k]!==undefined) P[k]=sv[k]; }); } }catch(e){}
  var EL={key:$('lvKey'),fill:$('lvFill'),back:$('lvBack'),ratio:$('lvRatio'),temp:$('lvTemp'),tone:$('lvTone'),sat:$('lvSat'),on:$('lvPresetOn')};
  var STYLE={soft:t('깨끗하고 화사한 톤','Clean and radiant'), vivid:t('선명한 하이패션 톤','Vivid high fashion'), calm:t('차분하고 자연스러운 톤','Calm and natural')};
  var STY_EN={soft:'clean and radiant tone', vivid:'vivid high-fashion tone', calm:'calm natural tone'};
  var TONE_EN={natural:'natural skin tone', warm:'warm skin tone', cool:'cool tone'};
  var SAT_EN={soft:'soft and bright saturation', vivid:'vivid saturation', calm:'calm saturation'};
  var KEY_EN={left45:'45 degrees left front', center:'front', right45:'45 degrees right front', none:'off'};
  var FILL_EN={right45:'45 degrees right front', left45:'45 degrees left front', none:'off'};
  var BACK_EN={top:'top rear', low:'lower rear', none:'off'};
  function readControls(){
    if(EL.key) P.key=EL.key.value;
    if(EL.fill) P.fill=EL.fill.value;
    if(EL.back) P.back=EL.back.value;
    if(EL.ratio) P.ratio=EL.ratio.value;
    if(EL.temp) P.temp=parseInt(EL.temp.value,10)||5600;
    if(EL.tone) P.tone=EL.tone.value;
    if(EL.sat) P.sat=EL.sat.value;
    if(EL.on) P.on=!!EL.on.checked;
  }
  function writeControls(){
    if(EL.key) EL.key.value=P.key; if(EL.fill) EL.fill.value=P.fill; if(EL.back) EL.back.value=P.back;
    if(EL.ratio) EL.ratio.value=P.ratio; if(EL.temp) EL.temp.value=P.temp; if(EL.tone) EL.tone.value=P.tone;
    if(EL.sat) EL.sat.value=P.sat; if(EL.on) EL.on.checked=!!P.on;
  }
  function selText(el,fb){ try{ return el&&el.selectedOptions&&el.selectedOptions[0]?el.selectedOptions[0].textContent.trim():fb; }catch(e){ return fb; } }
  function applyPresetVisual(){
    var tx=function(id,s){ var e=$(id); if(e) e.textContent=s; };
    tx('lvKeyTx', selText(EL.key,'45° '+t('좌측 전면','front left')));
    tx('lvFillTx', selText(EL.fill,'45° '+t('우측 전면','front right')));
    tx('lvBackTx', selText(EL.back,t('후면 상단','top rear')));
    tx('lvRatioTx', P.ratio.split(':').join(' : '));
    tx('lvTempTx', P.temp+'K');
    tx('lvToneTx', selText(EL.tone,''));
    tx('lvSatTx', selText(EL.sat,''));
    tx('lvStyleTx', STYLE[P.sat]||STYLE.soft);
    tx('lvTempOut', P.temp+'K');
    // filter on preview image
    var img=$('lvPresetImg');
    if(img){
      var satN={soft:1.03, vivid:1.22, calm:0.9}[P.sat]||1;
      var conN={soft:1.03, vivid:1.12, calm:1.05}[P.sat]||1.03;
      var dt=P.temp-5600, sep=dt>0?Math.min(.22,dt/6000):0, hue=dt>0?-dt/140:-dt/75, br=1+dt/60000;
      img.style.filter='saturate('+satN.toFixed(2)+') contrast('+conN.toFixed(2)+') brightness('+br.toFixed(3)+') sepia('+sep.toFixed(2)+') hue-rotate('+hue.toFixed(1)+'deg)';
    }
    var ov=$('lvLightOverlay');
    if(ov){
      var r=P.ratio.split(':').map(Number), k=r[0]||1, f=r[1]||.7, b=r[2]||.5;
      var kpos={left45:'18% 34%', center:'50% 28%', right45:'82% 34%', none:'50% 34%'}[P.key]||'18% 34%';
      var fpos={right45:'86% 44%', left45:'14% 44%', none:null}[P.fill];
      var bpos={top:'50% 0%', low:'50% 10%', none:null}[P.back];
      var layers=[];
      if(P.key!=='none') layers.push('radial-gradient(58% 72% at '+kpos+', rgba(255,246,226,'+(0.85*k).toFixed(2)+'), rgba(255,246,226,0) 62%)');
      if(fpos&&P.fill!=='none') layers.push('radial-gradient(52% 66% at '+fpos+', rgba(226,236,255,'+(0.60*f).toFixed(2)+'), rgba(226,236,255,0) 62%)');
      if(bpos&&P.back!=='none') layers.push('radial-gradient(72% 44% at '+bpos+', rgba(255,255,255,'+(0.9*b).toFixed(2)+'), rgba(255,255,255,0) 72%)');
      ov.style.background=layers.join(', ')||'none';
    }
    $$('.lv-preset-chips button').forEach(function(b){ b.setAttribute('aria-pressed', b.getAttribute('data-p')===P.preset?'true':'false'); });
    try{ localStorage.setItem(PK,JSON.stringify(P)); }catch(e){}
    syncAngleCaptions();
  }
  function syncAngleCaptions(){
    var a=$('lvAngFront'), b=$('lvAngSide'), c=$('lvAngBack');
    if(a) a.alt=t('3D 기본 모델 정면','Base 3D model, front');
    if(b) b.alt=t('3D 기본 모델 측면','Base 3D model, side');
    if(c) c.alt=t('3D 기본 모델 후면','Base 3D model, back');
  }
  function matchPreset(){
    var hit='custom';
    Object.keys(PRESETS).forEach(function(k){
      var d=PRESETS[k], same=true;
      Object.keys(d).forEach(function(f){ if(String(d[f])!==String(P[f])) same=false; });
      if(same) hit=k;
    });
    P.preset=hit;
  }
  writeControls(); matchPreset(); applyPresetVisual();
  $$('.lv-preset-chips button').forEach(function(b){
    b.onclick=function(){
      var name=b.getAttribute('data-p'); var d=PRESETS[name]; if(!d) return;
      Object.keys(d).forEach(function(k){ P[k]=d[k]; });
      P.preset=name; writeControls(); applyPresetVisual();
    };
  });
  Object.keys(EL).forEach(function(k){
    var el=EL[k]; if(!el) return;
    var ev=(el.tagName==='SELECT'||el.type==='checkbox'||el.type==='range')?'input':'change';
    el.addEventListener(ev,function(){ readControls(); if(k!=='on') matchPreset(); applyPresetVisual(); });
    el.addEventListener('change',function(){ readControls(); if(k!=='on') matchPreset(); applyPresetVisual(); });
  });

  function presetDirective(){
    if(!P.on) return '';
    return 'studio lighting preset: key light '+KEY_EN[P.key]+', fill light '+FILL_EN[P.fill]+', back light '+BACK_EN[P.back]+
      ', light ratio '+P.ratio.split(':').join(' : ')+'; white balance '+P.temp+'K; '+TONE_EN[P.tone]+'; '+SAT_EN[P.sat]+'; '+STY_EN[P.sat];
  }
  window.__lvPresetDirective=presetDirective;
  // 생성 요청(AIS.run)의 prompt 끝에 조명·색감 지시를 붙인다 (기존 prompt 필드 계약 그대로)
  if(window.AIS&&typeof AIS.run==='function'&&!AIS.run.__lv){
    var origRun=AIS.run;
    var wrapped=function(task,payload){
      if(task==='tryon'&&P.on){
        try{
          var d=presetDirective();
          if(d){ payload=Object.assign({},payload||{}); payload.prompt=(((payload.prompt||'')+'; '+d).replace(/^;\s*/,'')).slice(0,500); }
        }catch(e){}
      }
      return origRun.call(AIS,task,payload);
    };
    wrapped.__lv=1; wrapped.__orig=origRun; AIS.run=wrapped;
  }

  /* ---------------- 3면 참조 (기본 3D 모델을 정면·측면·후면으로 렌더) ---------------- */
  var angSig='';
  function figSig(){
    var s='';
    ['fgf','fgm','flook','fskin','fts','fbs','fhs','ftop','fbot','facc'].forEach(function(id){ var e=$(id); if(e) s+=(e.value||e.className||'')+'|'; });
    var acs=$$('#facs .on').map(function(b){return b.textContent||'';}).join(',');
    return s+'|'+acs;
  }
  function refreshAngles(){
    if(typeof window.__figAngles!=='function') return;
    try{
      var a=window.__figAngles(); if(!a) return;
      [['front','lvAngFront'],['side','lvAngSide'],['back','lvAngBack']].forEach(function(p){
        var el=$(p[1]); if(el&&a[p[0]]&&el.getAttribute('src')!==a[p[0]]) el.src=a[p[0]];
      });
      var note=$('lvAngleNote'); if(note) note.removeAttribute('data-pending');
    }catch(e){}
  }
  function tickAngles(){ var s=figSig(); if(s!==angSig){ angSig=s; refreshAngles(); } }
  angSig=figSig();
  setTimeout(refreshAngles,700); setTimeout(refreshAngles,1800); setTimeout(tickAngles,3000);
  setInterval(tickAngles,2000);
  if($('figuse')) $('figuse').addEventListener('click',function(){ setTimeout(refreshAngles,80); setTimeout(refreshAngles,500); });

  // initial sync after the workroom library has mounted
  setTimeout(function(){ syncThumbs(); updatePager(); syncOrig(); },500);
  setTimeout(function(){ syncThumbs(); updatePager(); syncOrig(); },1500);
})();
