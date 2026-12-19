# Fog Mode — Independent Production-Readiness Review and Remediation

Date: 2026-12-16
Scope: full repository (frontend, backend, database/migrations, seed data, train data provider, risk engine, alternatives engine, notifications, Docker, scripts, tests, docs).
Status: all 12 issues from the original review are fixed. Verification was re-run after the fixes.

## Executive summary

Fog Mode is a coherent, well-documented hackathon application with a deterministic risk engine, honest handling of missing transfer time and stale data, provider-sourced alternatives, and deduplicated notifications.

The original review found two High issues, two Medium issues, and eight Low issues. All are fixed in this pass:

1. The dashboard no longer reports a past departure as "next departure".
2. The frontend container now proxies API calls with a runtime route handler that reads `BACKEND_INTERNAL_URL` on each request.
3. `PUT /settings` rejects explicit `null` values with `422`.
4. Risk and stale-notification keys now allow a new event after a state re-entry, while unchanged repeats stay deduplicated.
5. Risk score scaling uses the configured high-risk threshold.
6. The mock baseline running status uses the configured stale window.
7. The alternative rank index is unique and backed by an Alembic migration.
8. Date validation and dashboard filtering use the shared `Asia/Kolkata` date helper. Frontend default dates also use IST.
9. `POST /simulation/refresh` requires the current user and scopes the refresh to that user.
10. Simulation rejects future or naive `captured_at` values and invalid `stop_delays`.
11. The mobile drawer and journey action menu have improved keyboard and ARIA behavior.
12. `JourneyDetailOut.connections` is typed as `list[ConnectionAnalysisOut]`.

Hackathon readiness: **ready for a local live demo and for the documented local Docker Compose setup**, with the limitations listed at the end.

---

## Verification results (after remediation)

| Check | Command / method | Result |
| --- | --- | --- |
| Backend tests | `backend/.venv/bin/python -m pytest -q -p no:logging` | **66 passed**, 1 Starlette/httpx deprecation warning |
| Backend lint | `backend/.venv/bin/python -m ruff check app tests` | **All checks passed** |
| Frontend unit tests | `cd frontend && npm test` | **25 passed** in 6 files |
| Frontend lint | `cd frontend && npm run lint` | Exit 0, no findings |
| Frontend type check | `cd frontend && npx tsc --noEmit` | Exit 0 |
| Frontend production build | `cd frontend && npm run build` | **Success**, 13 app routes plus `/_not-found`; includes dynamic `/api/[...path]` |
| Clean DB init | Temporary DB: `alembic upgrade head`, `alembic check`, `python -m app.db.seed` | **Passed**; `alembic check`: "No new upgrade operations detected"; seed created 10 stations, 10 trains, 5 journeys |
| Clean DB demo verdicts | TestClient against freshly seeded temporary DB | A `safe`, B `caution`, C `high_risk`, D `missed` — all match expected |
| Docker Compose config | `docker compose -f infrastructure/local/docker-compose.yml --profile app config` | Valid |
| Backend Docker build | `docker build -t fog-mode-local-api:latest backend` | **Succeeded** |
| Frontend Docker build | `docker build -t fog-mode-local-web:latest frontend` | **Succeeded** |
| Container runtime verification | `api` + `web` containers via Compose profile `app` on host ports `18000`/`13000` with a temporary DB | API direct `/api/v1/health` **200**; web proxy `/api/v1/health` **200**; web proxy `/api/v1/simulation/demo` returned A `safe`, B `caution`, C `high_risk`, D `missed`; `/dashboard` page **200**; web container `BACKEND_INTERNAL_URL=http://api:8000` |
| Playwright E2E | Chromium + mobile projects against temporary seeded DB, API port `18001`, web port `13001` | **5 passed** (4 desktop + 1 mobile) |
| Visual review | Not performed | Not visually inspected in this pass; see Limitations. |

All temporary databases and verification containers were removed after the checks. The verification images `fog-mode-local-api:latest` and `fog-mode-local-web:latest` remain locally and can be removed with `docker rmi`.

---

## Issue remediation

### 1. Dashboard can show a past departure as "next departure"
- **Severity:** High
- **Root cause:** The loop skipped past legs only when the date differed from today. A departed leg earlier the same day stayed selected.
- **Fix:** `backend/app/api/v1/dashboard.py` now uses `pick_next_departure()`, which skips every leg with `scheduled_departure <= now` using timezone-aware comparison. Dashboard journey filtering also uses `today_in_timezone(now=now)`.
- **Regression tests:** `backend/tests/test_dashboard.py` covers a past same-day leg, all-past journeys, midnight crossing, and the IST date boundary. `backend/tests/test_api.py` checks that dashboard `next_departure` is in the future.
- **Verification:** Backend test suite passed. Clean DB and container dashboard/API checks passed.

### 2. Frontend container rewrite target was fixed at build time
- **Severity:** High
- **Root cause:** `next.config.ts` resolved `BACKEND_INTERNAL_URL` during `npm run build`, so runtime environment changes did not affect the compiled rewrite.
- **Fix:** Removed the build-time rewrites. Added `frontend/app/api/[...path]/route.ts`, a runtime proxy route handler that reads `BACKEND_INTERNAL_URL` per request, forwards methods, headers, body, status, and returns `502 backend_unreachable` on failure. `frontend/Dockerfile` sets a default `BACKEND_INTERNAL_URL` in the runner stage. Compose now includes `api` and `web` services under profile `app`. Docs and `.env.example` were updated.
- **Regression test:** No isolated unit test for the Next.js route handler; verified with real containers and through Playwright E2E.
- **Verification:** Both images built. Real `web` container proxied `/api/v1/health` and `/api/v1/simulation/demo` to the `api` container using runtime `http://api:8000`. All 5 Playwright tests passed through the proxy.

### 3. `PUT /settings` with `full_name: null` returned 503 instead of 422
- **Severity:** Medium
- **Root cause:** `full_name` accepted `None`; the endpoint wrote `None` to a NOT NULL column, causing an `IntegrityError` mapped to `503 database_unavailable`.
- **Fix:** `UserSettingsUpdate` in `backend/app/schemas/dashboard.py` now has a model validator that rejects explicit `null` for non-nullable fields and returns `422`.
- **Regression test:** `backend/tests/test_api.py` sends `{"full_name": null}` and expects `422`.
- **Verification:** Backend test suite passed.

### 4. Repeat risk and stale-state transitions were suppressed permanently
- **Severity:** Medium
- **Root cause:** Dedupe keys contained the state but not the analysis identity. Re-entering a previous state reused the old key.
- **Fix:** `backend/app/services/notifications/service.py` uses `stale_dedupe_key()` based on `analysis.inputs["data_captured_at"]`, and appends `analysis.id` to risk alert keys. Unchanged repeated refreshes remain deduplicated; re-entered states create new alerts.
- **Regression tests:** `backend/tests/test_notifications.py` checks the updated key formulas. `backend/tests/test_api.py` checks risk re-entry and stale re-entry behavior.
- **Verification:** Backend test suite passed.

### 5. High-risk score formula ignored the configured high-risk threshold
- **Severity:** Low
- **Root cause:** `_risk_score` hard-coded `5.0` as the boundary anchor.
- **Fix:** `backend/app/services/risk_engine/engine.py` passes `thresholds.high_risk_buffer_minutes` into `_risk_score` and scales from it.
- **Regression test:** `backend/tests/test_risk_engine.py` checks score behavior with a custom high-risk threshold.
- **Verification:** Backend test suite passed.

