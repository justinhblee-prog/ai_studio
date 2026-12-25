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
| GET | `/health` | `{ok, engine:"musetalk-1.5", version:"v15", repo_ready, ffmpeg_ready, busy, queued, jobs}` |
| POST | `/jobs` (multipart) | `image`(인물 사진 `.png .jpg .jpeg .webp .bmp` **또는** 베이스 루프 영상 `.mp4 .mov .webm .m4v`, 별칭 `video`), `audio`(`.wav .mp3 .m4a .flac .ogg .aac`), 선택 `fps`(1~60, 기본 25 · 정지 사진 전용), `bitrate`(`4M`/`2500k`, 선택), `batch_size`(1~16, 기본 8) → `{id, status:"queued", kind:"image"\|"video"}` |
| GET | `/jobs/{id}` | `{id, status:queued\|running\|succeeded\|failed, stage, progress, kind, error, elapsed, bytes}` |
| GET | `/jobs/{id}/output` | 완성 MP4 (`video/mp4`); 아직이면 409 |

- 상태 코드: 401 토큰 불일치 · 411/415/400 요청 형식 · 413 크기 초과(사진 20MB·영상 100MB·음성 40MB) ·
  422 검증 실패 · 429 대기열 가득(4개) · 404/409.
- 작업 하나씩 순차 실행. GPU OOM이면 `batch_size 4`로 한 번 재시도. 결과가 10KB 미만이면 실패로 처리
  (MuseTalk는 정지 사진에서 마지막에 `name 'save_dir_full' is not defined`를 출력하며 exit 0을 돌려줄 수 있어
  파일 자체를 검사한다 — 원클릭 팩과 같은 방식).
- 입력은 한글·공백 경로를 피해 `C:\dev\seoa_musetalk\musetalk_service\jobs\<id>\` 아래 ASCII 이름으로 복사하고,
  ffmpeg로 `in.png`(사진) / `in.mp4`(영상, 최대 1920px 축소·h264) / `voice.wav`(16kHz 모노)로 정규화한 뒤
  `python -m scripts.inference ... --version v15 --use_float16`을 실행합니다.

## 고지 (UI·PR에도 있음)

- **정지 사진만 넣으면 입만 움직입니다** — 고개·눈깜빡임·손은 고정. 자연스러운 눈·고개·손 움직임이 든
  **5~10초 루프 영상**을 넣으면 그 움직임은 살아 있고 입 모양만 음성에 맞춰 다시 그립니다 (영상 입력 네이티브 지원).
- **라이선스**: MuseTalk 1.5 코드는 MIT. 모델 가중치는 HDTF + 비공개 데이터로 학습되어 NOTICE 2가 상업화 전
  HDTF 권리자와의 확인을 요구하고, 얼굴 파싱 가중치(`79999_iter.pth`)는 비상업 연구용 CelebAMask-HQ로 학습됐습니다
  — TMElyralab/MuseTalk #431. 상업적 이용 전 확인 필요.
