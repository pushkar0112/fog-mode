# Fog Mode — Phase 10C Final Readiness Report

Date: 2026-12-18
Repository: `/Users/pushkarbhuyar/Documents/fogmode`

## 1. Executive summary

Phase 10C added admin-only SNS outbox inspection and requeue operations, fixed an audit gap where a requeue request that skipped all rows created no audit record, and verified the AWS SAM template and the full local regression suite.

Local verification passed:

- Backend: **144 passed**
- Frontend unit tests: **34 passed**
- Playwright E2E: **11 passed**
- SAM: `sam validate --lint` **passed**, `sam build` **passed**
- Alembic fresh database: head `b4c5d6e7f8a9`, `alembic check` **no drift**
- Ruff, ESLint, TypeScript, and production frontend build: **all passed**

No AWS resources were created or deployed. No CloudFormation changeset was run. No SNS messages were sent. No RailRadar quota was consumed. No commit or push was made.

**Verdict: READY AFTER SPECIFIED BLOCKERS.** The code, migrations, tests, and SAM package pass local verification. Real AWS deployment still requires the approved account/region, HTTPS backend, Secrets Manager secret, alarms/budget, and a real post-deployment smoke test. The detailed blockers are in Section 10.

## 2. What was verified

### 2.1 Outbox administration

- `GET /api/v1/admin/notifications/outbox` is admin-only. It supports `status` filtering and limits results to 1–100 rows.
- `POST /api/v1/admin/notifications/outbox/requeue` is admin-only. Cookie-authenticated writes require CSRF; cross-origin writes are rejected.
- Requeue accepts 1–100 explicit outbox IDs and a 3–500 character reason. Passing only whitespace, an empty list, or an unknown status returns `422`.
- Only rows with status `failed` are requeued. Rows with status `delivered` are always skipped as `already_delivered` and are never changed. `pending`, `processing`, and missing IDs are skipped and reported.
- Requeue locks selected rows with `SELECT ... FOR UPDATE`, so active delivery workers using `FOR UPDATE SKIP LOCKED` cannot claim the same row during the requeue transaction.
- Requeue resets only failed rows: status `pending`, `attempt_count=0`, claim token/lease cleared, last error and last attempt cleared.
- Every accepted requeue request creates a persistent `admin_audit_logs` record. A request that requeues rows writes one audit record per requeued row; a request that skips every row writes one request-level audit record with the requested IDs and skip reasons.
- Audit records contain the admin actor ID/email, action, outbox ID when applicable, reason, and previous status/attempt/error details. They do not contain passenger identity data.
- A requeued row is claimable by the next Lambda invocation with a fresh attempt count. Delivered rows cannot be claimed again.
- If `SNS_OUTBOX_ENABLED=false`, requeue returns `409 sns_outbox_disabled` and changes nothing.
- Passenger access returns `403`. Admin authentication, RBAC, and CSRF behavior are covered by tests.

### 2.2 AWS SAM infrastructure

Validated `infrastructure/aws/template.yaml` with SAM CLI 1.175.0 in an isolated temporary environment:

- `sam validate --lint --template infrastructure/aws/template.yaml --region ap-south-1` → **passed**
- `sam build --template infrastructure/aws/template.yaml --build-dir /tmp/fogmode_sam_build --region ap-south-1` → **Build Succeeded**

Template review:

- EventBridge rule uses configurable `MonitoringScheduleExpression` (default `rate(5 minutes)`).
- `ScheduleState` accepts `ENABLED` or `DISABLED`; the first deployment can use `DISABLED` so no scheduled execution starts before smoke tests.
- Lambda role has least-privilege permissions: logs on its own log-group streams, `secretsmanager:GetSecretValue` on the provided secret ARN, `sns:Publish` on the generated topic, and `sqs:SendMessage` on the generated DLQ.
- EventBridge invoke permission is scoped to the monitoring rule ARN.
- SQS DLQ has 14-day retention, SQS-managed SSE, and a queue policy allowing `events.amazonaws.com` `sqs:SendMessage` only when `aws:SourceArn` matches the monitoring rule.
- EventBridge target retry policy: 2 attempts, 3600 seconds maximum event age. Lambda async invoke config also has 2 attempts, 3600 seconds, and on-failure DLQ destination.
- Lambda runtime is `python3.12` on x86_64, timeout 30 seconds, memory 128 MB, reserved concurrency 1.
- CloudWatch log group has configurable retention (default 14 days) and tags.
- Resource tags are present on SNS, SQS, log group, IAM role, Lambda, and EventBridge rule.
- Template contains no hardcoded account IDs, credentials, secret values, or region.
- No extra AWS resources are provisioned. Backend hosting and PostgreSQL are outside this SAM template.

