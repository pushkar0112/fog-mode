# Phase 13 — Safe Integration Plan for `cherry` Features

- **Audit date:** 2026-12-20
- **Source branch:** `origin/cherry` @ `f564640`
- **Base branch:** `main` @ `28a484b`
- **Status:** **Plan only.** No branch was created or switched, no merge/rebase/reset was run, no application file was modified, and nothing was committed or pushed.

---

## 1. Strategy decision

**Do not merge `cherry` into `main`.** The branches have unrelated Git histories and 49 shared files differ.

**Use selective, file-level integration on a new branch created from `main` later:**

```
integration/cherry-features  (future branch, from main)
```

Recommended sequence: **M2 → M3 → M5 → M6 (deterministic only)**. Each stage is a self-contained commit (or small set of commits) with its own regression run, so any stage can be reverted or postponed.

### Why file-level integration

1. `cherry` histories cannot be merged without `--allow-unrelated-histories` and mass conflicts.
2. `cherry` was built from a near-copy of `main`; 190 shared files are identical, so only the 49 differing files and 62 new files matter.
3. Several shared files mix multiple features (for example `journeys/[id]/page.tsx`, `services/api.ts`, `types/api.ts`, `monitor.py`). File-level integration with per-feature hunks keeps each stage reviewable and testable.
4. Attribution can be preserved in commit messages/PR description by referencing the original `cherry` commits and author `MCharan03` / `Fog Mode Dev`.

---

## 2. Pre-integration fixes and decisions (must do before or during the first stage)

### 2.1 Required code fixes in integration copies

1. **IST timezone in rescue notification** — `backend/app/services/rescue.py` line ~469:
   replace `alternative.scheduled_departure.strftime('%H:%M')` with `format_ist_time(alternative.scheduled_departure)` (import from `app.core.constants`). Keep the "IST" label.
2. **IST timezone in companion replies** — `backend/app/services/companion/service.py:168` (`_clock`):
   parse with `datetime.fromisoformat(value)` and format via `format_ist_time(...)`; handle non-string/None gracefully.
3. **Migration constraint names** — `backend/alembic/versions/f6a7b8c9d0e1_boarding.py`:
   - upgrade: use `op.f("ck_journey_legs_valid_booking_class")` and `op.f("ck_journey_legs_valid_booking_seat_range")`
   - downgrade: drop the same `op.f(...)` names
   - verify with `alembic upgrade head` and `alembic downgrade e5f6a7b8c9d0` on scratch PostgreSQL.
4. **Restore executable bits** — `chmod +x scripts/check.sh scripts/start-local.sh` (cherry changed mode from `100755` to `100644`).
5. **Guard ownerless journey** — `backend/app/services/personalisation.py` `resolve_journey_profile`: if `owner is None`, return `(None, "none")` before accessing `owner.id`.
6. **E2E screenshot paths** — `frontend/e2e/boarding.spec.ts` and `boarding.mobile.spec.ts`: write to `testInfo.outputPath("...")` or an opt-in `EVIDENCE_DIR` env var instead of always writing into `docs/evidence/`.

### 2.2 Decisions needed from the owner

| # | Decision | Recommended choice |
| --- | --- | --- |
| D1 | Approve creating `integration/cherry-features` from `main` and integrating by files | Approve |
| D2 | Evidence images: commit 16 PNGs / 6.1 MB or not | Do **not** commit large evidence blobs by default; keep only small docs, regenerate screenshots locally if needed |
| D3 | Companion for hackathon/staging | Set `COMPANION_PROVIDER=deterministic`; integrate Bedrock code behind the flag but keep it disabled |
| D4 | Bedrock (later) | Postpone. Before enabling: IAM `bedrock:InvokeModel` permission, approved region (not default `us-east-1`), privacy notice for journey/profile data, cost alarm/rate cap |
| D5 | Public endpoints `POST /connections/compare` and `GET /companion/meta` | Acceptable for demo (no user data) or require `CurrentUser`; decide before merging |
| D6 | Include Lambda demo-recipient filter (`SnsDemoRecipientId`) | Include as additive optional feature; default empty; document in staging runbook |
| D7 | Cherry extra docs (`AWS_SETUP_GUIDE.md`, `HANDOVER.md`, etc.) | Review separately; do not overwrite `main`'s Phase 10–12 and hackathon docs; merge only accurate, non-conflicting content |

