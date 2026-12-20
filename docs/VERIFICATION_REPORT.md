# Fog Mode — Verification Report

## Winter Midnight release · M7 and M8

[Final release checks](RELEASE.md) supersede the milestone records below. Source baseline is `cherry` at `f564640`. Display controls, journey summaries, companion access and fit-to-screen boarding scenes are included. Use [Windows setup](../WINDOWS.md) and the [recording plan](HACKATHON_DEMO_SCRIPT.md).

## Earlier milestone history


This report records commands actually run and their observed results. Hardware: Windows desktop,
Git Bash, Node v22.23.1, npm 10.9.8, Docker 29.7.2, Python 3.12.12 (uv-managed interpreter used to
create `backend/.venv`). PostgreSQL 16 in existing local container `fogmode-postgres`.

## 1. Baseline reproduction (before M2 edits)

Environment setup performed fresh because the workspace had no `.venv`, no `node_modules`, no
`.env` and no `.git`.

| Check | Command | Observed result |
| --- | --- | --- |
| Backend tests | `backend/.venv/Scripts/python.exe -m pytest -q -p no:logging` | **149 passed**, 1 deprecation warning |
| Backend lint | `.venv/Scripts/python.exe -m ruff check app tests` | **All checks passed** |
| Frontend unit tests | `npm test` | **35 passed** (7 files) |
| Frontend TypeScript | `npx next typegen && npx tsc --noEmit` | **Exit 0** (first raw `tsc` failed on generated `LayoutProps`; `next typegen` generates it as documented by Next.js) |
| Frontend lint | `npm run lint` | **Exit 0** |
| Frontend production build | `npm run build` | **Passed** (17 routes + proxy) |

Baseline checkpoint commit `d7c76e3` on `main`; branch `m2-personalised-intelligence` created.

## 2. M2 checks (after implementation)

| Check | Command / method | Observed result |
| --- | --- | --- |
| Backend tests | `.venv/Scripts/python.exe -m pytest -q -p no:logging` | **164 passed**, 0 failed (149 baseline + 15 new in `tests/test_personalisation.py`) |
| Backend lint | `.venv/Scripts/python.exe -m ruff check app tests` | **All checks passed** |
| Frontend unit/component tests | `npm test` | **40 passed** (9 files; +5 new tests) |
| Frontend TypeScript | `npx next typegen && npx tsc --noEmit` | **Exit 0** |
| Frontend lint | `npm run lint` | **Exit 0** |
| Frontend production build | `npm run build` | **Passed**, routes include `/profiles` |
| Migration upgrade (fresh DB) | `DATABASE_URL=…/fogmode_m2_verify alembic upgrade head` | Passed through `d4e5f6a7b8c9 (head)` |
| Migration drift check | `alembic check` | “No new upgrade operations detected.” |
| Migration downgrade/re-upgrade | `alembic downgrade -1` then `alembic upgrade head` | Passed |
| Fresh seed | `DATABASE_URL=…/fogmode_m2_verify python -m app.db.seed` | 10 stations, 10 trains, 5 journeys, 2 demo profiles |
| API smoke via built web proxy | `curl POST 127.0.0.1:3100/api/v1/connections/compare` | Passenger A: available 45, required 30, margin 15, `caution`; Passenger B: available 45, required 48, margin −3, `high_risk` |
| Web route smoke | `curl 127.0.0.1:3100/profiles` | HTTP 200 (30 252 bytes) |
| Console errors | Browser console logs on `/profiles` and `/journeys/[id]` | None observed |

Temporary database `fogmode_m2_verify` and temporary servers on ports 8100/3100 were removed/stopped
after verification. Existing `fogmode-postgres` container and the unrelated dev servers on ports
3000/8000 (`D:\Hackathon\aws`) were not modified.

## 3. M2 regression coverage in `tests/test_personalisation.py` (15 tests)

- Signature demonstration: same train and 45 min delay, different walking requirements → Caution
  (+15 margin) vs High risk (−3 margin), with tolerance values.
- No double counting: profile walking replaces provider estimate.
- Missing profile values fall back to provider estimate, system boarding default, saved safety
  preference; planning flags never change required time.
