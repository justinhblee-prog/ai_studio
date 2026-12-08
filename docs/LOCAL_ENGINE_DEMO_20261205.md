# 로컬 엔진 데모 작업 기록 (2026-12-03 ~ 12-05)

브랜치 `local-vton-provider` (GitHub: justinhblee-prog/ai_studio). 작업 폴더 `C:\dev\ai_studio_wt\local_vton`.
목적: 라이브러리 UI의 "입혀 보기"와 "사진으로 3D"를 이 PC(RTX 3070 Ti 8GB)의 실제 엔진에 연결해 데모한다. **데모 전용**이며 운영(프로덕션) 경로가 아니다.

## 1. 구성

| 부분 | 내용 | 위치 |
|---|---|---|
| 시착 엔진 | FASHN VTON v1.5 (로컬, 포트 8900) | `C:\Users\justo\fashn-vton-1.5`, 서비스 코드 `tools/local_vton_service.py` |
| 3D 엔진 | **TRELLIS.2 4B** (로컬, 포트 8901) — 12-06에 Stable Fast 3D에서 교체 | `C:\dev\ais_local\trellis2`, 서비스 코드 `tools/local_i23d_service.py` (SF3D 버전은 `tools/local_i23d_service_sf3d.py`) |
| 서버 | 엔진 컨테이너 `ais-engine-demo` (포트 8800), 공급자 `local_vton`, `local_i23d` | `app/providers/local_vton.py`, `local_i23d.py` |
| 데모 서버 | 페이지 서버 (포트 4782) + 엔진 전환 | `tools/run_demo.py` |
| 화면 | 입혀 보기, 3D Studio (한국어 페이지만) | `site/ko/tryon-studio.html`, `site/ko/studio-3d.html` |

GPU가 8GB라서 **시착 엔진과 3D 엔진을 동시에 올리지 않는다.** 데모 서버가 `/__engine/vton`, `/__engine/i23d`로 하나씩 켜고 끈다.

## 2. 데모 서버 켜는 법 (PowerShell)

```powershell
cd C:\dev\ai_studio_wt\local_vton
$env:AIS_DEMO_PROVIDER='local_vton'
$env:AIS_LOCAL_I23D_URL='http://host.docker.internal:8901'
$env:AIS_DEMO_IMAGES='C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio'
$env:AIS_ENGINE_SWITCH='1'
python tools\run_demo.py        # 페이지: http://127.0.0.1:4782/ko/tryon-studio.html
```

엔진은 화면에서 필요할 때 자동으로 전환된다. 수동으로 켜려면 시착은 `fashn-vton-1.5\.venv\Scripts\python.exe local_vton_service.py`, 3D는 `sf3d\venv\Scripts\python.exe local_i23d_service.py`.

## 3. 사용 흐름

1. 입혀 보기에서 모델과 의류를 고르고 권리 확인을 체크한 뒤 보라색 버튼을 누른다. 5초 안의 재클릭은 무시된다.
2. 결과가 나오면 "시착 완료" 문구와 왼쪽 아래 **"3D로 만들기"** 버튼이 뜬다.
3. 버튼을 누르면 3D Studio로 넘어가 결과 이미지로 3D를 만든다. 끝나면 "3D 완료" 문구가 뜬다.

## 4. 한 일

- 시착: 안내 문구가 닫힌 패널 안에 있어 안 보이던 문제를 화면 위 토스트로 해결. 진행·완료 안내, 중복 클릭 방지 추가.
- 시착 품질: 옷 사진을 `flat-lay`로 처리, 옷 사진 자동 정리(배경 여백 자르기, 3:4 비율, 확대) 추가. 작업별 조정 항목(steps, guidance, segfree, seed 등)을 서비스에 열어 둠.
- 3D: 시착 결과 → 3D 자동 연결, 엔진 자동 전환(창이 뜨지 않게 처리).
- 3D 엔진 교체: TripoSR → Stable Fast 3D. TripoSR은 누워서 나오고(축 문제), 재질이 없어 검게 보이고, 뒷면에 얼굴이 복사되고, 얼굴·손·팔이 뭉개졌다. SF3D는 서 있고, 질감이 있고, 뒷면이 자연스럽다.
- 이미지: v77 소스 빌드의 카탈로그 이미지(webp) 175개를 `site/img`에 추가.
- 기존 TripoSR 폴더와 모델 캐시(약 1.6GB) 삭제.