### 6. Simulated baseline stale window ignored configuration
- **Severity:** Low
- **Root cause:** `MockTrainDataProvider.get_running_status()` returned `stale_after_seconds=900` for the synthetic baseline instead of the configured value.
- **Fix:** `backend/app/services/train_data/mock.py` uses `settings.risk_stale_data_seconds`.
- **Regression test:** `backend/tests/test_train_data_provider.py` changes `risk_stale_data_seconds` and checks the returned baseline `stale_after_seconds`.
- **Verification:** Backend test suite passed.

### 7. Alternative rank index was documented as unique but was not unique
- **Severity:** Low
- **Root cause:** `ix_alternatives_analysis_rank` was a normal index while `docs/DATABASE.md` described it as unique.
- **Fix:** `backend/app/models/__init__.py` marks the index `unique=True`. New migration `backend/alembic/versions/8f3c2a1b7d9e_unique_alternative_rank.py` drops the old index and creates the unique index.
- **Regression test / verification:** `alembic upgrade head` and `alembic check` on a clean temporary DB passed with no drift. Existing alternatives tests passed.

### 8. Date validation used server-local date instead of the domain timezone
- **Severity:** Low
- **Root cause:** Travel-date checks, dashboard filtering, train service dates, and frontend default dates used process/browser local dates instead of IST.
- **Fix:** Added `today_in_timezone()` in `backend/app/services/train_data/service.py`. Journey validation, dashboard filtering, and train service-date selection use it. `frontend/lib/format.ts` computes `localISODate` and `addDaysISO` in `Asia/Kolkata`.
- **Regression tests:** `backend/tests/test_dashboard.py` covers the IST date boundary. `frontend/lib/format.test.ts` covers IST date-boundary behavior.
- **Verification:** Backend (66) and frontend (25) test suites passed.

### 9. Simulation refresh endpoint skipped the demo-user dependency
- **Severity:** Low
- **Root cause:** `POST /simulation/refresh` refreshed all active journeys without a user filter.
- **Fix:** `refresh_all_active_journeys()` now accepts an optional `user_id` filter. `POST /simulation/refresh` requires `CurrentUser` and passes the user ID.
- **Regression test / verification:** Existing API simulation tests exercise the authenticated refresh endpoint; backend test suite passed.

### 10. Simulation accepted future timestamps and arbitrary `stop_delays`
- **Severity:** Low
- **Root cause:** `captured_at` had no future/naive-time check, and `stop_delays` accepted arbitrary keys and values.
- **Fix:** `backend/app/schemas/simulation.py` validates `stop_delays` (at most 50 stations, station codes 1–10 characters, values 0–2880 minutes) and rejects future or naive `captured_at`.
- **Regression test:** `backend/tests/test_api.py` checks `422` for a future `captured_at` and a negative `stop_delays` value.
- **Verification:** Backend test suite passed.

### 11. Mobile drawer and action menu lacked keyboard/accessibility polish
- **Severity:** Low
- **Root cause:** The drawer lacked dialog semantics and Escape handling. The journey menu lacked Escape, outside-click close, and menu ARIA attributes.
- **Fix:** `frontend/components/layout/app-shell.tsx` adds `role="dialog"`, `aria-modal="true"`, Escape-to-close, and initial focus on the close button. `frontend/app/(app)/journeys/[id]/page.tsx` adds Escape and outside-click close plus `aria-haspopup`, `aria-controls`, `role="menu"`, and `role="menuitem"`.
- **Regression test / verification:** Covered by code inspection and the mobile Playwright project (which passed). No dedicated automated keyboard/focus test was added. Full focus trapping and focus restoration are not implemented.

### 12. Frontend connection schema was untyped in one response model
- **Severity:** Low
- **Root cause:** `JourneyDetailOut.connections` was declared as an untyped `list`.
- **Fix:** `backend/app/schemas/journey.py` now uses `list[ConnectionAnalysisOut]`.
- **Regression test / verification:** Backend test suite passed, including journey detail API responses validated through the response model.

---

## Remaining limitations

- **No production authentication or multi-tenancy**: single demo passenger resolved in `backend/app/api/deps.py`. This is documented and deliberate.
- **Simulated provider only**: all stations, trains, timetables, and delays are fictional (`MockTrainDataProvider`). No live railway feed exists.
- **Visual review not performed**: Playwright verified functional flows on desktop and mobile viewports, but no manual screenshot or visual/responsive/a11y review was done. The drawer and menu accessibility changes were not separately tested with keyboard/screen-reader tooling, and full focus trapping/restoration is still absent.
- **Seeded demo data expires**: status snapshots become stale after the freshness window and then produce `UNKNOWN` until scenarios are re-run or the seed is repeated. This is intentional and documented.
- **E2E servers used alternate ports**: port 8000 was occupied by an unrelated container and port 3000 had an existing dev server. Playwright ran against prebuilt production servers on ports `18001` and `13001` with a temporary seeded database. The existing dev server was left running and untouched.
- **Rate limiting is in-process**: it is suitable for local use only and does not share state across workers or behind a proxy.
- **Alternatives model timetable feasibility only**: no seat inventory, fares, or booking integration, and the UI states this.
- **Verification Docker images** (`fog-mode-local-api:latest`, `fog-mode-local-web:latest`) remain locally. Remove them if not needed.

---

## Final hackathon readiness assessment

**Pass for local demo and local Docker Compose.**

- **Local demo on a developer machine**: ready. Backend tests (66), frontend tests (25), E2E (5), Ruff, ESLint, TypeScript, production build, clean migration/seed, and scenarios A–D pass.
- **Docker Compose path**: ready for local use. Both images build, and the web container reaches the API through the runtime proxy using `BACKEND_INTERNAL_URL`.
- **Not a production deployment**: authentication, live data, persistent worker scheduling, and external notification delivery are intentionally absent. The application should only be presented as a local, simulated hackathon demonstration.

---

## Final production-readiness audit (2026-12-16)

Scope: visual QA, accessibility, security, performance, full regression, and documentation.
No commit or deployment was performed.

### Findings and fixes

#### Visual QA
1. **Landing-page hero card overlap (High, fixed).**
   - Finding: the floating "Risk engine" card overlapped and covered the "Alternative found" panel on desktop and tablet.
   - Fix: moved the risk-engine card into normal flow below the hero panel. It no longer overlaps content or clips at the left edge.
2. **Journey detail mobile overflow (High, fixed).**
   - Finding: at 390px and narrower, the journey-detail page overflowed horizontally by 30–87px. Risk values on the right were cut off. The cause was a grid/timeline whose `1fr` tracks could not shrink below their content.
   - Fix: `grid-cols-1` on the page grid, `minmax(0,1fr)` and `min-w-0` on timeline columns, and wrap-safe rows in `LegTimeline`.
3. **Settings mobile overflow and duplicate id (Medium, fixed).**
   - Finding: the settings grid could expand past the viewport; the demo-user badge wrapped onto two lines; the read-only email input and the email-alert switch both used `id="email"`.
   - Fix: added a shrink-safe single-column grid, truncation for the user id, a non-wrapping badge, and unique switch ids (`email-notifications`, `sms-notifications`, `push-notifications`).
