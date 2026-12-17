# Development guide

## Prerequisites

| Tool | Version |
| --- | --- |
| Docker | any recent, with Compose v2 |
| Python | 3.12 |
| `uv` | latest (creates the venv and installs the backend) |
| Node.js | 20 or newer |
| npm | bundled with Node |

Playwright needs Chromium: `cd frontend && npx playwright install chromium`.

## Setup

```bash
cp .env.example .env
cp .env.example frontend/.env.local

make db-up      # PostgreSQL 16 in Docker
make setup      # backend venv + editable install, frontend npm install
make migrate    # Alembic
make seed       # demo stations, trains, journeys
```

`.env` is read by the backend. `frontend/.env.local` supplies
`NEXT_PUBLIC_API_BASE_URL=/api/v1` and the server-side proxy target. Neither file is committed.

## Running locally

```bash
make backend    # FastAPI with reload on :8000
make frontend   # Next.js dev server on :3000
```

Useful URLs:

- App: <http://localhost:3000>
- Demo lab: <http://localhost:3000/demo>
- API docs: <http://localhost:8000/docs>
- Health: <http://localhost:8000/api/v1/health>

`./scripts/start-local.sh` automates database start, migration, seeding and both dev servers.
`./scripts/check.sh` runs the full verification suite.

Use `localhost:3000`, not `127.0.0.1:3000`, for Playwright and manual testing. Next 16 blocks
cross-origin dev requests from the alternate host; `allowedDevOrigins` covers both but the proxy and
cookies behave most predictably on one canonical host.

## Demo walkthrough

1. Open `/demo` and press **Run all scenarios**. This re-injects fresh, simulated statuses for all
   four journeys so the cards read **matches** (A safe, B caution, C high risk, D missed).
2. Open the scenario C card → **Journey** to inspect leg timelines, buffer arithmetic and
   **Why this result?**; the alternatives block lists provider-sourced recovery trains.
3. Press **+75 min** on a safe journey detail to see risk recompute and alerts appear.
4. In `/demo`, use **Inject stale status (35 min old)** to see the `UNKNOWN` verdict and stale-data
   alert. Staleness is measured against `RISK_STALE_DATA_SECONDS` (default 900 s).
5. Open `/notifications` to confirm one alert per event; re-applying the same scenario does not
   duplicate it.
6. `/settings` demonstrates preference persistence for the single demo passenger.

Seeded observations age out after 15 minutes. That is intentional: the risk engine refuses to
present old data as fact. Re-run **Run all scenarios** (or `make seed`) before showing the
four-verdict walkthrough. The demo lab shows a note about this.

## Configuration

All values are environment-driven (`backend/app/core/config.py`). The important ones:

| Variable | Default | Notes |
| --- | --- | --- |
| `APP_ENV` | `development` | `production` disables simulation endpoints |
| `DATABASE_URL` | local Postgres | SQLAlchemy URL |
| `TEST_DATABASE_URL` | `fogmode_test` | Used by the Pytest fixtures |
| `TRAIN_DATA_PROVIDER` | `mock` | `"mock"` (default) or `"railradar"` (live); unknown values fall back to mock |
| `RAILRADAR_API_KEY` | empty | Required when `TRAIN_DATA_PROVIDER=railradar`; obtain from <https://railradar.in/docs> |
| `RAILRADAR_BASE_URL` | `https://api.railradar.in` | Must use HTTPS |
| `RAILRADAR_MONTHLY_REQUEST_LIMIT` | `500` | Free-tier monthly request budget (30 req/min) |
| `RAILRADAR_EMERGENCY_RESERVE` | `25` | Monthly requests reserved for active journeys (non-essential lookups blocked when remaining reaches reserve) |
| `MONITORING_SCHEDULER_ENABLED` | `true` | Enables automatic FastAPI lifespan background monitoring (disabled in `APP_ENV=test`) |
| `MONITORING_CYCLE_INTERVAL_SECONDS` | `300` | Seconds between background monitoring cycles |
| `MONITORING_FAR_INTERCHANGE_HOURS` | `6.0` | Threshold for far-interchange adaptive polling |
| `MONITORING_FAR_POLL_INTERVAL_SECONDS` | `3600` | Poll interval for journeys further than `MONITORING_FAR_INTERCHANGE_HOURS` from interchange |
| `RAILRADAR_POLL_INTERVAL_SECONDS` | `900` | Live-status cache TTL (seconds) |
| `RAILRADAR_FALLBACK_TO_MOCK` | `false` | When `true`, falls back to clearly labelled simulated data if RailRadar fails and no live observation is retained |
| `RISK_*` | see [RISK_ENGINE.md](RISK_ENGINE.md) | Buffer, cutoff and freshness thresholds |
| `RATE_LIMIT_PER_MINUTE` | 240 | Per-client middleware limit |
| `BACKEND_INTERNAL_URL` | `http://127.0.0.1:8000` | Runtime Next.js API proxy target |

