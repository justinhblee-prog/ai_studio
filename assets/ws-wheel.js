/* ??/?? ?? ??(try-on??????????): ?? ?? = Ctrl(?)+?, ?? ?? = ??. ? ???? ?? ?/+ ??? ?? ?? ??? ??. 3D ????? 3D ???? ? ???. */
(function(){function __wzOk(e){var t=e.target;if(!t||!t.closest)return true;if(t.closest('button,a,input,select,textarea,label,.fn-lft,.sd-dock,.fs-r,.fs-pan,.fs-strip,.fs-cand,.mb-l,.mb-r,[class*="pick"],[class*="picker"],.pk-pan,.pk-r,.sd-modes'))return false;for(var x=t;x&&x!==document.body;x=x.parentElement){var cs=getComputedStyle(x);if((cs.overflowY==='auto'||cs.overflowY==='scroll')&&x.scrollHeight>x.clientHeight+1&&!/tz-frame|dst-img|mb-stage|ch-frame/.test(x.className||''))return false}return true}var STAGE='.tz-frame,#stage,#vstage,.ch-frame';var last=0;
function btn(sign){var q=sign>0?['.ch-zoom button[data-z="+"]','#zin','.wsz-bar button[data-z="+"]']:['.ch-zoom button[data-z="-"]','#zout','.wsz-bar button[data-z="-"]'];
for(var i=0;i<q.length;i++){var b=document.querySelector(q[i]);if(b)return b}return null}
addEventListener('wheel',function(e){var t=e.target&&e.target.closest&&e.target.closest(STAGE);if(!t)return;if(!__wzOk(e))return;
var full=document.body.classList.contains('ws-full');if(!(e.ctrlKey||e.metaKey||full))return;
var b=btn(e.deltaY<0?1:-1);if(!b)return;e.preventDefault();e.stopImmediatePropagation();var n=Date.now();if(n-last<70)return;last=n;b.click()},{passive:false,capture:true})})();
