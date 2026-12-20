# Phase 13 — `cherry` vs `main` Compatibility Matrix

- **Audit date:** 2026-12-20
- **`main`:** `28a484b`
- **`cherry`:** `origin/cherry` = `f564640`
- **Comparison type:** tree-to-tree (`git diff main origin/cherry`), because `git merge-base` finds no common ancestor
- **No files were modified during this analysis.** Only the three Phase 13 docs were added.

---

## 1. Unrelated Git history

### Facts

- `git merge-base main origin/cherry` → **no merge base**.
- `cherry` has 7 commits with its own root commit `d7c76e3` ("M1 baseline checkpoint").
- `main` has its own history ending at `28a484b`.
- Despite unrelated histories, the `cherry` tree is a near-superset of `main`:
  - 301 files in `cherry`
  - 62 files only in `cherry`
  - 0 files only in `main`
  - 49 shared files with different content
  - 190 shared files byte-identical

### Implications

1. **`git merge cherry` / `git rebase cherry` is unsafe.** Git would refuse without `--allow-unrelated-histories`, and even then every shared file differing between the trees is a conflict candidate. History and attribution would be distorted.
2. **`git cherry-pick` of the 7 commits is also unsafe as-is.** The M1 baseline commit would try to replay a snapshot history that does not share `main`'s parentage and may touch files differently.
3. **PR review against `main` is not meaningful until integration.** A pull request from `cherry` would show all 301 files as new/changed.
4. **The safe method is a new branch from `main` and selective file-level integration**, with the shared-file deltas split by feature.
5. **Attribution:** keep note of the `cherry` commit hashes/authors in the integration PR description or commit messages so teammate work is credited.

---

## 2. File inventory and ownership by feature

### 2.1 New files only in `cherry` (62)

**Backend — M2 (Personalised Transfers):**
- `backend/alembic/versions/d4e5f6a7b8c9_personalised_transfer_profiles.py`
- `backend/app/api/v1/profiles.py`
- `backend/app/schemas/personalisation.py`
- `backend/app/services/personalisation.py`
- `backend/tests/test_personalisation.py`

**Backend — M3 (Rescue Mode):**
- `backend/alembic/versions/e5f6a7b8c9d0_rescue_mode.py`
- `backend/app/api/v1/rescue.py`
- `backend/app/schemas/rescue.py`
- `backend/app/services/rescue.py`
- `backend/tests/test_rescue.py`

**Backend — M5 (Smart Boarding Navigator):**
- `backend/alembic/versions/f6a7b8c9d0e1_boarding.py`
- `backend/app/api/v1/boarding.py`
- `backend/app/schemas/boarding.py`
- `backend/app/services/boarding.py`
- `backend/tests/test_boarding.py`

**Backend — M6 (Fog Companion):**
- `backend/app/api/v1/companion.py`
- `backend/app/schemas/companion.py`
- `backend/app/services/companion/__init__.py`
- `backend/app/services/companion/i18n.py`
- `backend/app/services/companion/provider.py`
- `backend/app/services/companion/service.py`
- `backend/app/services/companion/tools.py`
- `backend/tests/test_companion.py`

**Frontend — M2:**
- `frontend/app/(app)/profiles/page.tsx`
- `frontend/components/personalisation/journey-profile-card.tsx`
- `frontend/components/personalisation/passenger-comparison.tsx`
- `frontend/components/personalisation/passenger-comparison.test.tsx`
- `frontend/lib/personalisation.ts`
- `frontend/lib/personalisation.test.ts`

**Frontend — M3:**
- `frontend/components/rescue/rescue-panel.tsx`
- `frontend/e2e/rescue.spec.ts`

**Frontend — M5:**
- `frontend/app/(app)/journeys/[id]/boarding/page.tsx`
- `frontend/components/boarding/boarding-scene.tsx`
- `frontend/components/boarding/coach-plan-2d.tsx`
- `frontend/e2e/boarding.spec.ts`
- `frontend/e2e/boarding.mobile.spec.ts`

**Frontend — M6:**
- `frontend/components/companion/companion-panel.tsx`
- `frontend/e2e/companion.spec.ts`

