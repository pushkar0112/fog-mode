# Fog Mode — Development Status

## Winter Midnight release · M7 and M8

[Final release checks](RELEASE.md) supersede the milestone records below. Source baseline is `cherry` at `f564640`. Display controls, journey summaries, companion access and fit-to-screen boarding scenes are included. Use [Windows setup](../WINDOWS.md) and the [recording plan](HACKATHON_DEMO_SCRIPT.md).

## Earlier milestone history


Last updated: 2026-12-19 · Branch: `m3-rescue-mode` · Baseline checkpoint: `main` `d7c76e3`

## Completed in this pass

### M2 — Personalised Connection Intelligence (Done)

**Core behaviour**

- New `transfer_profiles` table (per passenger): name, traveller description (`profile_type`),
  optional `walking_minutes`, `boarding_allowance_minutes`, `safety_buffer_minutes`, planning flags
  (children, elderly companion, heavy luggage, reduced mobility, wheelchair assistance), notes,
  `is_default`. Bounds enforced by Pydantic and database check constraints. One default per passenger
  enforced by a partial unique index (`uq_transfer_profiles_user_default`).
- `journeys.transfer_profile_id` (nullable, `ON DELETE SET NULL`). Effective profile priority:
  journey assignment → passenger default profile → provider estimate + saved safety preference.
- Transfer resolution (`backend/app/services/personalisation.py`):
  - Walking requirement: profile value **replaces** the provider estimate; values are never added.
  - Boarding allowance: profile value or system default (`RISK_BOARDING_CUTOFF_MINUTES`, default 10).
  - Safety buffer: profile value → saved user preference → system default.
  - Each component is counted once. `Required = walking + boarding allowance + safety buffer`.
  - Explanations record the origin of each value and planning tips for flags. Flags never set
    mobility or change numbers automatically.
- Deterministic risk engine now records:
  - `available_transfer_minutes`, `personalised_required_minutes` (walking + boarding + safety),
    `remaining_margin_minutes` (= connection buffer), `additional_delay_tolerance_minutes`,
    `delay_tolerance_before_high_risk_minutes`, walking/boarding/safety components, origin metadata.
  - Extra delay tolerance is `max(0, margin)` for usable connections and `0` for `MISSED`/`UNKNOWN`.
    It assumes the onward train departs as currently estimated (stated in every breakdown).
- Existing formula unchanged: `buffer = (available - boarding) - (walking + safety)`, which equals
  `available - (walking + boarding + safety)`.

**Signature demonstration (verified on the live API through the web proxy)**

| | Passenger A | Passenger B |
| --- | --- | --- |
| Incoming delay | 45 min | 45 min |
| Available time | 45 min | 45 min |
| Walking requirement | 12 min | 30 min |
| Boarding allowance | 10 min | 10 min |
| Safety buffer | 8 min | 8 min |
| Personalised required | 30 min | 48 min |
| Remaining margin | **+15 min** | **−3 min** |
| Extra delay tolerated | 15 min (10 min before High risk) | 0 min |
| Backend verdict | **Caution** | **High risk** |

Both results are produced by `evaluate_connection` through `POST /api/v1/connections/compare`.

**API additions**

- `GET /api/v1/transfer-profiles`
- `POST /api/v1/transfer-profiles`
- `PUT /api/v1/transfer-profiles/{id}`
- `POST /api/v1/transfer-profiles/{id}/default`
- `DELETE /api/v1/transfer-profiles/{id}`
- `GET /api/v1/journeys/{id}/transfer-profile`
- `PUT /api/v1/journeys/{id}/transfer-profile` (assign/clear and recalculate)
- `POST /api/v1/connections/compare` (multi-passenger comparison, real engine)
- Connection analysis responses (`/journeys/{id}`, `/journeys/{id}/refresh`, `/journeys/{id}/risk`,
  `/connections/analyze`) now include walking/boarding/personalised required/margin/tolerance fields
  and a `personalisation` block; journey summaries include `transfer_profile`.

**Frontend additions**

- `/profiles` — transfer profile manager (create, edit, delete, set default) plus the live passenger
  comparison demonstration.
- Journey detail — “Transfer profile” card with selector; selecting a profile assigns it and
  recalculates the journey immediately.
- Connection card — shows Available time, Personalised required, Remaining margin, Extra delay
  tolerated, component origins, calculation and “Where these values come from”.
- Navigation includes “Transfer profile”.

**Seed data**

- Two editable demo profiles for the demo passenger (Passenger A: 12 min walking; Passenger B:
  30 min walking with heavy luggage). Neither is default, so existing seeded journeys keep the M1
  baseline until a profile is assigned.

