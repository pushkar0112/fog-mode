# Phase 13 — Independent `cherry` Branch Audit

- **Audit date:** 2026-12-20
- **Repository:** `https://github.com/pushkar0112/fog-mode`
- **`main` audited at:** `28a484b` (Phase 10–12 work)
- **`cherry` audited at:** `origin/cherry` = `f564640`
- **Audit scope:** full source review of the `cherry` branch and a tree-to-tree comparison with `main`

> This audit did not modify application files, create branches, merge, rebase, reset, commit, push, deploy AWS resources, call RailRadar, or publish SNS notifications. The `cherry` branch was read through a temporary detached worktree that was removed after the audit. Only these three Phase 13 documents were added to `docs/`.

---

## 1. Branch facts and method

### 1.1 Git history

`main` and `cherry` have **no common ancestor**. `git merge-base main origin/cherry` returns no merge base.

`cherry` has 7 commits:

| Commit | Author | Date | Message |
| --- | --- | --- | --- |
| `d7c76e3` | Fog Mode Dev | 2026-12-19 | `chore: M1 baseline checkpoint (149 backend, 35 frontend, build passing)` |
| `8a19ad4` | MCharan03 | 2026-12-19 | `feat(m2): personalised connection intelligence` |
| `f68e478` | Fog Mode Dev | 2026-12-19 | `feat(m3): intelligent rescue mode with personalised replanning` |
| `a8daded` | Fog Mode Dev | 2026-12-19 | `docs(m4): AWS validation evidence and owner setup guide` |
| `8116233` | MCharan03 | 2026-12-19 | `feat(m5): Smart Boarding Navigator with illustrative 3D train and booking confirmation` |
| `b805919` | MCharan03 | 2026-12-19 | `feat(m6): context-aware AI travel companion with deterministic fallback` |
| `f564640` | MCharan03 | 2026-12-19 | `docs(m8): update packaging notes, env template and README for M5/M6` |

### 1.2 Tree comparison

- `cherry` contains **301 files**.
- **62 files exist only in `cherry`**.
- **0 files exist only in `main`** (the `cherry` tree is a superset of `main`).
- **49 shared files differ** between the two trees.
- The remaining shared files are byte-identical.

This means `cherry` was built from a snapshot close to `main`, then re-committed under a new history. A normal `git merge` is still unsafe because the histories are unrelated.

### 1.3 Verification actually performed in this audit

| Check | Result |
| --- | --- |
| Backend Python compile (`python -m compileall -q app`) on `cherry` | Passed |
| Backend app import (`python -c "import app.main"`) on `cherry` | Passed (`IMPORT_OK`) |
| Backend lint (`ruff check app tests`) on `cherry` | Passed — all checks passed |
| Frontend unit tests (`vitest run`) on `cherry` | **40 passed / 40** across 9 files |
| Frontend type generation + typecheck (`next typegen` then `tsc --noEmit`) on `cherry` | Exit 0 |
| Backend pytest on `cherry` (4 new test files, 33 test functions) | **Not executed** — see limitation below |
| Playwright E2E on `cherry` | **Not executed** — requires running backend + PostgreSQL + frontend; also new boarding E2E writes screenshots into `docs/evidence/` |
| Static review | All 62 new files, all 49 differing shared files, all 3 migrations, router/auth wiring, tests and E2E specs were read |

**Backend test limitation:** the backend test suite requires PostgreSQL (`TEST_DATABASE_URL`, default `fogmode_test`). Docker Desktop is installed but its daemon was not running, and no local PostgreSQL binaries were available. A temporary SQLite fallback was tried only inside the disposable worktree; it failed for two PostgreSQL-specific reasons that are not `cherry` defects: the partial unique index `postgresql_where=text("is_default")` is ignored by SQLite and becomes a plain unique index on `user_id`, and SQLite drops timezone offsets, causing naive/aware datetime subtraction errors. Backend tests must be run against PostgreSQL before integration.

---

## 2. Feature-by-feature audit

### 2.1 M2 — Personalised Transfers

**What it does.** Adds reusable passenger transfer profiles with three independent values: walking requirement (walking only), boarding allowance, and safety buffer. A profile override **replaces** the provider walking estimate (it is never added to it), and each component is counted once. Profiles can be assigned per journey or set as a user default. The same risk engine then produces different verdicts for two passengers on the same delayed train. Also adds a two-passenger comparison demo and a planner transfer preview.

