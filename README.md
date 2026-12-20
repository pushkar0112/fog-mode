# Fog Mode

**Travel beyond uncertainty.**

![Signature dashboard](docs/m9-screens/-dashboard-1366-dark.png)

[M9 design system](docs/M9_DESIGN_SYSTEM.md) · [Visual review](docs/M9_VISUAL_ACCEPTANCE.md)

**Winter Midnight release** · [Windows quick start](WINDOWS.md) · [Release checks](docs/RELEASE.md) · [Screens](docs/release-evidence/) · [AWS setup](docs/AWS_SETUP_GUIDE.md)

Open **Demo Lab** and switch from **On time** to **+45 min**. Both passengers have 45 minutes to change trains. One has 15 minutes spare and the other is three minutes short. The comparison leaves saved trips unchanged. Use **Run all scenarios** to update the four simulated journeys, then open **View rescue options** on Scenario C. Choose **Plan a journey**, load the demo route and simulate a delay. Simple mode reduces dashboard details. The sun button switches to light mode. Both preferences stay on this device.


**Know before the connection disappears.**

Fog Mode is a local, fully simulated train-connection risk monitor. It watches a passenger's
multi-leg journey, calculates whether each transfer is still reachable, explains the maths, lists
provider-sourced recovery options, and raises deduplicated alerts when the situation changes.

> **Demo data notice.** Every station, train, timetable and delay in this repository is fictional
> and clearly labelled as simulated. The default demo uses no live railway feed and makes no ticket bookings. Do not use this build for real travel decisions.

