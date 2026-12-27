/* AIS_API 실연결(라이브) — 3D 작업실 ↔ 서버 (답신 73 D-1)
   원칙(설계 창 지시): 화면 HTML은 고치지 않고, 화면이 부르는 함수 이름에 서버 구현을 끼운다.
   서버가 꺼져 있거나 설정이 없거나 로그인이 없거나 기능 플래그(RENDER3D_ENABLED)가 닫혀 있으면 **조용히 null** 을 돌려준다 → 호출한 쪽은 "지금 로컬 동작 그대로" 진행한다(오류 화면 금지).
   서버가 일부러 거절한 것(잘못된 값 422, 권한 없음 403→FORBIDDEN, 없음 404→NOT_FOUND 등)은 {code,message} 로 던진다.

   설정: AIS_LIVE.configure({ base:'https://api…', token:'…' | function(){return '…'}, workspaceId:'ws…' })
         (이 파일은 키·URL·비밀을 갖지 않는다. 부트스트랩이 넣는다. window.AIS_LIVE_CONFIG 가 있으면 첫 호출 때 읽는다.)
   제공 함수(전부 Promise):
     AIS_API.studio3d.poses()                       → [{id,label_ko,label_en}] | null           (M5, GET …/render3d-jobs/poses)
     AIS_API.studio3d.render({modelId|sex, garments:[kind|{kind}], pose, angles:[0,45,90,180,270], measurements?, bg?, renderer?='photo', look?:{skin,hair,top,bottom,top_pattern?,bottom_pattern?:'stripe'|'check'|'dot',pattern_colour?}, quality?, hairStyle?, topMode?, bottomMode?, fabric?})
                                                    → {job_id, images:[{angle,asset_id,url}], qc, ms} | null   (E-03 사진 렌더 job; url 은 이 브라우저의 blob 주소)
     AIS_API.studio3d.fitCheck({sex,kind,measurements?,nominal?}) → §15 응답 | null            (POST …/fit-check)
     AIS_API.studio3d.export({assetId, versionId?, format:'glb'}) → {blob,url,sha256,filename} | null   (§14 E-05)
     AIS_API.studio3d.bodyFromPhoto({assetId, sex?|modelId, heightCm?}) → {estimated:true, measurements:{height_cm,chest_cm,waist_cm,hips_cm}, warnings[], …} | null   (D-2, POST …/photo-body)
     AIS_API.studio3d.renderFromPhoto({assetId, sex, heightCm?, garments?, pose?, angles?}) → render() 결과 + {estimate} | null   (사진 → 치수·피부·머리·옷 색 추정 → 3D, 한 번에)
     AIS_API.tryon.couple({photo:assetId|File, rightsConfirmed?, slots:{a:[kind],b:[kind]}, match?, sexes?}) → {job_id,asset_id,url,qc,ms} | null   (D-3, POST …/couple-tryon; 지금은 own3d 모의: 사람 영역을 옷 입힌 마네킹으로 바꿈)
     AIS_API.tryon.create({modelItemId|modelUrl, garmentItemId|garmentUrl, category?, mode?, resolution?, outputFormat?, prompt?, edit?:{kind:'color'|'fabric'|'pattern',value}, wait?=true}) → {job_id,status,edit,output_url,url,error_code,ms} | null   (POST /v1/generation-jobs; edit 은 라이브러리 옷(garmentItemId)에만; 모의 제공자 한정)
     AIS_API.video.story({story, length:'auto'|6|10|15|30|60, sources:[assetId], aspect?, transitions?, captions?}) → {job_id,asset_id,url,cuts,mp4,ms} | null   (D-4, POST …/video/story → MP4)
     AIS_API.studio3d.saveToLibrary(images, {name?})→ [library item]                           (POST …/library/attach, kind=render)
     AIS_API.studio3d.toVideo({itemIds, aspect?, duration?, motion?}) → {job_id,status,…} | null (POST …/video-jobs, 라이브러리 항목 → 영상) */