### 2.3 Test environment prerequisite

- **PostgreSQL must be available** for backend tests and Alembic checks (Docker daemon running or local PostgreSQL). The 33 new backend tests and the full existing suite were **not executed** in this audit because PostgreSQL was unavailable.
- PostgreSQL is also the contract for the partial unique index; SQLite is not a supported substitute.

---

## 3. Exact integration sequence

### Stage 0 — Baseline verification on `main` (before creating the branch)

```bash
git switch main
git status                       # must be clean after docs are reviewed/committed later by owner
cd backend && .venv/bin/python -m pytest -q
.venv/bin/ruff check app tests
cd ../frontend && npx vitest run && npx next typegen && npx tsc --noEmit
# Start PostgreSQL-backed backend + frontend, then:
npx playwright test             # baseline 11 tests
cd ../backend && .venv/bin/alembic current   # expect b4c5d6e7f8a9
```

Expected baseline: backend suite green (144 test cases previously reported), frontend 34 passed, E2E 11 passed, Alembic head `b4c5d6e7f8a9`.

Then (only after approval):

```bash
git switch -c integration/cherry-features main
```

### Stage 1 — M2 Personalised Transfers

**New files to copy from `cherry`:**
- `backend/alembic/versions/d4e5f6a7b8c9_personalised_transfer_profiles.py`
- `backend/app/services/personalisation.py`
- `backend/app/api/v1/profiles.py`
- `backend/app/schemas/personalisation.py`
- `backend/tests/test_personalisation.py`
- `frontend/app/(app)/profiles/page.tsx`
- `frontend/components/personalisation/journey-profile-card.tsx`
- `frontend/components/personalisation/passenger-comparison.tsx`
- `frontend/components/personalisation/passenger-comparison.test.tsx`
- `frontend/lib/personalisation.ts`
- `frontend/lib/personalisation.test.ts`