4. **Mobile landing header wrapping (Medium, fixed).**
   - Finding: "Open dashboard" wrapped to two lines on a 390px viewport.
   - Fix: shorter mobile label ("Dashboard"), `whitespace-nowrap`, and hiding the logo subtitle below `sm`.
5. **Top bar journey context (Low, fixed).**
   - Finding: the desktop top bar always showed the first active journey, even while viewing another journey (for example, Scenario C showed Scenario A).
   - Fix: `AppShell` now reads the journey id from the route and matches it to the loaded journey before falling back.

#### Accessibility
1. **Mobile drawer focus behavior (High for keyboard users, fixed).**
   - Added a focus trap (Tab and Shift+Tab), initial focus on the close button, Escape close, focus restoration to the menu button, and body scroll lock while open.
   - Added `aria-controls="mobile-navigation"` on the trigger and matching id on the dialog.
2. **Journey action menu (Medium, fixed).**
   - Opening the menu now focuses the first enabled menu item.
   - Arrow Down and Arrow Up move between enabled items.
   - Escape closes the menu and restores focus to the trigger. Selecting an item restores focus to the trigger.
3. **Toggle button state (Low, fixed).**
   - Added `aria-pressed` to planner mode buttons, journey filters, notification filters, and risk-board journey selection buttons.
4. **Duplicate id and labels (Low, fixed).**
   - Removed the duplicate `email` id in settings.
   - A scripted scan of all major pages found no nameless buttons/links, no unlabeled form controls, and no duplicate ids.

#### Security
- **Authentication:** intentionally absent; the app resolves one demo passenger in `backend/app/api/deps.py`. This remains documented and is not production authentication.
- **Authorization and user isolation:** journey, risk, alternatives, refresh, delete, and simulation routes check ownership. Notifications are scoped by `user_id`. Added a regression test that creates a second user and verifies the demo user gets `404` for every other-user journey route, cannot see the other journey or notifications, cannot mutate the other user's settings, and cannot refresh the other user's journey via global refresh.
- **Validation and error handling:** existing validation tests pass, including null settings rejection, simulation timestamp/stop-delay validation, and production simulation disablement. Error envelopes do not expose stack traces or database details.
- **Secrets and environment:** `.env` and `.env.local` are gitignored; only `.env.example` is tracked. No real secrets were found in tracked files. `.env` contains only local demo configuration.
- **CORS:** allowlist is `http://localhost:3000,http://127.0.0.1:3000`, credentials are disabled. Added a regression test that an allowed origin gets the CORS header and an unlisted origin does not.
- **Proxy:** `/api/[...path]` encodes path segments, forwards only selected headers (`accept`, `content-type`, `x-request-id`), forwards limited response headers, uses a fixed backend base URL, and returns a generic `502` on failure.
- **Not verified:** third-party dependency CVE scan, real multi-user authentication, TLS termination, and production secret-manager integration.

#### Performance
- **Database queries (fixed):**
  - Measured with a SQLAlchemy `before_cursor_execute` counter on the seeded 5-journey database.
  - Dashboard summary: **103 → 42 queries** (~59% fewer).
  - Journeys list: **98 → 37 queries** (~62% fewer).
  - Fix: added `latest_analyses_by_journey()` for one batched analysis load, shared one `TrainDataService` per request, and cached train lookups in the mock provider to avoid duplicate train queries.
  - `GET /simulation/demo` remains at 63 queries; it is a low-traffic demo endpoint and was left unchanged.
- **Frontend requests:** measured per route with Playwright. Landing 0 API calls; dashboard 1; planner 4; journeys 2; journey detail 2; journey risk 3; risk board 3; alternatives 4; notifications 2; settings 2; demo 3. Each app page also loads the shared dashboard summary for the shell badge/provider/active journey. No duplicate calls for the dashboard page itself were observed.
- **Bundle and image sizes:**
  - Largest client chunk: 224 KB (uncompressed on disk); `.next` build directory: 239 MB.
  - Next.js standalone output: 39 MB plus 1.3 MB static assets.
  - Frontend Docker image reduced from **1.21 GB → 300 MB** by switching to Next.js standalone output and running as non-root user `node` (uid 1000).
  - Backend Docker image: 328 MB.
- **Startup and health:** API `/api/v1/health` checks the database; container health returned `200` for both direct API and web proxy. No formal cold-start benchmark was recorded. The standalone web container reported ready immediately in local checks.

### Final regression verification

| Check | Command / method | Result |
| --- | --- | --- |
| Backend tests | `backend/.venv/bin/python -m pytest -q -p no:logging` | **66 passed**, 0 failed, 1 Starlette/httpx deprecation warning |
| Backend lint | `backend/.venv/bin/python -m ruff check app tests` | **All checks passed** |
| Frontend unit tests | `cd frontend && npm test` | **25 passed**, 0 failed |
| Frontend lint | `cd frontend && npm run lint` | Exit 0, no errors or warnings |
| Frontend type check | `cd frontend && npx tsc --noEmit` | Exit 0 |
| Frontend production build | `cd frontend && npm run build` | **Success**, 13 app routes plus `/_not-found`; standalone output generated |
| Clean DB migration | Temporary DB: `alembic upgrade head` + `alembic check` | **Passed**; "No new upgrade operations detected" |
| Clean DB seed and scenarios | Seed + `GET /api/v1/simulation/demo` | 10 stations, 10 trains, 5 journeys; A `safe`, B `caution`, C `high_risk`, D `missed` |
| Docker builds | `docker build` for backend and frontend | Both **succeeded**; API 328 MB, web 300 MB |
| Docker runtime | Compose profile `app`, alternate host ports, temporary DB | API direct `/api/v1/health` **200**; web proxy `/api/v1/health` **200**; `/dashboard` **200**; scenarios A–D matched expected; web container runs as `node:1000` |
| Playwright E2E | Chromium + mobile projects, temporary seeded DB, ports `18001`/`13001` | **5 passed**, 0 failed |
| Responsive overflow scan | 11 major pages at 360, 390, 640, 768, 1024, 1440 px | **Clean** after fixes |
| Accessibility keyboard checks | Skip link focus, drawer Tab trap/Escape/focus restore, menu focus/Arrow/Escape | **Passed** |
| Loading/empty/error/success states | Browser route interception and settings save | Loading skeleton, journeys error + retry, empty journey search, empty notifications, and success toast all verified |
| Visual inspection | Desktop + mobile screenshots of all major pages; integrated preview for landing | Issues found and fixed above; tablet screenshots were not individually reviewed |

Temporary databases and verification containers were removed. Verification images `fog-mode-local-api:latest` and `fog-mode-local-web:latest` remain locally.

### Remaining unverified or out of scope

- Manual screen-reader testing and a full automated axe/WCAG contrast audit were not run. Automated checks covered accessible names, labels, duplicate ids, semantic roles, focus behavior, and visible focus styling.
- Tablet pages passed horizontal-overflow and console-error checks, but tablet screenshots were not visually inspected one by one.
- Real authentication, authorization roles, multi-user accounts, production secret management, TLS, and external monitoring are not part of this demo build.
- Third-party dependency vulnerability scanning was not run.
- The simulation demo endpoint still has N+1 analysis queries (63 queries for four scenarios); it is low traffic and was not changed.
- No production load or cold-start benchmark was performed.

---

## Live RailRadar & Journey Monitoring Validation (2026-12-17)

### Summary of new capabilities verified