(function(){
var CFG=null,STATE={up:null,checked:0};
var POLL_MS=700,POLL_MAX_MS=240000;
function cfg(){
  if(!CFG&&window.AIS_LIVE_CONFIG)CFG=normalize(window.AIS_LIVE_CONFIG);
  return CFG;
}
function normalize(c){
  if(!c||!c.base||!c.workspaceId)return null;
  return {base:String(c.base).replace(/\/+$/,''),token:c.token,workspaceId:String(c.workspaceId)};
}
function token(){var t=CFG&&CFG.token;return typeof t==='function'?t():t}
function wsUrl(path){return CFG.base+'/v1/workspaces/'+encodeURIComponent(CFG.workspaceId)+path}
function headers(extra){var h=extra||{};var t=token();if(t)h['Authorization']='Bearer '+t;return h}
function fail(code,message,status){var e={code:code,message:message||code};if(status)e.status=status;return e}
function detail(r,body){
  var d=body&&body.detail;
  if(d&&typeof d==='object'&&d.code)return fail(d.code,d.message,r.status);
  return fail(r.status===401||r.status===403?'FORBIDDEN':(r.status===404?'NOT_FOUND':(r.status===422?'INVALID':'SERVER')),typeof d==='string'?d:(d?JSON.stringify(d).slice(0,300):('HTTP '+r.status)),r.status);   /* 422 의 본문(필드별 오류)을 그대로 싣는다 */
}
/* 서버를 부를 수 없는 경우(설정 없음·꺼짐·플래그 닫힘)와 거절을 구분한다. */
async function call(method,url,body,opts){
  var init={method:method,headers:headers(body&&!(body instanceof FormData)?{'Content-Type':'application/json'}:{})};
  if(body)init.body=body instanceof FormData?body:JSON.stringify(body);
  var r;
  try{r=await fetch(url,init)}catch(e){STATE.up=false;return {unavailable:true,why:'NETWORK'}}
  STATE.up=true;
  if(opts&&opts.raw&&r.ok)return {ok:true,response:r};
  var j=null;try{j=await r.json()}catch(e){}
  if(r.ok)return {ok:true,json:j,response:r};
  if(r.status===409&&j&&j.detail&&j.detail.code==='RENDER3D_CLOSED')return {unavailable:true,why:'CLOSED'};
  if(r.status===401)return {unavailable:true,why:'NOSESSION',status:r.status};   // 로그인이 없으면 로컬로 대체. 403(권한 없음)·404(없는 것)는 서버의 진짜 답이라 던진다
  throw detail(r,j);
}
function ready(){return !!cfg()}
function sexOf(o){
  if(o.sex==='male'||o.sex==='female')return o.sex;
  var id=String(o.modelId||'');
  return /^(mf|cw|f|female|woman)/i.test(id)?'female':'male';
}
/* 화면의 옷 모양 이름(tee·pants·coat…)을 서버 종류(top|bottom|skirt|dress|jacket)로 바꾼다. 서버 종류는 그대로 통과, 모르는 모양(신발·가방 등)은 뺀다(신발은 서버가 몸에 기본으로 신김). */
var SHAPE_KIND={tee:'top',shirt:'top',knit:'top',hoodie:'top',top:'top',jacket:'jacket',coat:'jacket',outer:'jacket',pants:'bottom',shorts:'bottom',bottom:'bottom',skirt:'skirt',dress:'dress'};
function kindsOf(list){var out=[];(list||[]).forEach(function(g){var k=SHAPE_KIND[typeof g==='string'?g:(g&&g.kind)];if(k&&out.every(function(x){return x.kind!==k}))out.push({kind:k})});return out}
function sleep(ms){return new Promise(function(r){setTimeout(r,ms)})}
async function poll(url){
  var t0=Date.now();
  for(;;){
    var x=await call('GET',url);
    if(x.unavailable)return x;
    var s=x.json&&x.json.status;
    if(s==='succeeded'||s==='failed'||s==='cancelled')return x;
    if(Date.now()-t0>POLL_MAX_MS)throw fail('TIMEOUT','The server did not finish in time');
    await sleep(POLL_MS);
  }
}
async function blobUrl(assetId){
  /* 사진 바이트는 서명된 짧은 수명 주소로 받는다(POST …/preview-url → GET 그 주소). */
  var u=await call('POST',CFG.base+'/v1/assets/'+encodeURIComponent(assetId)+'/preview-url');
  if(u.unavailable)return null;
  var r=await fetch(CFG.base+u.json.url);
  if(!r.ok)throw fail('SERVER','HTTP '+r.status,r.status);
  var b=await r.blob();
  return {blob:b,url:URL.createObjectURL(b)};
}

var S3={
  poses:async function(){
    if(!ready())return null;
    var x=await call('GET',wsUrl('/render3d-jobs/poses'));
    return x.unavailable?null:x.json.poses;
  },
  render:async function(o){
    if(!ready())return null;
    o=o||{};
    var t0=Date.now();
    var body={sex:sexOf(o),garments:kindsOf(o.garments),pose:o.pose||'standing',renderer:o.renderer||'photo',mp4:!!o.mp4,bg:o.bg||'studio',angles:o.angles&&o.angles.length?o.angles:[0,45,90,180,270]};if(o.look)body.look=o.look;
    if(o.measurements)body.measurements=o.measurements;
    /* 엔진 옵션 통과(없으면 서버 기본값): quality 'preview'|'final', hairStyle 'cap'|'strands', topMode/bottomMode 'wrap'|'pattern', fabric 'cotton'|'linen'|'denim'|'knit'|'silk'. Blender 엔진 한정, 값 오류는 422 코드로 던져짐. */
    var OPT={quality:'quality',hairStyle:'hair_style',topMode:'top_mode',bottomMode:'bottom_mode',fabric:'fabric'};
    for(var k in OPT)if(o[k]!=null)body[OPT[k]]=o[k];
    var x=await call('POST',wsUrl('/render3d-jobs'),body);
    if(x.unavailable)return null;
    var done=await poll(wsUrl('/render3d-jobs/'+encodeURIComponent(x.json.job_id)));
    if(done.unavailable)return null;
    var job=done.json;
    if(job.status!=='succeeded')throw fail(job.error_code||'RENDER_FAILED','The 3D render did not succeed');
    var images=[];
    for(var i=0;i<job.images.length;i++){
      var b=await blobUrl(job.images[i].asset_id);
      images.push({angle:job.images[i].angle,asset_id:job.images[i].asset_id,url:b?b.url:null,blob:b?b.blob:null});
    }
    return {job_id:job.job_id,images:images,qc:job.qc,pose:body.pose,renderer:body.renderer,ms:Date.now()-t0};
  },
  fitCheck:async function(o){
    if(!ready())return null;
    var x=await call('POST',wsUrl('/fit-check'),o||{});
    return x.unavailable?null:x.json;
  },
  export:async function(o){
    if(!ready())return null;
    o=o||{};
    if((o.format||'glb')!=='glb')throw fail('EXPORT_FORMAT','Only glb is exported');
    var versionId=o.versionId;
    if(!versionId){
      var v=await call('GET',CFG.base+'/v1/assets/'+encodeURIComponent(o.assetId)+'/versions');
      if(v.unavailable)return null;
      var items=v.json.items||[];versionId=items.length&&items[0].version_id;
    }
    var x=await call('GET',CFG.base+'/v1/assets/'+encodeURIComponent(o.assetId)+'/versions/'+encodeURIComponent(versionId)+'/export',null,{raw:true});
    if(x.unavailable)return null;
    var b=await x.response.blob();
    var cd=x.response.headers.get('content-disposition')||'';
    var m=/filename="?([^";]+)"?/.exec(cd);
    return {blob:b,url:URL.createObjectURL(b),sha256:x.response.headers.get('x-content-sha256'),filename:m?m[1]:'model.glb',bytes:b.size};
  },
  /* D-2: 사진 모델(라이브러리 사진) → 추정 치수(3D 인물). 결과의 measurements 를 render({measurements}) 에 그대로 넘긴다. 항상 "추정". */
  bodyFromPhoto:async function(o){
    if(!ready())return null;
    o=o||{};
    var body={asset_id:o.assetId,sex:o.sex||sexOf(o)};
    if(o.heightCm)body.height_cm=o.heightCm;
    var x=await call('POST',wsUrl('/photo-body'),body);
    return x.unavailable?null:x.json;
  },
  /* 사진 한 장 → 3D 인물 한 번에: bodyFromPhoto 로 치수·피부색·머리색·옷 색·머리 길이를 읽고, 그 값을 그대로 render 에 넣는다.
     renderFromPhoto({assetId, sex, heightCm?, garments?:['top','bottom'], pose?, angles?, ...render 옵션}) → render() 결과 + {estimate} | null. 옷 색은 사진 속 상의·하의 색(look.top/bottom). 항상 "추정". */
  renderFromPhoto:async function(o){
    if(!ready())return null;
    o=o||{};
    var est=await this.bodyFromPhoto({assetId:o.assetId,sex:o.sex,heightCm:o.heightCm});
    if(!est)return null;
    var r={};for(var k in o)r[k]=o[k];
    r.sex=est.sex;r.measurements=est.measurements;
    r.look=Object.assign({},est.look||{},o.look||{});
    if(!r.hairStyle&&est.hair_style_hint)r.hairStyle=est.hair_style_hint;
    if(!r.garments)r.garments=['top','bottom'];
    var out=await this.render(r);
    if(out)out.estimate=est;
    return out;
  },
  saveToLibrary:async function(images,o){
    if(!ready())return null;
    var out=[];o=o||{};
    for(var i=0;i<(images||[]).length;i++){
      var im=images[i];
      var x=await call('POST',wsUrl('/library/attach'),{asset_id:im.asset_id,kind:'render',name:((o.name||'3D')+' '+(im.angle!=null?im.angle+'°':(i+1))).slice(0,120)});
      if(x.unavailable)return null;
      out.push(x.json);
    }
    return out;
  },
  toVideo:async function(o){
    if(!ready())return null;
    o=o||{};
    var x=await call('POST',wsUrl('/video-jobs'),{input_item_ids:o.itemIds,aspect:o.aspect||'9:16',duration_seconds:o.duration||6,motion:o.motion||'slow_zoom'});
    if(x.unavailable)return null;
    var done=await poll(wsUrl('/video-jobs/'+encodeURIComponent(x.json.job_id)));
    return done.unavailable?null:done.json;
  }
};