## 5. 확인 결과

| 항목 | 결과 |
|---|---|
| 시착 (로컬 엔진, 빨간 티) | 몸에 입혀지나 납작하고 박스형. 단색 도형 같은 옷 사진은 질감이 없어 핏이 부자연스러움 |
| 3D (SF3D, 같은 사진) | 앞·옆·뒤 렌더링으로 확인. 약 17초(첫 실행), 켜진 뒤 2~3초, GPU 약 6.2GB |
| 서버 전체 흐름 | 업로드 → 3D 작업 → 검증 → 내보내기 성공 (2.5초, 434KB, 질감 포함) |
| 엔진 전환 | 시착 ↔ 3D 양방향 확인 (약 25~50초) |

**브라우저 전체 흐름 확인 (2026-12-05, PC에서 헤드리스 크롬으로 실제 클릭):** 모델·상의 선택 → 권리 체크 → 시착(68초, 엔진 전환 포함) → "시착 완료" 문구와 왼쪽 아래 "3D로 만들기" 버튼 → 3D Studio 이동 → 3D 생성(44초, 엔진 전환 포함) → "3D 완료" 문구. 화면 오류 없음. 다만 기본 의류 항목의 그림은 의류 여러 벌이 한 장에 모인 **모음 시트**(`gen/garments_*/gar_*.png`)라서 시착 결과가 어색했다. 단일 의류 사진이 필요하다.

**아직 확인하지 못한 것:** 영문 페이지(`site/en`), 전체 테스트 스위트(221개 파일), 옷 30벌 일괄 시착.

## 6. 결정과 한계

- **유료 클라우드 시착(FASHN v1.6, Try-On Max)은 보류.** 건당 약 $0.075~0.375. 사진이 외부로 전송되고 모델 사진 3장의 사용 권리가 미확인이라 먼저 정리가 필요하다.
- 로컬 시착(v1.5)은 해상도가 낮고(약 576×864) 핏이 약해 **시연용으로만** 쓴다.
- SF3D는 Stability AI 커뮤니티 라이선스: 연 매출 1백만 달러 미만 무료, 초과 시 기업 계약. 사진 한 장으로 추정하므로 손가락·보이지 않는 면은 부정확하다.
- 3D 후보 조사: Hunyuan3D는 EU·영국·**한국에서 사용 허가 범위 밖**, TRELLIS 2·LHM(14GB~)·PSHuman(40GB~)은 8GB GPU로는 어려움.
- 데모 이미지: 기본 라이브러리의 의류 36개는 실제 사진 4장을 돌려 쓴다(이름과 사진이 맞지 않음). 실제 이미지 102장(`LIBRARY_IMAGE_SPEC.md`)이 필요하다.

## 7. 남은 일

1. 기본 의류 항목용 단일 의류 사진 준비 (모음 시트를 칸별로 잘라 쓰거나 실제 상품 사진 102장).
2. 영문 페이지에 같은 연결 반영.
3. 전체 테스트 스위트 확정, 30벌 일괄 시착.
4. 모델 사진 3장의 사용 권리 확인(데모 전용 유지).
5. 시착 품질: 질감 있는 실제 상품 사진으로 비교, 필요하면 클라우드 엔진 비교(유료).
6. 서비스용 GPU(24GB 이상 임대 등) 검토 — 사람 전용 3D 모델(LHM 등)을 쓰려면 필요.

## 8. 설치 내역 (이 PC)

