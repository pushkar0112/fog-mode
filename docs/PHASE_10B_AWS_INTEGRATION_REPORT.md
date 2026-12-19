# Fog Mode — Phase 10B AWS Integration Report

Date: 2026-12-18
Scope: Phase 10B implementation and Phase 10B.1 review of EventBridge, Lambda, and SNS integration using the existing PostgreSQL architecture. No AWS resources were created or deployed. No commit or push was made. Flight Mode was not modified. No real RailRadar requests were made and no real SNS messages were published.

---

## 1. Architecture

```text
EventBridge scheduled rule (configurable expression)
        │
        ▼ (async invoke; retries + SQS DLQ)
AWS Lambda: Fog Mode monitoring invoker
  - validates EventBridge event
  - signs request with HMAC-SHA256
  - calls internal HTTPS endpoint with timeout
  - receives delivery_batch from backend
  - publishes ONLY claimed outbox rows to SNS
  - acknowledges delivered/failed results with claim tokens
  - raises retryable error when SNS or acknowledgement fails
        │  ▲
        │  │ HTTPS + HMAC
        ▼  │
FastAPI internal endpoints
  POST /api/v1/internal/monitoring/run
  - validates HMAC, timestamp, event id, and raw-body signature
  - records event id in PostgreSQL for idempotency
  - calls existing run_locked_monitoring_cycle(force=False)
  - claims pending/retryable notification outbox rows
  POST /api/v1/internal/notifications/delivery
  - validates HMAC over the raw delivery result body
  - marks rows delivered/failed only with matching claim token
        │
        ├── PostgreSQL lease (no overlapping cycles)
        ├── existing adaptive polling and quota checks
        ├── existing provider (mock or RailRadar)
        ├── existing risk engine and notification rules
        └── existing Notification rows + dedupe keys
              └── notification_delivery_outbox row (same transaction)
        │
        ▼ (Lambda publishes claimed rows)
Amazon SNS topic (Fog Mode alerts)
        │
        ▼
Subscribers / existing passenger notification view in Fog Mode
```

The backend remains the only monitoring engine. The existing
`run_locked_monitoring_cycle()` path is reused unchanged for lease locking,
adaptive polling, completed/paused skipping, provider quota checks, risk
analysis, alternatives, and notification deduplication. PostgreSQL remains the
system of record; DynamoDB is not used.

---

## 2. SNS delivery ownership decision

**Decision: Lambda is the single authoritative Amazon SNS publisher.**

Before this review, SNS could be published in two places:

- `NotificationService` published directly when
  `NOTIFICATION_DELIVERY_PROVIDER=sns`.
- Lambda published from returned notification payloads when the backend used
  the local provider.

That two-path design risked double publication if misconfigured and made retry
behavior inconsistent. The duplicate backend SNS path was removed:

- Removed `SnsAdapter` from `backend/app/services/notifications/service.py`.
- Removed backend `NOTIFICATION_DELIVERY_PROVIDER`, `SNS_TOPIC_ARN`, and backend
  `AWS_REGION` settings.
- `NotificationService` keeps the existing local logging email/SMS adapters and
  in-app persistence for local development and demos. It no longer imports or
  calls SNS.
- When `SNS_OUTBOX_ENABLED=true`, notification creation atomically inserts a
  pending `notification_delivery_outbox` row in the same transaction as the
  notification.
- The internal monitoring endpoint returns claimed outbox rows as a
  `delivery_batch`. Lambda publishes those rows to SNS and acknowledges each
  result through the HMAC-protected delivery endpoint.

Local development works unchanged with `SNS_OUTBOX_ENABLED=false`: notifications
are still persisted in-app and logged through the local adapters. Setting
`SNS_OUTBOX_ENABLED=true` without deploying Lambda leaves rows pending until a
publisher claims them; it does not duplicate or silently drop notifications.

---

## 3. AWS services used and why