**Docs/evidence:**
- `docs/AWS_SETUP_GUIDE.md`, `docs/DEVELOPMENT_STATUS.md`, `docs/HANDOVER.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/MASTER_EXECUTION_PLAN.md`, `docs/VERIFICATION_REPORT.md`
- 16 PNG files under `docs/evidence/` (6.1 MB total): M2 (4), M3 (5), M5 (7)

**Packaging / Windows:**
- `Start-FogMode.cmd`, `WINDOWS.md`

### 2.2 Shared files that differ (49)

| Area | Files |
| --- | --- |
| Root | `.env.example`, `README.md` |
| Backend core/models | `backend/app/core/config.py`, `backend/app/core/constants.py`, `backend/app/models/__init__.py`, `backend/app/db/seed.py` |
| Backend API | `backend/app/api/serializers.py`, `backend/app/api/v1/router.py`, `backend/app/api/v1/connections.py`, `backend/app/api/v1/journeys.py`, `backend/app/api/v1/trains.py` |
| Backend schemas | `backend/app/schemas/connection.py`, `backend/app/schemas/journey.py`, `backend/app/schemas/station.py` |
| Backend services | `backend/app/services/risk_engine/engine.py`, `risk_engine/types.py`, `alternatives/engine.py`, `monitor.py`, `notifications/service.py`, `notifications/outbox.py`, `train_data/railradar.py`, `train_data/service.py` |
| Backend tests | `backend/tests/test_alternatives.py`, `test_api.py`, `test_aws_integration.py`, `test_monitoring_lifecycle.py`, `test_railradar.py` |
| Frontend pages | `frontend/app/(app)/journeys/[id]/page.tsx`, `frontend/app/(app)/planner/page.tsx`, `frontend/app/(app)/alternatives/page.tsx` |
| Frontend components/lib | `frontend/components/layout/app-shell.tsx`, `frontend/components/risk/connection-card.tsx`, `frontend/lib/train.ts`, `frontend/lib/train.test.ts` |
| Frontend API/types | `frontend/services/api.ts`, `frontend/types/api.ts` |
| Frontend tests/config | `frontend/playwright.config.ts`, `frontend/test/fixtures.ts`, `frontend/e2e/core.spec.ts`, `frontend/e2e/monitoring-workflow.spec.ts` |
| Infrastructure | `infrastructure/aws/lambda/handler.py`, `infrastructure/aws/template.yaml`, `infrastructure/local/docker-compose.yml` |
| Scripts | `scripts/check.sh` (mode only: 100755 → 100644), `scripts/start-local.sh` (mode only: 100755 → 100644) |
| Docs | `docs/API.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE.md`, `docs/RISK_ENGINE.md` |

---

## 3. Textual and functional conflict analysis

### 3.1 Textual conflicts (if someone tried to merge)

Technically, an unrelated-history merge would treat all 301 files as conflicting/add/add. In a **selective file-level integration on a branch from `main`**, conflicts arise only for the **49 differing shared files**. Of those:

- **Pure additive or low-conflict shared files** (safe to apply with review):
  `.env.example`, `config.py`, `constants.py`, `models/__init__.py`, `seed.py`, `router.py`, `schemas/connection.py`, `schemas/journey.py`, `schemas/station.py`, `serializers.py`, `services/notifications/outbox.py`, `infrastructure/aws/template.yaml`, `infrastructure/aws/lambda/handler.py`.
- **Behavior/feature-mixed shared files** (must be split by feature; cherry mixes M2/M3/M5 concerns):
  - `services/risk_engine/engine.py`, `services/risk_engine/types.py` (M2 explanation/tolerance + reason wording)
  - `services/train_data/service.py`, `services/train_data/railradar.py` (M2 profile resolution + freshness honesty + live demo-station handling)
  - `services/alternatives/engine.py` (M2 profile inputs + M3 ranking/data basis)
  - `services/monitor.py` (M2 personalisation context + M3 alternatives message)
  - `services/notifications/service.py` (M5 boarding suppression)
  - `api/v1/connections.py` (M2 compare + M2/M3 serializer use)
  - `api/v1/journeys.py` (M2 profile assignment endpoints)
  - `api/v1/trains.py` (M2 connection preview + formatting changes)
  - `frontend/app/(app)/journeys/[id]/page.tsx` (M2 card + M3 panel + M5 link + M6 panel)
  - `frontend/app/(app)/planner/page.tsx` (M2 transfer preview + shared `isConnectionImpossible`)
  - `frontend/services/api.ts`, `frontend/types/api.ts` (all four features mixed)
  - `frontend/components/risk/connection-card.tsx` (M2 personalised explanation)
  - `frontend/lib/train.ts` (M2 transfer-aware feasibility; shared by planner/tests)
  - `frontend/e2e/core.spec.ts` (M2 planner assertion; shared by M5/M6 flows)
  - `frontend/test/fixtures.ts` (all features)
  - `docs/API.md`, `ARCHITECTURE.md`, `DATABASE.md`, `RISK_ENGINE.md` (all features)