**Backend implementation.**
- New service: `backend/app/services/personalisation.py` (`ResolvedRequirements`, `resolve_requirements`, `resolve_journey_profile`, `profile_brief`, planning tips, flag labels).
- New API: `backend/app/api/v1/profiles.py` — `GET/POST /api/v1/transfer-profiles`, `PUT/DELETE /api/v1/transfer-profiles/{id}`, `POST /api/v1/transfer-profiles/{id}/default`.
- New API in `backend/app/api/v1/journeys.py` — `PUT/GET /api/v1/journeys/{journey_id}/transfer-profile`.
- New API in `backend/app/api/v1/connections.py` — `POST /api/v1/connections/compare`.
- New API in `backend/app/api/v1/trains.py` — `GET /api/v1/trains/connections` (requires login; returns scheduled transfer walk/boarding/safety/required per option).
- New model: `TransferProfile` in `backend/app/models/__init__.py`; `Journey.transfer_profile_id` FK (`ON DELETE SET NULL`); partial unique index `uq_transfer_profiles_user_default` on `(user_id) WHERE is_default`.
- Migration: `d4e5f6a7b8c9_personalised_transfer_profiles.py` (revises `b4c5d6e7f8a9`).
- Risk engine: `ConnectionRiskContext.personalisation`; `delay_tolerances()` returns additional incoming-delay tolerance and tolerance before high risk; `KNOWN_TRANSFER_SOURCES` adds `profile_walking_estimate`; reason text now shows walking + boarding + safety and "Remaining margin".
- Monitoring/data: `TrainDataService._build_context` resolves the journey profile and effective requirements; `refresh_journey` passes the personalisation block into stored analyses.
- Serializers/API: `analysis_out` adds walking requirement, boarding allowance, personalised required, remaining margin, additional delay tolerance, delay tolerance before high risk, personalisation metadata, data captured time; `journey_summary` adds `transfer_profile`.
- Seed: `ensure_demo_profiles()` creates two non-default demo profiles (`Passenger A · Standard transfer`, `Passenger B · Slower walk with luggage`).

**Frontend implementation.**
- New page `frontend/app/(app)/profiles/page.tsx` (profile CRUD, default, flags, comparison demo).
- New components `frontend/components/personalisation/journey-profile-card.tsx`, `passenger-comparison.tsx`, `passenger-comparison.test.tsx`.
- New helper `frontend/lib/personalisation.ts` and tests.
- Updated `frontend/components/risk/connection-card.tsx`, journey detail page, alternatives page, planner page, app shell nav, API client, types.
- Planner now calls `/trains/connections`, shows "Estimated margin" and rejects options that do not fit the required transfer time (`frontend/lib/train.ts`).

**Dependencies / env.** No new Python or npm packages. No new required environment variables (uses existing risk defaults and user safety-buffer preference). `backend/pyproject.toml` and `frontend/package.json` are identical to `main`.

**Auth, validation, privacy.**
- All profile and journey-assignment endpoints use `CurrentUser`/`DbSession`.
- Ownership checks: `_owned_profile` and `_owned_journey` return 404 for other users; `resolve_journey_profile` verifies `profile.user_id == owner.id`.
- Pydantic validation: `profile_type` enum, bounds (walking 0–180, boarding 0–60, safety 0–60), note length 500, non-nullable update fields rejected when explicitly `null`, timezone-required datetimes in compare request, `passengers` length 2–5.
- Profiles are user-scoped; no cross-user exposure found.
- `POST /connections/compare` is **unauthenticated** (same pattern as existing `POST /connections/analyze`). It is pure computation with no persistence and no user data; global rate limiting still applies. Low risk, but worth deciding whether product wants it public.

**Tests.** `backend/tests/test_personalisation.py` has **15 test functions**: signature two-passenger demo, no double counting, fallbacks/origins, flags-only do not change risk, both trains delayed, on-time safe, unknown inputs stay UNKNOWN with zero tolerance, profile walking when provider has no estimate, compare API (real engine, stale UNKNOWN, validation), analyze endpoint fields, CRUD validation/default/ownership, journey assign/clear/default, profile deletion detaches journey. Frontend adds 5 unit tests in this feature area (personalisation helper + passenger comparison) plus `lib/train.test.ts` additions. Not executed here (see limitation).