| Service | Use | Why |
| --- | --- | --- |
| Amazon EventBridge | Scheduled rule that triggers monitoring | Managed schedule without a local cron host; configurable interval, retry policy, and DLQ target. |
| AWS Lambda | Small invoker and sole SNS publisher | No long-running server needed; structured logs, retries, DLQ, and least-privilege role. |
| Amazon SNS | Alert publication | Fan-out target for Fog Mode alerts outside the app; easy to subscribe email, SMS, or webhook endpoints later. |
| AWS Secrets Manager | Stores the shared HMAC secret | Avoids hardcoding the secret in the template or Lambda environment. |
| Amazon SQS | Dead-letter queue for failed async invocations and EventBridge target failures | Keeps failed events for inspection and redrive. |
| CloudWatch Logs | Lambda structured logs | Central logs with configurable retention and resource tags. |

---

## 4. Implementation details

### Backend internal monitoring endpoint

- `backend/app/api/v1/internal.py` adds `POST /api/v1/internal/monitoring/run`
  and `POST /api/v1/internal/notifications/delivery`.
- The monitoring endpoint does not use passenger JWT or admin auth. It requires
  internal HMAC headers and returns a safe structured summary.
- `backend/app/core/internal_auth.py` validates:
  - `X-FogMode-Timestamp` (Unix seconds, within `INTERNAL_HMAC_MAX_SKEW_SECONDS`),
  - `X-FogMode-Event-Id` (required, non-whitespace printable characters, max 128),
  - `X-FogMode-Signature` (hex HMAC-SHA256, compared with `hmac.compare_digest`).
- Canonical signed string: `timestamp + "\n" + event_id + "\n" + raw_body`.
- Both endpoints verify the signature against the exact raw request body before
  parsing JSON.
- `backend/app/models/__init__.py` adds `AwsMonitoringEvent`, with migration
  `backend/alembic/versions/f2a3b4c5d6e7_aws_monitoring_events.py`.
  Event IDs are unique. A completed event returns the stored result with
  `status: "duplicate"` and does not run the cycle again. A stale or failed
  processing row can be retried. Duplicate in-flight events return
  `duplicate_in_progress`.
- Duplicate completed events still claim and return pending/retryable outbox
  rows in a fresh `delivery_batch`. The stored event result strips any old
  `delivery_batch` and stores base cycle output only, so stale claim tokens are
  never replayed from the receipt.
- The cycle runs outside the event-insert transaction. The receipt is inserted
  and committed before the cycle; the result is stored after the cycle; outbox
  claims are committed before the response is returned.

### Durable notification outbox

- Model: `NotificationDeliveryOutbox` (`notification_delivery_outbox` table).
- Migration: `backend/alembic/versions/a3b4c5d6e7f8_notification_delivery_outbox.py`.
- Fields:
  - `notification_id` (unique, foreign key to `notifications.id` with cascade)
  - `channel` (`sns`)
  - `status` (`pending`, `processing`, `delivered`, `failed`)
  - `attempt_count`
  - `claim_token` and `claim_expires_at` (lease)
  - `last_attempt_at`
  - `last_error`
  - `delivered_at`
  - `sns_message_id`
  - standard `created_at` / `updated_at`
- Constraints and indexes: check constraints for valid status and non-negative
  attempt count; unique notification ID; indexes on `(status, created_at)` and
  `(status, claim_expires_at)`.
- `backend/app/services/notifications/outbox.py` implements:
  - `notification_event_payload()` — safe, PII-free alert payload.
  - `enqueue_sns_notification()` — pending row when `SNS_OUTBOX_ENABLED=true`,
    called inside `NotificationService.create()` after the notification flush
    and before commit. Notification dedupe and outbox insertion share the same
    savepoint/transaction.
  - `claim_pending_deliveries()` — selects claimable rows with
    `SELECT ... FOR UPDATE SKIP LOCKED`, ordered oldest-first, limited by batch
    size. Claimable rows are `pending`, `failed`, or `processing` whose lease
    expired. Each claim sets one fresh claim token, lease expiry, increments
    `attempt_count`, sets `last_attempt_at`, and returns rows after commit.
  - `acknowledge_delivery_results()` — conditional `UPDATE ... WHERE id = ?
    AND status = 'processing' AND claim_token = ?`. Delivered sets
    `delivered_at`, clears claim/error, and stores `sns_message_id`; failed sets
    `last_error` and clears the claim so a later retry can reclaim it. Stale,
    duplicate, malformed, or unknown acks are ignored and counted.
