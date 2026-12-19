# Fog Mode — Phase 10C AWS Deployment Preflight

Date: 2026-12-18
Scope: preflight review and preparation for the first controlled AWS staging deployment. No AWS resources were created or changed. No CloudFormation changesets were run. No deployment, commit, or push was made. No RailRadar quota was consumed. No real SNS messages were sent. Flight Mode was not modified.

---

## 1. Validation results

### SAM CLI availability and validation

AWS SAM CLI was not installed globally on this machine. It was installed temporarily in an isolated Python 3.12 virtual environment (`/tmp/fogmode_sam_cli_venv`, version **1.175.0**) to run validation without changing the project or global Homebrew packages. The temporary environment and build output were removed after validation.

Commands executed:

```bash
cd /Users/pushkarbhuyar/Documents/fogmode

/tmp/fogmode_sam_cli_venv/bin/sam validate --lint \
  --template infrastructure/aws/template.yaml \
  --region ap-south-1

/tmp/fogmode_sam_cli_venv/bin/sam build \
  --template infrastructure/aws/template.yaml \
  --build-dir /tmp/fogmode_sam_build \
  --region ap-south-1
```

Results:

| Command | Result |
| --- | --- |
| `sam validate --lint` | **Passed** — `/Users/pushkarbhuyar/Documents/fogmode/infrastructure/aws/template.yaml is a valid SAM Template` |
| `sam build` | **Passed** — `Build Succeeded`, function `MonitoringLambda`, runtime `python3.12`, architecture `x86_64` |

The build printed: `requirements.txt file not found. Continuing the build without dependencies.` This is expected: the Lambda handler uses the Python standard library and the `boto3` package included in the AWS Lambda runtime. No packaging error was found.

No template changes were needed for validation. One small template improvement was added during this preflight: the optional `ScheduleState` parameter (`ENABLED` or `DISABLED`, default `ENABLED`) lets the first deployment start with the EventBridge schedule disabled.

For a persistent local macOS installation, the documented Homebrew commands are:

```bash
brew tap aws/tap
brew install aws-sam-cli
sam --version
```

Alternatively, use the official AWS SAM CLI macOS installer from the AWS documentation. Then run the same `sam validate --lint` and `sam build` commands above. `aws-cli/2.38.1` is already installed.

### Local regression results

| Check | Result |
| --- | --- |
| Full backend pytest | **144 passed** (1 existing Starlette/httpx deprecation warning) |
| AWS integration tests (`tests/test_aws_integration.py`) | **18 passed** |
| Admin outbox tests (`tests/test_outbox_admin.py`) | **3 passed** |
| Backend Ruff | **All checks passed**, including Lambda handler |
| Alembic fresh temporary DB | `upgrade head` + `alembic check` passed; head `b4c5d6e7f8a9`; no drift |
| Live RailRadar quota | Unchanged: 2026-12 `used=5`, `remaining=491` |
| Temporary migration DB | Created and dropped; no temporary database left behind |

Frontend, Playwright, and production build were verified in Phase 10B.1 immediately before this preflight. No frontend files were changed in Phase 10C.

---

## 2. Required AWS account setup

The deployer needs an AWS account and an IAM role/user with permission to create and update the stack resources. Do not use the root user.

Required permissions for the deployment role include:

- CloudFormation stack create/update/delete and changeset permissions.
- IAM role and inline policy create/update/delete for the Lambda execution role.
- Lambda function, permission, event-invoke configuration, and concurrency permissions.
- EventBridge rule permissions.
- SNS topic permissions.
- SQS queue and queue policy permissions.
- CloudWatch Logs log group permissions.
- Secrets Manager read for the existing HMAC secret ARN (the template does not create the secret).
- PassRole for the Lambda execution role.

Account prerequisites before deployment:

1. Confirm the target AWS account and billing owner.
2. Enable AWS Budgets and a billing alarm before creating resources.
3. Create the HMAC secret in AWS Secrets Manager in the chosen region (see Section 4).
4. Confirm the Fog Mode backend is reachable at an HTTPS URL. The Lambda handler rejects non-HTTPS backend URLs except localhost test URLs.
5. Decide whether the SNS topic will have any subscribers. For the first smoke test, use no real passenger email or SMS endpoints; use no subscribers or an approved test endpoint only.
6. Confirm a staging admin user exists in Fog Mode for outbox operations. Admin recovery endpoints require the `admin` role.
7. Confirm the target database has run Alembic migrations through `b4c5d6e7f8a9`.
8. Confirm `SNS_OUTBOX_ENABLED=true` on the backend and `MONITORING_SCHEDULER_ENABLED=false` for the AWS staging process, so AWS is the only scheduler.

