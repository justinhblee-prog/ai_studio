# 외부 배포 안내 — Cloudflare Pages(웹) + Render(서버) + PC 시착 엔진(터널)

기준: 브랜치 `local-vton-provider`. 이 문서는 **절차**이고, 저장소에 준비된 파일은 아래와 같다. 실제로 Cloudflare·Render 계정에 올려 본 것은 아니다
(이 저장소를 만든 환경에서는 그 계정에 접근하지 않았다 — 확인한 것과 확인하지 않은 것을 아래 §9에 나눠 적었다).

| 무엇 | 어디 | 저장소 파일 |
|---|---|---|
| 웹 화면(정적 사본) | Cloudflare Pages (무료 플랜으로 충분) | `site/`, `site/_headers`, `site/_redirects`, `wrangler.jsonc` |
| 엔진 서버(API) | Render / Railway / Fly.io (Docker) | `render.yaml`, `ai_creator_studio_backend_starter/Dockerfile.api` |
| 시착 엔진(FASHN VTON, GPU) | 이 PC + Cloudflare Tunnel (또는 FASHN 유료 API) | `tools/local_vton_service.py`, `tools/start_local_vton_tunnel.sh` / `.ps1` |

## 0. 왜 이렇게 나누나

- 이 저장소의 `site/`는 **웹페이지만** 있는 정적 사본이다(로그인·시착·3D는 원래 별도 서버가 필요하다).
- **Cloudflare Workers 에는 Python 백엔드를 올릴 수 없다.** 그래서 웹은 Cloudflare Pages(정적), 서버는 Python을 그대로 돌릴 수 있는
  Docker 호스트(Render), GPU가 필요한 시착 엔진은 이 PC에 두고 터널로 잇는다. Vercel은 쓰지 않는다(요청). `site/vercel.json`은 예전 파일이
  남아 있는 것이며, 같은 매핑을 담고 있어 Vercel로 다시 돌아가도 그림이 뜬다.
- 유료 호출을 원하지 않으면 시착을 `local_vton`(이 PC)으로, 원하면 `fashn`(유료 API)으로 둔다. 둘 다 §4·§5에 있다.

## 1. 웹: Cloudflare Pages

```bash
# 저장소 루트에서 (wrangler.jsonc 의 pages_build_output_dir = "site" 를 읽는다)
npx wrangler login
npx wrangler pages deploy              # 첫 배포에서 프로젝트를 만들거나 기존 이름을 쓴다
npx wrangler pages dev                 # 올리기 전에 로컬에서 규칙까지 확인
```

대시보드로 하려면: Pages → Create → Connect to Git → 이 저장소, **Build command 비움**, **Build output directory `site`**.
`wrangler.jsonc`의 `name`(현재 `ai-studio-site`)이 프로젝트 이름이므로, 다른 이름을 쓰려면 그 값을 바꾼다.
주소는 `https://<프로젝트>.pages.dev` (또는 붙인 도메인) — §3의 `APP_CORS_ORIGINS`에 이 값을 쓴다.

`site/`에는 두 규칙 파일이 있다.

- `_headers` — 캐시·보안 헤더(`_blob_*` 는 1년 immutable, HTML은 매번 확인). CSP는 넣지 않았다(화면 자체 인라인 스크립트가 있어
  사이트 전체를 시험한 뒤에만 넣을 수 있다).
- `_redirects` — 사이트가 그림을 `/_blob/<해시>` 로 부르는데 정적 호스트에는 그 주소를 답하는 코드가 없으므로, 해시마다 실제 파일로
  **rewrite(200)** 한다. 795줄이고 **손으로 고치지 않는다**: 그림을 넣거나 뺐으면(모델 사진 업스케일 `tools/upscale_models.py`,
  도감 사진 `tools/build_catalog_blobs.py`, 사본 교체) 아래를 다시 돌린다.

