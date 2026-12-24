/* AI CREATOR STUDIO — 공통 라벤더 셸 (모든 작업실 페이지)
   사이드바·상단바 마크업은 각 페이지에 정적으로 들어 있고, 여기서는 로그인한 계정 표시만 맞춘다.
   장식용 검색창·알림 종·프로필 팝업은 실제 기능이 없어 정리했고, 상단바에는 언어 전환과 계정 링크만 둔다. */
(function(){
  'use strict';
  var KO=(document.documentElement.lang||'ko')==='ko';
  var $=function(id){return document.getElementById(id)};
  var PERSON='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="3.5"/><path d="M5 20c.8-3.6 3.4-5.4 7-5.4s6.2 1.8 7 5.4"/></svg>';
  function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
  function session(){
    try{ return (window.AIS&&AIS.session)?AIS.session():null; }catch(e){ return null; }
  }
  function fill(){
    var a=$('lvAccount'), av=$('lvAvatar'), nm=$('lvAccountName');
    if(!a) return;
    var se=session();
    if(se){
      var name=(se.name||(se.user&&se.user.name)||se.email||'').trim();
      var initial=name?name.charAt(0):'';
      if(av) av.innerHTML=initial?esc(initial):PERSON;
      if(nm) nm.textContent=name||(KO?'내 계정':'My account');
      a.href='account.html';
      a.title=KO?'내 계정 · 사용량':'Account & usage';
    } else {
      if(av) av.innerHTML=PERSON;
      if(nm) nm.textContent=KO?'로그인':'Sign in';
      a.href='login.html';
      a.title=KO?'로그인':'Sign in';
    }
  }
  fill();
  window.addEventListener('ais:session',function(){ setTimeout(fill,30); });
  window.addEventListener('storage',function(){ fill(); });
  window.addEventListener('pageshow',function(){ fill(); });
})();