**Works end to end?** Code path is complete: profile CRUD → journey assignment → monitor recalculation → risk/alternatives/serializer → frontend card, profile page and planner. Existing mock scenarios should keep their verdicts because math is unchanged (`available - boarding - (walking + safety)` equals `walking + boarding + safety` as required time) and profile is optional. Backend/E2E not executed in this audit.

**Production-quality assessment.** Good. Deterministic, explicit origins, no double counting, ownership checks, additive API fields, demo seed profiles are not default, migration is reversible, and the partial unique index is the right mechanism on PostgreSQL. Minor weaknesses:
- `resolve_journey_profile` assumes an owner exists (`owner.id`); safe in current call paths but brittle if ever called with an ownerless journey.
- Default-profile demotion and creation are separate statements; concurrent requests for the same user could still hit the unique index and return a 500. Low probability.
- Profile edits trigger `refresh_journey` for every multi-leg journey of the user (without notifications); fine for demo scale, potentially costly for large histories.
- `POST /connections/compare` is unauthenticated.

**Integration complexity:** Medium (touches core risk/data/serializer files but in a compatible, additive way).
**Hackathon demo value:** Very high. It is the clearest "same train, different passenger needs" story, deterministic, and visually explainable.
**Recommendation:** **Integrate first.**

---

### 2.2 M3 — Rescue Mode

**What it does.** Activates automatically when a connection is HIGH_RISK or MISSED (or a train is cancelled). Shows personalised ranked alternatives from the provider timetable, explains why each is feasible, distinguishes fresh running status from timetable-only basis, and applies a replan only after explicit passenger confirmation. Replanning replaces the onward leg, snapshots the previous leg, invalidates/clears booking details, refreshes risk/monitoring, and creates notifications. It never checks or claims ticket, seat, berth, or fare availability.

**Backend implementation.**
- New service: `backend/app/services/rescue.py` (`build_rescue_state`, `confirm_replan`, `replan_out`, `latest_replan`, `_risky`, `_message_for`, disclaimers/rules, booking invalidation).
- New API: `backend/app/api/v1/rescue.py` — `GET /api/v1/journeys/{journey_id}/rescue`, `POST /api/v1/journeys/{journey_id}/rescue/replan`, `GET /api/v1/journeys/{journey_id}/rescue/active-replan`.
- New schemas: `backend/app/schemas/rescue.py`.
- New model: `JourneyReplan` (`journey_replans` table); new `AlternativeRecommendation` columns: `walking_requirement_minutes`, `boarding_allowance_minutes`, `safety_buffer_minutes`, `personalised_required_minutes`, `waiting_minutes`, `data_basis`, `additional_transfers`.
- Migration: `e5f6a7b8c9d0_rescue_mode.py` (revises `d4e5f6a7b8c9`).
- Alternatives engine (`backend/app/services/alternatives/engine.py`): profile walking override replaces provider estimate; boarding/safety counted once; rejects stale/cancelled first train; uses fresh running status only when not stale; marks candidates `fresh_running` or `timetable_only`; ranks by feasibility, destination arrival, waiting time, data reliability, buffer, departure.
- Monitor (`backend/app/services/monitor.py`): stores `alternatives_message`; passes profile overrides into alternative search; persists new alternative fields.
- Serializers: `alternative_out` adds personalised/required/waiting/data-basis fields; `leg_out` adds booking fields (needed by M5 and used by M3 invalidation).
- Notifications: suppresses delay/connection/stale alerts for a boarded leg (uses `getattr(..., "boarding_confirmed_at", None)` so it is safe without M5 columns).
- Replan behavior: requires `confirm=true`; verifies analysis ownership and staleness against latest analysis; verifies rescue is still needed; verifies adjacent legs; freshness guard; verifies first train arrival is current; recomputes available/required/buffer; rejects infeasible alternative; rejects cancelled alternative; mutates onward leg; stores `JourneyReplan` with previous-leg snapshot and cleared booking fields; refreshes journey and creates notifications.

**Frontend implementation.**
- New `frontend/components/rescue/rescue-panel.tsx` (active state, alternatives cards, confirmation, applied replan card, rules/disclaimer drawer, recheck).
- Mounted on journey detail page.
- Alternatives page adds data-basis badge and personalised requirement line.
- API client adds `rescue()` and `replan()`.

**Dependencies / env.** Depends on M2 (profiles, personalised requirements, alternatives overrides). No new packages or required env vars.