- **RailRadar live provider** (`backend/app/services/train_data/railradar.py`, `railradar_client.py`, `quota.py`):
  - Controlled live API verification against `https://api.railradar.in` for train `12951` on `2026-12-17` returned `200 OK` for both `GET /v1/trains/12951` (220 stops, `MMCT -> NDLS`) and `GET /v1/trains/12951/live?date=2026-12-17`.
  - Confirmed `fetched_at` and `source_updated_at` (`data.lastUpdatedAt`) remain distinct; stale or missing-platform telemetry produced `unknown` (`score=50`, `confidence=low 0.34`) in `evaluate_connection()`.
  - Restored `TRAIN_DATA_PROVIDER=mock` in `.env` after live verification.
- **Journey monitoring lifecycle & quota-aware scheduler** (`backend/app/services/monitoring_scheduler.py`, `backend/app/api/v1/monitoring.py`):
  - Verified `NOT_MONITORED`, `ACTIVE`, `PAUSED`, `DISRUPTED`, and `COMPLETED` transitions, priority ordering by upcoming interchange, polling-interval skipping, in-flight deduplication, and immediate stop on quota exhaustion.
  - Verified `GET /api/v1/monitoring/status`, `POST /api/v1/monitoring/run`, and `POST /api/v1/journeys/{id}/monitoring/{activate,pause,resume,stop}`.
- **Full passenger workflow (Playwright E2E + visual inspection)**:
  - Created a multi-leg journey in `/planner`, verified the timeline (`Legs & transfers`), activated/paused/resumed/stopped monitoring, simulated `CAUTION -> HIGH_RISK (disrupted) -> SAFE (active) -> CAUTION`, and verified delay, escalation, and recovery notifications rendered in `/notifications` and status badges rendered in `/dashboard`.
  - Visually inspected full-page screenshots (`e2e-journey-disrupted.png`, `e2e-notifications.png`, `e2e-dashboard.png`): layout, badges, risk meters, and notification feeds rendered cleanly with no overflow or clipping.

### Regression verification after monitoring milestone

| Check | Command / method | Result |
| --- | --- | --- |
| Backend tests | `backend/.venv/bin/python -m pytest -q -p no:logging` | **83 passed**, 0 failed (mocked HTTP only; zero live quota consumed) |
| Backend lint | `cd backend && .venv/bin/python -m ruff check app tests` | **All checks passed** |
| Alembic migration | `alembic upgrade head` + `alembic check` on temp DB | **Passed** (`9a4d3e2f1c0b`, no schema drift) |
| Frontend unit tests | `cd frontend && npm test` | **25 passed**, 0 failed |
| Frontend lint & types | `cd frontend && npm run lint && npx tsc --noEmit` | **Exit 0**, no errors |
| Playwright E2E | `npx playwright test` (ports `18001`/`13001`, temp seeded DB) | **6 passed** (5 desktop + 1 mobile) in 10.2s |

### Remaining limitations

- Monitoring cycles run on demand via `POST /api/v1/monitoring/run` rather than an automatic background daemon, protecting the 500/month RailRadar free-tier quota.
- Quota accounting and in-flight journey locks are in-memory per process.
- No AWS deployment or Bedrock integration is included.

---

## Persistent Quota & Automatic Background Monitoring (Phase 1 & Phase 2, 2026-12-17)

- **Persistent RailRadar quota** (`railradar_quota_months`, `railradar_request_logs`, migration `b7c2e4f1a8d3`):
  - Atomic PostgreSQL `SELECT ... FOR UPDATE` slot reservation across concurrent requests and multiple workers, separate category counters (`schedule`, `live`, `lookup`/`other`, `failed`), emergency reserve (`RAILRADAR_EMERGENCY_RESERVE=25`), monthly rollover preserving historical rows, and fail-closed `QuotaUnavailableError` on DB errors.
- **Automatic background scheduler** (`monitoring_scheduler_state`, migration `c8d9e1f2a3b4`):
  - `BackgroundMonitoringScheduler` starts/stops cleanly with FastAPI lifespan (`MONITORING_SCHEDULER_ENABLED`, disabled automatically when `APP_ENV=test`), uses a PostgreSQL lease lock to prevent overlapping cycles across workers, throttles far-interchange journeys (`> 6h` at `3600s`), recovers from transient failures without terminating, and exposes safe diagnostics on `GET /api/v1/monitoring/status`.

| Check | Command / method | Result |
| --- | --- | --- |
| Backend tests | `backend/.venv/bin/python -m pytest -q -p no:logging` | **93 passed**, 0 failed |
| Backend lint | `cd backend && .venv/bin/python -m ruff check app tests` | **All checks passed** |
| Alembic migrations | `alembic upgrade head` + `alembic check` on temp DB | **Passed** (`c8d9e1f2a3b4`, no schema drift) |
| Frontend unit tests | `cd frontend && npm test` | **25 passed**, 0 failed |
| Frontend lint & types | `cd frontend && npm run lint && npx tsc --noEmit` | **Exit 0**, no errors |
| Frontend production build | `rm -rf frontend/.next && cd frontend && npm run build` | **Succeeded** (13 app routes + `/_not-found`) |
| Playwright E2E | `npx playwright test` (ports `18001`/`13001`, temp seeded DB) | **6 passed** (5 desktop + 1 mobile) in 11.9s |

### Remaining limitations

- Schedule/live response caches and in-flight journey locks remain in-memory per worker process (monthly/minute quota counts and scheduler leases are persistent in PostgreSQL).
- No AWS deployment or Bedrock integration is included.

---

## Real-World Moving Train Verification (Phase 3, 2026-12-17)

- **Train & date tested:** `12951` (Mumbai Central – New Delhi Tejas Rajdhani Express, `MMCT -> NDLS`, 220 stops) on `2026-12-17` at `17:34 IST` (after its `17:00 IST` departure).
- **Actual live fields returned:**
  - `data.status`: `"running"`, `data.isLive`: `true`, `data.trackingMode`: `"real-time"`, `data.delayMinutes`: `5`.
  - `data.currentLocation`: `KILE` (Kandivali, `sequence: 17`, `status: "departed"`, `distanceFromOriginKm: 27.1`).
  - `data.nextHalt`: `BVI` (Borivali, `sequence: 18`, `distance: 29.8`).
  - `data.lastUpdatedAt`: `2026-12-17T17:27:52+05:30` (374.1s old, `is_stale=False`), distinct from `fetched_at` (`2026-12-17T12:04:06.069942+00:00`).
  - `meta.traceId`: `d468b753-2f2e-4be6-b01f-97a5a3bcc503`.
- **Fields unavailable from provider:** `nextHalt.expectedArrival` and `nextHalt.platform` were not supplied (`None`).
- **Risk engine output:** `risk_level=unknown` (`score=50`, `confidence=low 0.35`) with reasons `['Platform transfer time at Borivali is unknown.', 'A missing transfer time is never treated as zero.']`.
- **Quota consumed:** 2 live API calls (`1` schedule + `1` live), persisted to PostgreSQL (`monthly_used=2`, `monthly_remaining=494`, `reset_date=2027-01-01`).
- **Regression suites:** Backend Pytest **96 passed**, Ruff **All checks passed**, Frontend Vitest **25 passed**, ESLint & TypeScript **exit 0**, Next.js production build **succeeded**, Alembic `upgrade head` + `alembic check` (`d9e0f2a3b4c5`) **passed**, Playwright E2E **6 passed** (12.6s). See [PRODUCTION_READINESS_REPORT.md](PRODUCTION_READINESS_REPORT.md) for the full Phase 5 audit and hardening report.

