# 문서 색인 (docs/*.md)

자동 생성: `python ai_creator_studio_backend_starter/scripts/docs_check.py --write`. 새 문서를 `docs/`에 추가하면 이 표도 갱신해야 CI가 통과한다(`--check`).
오래된 문서 점검은 `--stale 90`(월 1회), 사라진 파일을 가리키는 언급은 `--refs`. 하위 폴더의 역할은 `README.md`.

| 문서 | 제목 | 첫 줄 |
|---|---|---|
| `AIS_API_CONTRACT.md` | AIS_API ↔ 서버 연결표 (R-068) | 기준: 홈페이지 `ai_studio_site_v4_20261116d.zip` 의 `v4/src/ais.js`, `cmd.js`, `lib.js`, `ops_usage.js`, `ops_page.py… |
| `AUDIO_RESEARCH.md` | 영상 음원 조사 (레인 4 · 6c, 회신 56 ⑫ · 답신 61) | **이 문서는 조사다.** 어떤 소리를 쓸 수 있게 할지는 **법무·대표 결정**이라 정하지 않았다(답신 61). 기술적으로 가능한 것만 코드(`app/video_mp4.py::add_audio`)… |
| `BG_REMOVAL_EVAL.md` | E-09a 배경 제거 후보 비교 (2026-11-17, 레인 3) | **범위**: Pillow만 쓰는 고전 영상 처리 후보 2종 + 둘을 섞은 `auto`. AI 컷아웃 모델(U²-Net, rembg, 유료 API)은 새 의존성·모델 파일·외부 전송이 필요해 **이… |
| `BLENDER_RENDER.md` | Blender render (MakeHuman body + minimal outfit) — how to switch it on | E-0b 3+5. The 3D studio's "5 angles" can be drawn by the new engine: a MakeHuman body (CC0 assets) posed with … |
| `CHANGELOG.md` | BUILD-00157 — Viewer Animation Loop Failure Isolation | - Extracted the Studio3DViewer requestAnimationFrame loop into a dependency-free controller with one-frame own… |
| `CLOTH_XPBD.md` | XPBD 천 — 1단계 조사 메모 + 최소 데모 (M3) | `app/cloth_xpbd.py` + `scripts/cloth_demo.py` — **연구용 데모**. 상의 1벌(민소매 통)이 어깨 고리에 고정된 채 중력으로 늘어지고, 몸통(몸 메시와 같은 … |
| `COUPLE.md` | 커플(2인) 착장 파이프라인 — 1단계 (R-ENGINE-16) — `app/couple.py` | 자체 코드(Pillow만, 모델·네트워크 없음). **나란히 선 커플만** 다룬다. API·화면 연결은 아직 없다(모듈·시험까지; 화면 계약 `persons:[{side,garments}]`, `m… |
| `DATA_LIFECYCLE.md` | 데이터 수명주기 — 내보내기·삭제·보관 (R-065) | / 단계 / 어디서 / 상태 / |
| `EASE_MAP.md` | 여유·압력 맵 — S/M/L 비교 (M4 · 레인 2) | `app/ease_map.py` + `scripts/ease_sheet.py` — 같은 몸에 옷 S·M·L을 입혔을 때 **어디가 끼고 어디가 헐렁한지**를 숫자와 색 지도로 본다(순수 파이썬, 모… |
| `ENGINE_LICENSES.md` | 엔진 구성요소 라이선스 표 (G-10) — 2026-12-01 개발 창 조사 | **법률 판단이 아닙니다.** 개발 창이 설치된 패키지·내려받은 자료의 **라이선스 표기를 확인한 기록**입니다. 상용 이용·배포 가능 여부의 최종 판단은 설계/법무(대표님 결정)가 합니다. 원문은… |
| `ENGINE_MATRIX.md` | 엔진 시험표 (성별·체형 3 × 자세 3 × 옷 방식) — 2026-11-30 첫 측정 | `scripts/engine_matrix.py`가 만든 표(미리보기 품질, 이 PC Docker, 숫자만 — 눈으로 본 판단 아님). 침투 = 옷 꼭짓점이 몸 표면 안쪽으로 1mm 넘게 들어간 비율… |
| `ENGINE_SPEED.md` | 엔진 속도·해상도 측정표 (G-7·G-8) — 2026-12-01 첫 측정 | 이 PC(Docker Desktop, CPU, GPU 없음)에서 `scripts/mh_render.py`를 직접 돌린 시간(초). 합계 = 장면 준비+옷+그림 전체, 그림 = 렌더만. **GitHu… |
| `ERROR_CODES.md` | 오류 코드 → 안내 문구 표 (자동 생성 — 직접 고치지 않음) | 버전 `2026-11-17.1`. 원본은 `ai_creator_studio_backend_starter/app/error_catalog.py`, 같은 내용을 `GET /v1/error-catalog… |
| `EVENTS_DESIGN.md` | 이벤트·웹훅 설계 초안 (B-18, 초안 — 아무것도 연결되지 않음) | 코드: `ai_creator_studio_backend_starter/app/events.py`, 시험: `tests/test_events.py`. 발송·구독 저장·비밀 관리는 **아직 없음**(결… |
| `EXTERNAL_DEPLOYMENT_GUIDE.md` | 외부 배포 안내 — Cloudflare Pages(웹) + Render(서버) + PC 시착 엔진(터널) | 기준: 브랜치 `local-vton-provider`. 이 문서는 **절차**이고, 저장소에 준비된 파일은 아래와 같다. 실제로 Cloudflare·Render 계정에 올려 본 것은 아니다 |
| `FEATURE_SCOPE_STATUS.md` | AI CREATOR STUDIO — Current Feature Scope | **As of BUILD-00151.** This is the current product-scope reference. Older BUILD-00093/00096 notes describe the… |
| `GARMENT_DEFORM.md` | 의류 메시 변형 맞춤 (R-ENGINE-03b · 트랙 A 1단계) | `app/garment_deform.py` — `garment.v1` 의류(GLB + 사이즈표, `app/garments.py`)를 **기본 인체(`app/base_models.py`)에 몸 치수를… |
| `GARMENT_FIT.md` | 상의 껍데기 맞춤 (R-ENGINE-03a · 트랙 A 1단계) | `ai_creator_studio_backend_starter/app/garment_fit.py` — 레인 2의 치수 마네킹(`app/mannequin.py`) 둘레에 **상의 껍데기**를 씌워 한… |
| `GARMENT_IMPORT.md` | 사용자 의류 GLB → garment.v1 후보 (E-15 중 자체 코드 부분) | `app/garment_import.py` — 사용자가 올린 의류 `.glb`를 `garment.v1` 후보로 바꾸는 순수 파이썬 단계(모델·네트워크·새 의존성 없음). **API·화면 연결은 아직… |
| `GARMENT_PHOTO.md` | 사진 → 추정 치수·색 → garment.v1 (R-ENGINE-15 · 경로 A) | `app/garment_photo.py` — **평평하게 놓은 옷 사진 1장 + 기준 물체(카드 또는 A4)** 에서 치수·색을 **추정**하고, 그 값으로 몸에 맞출 수 있는(`fit` 블록이 있… |
| `GLB_BUDGET.md` | 3D 모델 성능 예산 (E-04 · 레인 1) | `app/glb_budget.py` + `scripts/glb_budget.py` — `.glb` 한 개가 **폰·노트북·데스크톱에서 얼마나 무거운지** 정적으로 계산한다(순수 파이썬 + Pillo… |
| `GLTF_COMPRESSION_EVAL.md` | 3D 압축 도구 측정 (2026-11-17, 레인 1 / E-01 후속, 회신 55) | **승인 범위**: glTF-Transform CLI를 **개발 환경·CI에서만** 사용(운영 서버에 설치하지 않음). 이 저장소에는 `tools/gltf_compress/`(package.json… |
| `INTEGRATION_ENVIRONMENT_STATUS_BUILD-00212.md` | Supabase / Vercel Integration Environment Status — BUILD-00212 | Date: 2026-11-06. This is an environment inventory, not a successful app integration test. |
| `LAUNCH_CHECKLIST.md` | 출시 체크리스트 (제한된 B2B 파일럿) — 증거 유무 표 | > **초판 2026-11-09, 11/28에 갱신할 것.** 저장소에는 별도의 출시 기준 문서가 없어서 **항목은 이 세션이 구성한 것**이다(법률 항목은 `docs/project-design/i… |
| `LAUNCH_STATUS.md` | LAUNCH STATUS | > 이 파일은 2026-11-09 세션에서 **새로 만들었다**. 이전에는 저장소의 어느 브랜치와 로컬 파일시스템에도 `docs/LAUNCH_STATUS.md`가 없었다(검색으로 확인). 따라서 이… |
| `LIBRARY_OPERATIONS.md` | 기본 자산 라이브러리 운영 안내 (항목 추가·수정·내리기) | 대상: 이미지와 표(manifest)만 준비하면 되는 비개발자 운영 담당. 명령 실행은 개발 PC에서 개발 창이 하거나, 아래 순서를 그대로 따라 할 수 있습니다. |
| `LOCAL_ENGINE_DEMO_20261205.md` | 로컬 엔진 데모 작업 기록 (2026-12-03 ~ 12-05) | 브랜치 `local-vton-provider` (GitHub: justinhblee-prog/ai_studio). 작업 폴더 `C:\dev\ai_studio_wt\local_vton`. |
| `MARKET_CONTRACT.md` | 마켓 연결 계약표 (`AIS_API.market.*`) — R-064 | 범위: **결제 없는 부분**만. 구매·정산·환불·수수료·통화는 **결정 대기라 서버에 없음**(`price`는 0 이상의 정수 자리일 뿐, 통화 필드 없음 — 홈페이지는 지금 "KRW"로 표시하지… |
| `ONBOARDING.md` | 개발자 온보딩 — 10분 안에 로컬 API 띄우기 (B-21) | 목표: 저장소를 받은 사람이 **명령 몇 개로** 무료 mock 모드의 API를 띄우고 응답을 확인한다. 외부 AI 서비스·유료 호출·Supabase/Vercel·공유 DB는 **쓰지 않는다**(전… |
| `OPS_READ_CONTRACT.md` | 운영자 읽기 계약표 (`AIS_API.ops.*`) — R-066 | 범위: 운영 화면이 **읽기만** 하는 경로. 쓰기(정지·설정·공지 등)는 R-052 결정 대기라 서버에 **없음**. |
| `OPTION_IMAGES.md` | 옵션·도감 이미지 정적 자산 규칙 (R-051) | 홈페이지(설계 창 정적 사이트, 배포 위치 `public/site/` 예정 — R-025 결정 대기)의 선택 견본 그림을 **파일로만** 둔다. 서버 코드는 이 그림을 만들거나 전송하지 않는다. |
| `PHOTO_BODY.md` | 사진 → 몸 치수 추정 → 3D 인물 (D-2, 경로 C: 자체 코드) — `app/photo_body.py` | 전신 사진 1장에서 own3d 마네킹의 치수(`height_cm, chest_cm, waist_cm, hips_cm`)를 **추정**한다. Pillow만 사용(새 의존성·토큰·모델 없음). `POS… |
| `POSES.md` | 다섯 자세 — 관절 리그 + 스키닝 (M5) — `app/pose_rig.py` | 순수 파이썬(새 의존성 없음). 마네킹 몸과 **그 몸에 맞춘 옷**을 서기(standing)·걷기(walking)·손 허리(hand_on_hip)·앉기(sitting)·팔 들기(arms_raise… |
| `POSTGRES_RACE_PRIMITIVES.md` | PostgreSQL 전환: 경합 보호 대체표 (B-05 · D-66c 1단계) | SQLite 전용 모듈 43개가 "확인 후 쓰기"를 지키는 방식과, PostgreSQL(기본 READ COMMITTED, 읽기는 막지 않음)에서 그것을 대체할 구성. **모든 행은 `tests/te… |
| `PSD_ROUNDTRIP.md` | Photo PSD 주고받기 서버 (R-PSD-01) — `app/psd_io.py`, `app/photo_psd.py` | 도구에 묶이지 않고 **PSD 표준 파일**로 주고받는다(포토샵·PhotoCraft·Photopea 등). 새 의존성 없이 순수 파이썬 + Pillow로 PSD/PSB를 직접 쓰고 읽는다. |
| `RATE_LIMITS.md` | 속도 제한·남용 방지 현황표 (R-067) | / 구간 / 상태 / 값(기본) / 설정(환경 변수) / 단위 / |
| `README.md` | 문서 인덱스 | 문서는 문서의 목적과 수명에 따라 관리합니다. 매 작업마다 README, 개발기록, 인수인계 파일을 각각 새 버전으로 복제하지 않습니다. |
| `RENDER_PHOTO.md` | 사진 느낌 렌더 (E-03) — `app/render3d_photo.py` | 순수 파이썬 + Pillow(GPU·모델·새 의존성 없음). 기존 `render3d_soft`(빠른 모형)는 그대로 두고, 같은 장면을 **조금 더 사진처럼** 그리는 별도 렌더러다. 비교 PNG:… |
| `RESTORE_DRILL.md` | 복구 훈련 (RTO 측정) — R-077 | `scripts/restore_drill.py`가 **백업 → 검증 → 새 빈 폴더로 복원 → 복원본 무결성 검사**를 한 번에 돌리고 단계별 시간을 JSON으로 냅니다. 운영 백업·운영 DB는 쓰… |
| `RUNBOOK.md` | 운영 런북 (제한된 B2B 파일럿, SQLite 단일 인스턴스) | > **상태**: 이 문서의 명령과 설정은 코드에서 확인했고, 점검·백업·복구 절차는 시험으로 검증했다. 그러나 **실제 배포 환경에서 실행해 본 적은 없다**(배포 대상 정보 없음 — `docs/… |
| `STORY_VIDEO.md` | 스토리 → 영상(길이 지정) (R-ENGINE-17) — `app/story_video.py` | 자체 코드(AI·네트워크 없음). 이야기를 문장으로 나눠 장면을 만들고, **전체 길이(1~60초)** 를 장면에 나눠 주고, 문장을 자막으로 넣어 **서버에서 MP4**(H.264, `video_… |
| `TEAM_JOBS.md` | 팀 작업 보드 서버 (R-TEAM-01) — `app/team_jobs.py` | 홈페이지 작업실 홈 "팀 작업 보드"(`#tb`)가 읽고 쓰는 **작업(job) 레코드·상태 이력·의견·팀 조회·주간 요약**. 화면 필드 대응: `t→title, w→workroom, u→owne… |
| `THIRD_PARTY_FONTS.md` | 서드파티 글꼴 (자막용) | / 항목 / 내용 / |
| `UPSCALE_EVAL.md` | 업스케일 (E-09d · 레인 3) | `app/upscale.py` — 사진 단계(`photo-steps`)의 새 연산 `upscale`(`factor_pct` 100~400, 기본 200 = 가로세로 2배 / `sharpen_pct`… |
| `VERSIONING.md` | 버전 및 문서 관리 규칙 | / 식별자 / 형식 / 목적 / 증가 기준 / |
| `VIDEO_MP4.md` | 실제 MP4 출력 (레인 4 · E-08a) | `ai_creator_studio_backend_starter/app/video_mp4.py` — 정지 그림 1~8장을 카메라 움직임이 있는 **실제 MP4**로 만든다. AI·외부 공급자·네트워크… |
| `VOICE_DIFFERENTIATION.md` | 한국어 여성 목소리 차별화 (서아·다인·유진·단아) | edge-tts가 제공하는 한국어 여성 음성은 `ko-KR-SunHiNeural` 하나뿐이라, 서아·다인·유진·단아가 |
| `WORK_ITEMS_CONTRACT.md` | 작업 항목(내 작업) 연결 계약표 — `AIS_API.work.*` ↔ 서버 `work-items` (R-069) | 서버: `/v1/workspaces/{작업공간 ID}/work-items`. 홈페이지의 `company` = 작업공간 ID. 권한은 라이브러리와 같음(읽기: 보기 이상, 쓰기: 편집자 이상, 관리자… |