## Testing

### Backend

```bash
cd backend
.venv/bin/python -m pytest -q -p no:logging
.venv/bin/python -m ruff check app tests
```

Tests use the isolated `fogmode_test` database. Fixtures recreate the schema and seed each test
session; no production or demo data is touched.

Coverage by file:

- `test_risk_engine.py` — every verdict, thresholds, staleness, unknown transfer, midnight.
- `test_alternatives.py` — ranking, dedupe, exclusions, horizon, no-invention.
- `test_notifications.py` — dedupe, risk transitions, delay/stale/alternative alerts.
- `test_train_data_provider.py` — timetables, statuses, transfer estimates, provider health.
- `test_railradar.py` — mocked RailRadar client, quota/cache manager, error handling, and fallback.
- `test_monitoring_lifecycle.py` — monitoring lifecycle, quota-aware scheduler, risk & notification transitions.
- `test_persistent_quota.py` — PostgreSQL atomic quota reservation, multi-worker sharing, monthly rollover, emergency reserve, failed requests, and fail-closed DB errors.
- `test_background_scheduler.py` — background scheduler lifespan, DB lease locking across workers, adaptive far-interchange polling, provider failure recovery, and diagnostics.
- `test_hardening.py` — shared PostgreSQL cache across workers, graceful cycle interruption, production `force=true` gate, secret non-exposure, and SQLi parameterization.
- `test_auth.py` — registration, duplicate email, Argon2id login, JWT expiry, refresh token rotation & reuse revocation, logout, RBAC, IDOR, and distributed rate limiting.
- `test_phase8_train.py` — `/trains` API contract, RailRadar normalization, unknown/cancelled handling, planner feasibility, alternatives, notification dedupe.
- `test_phase9_reliability.py` — quota/cache metrics, last provider update, readiness/health degradation, lease loss, concurrent worker lease/cache/quota coordination, multi-passenger notification isolation, alternative alerts, and unavailable-vs-simulated provenance.
- `test_api.py` — journey CRUD, dashboards, risk/alternatives endpoints, simulation, settings.
- `test_database.py` — schema constraints and relationships.

All automated backend tests use mocked provider transports and consume no real RailRadar quota.

### Mocked load benchmark

`backend/scripts/phase9_load_test.py` simulates multiple concurrent monitoring workers against a
migrated temporary database, then optionally sends concurrent HTTP requests to a running multi-worker
API. It uses only `httpx.MockTransport` for RailRadar and never consumes live quota:

```bash
cd backend
DATABASE_URL="postgresql+psycopg://fogmode:fogmode@localhost:5432/fogmode_load" \
  TRAIN_DATA_PROVIDER=mock RAILRADAR_API_KEY= MONITORING_SCHEDULER_ENABLED=false \
  .venv/bin/python scripts/phase9_load_test.py \
  --workers 6 --journeys 12 --rounds 3 --api-url http://127.0.0.1:18031
```

### Frontend

```bash
cd frontend
npm test          # Vitest + Testing Library
npm run lint      # ESLint
npx tsc --noEmit  # Type check
npm run build     # Production build
```

Vitest covers verdict labels, risk ranking, formatting, the risk badge/meter, connection evidence
and UI primitives.

### End-to-end

With PostgreSQL seeded and both servers running:

```bash
cd frontend
npx playwright test
```

Projects: `chromium` (desktop) and `mobile` (iPhone 13 viewport; Chromium engine so only one browser
download is needed). `reuseExistingServer` is enabled, and the config can start both dev servers if
they are not already running.

Specs:

- `e2e/core.spec.ts` — landing → dashboard, risk board, alternatives, planner → delay → recovery,
  demo scenarios, settings persistence.
- `e2e/mobile.mobile.spec.ts` — mobile drawer navigation and key screens.

## Test results

Recorded on the development machine for the current revision:

| Suite | Command | Result |
| --- | --- | --- |
| Backend | `.venv/bin/python -m pytest -q -p no:logging` | **123 passed**, 1 Starlette/httpx deprecation warning |
| Backend lint | `.venv/bin/python -m ruff check app tests scripts/phase9_load_test.py` | **All checks passed** |
| Frontend unit | `npx vitest run` | **34 passed** (7 files) |
| Frontend lint | `npm run lint` | **Exit 0** |
| Type check | `npx tsc --noEmit` | **Exit 0** |
| Production build | `npm run build` | **Success**, 16 app routes + `/_not-found` |
| End-to-end | `npx playwright test` (production build, fresh seeded DB, ports `18021`/`13021`) | **11 passed** (9 desktop + 2 mobile) |
| Migrations | `alembic upgrade head` + `alembic check` on fresh temporary DB | **Passed** (`e1f2a3b4c5d6`, no drift) |

