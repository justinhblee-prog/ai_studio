# 아나운서 작업 핸드오프 (2027-01-02)

## 현재 진행 중
- 아나운서 움직임 전수 재생성 준비 중. 시범 v4(하린 정면)까지 만들었습니다.
- 시범 v3 결과: 고개·배경 고정, 얼굴 점 제거, 호흡+눈깜빡임만 있어 움직임이 너무 적다는 지적을 받았습니다.
- 시범 v4 결과: 생동감은 늘었으나 말하다 손을 올리는 동작이 이상하다는 지적을 받았습니다. 손은 책상 위에 모은 자세로 고정해야 합니다.
- 방향: 말하면서 자연스럽게 움직이는 정도는 괜찮지만, 고개를 과하게 흔들면 안 되고 손을 올리면 안 됩니다. 미세한 고개 움직임과 호흡, 눈깜빡임이 연속적으로 있어야 합니다. 자세한 제작 방법은 아래 '아나운서 루프 만드는 방법' 섹션을 보세요.
- 시범이 승인되면 약 41개 루프(특별 8명 의상 포함 9종, 일반 조정 7명, 신규 5명 채원·소율·나연·지아·소피아의 정면+스탠딩, 하연 정면 교체본)를 한 번에 묶어 재생성합니다.

## 아나운서 루프 만드는 방법 (다른 에이전트 인수인계용, 2027-01-02)

### 왜 다시 만드는가 (원인 확정)
- 기존 모델(유진·단아·다인·하연 구 정면)은 이미지→영상 생성으로 만든 진짜 영상이라 호흡·미세 고개·손 움직임·눈깜빡임이 몸 전체에 연속적으로 있고 배경은 고정돼 있다.
- 우리가 만든 모델은 정지 사진에 화면 전체 줌(호흡 흉내)과 눈꺼풀 합성을 얹은 것이라 배경까지 같이 움직이고, 깜빡이는 순간만 튀고 나머지는 멈춰 있다. 합성 강도를 조절해도 기존 수준이 안 되므로 **합성 방식은 버리고, 각 카드 스틸을 시작 프레임으로 이미지→영상 생성**해 다시 만든다.
- 수치 비교(프레임 간 평균 변화량 MAD, 320x180 그레이): 기존 모델 MAD 0.69~1.04, 거의 정지 프레임 0~5%, 배경 모서리 변화 0.018~0.021. 우리 특별 구역 MAD 0.25~0.35, 정지 40~57%, 배경 0.14~0.22(기존의 약 10배). 우리 일반 조정·신규 MAD 0.018~0.031, 정지 95~97%(사실상 사진).

### 영상 생성 도구 (2027-01-02 확인, Lee 질문 답변)
- **도구 이름: Muse Video, 모델 `muse-video-2.0-par`** (Meta의 Muse 내장 영상 생성 모델). Kling·Veo·Hailuo 같은 외부 서비스가 아니다. 근거: 작업 폴더 `workspace/video-projects/<프로젝트>/`의 생성 기록 JSON에 `"model": "muse-video-2.0-par"`, `"backend": "model_api_direct"`로 남아 있다. 2026-12-26 PR #313의 다인·유진·하연·단아·유림 루프와 2027-01-02 하린 시범·채원·소율·나연 생성본이 모두 같은 모델이다.
- **사용 방법**: 웹 화면에서 직접 만든 것이 아니고, 외부 API 키나 스크립트로 만든 것도 아니다. Muse 에이전트가 내장 도구 `media.generate_video`에 시작 스틸 파일과 작업 설명(task 텍스트)을 넘겨 호출한다. 별도 계정·API 키가 없으므로 키 이름도 없다. 생성 후 ffmpeg로 규격 정규화(크기·fps·길이·무음)만 한다.
- **PR #313 설정**: 원본 사진 1장을 시작 프레임으로 8.0초, 720x960(3:4), 24fps, 무음 H.264 루프. 입은 다문 미소 유지, 깜빡임·미세 고개·호흡·작은 손짓 후 시작 자세 복귀. 프롬프트 원문은 기록 파일에 남아 있지 않아 복원할 수 없다(PR #313 본문 요약이 전부다). 이 도구에는 네거티브 프롬프트 입력칸이 없어 금지 사항은 task 텍스트 안에 문장으로 적는다.
- **한도**: Muse 문서 기준 영상 생성은 사용자 메시지 1회당 최대 6개 클립이다. 2027-01-02 전수 재생성 때 "영상 생성 시간당 한도"에 걸렸다는 보고가 있었으나, 정확한 한도 수치와 해제 시각은 도구 결과에 표시되지 않아 확인할 수 없다. 계정은 Lee의 Muse 계정이며 외부 서비스 계정은 없다. 전수 재생성은 6개씩 나눠 요청하거나 시간을 두고 재시도해야 한다.

