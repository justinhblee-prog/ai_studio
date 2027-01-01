# local_musetalk — Video Studio 립싱크 PC 워커 (MuseTalk 1.5, 포트 8902)

`site/ko|en/studio-video.html`의 **AI 아나운서 립싱크 (MuseTalk)** 섹션이 쓰는 집 PC GPU 워커입니다.
이미 설치해 둔 `C:\dev\seoa_musetalk`(MuseTalk 소스 + 4.5GB 가중치 + ffmpeg + venv)을 그대로 재사용하고,
표준 라이브러리만 씁니다 — **추가 pip 설치 없음**.

## 실행 1줄 (집 PC)

```
C:\dev\seoa_musetalk\venv\Scripts\python.exe tools\local_musetalk\musetalk_service.py
```

- 기본값: `127.0.0.1:8902`, `--root C:\dev\seoa_musetalk`, 토큰 없음(루프백 전용).
- 옵션: `--port`, `--host`, `--token`(또는 `MUSETALK_SERVICE_TOKEN`), `--root`, `--jobs`, `--repo`, `--ffmpeg`.
- `run_demo.py`(4782)가 켜져 있으면 페이지의 `/__musetalk/*` 요청이 이 워커로 중계됩니다 (같은 PC·터널 모두 same-origin).
- `start_ai_studio.ps1`에 붙일 때는 8900(Qwen)/8901(i23d)과 같은 줄에 하나 더:

```powershell
if (-not (Test-Port 8902)) {
  Start-Process powershell -ArgumentList "-NoExit","-Command","cd `"$Repo\tools\local_musetalk`"; & `"C:\dev\seoa_musetalk\venv\Scripts\python.exe`" musetalk_service.py --port 8902 --token demo-local-qwen" -WindowStyle Minimized
}
```

- 또는 `AIS_ENGINE_SWITCH=1`로 `run_demo.py`를 켜 두면 페이지가 작업 전에 `/__engine/musetalk`로
  다른 PC 엔진(Qwen·i23d)을 멈추고 이 워커를 자동으로 띄웁니다(8GB GPU 한 장에 한 엔진만).
  이때 `AIS_LOCAL_TOKEN`(기본 `demo-local-qwen`)이 `--token`으로 넘어가고 중계도 같은 토큰을 씁니다.

## API

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/health` | `{ok, engine:"musetalk-1.5", version:"v15", repo_ready, ffmpeg_ready, tts_ready, gesture_ready, gestures, busy, queued, jobs}` — `gesture_ready`가 `true`면 대본 맞춤 제스처 조립 가능(ffmpeg 준비) |
| POST | `/jobs` (multipart) | `image`(인물 사진 `.png .jpg .jpeg .webp .bmp` **또는** 베이스 루프 영상 `.mp4 .mov .webm .m4v`, 별칭 `video`), `audio`(`.wav .mp3 .m4a .flac .ogg .aac`), 선택 `fps`(1~60, 기본 25 · 정지 사진 전용), `bitrate`(`4M`/`2500k`, 선택), `batch_size`(1~16, 기본 8), 선택 `script`(대본 2000자 이하) + `gesture_greet`/`gesture_point`/`gesture_explain`/`gesture_question`/`gesture_closing`(무음 4초 제스처 클립, 각 20MB·합계 60MB 이하) → `{id, status:"queued", kind:"image"\|"video", gestures:[...]}` |
| POST | `/tts` (multipart) | `script`(1~2000자), `voice`(실존 edge-tts ShortName — 아래 목소리 프리셋), 선택 `rate`(`+0%` … -50~+100%), `pitch`(`+0Hz` … -50~+50Hz) → `audio/mpeg` MP3 |
| GET | `/jobs/{id}` | `{id, status:queued\|running\|succeeded\|failed, stage, progress, kind, error, elapsed, bytes}` |
| GET | `/jobs/{id}/output` | 완성 MP4 (`video/mp4`); 아직이면 409 |

## 대본 → 음성 (TTS, `POST /tts`)