/* D-3: 커플 착장. photo = 이미 올린 자산 id(문자열) 또는 File/Blob(이 경우 권리 확인 rightsConfirmed:true 필요 — 화면의 체크박스 값을 그대로 넘긴다).
   slots={a:[kind..], b:[kind..]} (a=왼쪽 사람, b=오른쪽 사람), match:'same'|'color'|null, sexes:{a,b}.
   → {job_id, asset_id, url, qc:{overlap_px,overlap_share,people}, ms} | null.  너무 많이 겹치면 {code:'COUPLE_OVERLAP_TOO_LARGE'} 를 던진다(화면 문구는 오류 코드 표). */
/* 가상 착용(옷 편집 edit 포함). 라이브러리 항목 id 또는 https 주소로 작업을 만든다. wait:false 면 만든 작업만 돌려준다(status 'queued'…).
   wait 기본 true: 끝날 때까지 기다려 {status:'succeeded', output_url, url(이 브라우저의 blob 주소 | null)}; 실패하면 {code:error_code} 를 던진다.
   서버가 거절(422 EDIT_VALUE_INVALID·EDIT_NO_GARMENT_MASK·EDIT_NEEDS_LIBRARY_GARMENT·EDIT_PATTERN_RIGHTS_REQUIRED 등)하면 {code,message} 로 던진다. */
