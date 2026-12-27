/* ??/??(??, ?? ???? ???): ?/+/?? ?? + Ctrl+? + ??? ??. ?? ?? ??? ?? ???? ???. */
(function(){function boot(){var st=document.getElementById('vstage');if(!st||document.querySelector('.ch-zoom,#zin,.wsz-bar'))return false;var c=st.querySelector('canvas,video,img');if(!c)return false;
var z=1,px=0,py=0;st.style.overflow='hidden';c.style.transformOrigin='center center';c.style.transition='transform .12s';
var EN=/^\/en\//.test(location.pathname)||document.documentElement.lang==='en';var bar=document.createElement('div');bar.className='wsz-bar';bar.innerHTML='<button type="button" data-z="-" aria-label="'+(EN?'Zoom out':'\uCD95\uC18C')+'">\u2212</button><span>100%</span><button type="button" data-z="+" aria-label="'+(EN?'Zoom in':'\uD655\uB300')+'">+</button><button type="button" data-z="0">'+(EN?'Fit':'\uB9DE\uCDA4')+'</button>';
var css=document.createElement('style');css.textContent='.wsz-bar{position:absolute;right:10px;top:10px;z-index:30;display:flex;gap:6px;align-items:center;background:#1f1b3a;color:#fff;border-radius:999px;padding:4px 8px;font:600 13px system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.3)}.wsz-bar button{border:0;background:transparent;color:#fff;font:inherit;padding:6px 10px;cursor:pointer;border-radius:999px}.wsz-bar button:hover{background:rgba(255,255,255,.18)}.wsz-bar span{min-width:44px;text-align:center}';
document.head.appendChild(css);if(getComputedStyle(st).position==='static')st.style.position='relative';st.appendChild(bar);
['pointerdown','dblclick'].forEach(function(n){bar.addEventListener(n,function(e){e.stopPropagation()})});
function ap(){if(z<=1){px=0;py=0}c.style.transform='translate('+px+'px,'+py+'px) scale('+z+')';bar.querySelector('span').textContent=Math.round(z*100)+'%';st.style.cursor=z>1?'grab':''}
function set(n){z=Math.max(1,Math.min(6,n));ap()}
bar.onclick=function(e){var d=e.target.getAttribute&&e.target.getAttribute('data-z');if(d==='+')set(z*1.25);else if(d==='-')set(z/1.25);else if(d==='0'){z=1;ap()}};
st.addEventListener('wheel',function(e){if(!(e.ctrlKey||e.metaKey))for(var t=e.target;t&&t!==st;t=t.parentNode){if(t.scrollHeight>t.clientHeight+1&&/auto|scroll/.test(getComputedStyle(t).overflowY))return}
e.preventDefault();set(z*(e.deltaY<0?1.1:1/1.1))},{passive:false});
var dr=null;st.addEventListener('pointerdown',function(e){if(z<=1)return;dr={x:e.clientX-px,y:e.clientY-py};try{st.setPointerCapture(e.pointerId)}catch(_){}});
st.addEventListener('pointermove',function(e){if(!dr)return;px=e.clientX-dr.x;py=e.clientY-dr.y;ap()});
['pointerup','pointercancel'].forEach(function(n){st.addEventListener(n,function(){dr=null})});
ap();return true}
var n=0,iv=setInterval(function(){if(boot()||++n>40)clearInterval(iv)},250)})();
