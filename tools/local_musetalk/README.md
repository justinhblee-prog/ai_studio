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
- 정면 5인 루프 `*_front_loop_8s.mp4.b64`(무음 8초 720×960 24fps 192프레임)는 **손을 내미는 제스처 프레임을 뺀 차분한 손 고정 구간의 원본 프레임을 그대로 쓰는 핑퐁 루프**입니다: `cg17_front`·`cg13_front`·`cg14_front`는 0..24 → 23..1 = 48프레임(2초) 주기 ×4, `cg10_front`는 0..16 → 15..1 = 32프레임(1.333초) 주기 ×6, `cg12_front`는 12..24 → 23..13 = 24프레임(1초) 주기 ×8(블렌딩·고스팅 없음). 그 위에 **t=2.0초(f48)·t=6.0초(f144)에 7프레임(0.29초) 자연 눈깜빡임 두 번**을 얹었습니다 — 정면 프레임 f48에서 만든 반쯤 감은 눈·감은 눈 편집본을 좁은 깃털 눈 마스크 안에서만 적용하고 프레임별 아핀 정렬했으며, 눈 마스크 밖(입·볼·머리카락·손)은 원본 픽셀 그대로입니다. 세 기본 주기가 모두 96프레임을 나누므로 완성 루프는 96프레임(4초) 핑퐁 주기 ×2입니다. 그래서 낭독 내내 손이 책상 위에 그대로 있고, `neutral` 구간·폴백 루프로 항상 이 루프가 쓰입니다.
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
