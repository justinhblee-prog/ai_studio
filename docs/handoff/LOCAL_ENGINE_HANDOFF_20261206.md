# 로컬 엔진 데모 인수인계 (2026-12-06)

다른 AI(또는 사람)가 이 작업을 바로 이어받을 수 있게 정리한 문서입니다. 상세 작업 기록은 `docs/LOCAL_ENGINE_DEMO_20261205.md`, 이 문서는 "지금 어디까지 왔고, 무엇을 조심하고, 다음에 무엇을 할지"에 집중합니다.

## 1. 목적과 사용자

- 사용자: 한국어 사용자. 프로젝트 "AI Creator Studio"(패션 B2B: 사진→3D, 가상 시착, 영상).
- 이번 단계의 목표: 사용자 PC(Windows, RTX 3070 Ti Laptop 8GB, RAM 64GB)에서 **실제 로컬 엔진**을 기존 사이트 UI에 연결한다.
  흐름: 모델 사진 + 옷 사진 → 시착 이미지("작업 결과") → "3D로 만들기" → 3D Studio에서 GLB.
- 이것은 **데모용**이다. 운영(프로덕션) 경로가 아니다.
- 저장소: https://github.com/justinhblee-prog/ai_studio, 브랜치 `local-vton-provider`. PC 작업 폴더 `C:\dev\ai_studio_wt\local_vton`.
- 최신 커밋: `a91a1e4` (엔진 전환 시 콘솔 창 안 뜨게 수정), 그 앞 `7a6ba85` (3D 엔진 TRELLIS.2로 교체). 모두 푸시됨.

## 2. 현재 상태 한눈에

| 항목 | 상태 |
|---|---|
| 시착 → 3D 전체 흐름(브라우저) | 동작 확인됨 (시착 66~106초, 3D 첫 회 약 239초, 페이지 오류 없음) |
| 시착 엔진 FASHN VTON v1.5 (포트 8900) | 동작. **품질이 사용자 기대에 못 미침 (아래 7장, 진행 중)** |
| 3D 엔진 TRELLIS.2 (포트 8901) | 동작. 이전 엔진들보다 확실히 좋음. 라이선스 주의(8장) |
| 엔진 자동 전환 | 동작. 창이 안 뜨는 것까지 확인 (새 창 0개) |
| 영어 페이지(`site/en`) | 연결 안 함 (한국어 `site/ko`만) |
| 전체 테스트 스위트(221개 파일) | 확인 못 함 (Windows에서는 `fcntl` 때문에 못 돌림, 과거엔 Docker로 일부 실행) |
| 기본 라이브러리 옷 이미지 | 시트(3×3)를 낱개로 잘라서 연결함 (상의 18, 하의 9, 원피스 9). 데모용 이미지이고 실제 상품 사진은 아님 |

사용자가 마지막으로 선택한 시착 불만 4가지(복수 선택): **옷이 이상하게 입혀짐 / 얼굴·몸이 변형됨 / 옷 사진 자체가 문제 / 화질이 낮고 흐림**. 즉 시착 품질 전반의 보강을 요구하고 있다. "보강 많이 필요해"라고 말했다.

## 3. 구성과 경로 (PC)