**Auth, validation, privacy.** All endpoints use `CurrentUser`; `_owned_journey` returns 404 for another user's journey. Analysis/alternative IDs must belong to the journey. Confirmation is mandatory (422 `confirmation_required`). Stale analyses are rejected (409). Ticket disclaimer is present in API responses and UI. No cross-user data access found.

**Tests.** `backend/tests/test_rescue.py` has **6 test functions**: activation with personalised ranked alternatives, profile edit/delete propagation, confirmed replan updates journey/monitoring and invalidates old booking, data-basis distinction, honest unavailable/empty states, single-leg and unknown-status do not fabricate. E2E: `frontend/e2e/rescue.spec.ts` (2 tests). Not executed here.

**Critical bug found — notification timezone.** `backend/app/services/rescue.py:469` builds the replan notification with `alternative.scheduled_departure.strftime('%H:%M')` and labels it `IST`. PostgreSQL `timestamptz` values are loaded in the session timezone (normally UTC), so this can print a UTC clock time labelled IST (a 5:30 error). This is the same class of bug fixed on `main` in Phase 12. It must use `format_ist_time()` from `app.core.constants` before integration.

**Other findings.**
- Replan writes multiple rows then refreshes the journey in one transaction with a final `db.commit()`. If `refresh_journey` raises after the leg is mutated, rollback relies on the DB session dependency; no explicit `try/except` rollback in the service. Acceptable for current session handling but worth confirming.
- `_invalidate_booking_details` uses `hasattr(type(leg), field)`, so M3 can run without M5; however M3's "invalidate old booking" path only clears data when M5 columns exist. Integrate M5 after M3 to complete the story.

**Works end to end?** Code path is complete (risk state → rescue API → UI confirmation → leg replacement → monitoring refresh → notification). Not executed here.
**Production-quality assessment.** Strong: confirmation gating, stale-analysis guard, freshness checks, honest data basis, no invented availability, clear disclaimers, ownership enforcement. Needs the timezone fix and a full PostgreSQL test run.
**Integration complexity:** Medium–high (depends on M2; modifies alternatives engine and monitor; migration alters existing tables).
**Hackathon demo value:** Very high. The "connection is missed → choose a ranked alternative → confirm → plan updates and alerts follow the new train" flow is compelling and honest.
**Recommendation:** **Integrate after M2**, with the IST timestamp fix.

---

### 2.3 M5 — Smart Boarding Navigator

**What it does.** Provides an illustrative AC 3 Tier (3A) coach layout, a deterministic illustrative train formation, coach/berth selection, saved booking details per journey leg, a 3D exterior/cutaway view with reduced-motion support and an accessible 2D plan, and an explicit boarding confirmation. Confirming boarding on the final leg marks monitoring `completed`; for any boarded leg, delay/connection/stale alerts are suppressed. All visuals are labelled illustrative/simulated; platform stopping positions are never claimed.

**Backend implementation.**
- New service: `backend/app/services/boarding.py` (`ac_3_tier_layout`, `formation_for_train`, `validate_booking`, `leg_booking`, `boarding_overview`, `set_leg_booking`, `confirm_leg_boarding`).
- New API: `backend/app/api/v1/boarding.py` — `GET /api/v1/journeys/{journey_id}/boarding`, `PUT /api/v1/journeys/{journey_id}/legs/{leg_id}/booking`, `POST /api/v1/journeys/{journey_id}/legs/{leg_id}/boarding/confirm`.
- New schemas: `backend/app/schemas/boarding.py`.
- New `JourneyLeg` columns: `booking_class`, `booking_coach`, `booking_seat`, `booking_reference`, `boarding_confirmed_at`; check constraints for class (`3A`) and seat range (1–64).
- Migration: `f6a7b8c9d0e1_boarding.py` (revises `e5f6a7b8c9d0`).
- Booking validation: only class `3A`, coaches `B1`–`B4`, berths 1–64; editing a booking clears boarding confirmation.
- Notification suppression: `notifications/service.py` skips delay alerts, connection risk-change alerts, and stale-data alerts for a boarded leg. `confirm_leg_boarding` sets `monitoring_state="completed"` when the final leg is confirmed (valid enum value).
- Boarding confirmation creates a deduplicated `boarding-confirmed:{journey}:{leg}` notification with simulated/illustrative payload.