Build warning: `requirements.txt file not found. Continuing the build without dependencies.` This is expected because the handler uses the standard library and runtime-provided `boto3`, and no packaging error occurred.

### 2.3 End-to-end notification flow

Trace verified by code inspection and automated tests:

1. The monitoring scheduler or internal endpoint runs the existing monitoring cycle and detects a journey needing an alert.
2. `NotificationService` creates the deduplicated notification.
3. When `SNS_OUTBOX_ENABLED=true`, `enqueue_sns_notification()` writes a pending `notification_delivery_outbox` row in the same transaction/savepoint as the notification.
4. EventBridge invokes Lambda with an event ID.
5. Lambda validates the event, signs the request with HMAC-SHA256, and calls the HTTPS internal monitoring endpoint.
6. The backend validates the raw-body signature, timestamp skew, and event-ID header; records the event ID for idempotency; runs the cycle; and returns a claimed `delivery_batch`.
7. Lambda publishes each claimed item to SNS with `fogmode_notification_id` and a PII-free message.
8. Lambda acknowledges delivered or failed results with the claim token to the HMAC-protected delivery endpoint.
9. Failed rows remain retryable up to `SNS_OUTBOX_MAX_ATTEMPTS`; SNS failure raises a retryable Lambda error; expired claim leases can be reclaimed.
10. A duplicate completed EventBridge event returns the stored result as `duplicate: true`, does not rerun the monitoring cycle, and still claims pending outbox rows.

Additional verified behavior:

- HMAC uses canonical string `timestamp + "\n" + event_id + "\n" + raw_body` and `hmac.compare_digest`.
- Missing, bad, tampered, old, and future signatures or timestamps are rejected with `401`; unset secret fails closed with `503`.
- Event IDs are limited to 128 characters; duplicate event insertion is protected by a PostgreSQL unique key.
- Notification deduplication uses existing unique constraints and outbox insertion shares the notification transaction.
- Failure-injection test confirms that an SNS failure followed by a retry with the same EventBridge event ID still delivers the pending notification without losing it or running the cycle twice.

### 2.4 Regression and existing functionality

Train Mode and Flight Mode were not redesigned. The existing E2E suite passed all 11 tests, including planner, monitoring lifecycle, risk transitions, notifications, Train Mode workflows, Flight Mode desktop/mobile, and auth. No Flight Mode files were modified.

## 3. Files changed

Phase 10C changes and final verification updates:

- `backend/app/api/v1/admin.py` — admin outbox inspection and requeue endpoints.
- `backend/app/schemas/admin.py` — requeue request validation.
- `backend/app/services/notifications/outbox.py` — outbox listing and safe requeue with persistent audit logging, including audit for zero-row requeue requests.
- `backend/app/models/__init__.py` — `NotificationDeliveryOutbox` and `AdminAuditLog` models.
- `backend/alembic/versions/b4c5d6e7f8a9_admin_audit_logs.py` — persistent admin audit log migration.
- `backend/tests/test_outbox_admin.py` — RBAC, CSRF, validation, audit, delivered-row guard, skip behavior, requeue claim tests.
- `infrastructure/aws/template.yaml` — `ScheduleState` parameter and the Phase 10B.1 retry/DLQ/tag improvements.
- `docs/PHASE_10C_AWS_DEPLOYMENT_PREFLIGHT.md` — preflight validation, operations, cost, and deployment details.
- `docs/PHASE_10C_FINAL_READINESS_REPORT.md` — this report.
- `docs/DEPLOYMENT_CHECKLIST.md` — operator deployment and smoke-test checklist.
- `docs/ARCHITECTURE.md` — outbox admin recovery note and document references.

Existing uncommitted Phase 10B.1 files remain in the workspace and were not committed: `.env.example`, `backend/app/api/v1/internal.py`, `backend/app/core/internal_auth.py`, `backend/app/core/config.py`, `backend/app/services/monitoring_scheduler.py`, `backend/app/services/notifications/service.py`, `backend/app/api/v1/router.py`, `backend/pyproject.toml`, earlier migrations `f2a3b4c5d6e7` and `a3b4c5d6e7f8`, `backend/tests/test_aws_integration.py`, `backend/tests/test_railradar.py`, `docs/PHASE_10B_AWS_INTEGRATION_REPORT.md`, `docs/PHASE_10_STAGING_READINESS_REPORT.md`, and `portfolio/`. These are pre-existing/untracked workspace changes, not new Phase 10C commits.

