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
| `TRAIN_DATA_PROVIDER` | `mock` | Unknown values fall back to the mock with a warning |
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
- `test_api.py` — journey CRUD, dashboards, risk/alternatives endpoints, simulation, settings.
- `test_database.py` — schema constraints and relationships.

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
| Backend | `.venv/bin/python -m pytest -q -p no:logging` | **54 passed** |
| Backend lint | `ruff check app tests` | **All checks passed** |
| Frontend unit | `npm test` | **24 passed** (6 files) |
| Frontend lint | `npm run lint` | **Clean** |
| Type check | `npx tsc --noEmit` | **Clean** |
| Production build | `npm run build` | **Success**, 13 routes |
| End-to-end | `npx playwright test` | **5 passed** (4 desktop + 1 mobile) |
| Container images | `docker build backend` / `docker build frontend` | **Both built** |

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

## Monitoring worker

The worker refreshes every active journey without Redis or Celery:

```bash
cd backend
.venv/bin/python -m app.workers.monitor --once
.venv/bin/python -m app.workers.monitor --interval 120
```

It writes analyses and deduplicated notifications. Refreshes still read the current provider
observation; the mock only creates a new observation when a delay or stale status is injected.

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

- No authentication or multi-user support; the demo passenger is resolved in `api/deps.py`.
- No live train data, seat inventory or booking integration.
- Simulation controls are local-only and refuse to run under `APP_ENV=production`.
- The monitoring worker is a local loop (`python -m app.workers.monitor`); there is no distributed
  scheduler or queue. API requests trigger refreshes in this build.