- Visual Studio Build Tools 2022 (C++): SF3D의 C++ 부품(`texture_baker`, `uv_unwrapper`) 빌드용.
- `sf3d\venv`: torch 2.6.0+cu124와 SF3D 요구 패키지. 질감 부품은 CUDA 도구가 없어 CPU로 빌드했고, 설치된 `texture_baker/baker.py`를 CPU 호출 후 GPU로 되돌리게 고쳤다(`site-packages` 안의 수정이라 환경을 다시 만들면 다시 필요).
- 모델 파일: `sf3d\weights` (접근 신청이 필요 없는 `cocktailpeanut/sf3d` 사본).

## 9. 3D 엔진 교체: Stable Fast 3D → TRELLIS.2 (2026-12-06)

### 비교 (같은 빨간 티 시착 이미지)

| 엔진 | 정점 수 | 시간 | GPU 메모리 | 평가 |
|---|---|---|---|---|
| Stable Fast 3D | 약 5천 | 약 44초 | 약 6.2GB | 저폴리곤. 뒷면은 괜찮고 옆면은 납작 |
| SPAR3D (SF3D 후속) | 약 5천 | 39초 | 6.8GB (`--low-vram-mode`) | SF3D와 큰 차이 없음. 옆면에서 팔이 앞으로 튀어나옴. 채택 안 함 |
| **TRELLIS.2** | 약 16만(서비스 기본은 6만 면으로 축소) | 직접 실행 112초, 서비스(모델 로딩 후) 약 50초 | 생성 단계 3.2GB | 머리카락·주름·신발·손이 확실히 좋음. 채택 |

비교 이미지: `C:\dev\ais_local\cmp\v_compare3.png` (맨 아래 줄이 TRELLIS.2, 보는 방향이 앞뒤 반대라 오른쪽이 정면).
이전 엔진들의 "얼굴이 양쪽에 있는 괴물" 문제는 TRELLIS.2에서 없다.

### 설치와 구성

- 코드: 커뮤니티 포크 `IgorAherne/TRELLIS.2-stableprojectorz` (Windows용 사전 빌드 패키지 포함, MIT). 설치 위치 `C:\dev\ais_local\trellis2` (Python 3.11 venv, torch 2.8 + CUDA 12.8, `install.py`로 설치·검증).
- 모델: Hugging Face `microsoft/TRELLIS.2-4B`를 처음 실행할 때 자동으로 받는다. 보조 모델(dinov3, RMBG-2.0)은 포크의 GitHub 릴리스에서 받는다. 토큰 불필요.
- 서비스: `local_i23d_service.py` (포트 8901, `/health`, `/convert`, 형식은 SF3D 때와 같음). 환경변수 `I23D_FACES`(기본 60000), `I23D_TEXTURE_SIZE`(2048), `I23D_PIPELINE`(1024_cascade), `I23D_SEED`(42).
- 8GB GPU: 생성 단계 최대 3.2GB. 후처리에서는 모델을 CPU로 내려서 메모리를 확보한다.
- 포크의 Windows 호환 패치(`pipeline_worker._apply_patches`, flex_gemm의 triton 대체)를 그대로 호출한다. 이것 없이는 GLB 변환에서 `kernels.triton` 오류가 난다.
- `run_demo.py`: 3D 엔진 기본 경로를 `trellis2`로, 엔진 대기 한도를 360초로 늘렸다 (모델 로딩 약 70초).
- SPAR3D 시험 환경은 `C:\dev\ais_local\spar3d`에 남아 있다. 가중치는 Hugging Face 승인(gated)이 필요하고, `setuptools<81`, `flet==0.24.1`, `run.py`의 `reduction_count_type` 기본값 패치가 필요했다.

### 브라우저 검증

- 시착 66~106초(엔진 교체 포함), "시착 완료" 문구와 3D 버튼 정상.
- 3D: 첫 회 239초 (엔진 교체와 모델 로딩 약 140초 + 변환), "3D 완료" 문구, 화면에 정면으로 표시, 페이지 오류 없음. 엔진이 이미 켜져 있으면 변환만 약 50~90초.
- 서버 단독 경로(`e2e_3d.py`): 업로드→작업→GLB 내보내기 58초, GLB 약 9.4MB.
- 검증을 겹쳐서 여러 개 동시에 돌리면 엔진 전환이 엇갈려 3D가 안 뜨는 것처럼 보인다. 한 번에 하나만 돌릴 것.