| 부분 | 내용 | 위치 |
|---|---|---|
| 시착 엔진 | FASHN VTON v1.5 서비스, 포트 8900 | `C:\Users\justo\fashn-vton-1.5` (`.venv`, 가중치 포함), 서비스 코드는 저장소 `tools/local_vton_service.py`의 사본 |
| 3D 엔진 | TRELLIS.2 4B 서비스, 포트 8901 | `C:\dev\ais_local\trellis2` (포크 `IgorAherne/TRELLIS.2-stableprojectorz`, Python 3.11 venv, torch 2.8+cu128), 서비스 코드 `tools/local_i23d_service.py`의 사본이 같은 폴더에 있음 |
| 서버 | Docker 컨테이너 `ais-engine-demo` (포트 8800), 공급자 `local_vton`, `local_i23d`. 컨테이너는 `host.docker.internal`로 PC 엔진에 접속 | `app/providers/local_vton.py`, `local_i23d.py` |
| 데모 서버 | 페이지 서버(포트 4782)+엔진 전환 | `tools/run_demo.py` |
| 화면 | 시착 페이지, 3D Studio | `site/ko/tryon-studio.html`, `site/ko/studio-3d.html` |
| 보조 파일 | 검증·실험 스크립트와 결과물 | `C:\dev\ais_local\` (`e2e_flow.py`, `e2e_3d.py`, `tryon_variants.py`, `cmp\`, `start_demo.ps1` 등) |
| 사용자 이미지 | 모델 사진·옷 사진 | `C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio\` (`images\library\model-01..03.png`, `gen\garments_20261122\...`) |

GPU가 8GB라서 **시착 엔진과 3D 엔진을 동시에 못 올린다.** 데모 서버가 `/__engine/vton`, `/__engine/i23d`(요청 헤더 `X-Ais-Demo: 1` 필수)로 한쪽을 끄고 다른 쪽을 켠다. 페이지가 필요할 때 자동으로 호출한다.

## 4. 켜고 끄는 방법

데모 서버 시작 (PowerShell, `C:\dev\ais_local\start_demo.ps1`과 같은 내용):

```powershell
cd C:\dev\ai_studio_wt\local_vton
$env:AIS_DEMO_PROVIDER='local_vton'
$env:AIS_LOCAL_I23D_URL='http://host.docker.internal:8901'
$env:AIS_DEMO_IMAGES='C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio'
$env:AIS_ENGINE_SWITCH='1'
& C:\dev\ais_local\i23d\venv\Scripts\python.exe tools\run_demo.py
```

- 접속: http://127.0.0.1:4782/ko/tryon-studio.html
- Docker Desktop이 켜져 있어야 한다. 켜면 사용자 PC의 **다른 프로젝트 컨테이너(supabase, itsaplan 등)도 같이 시작**된다.
- 숨김 창으로 띄울 때는 `Start-Process -WindowStyle Hidden ...` 사용.
- 엔진을 수동으로 켜려면: 시착은 `fashn-vton-1.5\.venv\Scripts\python.exe local_vton_service.py`, 3D는 `trellis2\venv\Scripts\python.exe local_i23d_service.py`.
- 엔진 전환 직접 호출: `Invoke-WebRequest http://127.0.0.1:4782/__engine/i23d -Headers @{'X-Ais-Demo'='1'}` (3D 엔진은 모델 로딩 때문에 약 70~100초 걸림).

## 5. 사용 흐름 (화면)

1. 시착 페이지에서 모델과 옷을 고르고 권리 확인을 체크한 뒤 버튼을 누른다. 5초 안의 재클릭은 무시된다(중복 작업 방지).
2. 진행 문구, 끝나면 "시착 완료" 토스트와 왼쪽 아래 "3D로 만들기" 버튼이 나온다.
3. 버튼을 누르면 3D Studio로 이동해 결과 이미지로 3D를 만들고, "3D 완료" 문구가 나온다.

화면 구현 메모: 상태 문구는 닫힌 패널 안에 있어 안 보였기 때문에 고정 위치 토스트(`#aisToast`)로 보여준다. 시착→3D 전달은 `sessionStorage['ais_pending_3d']`. 페이지 스크립트의 `M`, `G`, `last` 등은 `var`라서 `window`에 없다.

## 6. 엔진별 상세

