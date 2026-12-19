# Fog Mode — Production Readiness Report

Date: 2026-12-17
Scope: full repository audit & hardening (risk transparency, shared caching, scheduler resilience, security, performance, deployment readiness, documentation, and automated regression suites).

---

## 1. Executive Summary

Fog Mode has been hardened across data freshness transparency, PostgreSQL-backed shared caching and quota accounting, lease-locked background monitoring, production security gates, Train Mode Phase 8 product completion, and Phase 9 live acceptance/observability/reliability validation. All **123 backend tests**, **34 frontend unit tests**, **11 Playwright E2E tests** (9 desktop + 2 mobile, including a full mobile Train Mode workflow), **Ruff**, **ESLint**, **TypeScript**, **Next.js production build**, and **Alembic migration/check** (`e1f2a3b4c5d6`) pass after the final Phase 9 edit. Phase 9 consumed exactly **3 real RailRadar requests** (persistent monthly usage `2 → 5/500`, remaining `491`); all automated and load tests used mocked providers.

**Production deployment verdict:** **Ready for production deployment** (with `APP_ENV=production`, a 32+ byte `AUTH_SECRET_KEY`, and HTTPS/TLS termination). Real Argon2id/JWT authentication, refresh-token rotation, `PASSENGER`/`ADMIN` RBAC, PostgreSQL-backed distributed rate limiting, and dependency vulnerability scans are all complete and verified.

---

## 2. Architecture Review

- **Layered separation preserved:** `TrainDataProvider` (`MockTrainDataProvider` + `RailRadarProvider`) -> `TrainDataService` -> deterministic `evaluate_connection()` risk engine -> `NotificationService` -> FastAPI v1 routers -> Next.js App Router + runtime `/api/[...path]` proxy.
- **Shared persistence & multi-worker coordination:**
  - `railradar_quota_months` + `railradar_request_logs` (`b7c2e4f1a8d3`) provide atomic `SELECT ... FOR UPDATE` slot reservation across workers.
  - `railradar_cache_entries` (`d9e0f2a3b4c5`) provides shared PostgreSQL schedule, live-status, and last-known-live caching across workers (with L1 in-memory cache and safe fallback; Redis is not present in the local Compose stack).
  - `monitoring_scheduler_state` (`c8d9e1f2a3b4`) provides PostgreSQL lease locking and renewal for `BackgroundMonitoringScheduler`.

---

## 3. Security Findings

- **Fixed — Unbounded in-memory rate-limit map (`Low`):** `RateLimitMiddleware.hits` (`backend/app/core/rate_limit.py`) now prunes expired IP buckets when the map exceeds 1,000 entries.
- **Fixed — Production `force=true` monitoring bypass (`Medium`):** `POST /api/v1/monitoring/run?force=true` now returns `403 force_monitoring_disabled` when `APP_ENV=production`, preventing external callers from bypassing polling intervals to exhaust RailRadar quota.
- **Verified controls:**
  - IDOR / user isolation: `test_demo_user_cannot_access_another_users_data` verifies `404` on other-user journeys and isolated settings/notifications.
  - SQL injection & input validation: parameterized SQLAlchemy queries and Pydantic validators verified (`test_hardening.py`, `test_api.py`).
  - Secret safety: `RAILRADAR_API_KEY` is never logged, serialized in `ProviderHealth` / `monitoring/status`, or included in exception messages.
  - CORS & production simulation gate: allowlist-only CORS (`credentials=False`) and simulation endpoints disabled in `APP_ENV=production`.
- **Dependency scans (Phase 7):** `npm audit` reported **0** vulnerabilities (0 critical/high/moderate/low). `pytest` was upgraded to `9.2.0` (`pytest>=9.0.3,<10.0`), and `pip-audit` reported **0** vulnerabilities across both production and development dependencies.
- **CSRF & concurrency hardening (Phase 7):** Added `CSRFMiddleware` (`Origin` + double-submit `X-CSRF-Token` validation), `ConfigDict(extra="forbid")` on `RegisterRequest`, `SELECT ... FOR UPDATE` on `rotate_refresh_token()`, `bootstrap_admin` CLI, and `Settings.validate_runtime()` production startup checks. See [RELEASE_CANDIDATE_REPORT.md](RELEASE_CANDIDATE_REPORT.md).

---

## 4. Reliability & Performance Findings

- **Shared caching (`railradar_cache_entries`):** Eliminates cross-worker cache misses and preserves `source_updated_at` vs `fetched_at` so stale cached observations are never treated as fresh.
- **Scheduler lease renewal & graceful shutdown:** Long-running monitoring cycles renew their PostgreSQL lease between journeys (`_renew_lease`) and check `should_stop()` between journeys so shutdown exits cleanly without leaving stale locks.
- **Risk transparency (`frontend/components/risk/connection-card.tsx`):** Fixed `"unknown min"` display when `transfer_minutes` is `null` and added an explicit `Unverified (not a confirmed disruption)` callout for `UNKNOWN` verdicts.