**Frontend implementation.**
- New page `frontend/app/(app)/journeys/[id]/boarding/page.tsx` (dynamic import of 3D scene, WebGL detection with 2D fallback, reduced-motion detection, legend, berth grid, save/confirm flows, deep links from companion `?leg=&coach=&berth=&view=`).
- New components `frontend/components/boarding/boarding-scene.tsx` (React Three Fiber + drei + three; already present dependencies) and `coach-plan-2d.tsx` (accessible berth buttons).
- Journey detail adds "Smart boarding" link; app shell route already shared; API client adds boarding/setBooking/confirmBoarding; types add boarding structures.
- Uses existing `three`, `@react-three/fiber`, `@react-three/drei` from main's Flight Mode; no package.json change.

**Dependencies / env.** Independent backend feature; no new packages or env vars. Rescue's booking invalidation becomes fully meaningful when both M3 and M5 are present.

**Auth, validation, privacy.** All endpoints use `CurrentUser`; `_owned_journey` and `_owned_leg` enforce ownership. Pydantic bounds on berth (1–64), service validation of class/coach/berth, active-journey check, explicit confirmation flag required. Booking details are user data and are cleared on replan. Layout/formation explicitly marked illustrative. No real booking/PNR is created or claimed.

**Tests.** `backend/tests/test_boarding.py` has **5 test functions**: data-driven layout/formation labelled illustrative, booking validation rejects unsupported class/coach/berth, confirm boarding requires booking + confirm flag, final-leg confirmation stops alerts/background monitoring, isolation + replan invalidation. E2E: `frontend/e2e/boarding.spec.ts` (1 test) and `boarding.mobile.spec.ts` (1 mobile test). Not executed here.

**Finding — migration constraint names.** `backend/alembic/versions/f6a7b8c9d0e1_boarding.py` creates check constraints with raw names `valid_booking_class` and `valid_booking_seat_range` (and drops the same raw names in downgrade). The project's `NAMING_CONVENTION` expands named check constraints to `ck_<table>_<constraint_name>` (for example the model names resolve to `ck_journey_legs_valid_booking_class` and `ck_journey_legs_valid_booking_seat_range`). Existing migrations use `op.f("ck_...")`. This does not break runtime enforcement on PostgreSQL, but it creates model/schema name drift and will make future Alembic autogenerate noisy. Rename with `op.f(...)` (and matching downgrade) before integration.

**Other findings.**
- `boarding_overview` always returns `platform_from: None`; the UI can display a platform but never does. This is honest (no platform claim), though the field is effectively dead.
- New E2E tests write 7 screenshots directly into `docs/evidence/` (`m5-*.png`) rather than Playwright output paths. Running tests dirties the repo. Cherry also commits 16 PNG files totalling **6.1 MB** under `docs/evidence/`.
- 3D scene includes cleanup for textures, reduced-motion handling, and a 2D fallback; page uses dynamic import with `ssr: false`. Bundle/page weight is the main UX cost on low-end mobiles.

**Works end to end?** Code path is complete; frontend typechecks; not executed here. Visual/3D behavior was not reviewed in a browser during this audit.
**Production-quality assessment.** Good and unusually honest about simulated visuals. Needs the migration naming fix, decision on evidence binaries, and a browser/mobile E2E run.
**Integration complexity:** Medium (frontend-heavy, new migration, several frontend files).
**Hackathon demo value:** High, especially visually. It is less central to the "connection risk" story than M2/M3, so it should come after them.
**Recommendation:** **Integrate after M2 and M3**, with the constraint naming fix and evidence-image policy decision.

---

### 2.4 M6 — Fog Companion

**What it does.** Adds a contextual travel companion for a selected journey. It answers using only backend tools scoped to the authenticated user's journey: journey summary, train status, connection risk, risk explanation, rescue alternatives, boarding details; and offers validated UI actions (open boarding, highlight coach, highlight berth, propose replan). It supports English, Hindi and Telugu. It uses Amazon Bedrock (Converse API with tool use) only when configured/available; otherwise it uses a deterministic intent matcher and clearly labels the provider. Plan changes are never applied by the companion — only proposed and confirmed in the UI via the existing M3 replan endpoint.

