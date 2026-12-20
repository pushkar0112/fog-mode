# Fog Mode — Handover / Continuation Instructions

## Winter Midnight release · M7 and M8

[Final release checks](RELEASE.md) supersede the milestone records below. Source baseline is `cherry` at `f564640`. Display controls, journey summaries, companion access and fit-to-screen boarding scenes are included. Use [Windows setup](../WINDOWS.md) and the [recording plan](HACKATHON_DEMO_SCRIPT.md).

## Earlier milestone history


## State at handover

- Branch: `m3-rescue-mode` (baseline `main` at `d7c76e3`).
- M0–M6 implemented and verified. M7–M8 not started.
- Verification evidence: [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md).
- Exact status: [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md).
- Remaining plan: [MASTER_EXECUTION_PLAN.md](MASTER_EXECUTION_PLAN.md).

## Local environment (fresh workspace facts)

- Repository copy had no `.git`, `.venv`, `node_modules`, `.env`.
- Python 3.12 interpreter (uv-managed) used to create `backend/.venv`:
  `"%APPDATA%/uv/python/cpython-3.12-windows-x86_64-none/python.exe" -m venv backend/.venv`
  then `backend/.venv/Scripts/python.exe -m pip install -e "backend[dev]"`.
- Frontend dependencies: `cd frontend && npm ci`.
- PostgreSQL container `fogmode-postgres` is running on `localhost:5432` (`fogmode`/`fogmode`,
  databases `fogmode`, `fogmode_test`). Ports 3000/8000 are used by an unrelated project
  (`D:\Hackathon\aws`); do not stop them. Use alternate ports/databases for verification.
- Acceptance tests use `TEST_DATABASE_URL` default `fogmode_test`; `conftest.py` drops/creates tables
  and seeds the DB.
- No `aws`, `sam` CLI, no AWS credentials, no AI provider credentials.

## Commands

```bash
# Backend checks
cd backend
.venv/Scripts/python.exe -m pytest -q -p no:logging
.venv/Scripts/python.exe -m ruff check app tests

# Frontend checks
cd frontend
npx next typegen && npx tsc --noEmit
npm test
npm run lint
npm run build

# Fresh migration check (example alternate DB)
docker exec fogmode-postgres psql -U fogmode -d postgres -c "DROP DATABASE IF EXISTS fogmode_verify;"
docker exec fogmode-postgres psql -U fogmode -d postgres -c "CREATE DATABASE fogmode_verify;"
cd backend
DATABASE_URL="postgresql+psycopg://fogmode:fogmode@localhost:5432/fogmode_verify" \
  .venv/Scripts/python.exe -m alembic upgrade head
DATABASE_URL="postgresql+psycopg://fogmode:fogmode@localhost:5432/fogmode_verify" \
  .venv/Scripts/python.exe -m alembic check
DATABASE_URL="postgresql+psycopg://fogmode:fogmode@localhost:5432/fogmode_verify" \
  .venv/Scripts/python.exe -m app.db.seed
```

## M2 API contract (frontend ↔ backend)

- `TransferProfile` fields: `id, name, profile_type, walking_minutes|null,
  boarding_allowance_minutes|null, safety_buffer_minutes|null, has_children,
  travelling_with_elderly, heavy_luggage, reduced_mobility, wheelchair_assistance, is_default,
  notes, created_at, updated_at`.
- Profile types: `individual, family_with_children, elderly_companion, heavy_luggage,
  reduced_mobility, wheelchair_assistance, custom`.
- Endpoints:
  - `GET/POST /api/v1/transfer-profiles`
  - `PUT/DELETE /api/v1/transfer-profiles/{id}`
  - `POST /api/v1/transfer-profiles/{id}/default`
  - `GET/PUT /api/v1/journeys/{id}/transfer-profile` (PUT body `{ "profile_id": uuid | null }`)
  - `POST /api/v1/connections/compare`
- Connection analysis new fields: `walking_requirement_minutes, boarding_allowance_minutes,
  personalised_required_minutes, remaining_margin_minutes, additional_delay_tolerance_minutes,
  delay_tolerance_before_high_risk_minutes, personalisation, data_captured_at`.
  `personalisation` contains `profile`, `walking_origin`, `boarding_origin`, `safety_origin`,
  `walking_overridden`, `provider_walking_minutes`, `explanation[]`, `profile_origin`.