```bash
python tools/pages/gen_blob_routes.py          # site/_redirects 와 site/vercel.json 을 다시 씀
python tools/pages/gen_blob_routes.py --check   # 사본과 규칙이 어긋나면 exit 1 (CI e2e 도 같은 것을 단언한다)
```

이 매핑이 없던 동안(이전 사본) 모델 36명의 사진은 `_blob_hires/` 에만 파일이 있어 정적 배포에서 **빈 카드**로 떴다. 지금은 모델의 썸네일
주소도 그 모델의 전체 사진으로 답한다(로컬 시연 서버 `tools/run_demo.py` 와 같은 규칙).

GitHub Pages 로 올리는 길도 그대로 남아 있다: `tools/pages/build_pages.py`(`_blob_hires` 포함, 썸네일→전체 사진 대체 포함) +
`tools/pages/publish_pages.ps1`(gh-pages 브랜치로 force-push).

## 2. 서버: Render (Docker, GPU·Blender 없이)

Render 대시보드 → **New → Blueprint** → 이 저장소 → Apply. `render.yaml` 이 아래를 만든다.

- 서비스 `ai-studio-api`, `ai_creator_studio_backend_starter/Dockerfile.api` (API만; bpy/Blender 없음 → 약 200MB)
- 헬스 체크 `/health`, 디스크 `/data` (라이브러리 사진·DB·출력)
- 첫 적용 때 물어보는 값(`sync: false`): `FASHN_API_KEY`, `PUBLIC_API_BASE_URL`, `LOCAL_VTON_BASE_URL`, `LOCAL_VTON_TOKEN`,
  `APP_CORS_ORIGINS`, `ASSET_API_TOKENS`

| 환경변수 | 값 | 설명 |
|---|---|---|
| `PROVIDER_MODE` | `fashn` 또는 `local_vton` | `fashn`=유료 API, `local_vton`=이 PC(터널 필요) |
| `FASHN_API_KEY` | 비밀 | `PROVIDER_MODE=fashn` 일 때만 |
| `PUBLIC_API_BASE_URL` | `https://<서비스>.onrender.com` | FASHN이 입력 사진을 **이 주소로** 받아 간다(서명 링크). 비우면 유료 시착이 입력을 못 받는다 |
| `LOCAL_VTON_BASE_URL` | `https://<터널 주소>` | `PROVIDER_MODE=local_vton` 일 때. `http://host.docker.internal:8900` 은 이 PC 안에서만 통한다 |
| `LOCAL_VTON_TOKEN` | 비밀 | 엔진이 요구하는 토큰(`X-Local-Token`) |
| `APP_CORS_ORIGINS` | `https://<프로젝트>.pages.dev` | 없으면 브라우저가 서버 응답을 못 읽는다(§3) |
| `ASSET_API_TOKENS` | `토큰:사용자ID` | 사이트의 엔진 패널이 쓰는 베어러 토큰. 예: `9f3...c1:owner-1` |
| `ASSET_SIGNING_SECRET` | 자동 생성 | 미리보기 서명 링크의 비밀값 |
| `RENDER3D_ENABLED` | `0` | 이 호스트에는 Blender가 없다 → 3D 렌더 경로는 409 `RENDER3D_CLOSED`, 나머지는 정상 |

Railway: New Project → Deploy from repo → Dockerfile 경로에 `ai_creator_studio_backend_starter/Dockerfile.api`, Root Directory
`ai_creator_studio_backend_starter`, Volume을 `/data`에 붙이고 `PORT`는 Railway가 준다(이미지가 `$PORT`를 읽는다).
Fly.io: 같은 Dockerfile로 `fly launch --dockerfile ai_creator_studio_backend_starter/Dockerfile.api`, `fly volumes create` 후 `/data` 마운트.

**올린 뒤 확인**

```bash
curl -s https://<서비스>.onrender.com/health        # {"ok": true, "version": "..."}
open https://<서비스>.onrender.com/docs             # API 문서
```