- **Non-functional regressions in shared files:**
  - `scripts/check.sh`, `scripts/start-local.sh` lost executable permission.
  - `frontend/e2e/monitoring-workflow.spec.ts` fixes a hardcoded absolute screenshot path to `testInfo.outputPath` (improvement; cherry baseline had the hardcoded path from main or earlier — on `main` the file currently has that hardcoded path too? The diff shows cherry changed it from an absolute path to `testInfo.outputPath`, so cherry improves it. Keep the cherry version during integration).
  - `infrastructure/local/docker-compose.yml` binds ports to `127.0.0.1` (good hardening; compatible).
  - `outbox.py` adds `recipient_id` to claimed batch items (additive, needed by lambda recipient filter; `main` lambda ignores unknown key).
- **Test files modified to match changed behavior:**
  - `test_api.py` (formatting + new M2 connection preview test)
  - `test_alternatives.py` (M3/M2 alternatives behavior)
  - `test_aws_integration.py` (SNS demo recipient test)
  - `test_monitoring_lifecycle.py` (monkeypatch mock transfer provider so RailRadar simulated lifecycle keeps walk times)
  - `test_railradar.py` (live provider must not use fictional walk times)
  - `frontend/lib/train.test.ts` (new `isConnectionImpossible` semantics)

### 3.2 Functional conflicts

| Area | Conflict? | Detail |
| --- | --- | --- |
| New routes | No path collision | New routes: `/transfer-profiles*`, `/connections/compare`, `/trains/connections`, `/journeys/{id}/transfer-profile`, `/journeys/{id}/rescue*`, `/journeys/{id}/boarding`, `/journeys/{id}/legs/{leg_id}/booking`, `/journeys/{id}/legs/{leg_id}/boarding/confirm`, `/companion/*`. Route order is safe (`/trains/connections` is declared before `/trains/{train_id}`). |
| Duplicate models/tables | None | New tables `transfer_profiles`, `journey_replans`; new columns on `journeys`, `journey_legs`, `alternative_recommendations`. No name overlaps with existing tables. |
| Duplicate endpoints | None | No existing endpoint shares a method+path with the new ones. |
| API response shape | Backward compatible (additive) | New fields only; existing clients should ignore them. `JourneySummaryOut` gains `transfer_profile`; `JourneyLegOut` gains booking fields; `ConnectionAnalysisOut` gains personalisation fields; `TrainOptionOut` gains optional `transfer`. |
| Behavior change — risk reasons | Compatible but text changed | Risk verdict math is unchanged. Reasons now say "walking + boarding allowance + safety buffer" and "Remaining margin"; existing tests only assert phrases like "boarding cutoff" (still present). Frontend renders reasons as text. |
| Behavior change — planner feasibility | Compatible | `isConnectionImpossible` now checks `gap <= 0 || gap < option.transfer?.required`. The planner uses `/trains/connections` (auth required) instead of `/trains/available`. Existing planner E2E should still pass (cherry updated `core.spec.ts`). |
| Behavior change — RailRadar demo stations | Potentially breaking for live mode | `RailRadarProvider.get_transfer_estimate` now returns `minutes=None, source="unverified_station"` for seeded demo stations, so live mode will report UNKNOWN for demo journeys without a profile walking override. This is honest (fictional walk times must not be presented as real), but it changes Train Mode behavior in live provider mode. Mock provider is unchanged; demo scenarios A–D stay intact. |
| Behavior change — freshness capture | Compatible, stricter | `TrainDataService._build_context` only takes `min(captured_at)` when both legs have captured timestamps, and nulls it when the onward estimated departure is unknown and not cancelled. Edge cases become more conservative (UNKNOWN) rather than assuming freshness. |
| Train Mode compatibility | Mostly compatible | Mock provider path preserves verdicts; risk formula unchanged; monitoring scheduler untouched; boarding confirmation sets `monitoring_state="completed"` for final leg (existing enum/constraint), which stops background polling as intended. Must run monitoring/notification regression tests. |
| Notifications | Compatible | Notification service only adds suppression when `boarding_confirmed_at` is set; `main` has no such column unless M5 is integrated, and `getattr(..., None)` keeps it safe. M3 adds its own notification. Replan notification has the IST bug (see audit). |

