# Architecture

## Release data flow

```mermaid
flowchart TD
    UI[Next.js passenger interface] --> API[FastAPI]
    API --> P[Transfer profile]
    API --> T[Train observations]
    P --> R[Risk calculation]
    T --> R
    R --> A[Rank alternatives]
    A --> C[Passenger confirmation]
    C --> D[(PostgreSQL)]
    D --> B[Boarding and alert state]
    API --> Q[Companion tools]
    Q --> D
    E[EventBridge] --> L[Lambda]
    L --> M[Signed monitoring request]
    M --> R
    R --> O[Notification outbox]
    O --> L
    L --> S[SNS]
    L --> F[Failure queue]
```

The local scheduler and AWS scheduling are alternative execution modes. Use one scheduler at a time. The companion proposes a replan through validated actions. The passenger must confirm it. The boarding view uses a simulated layout and has a 2D alternative.


## Overview

Fog Mode is a monorepo with a Next.js client, a FastAPI service, PostgreSQL, and a local-only
simulation layer. The risk, alternatives and notification engines are plain Python modules; they do
not depend on FastAPI, SQLAlchemy or the provider implementation beyond narrow data objects.

```text
┌──────────────────────────────┐        ┌──────────────────────────────────────┐
│ Next.js App Router           │  HTTP  │ FastAPI                              │
│  client pages + SWR          │ ─────▶ │  /api/v1 routers                     │
│  /api proxy via rewrites     │        │    ├── serializers                   │
└──────────────────────────────┘        │    └── services                      │
                                        │         ├── journeys / monitor       │
                                        │         ├── risk_engine (pure)       │
                                        │         ├── alternatives (pure-ish)  │
                                        │         ├── notifications            │
                                        │         └── train_data provider      │
                                        └───────────────┬──────────────────────┘
                                                        │ SQLAlchemy
                                                ┌───────▼───────┐
                                                │ PostgreSQL 16 │
                                                └───────────────┘
```

## Layers

### Frontend (`frontend/`)

- **App Router pages** under `app/`. The marketing page is static; application pages are client
  components that fetch through SWR so the UI always reflects backend state.
- **`AppShell`** owns the sidebar, mobile drawer, global "refresh all" action and shared
  dashboard query.
- **`services/api.ts`** is the single typed API client. `lib/api.ts` resolves the base URL and
  normalises errors; `types/api.ts` mirrors response schemas.
- **Presentation helpers** (`lib/risk.ts`, `lib/format.ts`, `lib/train.ts`) keep verdict labels,
  leg status labels, journey delay/source labels, colours and timezone-safe formatting consistent
  across pages. `lib/train.ts` guarantees UNKNOWN/stale/cancelled legs are never shown as On time,
  and distinguishes simulated, live and mixed journeys.
- **Proxy** — `app/api/[...path]/route.ts` forwards `/api/*` to `BACKEND_INTERNAL_URL` at request
  time so the browser talks to one origin and container deployments can set the backend host at
  runtime. `next.config.ts` sets `allowedDevOrigins` to permit both `localhost` and `127.0.0.1` in
  development.

### API (`backend/app/api/`)

- Thin routers validate input with Pydantic and delegate to services.
- `deps.py` resolves the authenticated user from the HttpOnly access token (or Bearer token) and
  enforces passenger/admin roles. In `APP_ENV=production` the demo fallback is disabled; local
  development may fall back to the seeded demo passenger. CSRF middleware protects cookie-authenticated
  writes and PostgreSQL-backed rate limiting is shared across workers.
- `serializers.py` turns ORM graphs into response dictionaries, including risk evidence and
  alternatives.
- Errors use one envelope (`app/core/errors.py`) with a stable code, human message and optional
  details.

### Services (`backend/app/services/`)