- Key modules:
  - `backend/app/services/personalisation.py` — resolve requirements/profile; no double counting.
  - `backend/app/services/risk_engine/engine.py` — deterministic calculation + `delay_tolerances()`.
  - `backend/app/services/train_data/service.py::build_connection_context` — applies profile.
  - `backend/app/api/v1/profiles.py` — CRUD + recalculation helper.
  - `frontend/lib/personalisation.ts` — labels/formatting helpers.
  - `frontend/components/personalisation/` — comparison + journey profile selector.

## Next steps in order

### M3 — Rescue Mode

1. Extend `backend/app/services/alternatives/engine.py` to accept the resolved transfer requirements
   (walking/boarding/safety) instead of only global defaults, so ranking/feasibility is personalised;
   exclude unreachable alternatives; never treat stale delay data as guaranteed boarding time.
2. Persist passenger choice: new table (e.g. `journey_replans`) or columns on journey/analysis with
   chosen alternative, confirmed_at, invalidated old leg/connection state; never imply ticket booking.
   Response must state ticket availability/pricing/booking need separate verification.
3. Endpoint `POST /api/v1/journeys/{id}/connections/{analysis_id}/replan` (explicit confirmation),
   update monitoring target to chosen alternative, stop obsolete alerts for replaced connection, and
   add tests (unreachable alternatives, no alternatives, stale data, provider failure, confirmation).
4. Frontend: integrated “Rescue Mode” panel on journey detail and `/alternatives`; distinguish
   timetable-only vs fresh running-info alternatives; show reasons; confirmation step.
5. Seed/rescue demo scenario and update docs.

### M4 — AWS

1. Review `infrastructure/aws/template.yaml`, `infrastructure/aws/lambda/handler.py`, and existing
   `backend/tests/test_aws_integration.py`.
2. Validate SAM template locally where possible (install/use Docker image if network allows; otherwise
   document blocked). Run existing AWS integration tests and record results.
3. Do not deploy chargeable resources without explicit approval. Document deployed vs local/mocked.

### M5 — 3D Boarding Navigator

1. Data-driven AC 3 Tier coach layout (verified/simulated, labelled illustrative); validate coach/seat
   numbers; unsupported layouts rejected clearly.
2. Three.js/R3F scene with locomotive, coaches, wheels, windows, doors, labels, platform context;
   lazy-load, instanced geometry, reduced-motion, 2D fallback when WebGL unavailable.
3. Booking details on journey leg (train, class, coach, berth), boarding guidance, confirmation API
   that updates journey state and stops obsolete alerts; tests for invalid coach/seat/unsupported
   layout/mobile/WebGL fallback.

### M6 — AI companion

1. Provider abstraction (Bedrock preferred) with graceful fallback; deterministic journey-aware
   fallback for common questions, clearly labelled.
2. Tools: `get_journey, get_train_status, get_connection_risk, explain_risk, get_alternatives,
   get_boarding_details, highlight_coach, highlight_seat`; retrieve real data first; validate
   structured UI outputs; prevent cross-user access/prompt injection; confirmation before plan changes.
3. Languages: English/Hindi/Telugu first, Kannada/Tamil only if reliable; test voice/TTS support before
   claiming it.

### M7 — UI/UX and accessibility

- Apply Winter Midnight tokens, Simple/Advanced modes sharing the same backend, keyboard/focus/ARIA,
  contrast, reduced motion, non-colour risk cues, mobile verification.

### M8 — Packaging

- README, architecture diagram, launcher, Docker, env examples, migrations, seed, verification report,
  limitations, licences, hackathon write-up, <3-minute demo video script; clean package (no secrets,
  node_modules, .venv, temp files, private data).

## Risks / cautions

- Backend tests share one seeded DB per session. Tests that change profiles must clean up (see
  autouse fixture in `tests/test_personalisation.py` that resets profiles/assignments and refreshes
  seeded journeys).
- Keep existing tests passing; keep `required_transfer_minutes` semantics (walking + safety) and
  existing breakdown formula keys for backward compatibility.
- Do not commit `.env`, `.venv`, `node_modules`, `.next`, or screenshots outside `docs/evidence`.