---

## 4. Database migration compatibility

### 4.1 Revision chain

`main` head: **`b4c5d6e7f8a9`** (`admin_audit_logs`).

`cherry` migrations (all shared migrations from `main` are byte-identical):

| Revision | Down revision | What it changes |
| --- | --- | --- |
| `d4e5f6a7b8c9` | `b4c5d6e7f8a9` | Creates `transfer_profiles`; adds `journeys.transfer_profile_id` (FK `SET NULL`) |
| `e5f6a7b8c9d0` | `d4e5f6a7b8c9` | Adds 7 nullable/defaulted columns to `alternative_recommendations`; creates `journey_replans` |
| `f6a7b8c9d0e1` | `e5f6a7b8c9d0` | Adds 5 nullable booking columns + 2 check constraints to `journey_legs` |

**Result: no revision conflict.** The chain extends `main`'s head linearly.

### 4.2 Migration risks and mismatches

1. **Reserved risk:** If `main` gains another migration whose `down_revision` is `b4c5d6e7f8a9` before integration, a second head appears. Currently there is no such migration.
2. **Naming mismatch in `f6a7b8c9d0e1`:** upgrade/downgrade use raw names `valid_booking_class` / `valid_booking_seat_range`, while the model metadata naming convention produces `ck_journey_legs_valid_booking_class` / `ck_journey_legs_valid_booking_seat_range`. Fix with `op.f(...)` before integration.
3. **PostgreSQL-specific index:** `uq_transfer_profiles_user_default` uses `postgresql_where=text("is_default")`. This is correct for PostgreSQL (staging/CI contract) and must not be expected to work on SQLite.
4. **Existing rows:** all new columns are nullable or have server defaults in the migration (`data_basis` default `timetable_only`, `additional_transfers` default `0`, then default dropped). Existing rows upgrade cleanly; no destructive data change.
5. **Downgrade path:** all three migrations implement `downgrade()`. Must be tested on scratch PostgreSQL before production use. (Note: downgrade drops the `journey_replans` table and columns; application code must be rolled back together.)
6. **Alembic env/dependencies:** unchanged. `alembic upgrade head` from `b4c5d6e7f8a9` should apply `d4e5f6a7b8c9 → e5f6a7b8c9d0 → f6a7b8c9d0e1`.

---

## 5. Environment and configuration compatibility

