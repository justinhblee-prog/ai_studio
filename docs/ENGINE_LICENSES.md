# 엔진 구성요소 라이선스 표 (G-10) — 2026-12-01 개발 창 조사

**법률 판단이 아닙니다.** 개발 창이 설치된 패키지·내려받은 자료의 **라이선스 표기를 확인한 기록**입니다. 상용 이용·배포 가능 여부의 최종 판단은 설계/법무(대표님 결정)가 합니다. 원문은 아래 "원문 위치"에서 보관·확인.

| 구성요소 | 용도 | 버전 | 라이선스(표기) | 원문 위치 | 비고 |
|---|---|---|---|---|---|
| MakeHuman **자산**(몸 메시·타깃·리그: `data/3dobjs`·`targets/macrodetails`·`rigs`) | 3D 몸 | 저장소 `makehumancommunity/makehuman` 마스터(엔진 이미지 빌드 시점) | **CC0 1.0** | 이미지 안 `/opt/mh/LICENSE.ASSETS.md`, `/opt/mh/makehuman/license.txt` | 상업 이용·수정·재배포 제한 없음(CC0). **자산만** 사용 |
| MakeHuman **코드** | (사용 안 함) | — | AGPL-3.0 | `/opt/mh/LICENSE.CODE.md` | 엔진은 자산 파일을 **우리 코드(`app/mh_body.py`·`mh_rig.py`)로 읽을 뿐** MakeHuman 코드를 가져다 쓰지 않음. 이미지 빌드에서도 `.git` 제거·sparse checkout으로 자산 폴더만 보관 |
| Blender Python 모듈(`bpy`) | 천 시뮬·렌더 | 5.0.1 | **GPL-3.0** | PyPI 패키지 메타데이터 `bpy 5.0.1` | **주의(법무 확인 필요)**: GPL 소프트웨어를 **별도 프로세스로 서버에서 실행**하는 구조(우리 코드는 `mh_render.py` 스크립트가 bpy를 import). 서버 내부 이용만이면 일반적으로 소스 공개 의무가 없다는 해석이 흔하나, **엔진 이미지를 외부에 배포**하거나 우리 스크립트가 bpy와 결합 배포되면 GPL 조건 적용 여부 검토 필요 |
| Pillow | 이미지 처리 | 13.0.0 | MIT-CMU(HPND 계열) | PyPI 메타데이터 | 허용적 |
| NumPy | 수치 | 1.26.4 | BSD 3-Clause (+ 포함 LAPACK-lite BSD-3, 일부 MIT) | PyPI 메타데이터 | 허용적 |
| pydantic | 검증 | 2.14.4 | MIT | PyPI 메타데이터 | 허용적 |
| FastAPI | API | 0.162.2 | MIT | PyPI 메타데이터 | 허용적 |
| uvicorn | 서버 | 0.55.0 | BSD-3-Clause | PyPI 메타데이터 | 허용적 |
| httpx | HTTP 클라이언트(시험) | 0.29.0 | BSD-3-Clause | PyPI 메타데이터 | 허용적 |
| Python(CPython) 3.11 | 실행환경 | 3.11.x | PSF License | Docker 이미지 `python:3.11-slim-bookworm` | 허용적 |
| 우리가 만든 그림·옷 샘플·무늬(절차 생성) | 결과·시험 | — | 우리 소유(자체 코드·자체 생성) | — | 외부 자료 없음 |

## 아직 확인 못 한 것(미확인)
- `requirements.txt`의 **전체 전이 의존 패키지**(위 표는 엔진이 직접 쓰는 것만) — 자동 점검 도구(pip-licenses 류)는 패키지 설치 금지선이라 설치하지 않았음.
- Docker 베이스 이미지 안의 시스템 패키지(Debian apt: git, libgl1 등)의 각 라이선스.
- bpy 에 포함된 서드파티(OpenEXR·OpenImageIO 등)의 표기 — PyPI 휠 안 번들, 개별 검토 안 함.
- MakeHuman 저장소의 **개별 자산 파일 헤더**(대부분 CC0이나 파일별 예외 가능성은 전수 검사 안 함).
- 실제 AI 공급자(FASHN 등) 약관 — 연결 전이라 미검토(G-9, 대표님 결정 대기).

## 설계/법무에 넘길 질문
1. bpy(GPL-3.0)를 서버 내부 프로세스로만 쓰는 현재 구조에서 별도 조치가 필요한가? 엔진 이미지를 외부에 배포할 계획이 생기면?
2. 위 CC0 자산만 사용한 결과물의 상업 이용에 법적 문제가 없는가(확인 요청).
