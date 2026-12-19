# Fog Mode — Hackathon Demo Script (3 minutes)

Audience: first-time judges. Environment: local app at http://localhost:3000 with simulated data.
No live RailRadar calls and no real SNS messages are used. Every screen is labelled as simulated.

## Before you record (setup, not counted)

1. Start the app: `./scripts/start-local.sh`.
2. Open http://localhost:3000.
3. Open the demo lab at /demo.
4. Click "Run all scenarios". Wait for "All scenarios applied".
5. Keep one browser tab on /demo and one on /journeys.

## 3-minute script

### 0:00-0:15 - Problem and promise

Say: "Fog Mode answers one question before you travel: will I make my connection?"
Say: "It calculates a buffer in minutes, explains the maths, and only suggests trains that exist in the timetable."
Point to the landing page banner: "This demo is fully simulated."

### 0:15-0:40 - Enter two connecting trains

1. Open /planner.
2. Click "Load demo route".
3. Show the route: Bengaluru (SBC) -> Chennai (MAS) -> Vijayawada (BZA).
4. Show the first leg choices and the connecting leg choices.
5. Point out that an infeasible connecting train is disabled.
6. Click "Create journey & analyze".
7. Land on the journey detail page.

Say: "The passenger enters two trains. Fog Mode resolves each timetable and checks that the connection is physically possible."

### 0:40-1:00 - Safe connection

1. Open the Scenario A journey from /journeys or /demo.
2. Show the verdict "Safe".
3. Open "Why this result?" / risk view.
4. Show buffer = +60 minutes.

Say: "First train on time. Plenty of buffer after the walk and the boarding cutoff."

### 1:00-1:30 - Delayed first train and risk

1. Use the demo controls on the journey page: click "+75 min".
2. Wait for "75 min delay simulated".
3. Show verdict changes to "High risk".
4. Show buffer = -15 minutes.

Say: "A 75-minute delay leaves a negative buffer. The risk engine recomputed the same formula with the new estimate."

Explain the four numbers on screen:
- Transfer time: 12 minutes walk between platforms.
- Boarding cutoff: 10 minutes before departure.
- Safety buffer: 8 minutes passenger margin.
- Data freshness: "Just now".

### 1:30-1:50 - Missed connection

1. Click "+95 min" (or open Scenario D).
2. Show verdict "Missed".
3. Show "The boarding cutoff was passed by 15 minute(s)."

Say: "The estimated arrival is after the onward train's boarding cutoff, so the connection is impossible."

### 1:50-2:15 - Alternatives from real timetable data

1. Stay on the missed connection journey.
2. Show "Feasible alternatives".
3. Point to FM2005, FM2002, FM4001 with buffers.

Say: "Alternatives come only from the provider timetable. If no train exists, Fog Mode says so. It never invents inventory."

### 2:15-2:40 - Honest UNKNOWN state

1. Open the demo lab or a journey.
2. Click "Inject stale status (35 min old)".
3. Show verdict "Unverified" / UNKNOWN.

Say: "A 35-minute-old status is outside the 15-minute freshness limit. Fog Mode refuses to guess and shows Unverified instead of Safe."

Optional: mention missing transfer time also yields Unverified.

### 2:40-2:55 - Notifications

1. Open /notifications.
2. Show delay, risk change, and alternative alerts.
3. Re-apply the same scenario and show no duplicate alert.

Say: "Alerts are deduplicated by key. Refreshing status cannot flood the notification centre."

### 2:55-3:00 - Reset and close

1. Click "Reset to on time" or "Reset" on a scenario card.
2. Say: "Every scenario resets and replays identically. All data is simulated."

## Reset and replay

- Demo lab: "Run all scenarios" re-injects fresh status for A-D.
- Journey page: "Reset to on time" clears the injected delay.
- Database reset: `make reset-db && make seed` (only if needed).

## Do not show

- AWS, staging, or deployment screens. They are not part of this demo.
- Any claim that data is live. It is simulated.