| Item | `main` | `cherry` | Compatibility / action |
| --- | --- | --- | --- |
| `COMPANION_PROVIDER` | absent (unknown key ignored by pydantic settings) | `auto` default (`auto|bedrock|deterministic`) | Add to config/env template. Set `deterministic` for hackathon/staging unless Bedrock approved. |
| `BEDROCK_REGION` | absent | `us-east-1` | India deployment should use an approved region, not silently US-East-1. |
| `BEDROCK_MODEL_ID` | absent | `amazon.nova-lite-v1:0` | Document model access requirement if enabling Bedrock. |
| Companion limits/timeouts | absent | 1200 chars, 6 turns, 3s/20s | Additive; safe defaults. |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` / `AWS_REGION` | absent from `.env.example` | listed empty | Do not use static keys in AWS; prefer instance role/profile. Keep empty and clearly commented. |
| `SNS_DEMO_RECIPIENT_ID` (Lambda) | absent | New SAM parameter `SnsDemoRecipientId` (default `''`) mapped to lambda env | Default `''` keeps current behavior. Main staging template/runbook/samconfig must pass/document the parameter only if the isolated demo topic is used. |
| Staging env examples (`infrastructure/aws/staging/*.example`) | no companion keys | unchanged (no companion keys) | Update staging env docs when M6 is integrated; default `auto` is a footgun on AWS. |
| `deployment_validation.py` | validates staging env | unchanged | Verify it still passes after new settings are added; no validator entries needed for optional companion keys. |
| CORS / auth cookies / HMAC / outbox | unchanged | unchanged | Compatible. |
| Local compose ports | all interfaces | `127.0.0.1` bindings | Compatible hardening; keep cherry version. |

---

## 6. Dependency version compatibility

- `backend/pyproject.toml`: **byte-identical** in both branches.
  - `boto3>=1.35,<2.0` is already a `main` dependency, so M6 Bedrock code does not add a new package.
- `frontend/package.json`: **byte-identical** in both branches.
  - `three`, `@react-three/fiber`, `@react-three/drei` are already present for Flight Mode and reused by M5/M6 UI.
- Lockfiles are unchanged.
- **No dependency conflict found.**

---

## 7. Authentication and RBAC compatibility

- `backend/app/api/deps.py`, `core/security.py`, `core/csrf.py`, `core/rate_limit.py`, `api/v1/auth.py`, `admin.py` are **identical** between branches (not in the differing list).
- All new mutating endpoints require `CurrentUser` and enforce ownership.
- `main` uses roles `passenger` and `admin` (admin-only router dependencies). New features do not add roles or bypass admin checks.
- `main` has demo fallback auth in development (`AUTH_ALLOW_DEMO_FALLBACK`) and staging disables it; unchanged in cherry.

| Endpoint | Auth | Ownership / notes |
| --- | --- | --- |
| `GET/POST/PUT/DELETE /api/v1/transfer-profiles*` | `CurrentUser` | `_owned_profile` checks `user_id`; 404 on foreign profile |
| `PUT/GET /api/v1/journeys/{id}/transfer-profile` | `CurrentUser` | `_owned_journey`; profile must belong to user |
| `POST /api/v1/connections/compare` | **Public** | Pure compute; no persistence, no user data; global rate limit applies |
| `GET /api/v1/trains/connections` | `CurrentUser` | Uses logged-in user's safety buffer preference |
| `GET /api/v1/journeys/{id}/rescue*` | `CurrentUser` | `_owned_journey`; 404 on foreign journey |
| `POST /api/v1/journeys/{id}/rescue/replan` | `CurrentUser` | Owned journey; analysis/alternative must belong to journey; confirmation required |
| `GET /api/v1/journeys/{id}/boarding` | `CurrentUser` | `_owned_journey` |
| `PUT /api/v1/journeys/{id}/legs/{leg_id}/booking` | `CurrentUser` | Owned journey; leg must belong to journey |
| `POST /api/v1/journeys/{id}/legs/{leg_id}/boarding/confirm` | `CurrentUser` | Owned journey; booking + `confirm=true` required |
| `POST /api/v1/companion/messages` | `CurrentUser` | `journey_id` ownership checked; all tools scoped to user/journey |
| `GET /api/v1/companion/meta` | **Public** | Static provider/language/limit metadata; no user data |

No RBAC inconsistencies found beyond the two public read/compute endpoints noted above.

---

## 8. AWS integration compatibility

| Item | Status | Notes |
| --- | --- | --- |
| `infrastructure/aws/lambda/handler.py` | Compatible, additive | Optional `SNS_DEMO_RECIPIENT_ID` filters outbox items by `recipient_id`, builds short plain-text SMS/email body, does not include user/journey identifiers. Empty parameter preserves old behavior. |
| `outbox.py` | Compatible, additive | Claimed batch items add `recipient_id`. Main's lambda ignores extra keys. |
| `infrastructure/aws/template.yaml` | Compatible, additive | New parameter `SnsDemoRecipientId` (default empty, UUID or empty pattern). |
| `infrastructure/aws/staging/*` | No change in cherry | Main's staging compose/Caddy/SAM config still valid. If the demo recipient feature is used, update staging runbook/env examples. |
| Staging `TRAIN_DATA_PROVIDER=mock` | Compatible | Mock provider still supplies demo transfer estimates; scenarios A–D unchanged. |
| Bedrock | **Not wired into AWS infrastructure** | No IAM `bedrock:InvokeModel` permission in `ec2-instance-role-policy.json`; no Bedrock env vars in staging examples; no cost alarm for model usage. Must be addressed before any Bedrock enablement. |
| EventBridge schedule | Unchanged | Still `DISABLED` per main Phase 11 configuration. |
| No secrets added | Verified | `.env.example` has only empty placeholders. No hardcoded credentials in new code. |

---

## 9. Train Mode / core behavior compatibility

1. **Risk formula unchanged.** Cherry adds explanation fields and delay tolerances but keeps:
   `usable = available - boarding_cutoff`; `required = platform_transfer + safety_buffer`; `buffer = usable - required`.
   Profile walking simply replaces `platform_transfer_minutes`; boarding and safety are each counted once.
2. **Verdicts unchanged for the mock demo scenarios.** Default profile is optional; when no profile exists, provider walking + system boarding + user safety are used exactly as before. Demo profiles seeded by cherry are not default.
3. **Freshness becomes stricter** (`captured_at` requires both legs; unknown onward departure nulls it). This can turn some edge cases from SAFE/CAUTION to UNKNOWN. Intentional honesty change; regression tests must confirm scenarios A–D and monitoring lifecycle.
4. **Live RailRadar mode change:** demo stations no longer reuse fictional walk times; live demo journeys without a profile walking value return UNKNOWN. This is a behavioral change to watch if live provider is ever enabled; mock mode (current staging contract) is unaffected.
5. **Boarding confirmation** sets final-leg journey `monitoring_state="completed"` and suppresses alerts for boarded legs. Must verify scheduler and notification tests.
6. **RailRadar quota / outbox / HMAC / admin audit** code is untouched except additive outbox `recipient_id`.

---

## 10. Frontend compatibility

- `frontend/services/api.ts`, `types/api.ts`, `test/fixtures.ts` are **mixed-feature files**; apply only the hunks needed for the stage being integrated.
- `frontend/app/(app)/journeys/[id]/page.tsx` imports M2, M3, M5, M6 components; split imports/JSX per stage or accept a temporary compile dependency if all four are integrated in one branch.
- App shell adds one nav item (`/profiles`). No route collisions.
- Planner behavior depends on `/trains/connections` and `TrainOption.transfer`; backend and frontend hunks must land together.
- `next.config.ts`, `layout.tsx`, auth pages, middleware/proxy are unchanged.
- `playwright.config.ts` change makes Python path cross-platform; compatible.
- `monitoring-workflow.spec.ts` removes a hardcoded user-specific screenshot directory (improvement); keep it.
- New boarding E2E tests write screenshots to `docs/evidence/`; change to `testInfo.outputPath()` or an opt-in env var before integration.
- `tsc --noEmit` passes after `next typegen`; a clean checkout still needs type generation (same as `main`).

---

## 11. Test suite compatibility

| Suite | `main` state | `cherry` changes | Integration action |
| --- | --- | --- | --- |
| Backend pytest | 144 passed at Phase 12 (reported earlier); requires PostgreSQL | +33 new test functions in 4 new files; 5 shared test files modified | Run full suite on PostgreSQL after each stage |
| Ruff | Passing | Passing (verified in this audit) | Keep passing |
| Frontend Vitest | 34 passed at Phase 12; cherry total **40 passed** (verified) | +5 personalisation tests + `train.test.ts` additions | Run at each frontend stage |
| TypeScript | `next typegen` + `tsc` passes (verified on cherry) | Pass | Run at each frontend stage |
| Playwright E2E | 11 passed at Phase 12 | +6 new tests (rescue 2, boarding 2 incl. mobile, companion 2); core/monitoring updated | Run on desktop + mobile after each stage that touches UI |
| Alembic | head `b4c5d6e7f8a9` | +3 linear revisions | Run `upgrade head` and `downgrade` on scratch PostgreSQL |

Test-order isolation note: M2/M3/M6 test files use autouse cleanup fixtures and future `service_date` offsets (`DAY=45`, `DAY=70`) to avoid leaking state. This is thoughtful, but full-suite order should still be verified on PostgreSQL because cherry's baseline test count (149) differs from `main`'s reported Phase 12 count (144), likely due to parameterization or prior test edits.

---

## 12. Feature dependency map

```
                         ┌────────────────────────────────────────┐
                         │ Shared core changes (all features):    │
                         │ risk engine, serializers, router,      │
                         │ config, constants, types/api.ts        │
                         └────────────────────────────────────────┘
                                          ▲
                                          │
        ┌─────────────────────────────────┴──────────────────────────────┐
        │ M2 — Personalised Transfers                                    │
        │ Base: TransferProfile, migration d4e5, profiles API/service,   │
        │ journey profile assignment, compare endpoint, trains preview,  │
        │ planner margin preview, /profiles page, journey profile card   │
        └───────────────┬─────────────────────────────────┬──────────────┘
                        │                                 │
                        ▼                                 ▼
        ┌──────────────────────────────────┐   ┌──────────────────────────────────┐
        │ M3 — Rescue Mode                 │   │ M5 — Smart Boarding Navigator    │
        │ Needs M2 requirements + profiles;│   │ Independent backend; migration   │
        │ JourneyReplan, migration e5f6,   │   │ f6a7, boarding API/service,      │
        │ alternatives ranking/basis,      │   │ 3D/2D page, booking columns,     │
        │ monitor refresh, rescue API/UI   │   │ alert suppression, journey link  │
        └───────────────┬──────────────────┘   └────────────────┬─────────────────┘
                        │                                       │
                        │   (M3 replan invalidates M5 bookings;  │
                        │    M5 notification suppression reads   │
                        │    boarding_confirmed_at -- optional)  │
                        └───────────────┬───────────────────────┘
                                        ▼
        ┌────────────────────────────────────────────────────────────────┐
        │ M6 — Fog Companion                                             │
        │ Needs M2 (risk fields), M3 (build_rescue_state/alternatives),  │
        │ M5 (boarding_overview/booking actions), plus optional Bedrock  │
        └────────────────────────────────────────────────────────────────┘
```

### Dependency table

| Feature | Depends on | Required shared files | Optional interaction |
| --- | --- | --- | --- |
| M2 Personalised Transfers | None (base feature) | models, seed, risk engine types/engine, data service, serializers, connections, trains, journeys, router, config, constants, frontend api/types/connection-card/planner/train.ts | M3/M5/M6 build on its fields |
| M3 Rescue Mode | M2 | alternatives engine, monitor, serializers, notifications, models, migration e5f6, router, frontend journey page/api/types | Reads/writes M5 booking fields via `getattr`; full booking invalidation needs M5 |
| M5 Smart Boarding Navigator | None for backend; UI links from journey detail | models, serializers (leg booking fields), notifications service, migration f6a7, router, frontend types/api/journey page/app-shell | M3 replan clears booking fields; M6 uses boarding tools/actions |
| M6 Fog Companion | M2 + M3 + M5 | config, router, frontend api/types/journey page | Bedrock optional; deterministic fallback works offline |

---

## 13. Compatibility verdict

| Dimension | Verdict |
| --- | --- |
| Git history | **Incompatible for merge** — must use file-level integration on a new branch from `main` |
| File conflicts | **Manageable** — 49 differing shared files; split mixed-feature files by stage |
| Database migrations | **Compatible** — linear chain from `b4c5d6e7f8a9`; fix `f6a7` constraint names |
| Models / endpoints | **No duplicates or collisions** |
| Schema/API changes | **Additive and backward compatible** |
| Dependencies | **No changes; no conflicts** |
| Auth/RBAC | **Compatible**; two new public read/compute endpoints need a product decision |
| Train Mode | **Compatible under mock provider**; stricter freshness and live demo-station transfer behavior changes to test |
| AWS integration | **Compatible additive change**; Bedrock not provisioned/allowed yet |
| Frontend | **Compatible**; mixed files need staged hunks; fix evidence screenshot paths |

**Overall:** `cherry` is technically compatible with `main` at the file/schema level, but Git history is unrelated. The safe path is selective file integration with the fixes listed in `docs/PHASE_13_SAFE_INTEGRATION_PLAN.md`.