Playwright results depend on the seeded demo data. Re-run `make seed` (or **Run all scenarios**)
if the recorded dates or freshness have expired.

## Container images

The frontend proxies `/api/*` through the runtime route `frontend/app/api/[...path]/route.ts`.
`BACKEND_INTERNAL_URL` is read per request, so it can be changed when a container starts without
rebuilding the image.

### Compose (PostgreSQL + API + web)

The local Compose file keeps PostgreSQL in the default profile and puts the API and web services
in the `app` profile:

```bash
docker compose -f infrastructure/local/docker-compose.yml --profile app up -d --build
docker compose -f infrastructure/local/docker-compose.yml --profile app exec api python -m app.db.seed
```

The API container applies Alembic migrations at startup. The web container receives
`BACKEND_INTERNAL_URL=http://api:8000` from Compose. Host ports can be changed with `API_PORT` and
`WEB_PORT`, and `DOCKER_DATABASE_URL` overrides the API database URL.

### Standalone images

```bash
docker build -t fogmode-api:local backend
docker build -t fogmode-web:local frontend
```

Run the API with `DATABASE_URL` pointing at the PostgreSQL host and apply migrations first
(`alembic upgrade head`). Run the web image with `BACKEND_INTERNAL_URL=http://<api-host>:8000`
pointing at the API container on the same Docker network; the value is read at runtime, not baked
into the build. The API must be reachable from the web container, not from the web container's
`localhost`.

## Monitoring worker and scheduler

The FastAPI lifespan runs `BackgroundMonitoringScheduler` when
`MONITORING_SCHEDULER_ENABLED=true` and `APP_ENV` is not `test`. It uses the PostgreSQL lease in
`monitoring_scheduler_state`, renews the lease between journeys, stops cleanly during shutdown, and
retries sooner when another worker holds the lease. The optional CLI worker uses the same lease,
quota, adaptive polling, and cache path; do not run it as an independent polling loop:

```bash
cd backend
.venv/bin/python -m app.workers.monitor --once
.venv/bin/python -m app.workers.monitor --interval 120
```

Monitoring cycle logs are structured JSON with a correlation ID (`cycle_id` also appears as
`request_id` for cycle-scoped logs), `worker_id`, `eligible`, `checked`, `skipped`,
`stopped_quota`, `lease_lost`, and `errors`. No API key is logged.

## Observability and production operations

### Diagnostics (no credentials)

- `GET /api/v1/health` — service/database/provider status; returns `degraded` safely if the database or provider health lookup fails.
- `GET /api/v1/ready` — readiness probe; returns `503` with `{"status":"not_ready","database":"unavailable"}` when PostgreSQL is unreachable.
- `GET /api/v1/health/provider` and `GET /api/v1/providers/health` — provider health and quota/cache details.
- `GET /api/v1/monitoring/status` — passenger-scoped monitoring counts plus scheduler diagnostics and quota/cache snapshot.
- `GET /api/v1/admin/monitoring` — admin-only system-wide monitoring counts and scheduler diagnostics.

Quota/cache diagnostics expose monthly used/limit/remaining, per-minute limit/remaining,
schedule/live/other/failed request counts, cache hits/misses/shared hits/hit rate, entry counts,
`last_successful_provider_update_at`, `last_cache_update_at`, recent attempts, last cycle start/
completion/next time, lease state, last eligible/checked/skipped counts, `stopped_quota`, and
`last_error`. Cache hit/miss counters are per process; the schedule/live cache itself is shared in
PostgreSQL. `last_successful_provider_update_at` is the last successful provider HTTP response,
not the train's source telemetry time.

### Scheduler recovery and provider/database outages

- **Lease expiration / crash restart:** leases are time-bounded (`lease_seconds`, default 120s). A
  restarted worker takes over after expiry and retries a locked cycle after at most 5 seconds.
- **Lease loss:** if renewal fails or ownership changes mid-cycle, the cycle stops before the next
  journey and the old worker does not overwrite the new owner's scheduler state.
- **Provider outage:** no live observation is invented. RailRadar falls back to the retained
  last-known observation (aged by its source timestamp, so it becomes stale/`UNKNOWN`), or
  `UNKNOWN`/`unavailable` when no observation exists. `RAILRADAR_FALLBACK_TO_MOCK=true` is
  explicit, labelled simulated fallback only.