**Shared files to edit with M2 hunks only:**
- `backend/app/core/constants.py` (`ProfileType`, `PROFILE_TYPES`) — keep `main`'s IST helpers
- `backend/app/core/config.py` (no M2 env; leave companion settings for Stage 4)
- `backend/app/models/__init__.py` (`TransferProfile`, `User.transfer_profiles`, `Journey.transfer_profile_id`, `Journey.transfer_profile`)
- `backend/app/db/seed.py` (`TransferProfile` import, `ensure_demo_profiles`, call in `seed`)
- `backend/app/services/risk_engine/types.py` (`ConnectionRiskContext.personalisation`)
- `backend/app/services/risk_engine/engine.py` (personalisation in breakdown, delay tolerances, personalised required fields, reason text; keep `main`'s `format_ist_time`/`format_ist_date`)
- `backend/app/services/train_data/service.py` (resolve profile/requirements in `_build_context`; do **not** yet apply unrelated freshness changes unless reviewed separately)
- `backend/app/services/monitor.py` (store `personalisation` in context; later stages add alternatives message)
- `backend/app/api/serializers.py` (`_personalised_fields`, profile in `journey_summary`, additive analysis fields)
- `backend/app/api/v1/connections.py` (`compare_connections`, personalisation block in `analyze_connection`, additive response fields)
- `backend/app/api/v1/trains.py` (`connection_options`, `TrainOptionOut.transfer`)
- `backend/app/api/v1/journeys.py` (`assign_transfer_profile`, `get_transfer_profile`)
- `backend/app/api/v1/router.py` (`profiles` import + include)
- `backend/app/schemas/connection.py`, `journey.py`, `station.py`
- `frontend/components/risk/connection-card.tsx` (personalised explanation)
- `frontend/components/layout/app-shell.tsx` (`/profiles` nav item)
- `frontend/lib/train.ts`, `frontend/lib/train.test.ts` (transfer-aware impossibility)
- `frontend/services/api.ts`, `frontend/types/api.ts` (M2 types/methods only)
- `frontend/app/(app)/planner/page.tsx`, `frontend/app/(app)/alternatives/page.tsx`, `frontend/app/(app)/journeys/[id]/page.tsx` (M2 card/explanation only)
- `frontend/test/fixtures.ts`, `frontend/e2e/core.spec.ts` (M2 fixture/assertion only)
- `frontend/playwright.config.ts` (cross-platform python path)
- `.env.example` (only if a M2 key is added — none required)
- `docs/API.md`, `ARCHITECTURE.md`, `DATABASE.md`, `RISK_ENGINE.md` (M2 sections only)

**Regression tests for Stage 1:**
- Backend: `pytest tests/test_personalisation.py` plus existing `test_risk_engine.py`, `test_api.py`, `test_alternatives.py`, `test_dashboard.py`, `test_monitoring_lifecycle.py`, `test_hardening.py`, `test_release_security.py`
- Alembic: `upgrade head` then `downgrade b4c5d6e7f8a9` then `upgrade head` on scratch DB
- Frontend: `vitest run` (expect 34 + 5 = 39), `next typegen && tsc --noEmit`
- E2E: `core.spec.ts`, `monitoring-workflow.spec.ts`, mobile spec (planner + journey detail)
- Manual/demo check: scenarios A–D still give Safe/Caution/High risk/Missed; compare demo shows Passenger A +15 margin (Caution) and Passenger B −3 margin (High risk).

**Rollback:** revert the Stage 1 commit(s); `alembic downgrade b4c5d6e7f8a9` if migration was applied.

### Stage 2 — M3 Rescue Mode

**New files:**
- `backend/alembic/versions/e5f6a7b8c9d0_rescue_mode.py`
- `backend/app/services/rescue.py`
- `backend/app/api/v1/rescue.py`
- `backend/app/schemas/rescue.py`
- `backend/tests/test_rescue.py`
- `frontend/components/rescue/rescue-panel.tsx`
- `frontend/e2e/rescue.spec.ts`

**Shared files (M3 hunks on top of Stage 1):**
- `backend/app/models/__init__.py` (`Journey.replans`, `JourneyReplan`, new `AlternativeRecommendation` columns)
- `backend/app/services/alternatives/engine.py` (profile overrides, fresh/stale status, data basis, ranking)
- `backend/app/services/monitor.py` (pass overrides, store `alternatives_message`, persist new alternative fields)
- `backend/app/api/serializers.py` (alternative fields; leg booking fields only if Stage 3 not yet applied — keep M3/M5 split clean)
- `backend/app/api/v1/router.py` (`rescue` router)
- `backend/app/api/v1/connections.py` / `schemas/connection.py` (only fields needed by alternatives/rescue)
- `backend/app/services/notifications/service.py` (keep M5 boarding suppression for Stage 3; M3 only adds its own notifications)
- `backend/tests/test_alternatives.py`, `test_monitoring_lifecycle.py`, `test_railradar.py` (only M3/relevant changes; the RailRadar demo-station honesty change can be accepted here with explicit review)
- `frontend/app/(app)/journeys/[id]/page.tsx` (mount `RescuePanel`)
- `frontend/app/(app)/alternatives/page.tsx` (data-basis/personalised requirement badge)
- `frontend/services/api.ts`, `frontend/types/api.ts` (rescue types/methods)
- `docs/*` (M3 sections)
- **Apply fix B1 (IST in `rescue.py` notification) before committing this stage.**

**Regression tests for Stage 2:**
- Backend: `pytest tests/test_rescue.py tests/test_personalisation.py tests/test_alternatives.py tests/test_monitoring_lifecycle.py tests/test_railradar.py tests/test_notifications.py`
- Alembic: `upgrade head` → `downgrade d4e5f6a7b8c9` → `upgrade head`
- Frontend: `vitest run`, `next typegen && tsc --noEmit`
- E2E: `rescue.spec.ts`, `core.spec.ts`, `monitoring-workflow.spec.ts`
- Manual/demo: activate journey → simulate 75 min delay → Rescue Mode active with ranked alternatives → confirm replan → journey changes, monitoring updated, notification timestamp correct in IST, ticket disclaimer visible; replay of stale analysis rejected.

### Stage 3 — M5 Smart Boarding Navigator

**New files:**
- `backend/alembic/versions/f6a7b8c9d0e1_boarding.py` (with fix B3 applied)
- `backend/app/services/boarding.py`
- `backend/app/api/v1/boarding.py`
- `backend/app/schemas/boarding.py`
- `backend/tests/test_boarding.py`
- `frontend/app/(app)/journeys/[id]/boarding/page.tsx`
- `frontend/components/boarding/boarding-scene.tsx`
- `frontend/components/boarding/coach-plan-2d.tsx`
- `frontend/e2e/boarding.spec.ts`, `frontend/e2e/boarding.mobile.spec.ts` (with fix B6 screenshot paths)

**Shared files (M5 hunks):**
- `backend/app/models/__init__.py` (`JourneyLeg` booking columns + check constraints; naming must match `op.f` migration)
- `backend/app/api/serializers.py` (`leg_out` booking fields)
- `backend/app/services/notifications/service.py` (suppress alerts for boarded legs)
- `backend/app/api/v1/router.py` (`boarding` router)
- `backend/app/services/rescue.py` (booking invalidation works with new fields via `hasattr`; no change needed, verify)
- `backend/app/schemas/journey.py` (`JourneyLegOut` booking fields)
- `frontend/app/(app)/journeys/[id]/page.tsx` ("Smart boarding" link)
- `frontend/services/api.ts`, `frontend/types/api.ts` (boarding types/methods)
- `frontend/test/fixtures.ts` (boarding fixture fields)
- `docs/*` (M5 sections)
- **Do not integrate 6.1 MB of `docs/evidence/` PNGs unless explicitly approved.**

**Regression tests for Stage 3:**
- Backend: `pytest tests/test_boarding.py tests/test_rescue.py tests/test_notifications.py tests/test_monitoring_lifecycle.py tests/test_api.py`
- Alembic: `upgrade head` → `downgrade e5f6a7b8c9d0` → `upgrade head`; confirm constraint names with `\d journey_legs` in psql or SQLAlchemy inspector
- Frontend: `vitest run`, `next typegen && tsc --noEmit`, production build (`npm run build`) to check bundle size
- E2E: `boarding.spec.ts`, `boarding.mobile.spec.ts`, plus `monitoring-workflow.spec.ts`; verify no repo files are modified by test runs
- Manual/demo: save booking (3A, B1–B4, berth 1–64), 3D exterior/cutaway and 2D fallback, reduced-motion, confirm boarding on final leg → monitoring completed → alerts suppressed; replan after booking clears/invalidates booking.

### Stage 4 — M6 Fog Companion (deterministic path first)

**New files:**
- `backend/app/services/companion/__init__.py`, `i18n.py`, `provider.py`, `service.py`, `tools.py`
- `backend/app/api/v1/companion.py`
- `backend/app/schemas/companion.py`
- `backend/tests/test_companion.py`
- `frontend/components/companion/companion-panel.tsx`
- `frontend/e2e/companion.spec.ts`

**Shared files (M6 hunks):**
- `backend/app/core/config.py` (companion settings; keep `BEDROCK_REGION` documented; staging default deterministic)
- `backend/app/api/v1/router.py` (`companion` router)
- `backend/app/models/__init__.py` (no changes)
- `frontend/app/(app)/journeys/[id]/page.tsx` (mount `CompanionPanel`)
- `frontend/services/api.ts`, `frontend/types/api.ts` (companion types/methods)
- `README.md`, `.env.example` (companion vars with safe defaults; remove/avoid static AWS key guidance), docs (M6 sections + Bedrock security note)
- **Apply fix B2 (IST in companion `_clock`) before committing this stage.**
- **Default for hackathon/staging:** `COMPANION_PROVIDER=deterministic`. Keep `provider.py` code in place but document Bedrock as disabled pending approval (D4).

**Regression tests for Stage 4:**
- Backend: `pytest tests/test_companion.py tests/test_personalisation.py tests/test_rescue.py tests/test_boarding.py` plus full suite
- Frontend: `vitest run` (expect 40), `next typegen && tsc --noEmit`, production build
- E2E: `companion.spec.ts`, plus full E2E suite on desktop and mobile
- Security checks: confirm `/companion/meta` and `/connections/compare` auth decision (D5); confirm no Bedrock call in deterministic mode; confirm prompt-injection/isolation tests pass; confirm companion cannot mutate a plan without confirmation.

### Stage 5 — Optional shared/AWS/packaging items

- `infrastructure/aws/lambda/handler.py` + `template.yaml` (`SnsDemoRecipientId`, default empty)
- `backend/app/services/notifications/outbox.py` (`recipient_id` in claimed batch)
- `backend/tests/test_aws_integration.py` (recipient filter test)
- `infrastructure/local/docker-compose.yml` (`127.0.0.1` bindings — keep)
- `scripts/check.sh`, `scripts/start-local.sh` (restore executable bit, do not copy mode regression)
- `frontend/e2e/monitoring-workflow.spec.ts` (keep the `testInfo.outputPath` improvement)
- Cherry docs (`AWS_SETUP_GUIDE.md`, `HANDOVER.md`, etc.): review and merge only content that does not contradict `main`'s Phase 10–12 operations docs; update `docs/PHASE_11_2_DEPLOYMENT_RUNBOOK.md` if the demo recipient parameter is used. Do **not** enable EventBridge or Bedrock.

---

## 4. Consolidated regression plan

After all desired stages, run on PostgreSQL-backed local stack:

```bash
# Backend
cd backend
.venv/bin/ruff check app tests
.venv/bin/python -m compileall -q app
.venv/bin/python -m pytest -q
.venv/bin/alembic current
# scratch DB migration round trip
.venv/bin/alembic upgrade head
.venv/bin/alembic downgrade b4c5d6e7f8a9
.venv/bin/alembic upgrade head

# Frontend
cd ../frontend
npx vitest run
npx next typegen
npx tsc --noEmit
npm run build
npx playwright test              # desktop + mobile
```

### Required regression scenarios

1. **Demo scenarios A–D** keep Safe / Caution / High risk / Missed verdicts and +60 / +15 / −15 / −35 minute margins.
2. **Two-passenger comparison** gives Passenger A Caution (+15 margin) and Passenger B High risk (−3 margin) from the real engine.
3. **Personalisation origin** is shown: profile vs provider vs saved preference vs system default; walking override never double-counted.
4. **Rescue Mode** activates automatically, ranks alternatives, marks fresh running vs timetable-only honestly, requires confirmation, rejects stale/replayed analyses, updates leg + monitoring, invalidates booking, notification time is IST.
5. **Boarding Navigator** validates 3A / B1–B4 / berth 1–64, saves and clears booking correctly, clears boarding confirmation on edit, uses 2D fallback when WebGL is absent, respects reduced motion, suppresses alerts after boarding, marks final-leg monitoring completed.
6. **Companion** labels deterministic provider, answers from real tools, validates actions, proposes replan without applying it, rejects other users' journeys, handles Hindi/Telugu, falls back honestly on provider failure. No Bedrock call in deterministic mode.
7. **UNKNOWN honesty**: missing transfer estimate, stale status, or missing timestamp never becomes SAFE or zero.
8. **Security**: ownership isolation for all new endpoints; rate limits still enforced; no secrets in repo; unauthenticated endpoint decision recorded.
9. **Train Mode**: mock provider scenarios unchanged; dashboard, notifications, demo lab, auth, settings, flights unaffected.

---

## 5. Risk register for integration

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Mixed-feature shared files cause accidental regressions | Medium | High | Apply per-stage hunks; review diff; run stage regression tests |
| Backend tests not run before integration | High (currently unavailable) | High | Require PostgreSQL and green full suite before/after each stage |
| Migration naming drift (`f6a7`) | High if not fixed | Medium | Apply `op.f(...)` fix; inspect schema constraints |
| Timestamp regression reappears (B1/B2) | High if copied verbatim | Medium | Apply fixes in stages 2 and 4; assert IST in tests |
| Evidence PNG bloat / dirty tree | High if copied | Low–Medium | Exclude binaries; fix E2E output paths |
| Bedrock silently enabled on AWS | Medium | High (cost/privacy) | Default `deterministic` in staging; gate `auto`; add IAM/privacy/cost only after approval |
| Live RailRadar demo-station UNKNOWN change surprises demo | Low (staging uses mock) | Medium | Document; keep `TRAIN_DATA_PROVIDER=mock` for hackathon |
| Replan partial transaction on refresh failure | Low | Medium | Confirm session rollback behavior; add regression test if needed |
| Concurrent default-profile conflict | Low | Low | Handle unique violation or serialise per user |

---

## 6. Blockers

1. Explicit approval to create `integration/cherry-features` from `main` and start file-level integration.
2. PostgreSQL/Docker available to run full backend tests and Alembic upgrade/downgrade checks.
3. Fixes B1, B2 (IST formatting), B3 (migration constraint names), B4 (script modes), B6 (owner guard), B5 (E2E screenshot paths) approved/applied in integration copies.
4. Evidence-image policy decision (keep docs only vs commit 6.1 MB PNGs).
5. Auth decision for `POST /connections/compare` and `GET /companion/meta`.
6. Bedrock decision: recommended disabled for hackathon/staging; if ever enabled, IAM permission, region, privacy notice, cost cap required.
7. Optional AWS demo-recipient parameter (`SnsDemoRecipientId`) must be reflected in main's staging runbook/env examples if adopted.

---

## 7. Final recommendation

- **Recommend integrating:** M2 Personalised Transfers, M3 Rescue Mode, M5 Smart Boarding Navigator, and the deterministic part of M6 Fog Companion — in that order, on a new branch from `main`, with the fixes above.
- **Recommend postponing:** Bedrock enablement (live generative AI), large evidence binaries, and cherry's extra operational docs until individually reviewed.
- **Reject:** merging unrelated histories, copying executable-bit regressions, and treating simulated visuals/times/availability as real.

### Exact next implementation sequence (after owner approval)

1. Review these three Phase 13 docs; record decisions D1–D7 in the integration branch PR/issue.
2. Start PostgreSQL (or Docker daemon); run Stage 0 baseline on `main`: backend pytest, Ruff, frontend Vitest/typecheck/build, E2E, `alembic current`.
3. Create `integration/cherry-features` from `main` (do not touch `cherry`).
4. Apply Stage 1 (M2) + ITS regression run; commit with attribution note.
5. Apply Stage 2 (M3) including IST fix B1; migration round-trip; regression run; commit.
6. Apply Stage 3 (M5) including migration naming fix B3 and screenshot fix B5; regression run; commit.
7. Apply Stage 4 (M6 deterministic) including IST fix B2; set `COMPANION_PROVIDER=deterministic`; regression run; commit. Keep Bedrock code disabled.
8. Apply Stage 5 optional shared/AWS/packaging items; restore script modes; decide evidence and docs; run full suite and E2E.
9. Prepare integration PR for owner review; do not enable EventBridge, Bedrock, or real SNS publishing; update hackathon docs/demo script to include the new features.