---

## Real Authentication, RBAC & Distributed Rate Limiting (Phase 6, 2026-12-17)

- **Authentication & RBAC** (`e1f2a3b4c5d6`): Argon2id password hashing (`pwdlib`), 15m HS256 JWT access tokens (`PyJWT`), 7d SHA-256 hashed refresh tokens with rotation & reuse revocation (`refresh_tokens`), `HttpOnly` cookie session + `/login` and `/register` UI + Sign out, `PASSENGER` vs `ADMIN` RBAC (`/api/v1/admin/*`), and strict `401` enforcement in `APP_ENV=production` (no demo fallback).
- **Distributed rate limiting:** PostgreSQL-backed `rate_limit_buckets` (`20/min` auth, `240/min` general API).
- **Dependency scans:** `npm audit` found **0** vulnerabilities; `pip-audit` found **0** production vulnerabilities and 1 dev-only vulnerability (`pytest 8.4.2`, `PYSEC-2026-1845`, fixed in `9.0.3`).
- **Verification:** Backend Pytest **100 passed**, Ruff **All checks passed**, Alembic (`e1f2a3b4c5d6`) **passed**, Frontend Vitest **25 passed**, ESLint & TypeScript **exit 0**, Next.js build **succeeded** (15 routes), Playwright E2E **7 passed** (13.0s).

---

## Final Flight Mode Verification (2026-12-17)

Scope: final verification of the photorealistic Flight Mode aircraft replacement. No scene redesign, new features, Train Mode code changes, RailRadar requests, commit, or push were performed.

### Health endpoint and latest-code verification

- **Why `/api/v1/health` is registered:** `backend/app/api/v1/router.py` includes `health.router`, and `backend/app/api/v1/health.py` declares `GET /health` and `GET /health/provider`. `backend/app/main.py` mounts `api_router` under `settings.api_v1_prefix` (`/api/v1`). The actual OpenAPI route table contains `GET /api/v1/health`, `GET /api/v1/health/provider`, and `GET /api/v1/providers/health`.
- **Earlier 404:** Not reproducible on the current process. It came from an older backend server instance before the current dev servers restarted; it was not a missing FastAPI route.
- **Local API (port 8000):** `uvicorn app.main:app --reload --port 8000`, cwd `backend`, started `2026-12-17 19:14:13` (after latest backend source mtimes). `/api/v1/health` returned **200** with `status=ok`, `database=ok`, `environment=development`, `train_data_provider=mock-simulation`, `train_data_mode=simulated`. OpenAPI returned **True** for `/api/v1/health`.
- **Local frontend (port 3000):** next-server cwd `frontend`, started `2026-12-17 19:14:13`, after the latest Flight Mode source/assets mtime (`frontend/components/flights/flight-scene.tsx` `19:07:06`). `/flights` returned **200** with the current page content; `/flights/airliner.glb` **200** (`2,694,188` bytes) and `/flights/sky-kloofendal-2k.hdr` **200** (`5,451,493` bytes), matching the local files.

### Verification environment

- Created temporary PostgreSQL database `fogmode_final_verify_1797515358`.
- `alembic upgrade head` upgraded through `e1f2a3b4c5d6`; `alembic check` reported **No new upgrade operations detected**.
- `python -m app.db.seed` seeded **10 stations, 10 trains, 5 journeys** (all simulated).
- Started a production build web server on port `13011` (`npm run start -- -p 13011`, `BACKEND_INTERNAL_URL=http://127.0.0.1:18011`) and an API server on port `18011` with `APP_ENV=test`, `TRAIN_DATA_PROVIDER=mock`, `MONITORING_SCHEDULER_ENABLED=false`, `RAILRADAR_API_KEY=` (empty), and high rate limits.
- Direct API health and web proxy health both returned **200** with provider `mock-simulation` / mode `simulated`. No live RailRadar requests were made.

### Final checks

| Check | Command / method | Result |
| --- | --- | --- |
| Full Playwright E2E | `npx playwright test` against production servers `18011`/`13011` and temporary seeded DB | **10 passed** in 6.8s: 8 Chromium (auth, 4 core flows, 2 Flight Mode, monitoring lifecycle) + 2 mobile (Flight Mode and mobile shell) |
| Backend tests | `backend/.venv/bin/python -m pytest -q -p no:logging` with mock provider, empty RailRadar key, scheduler disabled | **104 passed**, 1 Starlette/httpx deprecation warning |
| Backend lint | `.venv/bin/python -m ruff check app tests` | **All checks passed** |
| Frontend unit tests | `npm test` | **25 passed** across 6 files |
| Frontend ESLint | `npm run lint` | Exit 0 |
| TypeScript | `npx tsc --noEmit` | Exit 0 |
| Production build | `npm run build` | **Success**; includes prerendered `/flights`, dynamic `/api/[...path]`, and all other app routes |
| Production Flight Mode assets | Playwright against production build on `13011` (desktop 1440×900, mobile 390×844) | `airliner.glb` **200**, `2,694,188` bytes, `model/gltf-binary`; `sky-kloofendal-2k.hdr` **200**, `5,451,493` bytes, `application/octet-stream` |
| Missing textures / asset failures | Production browser network + console capture; GLB JSON inspection | GLB is glTF v2 with **0 images, 0 textures, 0 external URIs** (31 meshes, 11 materials, 10 animations); HDRI loaded successfully. **0 console errors, 0 page errors, 0 failed requests, 0 HTTP >=400**; loading overlay opacity reached `0`; canvas rendered |
| Mobile horizontal overflow | Production browser measurement at 390×844 | `innerWidth=390`, `documentElement.scrollWidth=390`, `body.scrollWidth=390`, **no horizontal overflow** |
| Reduced motion | Emulated `prefers-reduced-motion: reduce` against production build | Media query matched; canvas rendered; two full-page screenshots 1s apart were **byte-identical** (SHA-256 `ae6d63c43f5d…`); no console/page/network errors |
| WebGL fallback | Forced `canvas.getContext` to return `null` for WebGL contexts against production build | `[data-testid="flight-fallback-scene"]` visible with text “Lightweight 2D Flight Deck” and “WebGL is unavailable in this browser; displaying the lightweight 2D flight deck.” Heading intact, **0 canvas elements**, no errors, no horizontal overflow; fallback screenshot inspected |
| Visual inspection | Full-page production screenshots of Flight Mode desktop, mobile, reduced-motion and WebGL fallback | Aircraft, engines, sky HDRI, clouds, text and badges rendered; desktop/mobile layouts inspected and no horizontal clipping |
| Asset documentation | Read `docs/FLIGHT_MODE_ASSETS.md` | Both assets documented with source page URLs and original file URLs: 3D Assets Narrow Body Twinjet (`https://3dassets.dev/assets/aircraft-fleet-and-airfield-narrowbody-twinjet-bfa4cd93`, **CC0 1.0 Universal**) and Poly Haven Kloofendal 48d Partly Cloudy Pure Sky (`https://polyhaven.com/a/kloofendal_48d_partly_cloudy_puresky`, **CC0 1.0 Universal** / Poly Haven license link) |
| Train Mode / auth / RBAC / dashboard / journeys | E2E auth + core + monitoring + mobile tests, backend 104-test suite, manual API probes | Authentication register/login/logout, dashboard, risk board, alternatives, planner journey creation/delay recovery/notifications, demo scenarios/settings, monitoring lifecycle, and mobile navigation **passed**. `GET /api/v1/trains/available`, `GET /api/v1/trains/FM2001`, `GET /api/v1/trains/FM2001/status`, `GET /api/v1/stations`, and `GET /api/v1/simulation/demo` returned **200** |