---

## 5. Issues Discovered & Fixes Implemented

| Severity | Issue | Fix |
| --- | --- | --- |
| Medium | Shared schedule/live caches were in-memory per worker | Added PostgreSQL `railradar_cache_entries` shared cache (`d9e0f2a3b4c5`) in `quota.py` |
| Medium | `POST /api/v1/monitoring/run?force=true` allowed in `APP_ENV=production` | Blocked `force=true` in production with `403 force_monitoring_disabled` |
| Medium | Long-running scheduler cycles could outlive a 120s lease; shutdown didn't interrupt between journeys | Added `_renew_lease` and `should_stop` checks per journey in `monitoring_scheduler.py` |
| Low | `ConnectionCard` displayed `"unknown min"` for null transfer walk and lacked an explicit `UNKNOWN` vs disruption note | Fixed `ConnectionCard` value formatting, provider live/simulated label, and `Unverified` callout |
| Low | `RateLimitMiddleware.hits` could grow unboundedly over long uptimes | Added expired-bucket pruning when > 1,000 tracked clients |

---

## 6. Test Results

| Check | Command | Result |
| --- | --- | --- |
| Backend pytest | `backend/.venv/bin/python -m pytest -q -p no:logging` | **123 passed**, 0 failed, 1 Starlette/httpx deprecation warning |
| Backend Ruff | `cd backend && .venv/bin/python -m ruff check app tests scripts/phase9_load_test.py` | **All checks passed** |
| Alembic migrations | `alembic upgrade head` + `alembic check` on temp DB | **Passed** (`e1f2a3b4c5d6`, "No new upgrade operations detected") |
| Frontend Vitest | `cd frontend && npx vitest run` | **34 passed** across 7 files |
| Frontend ESLint & TypeScript | `cd frontend && npm run lint && npx tsc --noEmit` | **Exit 0**, no errors |
| Frontend production build | `cd frontend && npm run build` | **Succeeded** (16 app routes + `/_not-found`) |
| Playwright E2E | `npx playwright test` (ports `18021`/`13021`, fresh seeded DB, production build) | **11 passed** (9 desktop + 2 mobile) in 8.3s |
| Dependency scans | `pip-audit` & `npm audit` | **0** vulnerabilities (`pytest 9.2.0`) |

---

## 7. Known Limitations & Deployment Blockers

- **Demo fallback remains enabled outside production:** Local/staging development can resolve the seeded demo passenger when no session is present. Public production must run with `APP_ENV=production`, a 32+ byte `AUTH_SECRET_KEY`, `AUTH_ALLOW_DEMO_FALLBACK=false`, secure cookies, and HTTPS/TLS.
- **Seeded catalogue is still simulated:** Train Mode works against real RailRadar schedules/status only when `TRAIN_DATA_PROVIDER=railradar` and a valid `RAILRADAR_API_KEY` are configured; automated tests use mocked HTTP transports and consume no live quota. The 500 requests/month free tier requires quota-aware polling (already implemented).
- **No Redis service in Compose:** Shared RailRadar caching and distributed rate-limit buckets use PostgreSQL rather than Redis; suitable for Fog Mode's low-volume workload.
- **Live status depends on provider timestamps:** When RailRadar supplies no source update time, delay, current location or expected/platform values, the UI shows Unknown/Unverified or omits the value; it does not invent them. Platform data is shown only when supplied by the provider timetable/status.
- **Notifications are in-app plus logging-only email/SMS adapters:** No external delivery gateway is configured.
- **Load benchmark scope:** Phase 9 added a mocked multi-worker/API load benchmark (6 worker threads/12 journeys/3 rounds; 2-worker API 150 requests at concurrency 16); this is local mocked load, not a long-duration multi-host soak test.
- **Operational alerting:** structured logs and health/diagnostics endpoints exist, but no external alert sink/log aggregation, scheduled backup automation, or paid messaging gateway is configured.
- **No AWS or Bedrock integration** (excluded by project scope).

---

## 8. Phase 8 Train Mode Completion (2026-12-17)

