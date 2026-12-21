# Phase 14 — Selective Cherry Feature Integration Report

Date: 2026-12-20
Branch: `main`
Source branch reviewed: `origin/cherry` (`f5646403eedbf9c704224abdac5b452a64bcf846`)
Backup tag created before changes: **`backup/pre-phase14-main`** → `28a484bd6a184963837e6ff26a2c845ee1ddcd3d`
No merge was performed. No push was performed. No AWS deployment, SNS publish, live RailRadar request, or Bedrock call was made.

## 1. Git commits on `main`

| Order | Commit | Description |
|---|---|---|
| 0 | `28a484b` | Original `main` HEAD (tagged `backup/pre-phase14-main`) |
| 1 | `f77b41c` | Commit pre-existing untracked Phase 13 audit documents separately |
| 2 | `b500c27` | Make internal monitoring replay test time-relative (baseline test fix) |
| 3 | `8645869` | **M2** Personalised transfer profiles |
| 4 | `809ced3` | **M3** Rescue Mode (with IST notification-time fix) |
| 5 | `940d73b` | **M5** Smart Boarding Navigator |
| 6 | `f37cef6` | **M6** Fog Companion (Bedrock disabled by default) |
| 7 | `a842dc6` | Shared hardening: SNS demo recipient filter, localhost Compose bindings |
| 8 | Docs commit immediately after `a842dc6` | Phase 14 integration report and test results |

Working tree was clean before each feature commit. `.cherry-src/` was used only as a temporary untracked extraction of `origin/cherry` and was deleted before the documentation commit.

## 2. Features successfully integrated

### M2 — Personalised Transfers (`8645869`)
- Added transfer profile model, migration `d4e5f6a7b8c9`, schemas, personalisation service, `/transfer-profiles` API, journey profile assignment API, planner/profile UI, comparison UI, and tests.
- Preserved existing planner and connection-risk calculations; personalisation is additive and provider walking estimates are overridden only when a profile supplies walking minutes.
- Validated ownership/auth: profile CRUD/default and cross-user access are covered by `test_profile_crud_validation_default_and_ownership`.
- Added `transfer_profile` to journey summary serialization and schema.
- Wiring added only for M2; alternatives/rescue, boarding, and companion edits were deferred to their stages.

### M3 — Rescue Mode (`809ced3`)
- Added rescue models (`JourneyReplan`), alternative provenance/personalisation columns, migration `e5f6a7b8c9d0`, rescue service/API/schemas, rescue UI, and rescue tests.
- Preserved explicit confirmation before replanning (`confirm: false` is rejected with `confirmation_required`) and stale-analysis/replay validation.
- **IST fix:** `backend/app/services/rescue.py` now uses `format_ist_time(alternative.scheduled_departure)` instead of raw `strftime('%H:%M')` for the replan notification.
- Alternative provenance/ranking integrated: `fresh_running` vs `timetable_only`, profile walking overrides, boarding/safety requirements, destination arrival/waiting-time ranking, stale/cancelled handling.
- Live RailRadar demo-station transfer honesty integrated (`unverified_station` for fictional demo stations; mock scenarios unchanged).
- Ownership tested: another user gets 404 for rescue state and replan; replan endpoints require ownership and confirmation.

### M5 — Smart Boarding Navigator (`940d73b`)
- Added journey-leg booking fields/constraints, migration `f6a7b8c9d0e1`, boarding service/API/schemas, 3D/2D boarding UI, booking/boarding confirmation flow, and tests.
- **Migration constraint fix:** migration uses `op.f("ck_journey_legs_valid_booking_class")` and `op.f("ck_journey_legs_valid_booking_seat_range")` in both upgrade and downgrade, matching the SQLAlchemy naming convention. PostgreSQL confirmed both constraint names.
- Preserved booking invalidation: confirmed replan clears booking fields and records them in `journey_replans.invalidated_booking`.
- Preserved alert suppression: confirmed boarding suppresses delay/connection/stale alerts for the boarded leg; final-leg boarding marks monitoring completed.
- **E2E screenshots:** `boarding.spec.ts`, `boarding.mobile.spec.ts`, and `monitoring-workflow.spec.ts` now write screenshots to Playwright `testInfo.outputPath(...)` under test artifacts, not `docs/evidence/`. No `docs/evidence/` directory exists in `main`.
- Ownership/validation covered by `test_boarding_isolation_and_replan_invalidates_booking` and validation tests.