---

## 3. Region selection

Suggested region: **`ap-south-1` (Mumbai)**.

Reasons:

- The application uses India-oriented railway data and the `Asia/Kolkata` station timezone.
- Lower network latency from India to the backend and users when the backend is also in India.
- SNS, SQS, Lambda, EventBridge, CloudWatch Logs, and Secrets Manager are available in the region.
- Keeps the stack, secret, and operational commands in one region.

Checks before choosing the final region:

- The backend hosting region may differ; confirm cross-region latency and data-transfer cost.
- Confirm the chosen region supports the required services and the `python3.12` Lambda runtime.
- Pass `--region` to every SAM and AWS CLI command. The template does not hardcode a region, account ID, or ARN.
- If the backend and database are in another region, place Lambda and SNS near the backend to avoid unnecessary network latency; keep Secrets Manager in the Lambda region.

---

## 4. Required secrets

Never commit real values. Never place secret values in the SAM template or Lambda environment variables.

| Secret | Where it is stored | Requirement |
| --- | --- | --- |
| Internal HMAC secret | AWS Secrets Manager; same value as backend `INTERNAL_HMAC_SECRET` | At least 32 random characters. Recommended JSON: `{"hmac_secret":"<32+ random characters>"}`. |
| Backend auth secret | Backend secret manager/environment `AUTH_SECRET_KEY` | At least 32 characters; required for production gates. Use a different secret from the HMAC secret. |
| Database password | Backend/database secret manager | Strong password; not placed in Lambda. |
| RailRadar API key | Backend secret manager only if live data is approved | Leave empty for `TRAIN_DATA_PROVIDER=mock`. Do not consume quota during preflight. |

Create the HMAC secret before deployment (example only; generate a random value locally and do not leave it in shell history):

```bash
aws secretsmanager create-secret \
  --region ap-south-1 \
  --name fogmode/staging/internal-hmac-secret \
  --secret-string '{"hmac_secret":"<32+ random value>"}'
```

Record the returned ARN and pass it to the stack as `MonitoringHmacSecretArn`.

Important operational note: the Lambda handler caches the loaded HMAC secret in memory for the life of a warm execution environment. If the secret is rotated, update the backend secret and force a Lambda cold start (for example, update a non-secret environment variable or redeploy the stack) so warm containers do not keep using the old value.

For local Lambda tests only, `FOGMODE_HMAC_SECRET` may be set directly. Do not use that shortcut in deployed AWS.

---

## 5. Required environment variables

### Backend staging environment

```text
APP_ENV=staging
DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<database>
AUTH_SECRET_KEY=<32+ random characters; different from HMAC secret>
AUTH_COOKIE_SECURE=true
AUTH_ALLOW_DEMO_FALLBACK=false
CORS_ORIGINS=https://<frontend-host>
INTERNAL_HMAC_SECRET=<same 32+ character value stored in AWS Secrets Manager>
INTERNAL_HMAC_MAX_SKEW_SECONDS=300
INTERNAL_EVENT_STALE_SECONDS=600
SNS_OUTBOX_ENABLED=true
SNS_OUTBOX_MAX_ATTEMPTS=5
SNS_OUTBOX_CLAIM_LEASE_SECONDS=60
SNS_OUTBOX_BATCH_LIMIT=50
TRAIN_DATA_PROVIDER=mock
RAILRADAR_API_KEY=
MONITORING_SCHEDULER_ENABLED=false
```

Notes:

- `AUTH_COOKIE_SECURE=true`, `AUTH_ALLOW_DEMO_FALLBACK=false`, and a non-wildcard `CORS_ORIGINS` keep the staging deployment consistent with production-style security gates.
- `SNS_OUTBOX_ENABLED=true` enables notification outbox rows; Lambda is still the only SNS publisher.
- `MONITORING_SCHEDULER_ENABLED=false` avoids a second in-process scheduler competing with EventBridge. The PostgreSQL lease still protects against overlapping cycles if it is enabled.
- Keep `TRAIN_DATA_PROVIDER=mock` for the first deployment and demo. Use `railradar` only after approval of a request budget and API key.
- Local development stays unchanged with `SNS_OUTBOX_ENABLED=false` and the existing local logging adapters.