### Remaining failure found (pre-existing, outside Flight Mode)

- **`GET /api/v1/trains` returns 500** on both the local backend (`8000`) and the fresh production API (`18011`). Response: `internal_error`; server log shows `ResponseValidationError: 10 validation errors`, each `missing` field `created_at` on `TrainSummaryOut` items.
- **Cause:** `backend/app/schemas/train.py` defines `TrainListOut.items: list[TrainOut]`, where `TrainOut` inherits `created_at: datetime`; `backend/app/api/v1/trains.py::list_trains` validates each item through `TrainSummaryOut.model_validate(...)`, which drops `created_at` before FastAPI validates the response against `TrainListOut`.
- **Scope:** These Train Mode files are unchanged in the working tree; this is an existing endpoint/schema mismatch. The frontend does not call `/api/v1/trains` (it uses `/trains/available` and `/trains/{train}/status`, both returning 200); all Train Mode UI E2E workflows passed. No Train Mode code was modified, per instructions.
- **Mobile layout note:** At 390×844 the lower Flight Mode badges sit just above the fixed bottom navigation and are partially covered at the initial scroll position; the page has vertical scroll (`documentHeight=940`) and no horizontal overflow. This was not changed because the scene/UI was to remain unmodified.

### Cleanup

Temporary API/web verification servers (`18011`/`13011`) were stopped, the temporary database was dropped, and temporary screenshots/logs were removed. The existing local dev servers on ports `8000` and `3000` were left running and untouched. No commit or push was performed.

---

## Train Mode Phase 8 — Core Railway Product Completion (2026-12-17)

Scope: complete Train Mode reliability/intelligence/passenger workflow work while leaving Flight Mode untouched (no Flight Mode files changed; no AWS/Bedrock; no commit/push).

### Defects discovered

1. **Known API 500:** `GET /api/v1/trains` declared `TrainListOut.items: list[TrainOut]` but validated items with `TrainSummaryOut`, dropping required `created_at` and raising `ResponseValidationError`.
2. **Live status normalization:** `_normalize_live` missed `currentLocation.code`/nested location forms, did not preserve current/next halt names, defaulted missing delay to `0`, and used `meta.timestamp` as `source_updated_at`, confusing fetch time with source freshness.
3. **Live metadata hidden/fabricated:** status and journey leg APIs did not expose provider current/next halt, expected/actual arrival, live platform, fetched/source update times; `_stop_dicts` fabricated estimated times for `UNKNOWN`/missing status.
4. **Passenger workflow:** planner auto-selected an infeasible connecting train when no onward service left after the first arrival, retained an infeasible second selection after the first train changed, and allowed submission; date input had no minimum; update/create schema validation missed whitespace names and update leg sequences.
5. **UNKNOWN shown as safe/on-time:** single-leg journeys with unknown/stale/cancelled status were marked `SAFE`; `delay_minutes` used `0` as fallback; JourneyCard, LegTimeline, dashboard and risk rows displayed “On time” for unknown/null delays; mixed live/simulated journeys could be labelled Live.
6. **Live-provider persistence:** journeys and persisted alternatives referenced local `Train` foreign keys; live-provider trains not in the seeded catalogue could not be planned or persisted.
7. **Alternatives:** alternatives did not validate `arrival > departure`, fell back to simulated metadata when status was absent, and did not explicitly compare against the booked train; messages hardcoded “simulated”.
8. **Notifications:** alternative dedupe included `analysis.id` (duplicate alerts across risk analyses); delay dedupe lacked observation time (suppressed re-escalation after recovery); messages hardcoded simulated wording; monitor could persist unknown/cancelled live snapshots.
9. **Dashboard/data labels:** overall exposure showed Safe with no journeys; next-departure badge hardcoded simulated; provider/sidebar banners and risk/notification copy hardcoded simulated; last successful monitoring update and monitoring counts were not surfaced.

### Fixes implemented

- `/trains` now serializes `TrainOut` and returns `total` (filtered count) with `offset`/`limit` pagination; tests cover 200, schema, filters, pagination, invalid params, empty results and missing required response data.
- RailRadar live normalization now reads robust location/next-halt forms, preserves names/per-stop data, returns `delay_minutes: null` and `UNKNOWN` when missing, and separates `source_updated_at` from `fetched_at`. Status/leg schemas, serializers and serializers export provider fields; stop estimates are `null` for unknown/cancelled statuses; live expected/platform values appear only when supplied.
- Planner feasibility fixed (disabled infeasible options, no fallback to impossible pools, clears invalid choices, clear message, disables submit, date `min`), shared `isConnectionImpossible` helper added and unit-tested; backend `ensure_timetable_train` resolves/persists live-provider trains/stations for journey and alternative foreign keys; schemas validate whitespace and update leg sequences.
- Single-leg unknown/stale/cancelled worst risk is `UNKNOWN` (score 50), summary `delay_minutes` is nullable, mixed sources label Mixed, `GET /journeys/{id}/risk` derives source metadata from analysis inputs, and `lib/train.ts` prevents UNKNOWN/stale/cancelled from displaying as On time or Live.
- Alternatives validate arrival ordering, use timetable provenance when status is absent, compare against the booked train, and use neutral provider wording; monitor skips unknown/cancelled snapshots and persists resolved live alternative trains.
- Notification dedupe: alternative key removes `analysis.id` and keys on journey/connection/train/service date; delay key includes observation `captured_at` to allow re-escalation; messages are provider-neutral with provenance payload flags.
- Dashboard shows explicit overall Unverified when there are no journeys, next-departure source/status/delay/monitoring, monitoring active/paused counts, last successful monitoring update, and provider snapshot age; banners/sidebar/risk/notification copy now reflect simulated/live/mixed provenance.
- Mobile: added full mobile Train Mode workflow E2E and overflow assertions; improved wrap/min-width behavior in planner options, timeline, and banners.

### Files changed

- **Backend:** `app/api/v1/trains.py`, `app/api/v1/connections.py`, `app/api/v1/dashboard.py`, `app/api/serializers.py`, `app/schemas/train.py`, `app/schemas/journey.py`, `app/services/journeys.py`, `app/services/monitor.py`, `app/services/train_data/railradar.py`, `app/services/train_data/service.py`, `app/services/train_data/types.py`, `app/services/alternatives/engine.py`, `app/services/notifications/service.py`, `tests/test_phase8_train.py` (new), `tests/test_notifications.py`.
- **Frontend:** `lib/train.ts` (new), `lib/train.test.ts` (new), `types/api.ts`, `components/journeys/leg-timeline.tsx`, `components/journeys/journey-card.tsx`, `components/risk/data-source.tsx`, `components/layout/app-shell.tsx`, `app/(app)/planner/page.tsx`, `app/(app)/dashboard/page.tsx`, `app/(app)/risk/page.tsx`, `app/(app)/journeys/[id]/page.tsx`, `app/(app)/journeys/[id]/risk/page.tsx`, `app/(app)/alternatives/page.tsx`, `app/(app)/notifications/page.tsx`, `e2e/mobile.mobile.spec.ts`, `playwright.config.ts`.
- **Docs:** `docs/FINAL_REVIEW.md`, `docs/API.md`, `docs/ARCHITECTURE.md`, `docs/PRODUCTION_READINESS_REPORT.md`.