### 제작 절차
1. **시작 스틸 준비**: 카드의 원본 스틸을 시작 프레임으로 쓴다. 생성 전에 스틸 자체를 확대해 얼굴 점·잡티를 먼저 지운다(시범에서 얼굴 점은 영상이 아니라 시작 사진에 있던 점 3개였다). 같은 인물·의상·배경·구도를 유지하고, 썸네일도 같은 스틸에서 뽑아 카드와 영상이 어긋나지 않게 한다.
2. **이미지→영상 생성**: 스틸 1장을 시작 프레임으로 영상 생성한다. 프롬프트는 전 카드 공통으로 고정한다. 예시: "같은 인물·같은 의상·같은 배경·같은 구도 유지, 카메라와 배경 완전 고정, 가슴·어깨 호흡과 눈깜빡임 2회, 고개는 미세하게만 움직임, 손은 책상 위에 모은 자세 그대로 고정, 시작 자세와 끝 자세 동일, 입 움직임·큰 제스처 금지".
3. **움직임 규칙 (Lee 지시, 반드시 지킬 것)**:
   - 고개는 미세한 움직임만. 과하게 흔들거나 기울이면 불합격이다.
   - 손은 책상 위에 모은 자세로 고정한다. 말하다가 손을 올리는 동작은 이상하므로 금지한다. 스탠딩도 손은 앞에 모은 자세를 유지한다.
   - 말하면서 자연스럽게 움직이는 정도의 몸 움직임은 괜찮지만, 과하면 안 된다.
   - 얼굴 점·잡티·왜곡이 없어야 하고, 시선은 정면을 유지한다.
   - 배경과 카메라는 고정한다. 배경이 같이 움직이면 합성 방식의 결함이 재현된 것이다.
   - 호흡(가슴·어깨)과 눈깜빡임이 연속적으로 있어야 한다. 깜빡임은 눈꺼풀이 내려오는 형태여야 하며, 눈이 미끄러져 보이는 크로스페이드 방식은 금지한다.
   - 시작 프레임과 끝 프레임의 자세가 같아 루프가 끊기지 않고 이어져야 한다.
4. **규격 정규화**: 생성 결과를 1280x720, 24fps, 8초, 무음 H.264로 맞춘다. 예: `ffmpeg -i in.mp4 -vf "scale=1280:720,fps=24" -t 8 -an -c:v libx264 out.mp4`
5. **프레임 추출 확인 (생략 금지)**: 0·1·2·3·4·5·6·7.9초 프레임을 뽑아 전신과 얼굴 확대본을 나란히 본다. 예: `ffmpeg -i out.mp4 -vf "select='eq(n\,0)+eq(n\,24)+eq(n\,48)+eq(n\,72)+eq(n\,96)+eq(n\,120)+eq(n\,144)+eq(n\,190)'" -vsync vfr frame_%d.png` (24fps 기준). 확인할 것: 같은 얼굴·의상·배경·구도인지, 고개 흔들림이 과하지 않은지, 손이 올라가지 않았는지, 얼굴 점이 없는지, 깜빡임이 자연스러운지, 첫 프레임과 마지막 프레임이 루프로 이어지는지. 한 번 재생해 보는 것만으로는 부족하다.
6. **수치 검수**: 320x180 그레이로 줄여 프레임 간 평균 변화량(MAD), 거의 정지인 프레임 비율, 배경 모서리 변화량을 잰다. 목표는 기존 모델 쪽이다: 정지 프레임 10% 미만, 배경 변화는 기존 수준(0.02 안팎, 늦어도 0.04 이하)이 이상적이다. 단, 수치가 좋아도 손 올리기·고개 과다 흔들림·얼굴 점이 보이면 불합격이다(아래 시범 v4 참조).
7. **교체와 병합**: 검수 통과한 루프만 기존 파일 경로에 교체한다(가능하면 매니페스트 변경 없이 같은 경로 교체). 전수 대상을 다 만든 뒤 **한 번의 푸시, 한 번의 PR, 한 번의 병합**으로 묶는다. 카드마다 PR을 쪼개면 승인 카드와 배포 제한에 걸린다. 병합 후 main 매니페스트를 다시 조회해 카드 수·구역·잠금 상태를 확인한다.