- Defaults: `SNS_OUTBOX_MAX_ATTEMPTS=5`,
  `SNS_OUTBOX_CLAIM_LEASE_SECONDS=60`, `SNS_OUTBOX_BATCH_LIMIT=50`.
- When `attempt_count` reaches `SNS_OUTBOX_MAX_ATTEMPTS`, a row is no longer
  claimable and remains `failed` for inspection/manual recovery.

### Internal delivery acknowledgement endpoint

- `POST /api/v1/internal/notifications/delivery` accepts raw JSON body:
  `{"results":[{"outbox_id","claim_token","status":"delivered"|"failed","sns_message_id"?,"error"?}]}`.
- Requires the same HMAC signature scheme as the monitoring endpoint.
- Rejects invalid JSON, non-object bodies, non-list results, and more than 100
  results with `422 validation_error`.
- Returns `{status: "acknowledged", event_id, delivered, failed, ignored}`.

### Lambda handler

- `infrastructure/aws/lambda/handler.py` uses only the Python standard library
  and lazy-imports `boto3` for Secrets Manager or SNS when needed.
- Validates EventBridge events:
  - `source`: `aws.events` or `fogmode.monitoring`
  - `detail-type`: `Scheduled Event`, `Fog Mode Monitoring Cycle`, or
    `fogmode.monitoring`
  - required `id` (max 128) and ISO-8601 `time`
  - optional `detail.action` must be `run_monitoring`
- Calls the backend over HTTPS (plain HTTP is accepted only for localhost/127.0.0.1
  local testing), with a configurable timeout.
- Publishes only items from `backend_result["delivery_batch"]`. It does not
  publish arbitrary notification arrays and does not skip based on a backend
  delivery-provider setting.
- SNS message contains notification ID, journey reference, risk level, reason,
  timestamp, type, severity, title, message, and simulated flag. It includes the
  `fogmode_notification_id` message attribute for downstream deduplication and
  contains no passenger PII.
- Acknowledges each claimed result to the backend delivery endpoint. The ack URL
  is derived by replacing `/monitoring/run` with `/notifications/delivery`; it
  can be overridden with `FOGMODE_BACKEND_DELIVERY_ACK_URL`.
- If any SNS publish fails, Lambda first acknowledges those rows as failed, then
  raises `RetryableInvocationError` (`status: "sns_delivery_failed"`) so the
  invocation is retried. If the acknowledgement call fails with a transient
  error, Lambda also raises a retryable error.
- Transient backend failures (connection errors, timeouts, 5xx/429/408/425) raise
  a retryable error. Non-retryable 4xx backend errors return `backend_error`.
- Logs structured JSON fields: event ID, request ID, cycle ID, checked count,
  errors, quota stop flag, delivery batch count, and SNS counts. Secrets and
  signatures are not logged.

---

## 5. Security review

- **Timestamp validation:** missing, old, or future timestamps fail with `401`
  `internal_timestamp_invalid` (default 300-second skew).
- **Constant-time HMAC comparison:** signatures use SHA-256 HMAC and
  `hmac.compare_digest`; a test spies on the call to verify `compare_digest` is
  used with the expected signature.
- **Event ID validation:** missing, blank, non-printable, overlong (more than
  128 characters), or invalid header values fail with `401`
  `internal_event_invalid`.
- **Raw-body signature consistency:** both endpoints sign/verify the exact raw
  request bytes. Tampering with the body after signing fails with `401`
  `internal_signature_invalid`.
- **Replay rejection:** repeated HMAC-signed requests with the same EventBridge
  event ID do not rerun the cycle; the stored result is returned as a duplicate.
  In-flight duplicates return `duplicate_in_progress`. Stale or failed receipts
  may be retried.
- **Duplicate event handling:** completed duplicates return a fresh claimable
  `delivery_batch`, so retries do not lose pending notifications.
- **Transaction boundaries:** notification dedupe and outbox insertion happen in
  the same notification transaction/savepoint. Event receipt creation uses
  `INSERT ... ON CONFLICT DO NOTHING` and commits before the cycle. Claimed rows
  are committed before returning to Lambda so the lease is visible to
  concurrent invocations.