- `edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(out)`을 이 인터프리터(`sys.executable -c ...`)로 실행합니다 —
  워커 자체는 여전히 표준 라이브러리만 import 합니다.
- **edge-tts는 선택 설치**: 없으면 서버는 계속 살아 있고 `/tts`만 **503** `{"detail": "edge-tts is not installed on this PC. Run: pip install edge-tts"}`를
  돌려줍니다. 설치 1줄(워커와 같은 가상환경에): `C:\dev\seoa_musetalk\venv\Scripts\python.exe -m pip install edge-tts`
- 음성 프리셋 15종은 `site/assets/announcers/voices.json`과 워커의 `VOICE_PRESETS`가 같은 내용입니다(테스트로 동기화 검증).
  `supertonic`이 설치되어 있으면 한국어 여성 4종은 서로 다른 Supertonic 3 음색(F3/F2/F4/F5)으로 합성하고,
  설치되어 있지 않으면 `SunHiNeural` 기본 음색 그대로(프리셋의 `rate`/`pitch`만) 냅니다. 예전 `timbre`(rubberband/asetrate) 포먼트 변조는
  기계음(헬륨/변성기) 문제로 **꺼져 있습니다**(`TIMBRE_SHIFT = False`, 매니페스트의 `timbre` 값은 호환용으로만 유지).
  모든 `voice`는 2026-12-26 `edge_tts.list_voices()`로 확인한 실존 ID입니다 — `ko-KR`에는 `SunHiNeural`(여), `InJoonNeural`(남),
  `HyunsuMultilingualNeural`(남)이 있어, 나머지 한국어 프리셋은 `rate`/`pitch`로 톤을 만듭니다. 영어는 `JennyNeural`, `AriaNeural`,
  `AvaMultilingualNeural`, `EmmaMultilingualNeural`, `GuyNeural`, `AndrewMultilingualNeural`, `BrianMultilingualNeural`.
- `run_demo.py` 중계는 `/__musetalk/tts`(POST, `X-Ais-Demo: 1` 필요, 64KB 상한)를 그대로 전달하며 토큰은 브라우저에 노출하지 않습니다.

## 대본 맞춤 제스처 (script + gesture_*)

- 정면 카드 5장(다인·유진·하연·단아·유림 정면)은 `announcers.json` 항목에 `gestures` 맵을 가집니다:
  `greet`/`point`/`explain`/`question`/`closing` → `assets/announcers/{id}_{gesture}_4s.mp4.b64`
  (무음 4초, 720×960, 24fps, 시작·끝 중립 자세). 기존 `loop`(정면 8초 루프)가 `neutral` 역할이자 폴백입니다.
- 지금 이 25개 파일은 아직 서로 다른 제스처가 아니라 **정면 호흡 루프 자리표시자**입니다(한 카드의 5개 파일이 바이트 동일).
  `announcers.json`의 `gesturesVerified`가 `true`인 카드에만 페이지가 `제스처 5 / Gesture 5` 배지를 보여 주며, 실제 I2V 제스처 클립으로 교체한 카드만 `gesturesVerified: true`로 올립니다.
- 페이지에서 정면 카드를 고르고 **대본으로 만든 음성**으로 립싱크를 만들면, 대본(`script`)과 제스처 클립 5개가
  작업과 함께 전송됩니다. 음성 파일을 직접 올린 경우에는 기존처럼 루프 단독으로 만듭니다.
  제스처 파일을 불러오지 못하면 페이지가 자동으로 루프 단독 요청으로 폴백합니다.
- 워커는 음성 실측 길이(`voice.wav`)로 **고정 3단 구조**를 배정합니다(`plan_gestures`):
  시작 인사 `greet`(첫 문장 몫, 최대 4초) → 본문 `neutral` 단일 구간(정면 루프) → 클로징 인사 `closing`(마지막 문장 몫, 최대 4초).
  `point`/`explain`/`question`은 자동 삽입하지 않습니다. 문장이 1개거나 전체가 짧아(6초 이하, 또는 인사·클로징이 본문을 먹는 경우)
  인사·클로징이 과하면 `neutral` 단독으로 처리하고, 클립이 없으면 그 구간은 `neutral`로 둡니다. `greet`/`closing` 몫이 1초 미만이면 그 인사는 생략합니다.