**Modified / added files**

Backend:
- `backend/app/core/constants.py`
- `backend/app/models/__init__.py`
- `backend/alembic/versions/d4e5f6a7b8c9_personalised_transfer_profiles.py` (new)
- `backend/app/services/personalisation.py` (new)
- `backend/app/services/risk_engine/types.py`, `engine.py`
- `backend/app/services/train_data/service.py`, `backend/app/services/monitor.py`
- `backend/app/schemas/personalisation.py` (new), `connection.py`, `journey.py`
- `backend/app/api/v1/profiles.py` (new), `connections.py`, `journeys.py`, `router.py`
- `backend/app/api/serializers.py`
- `backend/app/db/seed.py`
- `backend/tests/test_personalisation.py` (new)

Frontend:
- `frontend/app/(app)/profiles/page.tsx` (new)
- `frontend/components/personalisation/passenger-comparison.tsx` (new + test)
- `frontend/components/personalisation/journey-profile-card.tsx` (new)
- `frontend/components/risk/connection-card.tsx`
- `frontend/components/layout/app-shell.tsx`
- `frontend/app/(app)/journeys/[id]/page.tsx`
- `frontend/lib/personalisation.ts` (new + test)
- `frontend/services/api.ts`, `frontend/types/api.ts`, `frontend/test/fixtures.ts`

Docs/evidence:
- `docs/MASTER_EXECUTION_PLAN.md`, `docs/DEVELOPMENT_STATUS.md`, `docs/VERIFICATION_REPORT.md`,
  `docs/KNOWN_LIMITATIONS.md`, `docs/HANDOVER.md`
- `docs/ARCHITECTURE.md`, `docs/RISK_ENGINE.md`, `docs/API.md` (M2 sections)
- `docs/evidence/m2-profiles-desktop.png`, `m2-journey-detail.png`, `m2-journey-profile-b.png`,
  `m2-profiles-mobile.png`

**Tests executed**

- Backend: `164 passed` (149 baseline + 15 M2), `ruff check` clean.
- Frontend: `40 passed` (35 baseline + 5 M2), `tsc --noEmit` clean, ESLint clean, `next build` passed
  with the new `/profiles` route.
- Migration on fresh DB `fogmode_m2_verify`: `upgrade head` → `alembic check` (“No new upgrade
  operations detected”) → `downgrade -1` → `upgrade head` all passed.
- Fresh seed on migrated DB: 10 stations, 10 trains, 5 journeys, 2 profiles.
- Live smoke: built Next server on `127.0.0.1:3100` with runtime proxy to API on `127.0.0.1:8100`;
  `/profiles` 200; proxy profile list and comparison returned expected values.
- Visual: desktop and 390 px mobile screenshots inspected; no horizontal overflow (scrollWidth 375
  at viewport 390 on `/journeys/[id]` and `/profiles`); profile assignment in the browser changed the
  journey to “High risk”, margin −3 min, required 48 min, walking 30 min · from profile.

**Evidence**

- `docs/evidence/m2-profiles-desktop.png`
- `docs/evidence/m2-journey-detail.png`
- `docs/evidence/m2-journey-profile-b.png`
- `docs/evidence/m2-profiles-mobile.png`

**Remaining defects / gaps**

- Playwright E2E (11 tests reported by the previous agent) was **not** re-run in this pass. Chromium
  browser binaries were not installed and time was spent on M2 verification instead.
- The automatic recalculation after profile changes uses `notify=False` (no new notifications are
  generated for automatic recalculation, to avoid noise). Explicit journey assignment uses normal
  notification dedupe.
- The `/profiles` comparison uses an illustrative timetable (11:30 arrival, 45 min delay, 13:00
  departure) so the demonstration is deterministic and independent of the seeded journey dates.

**External blockers**

- No AWS credentials/tooling (`aws`, `sam`) are installed on this machine. Cloud execution of M4 is
  blocked; local/mocked verification remains possible.
- No AI provider credentials are configured. Bedrock evaluation for M6 will need credentials or a
  documented fallback.

**Git checkpoint**

- Baseline: `main` commit `d7c76e3` (“chore: M1 baseline checkpoint …”)
- M2 commit on branch `m2-personalised-intelligence` (see `git log`).

## M6 — Context-aware AI travel companion (Done)

**Core behaviour**

- Stateless companion service over existing backend tools: `GET /api/v1/companion/meta` and
  `POST /api/v1/companion/messages`. No new database migration; reads existing journey, risk,
  rescue and boarding data. User-scoped: another user addressing a journey gets `404
  journey_not_found`; journeys are never leaked in replies or tool calls.