### M6 — Fog Companion (`f37cef6`)
- Added companion schemas, deterministic intent matcher/tools/i18n, API/UI panel, and tests.
- **Default provider:** `COMPANION_PROVIDER` defaults to `deterministic`.
- **IST fix:** `_clock()` in `backend/app/services/companion/service.py` now parses ISO time and formats with `format_ist_time()` (naive timestamps treated as UTC).
- **Confirmation-gated replanning preserved:** companion only returns a replan action with `requires_confirmation: true`; the UI applies it only after explicit confirmation through `/rescue/replan`.
- **Bedrock disabled / no data transmission:** `bedrock_available()` always returns `False`; `converse()` raises before any AWS client or data access; Bedrock body was removed. Journey data and profile notes are never transmitted to Bedrock. If `COMPANION_PROVIDER` is set to `bedrock`/`auto`, the service stays deterministic and reports `fallback_reason: "bedrock_disabled"` (the original cherry test expecting Bedrock use was replaced with a disabled/no-transmission test).
- Fixed journey-page SWR revalidation so global revalidation does not clear the current journey and unmount the companion panel; replay confirmation state remains visible after replan (`f37cef6`).
- Ownership/isolation/prompt-injection covered by `test_isolation_prompt_injection_and_validation`; companion actions never change plans without confirmation.

## 3. Exact files added and modified

### M2 commit `8645869`
Added:
- `backend/alembic/versions/d4e5f6a7b8c9_personalised_transfer_profiles.py`
- `backend/app/api/v1/profiles.py`
- `backend/app/schemas/personalisation.py`
- `backend/app/services/personalisation.py`
- `backend/tests/test_personalisation.py`
- `frontend/app/(app)/profiles/page.tsx`
- `frontend/components/personalisation/journey-profile-card.tsx`
- `frontend/components/personalisation/passenger-comparison.tsx`
- `frontend/components/personalisation/passenger-comparison.test.tsx`
- `frontend/lib/personalisation.ts`
- `frontend/lib/personalisation.test.ts`

Modified:
- `backend/app/api/serializers.py`
- `backend/app/api/v1/connections.py`
- `backend/app/api/v1/journeys.py`
- `backend/app/api/v1/router.py`
- `backend/app/api/v1/trains.py`
- `backend/app/core/constants.py`
- `backend/app/db/seed.py`
- `backend/app/models/__init__.py`
- `backend/app/schemas/connection.py`
- `backend/app/schemas/journey.py`
- `backend/app/schemas/station.py`
- `backend/app/services/monitor.py`
- `backend/app/services/risk_engine/engine.py`
- `backend/app/services/risk_engine/types.py`
- `backend/app/services/train_data/service.py`
- `backend/tests/test_api.py`
- `frontend/app/(app)/journeys/[id]/page.tsx`
- `frontend/app/(app)/planner/page.tsx`
- `frontend/components/layout/app-shell.tsx`
- `frontend/components/risk/connection-card.tsx`
- `frontend/e2e/core.spec.ts`
- `frontend/lib/train.test.ts`
- `frontend/lib/train.ts`
- `frontend/services/api.ts`
- `frontend/test/fixtures.ts`
- `frontend/types/api.ts`

### M3 commit `809ced3`
Added:
- `backend/alembic/versions/e5f6a7b8c9d0_rescue_mode.py`
- `backend/app/api/v1/rescue.py`
- `backend/app/schemas/rescue.py`
- `backend/app/services/rescue.py`
- `backend/tests/test_rescue.py`
- `frontend/components/rescue/rescue-panel.tsx`
- `frontend/e2e/rescue.spec.ts`

Modified:
- `backend/app/api/serializers.py`
- `backend/app/api/v1/router.py`
- `backend/app/models/__init__.py`
- `backend/app/services/alternatives/engine.py`
- `backend/app/services/monitor.py`
- `backend/app/services/train_data/railradar.py`
- `backend/app/services/train_data/service.py`
- `backend/tests/test_alternatives.py`
- `backend/tests/test_monitoring_lifecycle.py`
- `backend/tests/test_railradar.py`
- `frontend/app/(app)/alternatives/page.tsx`
- `frontend/app/(app)/journeys/[id]/page.tsx`
- `frontend/services/api.ts`
- `frontend/types/api.ts`