- 준비 단계에서 각 구간 클립을 trim/loop해 720×960·24fps·yuv420p로 정규화하고, 인접 구간은 **0.4초 `xfade` 디졸브**로 연결해 (하드컷 대신)
  음성과 정확히 같은 길이의 베이스 영상(`in_gesture.mp4`, 구간 계획은 `gesture_plan.json`)을 만든 뒤, MuseTalk 추론은 기존과 동일하게 그 영상에 립싱크를 입힙니다.
  단일 구간이면 xfade 없이 루프 단독입니다.
- 제스처가 없거나(구버전 페이지·정지 사진·대본 없음) 조립이 실패하면 기존 루프 반복 방식으로 폴백합니다.
  집 PC에서 적용 확인은 `/health`의 `gesture_ready: true`와 작업 폴더의 `gesture_plan.json`으로 합니다.

## 아나운서 라이브러리 매니페스트

- `site/assets/announcers/announcers.json` — 아나운서 프리셋 9종(서아 3D 루프 영상 · 서아 실사 · `cg17` 다인 · `cg10` 유진 · `cg12` 하연 ·
  `cg13` 단아 · `cg14` 유림 · `cg4` 지수 · 도윤). `cg` 6명은 이미 저장소에 있는 `/_blob/<hash>` 이미지를 경로만 재사용합니다.
- 카드에 루프 영상을 붙이려면 항목의 `loop`에 `.mp4/.webm/.mov` 경로를 넣으면 됩니다 — 카드에 `루프 영상` 배지가 붙고
  정지 사진 대신 루프가 선택됩니다(정지 사진은 포스터로 유지).
- 정적 에셋: `site/assets/announcers/` (1280×720 WebP 3장, 268KB CRF 25 무음 MP4 1개, 정면 6인 루프(정면 5인 `*_front_loop_8s` + 도윤)와 정면 썸네일 `.b64`, 제스처 클립 25개 `.mp4.b64`(다인·유진·하연·단아·유림 × greet/point/explain/question/closing, 무음 4초 720×960 24fps), `announcers.json`, `voices.json`).
- 정면 5인 루프 `*_front_loop_8s.mp4.b64`(무음 8초 **1280×720** 24fps 192프레임)는 서아 3D·도윤과 같은 **고대비 16:9 풀 스튜디오 방송 화면**입니다. 밝은 단색 배경이던 옛 720×960 클립 프레임 중 가장 깔끔한 정면(눈 뜬) 프레임을 골라 `images --edit`로 다시 만든 1280×720 풀배경 스틸(얼굴·눈·미소·머리·액세서리·의상·곡선 앵커 데스크 위의 차분한 손 그대로)로 시작합니다: 밝은 옷(다인 크림 니트·하연 흰 티·단아 크림 니트)은 딥 슬레이트 블루 / 뮤티드 세이지-틸 / 다크 월넛·차콜 글래스의 어둡고 차분한 스튜디오에, 어둡거나 중간 톤 옷(유진 블랙 블레이저·유림 베이지 트렌치)은 밝고 깨끗한 아이스 블루 / 스틸 블루 글래스 스튜디오에 배치하고 강한 소프트 보케(얕은 심도)로 인물이 또렷하게 떠오르게 했습니다(글자·로고·읽히는 간판·배경 인물 없음). 움직임은 **가슴 세로 호흡 워프만**(최대 3px, 목·머리와 책상·손은 정확히 0 → 좌우 고개 흔듦 없음)과 **t=2.0초(f48)·t=6.0초(f144)의 7프레임(0.29초) 자연 눈깜빡임 두 번**(40% half → half → closed×3 → half → 40% half; 새 스틸에서 만든 반쯤 감은 눈·감은 눈 `images --edit` 편집본을 좁은 깃털 눈 마스크 안에서만 적용, 마스크 밖 입·볼·머리·손·책상·배경은 스틸 픽셀 그대로)이며, 96프레임(4초) 핑퐁 주기(0..48 → 47..1) ×2입니다. 정면 카드 썸네일(`*_front_thumb.webp.b64`, 720×540)도 새 16:9 루프 f0에서 잘라낸 4:3 카드 크롭으로 갱신했습니다. 제스처 자리표시자 클립 25개(720×960)는 옛 프레임 그대로입니다.
- 도윤 루프 `doyun_studio_front_loop_8s.mp4.b64`(무음 8초 1280×720 24fps 192프레임)는 정지 사진 `doyun_studio_closed_16x9.webp`의 같은 픽셀로 만든 합성 루프입니다(영상 생성 모델이 실사 인물 영상을 거부해 생성형 영상은 쓰지 않았습니다): 가슴 호흡 워프(최대 3px, 목·머리와 책상·손은 0) + 같은 사진의 눈 반쯤 감은 편집본과 눈 감은 편집본을 눈 마스크 안에서 이어 붙인 눈깜빡임을 96프레임(4초) 핑퐁 주기(0..48 → 47..1)로 2번 반복 — 얼굴·손·배경은 원본 그대로라 고스팅이 없습니다.
- 기울어진/박수 치는 비정면 카드(`cg17`·`cg10`·`cg12`·`cg13`·`cg14` 루프와 `cg4` 지수 정지)와 중복 정지 사진 `seoa`(서아 3D가 움직이는 진짜 서아)는 매니페스트에 남아 있고 에셋 파일도 그대로지만 `"hidden": true`라서 `studio-video.html`의 기본 아나운서 그리드에는 나오지 않습니다(정면 카드 5장 + 도윤 루프 카드 + 서아 3D만 표시).