### Risk engine improvements

- Verified deterministic distinction of `SAFE`, `CAUTION`, `HIGH_RISK`, `MISSED`, `UNKNOWN` and added regression coverage for single-leg unknown/cancelled (never Safe) and unknown metadata/provenance. Risk results continue to expose reasons, arithmetic breakdown, thresholds and recommended action; no risk-engine scoring formulas were weakened.
- Mixed-source analysis context now records `data_source: "mixed"` when leg sources differ; live unknown delay is not treated as zero.

### Passenger workflow improvements

- Planner blocks impossible connections and surfaces why; station/date/route validation is clearer. Journey detail shows provider current location, next halt/platform, provider-supplied expected/actual arrival, and distinct source-updated vs fetched times; stale/unknown/cancelled states are clearly labelled.
- Dashboard surfaces current train status, risk, delay, monitoring counts, last successful monitoring update, unread alerts and provider health. Alternatives explain why a service is better than the booked train and show provenance.

### Exact test results (Phase 8 final)

| Check | Result |
| --- | --- |
| Backend pytest (mock provider, empty RailRadar key, scheduler disabled) | **116 passed**, 1 Starlette/httpx deprecation warning |
| Backend Ruff | **All checks passed** |
| Frontend TypeScript (`npx tsc --noEmit`) | **Exit 0** |
| Frontend ESLint (`npm run lint`) | **Exit 0** |
| Frontend Vitest | **34 passed** across 7 files |
| Frontend production build (`npm run build`) | **Succeeded** (16 app routes + `/_not-found`) |
| Alembic (`upgrade head` + `check` on fresh temp DB) | **Passed**; "No new upgrade operations detected" |
| Seed on fresh temp DB | **10 stations, 10 trains, 5 journeys** |
| Playwright (production build, fresh seeded DB, ports 18021/13021) | **11 passed** (9 desktop + 2 mobile) in 8.2s, including new mobile Train Mode workflow |

### Remaining limitations

- Live RailRadar current location/next halt/expected arrival/platform depend entirely on provider fields; absent values remain Unknown/omitted.
- RailRadar free-tier quota (500 requests/month) requires quota-aware polling and limited live smoke tests; automated tests use mocked transports and consumed no live quota.
- External email/SMS delivery is logging-only; real booking/seat availability is out of scope; mobile review is automated (layout/overflow/workflow) rather than a manual device-lab audit.
- No commit or push was made; existing unrelated uncommitted working-tree changes and local dev servers on ports 3000/8000 were left untouched.

### Recommended next development phase

Phase 9: live-provider acceptance with a small, budgeted real-key smoke test; observability/alerts for quota and scheduler health; multi-replica load testing; and optional external notification delivery adapters behind existing interfaces.

---

## Train Mode Phase 9 — Live Acceptance, Observability and Reliability (2026-12-17)

Scope: validate operational reliability with a budgeted live RailRadar check, mocked multi-worker reliability and load tests, quota/cache observability, notification isolation, and production recovery procedures. Flight Mode was not modified; no AWS/Bedrock; no commit or push.

### 1. Controlled live RailRadar acceptance

- **Pre-checks (no secret printed):** API key configured (`length=35`, not placeholder), base URL HTTPS set, persistent quota row present, cache empty before the check.
- **Budget:** planned and enforced **3 real requests** with `max_retries=0` and a per-request guard; budget stopped before any fourth attempt.
- **Quota before:** month 2026-12 `used=2/500`, `remaining=494` (effective from provider header), `schedule_requests=1`, `live_requests=1`, `failed_requests=0`, minute remaining 30; last successful provider update `2026-12-17T12:04:06Z`.
- **Requests made (all succeeded, 3 consumed):** `GET /v1/trains/12951`, `GET /v1/trains/12951/live?date=2026-12-17`, `GET /v1/trains/12952`.
- **Quota after:** `monthly_used=5/500`, `monthly_remaining=491`, `schedule_requests=3`, `live_requests=2`, `failed_requests=0`; `last_successful_provider_update_at=2026-12-17T15:10:39Z`; 3 cache misses (one per request), 0 hits during the live capture.
- **Schedule 12951:** “Mumbai Central - New Delhi Tejas Rajdhani Express”, `MMCT → NDLS`, **220 stops**, departure `17:00 IST`, NDLS arrival `2026-12-18T08:32 IST`, first stop platform `1`.
- **Actively running train 12951 (live):** status `delayed`, delay **14 min**, current location **BH Bharuch Jn**, next halt **BRC Vadodara Jn**, actual arrival at next halt `21:24 IST`; source update time `2026-12-17T20:39:38+05:30`, fetched at `2026-12-17T15:10:38.731896Z` (≈`20:40:38 IST`), freshness at fetch **60.7s**, not stale, confidence `0.88`, provider trace `2a3e2df8-96e8-4a85-9df6-8cc57b908c39`.
- **Missing fields stayed missing:** next platform, expected arrival, per-stop delays, and per-stop expected arrivals were not supplied → `null`/empty; 8 stop platforms and 7 actual arrivals were supplied. No values were fabricated.
- **Onward schedule 12952:** “New Delhi - Mumbai Central Tejas Rajdhani Express”, 220 stops, service date `2026-12-18`, NDLS departure `16:55 IST`, MMCT arrival `2026-12-19T08:35 IST`.
- **Risk-engine result (immediate, fresh 60.7s observation):** `SAFE`, score **5**, confidence high, connection buffer **+464 min** (`494` min available − `10` min boarding cutoff − `12` min transfer − `8` min safety), data source `mixed` (12951 live + 12952 live timetable without live status), no alternatives required.
- **Passenger dashboard consistency (temp DB using copied cache only, 0 additional provider calls):** when re-evaluated ~9 minutes after the source timestamp, risk engine returned `CAUTION` score **35** (same +464 min buffer; reason: status 9 min old, beyond 5-minute fresh window) and both `GET /journeys/{id}/risk` and `GET /dashboard/summary` reported `worst_risk=caution`; dashboard showed leg 1 `delayed`, `14 min`, `railradar`, live, `BH → BRC`, source/fetch timestamps, and leg 2 `unknown`/`unavailable`; `simulated=false`. Temp quota usage stayed **0**.

### 2. Defects discovered and fixed during Phase 9

1. **CLI worker could bypass scheduler lease/quota:** `app.workers.monitor` refreshed all active journeys directly, risking duplicate provider requests when run with API workers. It now calls `run_locked_monitoring_cycle` (same lease, quota, cache, and adaptive polling).
2. **API-triggered monitoring was not lease-locked:** `POST /monitoring/run` and `/admin/monitoring/run` called `run_monitoring_cycle` directly. Both now use the locked cycle with `user_id`/force handling and return `cycle_id`, `skipped_locked`, `lease_lost`, eligible/checked/skipped fields.
3. **Lease loss could overwrite a new owner:** a worker that lost ownership could still write completion/counts. Lease renewal now returns failure, the cycle stops before the next journey, and only the current owner updates scheduler state.
4. **Locked-cycle recovery delay:** a worker that found a held lease waited a full interval. It now retries within at most 5 seconds.
5. **Missing observability:** added cache hit/miss/shared hit/hit rate, `last_successful_provider_update_at`, `last_cache_update_at`, provider `last_data_at`, scheduler lease state, cycle correlation IDs, and structured cycle/journey/quota logs. No secrets are exposed.
6. **Database/provider health degradation:** `/api/v1/ready` now returns structured `503` when PostgreSQL is unreachable; `/health` returns a safe degraded response if provider health fails instead of raising.
7. **Missing live status was labelled simulated:** when a live provider had no observation, legs/status showed `data_source=simulated`. They now show `unavailable`, and mixed-source risk wording says “mixed sources; not all legs are live” instead of “simulated demo data”.