- Provider abstraction: Amazon Bedrock Converse tool loop when configured and available;
  deterministic fallback otherwise. The reply always states which provider produced it
  (`provider`, `provider_label`, `is_generative`, `fallback_active`, `fallback_reason`). Bedrock
  failure or empty model output falls back honestly with a reason; tools still run.
- Deterministic intent matcher (English, Hindi, Telugu) covers connection risk, why-it-is-risky,
  train status and delays, Rescue Mode alternatives, boarding details, coach/berth highlight,
  opening the 3D navigator. Kannada, Tamil and French are rejected with `422` until reviewed
  translations exist.
- Structured, validated UI actions: `open_boarding`, `highlight_coach`, `highlight_seat`
  (coach `B1`–`B4`, berth `1`–`64`), and `replan` (confirmation-gated). Actions carry leg,
  coach, berth and view; the boarding page reads `leg`, `coach`, `berth`, `view` query
  parameters to highlight. Invalid coach/berth produce no action and an honest reply.
- Plan changes are never applied by the companion: `propose_replan` returns a confirmation-gated
  action; the passenger confirms through the existing `POST /journeys/{id}/rescue/replan`
  endpoint. The companion reply states "Nothing changes until you confirm" and "Ticket
  availability is not checked".
- Voice/TTS is not implemented and is reported as unsupported (`voice_supported: false`).
- Prompt-injection text is treated as data; it cannot change tools or rules, and no system
  prompt or secret is revealed.

**Frontend**

- Floating `CompanionPanel` mounted on `/journeys/[id]`: launcher, dialog, provider badge,
  language selector (English/Hindi/Telugu), message list, quick prompts, input with char limit,
  action buttons, confirmation-gated replan card, toast on applied replan.
- Companion actions navigate to `/journeys/{id}/boarding` with highlight/view query parameters.
- `frontend/e2e/companion.spec.ts` (2 E2E tests): deterministic replies and action navigation
  with a saved booking; confirmation-gated replan on a delayed journey.

**API additions**

- `GET /api/v1/companion/meta`
- `POST /api/v1/companion/messages` — body `{message, journey_id?, language, history?}`.

**Verification executed**

- Backend: **182 passed** (175 + 7 in `tests/test_companion.py`), Ruff clean.
- Frontend: `tsc --noEmit` clean, ESLint clean, production build passed, 40 unit tests passed.
- E2E on `fogmode_e2e`: companion.spec.ts 2 passed; boarding.spec.ts and boarding.mobile.spec.ts
  2 passed (4 total) with query-parameter highlight behaviour.
- Voice/TTS is not implemented and is reported as unsupported (no untested voice claim).

**Evidence**

- `frontend/e2e/companion.spec.ts` (deterministic reply, action navigation, confirmation-gated
  replan).

**Remaining gaps**

- No AWS/Bedrock credentials on this machine; cloud deployment and live Bedrock remain blocked.
  Deterministic fallback is implemented and labelled.
- M7 Winter Midnight UI/accessibility redesign and M8 final packaging remain.

**Git checkpoint**

- M6 commit on branch `m3-rescue-mode` (see `git log`).

## Not yet completed (M7–M8)

Full M7 Winter Midnight redesign/accessibility audit and M8 final packaging remain.
See [MASTER_EXECUTION_PLAN.md](MASTER_EXECUTION_PLAN.md) and [HANDOVER.md](HANDOVER.md).

## M3 — Intelligent Rescue Mode (Done)

**Core behaviour**

- Automatic activation: `GET /api/v1/journeys/{id}/rescue` exposes `activated=true` whenever a latest
  connection analysis is `high_risk`, `missed`, or has a cancelled leg. The journey detail page
  renders the Rescue Mode panel automatically without a manual tab.
- Personalised feasibility: the alternatives engine now receives the same effective requirements
  as the risk engine (profile walking override replaces the provider transfer estimate; boarding
  allowance and safety buffer counted once). Each stored alternative records walking, boarding,
  safety, personalised required minutes, waiting minutes, additional transfers, data basis and
  feasibility.
- Ranking: feasible before marginal, then earliest destination arrival, shortest wait, data
  reliability (fresh running status before timetable-only), largest remaining buffer, earliest
  departure. One best candidate per train; unreachable candidates are excluded.
- Reliable data distinctions: `data_basis` is `fresh_running` only when current, non-stale running
  status exists. Missing, unknown, or stale running status produces `timetable_only` candidates
  using scheduled times; stale delays are never treated as guaranteed. A cancelled first train or
  stale arrival yields no alternatives with an explicit explanation.