![Fog Mode stack](https://img.shields.io/badge/stack-Next.js%20%2B%20FastAPI%20%2B%20PostgreSQL-0f172a)

## What it does

- **Five deterministic verdicts** — `SAFE`, `CAUTION`, `HIGH_RISK`, `MISSED`, `UNKNOWN`.
- **Explainable risk** — every analysis stores its inputs, formula, thresholds and reasons.
- **Honest unknowns** — missing transfer time or stale status is never treated as zero/on-time.
- **Real alternatives** — recovery trains come only from the provider timetable; availability is
  never invented.
- **Deduplicated notifications** — delay, risk change, alternative and stale-data alerts are
  generated once per meaningful event.
- **Four demo scenarios** — safe, caution, high-risk and missed connections, plus stale-data and
  custom-delay controls.
- **Personalised transfers (M2)** — reusable transfer profiles set walking requirement, boarding
  allowance and safety buffer once each.
- **Smart Boarding Navigator (M5)** — data-driven illustrative AC 3 Tier coach layout, coach/berth
  booking, 3D scene with reduced-motion and 2D fallback, explicit boarding confirmation that stops
  obsolete alerts.
- **Fog Companion (M6)** — contextual assistant over real backend tools with Bedrock (when configured)
  or deterministic fallback, English/Hindi/Telugu, validated UI actions and confirmation-gated replan. A profile walking value replaces the provider estimate, so
  two passengers on the same delayed train can receive different recommendations (for example
  Caution at +15 min margin vs High risk at −3 min). Every value's origin is shown.
- **Tests at every layer** — Pytest, Vitest/Testing Library and Playwright.

## Screens

| Route | Purpose |
| --- | --- |
| `/` | Editorial landing page and product explanation |
| `/dashboard` | Today's exposure, next departure, journeys and alerts |
| `/planner` | Build a one- or two-train journey and analyse it |
| `/journeys`, `/journeys/[id]` | Journey list and detail with legs, transfers, controls and the Fog Companion |
| `/journeys/[id]/boarding` | Smart Boarding Navigator: illustrative 3D train, coach/berth booking, boarding confirmation |
| `/journeys/[id]/risk` | Connection-by-connection risk evidence |
| `/profiles` | Personal transfer profiles, personalised requirements and the two-passenger comparison demo |
| `/risk` | Portfolio risk board grouped by severity |
| `/alternatives` | Recovery options for high-risk and missed connections |
| `/notifications` | Alert centre with read state |
| `/settings` | Demo passenger preferences |
| `/demo` | Scenario lab: A–D, custom delays and stale injection |
| `/flights` | Flight Mode 3D preview (work in progress / coming soon) |

## Flight Mode roadmap (Work in Progress)

`/flights` presents a minimal, full-screen 3D Coming Soon experience featuring a commercial passenger aircraft flying through a procedural sky and cloud environment (no live flight API, flight schedules, or flight risk scoring are active yet):

- **3D rendering technology:** React Three Fiber (`@react-three/fiber`) and `three` (`MIT` license).
- **Assets:** 100% procedural Three.js geometry for the aircraft, volumetric-style cloud clusters, and subtle particles—zero external `.glb` or texture downloads required.
- **Performance & fallbacks:** Lazy-loaded via `next/dynamic(..., { ssr: false })` so Three.js is excluded from the initial bundle and Train Mode pages; progressive quality tiers (`high` / `medium` / `low`), `visibilitychange` frame-loop pausing when the tab is hidden, `prefers-reduced-motion` support, and a static 2D fallback when WebGL is unavailable.

## Quick start

### Prerequisites

- Docker (for PostgreSQL 16)
- Python 3.12 and [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+ and npm

### One-time setup

```bash
cp .env.example .env
cp .env.example frontend/.env.local

make db-up          # PostgreSQL on localhost:5432
make setup          # Python venv + backend/frontend dependencies
make migrate        # Alembic schema
make seed           # 10 stations, 10 fictional trains, demo scenarios A–D
```

### Run

```bash
# Terminal 1
make backend        # http://localhost:8000  (docs at /docs)

# Terminal 2
make frontend       # http://localhost:3000
```

Or use the convenience script, which starts PostgreSQL, migrates, seeds and runs both servers:

```bash
./scripts/start-local.sh
```

Open <http://localhost:3000>. To walk through the demo, start at `/demo` and press
**Run all scenarios**.

### Verify

```bash
make test                 # Pytest + Vitest
make lint                 # Ruff + ESLint
cd frontend && npm run build
make e2e                  # Playwright (requires both servers + seeded DB)
```

Recorded results for this repository are in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#test-results).

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — layers, data flow and design decisions.
- [API reference](docs/API.md) — every endpoint, request shape and error style.
- [Database](docs/DATABASE.md) — schema, relationships and seed data.
- [Risk engine](docs/RISK_ENGINE.md) — formula, decision order and worked examples.
- [Development](docs/DEVELOPMENT.md) — setup, demo script, tests and troubleshooting.

## Repository layout

```text
backend/                 FastAPI, SQLAlchemy, Alembic, Pytest
  app/api/v1/            HTTP routers
  app/services/          risk, alternatives, notifications, train data, monitoring
  app/models/            SQLAlchemy schema
  app/db/seed.py         simulated demo data
  tests/                 unit + API integration tests
frontend/                Next.js App Router, Tailwind, SWR, Recharts
  app/                   routes
  components/            risk, journey, layout and UI primitives
  e2e/                   Playwright specs
infrastructure/local/    Docker Compose for PostgreSQL
scripts/                 local start and verification helpers
docs/                    architecture, API, database and risk documentation
```

## Demo scenarios

| Scenario | Delay | Expected verdict | What it shows |
| --- | --- | --- | --- |
| A | 0 min | Safe | Comfortable buffer |
| B | 45 min | Caution | Tight but usable transfer |
| C | 75 min | High risk | Unlikely transfer; alternatives appear |
| D | 95 min | Missed | Boarding cutoff passed; recovery required |

Scenario data is regenerated by `make seed`. Seeded statuses are observations with a 15-minute
freshness window; use **Run all scenarios** in the demo lab to re-inject fresh simulated statuses
before a walkthrough. The **Inject stale status** control deliberately backdates a capture to show
the `UNKNOWN` verdict.

## Scope and limitations

- Local demo mode permits a shared demonstration account. Avoid entering real ticket information. Account sign-in is also available.
- The provider defaults to `MockTrainDataProvider` (`TRAIN_DATA_PROVIDER=mock`), which requires no API key and makes no external requests.
- Optional live integration is available via `RailRadarProvider` (`TRAIN_DATA_PROVIDER=railradar` with `RAILRADAR_API_KEY` from <https://railradar.in/docs>). The free tier allows 500 requests/month and 30 requests/minute; Fog Mode caches schedules (24h default) and live status (15m default), tracks `X-RateLimit-*` headers, and retains last-known live observations with their original `source_updated_at` timestamp (falling back to `UNKNOWN` when unavailable or stale, or to clearly labelled `simulated` data only if `RAILRADAR_FALLBACK_TO_MOCK=true`).
- Alternatives reflect timetable feasibility only. Seat inventory and fares are not modelled, and
  the UI never claims otherwise.
- Simulation endpoints are disabled when `APP_ENV=production`.
- No AWS deployment or committed secrets. Local credentials in `.env.example` are for Docker only.

## Licence / attribution

Built for a hackathon demonstration. All railway names, numbers and timings are fictional.