- **Train API contract fixed:** `GET /api/v1/trains` now returns `TrainOut` items (including `created_at`) with `total` as the full filtered count and `offset` pagination; 200/schema/filtering/pagination/injection/missing-data regression tests added.
- **Live intelligence hardened:** RailRadar normalization reads `currentLocation.code`/nested location forms and names, preserves per-stop delays/expected/actual arrival/platform only when supplied, removes the `meta.timestamp` source-time fallback, treats missing delay/source time as `UNKNOWN`/`null`, and exposes distinct `source_updated_at` and `fetched_at` metadata through status and journey leg APIs and UI.
- **Risk and workflow integrity:** Single-leg unknown/stale/cancelled journeys are never reported as Safe; mixed live/simulated sources are labelled Mixed; risk metadata is derived from stored inputs; the planner disables infeasible connecting trains/submits; backend create/update validation prevents whitespace names and invalid leg sequences; live-provider trains absent from the local catalogue are resolved from timetables and persisted for journey/alternative foreign keys.
- **Alternatives and alerts:** Alternatives validate arrival ordering, preserve live timetable provenance when status is absent, explain comparison with the booked train, and never fabricate service. Delay alerts dedupe per observation timestamp so re-escalation after recovery is delivered; alternative alerts dedupe across analysis rows.
- **Mobile UX:** Added a full mobile Train Mode E2E workflow (plan → journey → monitoring → risk view → alternatives → notifications) with horizontal-overflow checks; improved wrapping on planner options, timeline entries, sidebar/banner source labels, and mobile data-source states.
- **Remaining limitations:** RailRadar live-platform/expected-arrival display depends entirely on provider fields; live quota is 500 req/month on the free tier; external email/SMS delivery is not configured; real-world booking/seat availability is out of scope.
- **Recommended next phase:** Phase 9 — live RailRadar acceptance validation with a limited real-key smoke budget, operational observability/alerts for quota and scheduler health, and multi-replica load testing.

---

## 9. Phase 9 Live Acceptance, Observability and Reliability (2026-12-17)

### Controlled live acceptance

- **Budget:** 3 real RailRadar requests maximum, with `max_retries=0` and a per-request quota guard. Exactly **3** were consumed; no additional live requests were made afterward.
- **Before:** month 2026-12 usage `2/500`, effective remaining `494` (provider header), `schedule=1`, `live=1`, `failed=0`, minute remaining 30, cache empty; API key configured (length 35, not printed).
- **Requests:** `GET /v1/trains/12951`, `GET /v1/trains/12951/live?date=2026-12-17`, `GET /v1/trains/12952` — all succeeded.
- **After (total month usage):** `monthly_used=5/500`, **remaining=491**, `schedule_requests=3`, `live_requests=2`, `other_requests=0`, `failed_requests=0`, `header_monthly_limit=500`, `header_monthly_remaining=491`, request logs=5, cache entries=4 (`schedule:12951`, `schedule:12952`, `live:12951:2026-12-17`, `last_live:12951:2026-12-17`).
- **Schedule 12951:** Mumbai Central - New Delhi Tejas Rajdhani Express, `MMCT → NDLS`, 220 stops, departure `17:00 IST`, NDLS arrival `2026-12-18T08:32 IST`.
- **Live 12951:** status `delayed`, delay **14 min**, current location **BH Bharuch Jn**, next halt **BRC Vadodara Jn**, next actual arrival `21:24 IST`; `source_updated_at=2026-12-17T20:39:38+05:30`, `fetched_at=2026-12-17T15:10:38.731896Z` (≈`20:40:38 IST`), freshness at fetch 60.7 s, not stale, confidence 0.88, trace `2a3e2df8-96e8-4a85-9df6-8cc57b908c39`.
- **Missing provider fields:** next platform, expected arrival, stop delays, and stop expected arrivals were not supplied → kept `null`/empty; 8 stop platforms and 7 stop actual arrivals were supplied. Nothing was invented.
- **Onward schedule 12952:** New Delhi - Mumbai Central Tejas Rajdhani Express, 220 stops, service date 2026-12-18, NDLS departure `16:55 IST`, MMCT arrival `2026-12-19T08:35 IST`.
- **Risk engine (fresh observation):** `SAFE`, score 5, confidence high, buffer **+464 min** (494 available − 10 cutoff − 12 transfer − 8 safety); `data_source=mixed` because 12951 had a live status and 12952 had only a live timetable; no alternatives required.
- **Risk/dashboard consistency (cache-only temp DB, 0 extra provider calls):** re-evaluated ~9 minutes after source timestamp, both `GET /journeys/{id}/risk` and `GET /dashboard/summary` returned `CAUTION` score 35 with the same +464 min buffer and reason “Status data is 9 min old”. Dashboard showed leg 1 `delayed`, 14 min, `railradar`, live, `BH → BRC`, with distinct source/fetched timestamps; leg 2 `unknown`/`unavailable`; overall `simulated=false`. Temp quota used stayed 0.

### Observability and reliability changes