### 6.1 시착: FASHN VTON v1.5 (로컬)
- 서비스 API: `POST /jobs`(multipart `person`, `garment`, `category` + 선택 `steps`, `guidance`, `segfree`, `gtype`, `noprep`, `seed`) → `{"id": ...}`, `GET /jobs/{id}`(`status`: queued/running/succeeded/failed), `GET /result/{id}.png`.
- 출력 약 576×864. 현재 기본값: `garment_photo_type=flat-lay`, `num_timesteps=30`, `guidance_scale=1.5`, `segmentation_free=True`, `seed=42`.
- 서비스가 옷 사진을 자동 전처리한다(`_prep_garment`: 모서리 배경색 기준 자동 자르기, 3:4 비율로 패딩, 높이 1024 이상으로 확대). 환경변수 `VTON_GARMENT_TYPE`, `VTON_PREP`, `VTON_STEPS`, `VTON_GUIDANCE`, `VTON_SEGFREE`, `VTON_SEED`로도 조절.
- 한 건 약 40초(엔진이 켜져 있을 때).

### 6.2 3D: TRELLIS.2 4B (로컬)
- 서비스 API: `GET /health`, `POST /convert`(multipart `image`, 선택 헤더 `X-Local-Token`) → GLB. 한 번에 한 건(바쁘면 429).
- 환경변수: `I23D_FACES`(기본 60000), `I23D_TEXTURE_SIZE`(2048), `I23D_PIPELINE`(1024_cascade), `I23D_SEED`(42).
- 포크의 Windows 패치(`pipeline_worker._apply_patches`, flex_gemm의 triton 대체)를 서비스가 호출한다. 없으면 GLB 변환에서 `kernels.triton` 오류.
- 생성 단계 GPU 메모리 최대 약 3.2GB. 서비스 기동 약 70초, 변환 약 50~90초, GLB 약 9.5MB.
- 모델은 Hugging Face `microsoft/TRELLIS.2-4B`를 처음 실행 때 자동으로 받는다(인증 불필요).

### 6.3 버린 3D 엔진과 이유
- TripoSR: 눕는 방향, 검은 재질, 얼굴·손 불량 → 삭제함.
- Stable Fast 3D(SF3D): 방향은 맞지만 저폴리곤(약 5천 정점). 대체 수단으로 `tools/local_i23d_service_sf3d.py`와 `C:\dev\ais_local\sf3d` 환경을 아직 남겨 둠(삭제 여부는 사용자 결정 대기).
- SPAR3D: SF3D와 큰 차이 없음, 옆면에서 팔이 튀어나옴. 환경 `C:\dev\ais_local\spar3d`는 남아 있음(Hugging Face 승인 필요 모델).
- 사용 불가: Hunyuan3D(라이선스가 한국 제외), LHM(14GB 이상), PSHuman(40GB 이상).

## 7. 지금 진행 중인 일: 시착 품질 개선

사용자가 4가지 불만을 모두 선택했다. 아래는 제 분석과 계획이며, **복원 합성은 적용됨(7.1). 나머지는 미적용.**

원인 가설과 대응 후보:
1. **얼굴·몸 변형**: 현재 `segmentation_free=True`라서 사진 전체를 다시 생성한다. 옷 영역 밖(얼굴, 손, 다리, 배경)은 원본 픽셀을 되돌려 붙이는 합성(마스크 기반)을 추가하면 변형이 사라질 가능성이 크다. 사람 분할 마스크가 필요하다.
2. **옷이 이상하게 입혀짐 / 핏**: `segfree` 끄기, `steps`·`guidance` 조정, 옷 종류별 `gtype`(flat-lay / model) 선택을 비교 실험 중.
3. **옷 사진 문제**: 기본 라이브러리의 옷 항목 4개(`gar_tops_01`, `gar_tops_02`, `gar_bottoms_01`, `gar_dresses_01`)는 여러 벌이 한 장에 든 시트다. 단품으로 자르거나 실제 단품 사진으로 교체해야 한다. 라이브러리 이미지 102장이 없다(`LIBRARY_IMAGE_SPEC.md` 참고).
4. **낮은 화질**: 출력이 576×864. 후처리 초해상(예: Real-ESRGAN류)이나 얼굴 복원을 붙이는 방법. 설치할 때 PC의 네트워크는 열려 있다(샌드박스는 막혀 있음).
5. 유료 대안: FASHN Try-On Max(1크레딧 약 $0.075, 1K 균형 2크레딧, 4K 고품질 5크레딧). 사용자가 "유료는 지금은 skip"이라고 했다. 로컬로 한계가 확인되면 다시 제안.