- Flags alone do not change risk.
- Both trains delayed → larger margin, A Safe, B Caution.
- On-time connection → both Safe.
- Stale timestamp, missing timestamp, missing walking value, cancellation → UNKNOWN/MISSED with zero
  delay tolerance.
- Profile walking works without platform data (provider missing estimate) and adds caution reason.
- Compare API runs actual backend engine for both passengers; stale data → UNKNOWN.
- Compare API validation (too few passengers, walking > 180, naive datetime).
- `/connections/analyze` exposes personalised required and margin.
- Profile CRUD, validation (empty name, bounds, invalid type), single default enforcement, null
  handling, cross-user isolation (404 on read/update/delete/set-default).
- Journey integration: baseline → assign Passenger B profile → High risk −3 min with component
  origins and provider estimate shown → edit profile recalculates → clear → fallback → default
  profile applies and recalculates → foreign profile assignment rejected → missing id rejected →
  delete default restores fallback.
- Deleting an assigned profile detaches the journey.

## 4. Visual and responsive verification

Browser: local Chromium preview at `docs/evidence`.

- `/profiles` at 1440×1200: hero comparison renders both passenger cards, saved profile list and
  creation form without overlap or clipped content. Screenshot: `m2-profiles-desktop.png`.
- `/journeys/[id]` Scenario B (baseline, no profile): connection card shows Available 45 min,
  Personalised required 30 min, Extra delay tolerated 15 min, provenance and origin explanation.
  Screenshot: `m2-journey-detail.png`.
- Selecting “Passenger B · Slower walk with luggage” in the journey profile selector updated the
  page to High risk, margin −3 min, required 48 min, walking 30 min · from profile, and listed
  feasible alternatives. Screenshot: `m2-journey-profile-b.png`.
- Mobile 390×844: `/journeys/[id]` scrollWidth 375 (no horizontal overflow); `/profiles`
  scrollWidth 375 (no horizontal overflow). Screenshot: `m2-profiles-mobile.png`.
- Console messages captured during the checks: none.

## 5. Not run in this pass

- Playwright E2E suite (previous agent reported 11 passed): not re-run; browser binaries were not
  installed in this fresh workspace.
- Docker image builds and Compose runtime: not re-run.
- AWS SAM validation/build/deployment: `aws` and `sam` CLIs are not installed.
- AI/3D workflows (M5/M6 features do not exist yet).
- Screen-reader or automated WCAG contrast tooling.

## 6. Honest status

M2 verified at unit, integration, migration, build, live API-through-proxy and visual-desktop/mobile
levels. M3–M8 are not implemented yet; see [HANDOVER.md](HANDOVER.md).

## M3 verification evidence

- Playwright Chromium installed successfully.
- E2E full suite (`fogmode_e2e`, API 18100, web 13100): **13 passed** (auth, core ×4, flights ×2,
  flights mobile, monitoring workflow, Rescue Mode ×2, mobile shell, mobile workflow).
- Rescue Mode E2E covers: automatic activation after +75 min delay, ranked alternatives with
  personalised breakdown and data-basis label, explicit confirmation, replan applied, onward leg
  changed from FM2001 to chosen train, monitoring active, recovery card, rescue API audit record,
  profile-based requirement `63 min` for a 45-min walking profile, and cleanup.
- Backend: 170 passed, Ruff clean. Frontend: 40 passed, tsc/lint/build clean.
- Migration fresh DB `fogmode_m3_verify`: upgrade → check → downgrade → upgrade passed.
- Visual: `m3-rescue-panel.png` and `m3-rescue-desktop-viewport.png` inspected at 1440 px;
  `m3-rescue-mobile.png` inspected at 390 px (scrollWidth 375, no overflow). Confirmation state
  captured in `m3-rescue-confirm.png`.
- External blockers unchanged: no AWS CLI/SAM/credentials, no AI provider credentials.

## M4 verification evidence