## 4. Tests executed and actual results

| Check | Command / scope | Actual result |
| --- | --- | --- |
| AWS integration tests | `tests/test_aws_integration.py` | **18 passed** |
| Admin outbox tests | `tests/test_outbox_admin.py` | **3 passed** |
| Full backend pytest | Mock provider, scheduler disabled, isolated `fogmode_test` | **144 passed**, 1 existing Starlette/httpx deprecation warning |
| Ruff | `backend/app`, `backend/tests`, `backend/scripts/phase9_load_test.py`, Lambda handler | **All checks passed** |
| Alembic fresh temp DB | `alembic upgrade head`, `alembic current`, `alembic check` | Head **`b4c5d6e7f8a9`**, **no drift**, exit 0 |
| Frontend Vitest | `npm test -- --run` | **34 passed** (7 files) |
| ESLint | `npm run lint` | **Exit 0** |
| TypeScript | `npx tsc --noEmit` | **Exit 0** |
| Production build | `npm run build` | **Success** (16 app routes + `/_not-found`) |
| Playwright E2E | Desktop + mobile, temporary seeded DB on ports `18041`/`13041` | **11 passed** in 8.2s |
| SAM validate | `sam validate --lint ... --region ap-south-1` | **Passed** |
| SAM build | `sam build ... --build-dir /tmp/fogmode_sam_build --region ap-south-1` | **Build Succeeded** |

No failures remain. The backend tests used mocks/fakes and local PostgreSQL only. No real RailRadar requests or real SNS publishes were made. Live quota remained 2026-12 `used=5`, `remaining=491`.

## 5. Security findings

### Verified controls

- **Authentication and RBAC:** admin endpoints require the admin role through `AdminUser`; passengers receive `403`. Existing auth/RBAC/IDOR tests pass.
- **CSRF and CORS:** cookie-authenticated unsafe methods require a matching double-submit CSRF token; disallowed origins are rejected. Bearer-token requests do not use CSRF cookies.
- **HMAC verification:** SHA-256 HMAC over timestamp, event ID, and raw body; constant-time comparison with `hmac.compare_digest`; secret must be at least 32 characters when set; unset backend secret fails closed with `503`.
- **Timestamp and replay:** default 300-second skew; persistent unique event ID receipt in PostgreSQL prevents rerunning the cycle for duplicate events.
- **Input validation:** Pydantic limits requeue IDs to 1–100, validates UUIDs, limits reason to 3–500 characters, and validates list status filters and limits. SQLAlchemy parameter binding prevents SQL injection.
- **Sensitive data:** SNS messages exclude passenger email, name, user ID, and tokens. Outbox API responses expose delivery IDs/status/errors only. Audit logs store the admin actor, outbox ID, reason, and previous delivery metadata, not passenger identity. HMAC secrets and signatures are not logged.
- **Rate limiting:** existing PostgreSQL-backed rate limiter applies to API routes, with a separate auth limit. Internal endpoints use HMAC, not passenger cookies.
- **AWS IAM and resource policies:** least-privilege role, secret ARN scoped, SNS publish scoped to topic, SQS policy scoped to EventBridge rule ARN, no hardcoded secrets, no public SNS subscriptions.
- **Outbox safety:** claim-token guard, lease expiry, skip-locked claim query, max attempts, and delivered-row requeue guard prevent stale workers or operators from incorrectly marking or requeueing delivered rows.

### Findings and residual risks

- **Fixed during this verification:** an accepted requeue request that skipped all rows previously created no persistent audit record. Added a request-level `admin_audit_logs` record for zero-row requeue requests and a regression test.
- **Low/medium operational risk:** warm Lambda containers cache the HMAC secret in memory. Rotating the secret requires updating the backend and forcing a Lambda cold start; document and operate accordingly.
- **Medium operational risk:** no CloudWatch alarms or DLQ redrive are included in the template. Add alarms for Lambda errors, DLQ depth, and failed/exhausted outbox rows before or during staging setup.
- **No critical or high-severity code finding was identified in local review.** Real AWS IAM/resource-policy behavior and network exposure have not been tested in a live account.

## 6. AWS infrastructure validation