### M5 commit `940d73b`
Added:
- `backend/alembic/versions/f6a7b8c9d0e1_boarding.py`
- `backend/app/api/v1/boarding.py`
- `backend/app/schemas/boarding.py`
- `backend/app/services/boarding.py`
- `backend/tests/test_boarding.py`
- `frontend/app/(app)/journeys/[id]/boarding/page.tsx`
- `frontend/components/boarding/boarding-scene.tsx`
- `frontend/components/boarding/coach-plan-2d.tsx`
- `frontend/e2e/boarding.mobile.spec.ts`
- `frontend/e2e/boarding.spec.ts`

Modified:
- `backend/app/api/serializers.py`
- `backend/app/api/v1/router.py`
- `backend/app/models/__init__.py`
- `backend/app/schemas/journey.py`
- `backend/app/services/notifications/service.py`
- `frontend/app/(app)/journeys/[id]/page.tsx`
- `frontend/e2e/monitoring-workflow.spec.ts`
- `frontend/services/api.ts`
- `frontend/types/api.ts`

### M6 commit `f37cef6`
Added:
- `backend/app/api/v1/companion.py`
- `backend/app/schemas/companion.py`
- `backend/app/services/companion/__init__.py`
- `backend/app/services/companion/i18n.py`
- `backend/app/services/companion/provider.py`
- `backend/app/services/companion/service.py`
- `backend/app/services/companion/tools.py`
- `backend/tests/test_companion.py`
- `frontend/components/companion/companion-panel.tsx`
- `frontend/e2e/companion.spec.ts`

Modified:
- `backend/app/api/v1/router.py`
- `backend/app/core/config.py`
- `frontend/app/(app)/journeys/[id]/page.tsx`
- `frontend/services/api.ts`
- `frontend/types/api.ts`

### Shared hardening commit `a842dc6`
Modified:
- `backend/app/services/notifications/outbox.py` — adds `recipient_id` to claimed delivery items.
- `infrastructure/aws/lambda/handler.py` — optional `SNS_DEMO_RECIPIENT_ID` filter and plain-text demo body; empty default preserves existing behavior.
- `infrastructure/aws/template.yaml` — optional `SnsDemoRecipientId` parameter (default empty).
- `infrastructure/local/docker-compose.yml` — binds Postgres/API/web to `127.0.0.1`.

### Baseline/preparation commits
- `f77b41c`: added `docs/PHASE_13_CHERRY_BRANCH_AUDIT.md`, `docs/PHASE_13_COMPATIBILITY_MATRIX.md`, `docs/PHASE_13_SAFE_INTEGRATION_PLAN.md` (already present untracked before Phase 14 work).
- `b500c27`: `backend/tests/test_aws_integration.py` — made the internal monitoring replay test use `datetime.now(UTC)` so the fixed 2026-12-19 date does not mark a journey completed on 2026-12-20.

## 4. Changes intentionally excluded

- Cherry documentation files (`docs/API.md`, `ARCHITECTURE.md`, `AWS_SETUP_GUIDE.md`, `DATABASE.md`, `DEVELOPMENT_STATUS.md`, `HANDOVER.md`, `KNOWN_LIMITATIONS.md`, `MASTER_EXECUTION_PLAN.md`, `RISK_ENGINE.md`, `VERIFICATION_REPORT.md`) were not copied, to avoid overwriting existing `main` docs or importing unverified claims.
- All 16 cherry `docs/evidence/*.png` evidence images (about 6.1 MB) were excluded. E2E screenshots use temporary Playwright output instead.
- `README.md`, `WINDOWS.md`, and `Start-FogMode.cmd` were not copied (unrelated platform/documentation changes).
- `.env.example` cherry companion block was not copied; it contained `COMPANION_PROVIDER=auto` and static AWS credential guidance. Runtime default is `deterministic` and Bedrock is disabled.
- Cherry migration-mode regression on `scripts/check.sh` and `scripts/start-local.sh` (100755 → 100644) was rejected. `main` keeps both files at mode `100755` (verified with `git ls-files -s`).
- Cherry changes to `frontend/playwright.config.ts` (Windows Python path and optional `DATABASE_URL` forwarding) were not applied; the existing config works for the verified E2E runs and custom ports were supplied via `PLAYWRIGHT_API_PORT` / `PLAYWRIGHT_WEB_PORT`.
- Cherry changes to `backend/tests/test_aws_integration.py` were not copied; `main` keeps its time-relative fix (`b500c27`).
- Bedrock generative path was intentionally not integrated: `provider.py` was reduced to a disabled gate, and the cherry Bedrock-use test was replaced by a disabled/no-transmission test.

