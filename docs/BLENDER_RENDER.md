# Blender render (MakeHuman body + minimal outfit) — how to switch it on

E-0b 3+5. The 3D studio's "5 angles" can be drawn by the new engine: a MakeHuman body (CC0 assets) posed with MakeHuman's rig, a tee, jeans and sneakers wrapped around it, rendered with Blender (Cycles). It is OFF unless the server has both settings below; with it off the studio keeps the old pictures.

## Switch it on (the simplest setup: the API server's own machine or container)
1. A Python 3.11 venv (the server's Python cannot import `bpy`): `python3.11 -m venv /opt/render-venv && /opt/render-venv/bin/pip install bpy==5.0.1 numpy pydantic Pillow`.
2. MakeHuman data (CC0 assets only; its code is GPL and is not used): `git clone --depth 1 --filter=blob:none --sparse https://github.com/makehumancommunity/makehuman.git /opt/mh && cd /opt/mh && git sparse-checkout set makehuman/data/3dobjs makehuman/data/targets/macrodetails makehuman/data/rigs` (about 116 MB). The licence texts are `LICENSE.ASSETS.md` (CC0) and `LICENSE.CODE.md` (GPL) in that clone.
3. Server environment: `RENDER3D_ENABLED=true`, `BLENDER_PYTHON=/opt/render-venv/bin/python`, `MH_DATA=/opt/mh/makehuman/data`. Optional: `BLENDER_SAMPLES` (24), `BLENDER_PARALLEL` (1 = one render at a time), `BLENDER_TIMEOUT_S` (600).

## What a request gets
- `renderer:"photo"` (the studio's default) means "best lit picture": Blender when it is installed and the outfit is a top and/or bottoms, otherwise the old E-03 renderer. `renderer:"blender"` asks for it explicitly: 503 `RENDER3D_BLENDER_MISSING` if it is not installed, 422 `RENDER3D_GARMENT_UNSUPPORTED` for a skirt, dress or jacket.
- Body: the preset for the sex (`mh_body.PRESET_CM`) with any typed `height_cm`, `chest_cm`, `waist_cm`, `hips_cm` laid over it. Sizes the macro targets cannot reach are clamped, and the job's `qc.body` says so (`wanted`, `measured`, `clamped`): show that as the body's limit.
- Time (a 2022 laptop CPU, 432x768, 24 samples): about 2 s a picture, 17-41 s for the five angles including solving the body. The jobs queue behind each other (`BLENDER_PARALLEL`).
- The render process gets no server secrets (a small environment), never touches the network, and the failure cause stays in the server log.

## Colours: `look`
`studio3d.render({..., look:{skin, hair, top, bottom}})` (the studio's own values from `FIG.state()`: `skin` = tone index 0-3, `hair` = `hc` as 0xRRGGBB or -1 for the default hair, `top`/`bottom` = `top`/`bot` as 0xRRGGBB). Every field is optional and a missing `look` renders exactly as before. Out-of-range values are refused with 422. Only the Blender engine uses it.

## Connecting a browser (local first)
- Allowed origins: set `APP_CORS_ORIGINS` to the origin(s) the site is opened from (comma separated, e.g. `http://localhost:8000`). Default empty = no browser from another origin can call the API. The token stays on the server side of your setup; the page only holds what the user typed (`AIS_LIVE.configure({base, workspaceId, token})`).
- Fields the connect form needs: `base` (API address), `workspaceId`, `token`.
- Test button: `await AIS_LIVE.check()` never throws and answers `{reachable, signedIn, workspace, flagOpen, blender, why}`. `why` is `NOCONFIG`, `NETWORK` (wrong address, server off, or this site's origin is not in `APP_CORS_ORIGINS`), `NOSESSION` (wrong token), `CLOSED` (`RENDER3D_ENABLED` is off), or the server's refusal code (the user cannot use that workspace). `blender:true` means the new engine is installed.

## Limits
Tight tee and jeans (a body-surface wrap, no pattern pieces or cloth simulation), hair is the short cap, no skirt/dress/jacket, no chair under a seated body. The real render is checked by `scripts/blender_selftest.py` (three bodies and poses: garment cut counts, pictures not blank, views differ; about 20 s) in the CI job `blender` on Linux; the container image below is built and run by hand on a PC (not in CI).

## Container on this PC (localhost only)
`ai_creator_studio_backend_starter/Dockerfile` = API + Python 3.11 + Blender (`bpy`) + MakeHuman CC0 data (about 2.3 GB, build about 10 min). Not pushed to any registry, no public address.
1. Build: `docker build -t ais-engine:dev ai_creator_studio_backend_starter`
2. An env file OUTSIDE the repo (never commit it), e.g. `C:\dev\ais_local\engine.env`: `ASSET_API_TOKENS=<a long random token>:owner-local`, `ASSET_SIGNING_SECRET=<48+ random chars>`, `PROVIDER_MODE=mock`, `APP_CORS_ORIGINS=http://localhost:4782,http://127.0.0.1:4782`.
3. Run (bound to this PC only): `docker run -d --name ais-engine --env-file C:\dev\ais_local\engine.env -p 127.0.0.1:8800:8000 -v ais_engine_data:/data ais-engine:dev`
4. Make a workspace once: `POST http://localhost:8800/v1/workspaces` with `Authorization: Bearer <token>` and `{"workspace_id":"ws-local-3d"}` (201).
5. Serve the site on the allowed origin: `python -m http.server 4782 --bind 127.0.0.1 --directory site`, open `http://localhost:4782/ko/studio-3d.html`, and put the address `http://localhost:8800`, the workspace and the token into the connection panel (or `AIS_LIVE.configure`). The page must be opened from an origin listed in `APP_CORS_ORIGINS`.
6. Click test: `AIS_BASE=http://localhost:8800 AIS_TOKEN=<token> AIS_WS=ws-local-3d node ai_creator_studio_3d_viewer/e2e/site_container.mjs` (connection test, a 5-angle render with the page's own look controls, a wrong token). 5 angles take about 18 s in the container.

## Pattern tee (E-0b 3b, minimal)
`top_mode: "pattern"` (default `"wrap"`) sews a two-panel tee (pattern scaled from one prototype: height from the body height, panel width from the body's measured chest, placed at the neck joint) and drops it on the **standing** body with Blender cloth (130 frames, shoulders pinned until frame 95).
About 70 seconds for one picture on the dev PC (20 CPUs, engine container; the wrap is about 10 s), measured 2026-11-30 - an earlier "7 minutes" came from runs whose cloth had tangled and is wrong; with fewer CPUs expect longer. Poses: standing, walking and hand_on_hip drape well (hem 0.56-0.58 of body height, 77-89 s); arms_raised leaves the sleeves rolled on the shoulders (hem 0.54) and sitting tears through the body (hem 0.38), so those two fall back to the wrap. Speed table: coarser cloth grid 0.02 (instead of 0.013) 50 s, plus cloth quality 5 36 s, plus 70 frames 24 s; the drape stays the same (hem 0.56-0.58 of body height) with a few less fine wrinkles; grid 0.026 and 60 frames (20 s) makes the sleeves blobby. `fabric` (`cotton|linen|denim|knit|silk`) sets the cloth numbers and the material look - plausible presets, **not measured** from real cloth.
Panel width is x0.85 of the prototype (won a 3-way test: longer settling and a neckline-only pin gave the same hem height 0.56 of body height but more bunching). Known limits: hem ends at the waist, the V neckline stays flat, only the tee (jeans/shoes stay wraps), no CI render of this mode (too slow; the API field is covered by `test_top_mode_and_fabric_reach_the_render_and_are_checked`).

`bottom_mode: "pattern"` (default `"wrap"`, standing pose only): trousers from two flat leg-and-waist panels (outline from this body's joints and hip/waist size), sewn at both outer seams, both inseams and the crotch, waist held until frame 95, denim cloth numbers (estimated, not measured).
Cloth quality 20 and a 0.008 m collision distance, panel gap 0.11 m, sewing force 25: the legs are fully covered on the tested body (female 162 cm); a small notch at the front of the waist and a small gap at the crotch remain. About 200 s with the pattern tee (quality 10 left a thigh hole where the cloth tunnelled through the body; self-collision off made the holes bigger; a wider gap left the seams open). Only one body was tested, and shoes stay wraps.

Tee width follows the measured chest (a broad male chest, 117 cm, left the shoulders bare when the width was fixed): checked on a 162 cm and a 175 cm woman and a 176 and a 182 cm man; the trousers get 5 cm of hip ease on each panel (1 cm left the men's inseam open because the legs were too narrow to close): checked on a 162 cm woman and a 176 and a 182 cm man - closed on the first two, on the 182 cm man a thin strip of inner thigh stays bare near the crotch.

`look.top_pattern` / `look.bottom_pattern` (`stripe`, `check`, `dot`) and `look.pattern_colour` (second colour, 0xRRGGBB; none = white on a dark garment, near-black on a light one) draw a procedural pattern over the garment colour with Blender texture nodes in object space (metres), so a stripe is about the same width on every body. Works for the wrap and for the pattern tee/trousers. Procedural only: an uploaded image as a pattern is not built (needs a rights check and a projection for the wrap).

`quality: "preview" | "final"` (default `"final"`, Blender engine): **preview** = a quicker, rougher cut - pattern tee with 70 cloth frames, a coarser cloth grid (0.02) and cloth quality 5, 8 Cycles samples, the short cap instead of strand hair, trousers as the wrap even when `bottom_mode: "pattern"`. Measured 2026-11-30 (female 162 cm, pattern tee + wrap trousers, strand hair asked, 2 angles): preview 26 s, final 81 s, same drape (hem 0.558 of body height). The picture size is the same in both. Not covered: a preview of the pattern trousers (they need cloth quality 20, about 3 minutes, so they stay a wrap in a preview).
Side view: the flat front and back panels start closer to each other towards the shoulders (taper 0.5), which removed the wing-like flaps at the shoulder tops seen from 90 degrees (on a 176 cm man they were large). Small tips can remain; from the front the shoulders look a little squarer.

Trousers ease: 5 cm per panel; men get up to 3 cm more as the hip measure goes from 95 to 101 cm (checked: 182 cm man - the inseam gap is now a thin strip, 176 cm man - closed). A woman at 8 cm ease got flared waist corners, so women stay at 5 cm.

### 바지 패턴 미리보기 (엔진 계획 2)
`quality:"preview"` 에서도 `bottom_mode:"pattern"`(두 장 판을 꿰맨 천 시뮬 바지, 서 있는 자세 한정)이 동작한다(전에는 wrap 로 대체). 측정(2026-12-01, Docker): 여성 63 s · 남성 67 s(티 래핑 포함), 몸 침투 0.5%·2.3 cm / 1.2%·4.0 cm, 구멍 없음. CI blender 잡 selftest 7/7 에 이 사례 포함.
