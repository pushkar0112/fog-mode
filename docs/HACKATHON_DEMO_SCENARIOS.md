# Fog Mode — Hackathon Demo Scenarios

All scenarios use the local mock provider. No live RailRadar request and no real SNS message is made.
Seeded data: 10 stations, 10 fictional trains, 5 journeys. Times are shown in IST.

## Core scenarios

Base connection: FM1001 arrives Chennai (MAS) at 11:30; FM2001 departs at 13:00 from platform 3.
Transfer walk: 12 minutes. Boarding cutoff: 10 minutes. Safety buffer: 8 minutes.

| Scenario | Injected delay | Estimated arrival | Available | Buffer | Verdict |
| --- | --- | --- | --- | --- | --- |
| A | 0 min | 11:30 | 90 min | +60 min | Safe |
| B | 45 min | 12:15 | 45 min | +15 min | Caution |
| C | 75 min | 12:45 | 15 min | -15 min | High risk |
| D | 95 min | 13:05 | -5 min | -35 min | Missed |

Formula used for every scenario:

- available = connecting departure - first train estimated arrival
- usable = available - boarding cutoff
- required = platform transfer + safety buffer
- buffer = usable - required

## What each scenario demonstrates

### Scenario A - Safe

- First train on time.
- Buffer is large and positive.
- No alternatives search is triggered.

### Scenario B - Caution

- Moderate delay.
- Buffer is small but positive.
- Shows a tight but usable transfer.
- No alternatives search is triggered.

### Scenario C - High risk

- Major delay.
- Buffer is negative.
- Alternatives search runs and returns feasible recovery trains.
- Monitoring state becomes "disrupted".

### Scenario D - Missed

- Arrival is after the onward train's boarding cutoff.
- Verdict is Missed with minutes past cutoff.
- Alternatives search runs and returns feasible recovery trains.

## Additional demonstration controls

### Custom delay

- Inject any delay from 0 to 240 minutes on a selected journey.
- Replaces the prior status snapshot for that train and date.
- Risk, alternatives, and notifications recompute.

### Stale status injection

- Injects a status captured 35 minutes ago.
- The 15-minute freshness limit is exceeded.
- Verdict becomes Unverified (UNKNOWN).
- The old estimate is still shown for context but is not trusted.

### Reset

- Resets the first train to on time.
- Risk recomputes and monitoring returns to active when applicable.

## Honest UNKNOWN states

Fog Mode returns Unverified when any of these is missing or invalid:

- Estimated arrival of the first train.
- Platform transfer time.
- Status capture timestamp.
- Status older than the stale limit (15 minutes by default).
- Cancelled train.

A missing value is never treated as zero.

## Alternative trains

- Alternatives are searched only for High risk and Missed verdicts.
- Results come from the provider timetable between the first train's estimated arrival and 12 hours later.
- Each option is marked feasible, marginal, or infeasible using the same buffer logic.
- If no service exists, the UI shows an explicit "no services found" message.
- No seat inventory or fare data is modelled or claimed.

## Notification behaviour (mocks)

- Notifications are created for delay increase, risk change, stale data, and alternatives.
- Each notification uses a dedupe key, so repeated identical refreshes do not duplicate alerts.
- Re-entering a previous risk state creates a new alert because the analysis id is part of the key.
- No real email or SMS is sent. The default channel is logging.

## Reset and replay

1. Demo lab: click "Run all scenarios" to re-inject fresh status for A-D.
2. Journey page: click "Reset to on time".
3. Full reset: `make reset-db && make seed`.

## Expected test coverage

- Backend: 144 tests passed.
- Frontend unit: 34 tests passed.
- Playwright E2E: 11 tests passed (desktop and mobile).
- Risk engine tests cover midnight crossings, stale data, cancellations, and negative buffers.