var TRY={
  create:async function(o){
    if(!ready())return null;
    o=o||{};var t0=Date.now();
    var body={workspace_id:CFG.workspaceId};
    if(o.modelItemId)body.model_item_id=o.modelItemId;
    if(o.modelUrl)body.model_image_url=o.modelUrl;
    if(o.garmentItemId)body.garment_item_id=o.garmentItemId;
    if(o.garmentUrl)body.garment_image_url=o.garmentUrl;
    if(o.category)body.category=o.category;
    if(o.mode)body.mode=o.mode;
    if(o.resolution)body.resolution=o.resolution;
    if(o.outputFormat)body.output_format=o.outputFormat;
    if(o.prompt)body.prompt=o.prompt;
    if(o.edit)body.edit=o.edit;
    var x=await call('POST',CFG.base+'/v1/generation-jobs',body);
    if(x.unavailable)return null;
    var job=x.json;
    if(o.wait!==false){
      var done=await poll(CFG.base+'/v1/generation-jobs/'+encodeURIComponent(job.job_id));
      if(done.unavailable)return null;
      job=done.json;
      if(job.status!=='succeeded')throw fail(job.error_code||'TRYON_FAILED',job.message||'The try-on could not be made');
    }
    var url=null;
    if(job.output_url&&/^data:|^blob:/.test(job.output_url))url=job.output_url;
    return {job_id:job.job_id,status:job.status,edit:job.edit||null,output_url:job.output_url||null,url:url,error_code:job.error_code||null,ms:Date.now()-t0};
  },
  couple:async function(o){
    if(!ready())return null;
    o=o||{};var t0=Date.now();
    var assetId=o.photo;
    if(assetId&&typeof assetId!=='string'){
      var fd=new FormData();fd.append('workspace_id',CFG.workspaceId);fd.append('file',assetId,assetId.name||'couple.png');
      fd.append('rights_confirmed',o.rightsConfirmed?'true':'false');
      var up=await call('POST',CFG.base+'/v1/assets/images',fd);
      if(up.unavailable)return null;
      assetId=up.json.asset_id;
    }
    var body={asset_id:assetId,slots:{a:(o.slots&&o.slots.a)||[],b:(o.slots&&o.slots.b)||[]}};
    if(o.match)body.match=o.match;
    if(o.sexes)body.sexes=o.sexes;
    var x=await call('POST',wsUrl('/couple-tryon'),body);
    if(x.unavailable)return null;
    var done=await poll(wsUrl('/couple-tryon/'+encodeURIComponent(x.json.job_id)));
    if(done.unavailable)return null;
    var job=done.json;
    if(job.status!=='succeeded')throw fail(job.error_code||'COUPLE_FAILED','The couple outfit could not be made');
    var b=await blobUrl(job.asset_id);
    return {job_id:job.job_id,asset_id:job.asset_id,url:b?b.url:null,blob:b?b.blob:null,qc:job.qc,mock:true,ms:Date.now()-t0};
  }
};