진행 중이던 실험: `C:\dev\ais_local\tryon_variants.py`가 같은 사진(`model-01.png` + `cmp\red_tee_garment.png`)으로 변형 4개를 돌린다 — `v0_default`, `v1_segfree0`, `v2_steps50`, `v3_steps50_g2`. 결과는 `C:\dev\ais_local\cmp\tryon_*.png`. 로그 `tryon_var.log`. 결과를 원본·옷 사진과 나란히 놓고 비교해서 가장 나은 설정을 정하면 된다. (이 문서를 쓰는 시점에 v0, v1은 완료, v2, v3는 진행 중이었음.)

권장 순서: (a) 설정 비교 [완료] → (b) 옷 밖 영역 원본 복원 합성 [완료] → (c) 단품 옷 이미지 정리 → (d) 옷 영역 초해상 → (e) 사용자와 같은 사진으로 비교해 확인.

### 7.1 진행 결과 (2026-12-06 오후)

비교 실험(같은 사진 `model-01.png` + `cmp\red_tee_garment.png`, 결과 `cmp\tryon_*.png`):

| 변형 | 소요 | 결과 |
|---|---|---|
| v0 기본 (steps 30, segfree 켬) | 39초 | 얼굴·머리·손·청바지 주름이 원본과 조금씩 달라짐, 576×768로 흐림 |
| v1 segfree 끔 | 39초 | 포즈와 청바지가 더 달라져서 오히려 나쁨 |
| v2 steps 50 | 70초 | v0와 눈에 띄는 차이 없음 (시간만 2배) |
| v3 steps 50 + guidance 2.0 | 69초 | v2와 비슷 |
| **v4 복원 합성 (채택)** | 39초 | 얼굴·머리·손·다리·신발·배경이 원본과 동일, 해상도 1086×1448 |

결론: 설정(steps, guidance, segfree)을 바꿔도 "전체를 다시 그리는" 한계는 안 없어진다. **옷 영역 밖을 원본 픽셀로 되돌려 붙이는 합성(복원)이 핵심 해법이다.**

구현(`tools/local_vton_service.py`의 `_restore`, 적용 완료·푸시됨):
- 파이프라인에 이미 들어 있는 사람 분할 모델(`_pipeline.hp_model`, `fashn-human-parser`)로 원본과 결과 양쪽에서 옷 영역(상의면 top/dress/scarf + arms, 하의면 skirt/pants/belt + legs, 원피스면 둘 다)을 구해서 합친다.
- 그 영역은 모델 결과, 나머지는 원본으로 한다. 경계는 약간 넓히고 부드럽게 섞는다.
- 모델 결과(576×768)는 원본 크기로 키워서 쓰므로 출력이 원본 해상도(예: 1086×1448)가 된다.
- 끄려면 작업별 옵션 `restore=0` 또는 환경변수 `VTON_RESTORE=0`. 분할이 실패해도 원래 결과를 그대로 돌려준다.

아직 남은 것(사용자 불만 4가지 중):
- **옷 사진 문제**: 시트 분리로 해결(7.2). 실제 상품 사진으로의 평가는 남음.
- **옷이 이상하게 입혀짐/핏**: 옷 모양 자체(밑단 길이, 소매)는 모델이 정한다. 실제 상품 사진으로 평가 후 `gtype`(flat-lay/model) 선택과 옷 전처리를 조정.
- **화질**: 옷 영역은 모델 해상도(576×768)를 키운 것이라 상대적으로 부드럽다. 필요하면 옷 영역만 초해상(Real-ESRGAN류)을 적용.

### 7.2 옷 시트 분리 (2026-12-06 저녁)

