# Fog Mode — Master Execution Plan

## Winter Midnight release · M7 and M8

[Final release checks](RELEASE.md) supersede the milestone records below. Source baseline is `cherry` at `f564640`. Display controls, journey summaries, companion access and fit-to-screen boarding scenes are included. Use [Windows setup](../WINDOWS.md) and the [recording plan](HACKATHON_DEMO_SCRIPT.md).

## Earlier milestone history


Source of truth for milestone progress. Only mark a milestone **Done** when it has execution
evidence recorded in [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md).

## Baseline recovery

| Item | Status | Evidence |
| --- | --- | --- |
| Workspace inspection (no `.git`, no `.venv`, no `node_modules`) | Done | M1 source tree present under `D:\Hackathon\FogMode-M1` |
| Local Python 3.12 virtualenv created (`backend/.venv`) | Done | Python 3.12.12, project installed with dev extras |
| Frontend dependencies installed (`npm ci`) | Done | 529 packages |
| M1 backend tests reproduced | Done | 149 passed, Ruff clean |
| M1 frontend tests reproduced | Done | 35 passed, ESLint clean, TypeScript clean after `next typegen`, production build passed |
| Git baseline checkpoint | Done | `main` commit `d7c76e3`; work continues on branch `m2-personalised-intelligence` |

## Milestones

| Milestone | Scope | Status | Notes |
| --- | --- | --- | --- |
| M0 | Baseline verification | Done (previous agent); re-verified in this pass | See baseline table above |
| M1 | Correctness and reliability | Done (previous agent); re-verified in this pass | All 149 backend + 35 frontend tests passed unchanged before M2 edits |
| M2 | Personalised connection intelligence | **Done** | See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) |
| M3 | Intelligent Rescue Mode | **Done** | Personalised alternatives, automatic activation, confirmed replanning, monitoring update, booking invalidation, integrated journey UI; verified and committed. See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) |
| M4 | Meaningful AWS integration | **Done (local/validated; cloud blocked)** | AWS CLI, SAM CLI and cfn-lint installed; SAM validate/lint/build and 19 AWS integration tests passed; setup guide added. No cloud deployment (no credentials, no chargeable provisioning). See [AWS_SETUP_GUIDE.md](AWS_SETUP_GUIDE.md) |
| M5 | Premium 3D Smart Boarding Navigator | **Done** | Data-driven formation, procedural 3D train and AC 3 Tier cutaway, booked coach focus, accessible 2D plan, booking + explicit boarding confirmation updating journey state and suppressing obsolete alerts; verified and committed. See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) |
| M6 | Context-aware AI travel companion | **Done** | Provider abstraction (Bedrock when available) + deterministic fallback + 10 backend tools + structured UI actions + English/Hindi/Telugu; verified and committed. See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) |
| M7 | Winter Midnight and accessibility | Implemented | See RELEASE.md for tested devices and limits. |
| M8 | Package and evidence | Local release | See RELEASE.md and the recording guide. |

## M2 delivery checklist

- [x] Transfer profile persistence (model, migration, constraints, partial unique default index)
- [x] Profile CRUD API with ownership isolation and validation
- [x] Journey-level profile assignment + default profile fallback + automatic recalculation
- [x] Deterministic engine extended with personalised required time, remaining margin, additional delay tolerance
- [x] No double counting: profile walking replaces provider estimate; each component counted once
- [x] Flags never infer mobility or change numbers automatically; planning tips only
- [x] Explanation of origins, freshness and provenance in API + UI
- [x] Signature comparison endpoint running the real backend engine for Passenger A and B
- [x] Journey detail selector and connection card personalisation display
- [x] Seeded editable demo profiles
- [x] Backend tests (15 new, 164 total), frontend unit/component tests (5 new, 40 total)
- [x] Migration upgrade/check/downgrade/upgrade on a fresh database
- [x] Desktop + mobile visual inspection of `/profiles` and `/journeys/[id]`
- [x] Docs and evidence screenshots

## Ordered next work (M3 → M8)

1. **M3 Rescue Mode**: Extend alternatives engine to include personal transfer profile in ranking and
   feasibility. Add `POST /journeys/{id}/connections/{analysis_id}/replan` with explicit confirmation,
   persisted chosen alternative, invalidation of obsolete connection monitoring, and a recovery panel
   on `/journeys/[id]` and `/alternatives`. Never claim a booking is made; label timetable-only vs
   fresh-running-data alternatives.
2. **M4 AWS**: Validate `infrastructure/aws/template.yaml` and the Lambda handler, run local mocks
   (tests already exist in `backend/tests/test_aws_integration.py`), record honest deployment status.
3. **M5 Boarding Navigator**: Add data-driven AC 3 Tier coach layout, seat validation, Three.js scene
   (lazy, reduced-motion, 2D fallback), boarding confirmation API that stops obsolete alerts.
4. **M6 AI companion**: Provider abstraction (Bedrock preferred), tool layer over existing services,
   deterministic fallback, structured UI actions, multilingual messages, no cross-user access.
5. **M7 UI/UX + accessibility**: Winter Midnight token pass, Simple/Advanced modes, keyboard/screen
   reader checks, contrast checks, full visual review.
6. **M8 Packaging**: README, architecture diagram, launcher, Docker, env examples, seed, verification
   report, limitations, licences, submission write-up, under-3-minute demo script; clean package.