| Module | Responsibility |
| --- | --- |
| `journeys.py` | Validate legs, resolve timetables into dated legs (including live-provider trains not yet in the local catalogue), create/update/delete |
| `monitor.py` | Fetch status, run the risk engine, persist analyses + alternatives, trigger alerts |
| `risk_engine/engine.py` | Pure, deterministic connection assessment |
| `alternatives/engine.py` | Search provider timetables and rank recovery options |
| `notifications/service.py` | Deduplicated notification creation and channel adapters |
| `train_data/service.py` | Provider factory plus journey/leg orchestration |
| `train_data/mock.py` | Fictional timetable and simulation-backed running status |

The key boundary: **`risk_engine` never writes notifications**, and **`notifications` never
calculates risk**. `monitor.py` composes them so each can be tested independently.

### Data (`backend/app/models/`, `alembic/`)

PostgreSQL stores the fictional timetable, journey plans, status snapshots, append-only connection
analyses, alternative recommendations and notifications. See [DATABASE.md](DATABASE.md).

## Request flow: creating a journey

1. `POST /api/v1/journeys` validates the travel date and each leg.
2. `build_legs` resolves the provider timetable, checks the stations are served in order, verifies
   the connection is physically possible, and stores timezone-aware scheduled times.
3. `refresh_journey` reads the current simulated status for both legs, builds one
   `ConnectionRiskContext`, and calls the pure risk engine.
4. Each assessment is appended to `connection_analyses`. High-risk and missed assessments trigger an
   alternatives search; results are stored as `alternative_recommendations`.
5. The notification service compares the new state with the previous assessment and creates
   deduplicated alerts.
6. The response contains the journey detail and the number of notifications created.

Refreshes follow the same path, which is why the history of risk is visible rather than overwritten.
The one exception is update-with-new-legs, which removes old analyses because the connections
themselves changed.

## Request flow: refresh / simulation

```text
POST /simulation/journeys/{id}/delay
        │
        ├── replace the latest status snapshot for that train + service date
        ├── refresh_journey()  ──▶ risk engine ──▶ analyses
        │                         └▶ alternatives when risky
        └── notification dedupe ──▶ in-app alert
```

Simulation endpoints are registered with a dependency that rejects requests when
`APP_ENV=production`. They mutate only local simulated status.

## Determinism and explainability

- All risk inputs are explicit. No random values, wall-clock guesses or implicit zeros.
- Timezone-aware datetimes are required; missing critical values produce `UNKNOWN`.
- Every analysis persists its `inputs` and `breakdown`, including the formula, thresholds, buffer
  arithmetic and blocking reason.
- Re-running the same status and timetable produces the same verdict and score.

## Train intelligence & passenger workflow (Phase 8)

- **Live status normalization:** `RailRadarProvider._normalize_live` reads `currentLocation.code`,
  `stationCode`, nested/string station forms, names from location/last/next halt, per-stop delays,
  provider expected/actual arrival and provider-supplied platform. It never uses `meta.timestamp`
  as source telemetry time: `source_updated_at` comes only from explicit source timestamps, while
  `fetched_at` records the request time. Missing delay, missing source time or missing status maps to
  `UNKNOWN` with `delay_minutes = null`, and stale telemetry is aged from source time.
- **Status projection:** `leg_out` and `trains.py::train_status` expose provider metadata without
  inventing values. `_stop_dicts` returns `null` estimates/delays for unknown or cancelled statuses
  and exposes live expected/actual arrivals only when supplied.
- **Journey resolution & feasibility:** `build_legs` resolves provider timetables first for live
  trains absent from the local catalogue and persists the actual train/stations for foreign keys
  (`ensure_timetable_train`). The planner disables infeasible connecting trains, clears them when
  the first leg changes, blocks submission and shows a clear message; backend schema validation is
  applied to create and update paths.
- **Risk/journey summaries:** single-leg unknown/stale/cancelled journeys are `UNKNOWN` (never
  `SAFE`), mixed live/simulated sources are labelled Mixed, and `GET /journeys/{id}/risk` derives
  source metadata from stored analysis inputs.
- **Monitoring & alerts:** live snapshots skip unknown/cancelled observations; delay alerts dedupe
  on the observation timestamp so re-escalation after recovery is delivered; alternative alerts
  dedupe across analysis rows on journey/connection/train/service date; live alternatives persist
  resolved train rows.