- Quota/cache snapshot adds cache hits/misses/shared hits/hit rate, `last_successful_provider_update_at`, `last_cache_update_at`; provider health maps `last_data_at`; monitoring status exposes provider last data time, scheduler lease state, and worker; structured logs include `cycle_id`/`request_id`, worker, eligible/checked/skipped counts and errors. Credentials are never exposed.
- Background scheduler, CLI worker, and API-triggered monitoring all use the PostgreSQL lease cycle. Lease renewal failure/ownership change stops the cycle before the next journey and prevents old-owner state overwrite; a locked worker retries within at most 5 seconds. `/api/v1/ready` returns `503` on database outage; `/api/v1/health` safely reports degraded status.
- A live provider with no observation now labels the leg/status `unavailable` (never simulated); mixed-source risk wording says “mixed sources; not all legs are live”.

### Reliability and load verification (mocked providers; no live quota)

- **Multi-worker monitoring load** (`scripts/phase9_load_test.py`; 6 workers, 12 journeys (10 active, 1 paused, 1 completed), 3 rounds, temp PostgreSQL, 50 ms mock HTTP delay): cycles attempted 18, acquired 3, lease-skipped 15 (83.33% contention), checked 30, errors 0, lease lost 0, quota stops 0; upstream calls 4 for 4 unique train/date resources (duplicate polling ratio 1.0); monthly used 4 (`schedule=2`, `live=2`); cache 116 hits / 4 misses (8 shared hits); cycle latency p50 214.68 ms, p95/max 545.68 ms.
- **Two-worker API load** (uvicorn `--workers 2`, 150 requests, concurrency 16, mock provider, temp DB): 230.61 req/s, HTTP error rate 0/150 (0%), p50 61.77 ms, p95 131.42 ms, p99 168.85 ms, max 172.44 ms; endpoint p95: health 90.97 ms, dashboard 168.85 ms, journeys 168.05 ms, monitoring 115.68 ms, trains 110.40 ms.
- **Notification reliability:** tests cover delay escalation, connection-risk escalation, recovery and re-entry, alternative recommendation alerts/dedupe, duplicate prevention, and multi-passenger isolation; delivery channels remain in-app plus logging-only mock email/SMS adapters.
- **Backup/restore validation:** `pg_dump --clean --if-exists` of the real local DB restored into separate temporary DB `fogmode_phase9_restore_final` (1312 lines, exit 0). Counts restored: users 1, stations 10, trains 10, train stops 30, journeys 5, journey legs 9, connection analyses 8, alternative recommendations 8, notifications 13, status snapshots 4, quota months 1, request logs 5, cache entries 4; `alembic_version=e1f2a3b4c5d6`, `alembic check` no drift. All 11 orphan/FK checks returned 0. Quota consistency: `used=5 = 3 schedule + 2 live + 0 other = 5 logs`; failed logs 0; header remaining 491.
- **Scheduler recovery after restart (restored temp DB, mock provider):** expired dead-worker lease taken over by `restart-worker-1` (cycle completed, lease cleared, no error); a live lease blocked another worker (`skipped_locked=true`); after expiry, `restart-worker-2` acquired and completed a cycle (lease cleared).

### Phase 9 regression results

| Check | Result |
| --- | --- |
| Backend pytest | **123 passed**, 0 failed, 1 Starlette/httpx deprecation warning |
| Backend Ruff (`app`, `tests`, `scripts/phase9_load_test.py`) | **All checks passed** |
| Frontend Vitest | **34 passed** across 7 files |
| Frontend ESLint | **Exit 0** |
| Frontend TypeScript (`npx tsc --noEmit`) | **Exit 0** |
| Frontend production build | **Succeeded** (16 app routes + `/_not-found`) |
| Playwright E2E (production build, fresh seeded DB, desktop + mobile) | **11 passed** (9 desktop + 2 mobile) in **8.3s** |
| Alembic `upgrade head` + `check` (fresh temporary DB) | **Passed**; “No new upgrade operations detected” |

### Remaining production blockers

- **Live quota:** 491/500 requests remain for December 2026; no paid RailRadar plan or sustained live polling soak test exists. Live fields remain provider-dependent.
- **External operations:** structured logs and diagnostics endpoints exist, but no log aggregation, external alert/paging sink, or scheduled encrypted off-host backup automation is configured. These are deployment responsibilities.
- **Messaging:** email/SMS adapters are logging-only mocks; no paid messaging provider is integrated.
- **Load scope:** local mocked multi-worker/API load only (not multi-host, long-duration, or injected network/DB fault soak testing).
- **Database scale:** quota/cache/lease/rate limiting share PostgreSQL; production sizing should include connection-pool and index monitoring.

---

## 10. Final Release Recommendation

**Approved for hackathon/local demonstration and controlled staging.** Public production requires `APP_ENV=production`, HTTPS/TLS, production secrets, operational monitoring/backups, and a quota plan appropriate for live RailRadar usage.
