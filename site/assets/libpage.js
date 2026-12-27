/* 라이브러리 v2: 사진 중심 갤러리 + 오른쪽 상세 창 (2026-11-23)
   위: 보기 범위·검색·올리기 / 가운데: 종류 탭 + 사진 갤러리 / 카드 클릭: 오른쪽 상세 창 */
(function(){
var KO=document.documentElement.lang==='ko';function T(a,b){return KO?a:b}
var $=function(i){return document.getElementById(i)};
var C=AISCAT.cats;
var CATS=['hair','hcolor','htex','face','eyes','brow','nose','lip','tone','skin','body','mood','acc','bg','cam','lite'];
var TABS=[['all',T('전체','All')],['model',T('모델','Models')],['garment',T('의류','Clothing')],['prop',T('소품','Props')],['bg',T('배경','Backgrounds')],['pose',T('포즈','Poses')],['3d',T('3D 파일','3D files')],['render',T('작업 결과','Results')],['cat',T('스타일 도감','Style catalog')]];
var GSUB=[['all',T('전체','All')],['top',T('상의','Tops')],['bot',T('하의','Bottoms')],['dress',T('원피스','Dresses')]];
var MSUB=[['all',T('전체','All')],['f',T('여성','Women')],['m',T('남성','Men')],['c',T('커플','Couples')],['우아',T('우아','Elegant')],['섹시',T('섹시','Sexy')],['러블리',T('러블리·청순','Lovely')],['스포티',T('스포티','Sporty')]];function mg(x){var g=x.attrs&&x.attrs.g;return g||(x.id==='m1'?'m':'f')}
var st={tab:'all',sub:'all',cat:'hair',q:'',type:(window.AISLIB&&AISLIB.gender&&AISLIB.gender.get())||'f',pick:null};
function el(t,c,h){var e=document.createElement(t);if(c)e.className=c;if(h!=null)e.innerHTML=h;return e}
function nm(c){return KO?c.ko:c.en}
function esc(s){return String(s||'').replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
/* 도감 사진: 선택한 화풍·지역 사진이 없으면 실사·동양 사진으로 대체 */
function catImg(cat,it){var raw=it.id.replace(/^[a-z]+-/,'');return {a:'../'+AISCAT.img(cat,raw,AISCAT.style(),AISCAT.region()),b:'../img/cat/'+cat+'-'+((it.raw&&it.raw[0])||raw)+'.webp'}}
function typeOk(it){if(!it.t||it.t==='all')return true;if(st.type==='n'||st.type==='c')return true;return it.t===st.type}
function libItems(){var A=AISLIB.all();if(st.tab==='all')return A.filter(function(x){return x.kind!=='render'||true});return A.filter(function(x){if(x.kind!==st.tab)return false;if(st.tab==='garment'&&st.sub!=='all')return AISLIB.slotOf(x)===st.sub;if(st.tab==='model'&&st.sub!=='all'){var md=x.attrs&&x.attrs.mood;if(st.sub==='러블리')return md==='러블리'||md==='청순';if(/^[fmc]$/.test(st.sub))return mg(x)===st.sub;return md===st.sub}return true})}
function catItems(){var c=C[st.cat];if(!c)return [];if(AISLIB.scope&&AISLIB.scope()==='ours')return [];try{localStorage.setItem('ais_catg',st.type==='m'?'m':(st.type==='c'?'c':'f'))}catch(e){}return c.items.filter(typeOk).map(function(it){var im=catImg(st.cat,it);return {id:it.id,name:KO?it.ko:it.en,src:im.a,alt:im.b,cat:st.cat,_c:it,origin:'ai'}})}
function list(){var L=st.tab==='cat'?catItems():libItems();if(st.q){var q=st.q.toLowerCase();L=L.filter(function(x){return ((x.name||'')+' '+(x.attrs?Object.keys(x.attrs).map(function(k){return x.attrs[k]}).join(' '):'')).toLowerCase().indexOf(q)>=0})}return L}
var KN={model:T('모델','Model'),garment:T('의류','Clothing'),prop:T('소품','Prop'),bg:T('배경','Background'),pose:T('포즈','Pose'),'3d':'3D',render:T('작업 결과','Result')};
function badge(x){if(x.origin&&x.origin!=='ai')return '<em class="lg-b mine">'+T('우리 자료','Ours')+'</em>';return ''}
function card(x){var c=el('button','lg-card'+(st.pick&&st.pick.id===x.id?' on':''));c.type='button';
 c.innerHTML='<span class="lg-im"><img alt="" loading="lazy" src="'+esc(x.src)+'">'+badge(x)+(st.tab==='all'?'<i class="lg-k">'+(KN[x.kind]||'')+'</i>':'')+'</span><b>'+esc(KO?x.name:(x.en||x.name))+'</b><small>'+esc(sub(x))+'</small>';
 var im=c.querySelector('img');im.onerror=function(){if(x.alt&&im.src.indexOf(x.alt.replace('../',''))<0){im.src=x.alt}else{im.remove();c.querySelector('.lg-im').classList.add('ph')}};
 if(x.kind==='render'&&(CUTIDS[x.id]||x.v3)){var _lm=c.querySelector('.lg-im');if(_lm)_lm.insertAdjacentHTML('beforeend','<em class="lg-b b3d">3D</em>')}c.onclick=function(){st.pick=x;draw();openD(x)};return c}
function sub(x){if(x._c)return x._c.desc?(KO?x._c.desc:(x._c.descEn||'')):nm(C[x.cat]);var a=x.attrs||{};return [a.type||a.skin,a.hair||a.season,a.sku].filter(Boolean).join(' · ')}
/* 상단 */

/* 중복 정리: 같은 결과가 여러 장 저장된 것(작업 결과·내 작업)을 찾아, 가장 큰 한 장만 남기고 지우도록 보여 줍니다. 지우기 전에 반드시 확인을 받습니다. */
function dupLoad(src){return new Promise(function(ok){if(!src)return ok(null);var i=new Image();i.onload=function(){ok(i)};i.onerror=function(){ok(null)};i.src=src})}
function dupFp(i){var W=32,H=48;function read(src){var c=document.createElement('canvas');c.width=W;c.height=H;var x=c.getContext('2d');x.drawImage(src,0,0,W,H);var e=x.getImageData(0,0,W,H).data,col=[];for(var j=0;j<W*H;j++)col.push(e[j*4],e[j*4+1],e[j*4+2]);return {c:col}}
 if(window.createImageBitmap)return createImageBitmap(i,{resizeWidth:W,resizeHeight:H,resizeQuality:'high'}).then(function(bm){return read(bm)}).catch(function(){return read(i)});return Promise.resolve(read(i))}
function dupSame(a,b){if(Math.abs(a.ar-b.ar)>.03)return false;var i,s=0,big=0,d,n=a.f.c.length;for(i=0;i<n;i++){d=Math.abs(a.f.c[i]-b.f.c[i]);s+=d;if(d>45)big++}return s/n<=3&&big<=3}
function dupGroups(items){var G=[],used={};for(var i=0;i<items.length;i++){if(used[i])continue;var g=[items[i]];used[i]=1;for(var j=i+1;j<items.length;j++){if(used[j])continue;var hit=false;for(var k=0;k<g.length&&!hit;k++)hit=dupSame(g[k],items[j]);if(hit){g.push(items[j]);used[j]=1}}if(g.length>1)G.push(g)}
 G.forEach(function(g){g.sort(function(a,b){return (b.px-a.px)||(b.len-a.len)||(b.t-a.t)})});return G}
function dupDialog(){
 var old=document.getElementById('lgDup');if(old)old.remove();
 var ov=el('div');ov.id='lgDup';ov.setAttribute('role','dialog');ov.style.cssText='position:fixed;inset:0;z-index:99990;background:rgba(15,12,30,.6);display:flex;align-items:center;justify-content:center;padding:18px';
 var bx=el('div');bx.style.cssText='background:var(--chip,#fff);color:var(--ink,#1a1735);border-radius:18px;width:min(96vw,880px);max-height:90vh;display:flex;flex-direction:column;box-shadow:0 20px 60px rgba(0,0,0,.4);overflow:hidden';
 var hd=el('div');hd.style.cssText='display:flex;align-items:center;gap:10px;padding:14px 18px;border-bottom:1px solid rgba(0,0,0,.08)';hd.appendChild(el('b','',T('중복 정리','Clean up duplicates')));
 var x=el('button','',  '✕');x.type='button';x.style.cssText='margin-left:auto;border:0;background:transparent;font-size:20px;cursor:pointer;color:inherit';x.onclick=function(){ov.remove()};hd.appendChild(x);
 var bd=el('div');bd.style.cssText='padding:14px 18px;overflow:auto;flex:1;min-height:120px';var ft=el('div');ft.style.cssText='display:flex;align-items:center;gap:10px;padding:12px 18px;border-top:1px solid rgba(0,0,0,.08)';
 bx.appendChild(hd);bx.appendChild(bd);bx.appendChild(ft);ov.appendChild(bx);document.body.appendChild(ov);ov.addEventListener('click',function(e){if(e.target===ov)ov.remove()});
 var msg=el('p','',T('저장된 그림을 비교하는 중입니다…','Comparing saved pictures…'));bd.appendChild(msg);
 var rs=(AISLIB.all()||[]).filter(function(y){return y.kind==='render'&&y.origin!=='ai'}).map(function(y){return {kind:'render',id:y.id,name:y.name||'',src:y.full||y.src,thumb:y.src||y.full,t:+String(y.id).replace(/\D/g,'').slice(0,13)||0}});
 var ws=[];try{ws=(window.AIS&&AIS.work&&AIS.work.list?AIS.work.list():[]).filter(function(w){return w&&w.thumb}).map(function(w){return {kind:'work',id:w.id,name:w.title||'',src:(w.data&&w.data.res)||w.thumb,thumb:w.thumb,t:w.updated||0}})}catch(e){}
 Promise.all(rs.concat(ws).map(function(it){return dupLoad(it.thumb||it.src).then(function(im){if(!im)return null;return dupFp(im).then(function(f){it.f=f;it.ar=im.naturalWidth/Math.max(1,im.naturalHeight);return dupLoad(it.src).then(function(big){var b=big||im;it.px=b.naturalWidth*b.naturalHeight;it.len=(it.src||'').length;return it})})})})).then(function(all){
  all=all.filter(Boolean);var gr=dupGroups(all.filter(function(i){return i.kind==='render'})).map(function(g){return {t:'render',g:g}}).concat(dupGroups(all.filter(function(i){return i.kind==='work'})).map(function(g){return {t:'work',g:g}}));
  bd.innerHTML='';
  if(!gr.length){bd.appendChild(el('p','',T('같은 그림이 여러 장 저장된 것이 없습니다. 비교한 그림: '+all.length+'장','No picture is saved more than once. Compared: '+all.length)));return}
  bd.appendChild(el('p','',T('같은 그림으로 보이는 묶음 '+gr.length+'개를 찾았습니다. 가장 큰 한 장은 남기고 나머지에 체크해 두었습니다. 지우기 전에 확인해 주세요.','Found '+gr.length+' group(s) that look like the same picture. The largest one is kept and the others are ticked. Please check before deleting.')));
  var boxes=[];
  gr.forEach(function(G,gi){var row=el('div');row.style.cssText='display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end;padding:10px;margin:8px 0;border:1px solid rgba(0,0,0,.1);border-radius:12px';
   var tag=el('div','');tag.textContent=(G.t==='work'?T('내 작업','My work'):T('작업 결과','Result'))+' · '+(G.g[0].name||'');tag.style.cssText='width:100%;font-size:12px;opacity:.7';row.appendChild(tag);
   G.g.forEach(function(it,ix){var c=el('label');c.style.cssText='display:flex;flex-direction:column;gap:4px;align-items:center;font-size:11.5px;cursor:pointer;width:104px';var im=el('img');im.src=it.thumb||it.src;im.alt='';im.style.cssText='width:100px;height:132px;object-fit:cover;border-radius:8px;border:2px solid '+(ix?'rgba(0,0,0,.12)':'#4f3fd9');
    var cb=el('input');cb.type='checkbox';cb.checked=!!ix;cb._it=it;boxes.push(cb);cb.onchange=upd;var lb=el('span','',ix?T('삭제','Delete'):T('유지(가장 큼)','Keep (largest)'));
    var sz=el('span','',Math.round(Math.sqrt(it.px*it.ar))+'×'+Math.round(Math.sqrt(it.px/it.ar)));sz.style.opacity='.6';c.appendChild(im);c.appendChild(sz);var l2=el('span');l2.style.cssText='display:flex;gap:4px;align-items:center';l2.appendChild(cb);l2.appendChild(lb);c.appendChild(l2);row.appendChild(c)});bd.appendChild(row)});
  var go=el('button','btn btn-primary sm','');go.type='button';go.style.color='var(--violet-ink)';var cl=el('button','btn btn-ghost sm',T('닫기','Close'));cl.type='button';cl.onclick=function(){ov.remove()};
  function upd(){var n=boxes.filter(function(b){return b.checked}).length;go.textContent=T('선택한 '+n+'개 삭제','Delete '+n+' selected');go.disabled=!n}
  go.onclick=function(){var n=0;boxes.forEach(function(b){if(!b.checked)return;var it=b._it;try{if(it.kind==='work'){if(window.AIS&&AIS.work&&AIS.work.remove)AIS.work.remove(it.id)}else if(AISLIB.removeUser)AISLIB.removeUser(it.id);n++}catch(e){}});ov.remove();window.dispatchEvent(new Event('ais-lib-changed'));st.pick=null;try{closeD()}catch(e){}draw();var note=document.getElementById('libnote');if(note)note.textContent=T(n+'개를 정리했습니다.','Removed '+n+'.')};
  ft.appendChild(go);ft.appendChild(cl);upd()}).catch(function(){bd.innerHTML='';bd.appendChild(el('p','',T('비교하지 못했습니다. 잠시 뒤 다시 시도해 주세요.','Could not compare. Please try again.')))})}
function head(m){var h=el('div','lg-head');
 var left=el('div','lg-hl');left.appendChild(AISLIB.scopeBar());h.appendChild(left);
 var sr=el('input','lg-q');sr.type='search';sr.placeholder=T('이름·태그·품번으로 찾기','Search name, tag or SKU');sr.value=st.q;sr.oninput=function(){st.q=sr.value.trim();grid();};h.appendChild(sr);
 var up=el('div','lg-up');var cb=el('label','lg-r','<input type="checkbox" id="librights"> <span>'+T('직접 만들었거나 사용 허락을 받은 사진입니다','I made these or have permission to use them')+'</span>');up.appendChild(cb);
 var bt=el('button','btn btn-primary sm',T('＋ 우리 자료 올리기','＋ Upload ours'));bt.type='button';bt.style.color='var(--violet-ink)';
 bt.onclick=function(){var r=$('librights');if(!r.checked){cb.classList.add('warn');setTimeout(function(){cb.classList.remove('warn')},1600);r.focus();return}var kind=(st.tab==='all'||st.tab==='cat'||st.tab==='render'||st.tab==='3d')?'garment':st.tab;var fi=document.createElement('input');fi.type='file';fi.accept='image/*';fi.multiple=true;fi.onchange=function(){var fs=[].slice.call(fi.files||[]);if(fs.length)AISLIB.register(kind,fs,function(){draw()})};fi.click()};
 up.appendChild(bt);var bd=el('button','btn btn-ghost sm',T('중복 정리','Clean up duplicates'));bd.type='button';bd.title=T('같은 그림이 여러 장 저장된 것을 찾아 정리합니다','Find the same picture saved several times');bd.onclick=dupDialog;up.appendChild(bd);var bi=el('button','btn btn-ghost sm',T('묶음 불러오기','Import bundle'));bi.type='button';bi.title=T('내보낸 2D + 3D 묶음 파일(.json)을 불러옵니다','Load an exported 2D + 3D bundle file (.json)');
  bi.onclick=function(){var fi=document.createElement('input');fi.type='file';fi.accept='.json,application/json';fi.onchange=function(){var f=fi.files&&fi.files[0];if(!f)return;function say(msg){var n=document.getElementById('libnote'),r=$('lmain');if(!n){n=el('p','fine');n.id='libnote';n.setAttribute('role','status');if(r)r.insertBefore(n,r.children[1]||null)}n.textContent=msg}AISLIB.importBundle(f).then(function(it){window.dispatchEvent(new Event('ais-lib-changed'));setTimeout(function(){say(T('불러왔습니다: ','Imported: ')+(it&&it.name||''))},250)}).catch(function(){say(T('이 파일은 묶음 파일이 아닙니다.','This is not a bundle file.'))})};fi.click()};up.appendChild(bi);h.appendChild(up);m.appendChild(h)}
function tabs(m){var t=el('div','lg-tabs');TABS.forEach(function(x){var n=x[0]==='cat'?CATS.reduce(function(s,k){return s+(C[k]?C[k].items.filter(typeOk).length:0)},0):(x[0]==='all'?AISLIB.all().length:AISLIB.all().filter(function(y){return y.kind===x[0]}).length);var b=el('button',st.tab===x[0]?'on':'','<span>'+x[1]+'</span><em>'+n+'</em>');b.type='button';b.onclick=function(){st.tab=x[0];st.sub='all';st.pick=null;closeD();draw()};t.appendChild(b)});m.appendChild(t);
 var s=el('div','lg-sub');
 if(st.tab==='model')MSUB.forEach(function(x){var b=el('button','chip',x[1]);b.type='button';b.setAttribute('aria-pressed',st.sub===x[0]);b.onclick=function(){st.sub=x[0];draw()};s.appendChild(b)});
 if(st.tab==='garment')GSUB.forEach(function(x){var b=el('button','chip',x[1]);b.type='button';b.setAttribute('aria-pressed',st.sub===x[0]);b.onclick=function(){st.sub=x[0];draw()};s.appendChild(b)});
 if(st.tab==='cat'){[['f',T('여성','Female')],['m',T('남성','Male')],['c',T('커플','Couple')]].forEach(function(x){var b=el('button','chip lg-ty',x[1]);b.type='button';b.setAttribute('aria-pressed',st.type===x[0]);b.onclick=function(){st.type=x[0];if(window.AISLIB&&AISLIB.gender)AISLIB.gender.set(x[0]);draw()};s.appendChild(b)});s.appendChild(el('i','lg-dv'));
  CATS.forEach(function(k){if(!C[k])return;var b=el('button','chip',nm(C[k]));b.type='button';b.setAttribute('aria-pressed',st.cat===k);if(AISCAT.get()[k])b.classList.add('picked');b.onclick=function(){st.cat=k;st.pick=null;closeD();draw()};s.appendChild(b)})}
 if(s.children.length)m.appendChild(s)}
var G=null;function grid(){if(!G)return;G.innerHTML='';var L=list();if(!L.length){G.appendChild(el('p','lg-empty',AISLIB.scope&&AISLIB.scope()==='ours'?T('우리 자료가 아직 없습니다. 위의 "우리 자료 올리기"로 등록하세요.','No items of yours yet. Use "Upload ours" above.'):T('이 조건에 맞는 자료가 없습니다. 성별(여성·남성·커플)이나 검색어, 종류를 바꿔 보세요.','No items match this. Try another gender (female, male, couple), search word or type.')));return}L.forEach(function(x){G.appendChild(card(x))})}
/* 오른쪽 상세 창 */
var D=null;
function openD(x){if(!D){D=el('aside','lg-detail');document.body.appendChild(D)}var isCat=!!x._c,a=x.attrs||{};
 var rows=isCat?[[T('분류','Group'),nm(C[x.cat])],[T('화풍','Style'),AISCAT.style()],[T('지역','Region'),AISCAT.region()]]:[[T('종류','Type'),a.type||KN[x.kind]],[T('색','Color'),a.color?'<i class="lg-sw" style="background:'+esc(a.color)+'"></i>'+esc(a.color):''],[T('계절','Season'),a.season],[T('품번','SKU'),a.sku],[T('컬렉션','Collection'),a.collection],[T('출처','Source'),x.origin==='ai'?T('기본 제공','Provided'):(x.origin==='work'?T('작업 결과','Work result'):T('우리 팀 업로드','Uploaded by your team'))]];
 var picked=isCat&&AISCAT.get()[x.cat]===x.id;
 D.innerHTML='<button type="button" class="lg-x" aria-label="'+T('닫기','Close')+'">×</button><div class="lg-dim"><img alt="" src="'+esc(x.full||x.src)+'">'+badge(x)+'</div><h3>'+esc(x.name)+'</h3>'+(isCat&&x._c.desc?'<p class="fine">'+esc(KO?x._c.desc:(x._c.descEn||''))+'</p>':'')
  +'<dl>'+rows.filter(function(r){return r[1]}).map(function(r){return '<div><dt>'+r[0]+'</dt><dd>'+r[1]+'</dd></div>'}).join('')+'</dl>'
  +(isCat?'<button type="button" class="btn btn-primary lg-pick" style="color:var(--violet-ink)">'+(picked?T('선택 해제','Unselect'):T('이 스타일 선택','Select this style'))+'</button><p class="fine">'+T('선택한 스타일은 캐릭터·가상 착장·3D 작업실에서 그대로 쓰입니다.','Selected styles carry into Character, Try-on and 3D.')+'</p>':'')
  +'<b class="lg-use">'+T('작업실에서 쓰기','Use in a workroom')+'</b><div class="lg-go">'+[['studio-3d.html','3D Studio'],['tryon-studio.html','Virtual Try-on'],['studio.html','Photo Studio'],['studio-video.html','Video Studio']].map(function(g){return '<a href="'+g[0]+'">'+g[1]+' →</a>'}).join('')+'</div>'
  +(x.origin&&x.origin!=='ai'&&!isCat?'<button type="button" class="lg-del">'+T('이 자료 삭제','Delete this item')+'</button>':'');
 D.querySelector('.lg-x').onclick=closeD;var im=D.querySelector('.lg-dim img');im.onerror=function(){if(x.alt&&im.src.indexOf(x.alt.replace('../',''))<0)im.src=x.alt};
 var pk=D.querySelector('.lg-pick');if(pk)pk.onclick=function(){AISCAT.set(x.cat,picked?null:x.id);openD(x);draw()};
 var dl=D.querySelector('.lg-del');if(dl)dl.onclick=function(){if(dl.dataset.c){if(AISLIB.removeUser)AISLIB.removeUser(x.id);else if(AISLIB.remove)AISLIB.remove(x.id);closeD();st.pick=null;draw()}else{dl.dataset.c='1';dl.textContent=T('한 번 더 누르면 삭제됩니다','Click again to delete')}};
 requestAnimationFrame(function(){D.classList.add('on')});document.body.classList.add('lg-open');if(x.kind==='render'){mount3d(x);if(x.origin!=='ai')addExport(x)}}

  /* a saved result that has angle views (made together with the try-on) opens as 2D (the picture) or 3D (the views turn with the mouse) */
  var CUTIDS={};
  (function(){var s=document.createElement('style');s.textContent='.lg-b.b3d{left:8px;right:auto;top:auto;bottom:8px;background:#5b3df5;color:#fff}.lg-3i{position:absolute;object-fit:contain;pointer-events:none;display:none;user-select:none}.lg-sw{position:absolute;top:10px;left:10px;z-index:3;display:flex;white-space:nowrap;width:max-content;background:rgba(255,255,255,.95);border:1px solid rgba(0,0,0,.12);border-radius:999px;padding:3px;box-shadow:0 2px 8px rgba(0,0,0,.14)}.lg-sw button,.lg-3b button,.lg-3b span{white-space:nowrap}.lg-sw button{display:inline-block!important;position:static!important;width:auto!important;height:auto!important;min-height:26px!important;line-height:1.25!important;padding:5px 12px!important;margin:0!important}.lg-sw{align-items:center;height:auto!important}.lg-sw button{border:0;background:transparent;font:700 12px system-ui,sans-serif;padding:5px 11px;border-radius:999px;cursor:pointer;color:#3b3560}.lg-sw button.on{background:#5b3df5;color:#fff}.lg-3b{position:absolute;left:50%;bottom:10px;transform:translateX(-50%);z-index:3;display:flex;white-space:nowrap;width:max-content;gap:6px;align-items:center;background:rgba(255,255,255,.95);border:1px solid rgba(0,0,0,.12);border-radius:999px;padding:4px 8px;font:600 12px system-ui,sans-serif;color:#2a2548;box-shadow:0 2px 8px rgba(0,0,0,.14)}.lg-3b button{border:0;background:#efedf7;border-radius:999px;padding:4px 10px;font:700 12px system-ui,sans-serif;cursor:pointer;color:#3b3560}.lg-3b[hidden]{display:none}.lg-dim.lg3{cursor:grab}';document.head.appendChild(s)})();
  function addExport(x){var dl=D.querySelector('.lg-del'),b=document.createElement('button'),L0=T('묶음 내보내기 (2D + 3D 파일)','Export bundle (2D + 3D file)');b.type='button';b.className='btn btn-ghost lg-exp';b.textContent=L0;b.style.cssText='width:100%;margin-top:8px';
    b.onclick=function(){b.disabled=true;AISLIB.exportBundle(x.id).then(function(){b.textContent=T('내려받았어요','Downloaded');setTimeout(function(){b.textContent=L0;b.disabled=false},2000)}).catch(function(){b.textContent=L0;b.disabled=false})};if(dl)dl.parentNode.insertBefore(b,dl);else D.appendChild(b)}
  function loadCuts(){if(!window.AISLIB||!AISLIB.cutsKeys)return;AISLIB.cutsKeys().then(function(ks){var m={},ch=false;(ks||[]).forEach(function(k){m[k]=1;if(!CUTIDS[k])ch=true});if(Object.keys(CUTIDS).length!==Object.keys(m).length)ch=true;CUTIDS=m;if(ch)draw()})}
  function mount3d(x){if(!window.AISLIB||!AISLIB.cutsGet)return;AISLIB.cutsGet(x.id).then(function(c){
    var box=D&&D.querySelector('.lg-dim'),main=box&&box.querySelector('img');if(!c||c.length<2||!box||!main||box.querySelector('.lg-sw'))return;
    c=c.filter(function(k){return k&&k.u&&k.d>=0}).sort(function(a,b){return a.d-b.d});box.style.position='relative';
    var A=new Image(),B=new Image();[A,B].forEach(function(i){i.className='lg-3i';i.draggable=false;box.appendChild(i)});
    var sw=el('div','lg-sw');sw.innerHTML='<button type="button" class="on" data-m="2d">2D</button><button type="button" data-m="3d">3D · '+c.length+T('컷',' views')+'</button>';box.appendChild(sw);
    var bar=el('div','lg-3b');bar.hidden=true;bar.innerHTML='<button type="button" data-a="-1">◀ '+T('좌','L')+'</button><span>0°</span><button type="button" data-a="1">'+T('우','R')+' ▶</button><button type="button" data-a="0">'+T('정면','Front')+'</button>';box.appendChild(bar);
    var ang=0,view='2d',drag=null,lab=bar.querySelector('span');
    function ss(v){v=Math.max(0,Math.min(1,(v-.25)/.5));return v*v*(3-2*v)}function sx(v){v=Math.max(0,Math.min(1,(v-.42)/.16));return v*v*(3-2*v)}
    function render(){var a=((ang%360)+360)%360;lab.textContent=Math.round(a)+'°';if(view!=='3d'||a<.4||a>359.6){A.style.display=B.style.display='none';return}
      var i=0;for(var j=0;j<c.length;j++)if(c[j].d<=a)i=j;var p=c[i],n=c[(i+1)%c.length],sp=((n.d-p.d)+360)%360||360,t=(sp>60?sx:ss)((((a-p.d)+360)%360)/sp);
      [A,B].forEach(function(im){im.style.left=main.offsetLeft+'px';im.style.top=main.offsetTop+'px';im.style.width=main.offsetWidth+'px';im.style.height=main.offsetHeight+'px'});
      if(A.getAttribute('src')!==p.u)A.src=p.u;if(B.getAttribute('src')!==n.u)B.src=n.u;A.style.display=B.style.display='block';A.style.opacity=1;B.style.opacity=t}
    function go(to){var from=((ang%360)+360)%360,d=((to-from+540)%360)-180,t0=performance.now();(function f(t){var k=Math.min(1,(t-t0)/240);k=k*k*(3-2*k);ang=from+d*k;render();if(k<1)requestAnimationFrame(f);else ang=((to%360)+360)%360})(t0)}
    function step(dir){var a=((ang%360)+360)%360,best=null;c.forEach(function(k){var df=((k.d-a)*dir+720)%360;if(df>1&&(best===null||df<best.df))best={df:df,d:k.d}});if(best)go(best.d)}
    sw.onclick=function(e){var b=e.target.closest('button');if(!b)return;view=b.getAttribute('data-m')==='3d'?'3d':'2d';ang=0;[].forEach.call(sw.querySelectorAll('button'),function(y){y.classList.toggle('on',y===b)});bar.hidden=view!=='3d';box.classList.toggle('lg3',view==='3d');render()};
    bar.onclick=function(e){var b=e.target.closest('button');if(!b)return;var a=+b.getAttribute('data-a');if(a===0)go(0);else step(-a)};
    box.addEventListener('pointerdown',function(e){if(view!=='3d'||e.target.closest('.lg-sw,.lg-3b,button'))return;drag={x:e.clientX,a:ang};try{box.setPointerCapture(e.pointerId)}catch(_){}e.preventDefault()});
    box.addEventListener('pointermove',function(e){if(!drag)return;ang=drag.a-(e.clientX-drag.x)*0.45;render()});
    box.addEventListener('pointerup',function(){drag=null});box.addEventListener('pointercancel',function(){drag=null});
  })}

  function closeD(){if(D)D.classList.remove('on');document.body.classList.remove('lg-open')}
document.addEventListener('keydown',function(e){if(e.key==='Escape')closeD()});
function draw(){var root=$('lmain');if(!root)return;if(st.tab==='cat'&&window.AISLIB&&AISLIB.gender&&!AISLIB.gender.get()&&!window.__gAsked){window.__gAsked=1;setTimeout(function(){AISLIB.gender.ask(function(g){st.type=g;draw()},{couple:true})},50)}var nv=$('lnav');if(nv)nv.style.display='none';root.innerHTML='';root.classList.add('lg');head(root);tabs(root);G=el('div','lg-grid');root.appendChild(G);grid()}
window.addEventListener('ais-libscope',function(){draw()});window.addEventListener('ais-gender',function(e){var g=e.detail&&e.detail.g;if(g&&st.type!==g){st.type=g;draw()}});window.addEventListener('ais-lib-changed',function(){loadCuts();draw()});loadCuts();
draw();
})();