## Provider abstraction

`TrainDataProvider` defines stations, timetables, running status, transfers and provider health.
`build_provider()` selects the implementation from `TRAIN_DATA_PROVIDER`:
- `mock` (default): `MockTrainDataProvider` generates local, clearly labelled simulated schedules and running status without external network calls.
- `railradar`: `RailRadarProvider` fetches live schedules (`GET /v1/trains/{number}`) and live running status (`GET /v1/trains/{number}/live?date=YYYY-MM-DD`) from `https://api.railradar.in` via `RailRadarClient` and `RailRadarQuotaManager`. It requires `RAILRADAR_API_KEY`, caches schedules (24h default) separately from live status (900s default), tracks `fetched_at` separately from `source_updated_at`, and falls back to `UNKNOWN` (or optional explicitly configured `RAILRADAR_FALLBACK_TO_MOCK=true`, labelled `simulated`) when unavailable.
Unknown provider names fall back to the mock with a warning.

## Monitoring lifecycle & quota-aware scheduler

Journeys start in `not_monitored` and transition explicitly via `activate`, `pause`, `resume`, and `stop` (plus automatic `disrupted` on `HIGH_RISK`/`MISSED` and `completed` once all legs arrive). `run_monitoring_cycle()` (`app/services/monitoring_scheduler.py`) prioritizes journeys approaching their interchange, enforces `RAILRADAR_POLL_INTERVAL_SECONDS`, prevents duplicate in-flight refreshes, and stops immediately when `RailRadarQuotaManager` quota is exhausted.

Persistent RailRadar quota accounting (`railradar_quota_months` and `railradar_request_logs`) uses PostgreSQL row-level locking (`SELECT ... FOR UPDATE`) to atomically reserve slots across concurrent requests and multiple backend workers, tracks schedule vs. live vs. lookup/other and failed requests separately, preserves historical monthly records across rollover, enforces `RAILRADAR_EMERGENCY_RESERVE`, and fails closed if database verification is unavailable.

`BackgroundMonitoringScheduler` (`app/services/monitoring_scheduler.py`) starts and stops cleanly with the FastAPI lifespan (`MONITORING_SCHEDULER_ENABLED`, disabled automatically when `APP_ENV=test`). Each cycle acquires and renews a PostgreSQL lease lock in `monitoring_scheduler_state` so multiple backend workers never run overlapping cycles, throttles journeys more than `MONITORING_FAR_INTERCHANGE_HOURS` (6h) from their interchange using `MONITORING_FAR_POLL_INTERVAL_SECONDS` (3600s), checks `should_stop()` between journeys for graceful shutdown, and catches transient errors without terminating the loop. Schedule, live-status, and last-known-live observations are shared across workers via `railradar_cache_entries` in PostgreSQL (since Redis is not configured in the local stack).

## Authentication, RBAC & Distributed Rate Limiting

- **Password hashing & JWT:** `app/core/security.py` uses `pwdlib` (Argon2id) and `PyJWT` (HS256, 15-minute access tokens). Refresh tokens (`refresh_tokens` table) are opaque random secrets stored as SHA-256 hashes with family-based rotation and reuse revocation.
- **Role-based access control:** Users carry `passenger` or `admin` roles (`UserRole`). `get_current_user` enforces authenticated tokens in `APP_ENV=production` (never falling back to the demo user); `require_roles(UserRole.ADMIN)` protects `/api/v1/admin/*`.
- **Distributed rate limiting:** `RateLimitMiddleware` (`app/core/rate_limit.py`) increments atomic PostgreSQL buckets (`rate_limit_buckets`) with separate limits for auth routes (`AUTH_RATE_LIMIT_PER_MINUTE=20`) and general API routes (`RATE_LIMIT_PER_MINUTE=240`).