### Lambda environment

These values are set by the SAM template from stack parameters; they are not secrets except the **ARN reference** below:

```text
FOGMODE_BACKEND_MONITORING_URL=https://<backend-host>/api/v1/internal/monitoring/run
FOGMODE_BACKEND_DELIVERY_ACK_URL=            # optional; empty derives .../notifications/delivery
FOGMODE_HMAC_SECRET_ARN=arn:aws:secretsmanager:<region>:<account>:secret:<name>
FOGMODE_HMAC_MAX_SKEW_SECONDS=300
FOGMODE_BACKEND_TIMEOUT_SECONDS=20
SNS_TOPIC_ARN=<topic ARN created by the stack>
LOG_LEVEL=INFO
```

Do not add `FOGMODE_HMAC_SECRET` to the deployed Lambda. Use Secrets Manager through `FOGMODE_HMAC_SECRET_ARN`.

---

## 6. Deployment commands

Do not run these commands until the account, region, secret, backend HTTPS URL, and budget are approved. They were **not** run in this preflight.

### Step 1 — backend readiness

1. Deploy the backend with the environment from Section 5.
2. Run database migrations against the target database:

```bash
cd backend
DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/<database>" \
  .venv/bin/alembic upgrade head
DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/<database>" \
  .venv/bin/alembic current
```

Expected head: `b4c5d6e7f8a9`.

3. Confirm HTTPS health and readiness endpoints:

```bash
curl -fsS https://<backend-host>/api/v1/health
curl -fsS https://<backend-host>/api/v1/ready
```

4. Confirm `/api/v1/internal/monitoring/run` returns `401` or `503` without a valid HMAC signature; it must not be publicly usable without HMAC. If possible, restrict this path and `/api/v1/internal/notifications/delivery` to the Lambda egress/private network at the ingress layer.

### Step 2 — validate and build the SAM template

Install SAM CLI as shown in Section 1, or use the temporary environment. From the repository root:

```bash
sam validate --lint --template infrastructure/aws/template.yaml --region ap-south-1
sam build --template infrastructure/aws/template.yaml --region ap-south-1
```

Both commands must pass before deploy.

### Step 3 — controlled first deployment

Deploy with the schedule **DISABLED** so the first invocation is manual and controlled:

```bash
sam deploy --guided \
  --template-file infrastructure/aws/template.yaml \
  --stack-name fogmode-staging-aws \
  --region ap-south-1 \
  --parameter-overrides \
    EnvironmentName=staging \
    BackendMonitoringUrl=https://<backend-host>/api/v1/internal/monitoring/run \
    MonitoringHmacSecretArn=arn:aws:secretsmanager:<region>:<account>:secret:<name> \
    MonitoringScheduleExpression="rate(5 minutes)" \
    ScheduleState=DISABLED \
    LogRetentionDays=14
```

Optional parameters:

- `BackendDeliveryAckUrl`: set only when the ack URL cannot be derived from the monitoring URL. The monitoring URL must end in `/monitoring/run` for automatic derivation.
- `SnsTopicName`, `DeadLetterQueueName`, `LambdaFunctionName`, `RuleName`: change only when names must differ.
- `BackendTimeoutSeconds`: default 20. Lambda timeout is 30 seconds.
- `HmacMaxSkewSeconds`: default 300.

Store a non-secret stack deployment record, but never store a HMAC secret value in the repository or shell history.

### Step 4 — enable the schedule after smoke tests

Only after Section 7 smoke tests pass and the reviewer approves ongoing operation:

```bash
aws events enable-rule \
  --region ap-south-1 \
  --name fogmode-monitoring-schedule
```

Alternatively, redeploy the stack with `ScheduleState=ENABLED`.

---

## 7. Post-deployment smoke tests

Run these after the initial stack is created with the schedule still disabled. Use the mock provider and no real SNS subscribers.

1. **Check stack outputs and resources**

```bash
aws cloudformation describe-stacks \
  --region ap-south-1 \
  --stack-name fogmode-staging-aws \
  --query "Stacks[0].Outputs"

aws events describe-rule \
  --region ap-south-1 \
  --name fogmode-monitoring-schedule

aws lambda get-function-concurrency \
  --region ap-south-1 \
  --function-name fogmode-monitoring-invoker

aws sqs get-queue-attributes \
  --region ap-south-1 \
  --queue-url <DeadLetterQueueUrl> \
  --attribute-names ApproximateNumberOfMessages
```