**사이트가 쓸 작업공간과 토큰** (서버에는 계정 가입 화면이 없다 — 운영자가 정한다)

```bash
# 1) 서버 환경변수 ASSET_API_TOKENS = "<토큰>:<사용자ID>" 를 넣고 재시작
# 2) 그 토큰으로 작업공간을 하나 만든다
curl -s -X POST https://<서비스>.onrender.com/v1/workspaces \
  -H "Authorization: Bearer <토큰>" -H "Content-Type: application/json" \
  -d '{"workspace_id":"ws-demo"}'
```

## 3. CORS — 정적 사이트와 다른 주소의 서버

브라우저는 `https://<프로젝트>.pages.dev` 에서 `https://<서비스>.onrender.com` 으로 요청하므로 **다른 출처**다. 서버가 허용하지 않으면
화면에는 "연결 안 됨"만 보인다(오류 내용은 브라우저가 감춘다). 그래서:

- `APP_CORS_ORIGINS=https://<프로젝트>.pages.dev` (끝 슬래시 없이, 여러 개는 쉼표로. 미리보기 배포 주소도 쓰려면 그것도 추가)
- NEXUS 워크스페이스(`https://neural-network-justinhblee-9540.vercel.app`)는 같은 API를 브라우저에서 호출하는 1차 앱이라 `app/config.py`의 `FIRST_PARTY_CORS_ORIGINS`에 내장되어 있어 `APP_CORS_ORIGINS`에 따로 넣지 않아도 CORS가 허용된다(정확한 출처만, 와일드카드 없음).
- 같은 목록이 **서명된 미리보기 그림**(R-035)의 출처 검사에도 쓰인다(`PREVIEW_ALLOWED_ORIGINS`) — 목록이 비어 있으면 그 검사는 꺼진다. 내장 1차 출처는 이 그림 출처 검사에는 더해지지 않는다.
- 확인: 브라우저 개발자도구 콘솔에서 `fetch('https://<서비스>.onrender.com/health').then(r=>r.json())` — 값이 보이면 통과,
  `CORS` 오류면 목록에 그 사이트 주소가 없는 것이다.

## 4. 사이트에서 서버 연결하기 (주소 넣고 저장·시험)

시착(`ko/tryon-studio.html`, `en/tryon-studio.html`)·포토(`ko/studio.html`, `en/studio.html`)·비디오(`ko/studio-video.html`, `en/studio-video.html`) 화면에 **"엔진 서버 연결 (외부 서버 주소 넣기)"**
접이식 패널이 있다(`site/assets/ais_engine_conn.js`).

1. 서버 주소 `https://<서비스>.onrender.com`, 작업공간 ID `ws-demo`, 토큰을 넣는다.
2. **연결 시험** — `GET /health` 로 서버가 닿는지, 토큰이 있으면 `GET /v1/auth/me` 로 토큰이 통하는지까지 본다. 통하면 그대로 저장된다.
3. 저장한 값은 **그 브라우저의 localStorage**(`ais_engine_conn`)에만 남고, `window.AIS_LIVE_CONFIG` 로 올라가 화면의 라이브 연결이 그대로 쓴다.
   새로고침하면 모든 작업실에 적용된다. **지움**을 누르면 서버 연결이 사라지고 화면은 원래(서버 없음) 동작으로 돌아간다.
4. 로컬 시연(`tools/run_demo.py`)은 이 패널 없이 설정을 페이지에 직접 넣는다. 패널은 이미 값이 있으면 그것을 덮지 않는다.

### 아나운서 음성 먼저 듣기 (서버 TTS)