The mock stores explicit status snapshots only when a delay or stale state is injected. When no
snapshot exists it returns a freshly captured, clearly simulated on-time baseline at read time.
Persisting baselines at journey-creation time was deliberately removed: it made every later journey
inherit an arbitrarily old observation and appear `UNKNOWN` for no real reason. Freshness now ages
only for real observations (including deliberately stale ones).

## Frontend state

- SWR keys are URL-like strings (`/dashboard/summary`, `/journeys/{id}`), so a global
  `mutate(key => typeof key === "string")` after a mutation revalidates every screen.
- The demo lab and journey detail revalidate after simulation so risk, alternatives and
  notifications update together.
- Relative timestamps are rendered by the client-only `FreshnessFrom` component to avoid
  hydration mismatches and React purity lint violations.

## Trade-offs

| Choice | Why |
| --- | --- |
| Demo fallback in non-production | Keeps local demos frictionless while production requires authenticated passenger/admin sessions |
| Append-only analyses | Shows how risk evolved and supports deduplicated alerts |
| Alternatives only on `HIGH_RISK` / `MISSED` | Avoids noisy, unnecessary searches |
| 12-hour alternative horizon | Covers same-day recovery without inventing next-day inventory |
| Mock provider + simulation controls | Deterministic demos without external dependencies |
| Server-side proxy | Avoids CORS in the browser and hides the internal backend URL |

## Observability and reliability (Phase 9)

- **Quota/cache diagnostics:** `RailRadarQuotaManager.snapshot()` returns monthly used/limit/remaining, per-minute remaining, schedule/live/other/failed request counts, cache entry counts, cache hits/misses/shared hits/hit rate, `last_successful_provider_update_at`, `last_cache_update_at`, and recent attempts. No credential is returned. `RailRadarProvider.health()` maps the last successful provider update to `last_data_at`.
- **Scheduler diagnostics:** `monitoring_scheduler_state` stores the last cycle start/completion/next time, eligible/checked/skipped counts, `stopped_quota`, and `last_error`. `GET /api/v1/monitoring/status` (passenger-scoped) and `GET /api/v1/admin/monitoring` (admin-only) expose quota, scheduler lease state, and monitoring counts. Recent structured logs include `cycle_id`/`request_id`, worker, counts, and errors.
- **Cycle coordination:** background scheduling, CLI worker (`app.workers.monitor`), and API-triggered monitoring (`POST /api/v1/monitoring/run`, `/admin/monitoring/run`) all use `run_locked_monitoring_cycle` and the PostgreSQL lease. If lease renewal fails or ownership changes, the cycle stops before the next journey; the old owner cannot overwrite the new owner's scheduler state. A worker that finds a held lease retries after at most 5 seconds.
- **Failure behavior:** missing live status is labelled `unavailable` (never simulated) when a live provider is configured; retained live observations age to stale/`UNKNOWN`; provider failures do not invent data; quota/database failures fail closed; `/api/v1/ready` returns `503` when PostgreSQL is down and `/api/v1/health` returns a safe degraded response.
- **Validation tooling:** `backend/tests/test_phase9_reliability.py` covers metrics, readiness/health degradation, lease loss, concurrent worker lease/cache/quota coordination, notification isolation/dedupe/alternative alerts, and provenance. `backend/scripts/phase9_load_test.py` runs a mocked-provider multi-worker benchmark plus optional multi-worker API load test without consuming real quota.
- **Live acceptance:** on 2026-12-17, exactly 3 budgeted RailRadar requests verified real schedule/status data (train 12951 live: delayed 14 min, BH → BRC) and one onward schedule (12952). A cache-only temp-database API check (0 additional provider calls) confirmed risk endpoint and dashboard agreement and truthful `mixed`/`unavailable` provenance.

## AWS monitoring integration (Phase 10B)

