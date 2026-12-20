# Fog Mode · recording plan

Aim for 2 minutes 40 seconds. Use the fictional timetable throughout. Before recording open Demo Lab, run all scenarios, check that B4 and B2 are in the illustrative formation and prepare the SAM terminal. Leave account identifiers, secrets and personal data off screen.

| Time | Show | Narration |
|---|---|---|
| 00:00–00:14 | Demo Lab → On time | You are going home for the holidays. Fog has delayed your train to Chennai. Your next train still leaves at one. Can you make the change with your family and luggage? |
| 00:14–00:38 | Demo Lab → +45 min → show both margins | The same 45-minute delay leaves both passengers 45 minutes. One needs 30 minutes and has 15 to spare. The other needs 48 minutes and is three minutes short. A passenger chooses their walking allowance. We never infer it from age. |
| 00:38–00:57 | Planner → Load demo route → Create journey → Activate monitoring | These are simulated trains from Bengaluru to Vijayawada via Chennai. Fog Mode checks both legs, includes a boarding allowance and shows where every minute went. |
| 00:57–01:18 | Apply +75 minutes. Show Rescue Mode, choose and confirm a service | Now the first train arrives at 12.45. The next train looks close, but we are 15 minutes short. Here is a later service that fits. Only the passenger can change the plan. We do not sell tickets or promise seats. |
| 01:18–01:43 | Smart boarding → Leg 2 → B2 → 20 → Save booking. Return to the journey and ask “Show my coach and berth in 3D” | After checking the new ticket, I enter the new details. The companion opens the correct coach and berth. This is an illustrative layout. Passengers must still check station displays. |
| 01:43–01:59 | Interior cutaway → 2D plan → confirm boarding | A lightweight numbered plan is available too. When I confirm boarding, the application stops obsolete alerts for this leg. |
| 01:59–02:13 | Demo Lab → select Scenario A → inject stale status | Even the on-time journey needs a fresh update. Fog Mode marks it unverified and asks the passenger to recheck. |
| 02:13–02:40 | SAM template and local build output, mocked SNS retry test, then dashboard | We built the scheduled monitoring function with AWS SAM. EventBridge triggers Lambda, the backend checks journeys and an outbox tracks SNS delivery. We verified SAM locally and simulated retries. This demo uses local data and the labelled deterministic assistant. Our goal is to give passengers time to act before the connection disappears. |

For local AWS evidence, run the commands in [AWS setup](AWS_SETUP_GUIDE.md). Use a disposable test database for the mocked integration tests. Do not show staging as deployed without live evidence.