Confirm the rule state is `DISABLED`, Lambda reserved concurrency is 1, timeout is 30 seconds, memory is 128 MB, and the DLQ is empty.

2. **Check the Lambda environment has no secret value**

```bash
aws lambda get-function-configuration \
  --region ap-south-1 \
  --function-name fogmode-monitoring-invoker \
  --query "Environment.Variables"
```

Confirm `FOGMODE_HMAC_SECRET_ARN` is present and `FOGMODE_HMAC_SECRET` is absent.

3. **Manual controlled invoke**

Build a fresh event ID and current ISO-8601 time:

```bash
PAYLOAD=$(printf '{"version":"0","id":"preflight-smoke-%s","detail-type":"Scheduled Event","source":"aws.events","time":"%s","detail":{}}' "$(date +%s)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)")

aws lambda invoke \
  --region ap-south-1 \
  --function-name fogmode-monitoring-invoker \
  --payload "$PAYLOAD" \
  /tmp/fogmode-smoke-result.json

cat /tmp/fogmode-smoke-result.json
```

Expected result: `status: "completed"`, `ok: true`, no `backend_error`, and no `configuration_error`. If there are no active journeys, `checked` may be 0 and `delivery_batch_count` 0; that is still a successful smoke test.

4. **Check CloudWatch structured logs**

```bash
aws logs tail /aws/lambda/fogmode-monitoring-invoker \
  --since 10m \
  --region ap-south-1
```

Confirm the log group retention is 14 days, and logs contain event/cycle IDs and counts without HMAC secrets or signatures.

5. **Check idempotency**

Invoke Lambda again with the exact same `PAYLOAD`. The backend should return `duplicate: true` and must not run a second monitoring cycle for that event ID. If pending outbox rows exist, they are still claimable.

6. **Check SNS and outbox**

```bash
aws sns get-topic-attributes \
  --region ap-south-1 \
  --topic-arn <AlertTopicArn>
```

With a staging admin token, inspect outbox rows:

```bash
curl -fsS \
  "https://<backend-host>/api/v1/admin/notifications/outbox?status=failed&limit=50" \
  -H "Authorization: Bearer <admin-access-token>"
```

For the smoke test, confirm no unexpected failed rows. If a test notification exists, check its status becomes `delivered` and `sns_message_id` is recorded. Do not use real passenger endpoints.

7. **Check DLQ**

```bash
aws sqs get-queue-attributes \
  --region ap-south-1 \
  --queue-url <DeadLetterQueueUrl> \
  --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible
```

Expected: zero messages after successful smoke tests.

8. **Enable the schedule**

After approval, enable the rule and watch the first scheduled invocation in CloudWatch logs and SNS metrics:

```bash
aws events enable-rule --region ap-south-1 --name fogmode-monitoring-schedule
```

---

## 8. Rollback procedure

No rollback command was run in this preflight. If the deployment must be stopped:

1. **Disable the schedule first** to stop new invocations:

```bash
aws events disable-rule \
  --region ap-south-1 \
  --name fogmode-monitoring-schedule
```

2. **Let in-flight Lambda invocations finish.** Check CloudWatch logs and SQS DLQ depth.
3. **Preserve pending work.** Do not delete the database or outbox rows. If needed, set backend `SNS_OUTBOX_ENABLED=false`; existing notifications remain in-app and pending outbox rows remain stored for later recovery.
4. **Inspect failed events and outbox rows** using Section 10 and the outbox operations below. Export important DLQ messages before deleting the stack.
5. **Roll back the application stack.** For a first deployment with no previous version, delete the stack after exporting any needed DLQ data:

```bash
sam delete \
  --stack-name fogmode-staging-aws \
  --region ap-south-1
```

For a later deployment with a previous stack version, use CloudFormation stack rollback or redeploy the last known-good template. The stack does not own the manually created Secrets Manager secret or the backend/PostgreSQL data.
6. **Do not automatically downgrade the database.** The outbox and admin audit migrations can remain in place when running older application code. If a migration downgrade is required, take a verified backup first and plan it separately.
7. **Restore service cautiously.** Fix the cause, validate/build again, run smoke tests with the schedule disabled, then re-enable the rule. Pending outbox rows can be delivered or requeued through the admin procedure.