- SAM CLI was not installed globally. It was installed in an isolated temporary Python 3.12 environment for validation and removed afterward.
- Commands and actual results are listed in Section 4. Both exited 0.
- No scheduled execution was enabled. The template supports `ScheduleState=DISABLED` for the first deploy.
- No template changes were needed to make validation or build pass. `ScheduleState` was added as a controlled-deployment safeguard.
- No unnecessary resources are present in the template: SNS topic, SQS DLQ and policy, CloudWatch log group, Lambda role, Lambda function, Lambda event-invoke config, EventBridge rule, Lambda invoke permission. Backend hosting and PostgreSQL are separate.

## 7. Notification delivery workflow — at-least-once limitation

SNS delivery is **safe at-least-once with deduplication**, not exactly-once.

- If SNS accepts a publish but the backend acknowledgement fails or is lost, the outbox row can be reclaimed after its lease expires and published again.
- If an operator requeues an old failed row whose original SNS publish actually succeeded, a duplicate SNS message may be delivered.
- SNS Standard topics do not provide strict deduplication.

Subscribers should deduplicate using the `notification_id` field in the JSON message and the `fogmode_notification_id` SNS message attribute. For example, an email/webhook consumer should store processed notification IDs and ignore repeats. The backend also enforces notification dedupe keys for in-app alerts, but SNS Standard delivery itself remains at-least-once.

## 8. Known limitations

- No real AWS deployment, live Lambda invocation, real SNS delivery, or real SQS DLQ redrive has been tested.
- Maximum attempts leave rows in `failed` state for manual inspection; there is no automatic requeue scheduler.
- Admin requeue requires `SNS_OUTBOX_ENABLED=true` and an admin user; there is no bulk “requeue all” action by design.
- Warm Lambda secret cache requires a cold start after secret rotation.
- No automatic SNS subscription, KMS CMK, CloudWatch alarm, or DLQ redrive is created by the template.
- Existing Phase 10A staging items remain outside this work: HTTPS/TLS ingress, managed PostgreSQL backups, trusted proxy configuration, staging secrets, non-root backend image, and protecting/limiting OpenAPI docs.
- Cost estimates are approximations based on stated usage and public list prices; actual bills depend on region, free-tier eligibility, data transfer, and subscriber endpoints.

## 9. AWS cost assumptions

Assumptions: `ap-south-1`, EventBridge every 5 minutes = 8,640 invocations/month, Lambda 128 MB at about 1 second average = ~1,106 GB-s/month, low demo volume up to 1,000 SNS publishes and 1,000 email deliveries/month, no real SMS, low DLQ traffic, ~17 MB CloudWatch Logs/month with 14-day retention, one Secrets Manager secret. Backend hosting and PostgreSQL are outside the SAM template and shown separately only for planning.

| Resource in template | Free-tier assumption | Paid list-price estimate | Notes |
| --- | --- | --- | --- |
| EventBridge scheduled rule | AWS scheduled rules often no charge | **$0–$0.01/month** | Conservative upper bound if charged at ~$1/M events; verify current regional pricing. |
| Lambda | 1M requests + 400,000 GB-s/month free | **~$0.02/month** beyond free tier | $0.20/M requests and ~$0.0000167/GB-s. |
| SNS Standard topic | 1M publishes + 1,000 email deliveries/month free | **$0–$0.03/month** at low volume | Paid ~$0.50/M publishes; email ~$2/100k after 1,000 free; HTTP ~$0.06/100k after 100k free. SMS excluded; country/carrier rates vary. |
| SQS DLQ | 1M requests/month free for all customers | **$0–<$0.01/month** | ~$0.40/M standard requests after free tier. |
| CloudWatch Logs | If within applicable free tier, $0 | **<$0.05/month** | Approx. $0.50/GB ingest and $0.03/GB-month storage after free tier; verify region. |
| Secrets Manager | Trial only, not permanent free | **~$0.40/month** | $0.40/secret-month plus low API calls; Lambda caches secret in warm containers. |
| **Template subtotal** | Low-volume staging | **~$0.45–$0.70/month** | Excludes real SMS, taxes, data transfer, support, NAT, ALB, RDS, backend hosting. |
| Backend hosting (not in template) | Provider-dependent low/free tiers | **~$5–$25/month** | Small always-on container/instance. |
| PostgreSQL hosting (not in template) | Local/self-hosted $0 incremental or managed low tier | **~$15–$30/month** typical small managed; $0 if existing/local | Not created by this stack. |

