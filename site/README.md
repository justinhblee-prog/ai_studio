# site/ — 홈페이지 사본 (v156, 2026-12-16)

설계 창이 우체통에 올린 사본을 푼 정적 파일이다. **웹페이지만** 있고 서버·AI 모델은 이 폴더에 없다.

- 브라우저 e2e(`ai_creator_studio_3d_viewer/e2e/site_flow.mjs`)의 입력이면서, 동시에 **그대로 올릴 수 있는 정적 사이트**다:
  Cloudflare Pages(`wrangler.jsonc` + 이 폴더의 `_headers`·`_redirects`), GitHub Pages(`tools/pages/build_pages.py` + `publish_pages.ps1`).
  절차는 `docs/EXTERNAL_DEPLOYMENT_GUIDE.md`.
- 그림: 화면은 그림을 `/_blob/<해시>` 로 부른다(로컬 시연 서버 `tools/run_demo.py` 가 그 주소를 답한다). 정적 호스트에는 그 코드가 없으므로
  `_redirects`(그리고 `site/vercel.json`)가 해시마다 실제 파일로 rewrite 한다. 실제 파일은 세 폴더에 있다:
  `_blob_local/`(라이브러리 사진), `_blob_hires/`(모델 전체 사진의 2배 사본, `tools/upscale_models.py`), `_blob_cat/`(스타일 도감, `tools/build_catalog_blobs.py`).
  **그림을 넣거나 뺐으면 `python tools/pages/gen_blob_routes.py` 를 다시 돌린다**(`--check` 로 어긋남 확인; e2e 도 같은 것을 단언한다).
- 사본에 원본이 없는 항목은 `img/cat` 의 기본 사진으로 대신 보인다(`libpage.js`).
- 엔진 서버 주소는 쓰는 사람이 화면에서 넣는다: 시착·포토 화면의 **"엔진 서버 연결"** 패널(`assets/ais_engine_conn.js`) → 이 브라우저의
  localStorage(`ais_engine_conn`)에만 저장된다. 로컬 시연은 `run_demo.py` 가 페이지에 직접 넣는다.
- 갱신: 설계 창이 새 사본을 올리면 이 폴더를 통째로 교체하고, 위 그림 스크립트를 다시 돌린 뒤 e2e 를 다시 돌린다.