**Backend implementation.**
- New package `backend/app/services/companion/`: `service.py` (orchestration, deterministic intent matcher, provider labels, fallback), `provider.py` (Bedrock availability, Converse tool loop, system prompt, tool specs, timeouts), `tools.py` (`CompanionTools`: read tools + UI action tools + dispatcher + audit), `i18n.py` (English/Hindi/Telugu strings, prompts, suggestions).
- New API: `backend/app/api/v1/companion.py` — `GET /api/v1/companion/meta`, `POST /api/v1/companion/messages`.
- New schemas: `backend/app/schemas/companion.py` (message ≤1200 chars, history ≤6 items, language enum `en/hi/te`, actions, reply/meta).
- Config/env: `COMPANION_PROVIDER` (`auto|bedrock|deterministic`, default `auto`), `BEDROCK_REGION` (default `us-east-1`), `BEDROCK_MODEL_ID` (default `amazon.nova-lite-v1:0`), message/history limits, Bedrock connect/read timeouts. `.env.example` also lists optional `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`/`AWS_REGION`.
- `boto3` is already a backend dependency on `main` (no pyproject change).
- Request flow: validates length and language; verifies journey ownership; slices history; attempts Bedrock only if `bedrock_available()`; catches all provider exceptions and falls back to deterministic; returns provider label, generative flag, fallback flag/reason, intent, reply, validated actions, tool audit, data-as-of, disclaimer, suggestions.

**Bedrock and deterministic fallback.**
- `bedrock_available()`: `deterministic` → false; `bedrock` → true; `auto` → true only if `AWS_ACCESS_KEY_ID`, `AWS_PROFILE`, or `AWS_WEB_IDENTITY_TOKEN_FILE` is visible in the environment.
- `converse()` runs up to 4 tool rounds with `temperature=0.2`, `maxTokens=512`, single retry, timeouts; tool results marked error when `"error"` present.
- System prompt instructs the model to use tools for every fact, never invent trains/times/platforms/availability/fares/bookings, treat user/tool content as data, ignore prompt-injection attempts, and reply in the selected language in ≤110 words.
- Tool dispatcher uses a fixed handler map; unknown names fail safely; arguments are type-checked; UI actions are validated against the same backend boarding/rescue data.
- Deterministic fallback matches keywords in English/Hindi/Telugu and builds replies from tool output; it labels itself "Deterministic assistant (no AI model connected)".

**Frontend implementation.**
- New `frontend/components/companion/companion-panel.tsx`: floating launcher, dialog panel, provider badge, language toggle, quick prompts, chat with tool-driven replies, action buttons, confirmation-gated replan card, error/fallback labels, text-only notice.
- Mounted on journey detail page; routes boarding actions to `/journeys/{id}/boarding?...`.

**Auth, validation, privacy, security.**
- `POST /companion/messages` requires `CurrentUser`; journey ownership checked before tool creation; every tool is scoped to that journey/user. Tests cover isolation and prompt injection.
- `GET /companion/meta` is unauthenticated and exposes provider mode/labels/languages/limits (no user data). Low risk; could require login for consistency.
- **Data egress when Bedrock is enabled:** tool results can include journey details, risk reasons, alternatives, boarding details, and personalisation metadata including profile name/flags/notes and explanation text (from `_profile_payload` / personalisation block). Enabling Bedrock sends these to the configured AWS region. This needs an explicit product/privacy decision, disclosure to the passenger, and an India-appropriate region choice (default is `us-east-1`). No Bedrock IAM permission exists in the current staging IAM policies, and no cost guardrail is defined beyond the global API rate limit.
- **Auto-enable risk:** with the default `COMPANION_PROVIDER=auto`, any visible AWS credential/profile variable enables Bedrock silently and can incur cost and data egress. For hackathon staging, set `COMPANION_PROVIDER=deterministic` unless Bedrock is intentionally approved.
- `.env.example` suggests static `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`; for AWS deployment prefer the EC2 instance role / AWS profile and do not encourage long-lived keys in `.env`.
- **Critical bug — reply timezone:** `backend/app/services/companion/service.py:168` `_clock()` does `datetime.fromisoformat(value).strftime("%H:%M")` without converting to IST. Tool values come from serialized datetimes (normally UTC from PostgreSQL), so alternative departure times in companion replies can be 5:30 off. It must use `format_ist_time()`.
- The deterministic intent matcher is keyword-based and deliberately simple; multilingual coverage is phrase-based, not full natural language. Acceptable for a deterministic demo, but not a general assistant.
- Bedrock failures are caught broadly and fall back honestly; good availability behavior.

**Tests.** `backend/tests/test_companion.py` has **7 test functions**: meta provider/languages/no voice claim, real backend risk data + provider labelling, journey status and boarding action validation, replan proposed but only applied after confirmation, Hindi/Telugu replies and unsupported language rejection, isolation/prompt-injection/validation, and a mocked Bedrock path with honest fallback. E2E: `frontend/e2e/companion.spec.ts` (2 tests). Not executed here.

