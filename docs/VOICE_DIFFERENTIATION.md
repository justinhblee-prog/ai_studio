# 한국어 여성 목소리 차별화 (서아·다인·유진·단아)

## 문제

edge-tts가 제공하는 한국어 여성 음성은 `ko-KR-SunHiNeural` 하나뿐이라, 서아·다인·유진·단아가
속도(rate)와 음높이(pitch)만 다른 같은 목소리로 들렸다. 사용자가 원하는 것은 서로 다른 사람이다.

## 방법 비교 (2026-12-26 조사)

| 방법 | 비용 | 한국어 발음 | 차별화 | 비고 |
|---|---|---|---|---|
| **Supertonic 3 (F1~F5)** | 0원, 오프라인 CPU | 좋음 (한국어 주력) | **여성 5종, 확실함** | 모델 약 400MB, OpenRAIL-M |
| Azure Speech F0 | 월 50만 자 무료, 초과 과금 | 최상 (네이티브 여성 5종) | 확실함 | 계정·키·사용량 관리 필요 |
| edge-tts 다국어 음성으로 한국어 읽기 | 0원 | 외국 억양 가능 | 확실함 | 비공식 경로, 언어 감지 불안정 |
| MeloTTS / Piper | 0원 | 보통 | 부족 (각 1종) | Piper 한국어 음성은 비상업 라이선스 |
| Coqui XTTS v2 클로닝 | 0원 | 좋음 | 확실함 | CPML 비상업, GPU 권장 |
| ffmpeg 음색 변환만 | 0원 | 원본 유지 | 약함 (같은 사람) | 보조 수단으로만 적합 |

## 채택: Supertonic 3 + 음색 변환 폴백

- 서아 = **F3** (또렷한 아나운서), 다인 = **F2** (밝고 젊은 호스트),
  유진 = **F4** (선명하고 자신감 있는 빠른 전달), 단아 = **F5** (부드럽고 나지막함)
- 집 PC 워커(`tools/local_musetalk/musetalk_service.py`)와 엔진 서버(`app/tts.py`) 모두
  프리셋 id를 받아 Supertonic으로 합성한다. 응답 헤더 `X-TTS-Engine`이 실제 경로를 알려준다.
- supertonic 패키지가 없으면 SunHiNeural에 포먼트(음색) 변환
  (`rubberband=pitch=…:formant=shifted`, 없으면 `asetrate+atempo`)을 적용해
  설치 전에도 네 목소리가 서로 다르게 들린다. 한국어 남성 시우·민재도 같은 변환으로 도윤과 구분된다.
- 미리듣기 샘플 4종은 Supertonic 합성본을 `.mp3.b64` 텍스트로 넣어 브라우저에서 디코딩한다
  (루프 영상과 같은 방식). 기존 `.mp3` 샘플 파일은 저장소에 남아 있지만 더 이상 참조하지 않는다.

## 설치

집 PC 워커 (한 줄, 첫 실행 때 모델 약 400MB 다운로드):

```
C:\dev\seoa_musetalk\venv\Scripts\python.exe -m pip install supertonic edge-tts
```

엔진 서버는 `requirements.txt`에 `supertonic`이 포함되어 배포 시 함께 설치된다.
서버 디스크가 초기화되면 첫 요청에서 모델을 다시 받으므로 첫 합성이 몇 분 걸릴 수 있다.

## 라이선스 주의

Supertonic 모델 가중치는 OpenRAIL-M이다. 상업 사용은 가능하지만 라이선스 문서와 사용 제한
목록을 배포물에 동봉해야 한다. 모델 파일을 자체 보관하고 버전을 고정하는 것을 권한다.
품질을 더 올리고 싶으면 Azure Speech F0(월 50만 자 무료)의 네이티브 한국어 여성 음성
(SunHi/JiMin/SeoHyeon/SoonBok/YuJin)이 다음 단계다. 단, edge-tts 무료 경로에서는
JiMin 등 이름만 바꿔서는 동작하지 않는다.