---

## 9. Cost safeguards and estimated monthly cost

### Assumptions

These are rough list-price estimates, not a billing guarantee. Prices vary by region and change over time. Confirm with the AWS Pricing Calculator for the selected region.

Assumed basic staging volume:

- EventBridge schedule every 5 minutes: **8,640 invocations/month**.
- Lambda memory 128 MB, average duration about 1 second: **~1,106 GB-seconds/month**.
- Low demo alert volume: up to **1,000 SNS publishes and 1,000 email deliveries/month**; no real SMS.
- Very low SQS DLQ traffic; CloudWatch logs about **17 MB/month** (about 2 KB per invocation); 14-day log retention.
- One Secrets Manager secret; backend and PostgreSQL hosting are separate from this SAM stack.

### Estimated monthly cost

| Resource | Usage assumption | Free-tier assumption | Estimated paid usage | Notes |
| --- | --- | --- | --- | --- |
| EventBridge scheduled rule | 8,640 scheduled events/month | Scheduled rules/AWS events are normally no charge; conservative upper bound if charged at $1/M events: ~$0.01 | **$0–$0.01/month** | Confirm current EventBridge and EventBridge Scheduler pricing for the region. |
| Lambda | 8,640 requests, ~1,106 GB-s | 1M requests + 400,000 GB-s free per month | **~$0.02/month** beyond free tier ($0.20/M requests + ~$0.0000167/GB-s) | Stays $0 while within the free tier. |
| SNS Standard topic | Up to 1,000 publishes + 1,000 email deliveries | 1M requests + 1,000 email deliveries free per month; HTTP delivery free allowance is 100,000 | **$0–~$0.03/month** at low volume; up to ~$0.15–$0.20/month for ~8,640 email deliveries | SMS is excluded because delivery cost varies by country/carrier and can be much higher. Avoid real SMS in the demo. |
| SQS DLQ | 0–few failed events; low API requests | 1M requests free per month for all customers | **$0–<$0.01/month** | Paid rate is about $0.40/M standard requests after the free tier. |
| CloudWatch Logs | ~17 MB ingest, 14-day retention | If within any applicable free tier: $0 | **<$0.05/month** (approx. $0.50/GB ingest and $0.03/GB-month storage after free tier; verify region pricing) | Keep `LOG_LEVEL=INFO`; avoid debug payload logging. |
| Secrets Manager | 1 secret; low GetSecretValue calls | Limited trial only; not a permanent free tier for the secret | **~$0.40/month** plus <$0.01 for API calls | One secret at $0.40/secret-month; $0.05/10,000 API calls. Lambda caches the secret in warm environments. |
| Backend hosting | Small always-on container/instance (about 0.25–0.5 vCPU, 0.5–1 GB) | Depends on provider; some low tiers/trials exist | **~$5–$25/month** | Not created by this SAM template. Confirm the selected host's current pricing and egress. |
| PostgreSQL hosting | Small managed PostgreSQL or self-hosted | Local/self-hosted can be $0 incremental; some managed providers have low/free tiers | **~$15–$30/month** typical small managed instance, or $0 if existing/local | Not created by this SAM template. Includes storage/backup depending on provider; AWS RDS has separate instance/storage/backup costs. |
| **Estimated total** | Low-volume staging with mock data | If secret trial/other free tiers apply, variable | **~$0.45–$0.70/month for AWS stack + ~$5–$55/month backend/PostgreSQL**, depending on hosting | Excludes real SMS, NAT gateway, ALB, extra data transfer, taxes, and support. |

### Cost safeguards