Video Studio 립싱크의 **음성 먼저 듣기 (TTS)**는 엔진 서버가 연결돼 있으면 서버의 `POST /v1/tts`
(edge-tts, API 키·호출 비용 없음, 같은 Bearer 토큰 필요, 대본 2000자·분당 기본 20회 제한)가
MP3를 만들어 돌려주므로 **집 PC가 꺼져 있어도** 공개 페이지에서 들을 수 있고, 그 파일이 립싱크
입력으로 이어진다. 서버 연결이 없거나 합성에 실패하면 브라우저 내장 음성으로 대본을 읽어 주지만
파일로 저장되지 않아 립싱크 입력으로는 쓸 수 없다. 립싱크 영상 만들기 자체는 여전히 집 PC
MuseTalk 워커(8902)가 필요하다. 대본 텍스트는 음성 합성을 위해 Microsoft Edge 음성 서비스로
전송되며 서버에 저장하지 않는다.

## 5. 시착 엔진: 이 PC를 터널로 열기 (또는 FASHN API)

**A. 이 PC의 엔진 (무료, GPU 필요)**

```bash
# Linux/macOS/WSL
./tools/start_local_vton_tunnel.sh --python /path/to/fashn-vton-1.5/.venv/bin/python --weights-dir /path/to/fashn-vton-1.5/weights
# Windows PowerShell
.\tools\start_local_vton_tunnel.ps1 -Python C:\dev\fashn-vton-1.5\.venv\Scripts\python.exe -WeightsDir C:\dev\fashn-vton-1.5\weights
```

스크립트가 하는 일: ① 엔진 토큰을 만들어 출력(서버의 `LOCAL_VTON_TOKEN` 에 같은 값) ② 엔진을 `127.0.0.1:8900` 에 토큰과 함께 켜고
`/health` 확인 ③ `cloudflared tunnel --url http://127.0.0.1:8900` 로 https 주소를 받아 출력 → 그 주소가 `LOCAL_VTON_BASE_URL`.

- **토큰은 필수다.** 터널 주소는 인터넷에 열려 있고, 토큰이 없으면 주소를 아는 누구나 이 PC의 GPU로 시착을 돌릴 수 있다.
  그래서 스크립트는 항상 토큰을 만들고, 엔진은 `127.0.0.1` 에만 바인딩한다(포트를 방화벽에서 열지 않는다).
- 빠른 터널(`--url`) 주소는 **켤 때마다 바뀐다.** 고정 주소가 필요하면 named tunnel(`cloudflared tunnel create`)로 바꾼다.
- 이 PC가 꺼지거나 스크립트 창을 닫으면 시착만 실패하고, 나머지 화면(라이브러리·포토·마켓)은 계속 동작한다.
- 엔진은 결과를 128비트 난수 ID로만 내준다(`GET /result/<id>.png`). 터널을 열어도 결과 주소를 모르면 접근할 수 없다.
- 첫 요청은 모델을 GPU에 올리느라 20~40초 걸릴 수 있다(작업 하나씩 처리).

**B. FASHN 유료 API (GPU 없이)**

`PROVIDER_MODE=fashn`, `FASHN_API_KEY`(비밀), `PUBLIC_API_BASE_URL`(서명된 입력 링크를 FASHN이 받아 갈 이 서버 주소)만 있으면 된다.
PC·터널이 필요 없다. 호출은 유료이고, 엔진 라이선스 검토 상태는 `docs/ENGINE_LICENSES.md` 를 본다.

## 6. 확인 체크리스트 (배포 뒤 이 순서로)

1. `curl https://<서비스>/health` → `{"ok": true, ...}`
2. 사이트 첫 화면이 열리고 **모델 36명의 카드에 사진**이 보인다(정적 그림 매핑 확인, §1)
3. 시착 화면 → 엔진 패널 → 주소·작업공간·토큰 → **연결 시험** → "연결되었습니다"
4. 라이브러리에 모델 사진 1장과 옷 사진 1장을 올리고(권리 확인 체크) **착용 이미지 만들기** → 결과 1장
   - `PROVIDER_MODE=local_vton` 이면 이 PC의 엔진 로그에 작업이 찍힌다. 실패하면 `LOCAL_VTON_UNREACHABLE`/`LOCAL_VTON_HTTP_ERROR` 코드가 화면에 뜬다
   - 얼굴·머리·배경은 원본 사진 그대로이고 옷만 바뀌어야 한다(§7)