- 기본 라이브러리의 옷 4장(`gar_tops_01/02`, `gar_bottoms_01`, `gar_dresses_01`)은 각각 3×3, 옷 9벌이 한 장에 든 시트였다. `tools/split_garment_sheets.py`로 칸별로 잘라 `gen/garments_*/single/gar_<종류>_<시트>_c<1..9>.png`(가로 순서)에 저장한다(OneDrive "1. AI Studio" 폴더 안, 원본 시트는 그대로).
- `tools/run_demo.py`의 `_pics()`가 낱개 이미지가 있으면 그걸, 없으면 시트를 쓴다. 라이브러리 항목 이름 순서(화이트 티셔츠, 블랙 티셔츠, 옥스퍼드 셔츠, 실크 블라우스, 케이블 니트, 네이비 니트...)가 시트의 가로 순서와 같아서 그대로 대응된다. 브라우저에서 확인함.
- 실제 질감이 있는 옷으로 같은 모델 사진에 시착한 결과(`cmp\tg_*.png`, 몽타주 `tg_sheet1/2.jpg`): 흰 티셔츠, 네이비 니트, 후디, 가죽 재킷, 트렌치코트, 청바지, 원피스 모두 옷의 색·질감·디테일이 잘 옮겨졌다. 트렌치코트, 청바지, 원피스가 특히 자연스럽다.
- 남은 한계: 후디와 흰 티셔츠가 몸에 꽉 붙는 핏으로 나온다(모델이 몸 형태에 맞추는 경향). 코트 이미지에 작은 반짝이 워터마크가 일부 남아 있다. 실제 상품 사진이 아니라 생성 이미지라서, 실제 상품 사진으로도 평가해야 한다.
- 시착 한 건: 엔진이 켜져 있으면 약 40초, 브라우저에서 엔진 전환 포함 약 70초.

## 8. 알려진 한계와 주의 (라이선스 포함)

- **nvdiffrast 라이선스**: TRELLIS.2 코드와 가중치는 MIT지만, 텍스처 굽기에 쓰는 `nvdiffrast`는 NVIDIA 소스 코드 라이선스(비상업용)다. 데모·내부 평가용으로는 무방, **유료 서비스 전에 NVIDIA 상용 확인이나 대체가 필요하다.**
- FASHN VTON v1.5, 모델 사진의 권리: 사용자가 모델 사진 3장의 사용권을 확정하지 않았다. 데모 한정.
- 처음 3D를 만들 때 엔진 전환·로딩 때문에 약 4분 걸린다. 사용자 안내 문구가 더 필요하다.
- GLB가 약 9.5MB로 웹 배포에는 무겁다(`I23D_TEXTURE_SIZE`, `I23D_FACES`를 줄일 것).
- 30벌 일괄 변환은 해 본 적 없다.

## 9. 함정과 교훈 (같은 실수를 반복하지 말 것)