- Passenger-confirmed replanning: `POST /api/v1/journeys/{id}/rescue/replan` requires
  `confirm=true`. The backend checks ownership, latest analysis (rejects stale analysis replay),
  analysis freshness, current first-train arrival, current alternative buffer against the
  personalised requirement, and cancellation. It replaces the onward leg train/route/time,
  clears stored booking fields on that leg, records a `journey_replans` audit row with the replaced
  train and invalidated booking snapshot, recalculates risk/alternatives, updates monitoring
  state, and creates recovery + explicit replan notifications.
- Future monitoring targets the new leg. Old connection alerts remain as history; future cycles and
  notifications use the replacement train.
- Honest ticket disclaimer on API and UI: no seat/berth availability, fare, or ticket booking is
  claimed or performed.

**API additions**

- `GET /api/v1/journeys/{id}/rescue` — activation state, profile used, disrupted connections,
  ranked alternatives with `data_basis`, `can_replan`, reasons and messages, active replan, rules,
  ticket disclaimer.
- `POST /api/v1/journeys/{id}/rescue/replan` — body `{analysis_id, alternative_id, confirm}`;
  returns updated journey, replan record, notifications created, ticket disclaimer.
- `GET /api/v1/journeys/{id}/rescue/active-replan`.
- Connection/alternative responses now include `walking_requirement_minutes`,
  `boarding_allowance_minutes`, `safety_buffer_minutes`, `personalised_required_minutes`,
  `waiting_minutes`, `additional_transfers`, `data_basis`, `booking_verification_required`,
  `can_replan`.

**Frontend additions**

- `components/rescue/rescue-panel.tsx` integrated at the top of the journey detail: midnight panel,
  risk context, effective profile chip, ranked alternative cards with destination arrival, wait,
  personalised requirement breakdown, buffer, data-basis chip, explanation, ticket caveat,
  explicit confirmation step, applied-recovery card, empty/unavailable states, recheck action,
  expandable ranking rules.
- `/alternatives` cards show personalisation breakdown, data basis and ticket caveat.
- `frontend/e2e/rescue.spec.ts` (2 E2E tests): disruption-to-recovery workflow including API state
  and monitoring verification; profile-based alternative requirement in the journey UI.
- Playwright config fixed for Windows (`.venv/Scripts/python.exe`, absolute path, `cwd`, optional
  `DATABASE_URL` pass-through) so the full E2E suite runs on this machine.

**Verification executed**

- Playwright Chromium installed (`chromium-1259`, `chromium_headless_shell-1259`, `ffmpeg-1013`).
- Full E2E regression on isolated `fogmode_e2e` DB: **13 passed** (11 existing + 2 M3), desktop and
  mobile projects.
- Backend: **170 passed** (164 previous + 6 M3), Ruff clean.
- Frontend: **40 passed**, TypeScript clean, ESLint clean, production build passed.
- Migration `e5f6a7b8c9d0`: fresh DB upgrade → `alembic check` no drift → downgrade −1 → upgrade
  passed; seed passed on fresh DB.
- Profile isolation and propagation tests: other user's default profile does not affect the
  journey; other user gets 404 for rescue state and replan; profile edit recalculates risk,
  alternatives and the next background monitoring cycle; profile delete reverts requirements.
- Evidence: `docs/evidence/m3-rescue-desktop.png`, `m3-rescue-desktop-viewport.png`,
  `m3-rescue-panel.png`, `m3-rescue-confirm.png`, `m3-rescue-mobile.png`. Desktop and 390 px mobile
  inspected; no horizontal overflow (375 at 390 viewport).

**Root causes found and fixed during corrective actions**

- E2E could not start on Windows because `playwright.config.ts` invoked `.venv/bin/python`; fixed
  with platform-specific absolute interpreter and `cwd`.
- E2E also failed because the E2E DB had not been migrated to the M3 schema and the local
  PostgreSQL container had stopped; restarted container, recreated/migrated/seeded `fogmode_e2e`.
- Legacy alternatives test expected the phrase “no running status was supplied”; timetable-only
  reason text preserves that phrase.

## M4 — AWS Integration (Done locally; cloud blocked)

- AWS CLI 1.46.3, SAM CLI 1.175.0, cfn-lint 1.64.0 installed in `backend/.venv/Scripts`.
- `cfn-lint infrastructure/aws/template.yaml`: clean. `sam validate` (basic and `--lint`): valid.
  `sam build`: passed (temp build dir, not committed).