- Deploy first with `ScheduleState=DISABLED`. Enable the schedule only after smoke tests pass.
- Keep `MonitoringScheduleExpression` at `rate(5 minutes)` or slower. Do not use a sub-minute schedule.
- Set `MONITORING_SCHEDULER_ENABLED=false` on the AWS staging backend so the in-process scheduler does not run alongside EventBridge.
- Keep `TRAIN_DATA_PROVIDER=mock` until a live-data budget is approved. The quota manager limits RailRadar to 500 requests/month with a 25-request emergency reserve and 30 requests/minute by default.
- Keep Lambda `ReservedConcurrentExecutions: 1`, `Timeout: 30`, and `MemorySize: 128`.
- Keep EventBridge target and Lambda async retry limits at 2 attempts and maximum event age 3600 seconds.
- Keep CloudWatch log retention at 14 days or less. Keep `LOG_LEVEL=INFO`.
- Keep outbox limits at `SNS_OUTBOX_MAX_ATTEMPTS=5`, `SNS_OUTBOX_BATCH_LIMIT=50`, and `SNS_OUTBOX_CLAIM_LEASE_SECONDS=60`.
- Do not create real SMS or email subscriptions for the first demo. Use no subscriber or a controlled test subscriber.
- Create an AWS Budget with alerts (for example, a small monthly budget) and a CloudWatch billing alarm before deployment.
- Add CloudWatch alarms for Lambda errors, DLQ message depth, and failed/exhausted outbox rows; these alarms are not created by the current template.
- Do not create an ALB, NAT gateway, or RDS instance unless they are separately approved and budgeted.

---

## 10. Outstanding blockers

- **No AWS deployment or real AWS smoke test has been done.** This is intentional for this preflight; wait for explicit approval.
- **SAM CLI is not persistently installed globally.** Validation used an isolated temporary environment. Install the CLI with the commands in Section 1 before the actual deployment.
- **Backend HTTPS URL and staging ingress are not yet confirmed.** Lambda rejects non-HTTPS URLs. The internal HMAC endpoints should be restricted at the ingress/network layer.
- **Secrets Manager secret is not created yet.** Create it and pass the ARN to the stack. Keep the backend HMAC value identical and outside source control.
- **HMAC secret rotation needs a Lambda cold start.** Warm Lambda containers cache the secret in memory until the execution environment is replaced.
- **Admin recovery needs a staging admin user.** Bootstrap an admin user before using the outbox inspection/requeue endpoints.
- **No CloudWatch alarms or automatic DLQ redrive are in the template.** Add alarms for Lambda errors, DLQ depth, and failed/exhausted outbox rows, and use the admin requeue procedure for outbox recovery.
- **No CloudWatch alarm/budget is created by the template.** Create an AWS Budget and billing alarm in the account before enabling the schedule.
- **SNS topic has no customer-managed KMS key and no subscriptions by default.** If a customer-managed key or subscriptions are required, add them deliberately with least privilege.
- **Real SMS and email delivery are not approved for the demo.** Costs and consent requirements must be reviewed first.
- **Existing Phase 10A blockers remain** outside this stack: TLS/HTTPS at the edge, managed PostgreSQL backups, trusted proxy IP configuration, staging secrets management, non-root backend image, and disabling/protecting OpenAPI docs.

---

## Appendix A — Infrastructure review details

| Area | Current configuration | Review result |
| --- | --- | --- |
| EventBridge schedule | `rate(5 minutes)`, configurable, `ScheduleState` parameter (`ENABLED`/`DISABLED`), target Lambda ARN | Good. Default is ENABLED; deploy with `ScheduleState=DISABLED` for controlled first startup. |
| Lambda invoke permission | `AWS::Lambda::Permission` for `events.amazonaws.com` with `SourceArn` set to the rule ARN | Least privilege; no account-wide invoke grant. |
| Lambda execution role | Logs on its own log group stream; `secretsmanager:GetSecretValue` on the secret ARN parameter; `sns:Publish` on the generated topic; `sqs:SendMessage` on the generated DLQ | Least privilege. The SQS permission supports the Lambda on-failure destination. |
| SNS topic | Generated Standard topic; no subscriptions created; publish permission scoped to topic ARN | Good for controlled deployment. No public subscription is created. Customer-managed KMS encryption is not enabled. |
| SQS DLQ | 14-day retention, SQS-managed server-side encryption, `AWS::SQS::QueuePolicy` allowing `events.amazonaws.com` `sqs:SendMessage` only when `aws:SourceArn` equals the monitoring rule ARN | Good. Both EventBridge target failures and Lambda async failures can reach the DLQ. |
| Secrets Manager access | Secret ARN is a `NoEcho` parameter; no secret value in template; role gets only `GetSecretValue` on that ARN | Good. A customer-managed KMS key would require adding `kms:Decrypt`. |
| CloudWatch logs and retention | Explicit log group `/aws/lambda/<LambdaFunctionName>`, configurable retention default 14 days, resource tags | Good; alarms are not created by the template. |
| Lambda timeout and memory | Timeout 30s, memory 128 MB, Python 3.12, x86_64, reserved concurrency 1 | Reasonable for the small invoker. Backend timeout defaults to 20s. |
| Retry configuration | EventBridge target retry 2 attempts / 3600s; Lambda async invoke retry 2 attempts / 3600s and on-failure DLQ | Good. Retries can duplicate an invocation, but event idempotency and the outbox guard delivery. |
| Resource tags | `Application=fogmode` and `Environment` on SNS, SQS, log group, IAM role, Lambda, and EventBridge rule | Good; consistent across resources. |
| Region configuration | No hardcoded region/account/ARN in template; CLI region is used; handler uses Lambda runtime region | Good. Documented region commands use `ap-south-1`. |

