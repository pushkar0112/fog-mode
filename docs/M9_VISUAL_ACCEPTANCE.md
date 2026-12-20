# M9 visual acceptance

Screenshots are in [m9-screens](m9-screens/). Dashboard captures cover 1920 × 1080, 1366 × 768, 768 × 1024, 390 × 844 and 360 × 800 in both themes. Desktop captures cover the landing page, dashboard, planner, journeys, risk, alternatives, notifications, profiles, flights, demo, settings, login and registration.

Dashboard mobile and desktop, demo, planner, alternatives and settings screenshots were inspected. Navigation and text fit in the inspected views. Some supplemental detail and boarding captures were taken before the final dashboard priority change. Journey details, Rescue Mode, boarding and Companion were also spot-checked at desktop and mobile sizes. Full interaction and contrast inspection across every screen remains outstanding. Full visual acceptance is therefore pending.

## Measurements

[Browser measurements](m9-screens/measurements.json) record navigation plus screenshot elapsed time and horizontal overflow at capture. These production-server observations include navigation, heading readiness and screenshot overhead. A comparable pre-M9 performance baseline and integrated-GPU profiling were not collected. The [before dashboard](m9-screens/before-dashboard-1366.png) is from the earlier release evidence, with different demo data. The [after dashboard](m9-screens/-dashboard-1366-dark.png) uses the current build.

## Reproduction

Run the frontend on port 3100 with its backend available, then run `node scripts/m9-capture.cjs` from the repository root. Set CHROME_PATH if using a separately installed Chromium executable.