- 상태 코드: 401 토큰 불일치 · 411/415/400 요청 형식 · 413 크기 초과(사진 20MB·영상 100MB·음성 40MB·제스처 각 20MB/합계 60MB, `/tts` 64KB) ·
  422 검증 실패 · 429 대기열 가득(4개) · 404/409 · 503 edge-tts 미설치 · 502 TTS 합성 실패.
- 작업 하나씩 순차 실행. GPU OOM이면 `batch_size 4`로 한 번 재시도. 결과가 10KB 미만이면 실패로 처리
  (MuseTalk는 정지 사진에서 마지막에 `name 'save_dir_full' is not defined`를 출력하며 exit 0을 돌려줄 수 있어
  파일 자체를 검사한다 — 원클릭 팩과 같은 방식).
- 입력은 한글·공백 경로를 피해 `C:\dev\seoa_musetalk\musetalk_service\jobs\<id>\` 아래 ASCII 이름으로 복사하고,
  ffmpeg로 `in.png`(사진) / `in.mp4`(영상, 최대 1920px 축소·h264) / `in_gesture.mp4`(제스처 조립 시) / `voice.wav`(16kHz 모노)로 정규화한 뒤
  `python -m scripts.inference ... --version v15 --use_float16`을 실행합니다.

## 고지 (UI·PR에도 있음)

- **정지 사진만 넣으면 입만 움직입니다** — 고개·눈깜빡임·손은 고정. 자연스러운 눈·고개·손 움직임이 든
  **5~10초 루프 영상**을 넣으면 그 움직임은 살아 있고 입 모양만 음성에 맞춰 다시 그립니다 (영상 입력 네이티브 지원).
- **라이선스**: MuseTalk 1.5 코드는 MIT. 모델 가중치는 HDTF + 비공개 데이터로 학습되어 NOTICE 2가 상업화 전
  HDTF 권리자와의 확인을 요구하고, 얼굴 파싱 가중치(`79999_iter.pth`)는 비상업 연구용 CelebAMask-HQ로 학습됐습니다
  — TMElyralab/MuseTalk #431. 상업적 이용 전 확인 필요.

## 자동 주문 (`order_spec.auto`) — AI 대본·검사·짧은 클립

NEXUS 빌드 26(PR #400)의 AI 자동 주문은 `script: ""` 와 함께 `order_spec.auto` 사실값(`title`, `title_ko`, `category`,
`url`, `age_hours`, `views`, `rate_per_hour`, `first`, `then`, `markets`, `countries`, `in_korea`, `by`, `why`,
`review_flag`, `clip_rules`)만 보냅니다. `nexus_agent.py`는 이 값을 이렇게 처리합니다.

- **대본 생성**: `script` 가 비어 있고 `auto` 가 있으면 `generate_auto_script(auto)` 가 결정론적 한국어 템플릿으로
  대본을 씁니다. 수집 기록의 수치·제목·확산 경로·선정 이유만 사용하고, 허위 체험담·긴 대시(`—`/`–`)·쇼핑 링크는 넣지 않습니다.
  외부 LLM 키 없이 동작하며, `SCRIPT_LLM_HOOK`(또는 `generate_auto_script(auto, hook=...)`)에 `auto -> str`
  콜러블을 넣으면 그 후보를 같은 규칙으로 검증해 통과할 때만 사용하고, 실패하면 템플릿으로 폴백합니다.
  대본은 `check.script` 상한에 맞춰 1500자 이하로 유지합니다.
- **검사(`check`)**: `auto` 주문이면 완료 보고 `POST /api/lipsync/orders/result` 에
  `check: {advice, script, reasons}` 를 함께 보냅니다(`LipsyncCheck` 규격: `advice` 는 `approve`/`hold`, `reasons` 최대 8개·각 200자).
  - `review_flag=true` 또는 `clip_rules` 가 있는 영화·예능·코미디 주문은 **`advice: "hold"`** 로 보내고 `reasons` 에 사람 확인 사항
    (3~7초 핵심 컷·Content ID 확인, `clip_rules` 원문, 원본 출처 URL)을 담아 승인 화면 맨 위에 띄웁니다.
  - 일반 자동 주문은 `advice: "approve"` 와 “수집 기록 수치와 원본 제목만으로 만들었다”는 설명을 보냅니다.
  - 직접 입력한 수동 주문(`auto` 없음)은 예전과 똑같이 `check` 없이 보고합니다(하위 호환).
- **메타 기록**: 주문마다 stderr 에 `order <id> check meta {json}` 한 줄을 남깁니다(`script_source`, `advice`, `category`,
  `review_flag`, `clip_rules` 개수, `source_url`, 검증된 클립 후보). 비밀값·로컬 경로는 넣지 않습니다.
- **짧은 클립 자동 합성 — 아직 없음(한계)**: 영화·예능·개그 원본의 3~7초 핵심 컷을 내려받아 합성하려면 로컬 클립 소스와
  권리·Content ID 검증 파이프라인이 필요합니다. 이 에이전트는 **타사 영상을 자동으로 내려받거나 재업로드하지 않습니다**
  (그래서 `review_flag` 주문은 지금도 해설·자막 영상만 만들고 `hold` 로 사람에게 넘깁니다).
- **향후 연결 지점(확장 훅)**: `SHORT_CLIP_COMPOSER`(또는 `Agent(..., short_clip_composer=fn)`)에
  `fn(auto: dict, spec: dict) -> {"clip_path", "start", "end", "source_url", "credit"} | None` 콜러블을 꽂습니다.
  에이전트는 `0 <= start < end`, 길이 7초 이하, `https://` 출처 URL 을 검증해 메타와 `check.reasons` 에
  `짧은 클립 후보: a~b초 (url)` 로 기록하며, 검증되지 않은 후보(길이 초과 등)는 버립니다. 실제 클립을 MuseTalk 작업에
  섞어 넣는 단계는 아직 구현되어 있지 않고, `hold` 는 훅이 있어도 유지됩니다(사람이 최종 확인).