5. 새로고침해도 서버 연결이 남아 있는지(localStorage), **지움** 뒤에는 "서버 연결 없음" 안내로 돌아가는지

## 7. 시착 결과의 얼굴 유지 (이번에 고친 것)

`tools/local_vton_service.py` 의 `_restore` 는 모델이 다시 그린 그림 위에 **원본 사진의 픽셀**을 되돌린다. 이번에 바뀐 점:

- **얼굴·머리 강제 보호**: `fashn_human_parser` 의 `face`/`hair`/`hat`/`sunglasses`(그 파서 판에 실제로 있는 라벨만)를 여유 있게 넓혀
  마스크에서 **완전히 제외**한다. 모델이 목·어깨·후드·칼라로 턱선이나 머리카락을 덮어도 원본 얼굴이 100% 남는다.
- **경계 페더 수정**: 이전 코드는 0/1 마스크를 `cv2.GaussianBlur` 에 uint8로 넣어 반올림으로 값이 다시 0/1이 됐다(경계가 딱딱했다).
  지금은 float 마스크를 흐리게 만들어 경계가 부드럽다.
- **실패를 삼키지 않음**: SR(`_sr_up`)이 실패하면 경고만 남기고 계속, 파서가 실패하면 **얼굴은 사진 위쪽에서, 옷은 가운데 띠에서** 가져오는
  폴백(`_geometric_restore`)으로 처리한다. 그래도 안 되면 마지막 수단으로 모델 그림을 그대로 돌려주되 `ERROR` 로그를 남긴다.
  (이전에는 `except Exception: pass` 로 조용히 변형된 얼굴이 나갔다.)
- **큰 사진**: 마스크 계산을 numpy만으로 바꾸면서 흐림이 한 번에 `(화소 수 × 커널)` 짜리 배열을 만들던 것을 tap 단위로 나눴다.
  이전에는 4000×6000 사진에서 5.4GB 할당으로 복원이 실패했고(→ 변형된 얼굴이 나가던 경로), 지금은 24MP 도 9초·1.5GB 로 끝난다
  (576×768 은 0.07초, 1920×2560 은 1초 — 이 PC 아닌 환경에서 잰 값).
- 회귀 시험: `ai_creator_studio_backend_starter/tests/test_local_vton_restore.py` (얼굴·머리 픽셀이 원본과 같은지, SR 실패·파서 실패 폴백,
  큰 마스크에서 흐림이 메모리를 터뜨리지 않는지).
- 끄기: 작업별 `restore=0` 또는 `VTON_RESTORE=0`.

## 8. 이 구성에서 안 되는 것

- **3D 렌더(Blender/MakeHuman)**: `Dockerfile.api` 에는 없다 → `RENDER3D_ENABLED=0`, 그 경로만 409. 필요하면 GPU 호스트에서
  `Dockerfile`(bpy 포함)로 올리거나 이 PC에서 돌린다.
- **SQLite 한 개 인스턴스**: 디스크 하나에 파일 DB라 인스턴스를 2개로 늘릴 수 없다(늘리려면 PostgreSQL — `docs/POSTGRES_RACE_PRIMITIVES.md`).
- **무료 인스턴스**: 디스크를 붙이려면 유료 플랜이다. 무료로 쓰면 배포·재시작마다 라이브러리와 DB가 사라진다.
- **턴널 의존**: `local_vton` 은 이 PC가 켜져 있어야 한다. 항상 켜 두기 어려우면 FASHN(§5-B).
- **이미지에서의 CORS·서명 링크**: 사이트 주소를 `APP_CORS_ORIGINS` 에 넣지 않으면 화면은 "연결 안 됨"만 보여 준다.

## 9. 이번에 확인한 것 / 확인하지 않은 것