/* D-4: 스토리 → 영상(길이 지정). 화면 #stapply 가 만든 값과 같은 모양: story(글), length('auto'|6|10|15|30|60, 1~60 정수 허용), captions('auto'|[글]|null), sources=[자산 id].
   → {job_id, asset_id, url(mp4 blob 주소), cuts:[{scene,asset_id,start,end,caption}], mp4:{seconds,size,frames,bytes}, ms} | null. 잘못된 값은 STORY_* 코드로 던진다. engine:'ai' 는 STORY_ENGINE_CLOSED. */
var VID={
  story:async function(o){
    if(!ready())return null;
    o=o||{};var t0=Date.now();
    var body={story:o.story,length:o.length==null?'auto':o.length,sources:o.sources||[],aspect:o.aspect||'9:16',transitions:o.transitions||'crossfade',captions:o.captions===undefined?'auto':o.captions};
    if(o.motion)body.motion=o.motion;
    if(o.engine)body.engine=o.engine;
    var x=await call('POST',wsUrl('/video/story'),body);
    if(x.unavailable)return null;
    var done=await poll(wsUrl('/video/story/'+encodeURIComponent(x.json.job_id)));
    if(done.unavailable)return null;
    var job=done.json;
    if(job.status!=='succeeded')throw fail(job.error_code||'STORY_VIDEO_FAILED','The story video could not be made');
    var b=await blobUrl(job.asset_id);
    return {job_id:job.job_id,asset_id:job.asset_id,url:b?b.url:null,blob:b?b.blob:null,cuts:job.cuts,mp4:job.mp4,plan:job.plan,ms:Date.now()-t0};
  }
};

/* D-5: Photo `PSD ▾` — 서버가 켜져 있으면 원본 해상도 PSD(R-PSD-01). 현재 작업의 자산 id 는 o.assetId, 없으면 window.__phx(화면이 현재 작업 id·설정을 노출하는 객체)의 assetId|asset_id|id.
   psdExport({assetId?, finalAssetId?, cutout?=true, depth?=8|16}) → {blob, url, sha256, filename, bytes} | null       (POST …/photo-psd)
   psdImport({file, rightsConfirmed, depictsPerson?, likenessConsent?}) → {asset, psd:{layers,layer_names,…}, source:'merged'|'layers', work_size, reduced, url} | null   (POST …/photo-psd/import)
   서버가 닿지 않으면 null → 화면은 지금의 브라우저 축소본 PSD 로 계속한다. 서버가 거절하면 PSD_* 코드({code,message})로 던진다. */