Cost drivers and safeguards:

- Deploy with `ScheduleState=DISABLED`; enable only after approval.
- Keep the 5-minute or slower schedule.
- Set backend `MONITORING_SCHEDULER_ENABLED=false` to avoid a second scheduler.
- Keep `TRAIN_DATA_PROVIDER=mock`; RailRadar quota manager defaults to 500/month with a 25-request emergency reserve.
- Keep Lambda reserved concurrency 1, timeout 30 seconds, memory 128 MB.
- Keep outbox max attempts 5, batch limit 50, claim lease 60 seconds.
- Keep 14-day log retention and `LOG_LEVEL=INFO`.
- Use no real SMS/email subscribers during initial testing.
- Add AWS Budgets and alarms for Lambda errors, DLQ depth, and failed/exhausted outbox rows.
- Avoid unapproved ALB, NAT gateway, RDS, or other network/database resources.

## 10. Remaining blockers

1. **AWS account and region approval:** target account, deployment role, `ap-south-1` (or chosen region), and budget owner must be approved.
2. **HTTPS backend endpoint:** staging backend must be reachable over HTTPS; Lambda rejects non-HTTPS URLs. Internal endpoints should also be restricted at ingress/network level.
3. **Production/staging secrets:** create the Secrets Manager HMAC secret and configure backend `INTERNAL_HMAC_SECRET` with the same value; configure `AUTH_SECRET_KEY`, database credentials, and secrets outside source control.
4. **Staging admin user and migrations:** run migrations to `b4c5d6e7f8a9`, bootstrap an admin user for outbox operations, and verify database availability/backups.
5. **SAM CLI installation:** install SAM CLI persistently on the operator workstation; validation here used a temporary isolated environment.
6. **Monitoring and alarms:** add AWS Budget, billing alarm, Lambda error alarm, DLQ depth alarm, and failed/exhausted outbox visibility. The template does not create alarms.
7. **Real post-deployment smoke test:** validate IAM, Secrets Manager access, SNS topic, outbox acknowledgements, CloudWatch logs, DLQ, and idempotency in the approved account.
8. **SNS subscriptions:** decide whether any test subscriber is needed; do not configure real passenger email/SMS without consent and cost approval.
9. **Existing Phase 10A blockers:** TLS/ingress, managed PostgreSQL backups, trusted proxy IP configuration, non-root backend image, and OpenAPI docs protection remain.

None of these blockers are hidden by the passing local tests. They require account/environment setup or operator approval.

## 11. Exact deployment prerequisites

- AWS account and region selected, with least-privilege deployment role; root user not used.
- AWS CLI and SAM CLI installed and configured for the target account/region.
- AWS Budget and billing alarm configured.
- HMAC secret created in Secrets Manager with a 32+ character random value; ARN recorded.
- Backend deployed at an HTTPS URL with:
  - `APP_ENV=staging`
  - `DATABASE_URL` pointing to migrated database
  - `AUTH_SECRET_KEY` (32+ characters), secure cookies, no demo fallback, non-wildcard CORS
  - `INTERNAL_HMAC_SECRET` matching Secrets Manager
  - `SNS_OUTBOX_ENABLED=true`
  - `SNS_OUTBOX_MAX_ATTEMPTS=5`, `SNS_OUTBOX_CLAIM_LEASE_SECONDS=60`, `SNS_OUTBOX_BATCH_LIMIT=50`
  - `TRAIN_DATA_PROVIDER=mock`, `RAILRADAR_API_KEY=` for initial demo
  - `MONITORING_SCHEDULER_ENABLED=false`
- Database migrated to Alembic head `b4c5d6e7f8a9`.
- Staging admin user bootstrapped for outbox inspection/requeue.
- SNS subscriber decision documented; no real passenger endpoints for initial smoke tests.
- `sam validate --lint` and `sam build` passing on the exact deployment template.
- Explicit operator approval before enabling EventBridge schedule.

Deployment sequence is captured step by step in `docs/DEPLOYMENT_CHECKLIST.md`.

## 12. Final readiness verdict

**READY AFTER SPECIFIED BLOCKERS**

The application code, database migrations, outbox recovery, audit logging, tests, and SAM packaging are ready for a controlled staging deployment after the blockers in Section 10 are closed. This is a local verification verdict only. No AWS resources exist from this work, and real AWS behavior remains unverified until the approved deployment and smoke tests are performed.