- **검증을 겹쳐 돌리지 말 것.** 브라우저 검증이나 엔진 전환을 동시에 여러 개 돌리면 엔진이 서로를 꺼서 "3D가 안 뜬다"처럼 보인다(실제로 시간을 낭비했다).
- **엔진을 전환하면 사용자가 쓰고 있던 쪽이 끊긴다.** 사용자가 데모를 쓰는 중에 시험하다가 `LOCAL_I23D_UNREACHABLE` 오류를 일으킨 적이 있다. 시험 전에 사용자에게 알리거나, 끝나면 사용자가 쓰던 엔진(보통 3D)으로 되돌릴 것.
- **엔진을 `DETACHED_PROCESS`로 시작하지 말 것.** venv의 `python.exe`는 실제 파이썬을 한 번 더 실행하는 런처라서, 콘솔 없이 시작하면 자식이 새 콘솔 창을 연다(Windows 터미널 창이 뜸). `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP`을 쓴다(수정·검증 완료).
- Windows에서 파이썬 출력이 cp949라 `✅` 같은 문자에서 죽는다. `PYTHONIOENCODING=utf-8`을 지정할 것.
- PowerShell에서 인용·이스케이프가 자주 깨진다. 복잡한 것은 `.py`/`.ps1`/`.bat` 파일로 써서 실행한다. 한 번은 프로세스 종료 필터가 자기 자신의 명령줄에 걸린 적이 있다.
- 프로세스 목록이나 큰 폴더를 재귀로 나열하지 말 것(출력이 폭주해 도구가 실패함).
- 장시간 작업은 숨김 프로세스로 띄우고 로그 파일을 읽어서 확인한다.
- 테스트는 Windows에서 `fcntl` 때문에 못 돈다. Docker 안에서 실행.
- **샌드박스에서는 이 저장소에 푸시할 수 없다**(git 프록시 403, `add_repo` 거부). 푸시는 항상 **PC에서** 한다.
- 커밋 메시지 끝에 요구되는 줄을 붙인다: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` 와 `Claude-Session: <세션 주소>`.
- **토큰과 비밀번호는 채팅에 붙여넣게 하지 말 것.** Hugging Face 로그인은 PC에서 사용자가 직접 한다(이미 `C:\Users\justo\.cache\huggingface\token`에 저장됨). PC에는 GitHub 로그인도 저장돼 있다.
- 자동 권한 검사가 "출처를 검증하지 않은 외부 설치 파일 실행"을 한 번 막은 적이 있다. 사용자에게 위험을 설명하고 명시적 승인("1")을 받은 뒤 진행했다. 우회하려 하지 말고 사용자에게 물을 것.
- PC 제어 도구(데스크톱 연결)가 세션 중에 자주 끊긴다. 끊기면 사용자가 PC의 Claude 데스크톱 앱에서 "이 컴퓨터에 연결"을 다시 선택해야 한다. 끊긴 동안은 PC 작업을 못 한다고 솔직하게 알릴 것.

## 10. 사용자 선호 (대화에서 확인된 것)

- 한국어로 소통. 답은 짧고 결과 중심을 선호하지만, 원인·한계는 숨기지 않고 말해 주길 원함.
- 짧은 승인 표현을 자주 쓴다: "ㄱㄱ", "ㅇㅇ", "진행해" = 그대로 진행. "1" = 제시한 선택지 1번.
- 결정 이력: 유료 클라우드는 보류, 이전 엔진은 교체 시 삭제, 푸시는 PC에서, 3D 엔진은 TRELLIS.2로 교체 승인.
- 작업 내용은 항상 .md로 남겨 두길 원한다(이 문서 포함). OneDrive "1. AI Studio" 폴더에도 사본을 둔다.

## 11. 파일 지도 (이번 단계에서 바뀐 것)

- `tools/run_demo.py`: 페이지 서버, 엔진 전환(`switch_engine`, `_ENG`), 라이브러리 이미지 매핑(`BLOB_MAP`).
- `tools/local_vton_service.py`: 시착 서비스(옷 전처리, 옵션).
- `tools/local_i23d_service.py`: 3D 서비스(TRELLIS.2). `tools/local_i23d_service_sf3d.py`: 이전 SF3D 버전(대체 수단).
- `site/ko/tryon-studio.html`, `site/ko/studio-3d.html`: 토스트, 완료 문구, 3D 버튼, 엔진 전환 호출.
- `site/img/cat/*.webp` 등 175개: v77 빌드에서 복사한 이미지.
- `docs/LOCAL_ENGINE_DEMO_20261205.md`: 상세 작업 기록(9번 항목이 3D 엔진 교체).
- `docs/handoff/LOCAL_ENGINE_HANDOFF_20261206.md`: 이 문서.

## 12. 이어받는 쪽이 처음 할 일

1. 저장소를 `local-vton-provider` 브랜치 최신(`a91a1e4` 이후)으로 맞춘다.
2. 엔진 상태 확인: `http://127.0.0.1:8900/health`, `:8901/health`, `:8800/health`, `:4782` (둘 중 하나만 켜져 있는 게 정상).
3. `C:\dev\ais_local\cmp\tryon_*.png`를 보고 7장의 비교 실험을 마무리한다.
4. 사용자에게 시착 결과를 같은 사진으로 비교해 보여 주고, 개선 순서(7장)를 승인받는다.
5. 변경이 끝나면 `docs/LOCAL_ENGINE_DEMO_20261205.md`와 이 문서를 갱신하고, OneDrive 사본도 갱신하고, PC에서 커밋·푸시한다.

### 7.3 ?붿쭏 蹂닿컯: ???곸뿭 珥덊빐??(2026-12-06 諛?

- `tools/local_vton_service.py`: 紐⑤뜽 寃곌낵(576x768)瑜?Real-ESRGAN x4plus(`spandrel` 濡?援щ룞, 媛以묒튂 `C:\dev\ais_local\sr\RealESRGAN_x4plus.pth`, BSD-3)濡?4諛??ㅼ슫 ???먮낯 ?ш린濡?以꾩뿬??蹂듭썝 ?⑹꽦???대떎. ???곸뿭???덉뿉 ?꾧쾶 ?먮졆?댁쭊??二쇰쫫 寃쎄퀎, ?? 泥?컮吏 諛뺤쓬吏?.
- 鍮꾩슜: 蹂????2珥? GPU 硫붾え由???0.7GB(???256), ?쒖갑 ??嫄???40~42珥???39珥?. ?꾨젮硫??묒뾽蹂??듭뀡 `sr=0` ?먮뒗 ?섍꼍蹂??`VTON_SR=0`. ?ㅽ뙣?섎㈃ 珥덊빐???놁씠 湲곗〈 寃곌낵瑜??대떎.
- ?섏〈?? ?쒖갑 ?붿쭊 venv??`pip install spandrel` 異붽?(`requests` ???놁쓬 -> ?쒗뿕 ?ㅽ겕由쏀듃??i23d venv濡??ㅽ뻾). 媛以묒튂??PC ?대뜑???덉쑝硫???μ냼???ｌ? ?딆븯??
- 媛숈? ?ъ쭊 鍮꾧탳: `cmp\tryon_v6_nosr.png`(?? / `cmp\tryon_v5_sr.png`(??, ?쒗듃 `sr\sr_before_after.png`.
- ?⑥? ?쒓퀎: ??湲몄씠/???? 鍮④컙 ?곌? 吏㏐쾶 ?섏샂)? 紐⑤뜽???뺥븳?? ?ㅼ젣 ?곹뭹 ?ъ쭊 ?됯????꾩쭅 ???? 珥덊빐?곸? 吏덇컧??留뚮뱾???대?濡??먮떒 臾대뒳媛 誘몄꽭?섍쾶 ?щ씪吏????덉쓬(?곹뭹 ?뺥솗?꾧? 以묒슂??寃쎌슦 `sr=0` 鍮꾧탳 ?꾩슂).

## 13. 추가 (2026-12-08): 실사 얼굴 3D (LHM++, 비상업 시연 전용)

- 6.3의 "LHM 사용 불가(14GB 이상)"는 더 이상 맞지 않는다. 사용자가 "비상업용으로 하자"고 결정해서 LHM++를 Docker 컨테이너 `lhmpp`(포트 7860)로 연동했고, 이 PC(8GB)에서 동작한다. 상세는 `docs/LOCAL_ENGINE_DEMO_20261205.md` 10장.
- 커밋 `e82efc6`. 새 파일: `site/assets/lhm3d.js`, `site/lhm-viewer.html`, `tools/lhm_run.py`, `tools/lhm_ply_fix.py`. `tools/run_demo.py`에 `/__lhm/new|status|ply` 경로와 엔진 전환 시 `lhmpp` 정지(`_stop_lhm`)가 추가됨.
- LHM++ 작업은 시착·Qwen·3D 엔진과 GPU를 같이 못 쓴다. 작업 시작 때 다른 엔진을 끄고, `switch_engine`이 호출되면 `lhmpp`를 멈춘다.
- 시험 때 주의: 사용자가 쓰는 중에 전환하면 끊긴다. 검증은 한 번에 하나만.
- 푸시는 PC에서 한다. 이 시점에 브랜치는 origin보다 14커밋 앞서 있었다.
