# Phase 14 — Test Results

Date: 2026-12-20
Branch: `main`
Environment: macOS, local Docker PostgreSQL (`fogmode-postgres`), backend `.venv`, frontend local Next.js, Playwright Chromium (desktop + mobile project).
No live AWS deployment, SNS publish, live RailRadar request, or Bedrock call was performed.

## Summary

| Check | Final result |
|---|---|
| Backend `pytest` | **181 passed, 1 warning** (0 skipped, 0 failed) |
| Backend `ruff check app tests` | **Passed** |
| Frontend `vitest run` | **40 passed** (9 files, 0 skipped) |
| Frontend `tsc --noEmit` | **Passed** |
| Frontend `npm run lint` | **Passed** |
| Frontend `npm run build` | **Passed** |
| Playwright E2E full suite | **17 passed** (desktop + mobile) |
| PostgreSQL migration upgrade/downgrade/re-upgrade | **Passed** for M2, M3, M5; M6 head round-trip passed |
| E2E screenshots in `docs/evidence/` | **Not created** (screenshots go to Playwright test artifacts) |

## Per-stage results

### Baseline (after `backup/pre-phase14-main`)
- Before the date fix, 1 baseline backend test failed: `tests/test_aws_integration.py::test_internal_endpoint_runs_existing_mock_monitoring_and_handles_replay` used a fixed `2026-12-19` timestamp, so on `2026-12-20` the journey was treated as completed. Fixed in `b500c27` by using `datetime.now(UTC)`.
- Backend after fix: **144 passed, 1 warning**.
- Ruff: passed.
- Frontend Vitest: **34 passed** (7 files).
- `tsc --noEmit`: passed.

### M2 — Personalised Transfers (`8645869`)
- PostgreSQL integration test database:
  - `alembic upgrade head` → `d4e5f6a7b8c9` passed.
  - `alembic downgrade b4c5d6e7f8a9` passed.
  - `alembic upgrade head` passed.
  - Local dev database upgraded to `d4e5f6a7b8c9`.
- Backend tests: initial run **158 passed, 2 failed** (`test_journey_personalisation_assign_clear_and_default`, `test_deleting_assigned_profile_detaches_journey`) because `JourneySummaryOut` schema was missing `transfer_profile`. Added `transfer_profile: dict | None = None` to `backend/app/schemas/journey.py`; rerun **160 passed, 1 warning**.
- Ruff: passed.
- Frontend: Vitest **40 passed** (9 files); `tsc --noEmit` passed; ESLint passed; production build passed and included `/profiles`.
- Playwright relevant regression: `core.spec.ts`, `auth.spec.ts`, `mobile.mobile.spec.ts` — **7 passed** (after migrating the local dev DB; first attempt failed because the local DB had not yet been migrated).
- Ownership/auth coverage: `test_profile_crud_validation_default_and_ownership` passed.

### M3 — Rescue Mode (`809ced3`)
- PostgreSQL integration test database:
  - `alembic upgrade head` → `e5f6a7b8c9d0` passed.
  - `alembic downgrade d4e5f6a7b8c9` passed.
  - `alembic upgrade head` passed.
  - Local dev database upgraded to `e5f6a7b8c9d0`.
- Backend tests: **169 passed, 1 warning**; Ruff passed.
- IST notification fix verified by rescue tests and E2E (rescue replan notification uses `format_ist_time`).
- Frontend: Vitest **40 passed**; `tsc --noEmit` passed; ESLint passed; production build passed.
- Playwright: `rescue.spec.ts` (2), `core.spec.ts` (4), `auth.spec.ts` (1), `mobile.mobile.spec.ts` (2) — **9 passed**.
- Validation/ownership coverage: confirmation flag false rejected with `confirmation_required` (422), stale/replayed analysis rejected (409), cross-user rescue state and replan return 404, out-of-scope alternative rejected.

### M5 — Smart Boarding Navigator (`940d73b`)
- PostgreSQL integration test database:
  - `alembic upgrade head` → `f6a7b8c9d0e1` passed.
  - Verified constraint names via `pg_constraint`:
    - `ck_journey_legs_valid_booking_class`
    - `ck_journey_legs_valid_booking_seat_range`
    - `ck_journey_legs_arrival_after_departure`
  - `alembic downgrade e5f6a7b8c9d0` passed.
  - `alembic upgrade head` passed.
