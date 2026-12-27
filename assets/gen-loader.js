/* 생성 중 연출(썸네일 날아오기·경과/예상 시간): AIS.run 작업별 설정 */
(function(){
if(window.__genLoader)return;window.__genLoader=1;
var l=document.createElement('link');l.rel='stylesheet';l.href=(document.currentScript&&document.currentScript.src||'').replace(/gen-loader\.js.*$/,'gen-loader.css')||'../assets/gen-loader.css';document.head.appendChild(l);
function u(a){return a.map(function(x){return x}) }
var CFG={
 'character-scene':{stage:'#stage',eta:45,steps:[[0,'준비하는 중','캐릭터와 장면을 읽고 있어요'],[8,'캐릭터 구성','선택한 모델·소품·배경을 배치해요'],[22,'장면 합성','빛과 그림자를 맞춰요'],[38,'마무리 보정','색과 경계를 다듬는 중이에요'],[70,'조금만 더 기다려 주세요','엔진을 바꾸느라 다소 오래 걸려요']],
  src:function(){var o=[];try{var s=window.__csSel||{};Object.keys(s).forEach(function(k){(s[k]||[]).forEach(function(id){var x=AISLIB.get(id);if(x&&(x.src||x.full))o.push(x.src||x.full)})})}catch(e){}return o}},
 'video-generate':{stage:'#vstage',eta:60,steps:[[0,'준비하는 중','이미지를 읽고 있어요'],[10,'움직임 만들기','카메라 움직임을 입히는 중이에요'],[30,'프레임 합성','장면을 이어 붙여요'],[50,'마무리 인코딩','영상 파일로 묶는 중이에요'],[90,'조금만 더 기다려 주세요','엔진을 바꾸느라 다소 오래 걸려요']],
  src:function(){return [].map.call(document.querySelectorAll('#clips .vcl img'),function(i){return i.src})}},
 '3d-generate':{stage:'#stage3',eta:50,steps:[[0,'사진 분석 중','사진 속 인물과 옷을 읽고 있어요'],[10,'형태 추정','앞·뒤·옆 모양을 추정해요'],[28,'3D 모델 생성','입체 형태를 만드는 중이에요'],[45,'질감 입히기','색과 질감을 다듬어요'],[80,'조금만 더 기다려 주세요','엔진을 바꾸느라 다소 오래 걸려요']],
  src:function(){return []}}
};
var ov=null,iv=null,t0=0,cfg=null;
function fly(st,ov){var srcs=(cfg.src()||[]).slice(0,6);if(!srcs.length||!ov.animate)return;var sr0=st.getBoundingClientRect();var imgs=srcs.map(function(u,i){return {src:u,getBoundingClientRect:function(){return {left:sr0.left+28,top:sr0.top+60+i*74,width:64,height:64}}}});
var sr=st.getBoundingClientRect(),tx=sr.width/2,ty=sr.height*.46;
var layer=document.createElement('div');layer.className='tl-fly';ov.appendChild(layer);
var ring=document.createElement('div');ring.className='tl-worn';ring.style.left=tx+'px';ring.style.top=ty+'px';layer.appendChild(ring);
function one(im,i){var r=im.getBoundingClientRect();var f=document.createElement('img');f.src=im.src;f.alt='';f.className='tl-fi';var x0=r.left-sr.left+r.width/2,y0=r.top-sr.top+r.height/2;f.style.left=x0+'px';f.style.top=y0+'px';layer.appendChild(f);
var dx=tx-x0+(i%2?18:-18),dy=ty-y0+(i-2)*22;
f.animate([{transform:'translate(-50%,-50%) scale(1) rotate(0)',opacity:0},{opacity:1,offset:.12},{transform:'translate(calc(-50% + '+dx*.55+'px),calc(-50% + '+(dy*.55-60)+'px)) scale(1.12) rotate('+(i%2?8:-8)+'deg)',opacity:1,offset:.5},{transform:'translate(calc(-50% + '+dx+'px),calc(-50% + '+dy+'px)) scale(.28) rotate(0)',opacity:0}],{duration:1900,delay:i*520,easing:'cubic-bezier(.45,.05,.3,1)',iterations:Infinity,endDelay:Math.max(0,(imgs.length*520-1900)+900)});
ring.animate([{transform:'translate(-50%,-50%) scale(.3)',opacity:0},{opacity:.9,offset:.25},{transform:'translate(-50%,-50%) scale(1.5)',opacity:0}],{duration:900,delay:i*520+1500,iterations:Infinity,endDelay:Math.max(0,imgs.length*520-900)})}
imgs.forEach(one)}
function start(c){stop(true);cfg=c;var st=document.querySelector(c.stage);if(!st)return;if(getComputedStyle(st).position==='static')st.style.position='relative';ov=document.createElement('div');ov.className='tl-ov';ov.setAttribute('role','status');ov.setAttribute('aria-live','polite');
ov.innerHTML='<div class="tl-card"><div class="tl-ring"><svg viewBox="0 0 56 56"><defs><linearGradient id="tlg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7c5cff"/><stop offset="1" stop-color="#22d3ee"/></linearGradient></defs><circle class="bg" cx="28" cy="28" r="25"/><circle class="fg" cx="28" cy="28" r="25"/></svg><b>0%</b></div><div class="tl-step"></div><div class="tl-sub"></div><div class="tl-dots"><i></i><i></i><i></i></div><div class="tl-time"><div><small>경과</small><b class="tl-el">00:00</b></div><div class="tl-bar"><i></i></div><div><small>예상 남은 시간</small><b class="tl-eta">약 '+c.eta+'초</b></div></div></div>';
document.body.classList.add('tl-on');st.appendChild(ov);fly(st,ov);t0=Date.now();var si=-1,ST=c.steps;
function tick(){if(!ov)return;var s=(Date.now()-t0)/1000,p=Math.min(94,100*(1-Math.exp(-s/(c.eta*.65))));var fg=ov.querySelector('.fg');fg.style.strokeDashoffset=String(157*(1-p/100));ov.querySelector('.tl-ring b').textContent=Math.round(p)+'%';var m=Math.floor(s/60),ss=Math.floor(s%60);ov.querySelector('.tl-el').textContent=(m<10?'0':'')+m+':'+(ss<10?'0':'')+ss;var rem=Math.round(c.eta-s);ov.querySelector('.tl-eta').textContent=rem>5?'약 '+rem+'초':'곧 완료';ov.querySelector('.tl-bar i').style.width=p+'%';var k=0;for(var i=0;i<ST.length;i++)if(s>=ST[i][0])k=i;if(k!==si){si=k;var e=ov.querySelector('.tl-step');e.textContent=ST[k][1];e.style.animation='none';void e.offsetWidth;e.style.animation='';ov.querySelector('.tl-sub').textContent=ST[k][2]}}
tick();iv=setInterval(tick,500)}
function stop(now){document.body.classList.remove('tl-on');if(iv){clearInterval(iv);iv=null}if(!ov)return;var o=ov;ov=null;if(now){o.remove();return}var fg=o.querySelector('.fg');if(fg)fg.style.strokeDashoffset='0';var b=o.querySelector('.tl-ring b');if(b)b.textContent='100%';var s=o.querySelector('.tl-step');if(s)s.textContent='완료';o.classList.add('out');setTimeout(function(){o.remove()},520)}
window.__genStart=function(t){if(CFG[t])start(CFG[t])};window.__genStop=stop;
function wrap(){if(!window.AIS||!AIS.run||AIS.__gl)return setTimeout(wrap,300);AIS.__gl=1;var r0=AIS.run;AIS.run=function(t){if(!CFG[t])return r0.apply(AIS,arguments);start(CFG[t]);var pr;try{pr=r0.apply(AIS,arguments)}catch(e){stop(true);throw e}Promise.resolve(pr).then(function(){stop()},function(){stop(true)});return pr}}
wrap()})();