var PHO={
  psdExport:async function(o){
    if(!ready())return null;
    o=o||{};var phx=window.__phx||{};
    var assetId=o.assetId||phx.assetId||phx.asset_id||phx.id;
    if(!assetId)return null;
    var body={asset_id:assetId,cutout:o.cutout!==false,depth:o.depth===16?16:8};
    if(o.finalAssetId)body.final_asset_id=o.finalAssetId;
    var x=await call('POST',wsUrl('/photo-psd'),body,{raw:true});
    if(x.unavailable)return null;
    var b=await x.response.blob();
    var cd=x.response.headers.get('content-disposition')||'';var m=/filename="?([^";]+)"?/.exec(cd);
    return {blob:b,url:URL.createObjectURL(b),sha256:x.response.headers.get('x-content-sha256'),filename:m?m[1]:'photo.psd',bytes:b.size};
  },
  psdImport:async function(o){
    if(!ready())return null;
    o=o||{};
    var fd=new FormData();fd.append('file',o.file,o.file.name||'edited.psd');
    fd.append('rights_confirmed',o.rightsConfirmed?'true':'false');
    if(o.depictsPerson!=null)fd.append('depicts_person',o.depictsPerson?'true':'false');
    if(o.likenessConsent!=null)fd.append('likeness_consent',o.likenessConsent?'true':'false');
    var x=await call('POST',wsUrl('/photo-psd/import'),fd);
    if(x.unavailable)return null;
    var b=await blobUrl(x.json.asset.asset_id);
    return Object.assign({},x.json,{url:b?b.url:null});
  }
};

/* D-6: 작업실 홈 "팀 작업 보드"(#tb). 화면 필드: t=title, w=workroom, u=owner, st=status, due, cm=의견 수. 서버가 닿지 않으면 null → 화면은 "예시" 데이터와 "예시" 띠를 그대로 둔다.
   team.list({owner?, workroom?, status?, since?, q?, limit?, offset?}) → {items:[{id,t,w,u,st,due,cm,thumb,updated,raw}], total} | null     (GET …/jobs: 관리자·소유자=전체, 편집자=본인 것만)
   team.get(id) → {…, events:[{from,to,by,note,at}], comments:[{by,body,at}]} | null
   team.create({workroom,title,thumbAssetId?,due?}) → 새 작업 | null          team.transition(id,to,note?) → 작업 | null (changes·rejected 는 note 필수 → {code:'JOB_NOTE_REQUIRED'})
   team.comment(id,body) → 의견 | null     team.bulk(ids,to,note?) → {results:[{id,ok,status,error_code}],succeeded,failed} | null     team.summary(period='week') → {members,by_status,due_soon_24h,…} | null */