- Backend tests: initial run **172 passed, 2 failed** (`test_boarding_layout_and_formation_are_data_driven_and_labelled_illustrative`, `test_confirm_boarding_requires_booking_and_confirm_flag`) because `JourneyLegOut` schema was missing booking fields. Added booking fields to `backend/app/schemas/journey.py`; rerun **174 passed, 1 warning**.
- Ruff: passed.
- Frontend: Vitest **40 passed**; `tsc --noEmit` passed; ESLint passed; production build passed and included `/journeys/[id]/boarding`.
- Playwright: `boarding.spec.ts` (1), `boarding.mobile.spec.ts` (1), `monitoring-workflow.spec.ts` (1), `core.spec.ts` (4), `mobile.mobile.spec.ts` (2) — **9 passed**. First attempt failed because the local dev DB was still at `e5f6a7b8c9d0` (the upgrade command had targeted the scratch DB via an exported override); local dev DB upgraded to `f6a7b8c9d0e1`, then all 9 passed.
- Screenshots were written to Playwright test artifact paths (`testInfo.outputPath`), and `docs/evidence/` was absent after the run.
- Booking invalidation, alert suppression, and ownership isolation covered by:
  - `test_final_leg_boarding_stops_alerts_and_background_monitoring`
  - `test_boarding_isolation_and_replan_invalidates_booking`

### M6 — Fog Companion (`f37cef6`)
- No new migration in M6. Migration head round-trip was rerun: downgrade `f6a7b8c9d0e1` → `e5f6a7b8c9d0`, upgrade → `f6a7b8c9d0e1`, current head confirmed.
- Backend tests: initial run **180 passed, 1 failed** in the newly written disabled-Bedrock test because the test monkeypatched `converse` and then called it directly expecting the guard error. Reordered the guard check before monkeypatching; rerun **181 passed, 1 warning**. Ruff passed.
- Provider safety:
  - `COMPANION_PROVIDER` defaults to `deterministic`.
  - `bedrock_available()` always returns `False`.
  - `converse()` raises before any AWS client/data access; Body sending journey tool results to Bedrock was removed.
  - No journey data or profile notes transmitted.
- Confirmation-gated replanning covered by `test_replan_is_proposed_but_only_applied_after_confirmation` and companion E2E.
- Frontend: Vitest **40 passed**; `tsc --noEmit` passed; ESLint passed; production build passed.
- Playwright: first full-suite run **16 passed, 1 failed** (`companion.spec.ts` second test: replan succeeded but companion panel unmounted and lost "Replan confirmed" when global SWR revalidation cleared current journey data). Fixed `revalidateAll()` in `frontend/app/(app)/journeys/[id]/page.tsx` to preserve the current journey key during global revalidation. Targeted rerun (`companion.spec.ts`, `rescue.spec.ts`, `core.spec.ts`) **8 passed**; full suite rerun **17 passed**.
- Ownership/isolation/prompt-injection coverage passed (`test_isolation_prompt_injection_and_validation`).

### Shared hardening (`a842dc6`)
- Backend tests after shared changes: **181 passed, 1 warning**; Ruff passed.
- `python3 -m py_compile infrastructure/aws/lambda/handler.py` passed.
- `scripts/check.sh` and `scripts/start-local.sh` verified executable (`100755` in Git index).
- Full Playwright suite after shared changes: **17 passed**; `docs/evidence/` absent.
- Docker Compose `127.0.0.1` bindings were applied at the file level; the running stack was not recreated.

## Tests not run / intentionally skipped

- **Live AWS deployment, Lambda/SNS publish, and real SNS delivery:** NOT RUN. No AWS deployment or SNS message was sent. Lambda handler was compile-checked and shared backend tests passed; no AWS integration test was run.
- **Live RailRadar requests:** NOT RUN. No RailRadar quota was consumed; mock/unit tests covered provider behavior and demo-station `unverified_station` logic.
- **Amazon Bedrock calls:** NOT RUN by design. Bedrock is hard-disabled and no data was sent.
- **Docker Compose stack restart with new `127.0.0.1` bindings:** NOT RUN. Compose file change is a bind-address-only change; existing running containers were left untouched.
- **Manual visual review / real mobile device testing:** NOT RUN. Desktop and mobile viewport E2E passed with horizontal-overflow checks on mobile, and screenshots were produced to temporary Playwright artifacts, but no human pixel review was performed.
- **Pytest skipped tests:** none (0 skipped). **Vitest skipped tests:** none. **Playwright skipped tests:** none.
- One pytest warning remains: Starlette/httpx `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead` (pre-existing dependency warning, not a failure).