- **Concurrent duplicate requests:** only one request wins event insertion; the
  other follows the duplicate path. Concurrent claims use `FOR UPDATE SKIP
  LOCKED`; a test with two threads confirms one notification is claimed only
  once.
- **Stale/concurrent acknowledgements:** delivery updates require matching
  `status = processing` and `claim_token`. Wrong tokens, expired-claim stale
  tokens, and duplicate acks are ignored. Expired leases can be reclaimed with a
  new token and attempt count.
- **Secret handling:** missing backend secret fails closed with `503`;
  signatures and HMAC secrets are not returned in responses or logs. The HMAC
  secret is separate from passenger JWTs, admin credentials, and RailRadar API
  keys. Lambda loads it from Secrets Manager.
- **No real passenger PII:** SNS messages and API summaries use journey
  references, risk metadata, reason/message, and timestamps only.

---

## 6. AWS SAM template review

Template: `infrastructure/aws/template.yaml`.

- **IAM least privilege:** Lambda role has only:
  - CloudWatch Logs create stream/put events on its own log group,
  - Secrets Manager `GetSecretValue` on the parameter ARN,
  - SNS `Publish` on the template-created topic,
  - SQS `SendMessage` on the template-created DLQ (needed for Lambda on-failure
    destination).
  EventBridge is allowed to invoke only this Lambda with the rule ARN as
  `SourceArn`.
- **Secrets Manager access:** secret ARN is a `NoEcho` parameter; no secret value
  is in the template. Using a customer-managed KMS key would require adding
  `kms:Decrypt` for that key; the default AWS-managed key needs no extra policy.
- **Lambda timeout and memory:** timeout 30 seconds, memory 128 MB, reserved
  concurrency 1. The backend request timeout defaults to 20 seconds, leaving
  headroom for Lambda initialization and SNS/ack calls.
- **EventBridge retry policy:** target has `MaximumRetryAttempts: 2` and
  `MaximumEventAgeInSeconds: 3600`; Lambda async invoke config also has 2 retries
  and 3600 seconds maximum age. Failed async invocations go to the SQS DLQ.
- **SQS dead-letter configuration:** 14-day message retention, SQS-managed SSE,
  and an `AWS::SQS::QueuePolicy` allowing `events.amazonaws.com` to send only
  from the monitoring rule ARN.
- **CloudWatch log retention:** configurable `LogRetentionDays`, default 14,
  with explicit log group and resource tags.
- **Resource tagging:** SNS topic, SQS queue, CloudWatch log group, IAM role,
  Lambda, and EventBridge rule carry `Application=fogmode` and `Environment`.
- **Region configuration:** no hardcoded region, account ID, credentials, or ARN.
  Region is supplied to SAM/AWS CLI commands; `ap-south-1` is the proposed
  initial region.
- **SNS permissions:** no broad topic or wildcard publish; Lambda role points to
  the topic resource. No topic subscription is created by the template.

### SAM CLI validation status

`sam` is not installed on this machine (`command -v sam` is empty). `aws-cli/2.38.1` is installed. Therefore `sam validate` and `sam build` were **not** run; the template was reviewed manually and YAML structure was inspected, but this is not a substitute for SAM validation.

Exact installation and validation commands:

```bash
# Install on macOS with Homebrew
brew tap aws/tap
brew install aws-sam-cli

# Validate and build from the repository root
sam validate --lint --template infrastructure/aws/template.yaml --region ap-south-1
sam build --template infrastructure/aws/template.yaml --region ap-south-1
```

If using the official AWS SAM CLI installer instead of Homebrew, use the current
installer for macOS from AWS documentation, then run the same `sam validate` and
`sam build` commands.

---

## 7. Failure injection and retry guarantees

### Failure injection result (automated, mocked AWS)

Test: `test_lambda_sns_failure_retry_same_event_delivers_outbox_notification`
in `backend/tests/test_aws_integration.py`.

Scenario executed through the real FastAPI app with a temporary PostgreSQL test
database, mocked monitoring provider, and a fake SNS client:

1. A monitored journey has a simulated delay that causes the existing risk
   engine to generate notification(s).
2. Lambda handles EventBridge event id `evt-failure-injection-001`; the backend
   completes the cycle, persists notification(s), and atomically creates
   pending outbox row(s).