확인함(로컬): `tools/pages/gen_blob_routes.py --check` 통과(795개 주소), `ai_creator_studio_3d_viewer/e2e/site_flow.mjs` 10/10
(단계 수는 그대로 두고 두 확인을 기존 단계에 넣었다 — 그림 주소 795개가 모두 실제 파일로 풀리는지·모델 36명의 썸네일과 전체 주소,
엔진 패널의 저장·연결 시험·지움). 또 `_redirects`/`_headers` 는 wrangler 3.114.0 이 `Parsed 795 valid redirect rules` /
`Parsed 8 valid header rules` 로 읽었다(형식 확인). `layout_flow.mjs` 13/13, `test_local_vton_restore.py` 9개,
그 밖에 정적 서버에서 `/_blob/<해시>` 로 모델 사진이 1920px 로 실제로 떠오르는 것(브라우저 `naturalWidth` 확인),
백엔드 pytest 및 docs 색인 검사(§10 명령).

확인하지 않음: Cloudflare Pages·Render·Railway·Fly.io 에 실제로 올린 결과(wrangler 의 로컬 dev 서버는 이 환경에서 포트가 열리지 않아
화면 확인까지는 못 했다 — 규칙 파일 파싱까지만), 실제 FASHN 유료 호출, 실제 GPU에서의 얼굴 유지 눈검사
(이 환경에는 GPU·파서 가중치·Cloudflare 계정이 없다). 그림 주소 매핑과 패널 동작은 e2e 로 확인했지만, 호스트의 `_redirects` 처리 결과는
`npx wrangler pages dev` 로 한 번 보는 것이 좋다. `tools/start_local_vton_tunnel.ps1` 은 이 환경에 PowerShell 이 없어 **실행해 보지 못했고**
(문법·흐름만 검토), `.sh` 도 cloudflared 가 없어 **터널이 실제로 열리는 것까지는 확인하지 못했다**(토큰 생성·엔진 기동·/health 대기까지의
흐름만 코드로 검토). 두 스크립트는 처음 쓸 때 터널 주소가 실제로 찍히는지 눈으로 확인한다.

## 10. 검사 명령

```bash
python ai_creator_studio_backend_starter/scripts/docs_check.py --check          # 이 문서가 색인에 있는지
python tools/pages/gen_blob_routes.py --check                                   # 그림 주소 규칙이 사본과 맞는지
cd ai_creator_studio_backend_starter && .venv/bin/python -m pytest -q tests/test_local_vton_restore.py
cd ai_creator_studio_3d_viewer && node e2e/site_flow.mjs                        # Playwright 필요
```

## 11. 막혔을 때

| 증상 | 원인·해결 |
|---|---|
| 모델 카드가 빈칸 | `_redirects` 가 낡음 → `python tools/pages/gen_blob_routes.py` 후 다시 배포 |
| 화면에 "연결 안 됨"만 | ① 서버 꺼짐 ② 주소 오타(끝 `/` 없이) ③ `APP_CORS_ORIGINS` 에 사이트 주소 없음 ④ 토큰 거절 |
| `LOCAL_VTON_UNREACHABLE` | 터널 창이 닫혔거나 터널 주소가 바뀜(빠른 터널은 재시작마다 바뀐다) → 새 주소를 `LOCAL_VTON_BASE_URL` 에 |
| `LOCAL_VTON_HTTP_ERROR` (401) | 엔진 토큰과 `LOCAL_VTON_TOKEN` 이 다름 |
| 시착은 되는데 3D 버튼이 409 | 이 호스트에 Blender 없음(정상, §8) |
| 재배포 뒤 라이브러리가 비어 있음 | 디스크가 `/data` 에 붙지 않았거나 무료 인스턴스 |
| `/docs` 는 열리는데 화면이 안 됨 | `PUBLIC_API_BASE_URL` 미설정(FASHN 입력 링크), 또는 정적 사이트의 캐시 → 새로고침 |