## 5. Migration results (PostgreSQL)

All migrations were tested on a scratch PostgreSQL database (`fogmode_phase14_mig`, since dropped) and then applied to the local dev database.

| Stage | Revision | Upgrade | Downgrade | Re-upgrade | Result |
|---|---|---|---|---|---|
| Baseline | `b4c5d6e7f8a9` | — | — | — | Existing head |
| M2 | `d4e5f6a7b8c9` | Passed | Downgraded to `b4c5d6e7f8a9` | Passed | Passed |
| M3 | `e5f6a7b8c9d0` | Passed | Downgraded to `d4e5f6a7b8c9` | Passed | Passed |
| M5 | `f6a7b8c9d0e1` | Passed | Downgraded to `e5f6a7b8c9d0` | Passed | Passed |
| M6 | `f6a7b8c9d0e1` | No new migration | Downgraded to `e5f6a7b8c9d0` | Passed | Passed |

M5 PostgreSQL constraint names confirmed after upgrade:
- `ck_journey_legs_arrival_after_departure`
- `ck_journey_legs_valid_booking_class`
- `ck_journey_legs_valid_booking_seat_range`

Local dev database (`fogmode`) was upgraded to `f6a7b8c9d0e1` so E2E could run. Scratch database was dropped after verification.

## 6. Test and regression summary

Detail is in `docs/PHASE_14_TEST_RESULTS.md`.

- **Backend:** baseline after date fix 144 passed → final **181 passed, 1 warning** (no skipped tests).
- **Frontend unit (Vitest):** baseline 34 passed → final **40 passed** across 9 files (no skipped tests).
- **Ruff:** passed at every stage.
- **TypeScript (`tsc --noEmit`):** passed at every stage.
- **ESLint:** passed at every stage.
- **Next.js production build:** passed at every stage, including `/profiles` and `/journeys/[id]/boarding`.
- **Playwright E2E:** final full suite **17 passed** (desktop + mobile), including auth, core Train Mode, monitoring lifecycle, Flight Mode, Rescue Mode, Smart Boarding desktop/mobile, and Fog Companion. No `docs/evidence/` was created.
- **Train Mode regressions:** mock scenarios A–D, planner/risk/alternatives, monitoring lifecycle, mobile Train Mode workflow, and auth all passed in the final suite.
- **Auth/authorization/ownership:** M2 profile ownership tests, M3 rescue cross-user isolation tests, M5 boarding cross-user isolation tests, and M6 companion isolation/prompt-injection tests passed.

## 7. Remaining limitations

- Amazon Bedrock is hard-disabled. No generative replies are available; privacy, IAM, region, cost controls, and data-minimisation review are still required before enabling it. No journey data or profile notes are sent anywhere.
- Live RailRadar was not called (no quota consumed). In live mode, demo stations intentionally return `unverified_station` instead of fictional walk times; this behavior is covered by unit tests, not a live RailRadar run.
- AWS Lambda/SNS changes were syntax-checked and unit-tested only; no deployment or real SNS publish was performed. The demo-recipient filter defaults to empty, preserving existing behavior until explicitly configured.
- Local Docker Compose port bindings were changed to `127.0.0.1`; the running local stack was not restarted/recreated after that edit.
- Boarding coach formations/berth layouts are clearly labelled illustrative demo data, not real train formations or platform positions.
- Smart Boarding UI uses a WebGL-capable browser for the 3D view; E2E verifies desktop and mobile viewport layout and the 2D fallback. No manual visual pixel review was performed.
- `docs/PHASE_13_*` documents remain in `main`; cherry documents were not merged or overwritten.