- `backend/tests/test_aws_integration.py`: 19 passed — HMAC verification, replay/idempotency,
  scheduler lease, Lambda invocation/retry, SNS publish/failure/ack, outbox claim tokens,
  recipient isolation (`SnsDemoRecipientId`), configuration validation.
- Existing implementation covers scheduled monitoring, notifications, retries with DLQ,
  per-recipient isolation, least-privilege IAM, CloudWatch logs/retention, and DLQ alarms in staging.
- Owner setup guide written: `docs/AWS_SETUP_GUIDE.md` (exact parameters, secrets, env vars,
  controlled first deployment, smoke test, rollback, cost/security notes).
- No AWS credentials exist here and no resources were provisioned or deployed. `sam local invoke`
  was not run (needs Docker Lambda image pull and a reachable HTTPS backend).

## M5 — Smart Boarding Navigator (Done)

**Core behaviour**

- Data-driven illustrative train formation per leg (locomotive, coaches labelled B1–B4, pantry and
  luggage vehicles where configured), shown as an illustrative model. Platform stopping positions
  are never invented; the 2D plan states "Platform stopping position unknown".
- Booking per leg: supported class `3A` (AC 3 Tier) only, coach `B1`–`B4`, berth `1`–`64`.
  Unsupported classes or trains show a clear reason. Bookings are stored on the journey leg
  (`booking_class`, `booking_coach`, `booking_seat`, `booking_reference`, `boarding_confirmed_at`).
- Explicit boarding confirmation (`confirm=true` required): marks the leg boarded, sets journey
  monitoring to `completed` when the final leg is confirmed, and suppresses obsolete delay alerts
  and connection alerts for the boarded leg. Replanning (M3) clears booking fields.
- Illustrative 64-berth AC 3 Tier layout: 8 bays × 6 bay berths (lower/middle/upper) + 8 side
  berths (side lower/upper), with an illustrative entrance-to-berth path. Labelled as simulated in
  the API, the scene and the 2D plan.

**Frontend**

- `/journeys/[id]/boarding` — Smart Boarding Navigator page, linked from the journey detail page
  ("Smart boarding").
- Procedural 3D scene (`components/boarding/boarding-scene.tsx`, R3F/drei/three, client-only,
  dynamic import): locomotive, coaches, doors, windows, wheels, bogies, track and platform; orbit
  controls; "Focus booked coach" smooth camera animation; booked coach highlight; interior
  cutaway with berth slabs, booked berth highlight and animated entrance path; canvas-text labels
  with auto-fit text; reduced-motion support; WebGL detection with automatic 2D fallback.
- Accessible 2D plan (`components/boarding/coach-plan-2d.tsx`): formation strip, 8-bay berth grid,
  selected/booked berth highlight, path text and illustrative notices; usable without WebGL and
  readable by screen readers.
- Booking form with berth grid 1–64, save booking, explicit confirmation step, leg tabs, toasts,
  sticky scene panel on desktop, mobile-first layout.
- E2E: `frontend/e2e/boarding.spec.ts` and `frontend/e2e/boarding.mobile.spec.ts` (2 tests passed).

**API additions**

- `GET /api/v1/journeys/{id}/boarding`
- `PUT /api/v1/journeys/{id}/legs/{leg_id}/booking`
- `POST /api/v1/journeys/{id}/legs/{leg_id}/boarding/confirm`

**Verification executed**

- Backend: **175 passed** (170 + 5 in `tests/test_boarding.py`), Ruff clean.
- Frontend: `tsc --noEmit` clean, ESLint clean, production build passed, 40 unit tests passed.
- Migration `f6a7b8c9d0e1_boarding` fresh DB `fogmode_m5_verify`: upgrade → check → downgrade →
  upgrade passed.
- E2E on `fogmode_e2e`: 2 passed (desktop workflow and 390 px mobile viewport).
- Screenshots in `docs/evidence/m5-boarding-*.png` inspected; visual defects (exterior framing,
  clipped interior label, empty scrolled column, leftover toast) fixed and re-captured.

**Evidence**

- `docs/evidence/m5-boarding-exterior.png`, `m5-boarding-focus.png`, `m5-boarding-interior.png`,
  `m5-boarding-plan2d.png`, `m5-boarding-confirm.png`, `m5-boarding-confirmed.png`,
  `m5-boarding-mobile.png`.

**Remaining gaps**

- Real coach geometry and berth availability are not available from data sources; the layout is
  explicitly illustrative.
- No AI provider credentials: M6 must implement provider abstraction and deterministic fallback.

**Git checkpoint**

- M3 commit `4a54a25`, M4 commit `326681e`, M5 commit on branch `m3-rescue-mode` (see `git log`).