- Installed AWS CLI 1.46.3, AWS SAM CLI 1.175.0, cfn-lint 1.64.0 in the backend venv.
- `sam validate -t infrastructure/aws/template.yaml` and `--lint` passed; `sam build` passed.
- `cfn-lint infrastructure/aws/template.yaml` passed. Staging templates show only advisory warnings.
- `pytest tests/test_aws_integration.py`: 19 passed.
- Cloud deployment not run: no AWS credentials and no approval to create chargeable resources.

## M5 verification evidence

- Backend: **175 passed** (`pytest -q -p no:logging`), Ruff clean (includes 5 new tests in
  `tests/test_boarding.py`).
- Frontend: `npx tsc --noEmit` clean, `npm run lint` clean, `npm run build` passed with the new
  `/journeys/[id]/boarding` route, `npm test` 40 passed.
- Migration `f6a7b8c9d0e1_boarding` on fresh DB `fogmode_m5_verify`: `upgrade head` → `alembic check`
  (“No new upgrade operations detected.”) → `downgrade -1` → `upgrade head` passed.
- E2E on `fogmode_e2e` (API 18100, web 13100): `boarding.spec.ts` + `boarding.mobile.spec.ts`
  **2 passed**. Covers: booking form defaults and disabled interior before booking, WebGL canvas
  visible, save booking B2 berth 20, focus booked coach, interior cutaway toggle, accessible 2D plan
  with bay labels and entrance-to-berth path, explicit confirm step, persisted booking fields
  (`3A`, `B2`, berth 20, confirmation timestamp) through the API, leg switching resets form, and a
  390 px mobile viewport showing the 2D plan without overflow.
- Screenshots inspected: `m5-boarding-exterior.png` (whole illustrative train centred with margin),
  `m5-boarding-focus.png` (booked coach highlighted and labelled), `m5-boarding-interior.png`
  (cutaway with readable illustrative labels and booked berth), `m5-boarding-plan2d.png`,
  `m5-boarding-confirm.png` and `m5-boarding-confirmed.png` (sticky plan stays visible beside the
  confirmation card), `m5-boarding-mobile.png`.
- Visual defects found and fixed during inspection: exterior camera cropped the train ends → camera
  pulled back and lowered, target lowered; interior entrance label clipped at left edge → moved
  inward; confirmation screenshots showed an empty left column → scene panel made sticky on xl
  screens; leftover “Journey created” toast over the first screenshot → dismissed before capture.
- Simulated-data labelling: page shows “Simulated visuals” notice, “ILLUSTRATIVE” scene labels and
  “Platform stopping position unknown” on the 2D plan. No real coach geometry or platform stopping
  positions are claimed.

## M6 verification evidence

- Backend: **182 passed** (`pytest -q -p no:logging`), Ruff clean (includes 7 new tests in
  `tests/test_companion.py`).
- Frontend: `npx next typegen` then `npx tsc --noEmit` clean, `npm run lint` clean,
  `npm run build` passed with the companion panel and `/journeys/[id]/boarding` route,
  `npm test` 40 passed.
- E2E on `fogmode_e2e` (API 18100, web 13100):
  - `companion.spec.ts`: **2 passed** — deterministic reply from real risk data with provider
    labelled “Deterministic assistant (no AI model connected)”; train status reply names FM1001;
    no-booking case offers the honest “Open 3D boarding navigator” action and navigates to boarding;
    with a saved booking (B2, berth 20) the “Show berth 20 in 3D cutaway” action navigates to
    `/journeys/{id}/boarding?...coach=B2&berth=20&view=interior` and the boarding page shows
    “Berth 20”; delayed journey (Rescue Mode active) proposes a replan action, the journey stays
    on FM2001 until the passenger confirms, then the onward train changes and “Replan confirmed”
    appears.
  - `boarding.spec.ts` + `boarding.mobile.spec.ts`: **2 passed** with the boarding query-parameter
    highlight behaviour (`leg`, `coach`, `berth`, `view`).
- Voice/TTS is not implemented and is reported as unsupported (`voice_supported: false`); no
  untested voice claim is made.
- Cross-user isolation, prompt-injection handling, unsupported-language rejection (kn/ta/fr → 422)
  and Bedrock fallback (unavailable → `bedrock_unavailable`; empty response → `empty_model_response`)
  verified by `tests/test_companion.py`.