## M3 status (completed)

Branch `m3-rescue-mode`. Key modules: `backend/app/services/rescue.py`,
`backend/app/api/v1/rescue.py`, `backend/app/schemas/rescue.py`,
`backend/alembic/versions/e5f6a7b8c9d0_rescue_mode.py`,
`frontend/components/rescue/rescue-panel.tsx`, `frontend/e2e/rescue.spec.ts`.
Endpoints: `GET /api/v1/journeys/{id}/rescue`, `POST /api/v1/journeys/{id}/rescue/replan`,
`GET /api/v1/journeys/{id}/rescue/active-replan`.

E2E requires free ports (18100/13100) and a fresh migrated/seeded `fogmode_e2e`. Run from
`frontend/`:

```bash
DATABASE_URL="postgresql+psycopg://fogmode:fogmode@localhost:5432/fogmode_e2e" \
  PLAYWRIGHT_API_PORT=18100 PLAYWRIGHT_WEB_PORT=13100 \
  PLAYWRIGHT_BASE_URL=http://127.0.0.1:13100 npx playwright test
```

Stop leftover listeners before reruns because `reuseExistingServer` is true. If the E2E database
schema changed, drop/recreate `fogmode_e2e`, run `alembic upgrade head`, then `python -m app.db.seed`
with `DATABASE_URL` set to that database.

## M4 status (completed locally)

AWS integration is implemented and locally validated. See `docs/AWS_SETUP_GUIDE.md` for what the
owner must configure. Tools: `backend/.venv/Scripts/aws`, `sam`, `cfn-lint`. No cloud resources were
created. Remaining cloud work is owner-owned: credentials, Secrets Manager HMAC secret, HTTPS
backend, deploy with `ScheduleState=DISABLED`, subscribe SNS, then enable the schedule after smoke
tests.

## M5 status (completed)

Branch `m3-rescue-mode`. Booking fields on `journey_legs` via migration
`backend/alembic/versions/f6a7b8c9d0e1_boarding.py`. Key modules:
`backend/app/services/boarding.py`, `backend/app/api/v1/boarding.py`,
`backend/app/schemas/boarding.py`, `backend/tests/test_boarding.py`,
`frontend/app/(app)/journeys/[id]/boarding/page.tsx`,
`frontend/components/boarding/boarding-scene.tsx`,
`frontend/components/boarding/coach-plan-2d.tsx`, `frontend/e2e/boarding.spec.ts`,
`frontend/e2e/boarding.mobile.spec.ts`.

Endpoints: `GET /api/v1/journeys/{id}/boarding`,
`PUT /api/v1/journeys/{id}/legs/{leg_id}/booking`,
`POST /api/v1/journeys/{id}/legs/{leg_id}/boarding/confirm`.

Notes:
- Supported class is `3A` only; coaches `B1`–`B4`; berths `1`–`64`. Layout is illustrative.
- Confirmation requires `confirm=true`; confirms clear obsolete alerts for the boarded leg.
- Replanning (M3) clears all booking fields.
- E2E database `fogmode_e2e` was migrated to the M5 schema (recreate/migrate/seed if reset).
- Next: M7 Winter Midnight UI/accessibility and M8 packaging.

## M6 status (completed)

Branch `m3-rescue-mode`. No new migration. Key modules:
`backend/app/api/v1/companion.py`, `backend/app/schemas/companion.py`,
`backend/app/services/companion/` (`i18n.py`, `tools.py`, `provider.py`, `service.py`),
`backend/tests/test_companion.py`, `frontend/components/companion/companion-panel.tsx`,
`frontend/e2e/companion.spec.ts`.

Endpoints: `GET /api/v1/companion/meta`, `POST /api/v1/companion/messages`.

Notes:
- Provider: Bedrock when configured/available, otherwise deterministic fallback, always labelled.
- Languages: English/Hindi/Telugu. Kannada/Tamil/French rejected (422).
- Voice/TTS not implemented; reported unsupported (`voice_supported: false`).
- Boarding page reads `leg`, `coach`, `berth`, `view` query parameters for companion action
  navigation and highlight.
- E2E database `fogmode_e2e` must be migrated/seeded to the M5 schema; no schema change for M6.