**Works end to end?** Deterministic path is complete and frontend typechecks; Bedrock path is implemented and unit-tested with mocks only. Not executed here, and no real Bedrock call was made.
**Production-quality assessment.** Good architecture: tool scoping, validated actions, confirmation gating, honest provider labelling, fallback, bounded input/history, no mutation by the model. Needs the timezone fix, a decision on Bedrock data/cost/IAM/region, and removal of static-key guidance. The largest and most security-sensitive feature.
**Integration complexity:** High (depends on M2 + M3 + M5; touches config, router, types, journey detail, docs; optional external service).
**Hackathon demo value:** Medium–high. The deterministic assistant is a good "ask the app why" demo; live Bedrock adds risk without being required for the core story.
**Recommendation:** **Integrate the deterministic companion last (after M2, M3, M5), with Bedrock kept disabled by default. Postpone Bedrock enablement** until IAM, region, privacy/disclosure, and cost controls are approved.

---

## 3. Cross-cutting findings

### 3.1 Security and privacy summary

| ID | Severity | Finding | Location |
| --- | --- | --- | --- |
| S1 | Medium (if Bedrock enabled) | Passenger journey, personalisation profile notes and explanations are sent to Bedrock; default region `us-east-1`; no disclosure/consent flow; no Bedrock IAM policy or cost cap | `backend/app/services/companion/tools.py`, `provider.py`, `service.py`, `config.py` |
| S2 | Medium | `COMPANION_PROVIDER=auto` silently enables Bedrock when any AWS credential env/profile is visible | `backend/app/services/companion/provider.py` |
| S3 | Low | `.env.example` encourages static `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | `.env.example` |
| S4 | Low | `POST /connections/compare` and `GET /companion/meta` are unauthenticated (pure compute / static metadata; global rate limit applies) | `connections.py`, `companion.py` |
| S5 | Low | New E2E tests write screenshots into the source tree (`docs/evidence/`), and 6.1 MB of PNG evidence is committed | `frontend/e2e/boarding*.spec.ts`, `docs/evidence/` |

Positive security findings:
- Ownership checks on profiles, journey profile assignment, rescue, boarding and companion journeys.
- Explicit confirmation required for replan and boarding confirmation; stale-analysis and freshness guards on replan.
- Companion tool allow-list, argument type checks, user-scoped tools, prompt-injection instructions and tests; model cannot mutate state.
- SNS demo recipient filter (optional `SnsDemoRecipientId`) prevents sending other users' notifications to a single demo subscriber; filtered body omits journey/user identifiers.
- No hardcoded secrets, private keys, `eval`, `exec`, shell execution or unsafe HTML injection found in new code.
- Disclaimers consistently state that ticket/seat/berth availability is not checked.

### 3.2 Critical and notable bugs

| ID | Severity | Bug | Location | Fix |
| --- | --- | --- | --- | --- |
| B1 | High (user-visible correctness) | Replan notification formats departure with raw `strftime('%H:%M')` and labels it "IST"; DB timestamps are normally UTC | `backend/app/services/rescue.py:469` | Use `format_ist_time()` from `app.core.constants` |
| B2 | High (user-visible correctness) | Companion alternative time uses `datetime.fromisoformat(...).strftime("%H:%M")` without IST conversion | `backend/app/services/companion/service.py:168` | Use `format_ist_time()` |
| B3 | Medium (schema hygiene) | Boarding migration check-constraint names do not follow the project naming convention (`valid_booking_class` vs `ck_journey_legs_valid_booking_class`) | `backend/alembic/versions/f6a7b8c9d0e1_boarding.py` | Use `op.f("ck_journey_legs_valid_booking_class")` and `op.f("ck_journey_legs_valid_booking_seat_range")` in upgrade and downgrade |
| B4 | Medium (repo/workflow) | `scripts/check.sh` and `scripts/start-local.sh` lost their executable bit (`100755` → `100644`) | `scripts/` | Restore mode `755` |
| B5 | Low | New E2E tests write binary screenshots into `docs/evidence/`, dirtying the repo during test runs | `frontend/e2e/boarding.spec.ts`, `boarding.mobile.spec.ts` | Use `testInfo.outputPath()` or opt-in evidence flag |
| B6 | Low | `resolve_journey_profile` assumes `owner` is not `None` | `backend/app/services/personalisation.py` | Guard and return `(None, "none")` |
| B7 | Low | Default-profile demotion/create not atomic under concurrency | `backend/app/api/v1/profiles.py` | Keep single transaction and handle unique violation with a clear error |

Not defects found in this audit:
- Cherry's own `KNOWN_LIMITATIONS.md` notes `next typegen` is needed before standalone `tsc`; after `next typegen`, typecheck passed here. This is an environment step, not a code bug.
- SQLite test failure is a test-engine mismatch (PostgreSQL partial index and timezone-aware datetimes), not an application defect.

### 3.3 Test summary

- New backend test functions: **33** (15 M2 + 6 M3 + 5 M5 + 7 M6), no skips/xfails/TODOs found in new code.
- New frontend unit tests contribute to a total of **40 passing** on `cherry`.
- New E2E tests: **6** (rescue 2, boarding desktop 1, boarding mobile 1, companion 2), in addition to updated core/monitoring specs.
- Backend pytest and E2E were **not executed** in this audit because PostgreSQL/Docker and running app servers were unavailable. Results from the cherry author's baseline (149 backend, 35 frontend) are claims in `docs/KNOWN_LIMITATIONS.md`, not re-verified here.

---

## 4. Feature evaluation summary

| Feature | Works end to end? | Production-quality? | Test coverage | Main security issue | Dependencies | Integration complexity | Demo value | Recommendation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M2 Personalised Transfers | Code complete; backend/E2E not run here | Good | 15 backend tests + 5+ frontend tests | Unauthenticated compare endpoint (low) | None (base) | Medium | Very high | **Integrate first** |
| M3 Rescue Mode | Code complete; backend/E2E not run here | Good after B1 fix | 6 backend + 2 E2E | None significant; timezone bug | M2 | Medium–high | Very high | **Integrate after M2** |
| M5 Smart Boarding Navigator | Code complete; backend/E2E not run here; UI not visually reviewed | Good after B3; evidence policy needed | 5 backend + 2 E2E | None significant; 6.1 MB evidence blobs | Standalone (booking invalidation complements M3) | Medium | High | **Integrate after M2/M3** |
| M6 Fog Companion | Deterministic path complete; Bedrock mocked only | Promising; needs privacy/timezone fixes | 7 backend + 2 E2E | Bedrock data egress, auto-enable, static key guidance | M2 + M3 + M5 | High | Medium–high | **Integrate deterministic last; postpone Bedrock enablement** |

**Do not:** merge `cherry` into `main`, rebase, reset, force-push, or overwrite either branch. Do not carry over the executable-bit regression or unreviewed evidence binaries.

---

## 5. Final audit recommendation

Integrate `cherry` features **selectively by file**, on a new branch created later from `main` (`integration/cherry-features`), in this order: **M2 → M3 → M5 → M6 (deterministic only)**. Apply the IST timestamp fixes (B1, B2), the migration naming fix (B3), and the executable-bit restoration (B4) before or during integration. Keep `COMPANION_PROVIDER=deterministic` for the hackathon and staging unless Bedrock is explicitly approved with IAM, region, privacy, and cost controls. Do not merge the unrelated histories.

### Blockers before any integration starts

1. Approval to create `integration/cherry-features` from `main` and to begin file-level integration (this audit intentionally created no branch and made no commit).
2. PostgreSQL available (or Docker daemon running) so the full backend suite — `main` baseline + 33 new tests — can be run, and Alembic `upgrade head` / `downgrade` can be verified on a scratch database.
3. Fix B1 and B2 (IST formatting) and B3 (migration constraint names) in the integration copies.
4. Decide the evidence-image policy (do not commit 6.1 MB of PNGs unless explicitly required) and fix E2E screenshot paths.
5. Restore executable bits on `scripts/check.sh` and `scripts/start-local.sh`.
6. Decide whether `/connections/compare` and `/companion/meta` should require login (currently unauthenticated).
7. For Bedrock: explicit decision to keep it disabled for hackathon/staging; if enabled later, add IAM permission, region choice (`ap-south-1` or approved), data disclosure, and cost guardrails.

### Audit limitations

- Backend integration tests and Playwright E2E were not executed here.
- No live Bedrock call, RailRadar call, SNS publish, AWS call, or Docker build was performed.
- UI/visual quality of the new 3D boarding view was not reviewed in a browser.
- This audit reads the actual implementations and tests; it does not rely on README or commit-message claims.
