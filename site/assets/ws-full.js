/* ?? ?? ?? ??(??): ???????? ??? ???? ?? ????. try-on ???? ?? ??? ?? ???. */
(function(){if(document.getElementById('ws-full-js'))return;
var st=document.createElement('style');st.textContent='.wsf-btn{position:fixed;left:16px;bottom:92px;z-index:9990;border:0;border-radius:999px;padding:8px 16px;background:#1f1b3a;color:#fff;font:600 13px system-ui,sans-serif;cursor:pointer;box-shadow:0 4px 16px rgba(0,0,0,.3);opacity:.85}.wsf-btn:hover{opacity:1}.wsf-btn.in{position:absolute;left:auto;right:12px;top:12px;bottom:auto;z-index:50}body.ws-full header.nav,body.ws-full .pvband,body.ws-full footer,body.ws-full .ws-crumb,body.ws-full .page-head{display:none!important}body.ws-full{--nav-h:0px}';
document.head.appendChild(st);
function fit(){try{window.scrollTo(0,0);window.dispatchEvent(new Event('resize'))}catch(e){}}
var b;function lbl(){b.textContent=document.body.classList.contains('ws-full')?'\u21A9 \uC6D0\uB798 \uD654\uBA74 (Esc)':'\u26F6 \uC804\uCCB4 \uD654\uBA74'}
function set(on){document.body.classList.toggle('ws-full',on);try{sessionStorage.setItem('ais_ws_full',on?'1':'0')}catch(e){}lbl();try{if(on&&document.documentElement.requestFullscreen&&!document.fullscreenElement)document.documentElement.requestFullscreen().catch(function(){});if(!on&&document.fullscreenElement)document.exitFullscreen().catch(function(){})}catch(e){}[60,400,1000].forEach(function(t){setTimeout(fit,t)})}
function host(){return document.getElementById('stage')||document.getElementById('vstage')||document.getElementById('stage3')}
function init(){if(document.querySelector('.ws-fsb')||document.querySelector('.wsf-btn'))return true;var h=host();if(!h&&++tries<40){setTimeout(init,250);return false}b=document.createElement('button');b.type='button';b.className='wsf-btn';b.onclick=function(){set(!document.body.classList.contains('ws-full'))};if(h){if(getComputedStyle(h).position==='static')h.style.position='relative';b.classList.add('in');if(h.id==='stage3')b.style.top='68px';h.appendChild(b)}else document.body.appendChild(b);lbl();return true}var tries=0;try{if(sessionStorage.getItem('ais_ws_full')==='1'){document.body.classList.add('ws-full');var re=function(){try{if(document.body.classList.contains('ws-full')&&!document.fullscreenElement&&document.documentElement.requestFullscreen)document.documentElement.requestFullscreen().catch(function(){})}catch(e){}removeEventListener('pointerdown',re,true);removeEventListener('keydown',re,true)};addEventListener('pointerdown',re,true);addEventListener('keydown',re,true);setTimeout(function(){if(b)lbl();fit()},300)}}catch(e){}
/* ??(??? ????? ????)? ???? ??? ?? ??? ? ?? ?? ??: ?? ? ??? ???? ??? ???? ??? */
['pointerdown','pointerup','mousedown','mouseup','touchstart','touchend'].forEach(function(n){addEventListener(n,function(e){if(e.target&&e.target.closest&&e.target.closest('.wsf-btn'))e.stopPropagation()},true)});
addEventListener('keydown',function(e){if(e.key==='Escape'&&document.body.classList.contains('ws-full'))set(false)});
document.addEventListener('fullscreenchange',function(){if(!document.fullscreenElement&&document.body.classList.contains('ws-full')){document.body.classList.remove('ws-full');if(b)lbl();setTimeout(function(){try{sessionStorage.setItem('ais_ws_full','0')}catch(e){}},80);setTimeout(fit,60)}});
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init()})();