- **EventBridge → Lambda → internal endpoint:** `infrastructure/aws/template.yaml` defines a configurable scheduled EventBridge rule, a Lambda invoker, an SNS topic, an SQS dead-letter queue, a Secrets Manager secret reference, and least-privilege IAM. The Lambda handler is in `infrastructure/aws/lambda/handler.py`.
- **Internal boundary:** `POST /api/v1/internal/monitoring/run` requires `X-FogMode-Timestamp`, `X-FogMode-Event-Id`, and an HMAC-SHA256 signature over timestamp, event id, and raw body. It stores event ids in `aws_monitoring_events` for replay and duplicate protection, then calls the existing `run_locked_monitoring_cycle()` with `force=False`. It does not reuse passenger JWTs or admin credentials.
- **SNS delivery ownership:** Lambda is the only SNS publisher. `NotificationService` keeps the local logging email/SMS adapters and, when `SNS_OUTBOX_ENABLED=true`, writes a pending `notification_delivery_outbox` row in the same transaction as the deduplicated notification. It never calls SNS directly.
- **Durable outbox:** The internal monitoring endpoint claims pending/retryable outbox rows with `FOR UPDATE SKIP LOCKED`, a lease, and a claim token, and returns them as `delivery_batch` on both first and duplicate completed events. Lambda publishes each item to SNS without passenger PII and acknowledges delivered/failed results through the HMAC-protected `POST /api/v1/internal/notifications/delivery` endpoint. Acknowledgements apply only with the matching claim token, so stale or concurrent retries cannot mark a row delivered. SNS failure raises a retryable Lambda error; delivery is safe at-least-once with deduplication, not exactly-once.
- **Admin recovery:** Admin-only `GET /api/v1/admin/notifications/outbox` inspects delivery rows, and `POST /api/v1/admin/notifications/outbox/requeue` requeues explicitly selected failed rows only. Delivered rows are never requeued. Each requeue writes a persistent `admin_audit_logs` record.
- **Preserved behavior:** PostgreSQL remains the data store; the existing lease, adaptive polling, quota manager, risk engine, alternatives, and notification lifecycle are reused. See `docs/PHASE_10B_AWS_INTEGRATION_REPORT.md` for delivery details and `docs/PHASE_10C_FINAL_READINESS_REPORT.md` plus `docs/DEPLOYMENT_CHECKLIST.md` for pre-deployment requirements and checks.

## Personalised connection intelligence (M2)

- **Profiles:** `transfer_profiles` stores passenger-defined walking requirement, boarding allowance,
  safety buffer, traveller description, planning flags and notes. One default per passenger is
  enforced by a partial unique index. `journeys.transfer_profile_id` optionally assigns a profile;
  without an assignment the passenger's default profile applies, otherwise the legacy provider
  estimate + saved safety preference.
- **Resolution:** `services/personalisation.py::resolve_requirements()` resolves the three inputs and
  records each origin. A profile walking value replaces the provider estimate and is never added to
  it, preventing double counting. Flags only add planning tips; they never infer mobility or change
  the numbers.
- **Engine:** `ConnectionRiskContext.personalisation` carries that metadata into `breakdown`.
  `evaluate_connection` keeps the deterministic formula and adds personalised required time,
  remaining margin and delay-tolerance fields. No new risk heuristic is introduced.
- **Monitoring:** `TrainDataService.build_connection_context()` applies the effective profile for a
  journey; stored analysis `breakdown`/`inputs` retain the profile explanation for audit. Editing or
  deleting a profile refreshes affected journeys with `notify=False` to avoid notification noise;
  explicit assignment (`PUT /journeys/{id}/transfer-profile`) refreshes through the normal path.
- **API:** `/api/v1/transfer-profiles` CRUD + `/default`; `/api/v1/journeys/{id}/transfer-profile`
  assign/clear; `/api/v1/connections/compare` runs the same connection through the real engine for
  two or more passenger profiles. Ownership checks return `404` for other passengers' profiles.
- **Frontend:** `/profiles` manages profiles and renders the signature comparison; journey detail
  embeds a profile selector; connection cards show available time, personalised required time,
  remaining margin, extra delay tolerance, value origins, freshness and provenance.
- **Seed:** two editable demo profiles (Passenger A 12 min walking; Passenger B 30 min walking with
  heavy luggage). Neither is default.