---

## Appendix B — Outbox operations (Task 3)

### How pending notifications are retried

1. When `SNS_OUTBOX_ENABLED=true`, `NotificationService` creates a `notification_delivery_outbox` row in the same transaction as the deduplicated notification.
2. Every internal monitoring invocation (including a duplicate completed EventBridge event) calls `claim_pending_deliveries()`.
3. The claim selects rows with `FOR UPDATE SKIP LOCKED` where:
   - status is `pending` or `failed`, or
   - status is `processing` and the claim lease has expired,
   - and `attempt_count < SNS_OUTBOX_MAX_ATTEMPTS` (default 5).
4. The claim sets status `processing`, a new `claim_token`, a lease expiry (default 60 seconds), increments `attempt_count`, and records `last_attempt_at`.
5. Lambda publishes each claimed item to SNS. It then sends delivered or failed acknowledgements with the matching claim token to `POST /api/v1/internal/notifications/delivery`.
6. On SNS failure, Lambda acknowledges the row as `failed`, records the error, and raises a retryable error. EventBridge/Lambda retries; the next claim can retry the row.
7. If Lambda crashes after claiming but before acknowledgement, the lease expires and a later invocation reclaims the row.
8. If SNS succeeded but the acknowledgement failed, the row can be reclaimed after lease expiry and published again. This is safe at-least-once delivery, not exactly-once delivery.

### What happens when maximum attempts are reached

- A row with `attempt_count >= SNS_OUTBOX_MAX_ATTEMPTS` (default 5) is no longer claimable.
- It remains status `failed` with `last_error`, `last_attempt_at`, and the final `attempt_count`.
- The admin inspection endpoint marks it `exhausted: true`.
- No automatic requeue occurs. An operator must inspect the cause and explicitly requeue failed rows.

### How operators inspect failed notifications

Admin API (requires an authenticated `admin` user; Bearer token avoids the cookie CSRF check):

```bash
curl -fsS \
  "https://<backend-host>/api/v1/admin/notifications/outbox?status=failed&limit=50" \
  -H "Authorization: Bearer <admin-access-token>"
```

The response includes: `outbox_id`, `notification_id`, `status`, `attempt_count`, `max_attempts`, `exhausted`, `last_attempt_at`, `last_error`, `delivered_at`, `sns_message_id`, `created_at`, and `updated_at`. It does not include passenger email, name, or other identity data.

Direct SQL inspection (use the backend database connection; replace with your `psql` connection details):

```sql
SELECT id, notification_id, status, attempt_count, last_error,
       last_attempt_at, delivered_at, sns_message_id, updated_at
FROM notification_delivery_outbox
WHERE status = 'failed'
ORDER BY updated_at DESC
LIMIT 50;
```

Audit history:

```sql
SELECT created_at, actor_email, action, resource_id, reason, details
FROM admin_audit_logs
WHERE action = 'notification_outbox.requeue'
ORDER BY created_at DESC
LIMIT 50;
```

### How notifications can be safely requeued

Use the admin-only endpoint implemented in this phase:

```bash
curl -fsS -X POST \
  "https://<backend-host>/api/v1/admin/notifications/outbox/requeue" \
  -H "Authorization: Bearer <admin-access-token>" \
  -H "Content-Type: application/json" \
  -d '{
    "outbox_ids": ["<failed-outbox-uuid>"],
    "reason": "Retry after SNS topic policy fix"
  }'
```

If using cookie login instead of a Bearer token, also send `X-CSRF-Token: <csrf-cookie-value>`.

Safety rules enforced by the service:

- Requires `admin` role; passengers receive `403`.
- Cookie-authenticated requests require valid CSRF; cross-origin writes are rejected.
- Requires `SNS_OUTBOX_ENABLED=true`; otherwise returns `409 sns_outbox_disabled`.
- Accepts 1–100 explicit outbox IDs and a reason of 3–500 characters. There is no “requeue all” operation.
- Locks rows with `SELECT ... FOR UPDATE`.
- Only rows with status `failed` are changed.
- Rows with status `delivered` are always skipped with reason `already_delivered` and are never modified.
- Rows with status `pending` or `processing` are skipped; missing IDs return `not_found`.
- Requeued rows change to `pending`, `attempt_count=0`, with claim fields and last error cleared.
- Each requeued row writes one persistent `admin_audit_logs` record with actor user ID/email, action `notification_outbox.requeue`, outbox ID, reason, and previous status/attempt/error details.
- The next Lambda invocation claims the pending row with a fresh attempt count and publishes it.

The requeue operation was tested in `backend/tests/test_outbox_admin.py` for RBAC, CSRF, disabled outbox, input validation, audit records, delivered-row protection, skipped statuses, and subsequent claim.

### How duplicate SNS delivery is handled

- SNS Standard topics provide at-least-once delivery and do not guarantee deduplication.
- Each SNS message includes `fogmode_notification_id` as a message attribute and `notification_id` in the JSON body.
- Subscribers should deduplicate on that notification ID.
- Requeue never touches delivered rows. If an operator requeues an old failed row whose SNS publish actually succeeded but whose acknowledgement was lost, the subscriber may receive a duplicate; this is expected with safe at-least-once delivery.
- Before requeueing, confirm the row is still `failed` and inspect `last_error` and CloudWatch logs.

---

## Appendix C — Security review (Task 4)

| Security area | Verified behavior |
| --- | --- |
| HMAC secret configuration | Backend validates that a non-empty `INTERNAL_HMAC_SECRET` is at least 32 characters. Internal endpoints return `503 internal_auth_not_configured` when unset and fail closed. Lambda loads the value from Secrets Manager via `FOGMODE_HMAC_SECRET_ARN`. |
| Backend HTTPS requirement | Lambda requires `https://` except `localhost`/`127.0.0.1` test URLs. The ack URL follows the same rule. |
| Timestamp validation | Backend rejects missing, old, and future timestamps outside `INTERNAL_HMAC_MAX_SKEW_SECONDS` (default 300 seconds). |
| Replay protection | EventBridge event IDs are stored in `aws_monitoring_events` with a unique key. A completed event ID returns the stored result and does not rerun the cycle. In-flight duplicates return `duplicate_in_progress`. |
| Raw request signature | Both internal endpoints verify HMAC-SHA256 over `timestamp + "\n" + event_id + "\n" + raw_body` with `hmac.compare_digest`; signature is checked before JSON parsing. |
| Lambda environment variables | Template stores only non-secret configuration and the secret ARN. The actual HMAC value is not an environment variable. Logs do not print secrets or signatures. |
| Secrets Manager permissions | Role can call only `secretsmanager:GetSecretValue` on the specified secret ARN. No `CreateSecret`, `PutSecretValue`, or wildcard. |
| Passenger data minimization | SNS payload contains journey reference, risk level/reason, title/message, type/severity, timestamp, and simulated flag. It excludes user email, name, tokens, and user ID. Admin outbox responses expose IDs/status/errors only. Audit logs store the admin actor, not passenger identity. |
| SQS access policy | Queue policy allows only `events.amazonaws.com` `sqs:SendMessage` when `aws:SourceArn` is the monitoring rule ARN. Queue has SQS-managed SSE and 14-day retention. Lambda role can send only to this DLQ. |
| SNS access policy | Lambda role can publish only to the generated topic ARN. No broad topic wildcard and no subscriptions are created by the template. |
| Admin recovery access | Outbox requeue requires admin RBAC and CSRF for cookie-authenticated requests. Delivered rows cannot be requeued. |
| Existing production gates | Backend `validate_runtime()` requires a 32+ character auth secret, secure auth cookies, no demo fallback, and no wildcard CORS when `APP_ENV=production`. Staging should follow the same security settings. |

No security finding required a template change beyond the added `ScheduleState` safety parameter. Operational items for the deployer remain listed in Section 10.

---

## Final status

Validation and preflight preparation are complete. **No AWS resources were created, no stack was deployed, no changeset was run, and no commit or push was made.** Do not deploy until the blockers in Section 10 are accepted/closed and explicit approval is given.