function boardItem(j){return {id:j.job_id,t:j.title,w:j.workroom,u:j.owner_user_id,st:j.status,due:j.due_at,cm:j.comment_count==null?0:j.comment_count,thumb:j.thumb_asset_id||null,updated:j.updated_at,raw:j}}
var TEAM={
  list:async function(o){
    if(!ready())return null;
    o=o||{};var q=[];
    ['owner','workroom','status','since','q','limit','offset'].forEach(function(k){if(o[k]!=null&&o[k]!=='')q.push(k+'='+encodeURIComponent(o[k]))});
    var x=await call('GET',wsUrl('/jobs'+(q.length?'?'+q.join('&'):'')));
    return x.unavailable?null:{items:x.json.items.map(boardItem),total:x.json.total};
  },
  get:async function(id){
    if(!ready())return null;
    var x=await call('GET',wsUrl('/jobs/'+encodeURIComponent(id)));
    return x.unavailable?null:Object.assign(boardItem(x.json),{events:x.json.events,comments:x.json.comments});
  },
  create:async function(o){
    if(!ready())return null;
    o=o||{};var b={workroom:o.workroom,title:o.title};
    if(o.thumbAssetId)b.thumb_asset_id=o.thumbAssetId;
    if(o.due)b.due_at=o.due;
    var x=await call('POST',wsUrl('/jobs'),b);
    return x.unavailable?null:boardItem(x.json);
  },
  transition:async function(id,to,note){
    if(!ready())return null;
    var b={to:to};if(note)b.note=note;
    var x=await call('POST',wsUrl('/jobs/'+encodeURIComponent(id)+'/transition'),b);
    return x.unavailable?null:boardItem(x.json);
  },
  comment:async function(id,body){
    if(!ready())return null;
    var x=await call('POST',wsUrl('/jobs/'+encodeURIComponent(id)+'/comments'),{body:body});
    return x.unavailable?null:x.json;
  },
  bulk:async function(ids,to,note){
    if(!ready())return null;
    var b={ids:ids,to:to};if(note)b.note=note;
    var x=await call('POST',wsUrl('/jobs:bulk-transition'),b);
    return x.unavailable?null:x.json;
  },
  summary:async function(period){
    if(!ready())return null;
    var x=await call('GET',wsUrl('/team/summary?period='+encodeURIComponent(period||'week')));
    return x.unavailable?null:x.json;
  }
};

/* D-7: 라이브러리 서버 저장 전환(D-01 API). 화면 L.register(우리 자료 등록)·목록·삭제가 서버를 쓰게 한다. 서버가 닿지 않으면 null → 화면은 지금처럼 이 브라우저(localStorage)에 저장한다.
   library.list({kind?, q?, attrs?:{키:값}, origin?, limit?, offset?}) → {items:[{id,asset_id,kind,name,attrs,tags,origin,src,created}], total} | null   (src=서명된 480px 그림 주소, 그림이 아닌 항목(3D)은 null)
   library.add({kind, name, file(Blob|File)|dataUrl, attrs?, tags?, rightsConfirmed, depictsPerson?, likenessConsent?}) → item | null      (POST …/library, multipart; attrs = 화면 L.register 의 shape·type·color·season·sku·collection 등)
   library.update(id,{name?,tags?,attrs?}) → item | null      library.remove(id) → true | null
   library.migrate(localItems, {rightsConfirmed}) → {moved, skipped, failed} | null   (브라우저에 저장된 자료를 서버로 1회 옮김. 항목 attrs.local_id 로 중복을 막아 몇 번을 불러도 같은 결과) */
