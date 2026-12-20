# Fog Mode · Winter Midnight release

The M7 and M8 patch was applied directly to the original cherry history at `f564640`. The backup branch is `backup/pre-m7-m8`.

## Start and demonstrate

1. Open the project directory. With Docker Desktop in Linux mode, follow [Windows setup](../WINDOWS.md). Seeding replaces prior demo passenger journeys.
2. Open Transfer profile to demonstrate +15 and −3 minutes for passengers on the same train. Return to the planner, load the demo route, create a journey and reset the incoming train to on time.
3. Activate monitoring and apply a 75-minute delay. Compare later trains in Rescue Mode, choose one and confirm. This updates the saved plan. It does not change a railway ticket.
4. Open Smart boarding, select the second leg and save example coach B2 and berth 20. Ask Fog Companion to show your berth. Check the cutaway and 2D layout before confirming.
5. Use the demo lab to inject an old status and verify the Unverified verdict. The sample journey and train status are shared across local demo sessions. Reset before each replay.

## Integration checks on 20 December 2026

All 182 backend tests, 40 frontend tests and 20 Playwright tests passed. Both display persistence and disruption through boarding passed three additional runs each. ESLint, TypeScript and the production build passed. Pytest reported one Starlette test client deprecation warning.

The Windows checkout was unavailable. The Linux checkout uses the original Git parent and an isolated PostgreSQL 16.2 cluster. All 13 migrations applied to an empty database and Alembic found no schema drift. Ruff checked the whole backend. The migration functions retain identical Python syntax trees. The AWS replay test now creates an upcoming journey relative to the endpoint clock, so an expired fixture cannot silently bypass monitoring.

The companion launcher sits in the journey page flow so it cannot cover transfer controls. The Rescue Mode profile text wraps and its refresh button passed browser actionability checks at widths of 360, 390, 1366 and 1920 pixels. Boarding tests write temporary captures under frontend/test-results to keep the tracked screenshots stable.

The test server used mock train data, the deterministic companion and manual monitoring cycles. External AWS services and Windows startup were outside this run.

## Original release verification environment

Tests used a disposable PostgreSQL 16 cluster, separate test and browser databases, Python 3.12, a production Next.js build and Chromium with software WebGL. The live services were disabled. Playwright used the installed Chromium executable and pre-started services instead of downloading a browser in the repository. No passenger credentials were used.

- Fresh migration to the boarding schema and Alembic drift check passed. Ruff passed. The backend passed 182 tests, with one Starlette test-client deprecation warning.
- The frontend passed 40 unit tests, TypeScript, ESLint and the production build.
- All 20 desktop and mobile Playwright tests passed, bringing the total to 242 tests. Three additional consecutive runs covered disruption, passenger confirmation and boarding.
- Refreshing a saved journey could close Fog Companion during replanning. The page now retains its cached journey while fetching the update. The browser test checks that the confirmation remains visible.
- AWS SAM validated the template with lint and built MonitoringLambda. AWS integration tests use mocks. No cloud resources were provisioned. See [AWS setup](AWS_SETUP_GUIDE.md).
- An early repeated journey test timed out on an already disrupted route. The test now resets the simulated status before monitoring and waits for the new delay acknowledgement before choosing a service. Three consecutive replays passed.
- [Visual evidence](release-evidence/) covers 13 screens at 1920 × 1080, 1366 × 768, 390 × 844 and 360 × 800. No horizontal page overflow above two pixels was detected in these captures. Dedicated boarding images include the exterior, coach focus, cutaway, plan and confirmation.
- The initial mobile companion launcher was obstructed by bottom navigation. The revised mobile layout uses an inline launcher, and the browser regression checks focus and Escape dismissal. Simple mode hides secondary statistics and increases control sizes. Light and midnight themes persist locally.

## Limits

This is a simulated hackathon demonstration. No real seat inventory, physical boarding position, fare or booking is verified. Cloud Bedrock, SNS delivery, real railway data, microphone input and physical-device speech playback are unverified. Read aloud needs a compatible installed voice. Docker Desktop and Windows were not available for this verification. The browser checks are not a complete WCAG audit.

[Submission text](HACKATHON_SUBMISSION_WRITEUP.md) · [Recording guide](HACKATHON_DEMO_SCRIPT.md) · [Detailed limitations](KNOWN_LIMITATIONS.md)