### 주의와 남은 일

- **라이선스**: TRELLIS.2 코드와 가중치는 MIT. 그러나 텍스처 굽기에 쓰는 `nvdiffrast`는 NVIDIA 소스 코드 라이선스(비상업용)다. 데모·내부 평가에는 무방하지만 유료 서비스 전에는 NVIDIA에 상용 사용을 확인하거나 대체 경로를 찾아야 한다.
- 기본 라이브러리의 옷 이미지는 여러 벌이 한 장에 든 시트라서 시착과 3D 결과가 지저분하다(3D가 그대로 반영). 단품 사진으로 교체 필요.
- GLB가 약 9.4MB(텍스처 2048). 웹 배포용으로는 `I23D_TEXTURE_SIZE`/`I23D_FACES`를 줄여야 한다.
- 처음 3D를 만들 때 약 4분 걸린다는 안내 문구가 필요하다.
- SF3D 환경(`sf3d`)과 SPAR3D 환경은 아직 지우지 않았다.

## 10. 시착 품질 개선 1단계: 원본 복원 합성 (2026-12-06)

- 문제: 시착 엔진(FASHN VTON v1.5, `segmentation_free`)이 사진 전체를 다시 그려서 얼굴·머리·손·청바지 주름이 원본과 달라지고, 결과도 576×768로 작았다.
- 설정 비교(steps 50, guidance 2.0, segfree 끔)로는 해결되지 않았다. segfree를 끄면 오히려 포즈가 더 변했고, steps 50은 시간만 2배였다.
- 해결: 옷 영역(분할 모델로 원본과 결과 양쪽에서 구함)만 모델 결과를 쓰고, 나머지는 원본 픽셀로 되돌려 붙인다. 출력 해상도는 원본과 같아진다(1086×1448). 소요 시간은 39초로 변화 없음.
- 확인: 같은 사진으로 기존 결과와 비교해서 얼굴·머리·손·다리·신발·배경이 원본과 같음을 눈으로 확인했다. 옷 모양(밑단 길이, 소매)은 모델이 정하는 그대로다.
- 코드: `tools/local_vton_service.py`의 `_restore`. 끄는 법: 작업별 `restore=0` 또는 환경변수 `VTON_RESTORE=0`.
- 남은 일: 단품 옷 이미지(기본 라이브러리가 시트), 실제 상품 사진으로 핏 재평가, 옷 영역 초해상.

- 옷 시트 분리: 기본 라이브러리 옷 4장(각 3×3, 9벌)을 `tools/split_garment_sheets.py`로 낱개 36장으로 잘라 연결했다(상의 18, 하의 9, 원피스 9). 실제 질감이 있는 옷 7벌로 시착을 확인했고 결과가 자연스럽다. 후디·흰 티셔츠는 몸에 꽉 붙는 핏으로 나온다.

### 7.3 ?붿쭏 蹂닿컯: ???곸뿭 珥덊빐??(2026-12-06 諛?

