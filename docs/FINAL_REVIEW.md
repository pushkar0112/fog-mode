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