### 시범 기록 (하린 정면, 파일은 작업 폴더 `workspace/announcer-motion-fix/`)
- 시범 v1 `harin_adj_front_loop_pilot.mp4`: 영상 생성 방식. 움직임은 생겼지만 고개를 흔들고 얼굴 점이 보여 불합격.
- 시범 v2(합성 방식, 고개·배경 고정): 배경 변화 0까지 줄었지만 생동감이 없어 불합격 방향.
- 시범 v3 `harin_front_loop_pilot_v3.mp4`: 깨끗한 스틸 시작 프레임으로 영상 생성, 고개·배경 고정, 얼굴 점 제거. 1280x720·24fps·8초. MAD 0.046, 정지 프레임 61.3%, 배경 변화 0.028. "너무 움직임이 없다"는 지적을 받음.
- 시범 v4 `harin_front_loop_pilot_v4.mp4`: 생동감 추가. MAD 0.267(v3의 약 5.8배), 정지 프레임 3.7%로 움직임은 늘었으나 배경 변화 0.107로 커졌고, 말하다 손을 올리는 동작이 있어 Lee가 이상하다고 지적함. **v4 그대로 전수 적용하면 안 된다.** 손 고정 조건을 프롬프트에 명시해 다시 뽑아야 한다.
- 비교 보고서: `workspace/announcer-motion-fix/움직임-비교-점검.md`, 대상 목록: `workspace/announcer-motion-fix/targets.json`, 생성 중간 파일: `workspace/announcer-motion-fix/generated/` (이어받는 에이전트는 같은 일을 반복하지 않도록, 재생성 전에 이 폴더와 저장소 현재 상태를 먼저 확인할 것).

### 전수 교체 대상 (약 41개로 알려졌으나 목록 기준 43개)
- 특별 구역 18개: 하린(`harin_front/stand`, 화면 이름 지수), 루아(`rua_front/stand`, 카리나), 마리(`mari_front/stand`, 모니카 벨루치), 테아(`thea_front/stand`, 엘리자베스 테일러), 아델(`adele_front/stand`, 오드리 헵번), 세라(`sera_front/stand`), 리아(`ria_front/stand`), 비비안리 네이비(`vivian_front/stand`), 비비안리 크림(`vivian_cream_front/stand`)
- 일반 조정 14개: `harin_adj`, `rua_adj`, `mari_adj`, `thea_adj`, `adele_adj`, `sera_adj`, `ria_adj`의 각 정면(`_front`)·스탠딩(`_stand`)
- 신규 10개: 채원(`chaewon`), 소율(`soyul`), 나연(`nayeon`), 지아(`jia`), 소피아(`sofia`)의 각 정면·스탠딩
- 하연 정면 교체본 1개: `cg12_front` (이름은 하연 유지, 모델만 교체된 카드)

### 진행 원칙
- 시범 1개가 Lee 승인을 받기 전에는 전수 재생성을 시작하지 않는다. 시범 승인 후에는 위 목록을 한 번에 묶어 배치로 돌리고 한 번의 PR로 교체한다.
- 같은 일을 반복하지 않는다. 이미 생성된 파일이 있으면 재사용하고, 실패한 카드만 다시 뽑는다.
- 완료 보고에는 확인한 것(프레임·수치·병합 후 매니페스트)과 못 한 것(집 PC 직접 눌러보기 등)을 나눠 적는다.

