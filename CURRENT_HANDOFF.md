# 아나운서 작업 핸드오프 (2027-01-02)

## 현재 진행 중
- 아나운서 움직임 전수 재생성 준비 중. 시범 v3(하린 정면)까지 만들었고, 생동감을 넣은 시범을 진행 중입니다.
- 시범 v3 결과: 고개·배경 고정, 얼굴 점 제거, 호흡+눈깜빡임만 있어 움직임이 너무 적다는 지적을 받았습니다. 한계는 기존 모델(유진·단아)만큼의 생동감이 없다는 것입니다.
- 방향: 말하면서 자연스럽게 움직이는 정도는 괜찮지만, 고개를 과하게 흔들면 안 됩니다. 미세한 고개·손 움직임과 호흡, 눈깜빡임이 연속적으로 있어야 합니다.
- 시범이 승인되면 약 41개 루프(특별 8명 의상 포함 9종, 일반 조정 7명, 신규 5명 채원·소율·나연·지아·소피아의 정면+스탠딩, 하연 정면 교체본)를 한 번에 묶어 재생성합니다.

## 완료된 사항
- 특별 구역: 하린·루아·마리·테아·아델·세라·리아·비비안리(네이비 수트+크림 블라우스 의상 2종). 잠금은 전부 해제돼 Lee가 모두 선택할 수 있습니다. 단, 에이전트는 Lee 지시 없이 특별 구역을 임의로 선택하면 안 됩니다.
- 하연 정면: 이름은 하연 그대로 유지하고 모델만 교체했습니다. 별도 이름 카드는 만들지 않습니다.
- 특별 구역 음성 음량을 일반 구역 수준(-18.4 LUFS)으로 정규화했고, 미리보기에서 음성이 함께 재생됩니다.
- 특별 구역 스탠딩을 전신으로 교체했고, 라이브러리에 구역(전체/일반/특별)·종류(전체/정면/OTS/스탠딩/전신) 필터를 추가했습니다. 크게 보기 전/후 이동은 필터 안에서만 움직입니다.
- 카드 62장, 특별 구역 18장 (PR #374 병합 기준).

## 남은 일
1. 생동감 시범 승인 후 약 41개 루프 전수 재생성 (한 번의 PR로 묶을 것).
2. 집 PC 로컬에서 카드 클릭 → 크게 보기 → 음성 → 선택 → 립싱크까지 직접 확인.
3. 공개 페이지(Cloudflare Pages)는 옛 버전이라 새 카드가 안 보입니다. 배포가 필요합니다.

## 집 PC 적용
`cd C:\dev\ai_studio_wt\local_vton; git fetch origin; git checkout main; git pull --ff-only origin main; Start-Process "http://127.0.0.1:4782/ko/studio-video.html"`

열린 페이지에서 Ctrl+F5로 새로고침합니다.

## 작업 원칙 (Lee 지시)
- 모든 수행 전에 프롬프트 템플릿 기준을 먼저 읽고 적용: 핵심 의도 파악, 약점·실패 이유 분석, 최종 지점에서 역산, 전문가 관점 평가.
- 같은 일을 반복하지 말고, 변경은 한 번에 묶어 승인과 배포 횟수를 최소화합니다.
- 무엇을 진행 중인지와 어떻게 처리할 예정인지 먼저 말합니다.
- 끝나기 전에 직접 확인하고, 확인한 것과 못 한 것을 나눠 보고합니다.

---

# AI CREATOR STUDIO — Current Handoff BUILD-00209

Active continuation point: **BUILD-00209 completed (local audit + dependency manifest repair)**.

## Verified baseline
- Canonical latest source package available in Library: BUILD-00208 ZIP.
- Supabase project `AI Characters STUDIO` (`lmdhgqfqvfyymfrovaty`) is ACTIVE_HEALTHY in Seoul (`ap-northeast-2`), PostgreSQL 17.11.
- Cloud migration ledger contains four migrations: initial app schema, security policy/index hardening, advisor remediation, and private worker-table lockdown.
- Eight app tables in `public` have RLS enabled and authenticated policies.
- Two `private` worker/internal tables have no ordinary-role schema USAGE; service_role table grants only.
- All three Supabase Storage buckets (`acs-assets`, `acs-gallery`, `acs-outputs`) are private.
- Security Advisor returned zero lints. Performance Advisor lists unused-index informational findings; do not remove without workload evidence.
- A broad SQL grant issue remains: `anon` has DML and table-level TRUNCATE/TRIGGER/REFERENCES on app tables; `authenticated` also has TRUNCATE. RLS does not replace SQL privileges. A narrowly scoped grant-hardening migration is recommended but was not executed.

## Completed in BUILD-00209
- Added `ai_creator_studio_backend_starter/docs/SUPABASE_LIVE_READINESS_AUDIT_BUILD-00209.md`.
- Fixed `requirements.txt` malformed escaped newline between `python-multipart` and `Pillow`.
- Revalidated all backend tests: 475 passed / 0 failed.
- Python compileall and requirement-line assertions passed.
- No cloud database/data mutation was performed.

## Architecture boundary
- Source uses SQLite for all runtime repositories and local filesystem for private assets/output storage.
- PostgreSQL selection fails closed. The SQLite-to-PostgreSQL bundle tool is a migration utility, not a runtime adapter.
- No Supabase Storage adapter is present.
- Vercel integration awaits connection. Viewer is currently packaged as a React/Three.js library; backend uses durable independent workers and local file storage, and should not be force-deployed as one serverless function.
- AI Provider defaults to mock and no real generation was called.

## Next priorities
1. Reconcile least-privilege grants for `anon` and `authenticated` against actual API usage. Implement and validate on an isolated development schema/project before production application.
2. Add tests for RLS, owner membership triggers, cross-workspace access and role escalation with actual authenticated test identities.
3. Implement the PostgreSQL runtime adapter for all repositories/workers and transaction/lease/idempotency semantics; then validate against Supabase branch/dev project.
4. Implement private Supabase Storage adapter and lifecycle tests before switching off local storage.
5. Connect Vercel and audit frontend build entrypoint; prepare Preview deploy only after app build is deterministic.
6. Continue baseline BUILD-00208 next priorities: output→asset import state review, dry-run orphan-file inventory and Lookbook archive/restore idempotency/race tests.

## Validation record
- Full backend pytest: 475 passed / 0 failed.
- Focused Postgres readiness/migration/storage/repository tests: 56 passed.
- `compileall app tests`: PASS.
- PostgreSQL local environment probe: BLOCKED (no driver, server tools, Docker/Podman).
- No live PostgreSQL runtime or Vercel deployment test claimed.