function dataUrlToBlob(u){
  var m=/^data:([^;,]+)?(;base64)?,(.*)$/.exec(u||'');if(!m)return null;
  var bin=m[2]?atob(m[3]):decodeURIComponent(m[3]);var a=new Uint8Array(bin.length);for(var i=0;i<bin.length;i++)a[i]=bin.charCodeAt(i);
  return new Blob([a],{type:m[1]||'application/octet-stream'});
}
function libItem(j){
  var th=j.thumbs&&(j.thumbs['480']||j.thumbs['960']||j.thumbs[Object.keys(j.thumbs)[0]]);
  return {id:j.item_id,asset_id:j.asset_id,kind:j.kind,name:j.name,attrs:j.attrs||{},tags:j.tags||[],origin:j.origin,src:th?CFG.base+th:null,created:j.created_at,raw:j};
}
var LIB={
  list:async function(o){
    if(!ready())return null;
    o=o||{};var q=[];
    ['kind','q','origin','limit','offset'].forEach(function(k){if(o[k]!=null&&o[k]!=='')q.push(k+'='+encodeURIComponent(o[k]))});
    if(o.attrs)Object.keys(o.attrs).forEach(function(k){q.push('attr='+encodeURIComponent(k+':'+o.attrs[k]))});
    var x=await call('GET',wsUrl('/library'+(q.length?'?'+q.join('&'):'')));
    return x.unavailable?null:{items:x.json.items.map(libItem),total:x.json.total};
  },
  add:async function(o){
    if(!ready())return null;
    o=o||{};
    var file=o.file||dataUrlToBlob(o.dataUrl);
    if(!file)throw fail('INVALID','a file or a dataUrl is required');
    var fd=new FormData();fd.append('kind',o.kind);fd.append('name',String(o.name||'item').slice(0,120));
    fd.append('file',file,file.name||((o.name||'item')+'.png'));
    fd.append('rights_confirmed',o.rightsConfirmed?'true':'false');
    if(o.depictsPerson!=null)fd.append('depicts_person',o.depictsPerson?'true':'false');
    if(o.likenessConsent!=null)fd.append('likeness_consent',o.likenessConsent?'true':'false');
    if(o.tags&&o.tags.length)fd.append('tags',o.tags.join(','));
    if(o.attrs)fd.append('attrs',JSON.stringify(o.attrs));
    var x=await call('POST',wsUrl('/library'),fd);
    return x.unavailable?null:libItem(x.json);
  },
  update:async function(id,o){
    if(!ready())return null;
    var x=await call('PATCH',wsUrl('/library/'+encodeURIComponent(id)),o||{});
    return x.unavailable?null:libItem(x.json);
  },
  remove:async function(id){
    if(!ready())return null;
    var x=await call('DELETE',wsUrl('/library/'+encodeURIComponent(id)));
    return x.unavailable?null:true;
  },
  migrate:async function(items,o){
    if(!ready())return null;
    o=o||{};var moved=0,skipped=0,failed=0;
    for(var i=0;i<(items||[]).length;i++){
      var it=items[i];
      try{
        var have=await LIB.list({kind:it.kind,attrs:{local_id:it.id},limit:1});
        if(have===null)return null;
        if(have.total>0){skipped++;continue}
        var attrs=Object.assign({},it.attrs||{},{local_id:String(it.id).slice(0,60)});
        var added=await LIB.add({kind:it.kind,name:it.name,dataUrl:it.src,attrs:attrs,rightsConfirmed:!!o.rightsConfirmed});
        if(added===null)return null;
        moved++;
      }catch(e){failed++}
    }
    return {moved:moved,skipped:skipped,failed:failed};
  }
};

window.AIS_LIVE={
  configure:function(c){CFG=normalize(c);STATE.up=null;return !!CFG},
  enabled:function(){return !!cfg()},
  /* 서버가 지금 닿는지(설정이 있고 /health 에 답하는지). 화면이 "서버 연결됨" 표시를 할 때 쓴다. */
  ping:async function(){
    if(!cfg())return false;
    try{var r=await fetch(CFG.base+'/health');STATE.up=r.ok;return r.ok}catch(e){STATE.up=false;return false}
  },
  /* 연결 시험(운영자 콘솔 "엔진 서버 연결" 칸의 버튼). 던지지 않는다: {reachable, signedIn, workspace, flagOpen, blender, why}
     why = NOCONFIG | NETWORK(주소가 틀렸거나 서버가 꺼짐, 또는 CORS 허용 목록에 이 사이트가 없음) | NOSESSION(토큰이 틀림) | CLOSED(서버의 RENDER3D_ENABLED 꺼짐) | FORBIDDEN / NOT_FOUND(이 워크스페이스를 쓸 수 없음) */
  check:async function(){
    var o={reachable:false,signedIn:false,workspace:false,flagOpen:false,blender:false};
    if(!cfg()){o.why='NOCONFIG';return o}
    try{
      var x=await call('GET',wsUrl('/render3d-jobs/poses'));
      o.reachable=!(x.unavailable&&x.why==='NETWORK');
      if(x.unavailable){o.why=x.why;o.signedIn=o.workspace=x.why==='CLOSED';return o}
      o.signedIn=o.workspace=o.flagOpen=true;
      o.blender=(x.json.renderers||[]).some(function(r){return r.id==='blender'});
    }catch(e){o.reachable=true;o.signedIn=true;o.why=e.code}
    return o;
  }
};
window.AIS_API=window.AIS_API||{};
window.AIS_API.studio3d=Object.assign(window.AIS_API.studio3d||{},S3);
window.AIS_API.tryon=Object.assign(window.AIS_API.tryon||{},TRY);
window.AIS_API.video=Object.assign(window.AIS_API.video||{},VID);
window.AIS_API.photo=Object.assign(window.AIS_API.photo||{},PHO);
window.AIS_API.team=Object.assign(window.AIS_API.team||{},TEAM);
window.AIS_API.library=Object.assign(window.AIS_API.library||{},LIB);
})();