## 완료된 사항
- 특별 구역: 하린·루아·마리·테아·아델·세라·리아·비비안리(네이비 수트+크림 블라우스 의상 2종). 잠금은 전부 해제돼 Lee가 모두 선택할 수 있습니다. 단, 에이전트는 Lee 지시 없이 특별 구역을 임의로 선택하면 안 됩니다.
- 하연 정면: 이름은 하연 그대로 유지하고 모델만 교체했습니다. 별도 이름 카드는 만들지 않습니다.
- 특별 구역 음성 음량을 일반 구역 수준(-18.4 LUFS)으로 정규화했고, 미리보기에서 음성이 함께 재생됩니다.
- 특별 구역 스탠딩을 전신으로 교체했고, 라이브러리에 구역(전체/일반/특별)·종류(전체/정면/OTS/스탠딩/전신) 필터를 추가했습니다. 크게 보기 전/후 이동은 필터 안에서만 움직입니다.
- 카드 62장, 특별 구역 18장 (PR #374 병합 기준).

## 남은 일
1. 생동감 시범 승인 후 루프 전수 재생성 (한 번의 PR로 묶을 것). 2027-01-02 기준 대상 28개·고정 프롬프트·묶음·검수 방법은 `docs/handoff/ANNOUNCER_MUSE_BATCH.md`, 검수 스크립트는 `tools/announcer_motion/` (PR #377의 워프 43개는 전부 움직임 기준 미달).
2. 집 PC 로컬에서 카드 클릭 → 크게 보기 → 음성 → 선택 → 립싱크까지 직접 확인.
3. 공개 페이지(Cloudflare Pages)는 옛 버전이라 새 카드가 안 보입니다. 배포가 필요합니다.

## 집 PC 적용
`cd C:\dev\ai_studio_wt\local_vton; git fetch origin; git checkout main; git pull --ff-only origin main; Start-Process "http://127.0.0.1:4782/ko/studio-video.html"`

열린 페이지에서 Ctrl+F5로 새로고침합니다.

## 작업 원칙 (Lee 지시)
- 모든 수행 전에 프롬프트 템플릿 기준을 먼저 읽고 적용: 핵심 의도 파악, 약점·실패 이유 분석, 최종 지점에서 역산, 전문가 관점 평가.
- 같은 일을 반복하지 말고, 변경은 한 번에 묶어 승인과 배포 횟수를 최소화합니다.
- 무엇을 진행 중인지와 어떻게 처리할 예정인지 먼저 말합니다.
- 끝나기 전에 직접 확인하고, 확인한 것과 못 한 것을 나눠 보고합니다.

---

# AI CREATOR STUDIO — Current Handoff BUILD-00209

Active continuation point: **BUILD-00209 completed (local audit + dependency manifest repair)**.

## Verified baseline
- Canonical latest source package available in Library: BUILD-00208 ZIP.
- Supabase project `AI Characters STUDIO` (`lmdhgqfqvfyymfrovaty`) is ACTIVE_HEALTHY in Seoul (`ap-northeast-2`), PostgreSQL 17.11.
- Cloud migration ledger contains four migrations: initial app schema, security policy/index hardening, advisor remediation, and private worker-table lockdown.
- Eight app tables in `public` have RLS enabled and authenticated policies.
- Two `private` worker/internal tables have no ordinary-role schema USAGE; service_role table grants only.
- All three Supabase Storage buckets (`acs-assets`, `acs-gallery`, `acs-outputs`) are private.
- Security Advisor returned zero lints. Performance Advisor lists unused-index informational findings; do not remove without workload evidence.
- A broad SQL grant issue remains: `anon` has DML and table-level TRUNCATE/TRIGGER/REFERENCES on app tables; `authenticated` also has TRUNCATE. RLS does not replace SQL privileges. A narrowly scoped grant-hardening migration is recommended but was not executed.

## Completed in BUILD-00209
- Added `ai_creator_studio_backend_starter/docs/SUPABASE_LIVE_READINESS_AUDIT_BUILD-00209.md`.
- Fixed `requirements.txt` malformed escaped newline between `python-multipart` and `Pillow`.
- Revalidated all backend tests: 475 passed / 0 failed.
- Python compileall and requirement-line assertions passed.
- No cloud database/data mutation was performed.

## Architecture boundary
- Source uses SQLite for all runtime repositories and local filesystem for private assets/output storage.
- PostgreSQL selection fails closed. The SQLite-to-PostgreSQL bundle tool is a migration utility, not a runtime adapter.
- No Supabase Storage adapter is present.
- Vercel integration awaits connection. Viewer is currently packaged as a React/Three.js library; backend uses durable independent workers and local file storage, and should not be force-deployed as one serverless function.
- AI Provider defaults to mock and no real generation was called.

## Next priorities
1. Reconcile least-privilege grants for `anon` and `authenticated` against actual API usage. Implement and validate on an isolated development schema/project before production application.
2. Add tests for RLS, owner membership triggers, cross-workspace access and role escalation with actual authenticated test identities.
3. Implement the PostgreSQL runtime adapter for all repositories/workers and transaction/lease/idempotency semantics; then validate against Supabase branch/dev project.
4. Implement private Supabase Storage adapter and lifecycle tests before switching off local storage.
5. Connect Vercel and audit frontend build entrypoint; prepare Preview deploy only after app build is deterministic.
6. Continue baseline BUILD-00208 next priorities: output→asset import state review, dry-run orphan-file inventory and Lookbook archive/restore idempotency/race tests.

## Validation record
- Full backend pytest: 475 passed / 0 failed.
- Focused Postgres readiness/migration/storage/repository tests: 56 passed.
- `compileall app tests`: PASS.
- PostgreSQL local environment probe: BLOCKED (no driver, server tools, Docker/Podman).
- No live PostgreSQL runtime or Vercel deployment test claimed.
