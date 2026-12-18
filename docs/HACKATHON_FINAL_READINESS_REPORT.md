# Fog Mode — Hackathon Final Readiness Report

Date: 2026-12-18
Repository: /Users/pushkarbhuyar/Documents/fogmode

## 1. Executive summary

Fog Mode is ready for a local hackathon demo and submission.
The passenger journey, risk calculation, alternatives, notifications, and mobile layout were verified.
No AWS resources were provisioned, deployed, committed, or pushed.

Verdict: READY FOR HACKATHON DEMO (LOCAL).

## 2. Passenger journey audit

Verified end to end:

1. Landing page explains the product and simulated data.
2. Planner lets a passenger build a one-train or two-train journey.
3. Infeasible connecting trains are disabled in the planner.
4. Journey detail shows legs, transfers, risk, alternatives, and demo controls.
5. Monitoring can be activated, paused, resumed, and stopped.
6. Risk view shows full arithmetic and thresholds.
7. Alternatives page shows provider-sourced recovery options.
8. Notification centre shows deduplicated alerts.
9. Settings persist passenger preferences.

## 3. Two connecting trains

Verified:

- Planner accepts a route with a change station.
- First and connecting legs are resolved from the timetable.
- Connection feasibility is checked before submission.
- Journey detail shows both legs and the transfer point.
- Risk is calculated per connection.

## 4. Delayed first train

Verified:

- Demo controls inject a delay on the first train.
- Status snapshot is replaced for that train and date.
- Risk recomputes with the new estimated arrival.
- Monitoring state changes to disrupted on High risk or Missed.

## 5. Connection risk calculation

Verified:

- Formula: available, usable, required, buffer.
- Five verdicts: Safe, Caution, High risk, Missed, Unverified.
- Deterministic score and thresholds.
- Breakdown persisted with inputs, formula, calculation, and thresholds.
- UI shows "Why this result?" with the arithmetic.

## 6. Transfer time, boarding cutoff, safety buffer, data freshness

Verified and displayed:

- Transfer walk time in minutes.
- Boarding cutoff minutes.
- Safety buffer minutes.
- Status freshness in seconds and human-readable form.
- Stale status changes the verdict to Unverified.

## 7. Alternative trains

Verified:

- Alternatives are requested only for High risk or Missed.
- Results come from the provider timetable.
- Each option shows buffer and feasibility.
- No alternatives are invented.
- UI shows an explicit message when no service exists.

## 8. Honest UNKNOWN state

Verified:

- Missing estimated arrival yields Unverified.
- Missing transfer time yields Unverified.
- Stale status (older than 15 minutes) yields Unverified.
- Cancelled train yields Missed.
- Missing values are never treated as zero.

## 9. Notification behaviour (mocks)

Verified:

- Delay, risk change, stale, and alternative notifications are created.
- Dedupe keys prevent duplicate alerts on repeated refreshes.
- Re-entering a state creates a new alert.
- Default channel is logging; no real email or SMS.
- Backend tests cover notification creation and deduplication.

## 10. Interface understandability

Verified:

- Landing page states the product and simulated data.
- Every journey card shows verdict, trains, delay, and status.
- Risk view explains each number.
- Demo lab explains what to look for.
- Timestamps in backend reasons now use IST to match the UI.
- Simulated data is labelled on every screen.

## 11. Responsive behaviour on mobile

Verified:

- Playwright mobile tests pass.
- Mobile navigation drawer works.
- Key screens (dashboard, planner, journey, risk, alternatives, notifications) fit without horizontal overflow.
- Manual viewport check at 390x844 completed.

## 12. Tests run

| Check | Result |
| --- | --- |
| Backend pytest | 144 passed, 1 warning |
| Frontend Vitest | 34 passed |
| Playwright E2E | 11 passed (desktop and mobile) |
| Ruff | All checks passed |
| TypeScript | Passed |
| ESLint | Passed |
| Production build | Passed |
| Backend Python compile | Passed |

## 13. Code change in this phase

- backend/app/core/constants.py: added IST timezone and formatting helpers.
- backend/app/services/risk_engine/engine.py: risk reasons now show IST times.
- backend/app/services/alternatives/engine.py: alternative reasons now show IST times and dates.
- backend/app/services/notifications/service.py: alternative notification times now use IST.

No other feature changes were made.

## 14. Remaining blockers

These are outside the hackathon demo scope:

1. AWS staging is not provisioned.
2. No real railway provider is configured; mock provider is used.
3. No real notification channel is configured.
4. No production authentication or multi-tenancy.
5. No fare or seat availability model.

None of these block the local demo.

## 15. Recommended recording sequence

1. Show landing page and simulated-data banner.
2. Build a two-train journey in the planner.
3. Show Scenario A (Safe).
4. Inject +75 minutes and show High risk with arithmetic.
5. Show Scenario D (Missed) and alternatives.
6. Inject stale status and show Unverified.
7. Show notifications and deduplication.
8. Reset a scenario and replay.
9. End on mobile view of the journey page.

## 16. Final verdict

READY FOR HACKATHON DEMO AND SUBMISSION (LOCAL).

All required demo steps are supported by existing features and verified by tests.