- **Quota/database outage:** quota reservation fails closed if PostgreSQL cannot verify quota;
  monitoring stops with `stopped_quota` and never exceeds the configured monthly/per-minute limit.
- **Graceful shutdown:** the FastAPI lifespan ends the scheduler task; `should_stop` is checked
  between journeys and the lease is released on clean exit.

### PostgreSQL backup and restoration procedure

Use `pg_dump` with `--clean --if-exists` (or a custom-format dump for production):

```bash
# Backup (run from the host or container; store encrypted off-host)
docker exec fogmode-postgres sh -c \
  'pg_dump -U fogmode -d fogmode --format=custom --no-owner' > fogmode-$(date +%Y%m%d%H%M).dump

# Restore into a NEW verified database (do not overwrite live data without a change window)
docker exec fogmode-postgres createdb -U fogmode fogmode_restore
cat fogmode-YYYYMMDDHHMM.dump | docker exec -i fogmode-postgres \
  pg_restore -U fogmode -d fogmode_restore --clean --if-exists --no-owner

# Verify schema revision and data before cutover
docker exec fogmode-postgres psql -U fogmode -d fogmode_restore -c 'SELECT version_num FROM alembic_version;'
# Start the API against fogmode_restore and check /api/v1/ready and /api/v1/health
```

Tested on a temporary database with plain SQL (`pg_dump --clean --if-exists` → `psql -v ON_ERROR_STOP=1`):
10 stations, 10 trains, 5 journeys, quota and cache rows restored; `alembic check` reported no drift.
PostgreSQL quota rows and the shared cache are restored with the database; in-memory counters reset
on process restart. After restore, keep the scheduler disabled until health and quota diagnostics
are verified.

### Live acceptance guardrails

Do not run live checks without a written budget. Before any real request: check
`RailRadarQuotaManager.snapshot()` (or `/api/v1/monitoring/status` when configured for RailRadar)
for monthly/per-minute headroom, confirm the API key is configured without printing it, inspect
cached schedule/live entries, set `max_retries=0`, and use the cache for risk/dashboard checks so no
additional provider calls occur. The Phase 9 acceptance planned and consumed 3 requests (monthly
usage `2 → 5`, remaining `491`).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `connection refused` on :5432 | `make db-up`; wait for the health check |
| `station/train not found` after adding data | Re-run `make seed` |
| Demo scenarios show `Unverified` | Statuses older than 15 minutes; press **Run all scenarios** or re-seed |
| Frontend cannot reach API | Check the backend on :8000 and `BACKEND_INTERNAL_URL` in `frontend/.env.local` (or the web container environment) |
| HMR/hydration blocked from `127.0.0.1` | Use `http://localhost:3000` |
| Playwright asks for WebKit | The mobile project runs Chromium; install with `npx playwright install chromium` |
| Port already in use | Stop the old process or run `lsof -i :3000` / `lsof -i :8000` |
| `make setup` fails on `uv` | Install `uv` (`brew install uv` or the official installer) |

## Code conventions

- Backend: Python 3.12, Ruff (`E`, `F`, `I`, `UP`, `B`), line length 100. Keep engines free of HTTP
  and ORM imports except where orchestration explicitly requires them.
- Frontend: TypeScript strict, App Router, client components for data-driven pages, Tailwind utility
  classes with the shared `cn` helper, Lucide icons. Run `npm run lint` and `npx tsc --noEmit` before
  committing.
- Do not commit `.env`, `.env.local`, database URLs with credentials, Playwright reports or
  `node_modules`.

## Known limitations

- Passenger authentication and RBAC exist; production requires `APP_ENV=production`, a 32+ byte
  `AUTH_SECRET_KEY`, secure cookies, and HTTPS/TLS. Local development keeps demo fallback enabled.
- Live RailRadar data requires `TRAIN_DATA_PROVIDER=railradar` and a valid `RAILRADAR_API_KEY`;
  the default local configuration stays on the clearly labelled mock provider. Free-tier quota is
  500 requests/month (30/minute).
- Seat inventory and booking integration are out of scope. Missing provider fields remain
  `UNKNOWN`/omitted.
- Simulation controls are local-only and refuse to run under `APP_ENV=production`.
- Monitoring uses a PostgreSQL lease and cache (no Redis/Celery). Cache hit/miss counters are
  per-process; quota counts, cache entries, and scheduler state are persistent.
- Email/SMS delivery adapters are logging-only mocks; no paid messaging gateway is configured.
- Operational alerts are exposed through structured JSON logs and health/diagnostics endpoints;
  wiring to an external alert sink (PagerDuty/Slack/etc.) is deployment-specific and not included.
- The Phase 9 load benchmark is local and mocked; it is not an internet-scale or multi-host load
  test.