### 3. Files changed

- **Backend:** `app/services/train_data/quota.py`, `app/core/logging.py`, `app/services/train_data/railradar.py`, `app/services/monitoring_scheduler.py`, `app/services/train_data/service.py`, `app/services/risk_engine/engine.py`, `app/api/v1/monitoring.py`, `app/api/v1/admin.py`, `app/api/v1/health.py`, `app/api/v1/trains.py`, `app/main.py`, `app/workers/monitor.py`, `scripts/phase9_load_test.py` (new), `tests/test_phase9_reliability.py` (new).
- **Docs:** `docs/FINAL_REVIEW.md`, `docs/PRODUCTION_READINESS_REPORT.md`, `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT.md`.
- No frontend source changes and no Flight Mode changes.

### 4. Monitoring reliability, quota/cache and load results

- **Reliability tests (mocked providers, temporary seeded DB):** concurrent workers coordinate through the PostgreSQL lease (one cycle acquired, others skipped); second journey reuses shared schedule/live cache; paused excluded; completed detected/skipped; adaptive far-interchange/poll skip; no overlapping refresh; lease expiry takeover; restart recovery; provider failure retained/stale handling; quota exhaustion stops cycle; backend restart shares quota/cache; lease loss stops cycle and owner state is safe; notifications isolated per passenger and deduplicated.
- **Mocked load benchmark** (`backend/scripts/phase9_load_test.py`; 6 worker threads, 12 journeys (10 active, 1 paused, 1 completed), 3 rounds, mock HTTP delay 50 ms, temp PostgreSQL):
  - Cycles attempted **18**, acquired **3** (one per round), lease-skipped **15** (contention rate **83.33%**); checked **30** journey refreshes; lease loss **0**; quota stops **0**; errors **0**.
  - Upstream HTTP calls **4** (2 schedules + 2 live) for **4** unique train/date resources → duplicate polling ratio **1.0**; final monthly used **4** (`schedule=2`, `live=2`), persistence PostgreSQL.
  - Cache across workers: **116 hits / 4 misses** (8 shared hits); 120 lookups total.
  - Cycle latency: p50 **214.68 ms**, p95/max **545.68 ms**.
- **Two-worker API load** (uvicorn `--workers 2`, 150 requests, concurrency 16, mock provider/temp DB): **230.61 req/s**, HTTP error rate **0%** (`0/150`), latency p50 **61.77 ms**, p95 **131.42 ms**, p99 **168.85 ms**, max **172.44 ms**. Endpoint p95: health **90.97 ms**, dashboard **168.85 ms**, journeys **168.05 ms**, monitoring status **115.68 ms**, trains **110.40 ms**. No deadlocks or pool errors observed.
- **Notification reliability:** existing tests cover delay escalation, connection-risk escalation, recovery and re-entry; new tests cover multi-passenger isolation (each user only receives own journey alerts), duplicate prevention for same observation/unchanged risk, and alternative recommendation alert persistence/dedupe. Email/SMS remain logging-only adapters behind existing interfaces.
- **Final backup/restore validation:** restored a `pg_dump --clean --if-exists` backup of the real local database into separate temporary database `fogmode_phase9_restore_final` (1312 SQL lines; exit 0). Restored counts: users 1, stations 10, trains 10, train stops 30, journeys 5, journey legs 9, connection analyses 8, alternative recommendations 8, notifications 13, status snapshots 4, quota months 1, quota request logs 5, cache entries 4; Alembic version `e1f2a3b4c5d6` and `alembic check` reported no drift. All 11 orphan checks (journey→user, leg→journey/train/stations, analysis→journey/legs, alternative→analysis/refs, notification→user/journey, request log→quota month) returned **0**. Quota row consistency: `used=5`, `limit=500`, `schedule=3`, `live=2`, `other=0`, `failed=0`, category sum `5 = logs 5`, header remaining `491`.
- **Scheduler restart verification (restored temp DB, mock provider only):** expired dead-worker lease was taken over (`skipped_locked=false`, stored worker `restart-worker-1`, lease cleared after cycle, `last_error=null`); a live lease correctly blocked another worker (`skipped_locked=true`); after that lease expired, `restart-worker-2` acquired and completed the cycle (`skipped_locked=false`, lease cleared).
- **Notification isolation confirmation:** full suite includes `test_multi_passenger_notifications_are_isolated_and_deduplicated` (each passenger only receives own journey alerts; duplicate rerun adds 0 rows), `test_alternative_alert_is_persisted_once_for_a_recommendation`, delay/risk escalation/recovery/re-entry tests, and authenticated passenger isolation (`test_demo_user_cannot_access_another_users_data` verifying other-user notifications are hidden).
- **Production reliability review:** graceful scheduler shutdown, lease expiry restart takeover, provider outage fallback/stale, fail-closed DB quota, cache recovery from PostgreSQL, structured logs, readiness/health checks, and backup/restore procedure are documented in `docs/DEVELOPMENT.md` and `docs/ARCHITECTURE.md`.

### 5. Final regression results

| Check | Result |
| --- | --- |
| Backend pytest | **123 passed**, 1 Starlette/httpx deprecation warning |
| Backend Ruff (app, tests, phase9 load script) | **All checks passed** |
| Frontend Vitest | **34 passed** across 7 files |
| Frontend ESLint | **Exit 0** |
| Frontend TypeScript (`npx tsc --noEmit`) | **Exit 0** |
| Frontend production build | **Succeeded** (16 app routes + `/_not-found`) |
| Playwright E2E (production build, fresh seeded DB, desktop + mobile) | **11 passed** (9 desktop + 2 mobile) in 8.3s |
| Alembic `upgrade head` + `check` (fresh temp DB) | **Passed**; “No new upgrade operations detected” |

### 6. Remaining limitations / production blockers

- **Live data coverage:** the live acceptance used 3 requests (one schedule/status pair plus one onward schedule). No sustained live polling or paid quota plan was purchased; monthly quota remains 491/500 at the time of validation. Real-time fields remain provider-dependent.
- **Operational alert sink:** structured logs and health/diagnostics endpoints exist, but no external paging/alerting service (email/Slack/PagerDuty) or log aggregation is configured. Production should ship logs and alert on `/ready`, `monthly_remaining`, `last_error`, `stopped_quota`, lease age, and error rate.
- **Backup automation:** procedure is documented and restore-tested manually; scheduled encrypted off-host backups and restore drills are deployment responsibilities.
- **Messaging:** email/SMS delivery remains logging-only mock adapters; no paid messaging service was added.
- **Load scope:** benchmark is local mocked multi-worker/API load, not a multi-host/network-fault or long-duration soak test.
- **Horizontal rows:** shared cache/quota/lease/rate-limit all use PostgreSQL; a sufficiently large deployment may need connection-pool tuning or a dedicated store beyond this local Compose setup.