- `tools/local_vton_service.py`: 紐⑤뜽 寃곌낵(576x768)瑜?Real-ESRGAN x4plus(`spandrel` 濡?援щ룞, 媛以묒튂 `C:\dev\ais_local\sr\RealESRGAN_x4plus.pth`, BSD-3)濡?4諛??ㅼ슫 ???먮낯 ?ш린濡?以꾩뿬??蹂듭썝 ?⑹꽦???대떎. ???곸뿭???덉뿉 ?꾧쾶 ?먮졆?댁쭊??二쇰쫫 寃쎄퀎, ?? 泥?컮吏 諛뺤쓬吏?.
- 鍮꾩슜: 蹂????2珥? GPU 硫붾え由???0.7GB(???256), ?쒖갑 ??嫄???40~42珥???39珥?. ?꾨젮硫??묒뾽蹂??듭뀡 `sr=0` ?먮뒗 ?섍꼍蹂??`VTON_SR=0`. ?ㅽ뙣?섎㈃ 珥덊빐???놁씠 湲곗〈 寃곌낵瑜??대떎.
- ?섏〈?? ?쒖갑 ?붿쭊 venv??`pip install spandrel` 異붽?(`requests` ???놁쓬 -> ?쒗뿕 ?ㅽ겕由쏀듃??i23d venv濡??ㅽ뻾). 媛以묒튂??PC ?대뜑???덉쑝硫???μ냼???ｌ? ?딆븯??
- 媛숈? ?ъ쭊 鍮꾧탳: `cmp\tryon_v6_nosr.png`(?? / `cmp\tryon_v5_sr.png`(??, ?쒗듃 `sr\sr_before_after.png`.
- ?⑥? ?쒓퀎: ??湲몄씠/???? 鍮④컙 ?곌? 吏㏐쾶 ?섏샂)? 紐⑤뜽???뺥븳?? ?ㅼ젣 ?곹뭹 ?ъ쭊 ?됯????꾩쭅 ???? 珥덊빐?곸? 吏덇컧??留뚮뱾???대?濡??먮떒 臾대뒳媛 誘몄꽭?섍쾶 ?щ씪吏????덉쓬(?곹뭹 ?뺥솗?꾧? 以묒슂??寃쎌슦 `sr=0` 鍮꾧탳 ?꾩슂).

## 10. 실사 얼굴 3D (LHM++) — 비상업 시연 전용 (2026-12-08)

- 결정: 3D 사람 얼굴 엔진은 외부 유료 API 대신 비상업 라이선스 모델(LHM++)을 시연용으로 3D 스튜디오에 연동한다.
- 커밋: `e82efc6` (브랜치 `local-vton-provider`). 변경 파일: `site/assets/lhm3d.js`, `site/lhm-viewer.html`, `site/ko|en/studio-3d.html`(스크립트 1줄), `tools/lhm_run.py`, `tools/lhm_ply_fix.py`, `tools/run_demo.py`.
- 구성: Docker 컨테이너 `lhmpp`(Gradio, 포트 7860), 작업 폴더 `C:\dev\ais_local\lhmpp` (`jobs\<id>\`, `out\`, `TaiChi.mp4`).
- 동작: 3D Studio의 "실사 얼굴 3D" 버튼(데모 서버에서만 표시) → 전신 사진 1장 + 권리 확인 → `POST /__lhm/new`(헤더 `X-Ais-Demo: 1`) → 다른 엔진(시착·Qwen·3D)을 끄고 ComfyUI 메모리 해제 후 `lhmpp` 컨테이너 시작 → `lhm_run.py`가 Gradio로 변환 → `lhm_ply_fix.py`가 색 보정(2~98 백분위 대비, 녹색 기운 제거) → `GET /__lhm/status|ply/<id>`.
- 직접 확인한 것: 2회 실행 모두 `model.ply` 약 10.9MB 생성, 변환 약 34~35초(컨테이너가 켜져 있을 때). GPU 사용 약 5.8GB / 8GB. 컨테이너 기동 후 첫 실행은 모델 로딩 때문에 수 분.
- 미확인: 브라우저에서 버튼부터 결과 화면까지의 전체 흐름(이 문서 작성 시점), 얼굴 품질에 대한 사용자 평가, 다른 엔진으로 복귀 시 자동 재기동.
- 라이선스(상업 서비스 금지): LHM++ 가중치 CC BY-NC 4.0, EG3D 연구용, SMPL-X 비상업. 화면에도 "비상업 · 시연 전용" 표시와 안내문이 들어 있다. 결과는 AI 생성 3D.
- 주의: 이전 문서의 "LHM 사용 불가(14GB 이상)" 판단은 이 연동으로 대체됨(8GB GPU에서 컨테이너로 동작 확인).

- 2026-12-08 서버 경로 재검증(브라우저 아님): `POST /__lhm/new`(model-01.png) → status swap→running→done 49초(변환 44초), `GET /__lhm/ply/<id>` 10,880,416바이트. 브라우저 버튼~결과 화면 흐름은 여전히 미확인.