3. The backend claims the outbox row(s) and returns them in `delivery_batch`.
4. The fake SNS client fails. Lambda acknowledges the row(s) as `failed`, then
   raises `RetryableInvocationError` with `status: "sns_delivery_failed"`.
5. Verified persisted state: event receipt is `completed`; outbox row(s) are
   `failed`, `attempt_count=1`, `last_error="RuntimeError"`, `delivered_at` is
   null.
6. Lambda retries with the **same EventBridge event ID**. The backend treats the
   monitoring event as a duplicate (`duplicate: true`) and does not rerun the
   cycle, but still claims and returns the failed outbox row(s) in a fresh
   `delivery_batch` with `attempt_count=2`.
7. The fake SNS client succeeds. Lambda publishes and acknowledges delivery.
8. Verified final state: notification count is unchanged, outbox row(s) are
   `delivered`, `attempt_count=2`, `delivered_at` is set, `last_error` is null,
   `sns_message_id` is set, and there is still one monitoring event receipt.

Additional automated tests cover Lambda SNS failure acknowledgement, stale ack
tokens, expired lease recovery, concurrent claims, duplicate in-flight events,
and HMAC tampering.

### Retry guarantees and limitations

**Guaranteed design intent:** safe at-least-once delivery with deduplication. The
outbox prevents a generated notification from being lost just because SNS or an
acknowledgement failed, and a duplicate EventBridge event does not lose pending
outbox rows.

**Not claimed:** exactly-once SNS delivery. If SNS accepts a publish but the
acknowledgement to the backend fails or is lost, Lambda retries; once the claim
lease expires, the row can be reclaimed and published again. SNS Standard topics
are not FIFO and do not provide strict deduplication. Downstream subscribers
should deduplicate using the `fogmode_notification_id` SNS message attribute and
the `notification_id` field in the message.

**Retry bounds:** EventBridge target retries and Lambda async retries are both
limited (2 attempts / 3600 seconds in the template). Outbox claims stop at
`SNS_OUTBOX_MAX_ATTEMPTS` (default 5); exhausted rows remain `failed` for
inspection and are not automatically reclaimed until an operator requeues them.
The template provides an SQS DLQ but no alarm or automatic redrive.

---

## 8. Environment variables

Backend (all placeholders; never commit real values):

```text
INTERNAL_HMAC_SECRET=<32+ random characters; same value stored in AWS Secrets Manager>
INTERNAL_HMAC_MAX_SKEW_SECONDS=300
INTERNAL_EVENT_STALE_SECONDS=600
SNS_OUTBOX_ENABLED=false                       # true in AWS staging; false preserves local logging-only behavior
SNS_OUTBOX_MAX_ATTEMPTS=5
SNS_OUTBOX_CLAIM_LEASE_SECONDS=60
SNS_OUTBOX_BATCH_LIMIT=50
```

The backend no longer uses `NOTIFICATION_DELIVERY_PROVIDER`, `SNS_TOPIC_ARN`, or
backend `AWS_REGION`. Existing local logging email/SMS adapters remain active
for local development.

Lambda (set by the SAM template):

```text
FOGMODE_BACKEND_MONITORING_URL=https://<backend-host>/api/v1/internal/monitoring/run
FOGMODE_BACKEND_DELIVERY_ACK_URL=                # optional; empty derives .../notifications/delivery
FOGMODE_HMAC_SECRET_ARN=arn:aws:secretsmanager:<region>:<account>:secret:<name>
FOGMODE_HMAC_MAX_SKEW_SECONDS=300
FOGMODE_BACKEND_TIMEOUT_SECONDS=20
SNS_TOPIC_ARN=<topic ARN from the SAM stack output>
LOG_LEVEL=INFO
AWS_REGION=<region selected by Lambda runtime; no hardcoded region in code>
```

For local Lambda tests only, `FOGMODE_HMAC_SECRET` may be set directly instead
of `FOGMODE_HMAC_SECRET_ARN`. Do not use that shortcut in deployed AWS.

---

## 9. Local testing instructions

Run the backend tests against the local PostgreSQL test database with mocked
providers and no AWS credentials:

```bash
cd backend
TRAIN_DATA_PROVIDER=mock RAILRADAR_API_KEY= MONITORING_SCHEDULER_ENABLED=false \
  .venv/bin/python -m pytest -q -p no:logging tests/test_aws_integration.py
```

The AWS tests use fake HTTP transports, fake SNS clients, mocked RailRadar
clients, and in-process HMAC signatures. They do not call RailRadar, SNS, AWS
Secrets Manager, or EventBridge.

Run the full backend regression and lint:

```bash
cd backend
TRAIN_DATA_PROVIDER=mock RAILRADAR_API_KEY= MONITORING_SCHEDULER_ENABLED=false \
  .venv/bin/python -m pytest -q -p no:logging
cd ..
backend/.venv/bin/python -m ruff check backend/app backend/tests \
  backend/scripts/phase9_load_test.py infrastructure/aws/lambda/handler.py
```

---

## 10. AWS SAM deployment instructions

Do not deploy until the account, region, backend URL, and secret are approved.

Prerequisites:

1. AWS CLI configured with a deployment role for the chosen account.
2. AWS SAM CLI installed (see Section 6 for commands).
3. A Fog Mode backend reachable over HTTPS with `INTERNAL_HMAC_SECRET` set to
   the same 32+ character value stored in AWS Secrets Manager.
4. Create the secret first (generate the value locally and do not put it in
   shell history or source control):

```bash
aws secretsmanager create-secret \
  --region ap-south-1 \
  --name fogmode/staging/internal-hmac-secret \
  --secret-string '{"hmac_secret":"<32+ random value>"}'
```

5. Validate, build, and deploy after SAM CLI review passes:

```bash
sam validate --lint --template infrastructure/aws/template.yaml --region ap-south-1
sam build --template infrastructure/aws/template.yaml --region ap-south-1
sam deploy --guided \
  --template-file infrastructure/aws/template.yaml \
  --stack-name fogmode-staging-aws \
  --region ap-south-1
```

Deployment parameters:

| Parameter | Default | Purpose |
| --- | --- | --- |
| `EnvironmentName` | `staging` | Tag and naming suffix. |
| `BackendMonitoringUrl` | none | Full HTTPS URL to the internal monitoring endpoint. |
| `BackendDeliveryAckUrl` | empty | Optional HTTPS URL to the delivery acknowledgement endpoint; empty derives it from `BackendMonitoringUrl`. |
| `MonitoringHmacSecretArn` | none | Secrets Manager ARN for the HMAC secret. |
| `MonitoringScheduleExpression` | `rate(5 minutes)` | EventBridge monitoring interval. |
| `LambdaFunctionName` | `fogmode-monitoring-invoker` | Configurable Lambda name. |
| `RuleName` | `fogmode-monitoring-schedule` | Configurable EventBridge rule name. |
| `SnsTopicName` | `fogmode-alerts` | Configurable SNS topic name. |
| `DeadLetterQueueName` | `fogmode-monitoring-dlq` | Configurable DLQ name. |
| `LogRetentionDays` | `14` | CloudWatch retention. |
| `BackendTimeoutSeconds` | `20` | Backend request timeout. |
| `HmacMaxSkewSeconds` | `300` | Timestamp validation window. |

The template does not hardcode a region; pass your chosen region to every AWS
command. `ap-south-1` is the proposed initial region.

Set the backend staging environment to `SNS_OUTBOX_ENABLED=true` only when the
Lambda publisher is deployed. Use `TRAIN_DATA_PROVIDER=mock` for the demo unless
an approved RailRadar budget and key are in place.

Useful deployment verification commands:

```bash
aws sns get-topic-attributes --region ap-south-1 --topic-arn <AlertTopicArn>
aws events describe-rule --region ap-south-1 --name fogmode-monitoring-schedule
aws logs tail /aws/lambda/fogmode-monitoring-invoker --since 10m --region ap-south-1
aws sqs get-queue-attributes \
  --region ap-south-1 \
  --queue-url <DeadLetterQueueUrl> \
  --attribute-names ApproximateNumberOfMessages
```

Manual invoke for a controlled test:

```bash
aws lambda invoke \
  --region ap-south-1 \
  --function-name fogmode-monitoring-invoker \
  --payload '{"source":"aws.events","detail-type":"Scheduled Event","id":"manual-demo-1","time":"2026-12-18T12:00:00Z","detail":{}}' \
  /tmp/fogmode-lambda-result.json
cat /tmp/fogmode-lambda-result.json
```

---

## 11. Expected costs and cost controls

These are rough estimates only; confirm current AWS pricing in your account. The
existing Fog Mode backend/PostgreSQL hosting cost is separate and is not changed
by this integration.

| Resource | Expected staging cost |
| --- | --- |
| EventBridge rule | Very low or $0 for scheduled AWS events; small request charges may apply. |
| Lambda (128 MB, short invocations every 5 minutes) | Usually within the AWS free tier for this volume; otherwise a few cents per month. |
| SNS topic | Very low at demo volume; charges are per publish and per delivery endpoint. |
| SQS dead-letter queue | Effectively $0 at low volume. |
| CloudWatch Logs | Small; depends on retention and log volume. |
| Secrets Manager | About $0.40 per secret per month plus small API charges. |

Cost controls:

- Keep `MonitoringScheduleExpression` at 5 minutes or longer; the existing
  adaptive polling and `RAILRADAR_POLL_INTERVAL_SECONDS` further limit work.
- Keep Lambda timeout and memory small (30 seconds, 128 MB).
- Keep CloudWatch retention at 14 days or less for staging.
- Do not subscribe real SMS/email endpoints during testing; use a test topic or
  no real subscribers.
- Keep `ReservedConcurrentExecutions: 1`.
- Do not create a NAT gateway or other unrelated AWS network resources for this
  integration.
- Use AWS Budgets alerts if the account needs hard cost guardrails.

---

## 12. Failure handling and retries

- **Duplicate EventBridge events:** backend returns the stored result with
  `status: "duplicate"`; no second monitoring cycle runs. Pending/retryable
  outbox rows are still claimed and returned in a fresh `delivery_batch`.
- **Overlapping monitoring cycles:** PostgreSQL lease causes a second cycle to
  return `skipped_locked`; Lambda also has reserved concurrency 1.
- **Backend connection failure or timeout:** Lambda raises retryable error and
  logs structured status (`backend_unreachable` or `backend_timeout`).
- **Backend 5xx/429/408/425:** Lambda treats as retryable. EventBridge/Lambda
  async retries occur within template bounds (`MaximumRetryAttempts: 2`,
  `MaximumEventAgeInSeconds: 3600`).
- **Backend 4xx (for example invalid signature):** Lambda returns non-retryable
  `backend_error` and logs it; this indicates a configuration or secret mismatch.
- **SNS failure:** Lambda acknowledges the affected outbox rows as `failed` with
  the error, then raises a retryable error. Retry claims the rows again even when
  the EventBridge event ID is already completed. If SNS succeeded but the ack
  failed, the row remains claimable after lease expiry and may be published
  again (at-least-once).
- **Acknowledgement failure:** transient ack errors raise retryable errors; the
  outbox lease expires if the backend never receives the result, allowing
  reclaim and retry.
- **Exhausted retries:** failed events go to the SQS dead-letter queue. Outbox
  rows that reach `SNS_OUTBOX_MAX_ATTEMPTS` remain `failed` for inspection and
  manual requeue. Inspect CloudWatch logs and the outbox before redriving.
- **Quota exhaustion:** existing `RailRadarQuotaManager` stops the cycle with
  `stopped_quota: true`; Lambda reports it and does not retry quota exhaustion.
- **Completed/paused journeys:** existing scheduler query excludes paused
  journeys and marks completed journeys completed; they are never monitored.

---

## 13. Demo instructions

Use simulated data for the reproducible hackathon demo. Do not spend real
RailRadar quota.

1. Set the backend to `TRAIN_DATA_PROVIDER=mock` and
   `SNS_OUTBOX_ENABLED=true` for the AWS staging demo, with the same
   `INTERNAL_HMAC_SECRET` value as Secrets Manager.
2. Create a passenger connecting journey in Fog Mode and activate monitoring.
3. Use the existing demo simulation control to delay the first train so the
   existing risk engine changes the connection to `CAUTION` or `HIGH_RISK`.
