# Architecture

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
- **Presentation helpers** (`lib/risk.ts`, `lib/format.ts`) keep verdict labels, colours and
  timezone-safe formatting consistent across pages.
- **Proxy** — `app/api/[...path]/route.ts` forwards `/api/*` to `BACKEND_INTERNAL_URL` at request
  time so the browser talks to one origin and container deployments can set the backend host at
  runtime. `next.config.ts` sets `allowedDevOrigins` to permit both `localhost` and `127.0.0.1` in
  development.

### API (`backend/app/api/`)

- Thin routers validate input with Pydantic and delegate to services.
- `deps.py` resolves the single demo user. Authentication is intentionally absent; replacing this
  dependency is the only integration point a real auth layer needs.
- `serializers.py` turns ORM graphs into response dictionaries, including risk evidence and
  alternatives.
- Errors use one envelope (`app/core/errors.py`) with a stable code, human message and optional
  details.

### Services (`backend/app/services/`)

| Module | Responsibility |
| --- | --- |
| `journeys.py` | Validate legs, resolve timetables into dated legs, create/update/delete, demo user |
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

## Provider abstraction

`TrainDataProvider` defines stations, timetables, running status, transfers and provider health.
`build_provider()` selects the implementation from `TRAIN_DATA_PROVIDER`; unknown names fall back to
the mock with a warning. A live integration implements the same interface without touching routers,
the risk engine or the UI.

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
| Single demo user | Keeps the hackathon build focused; auth is explicitly out of scope |
| Append-only analyses | Shows how risk evolved and supports deduplicated alerts |
| Alternatives only on `HIGH_RISK` / `MISSED` | Avoids noisy, unnecessary searches |
| 12-hour alternative horizon | Covers same-day recovery without inventing next-day inventory |
| Mock provider + simulation controls | Deterministic demos without external dependencies |
| Server-side proxy | Avoids CORS in the browser and hides the internal backend URL |
