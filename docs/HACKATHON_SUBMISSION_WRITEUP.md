# Fog Mode — Hackathon Submission Write-up

## One-line summary

Fog Mode is a local train-connection risk monitor that calculates whether a passenger can make a transfer, explains the arithmetic, and finds feasible recovery trains.

## Problem

Passengers with a connecting train often learn too late that the first train is delayed.
Existing tools show delays but rarely answer the real question: "Will I still catch my connection?"
They also hide missing data behind optimistic defaults.

## Solution

Fog Mode models a journey as ordered legs with explicit transfer times.
For each connection it computes:

- available = connecting departure - first train estimated arrival
- usable = available - boarding cutoff
- required = platform transfer + safety buffer
- buffer = usable - required

The buffer becomes one of five verdicts: Safe, Caution, High risk, Missed, or Unverified.
Every verdict carries reasons, a recommended action, and a deterministic score.

## Key features

- Enter one or two connecting trains in a planner with feasibility checks.
- Simulated running status with delay injection for demos.
- Five verdicts ordered by severity.
- Honest Unverified state for missing or stale data.
- Provider-sourced alternatives only when the connection is High risk or Missed.
- Deduplicated notifications for delay, risk change, stale data, and alternatives.
- Monitoring lifecycle: activate, pause, resume, stop, disrupted, completed.
- Explainable risk view with full arithmetic and thresholds.
- Mobile-responsive interface with a navigation drawer.
- Clear "simulated data" labelling on every screen.

## Demo scenarios

Four deterministic scenarios cover the full risk spectrum:

- A: 0-minute delay, Safe, +60 minute buffer.
- B: 45-minute delay, Caution, +15 minute buffer.
- C: 75-minute delay, High risk, -15 minute buffer.
- D: 95-minute delay, Missed, boarding cutoff passed by 15 minutes.

A stale-status injection demonstrates the Unverified verdict.

## Technology stack

- Frontend: Next.js 16, React 19, TypeScript, Tailwind CSS, SWR.
- Backend: FastAPI, Python 3.12, Pydantic, SQLAlchemy.
- Database: PostgreSQL 16 with Alembic migrations.
- Provider: local mock provider (no external calls).
- Tests: Pytest, Vitest, Playwright.
- Optional cloud: AWS SAM stack for scheduled monitoring (not used in this demo).

## Architecture

- Next.js App Router client fetches through a typed API client.
- FastAPI routers delegate to services.
- Pure risk engine and alternatives engine are independent of FastAPI and the database.
- PostgreSQL stores timetable, journeys, analyses, alternatives, notifications.
- A runtime proxy keeps the browser on one origin.

## Data honesty

- All trains, stations, and delays are fictional.
- Every screen states that data is simulated.
- Missing transfer time or stale status never defaults to zero.
- Alternatives come only from the provider timetable.
- No booking, fare, or seat data is modelled.

## Testing

Latest local results:

- Backend: 144 tests passed.
- Frontend unit: 34 tests passed.
- Playwright E2E: 11 tests passed (desktop and mobile).
- Lint, type check, and production build: passed.
- Database migration: head b4c5d6e7f8a9, no drift.

## How to run

1. `cp .env.example .env`
2. `cp .env.example frontend/.env.local`
3. `make db-up`
4. `make setup`
5. `make migrate`
6. `make seed`
7. `make backend`
8. `make frontend`
9. Open http://localhost:3000

Or run `./scripts/start-local.sh`.

## Limitations

- Single demo passenger; no multi-tenancy.
- No real railway data; provider is mock by default.
- No real notifications; default channel is logging.
- AWS staging is configured but not provisioned.
- No fare or seat availability model.

## Future work

- Optional live provider integration with caching and quota tracking.
- Real notification channels with consent.
- Production authentication and multi-user support.
- AWS staging deployment using the documented runbook.