4. Let the EventBridge schedule trigger Lambda, or invoke Lambda manually with
   the example payload above.
5. Lambda calls the internal monitoring endpoint over HTTPS with HMAC headers.
6. The backend runs the existing monitoring cycle, risk engine, alternatives,
   and notification rules. Notifications and outbox rows are persisted in the
   same transaction.
7. Lambda receives the claimed `delivery_batch`, publishes each row to SNS, and
   acknowledges delivery. The SNS message includes the journey reference, risk
   level, reason, and timestamp, and marks `simulated: true` for mock data.
8. Verify CloudWatch logs show the cycle result and SNS counts, and SNS topic
   metrics show the publish. Do not subscribe real passenger phone numbers or
   emails during the demo.

To demonstrate actual RailRadar data, set `TRAIN_DATA_PROVIDER=railradar` only
with an approved staging key and request budget. SNS messages will then be
labelled `simulated: false`, and the existing freshness/source labels remain
visible in Fog Mode. Never present `UNKNOWN` data as `SAFE`.

---

## 14. Remaining limitations and deployment blockers

- **No real AWS deployment or real AWS test was performed.** All AWS
  interactions were mocked in automated tests.
- **SAM CLI is not installed locally.** `sam validate --lint` and `sam build`
  must be run after installing the CLI, before any deploy.
- **Real deployment approvals are still required:** AWS account, region,
  HTTPS backend URL, Secrets Manager secret, SNS topic/subscribers, and budget.
- **SNS delivery is at-least-once, not exactly-once.** A publish that succeeds
  but fails acknowledgement can be republished after lease expiry. Subscribers
  should deduplicate by `notification_id` / `fogmode_notification_id`.
- **Maximum attempts leave rows failed.** There is no automatic requeue tool or
  alarm for outbox rows that reach `SNS_OUTBOX_MAX_ATTEMPTS`.
- **DLQ has no alarm or automatic redrive policy.** Add monitoring/redrive for
  staging operations if needed.
- **Custom KMS key for Secrets Manager:** if the secret uses a customer-managed
  key, add least-privilege `kms:Decrypt` for Lambda.
- **Internal endpoint network exposure:** it is HMAC-protected but should still
  be restricted to private networking or trusted ingress. Do not expose it as a
  public browser API.
- **Rate limiting still uses request client IP.** Behind a proxy, configure
  trusted forwarded headers as noted in the Phase 10A report.
- **Existing Phase 10A staging blockers remain** outside this integration
  (HTTPS/TLS, managed PostgreSQL backups, trusted proxy IP configuration,
  staging secrets, non-root backend image, and disabling/protecting OpenAPI
  docs).

---

## 15. Verification summary

All checks below ran locally with mocked providers and mocked AWS clients. No
real RailRadar requests were made; the live quota row stayed at 2026-12
`used=5/500`, `remaining=491` (schedule 3, live 2, other 0, failed 0).

| Check | Result |
| --- | --- |
| AWS integration tests (`tests/test_aws_integration.py`) | **18 passed** (HMAC, replay, duplicate/in-flight/lease, Lambda, SNS failure, outbox claims/acks/concurrency, failure-injection retry, quota) |
| Full backend pytest | **141 passed** (123 Phase 9 baseline + 18 AWS), 1 existing Starlette/httpx deprecation warning |
| Backend Ruff | **All checks passed**, including `infrastructure/aws/lambda/handler.py` |
| Frontend Vitest | **34 passed** (7 files) |
| Frontend ESLint | **Exit 0** |
| TypeScript | **Exit 0** |
| Production build | **Success** (16 app routes + `/_not-found`) |
| Playwright | **11 passed** (9 desktop + 2 mobile) in 8.3s using production build and temp seeded DB on ports `18041`/`13041` |
| Alembic fresh temp DB | `upgrade head` + `check` passed, head `a3b4c5d6e7f8`, no drift |
| Temp resources | Temp API/web servers stopped; temp DBs `fogmode_phase10b_review_alembic` and `fogmode_phase10b_review_e2e` dropped; generated Playwright artifacts removed |
| SAM CLI | Not installed; exact install/validate/build commands documented in Section 6; not run |

No commit, push, AWS deployment, or cloud resource creation was performed.
