/* Colour picker (no dependency), Photoshop / Painter style:
   hue ring + inner triangle  OR  saturation/brightness square + hue bar, R/G/B sliders, HEX, eyedropper, old/new preview, harmonies, recent colours.
   AISColor.mount(el, {value:'#3b82f6', onChange:function(hex,{r,g,b}){}})  -> {set(hex,fire), get()} */
(function(){
if(window.AISColor)return;
var css=document.createElement('style');css.textContent=
'.aisc{--ac:#6d5df6;display:flex;flex-wrap:wrap;gap:14px 18px;align-items:flex-start;font:600 12px/1.2 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink,#1f1b3a);letter-spacing:.01em}'+
'.aisc-sv,.aisc-wh{position:relative;width:220px;touch-action:none;cursor:crosshair;user-select:none}'+
'.aisc-sv{height:160px;border-radius:12px;overflow:hidden;box-shadow:0 1px 2px rgba(0,0,0,.18),0 6px 16px rgba(20,16,50,.14),inset 0 0 0 1px rgba(0,0,0,.12)}'+
'.aisc-sv canvas{width:100%;height:100%;display:block}'+
'.aisc-pick{display:flex;flex-direction:column;gap:12px;width:220px;flex:none}.aisc-wh{height:220px}.aisc-wh canvas{width:220px;height:220px;display:block;filter:drop-shadow(0 6px 14px rgba(20,16,50,.22))}'+
'.aisc-dot,.aisc-hd{position:absolute;width:16px;height:16px;margin:-8px 0 0 -8px;border-radius:50%;border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.55),0 2px 6px rgba(0,0,0,.45);pointer-events:none}'+
'.aisc-hue{position:relative;width:220px;height:14px;border-radius:8px;cursor:pointer;touch-action:none;background:linear-gradient(90deg,#f00,#ff0 17%,#0f0 33%,#0ff 50%,#00f 67%,#f0f 83%,#f00);box-shadow:0 1px 2px rgba(0,0,0,.18),inset 0 0 0 1px rgba(0,0,0,.14)}'+
'.aisc-hk{position:absolute;top:-3px;width:10px;height:20px;margin-left:-5px;border-radius:6px;background:#fff;box-shadow:0 0 0 1px rgba(0,0,0,.55),0 2px 6px rgba(0,0,0,.4);pointer-events:none}'+
'.aisc-wh[hidden],.aisc-sv[hidden],.aisc-hue[hidden]{display:none}'+
'.aisc-side{flex:1 1 170px;display:flex;flex-direction:column;gap:10px;min-width:0}'+
'.aisc-top{display:flex;gap:10px;align-items:center}'+
'.aisc-prev{display:flex;width:64px;height:40px;border-radius:10px;overflow:hidden;box-shadow:0 1px 2px rgba(0,0,0,.2),inset 0 0 0 1px rgba(0,0,0,.16);flex:none}.aisc-prev i{flex:1;cursor:pointer}.aisc-prev i+i{box-shadow:-1px 0 0 rgba(255,255,255,.55)}'+
'.aisc-prevl{display:flex;flex-direction:column;gap:5px;font-size:10.5px;font-weight:600}.aisc-prevl>span{opacity:.6}'+
'.aisc-seg{display:inline-flex;background:var(--chip,#efecf8);border-radius:999px;padding:3px;gap:2px}.aisc-seg button{white-space:nowrap;border:0;background:transparent;color:inherit;border-radius:999px;padding:5px 11px;font:600 11.5px system-ui,sans-serif;cursor:pointer;opacity:.7;transition:all .15s}.aisc-seg button.on{background:#fff;color:#1f1b3a;opacity:1;box-shadow:0 1px 3px rgba(0,0,0,.2)}'+
'.aisc-r{display:grid;grid-template-columns:12px 1fr 44px;align-items:center;gap:8px}'+
'.aisc-r input[type=range]{-webkit-appearance:none;appearance:none;height:8px;border-radius:5px;outline:none;margin:0;width:100%;box-shadow:inset 0 0 0 1px rgba(0,0,0,.14)}'+
'.aisc-r input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:14px;height:14px;border-radius:50%;background:#fff;border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.5),0 1px 4px rgba(0,0,0,.4);cursor:pointer}'+
'.aisc-r input[type=range]::-moz-range-thumb{width:10px;height:10px;border-radius:50%;background:#fff;border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.5);cursor:pointer}'+
'.aisc input[type=number],.aisc input[type=text]{box-sizing:border-box;border:1px solid var(--line,#d9d6e6);border-radius:8px;padding:5px 6px;font:600 12px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--paper,#fff);color:inherit;text-align:center;-moz-appearance:textfield;transition:border-color .15s,box-shadow .15s}'+
'.aisc input[type=number]::-webkit-inner-spin-button{display:none}.aisc input:focus{outline:none;border-color:var(--ac);box-shadow:0 0 0 3px rgba(109,93,246,.18)}'+
'.aisc-r input[type=number]{width:44px}'+
'.aisc-hex{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:8px}.aisc-hex span{opacity:.6;font-size:11px}.aisc-hex input{width:100%;text-transform:uppercase;letter-spacing:.06em}'+
'.aisc-btn{white-space:nowrap;border:1px solid var(--line,#d9d6e6);background:var(--chip,#efecf8);color:inherit;border-radius:999px;padding:5px 11px;font:600 11.5px system-ui,sans-serif;cursor:pointer;transition:background .15s}.aisc-btn:hover{background:var(--paper,#fff)}'+
'.aisc-row{flex:1 1 100%;display:flex;flex-wrap:wrap;gap:6px;align-items:center}.aisc-row b{font-size:10.5px;font-weight:700;opacity:.55;margin-right:2px;min-width:40px;letter-spacing:.04em}'+
'.aisc-row i{width:24px;height:24px;border-radius:8px;cursor:pointer;box-shadow:inset 0 0 0 1px rgba(0,0,0,.18);transition:transform .12s,box-shadow .12s}.aisc-row i:hover{transform:translateY(-2px) scale(1.08);box-shadow:inset 0 0 0 1px rgba(0,0,0,.18),0 4px 10px rgba(0,0,0,.25)}';
document.head.appendChild(css);
function clamp(v,a,b){return Math.max(a,Math.min(b,v))}
function hsv2rgb(h,s,v){var f=function(n){var k=(n+h/60)%6;return v-v*s*Math.max(0,Math.min(k,4-k,1))};return[Math.round(f(5)*255),Math.round(f(3)*255),Math.round(f(1)*255)]}
function rgb2hsv(r,g,b){r/=255;g/=255;b/=255;var mx=Math.max(r,g,b),mn=Math.min(r,g,b),d=mx-mn,h=0;if(d){if(mx===r)h=((g-b)/d)%6;else if(mx===g)h=(b-r)/d+2;else h=(r-g)/d+4;h*=60;if(h<0)h+=360}return[h,mx?d/mx:0,mx]}
function toHex(r,g,b){return'#'+[r,g,b].map(function(x){return('0'+clamp(Math.round(x),0,255).toString(16)).slice(-2)}).join('')}
function parse(h){h=String(h||'').trim().replace(/^#/,'');if(/^[0-9a-f]{3}$/i.test(h))h=h.replace(/./g,'$&$&');if(!/^[0-9a-f]{6}$/i.test(h))return null;return[parseInt(h.slice(0,2),16),parseInt(h.slice(2,4),16),parseInt(h.slice(4,6),16)]}
function recent(){try{return JSON.parse(localStorage.getItem('ais_recent_colors')||'[]')}catch(e){return[]}}
function pushRecent(hex){try{var a=recent().filter(function(x){return x!==hex});a.unshift(hex);localStorage.setItem('ais_recent_colors',JSON.stringify(a.slice(0,14)))}catch(e){}}
window.AISColor={mount:function(el,o){o=o||{};var rgb=parse(o.value)||[59,130,246],orig=toHex(rgb[0],rgb[1],rgb[2]),hsv=rgb2hsv(rgb[0],rgb[1],rgb[2]);
var CH=['R','G','B'];
el.innerHTML='<div class="aisc"><div class="aisc-pick"><div class="aisc-sv"><canvas width="220" height="160"></canvas><div class="aisc-dot"></div></div>'+
'<div class="aisc-wh" hidden><canvas width="220" height="220"></canvas><div class="aisc-dot"></div><div class="aisc-hd"></div></div>'+
'<div class="aisc-hue"><div class="aisc-hk"></div></div></div>'+
'<div class="aisc-side"><div class="aisc-top"><div class="aisc-prev"><i data-o title="이전 색"></i><i data-n title="현재 색"></i></div><div class="aisc-prevl"><span>이전 · 현재</span><div class="aisc-seg"><button type="button" data-m="sq">사각형</button><button type="button" data-m="wh">색상환</button></div></div></div>'+
CH.map(function(c,i){return'<div class="aisc-r"><span>'+c+'</span><input type="range" min="0" max="255" data-k="'+i+'"><input type="number" min="0" max="255" data-k="'+i+'"></div>'}).join('')+
'<label class="aisc-hex"><span>HEX</span><input type="text" maxlength="7" data-k="hex" spellcheck="false"></label>'+
'<button type="button" class="aisc-btn aisc-eye" hidden>화면에서 색 집기 (스포이드)</button></div>'+
'<div class="aisc-row aisc-har"></div><div class="aisc-row aisc-rec"></div></div>';
var sv=el.querySelector('.aisc-sv'),cv=sv.querySelector('canvas'),ctx=cv.getContext('2d'),dot=sv.querySelector('.aisc-dot'),hue=el.querySelector('.aisc-hue'),hk=el.querySelector('.aisc-hk'),
 wh=el.querySelector('.aisc-wh'),wc=wh.querySelector('canvas'),wx=wc.getContext('2d'),wdot=wh.querySelector('.aisc-dot'),hd=wh.querySelector('.aisc-hd'),
 pvo=el.querySelector('.aisc-prev [data-o]'),pvn=el.querySelector('.aisc-prev [data-n]'),ins=el.querySelectorAll('input[data-k]'),rec=el.querySelector('.aisc-rec'),har=el.querySelector('.aisc-har'),eye=el.querySelector('.aisc-eye'),segb=el.querySelectorAll('.aisc-seg button'),rngs=el.querySelectorAll('input[type=range]');
var mode='sq';try{mode=localStorage.getItem('ais_color_mode')==='wh'?'wh':'sq'}catch(e){}
var CX=110,CY=110,RO=108,RI=84,RT=77,RAD=Math.PI/180;
function V(d){return[CX+RT*Math.cos(d*RAD),CY+RT*Math.sin(d*RAD)]}
var TP=V(-90),TW=V(150),TK=V(30);
function bary(x,y){var d=(TW[1]-TK[1])*(TP[0]-TK[0])+(TK[0]-TW[0])*(TP[1]-TK[1]);var a=((TW[1]-TK[1])*(x-TK[0])+(TK[0]-TW[0])*(y-TK[1]))/d;var b=((TK[1]-TP[1])*(x-TK[0])+(TP[0]-TK[0])*(y-TK[1]))/d;return[a,b,1-a-b]}
function drawWheel(){var id=wx.createImageData(220,220),dd=id.data,pr=hsv2rgb(hsv[0],1,1);for(var y=0;y<220;y++)for(var x=0;x<220;x++){var dx=x+.5-CX,dy=y+.5-CY,r=Math.sqrt(dx*dx+dy*dy),i=(y*220+x)*4,c=null,al=255;
if(r<=RO&&r>=RI){c=hsv2rgb(((Math.atan2(dy,dx)/RAD+90)%360+360)%360,1,1);if(r>RO-1)al=Math.round(255*(RO-r+1));else if(r<RI+1)al=Math.round(255*(r-RI+1))}
else{var q=bary(x+.5,y+.5);if(q[0]>=-.012&&q[1]>=-.012&&q[2]>=-.012){c=[q[0]*pr[0]+q[1]*255,q[0]*pr[1]+q[1]*255,q[0]*pr[2]+q[1]*255];var e=Math.min(q[0],q[1],q[2]);if(e<.012)al=Math.round(255*clamp(e/.012+1,0,1))}}
if(c){dd[i]=c[0];dd[i+1]=c[1];dd[i+2]=c[2];dd[i+3]=al}}wx.putImageData(id,0,0);
var a=hsv[1]*hsv[2],b=(1-hsv[1])*hsv[2],k=1-hsv[2];wdot.style.left=(a*TP[0]+b*TW[0]+k*TK[0])+'px';wdot.style.top=(a*TP[1]+b*TW[1]+k*TK[1])+'px';var an=(hsv[0]-90)*RAD,rm=(RO+RI)/2;hd.style.left=(CX+rm*Math.cos(an))+'px';hd.style.top=(CY+rm*Math.sin(an))+'px'}
function drawSV(){var g=ctx.createLinearGradient(0,0,220,0);g.addColorStop(0,'#fff');g.addColorStop(1,'hsl('+Math.round(hsv[0])+',100%,50%)');ctx.fillStyle=g;ctx.fillRect(0,0,220,160);var k=ctx.createLinearGradient(0,0,0,160);k.addColorStop(0,'rgba(0,0,0,0)');k.addColorStop(1,'#000');ctx.fillStyle=k;ctx.fillRect(0,0,220,160)}
function harm(){har.innerHTML='<b>조화</b>';[['보색',180],['유사색 -',-30],['유사색 +',30],['삼각 -',-120],['삼각 +',120]].forEach(function(p){var c=hsv2rgb(((hsv[0]+p[1])%360+360)%360,hsv[1],hsv[2]),h=toHex(c[0],c[1],c[2]),i=document.createElement('i');i.style.background=h;i.title=p[0]+'  '+h;i.onclick=function(){api.set(h,true)};har.appendChild(i)})}
function paint(fromInput){rgb=hsv2rgb(hsv[0],hsv[1],hsv[2]);var hx=toHex(rgb[0],rgb[1],rgb[2]);
if(mode==='wh')drawWheel();else{drawSV();dot.style.left=(hsv[1]*100)+'%';dot.style.top=((1-hsv[2])*100)+'%';hk.style.left=(hsv[0]/360*100)+'%'}
pvo.style.background=orig;pvn.style.background=hx;
[].forEach.call(ins,function(i){if(i===fromInput)return;var k=i.getAttribute('data-k');i.value=k==='hex'?hx.toUpperCase():rgb[+k]});
[].forEach.call(rngs,function(r){var k=+r.getAttribute('data-k'),a=rgb.slice(),b=rgb.slice();a[k]=0;b[k]=255;r.style.background='linear-gradient(90deg,'+toHex(a[0],a[1],a[2])+','+toHex(b[0],b[1],b[2])+')'});
return hx}
function emit(){var hx=paint();harm();if(o.onChange)o.onChange(hx,{r:rgb[0],g:rgb[1],b:rgb[2]})}
function applyMode(){var w=mode==='wh';wh.hidden=!w;sv.hidden=w;hue.hidden=w;[].forEach.call(segb,function(b){b.classList.toggle('on',b.getAttribute('data-m')===mode)});paint();harm()}
function drag(node,fn){var on=false;node.addEventListener('pointerdown',function(e){on=true;try{node.setPointerCapture(e.pointerId)}catch(_){}fn(e);e.preventDefault()});node.addEventListener('pointermove',function(e){if(on)fn(e)});['pointerup','pointercancel'].forEach(function(n){node.addEventListener(n,function(){if(on){on=false;pushRecent(toHex(rgb[0],rgb[1],rgb[2]));drawRec()}})})}
var wmode=null;
drag(wh,function(e){var b=wh.getBoundingClientRect(),x=(e.clientX-b.left)*220/b.width,y=(e.clientY-b.top)*220/b.height,dx=x-CX,dy=y-CY,r=Math.sqrt(dx*dx+dy*dy);if(e.type==='pointerdown')wmode=r>=RI-4?'h':'s';
if(wmode==='h'){hsv[0]=((Math.atan2(dy,dx)/RAD+90)%360+360)%360;emit()}else{var q=bary(x,y);var a=Math.max(0,q[0]),bb=Math.max(0,q[1]),k=Math.max(0,q[2]),t=a+bb+k||1;a/=t;bb/=t;k/=t;var v=1-k;hsv[2]=clamp(v,0,1);hsv[1]=v>0.0001?clamp(a/v,0,1):0;emit()}});
drag(sv,function(e){var b=sv.getBoundingClientRect();hsv[1]=clamp((e.clientX-b.left)/b.width,0,1);hsv[2]=1-clamp((e.clientY-b.top)/b.height,0,1);emit()});
drag(hue,function(e){var b=hue.getBoundingClientRect();hsv[0]=clamp((e.clientX-b.left)/b.width,0,1)*359.999;emit()});
[].forEach.call(segb,function(b){b.onclick=function(){mode=b.getAttribute('data-m');try{localStorage.setItem('ais_color_mode',mode)}catch(e){}applyMode()}});
[].forEach.call(ins,function(i){i.addEventListener('input',function(){var k=i.getAttribute('data-k'),c;if(k==='hex'){c=parse(i.value);if(!c)return}else{var r2=rgb.slice();r2[+k]=clamp(parseInt(i.value||'0',10)||0,0,255);c=r2}hsv=rgb2hsv(c[0],c[1],c[2]);rgb=c;var hx=paint(i);harm();if(o.onChange)o.onChange(hx,{r:c[0],g:c[1],b:c[2]})});i.addEventListener('change',function(){pushRecent(toHex(rgb[0],rgb[1],rgb[2]));drawRec();paint()})});
pvo.onclick=function(){api.set(orig,true)};
function drawRec(){rec.innerHTML='<b>최근</b>';recent().forEach(function(h){var i=document.createElement('i');i.style.background=h;i.title=h;i.onclick=function(){api.set(h,true)};rec.appendChild(i)})}
if(window.EyeDropper){eye.hidden=false;eye.onclick=function(){new EyeDropper().open().then(function(r){api.set(r.sRGBHex,true)}).catch(function(){})}}
var api={set:function(h,fire){var c=parse(h);if(!c)return;rgb=c;hsv=rgb2hsv(c[0],c[1],c[2]);var hx=paint();harm();if(fire){pushRecent(hx);drawRec();if(o.onChange)o.onChange(hx,{r:c[0],g:c[1],b:c[2]})}},get:function(){return toHex(rgb[0],rgb[1],rgb[2])}};
applyMode();drawRec();return api}}
window.AIS_COLOR_PICK=function(anchor,hex,cb){
var old=document.getElementById('aisc-pop-fl');if(old)old.remove();
var pop=document.createElement('div');pop.id='aisc-pop-fl';
pop.style.cssText='position:fixed;z-index:99999;background:var(--paper,#fff);border:1px solid var(--line,#ddd);border-radius:14px;box-shadow:0 18px 50px rgba(20,10,60,.28);padding:12px;width:260px';
document.body.appendChild(pop);
var host=document.createElement('div');pop.appendChild(host);
AISColor.mount(host,{value:hex,onChange:function(h){cb&&cb(h)}});
var r=anchor.getBoundingClientRect(),w=268,h=pop.offsetHeight||340;
var x=Math.min(Math.max(8,r.left-w-10),innerWidth-w-8);if(r.left-w-10<8)x=Math.min(r.right+10,innerWidth-w-8);
var y=Math.min(Math.max(8,r.top-40),innerHeight-h-8);
pop.style.left=x+'px';pop.style.top=y+'px';
function off(e){if(!pop.contains(e.target)&&e.target!==anchor&&!anchor.contains(e.target)){pop.remove();document.removeEventListener('mousedown',off,true)}}
setTimeout(function(){document.addEventListener('mousedown',off,true)},0);
return pop};
})();
