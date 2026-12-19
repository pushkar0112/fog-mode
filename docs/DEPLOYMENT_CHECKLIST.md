# Fog Mode — AWS Staging Deployment Checklist

Use this checklist only after the Phase 10C blockers are accepted or closed and explicit approval is given. Do not run this sequence during preflight.

Status: **Not executed. No AWS resources were created in Phase 10C.**

---

## 0. Preconditions and ownership

- [ ] Deployment owner and rollback owner named.
- [ ] AWS account ID and region confirmed: `________________`
- [ ] Proposed region: `ap-south-1` (or approved alternate): `________________`
- [ ] AWS Budget and billing alarm created and verified.
- [ ] No root credentials used; least-privilege deployment role configured with AWS CLI profile.
- [ ] SAM CLI installed and `sam --version` works.
- [ ] Approval recorded to create the staging stack.
- [ ] No real SMS/email passenger subscriptions for initial smoke tests.
- [ ] Application version and Alembic head recorded: `b4c5d6e7f8a9`

---

## 1. Validate AWS account and region

- [ ] Confirm caller identity:

```bash
aws sts get-caller-identity
aws configure get region
```

- [ ] Confirm SNS, SQS, Lambda, EventBridge, CloudWatch Logs, Secrets Manager, IAM, and CloudFormation access.
- [ ] Confirm `python3.12` Lambda runtime is available in the chosen region.
- [ ] Confirm budget alerts are active before creating resources.
- [ ] Confirm resource names and stack name do not collide with existing staging resources.
- [ ] Confirm stack region matches Secrets Manager secret region.

---

## 2. Configure secrets

- [ ] Generate a random internal HMAC secret of at least 32 characters. Do not put it in shell history, source control, or ticket comments.
- [ ] Create or update the Secrets Manager secret in the chosen region:

```bash
aws secretsmanager create-secret \
  --region ap-south-1 \
  --name fogmode/staging/internal-hmac-secret \
  --secret-string '{"hmac_secret":"<32+ random value>"}'
```

- [ ] Record the secret ARN for `MonitoringHmacSecretArn`.
- [ ] Set the same value on the backend as `INTERNAL_HMAC_SECRET`.
- [ ] Confirm backend `AUTH_SECRET_KEY` is a different 32+ character secret.
- [ ] Confirm database credentials and any approved RailRadar key are stored in a secret manager or protected environment, not in the repository.
- [ ] Do not set `FOGMODE_HMAC_SECRET` on the deployed Lambda; use `FOGMODE_HMAC_SECRET_ARN` only.

---

## 3. Prepare a reachable HTTPS backend

- [ ] Backend deployed at an HTTPS hostname: `https://________________`
- [ ] TLS certificate valid and chain trusted.
- [ ] `/api/v1/health` and `/api/v1/ready` return healthy.
- [ ] Database migrated to Alembic head:

```bash
cd backend
DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/<db>" \
  .venv/bin/alembic upgrade head
DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/<db>" \
  .venv/bin/alembic current
```

Expected: `b4c5d6e7f8a9 (head)`.

- [ ] Backend environment verified:
  - [ ] `APP_ENV=staging`
  - [ ] `INTERNAL_HMAC_SECRET` matches Secrets Manager
  - [ ] `INTERNAL_HMAC_MAX_SKEW_SECONDS=300`
  - [ ] `SNS_OUTBOX_ENABLED=true`
  - [ ] `SNS_OUTBOX_MAX_ATTEMPTS=5`
  - [ ] `SNS_OUTBOX_CLAIM_LEASE_SECONDS=60`
  - [ ] `SNS_OUTBOX_BATCH_LIMIT=50`
  - [ ] `TRAIN_DATA_PROVIDER=mock`
  - [ ] `RAILRADAR_API_KEY=` empty for initial demo
  - [ ] `MONITORING_SCHEDULER_ENABLED=false`
  - [ ] `AUTH_COOKIE_SECURE=true`, `AUTH_ALLOW_DEMO_FALLBACK=false`, non-wildcard `CORS_ORIGINS`
- [ ] Staging admin user bootstrapped for outbox operations.
- [ ] Confirm `/api/v1/internal/monitoring/run` and `/api/v1/internal/notifications/delivery` reject unsigned requests (`401` or `503` without HMAC).
- [ ] Restrict internal endpoints at ingress/network level to trusted Lambda egress/private network where possible.
- [ ] Confirm database availability monitoring and backups exist.

---

## 4. Validate and deploy with EventBridge schedule disabled

- [ ] Run template validation from the repository root:

```bash
sam validate --lint --template infrastructure/aws/template.yaml --region ap-south-1
sam build --template infrastructure/aws/template.yaml --region ap-south-1
```

Both must pass.

- [ ] Confirm the template has no hardcoded secrets, account IDs, or region.
- [ ] Confirm Lambda timeout 30 seconds, memory 128 MB, reserved concurrency 1.
- [ ] Confirm log retention 14 days, EventBridge retry 2 attempts/3600 seconds, DLQ policy present.
- [ ] Deploy with schedule disabled:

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

- [ ] Confirm stack creation completed and outputs recorded.
- [ ] Confirm EventBridge rule state is `DISABLED`:

```bash
aws events describe-rule --region ap-south-1 --name fogmode-monitoring-schedule
```

- [ ] Confirm Lambda environment variables contain `FOGMODE_HMAC_SECRET_ARN`, not `FOGMODE_HMAC_SECRET`.

---

## 5. Verify Lambda and SNS using controlled test events

- [ ] Confirm no real passenger SNS subscriptions exist.
- [ ] Manually invoke Lambda with a fresh event ID and current ISO-8601 time:

```bash
PAYLOAD=$(printf '{"version":"0","id":"staging-smoke-%s","detail-type":"Scheduled Event","source":"aws.events","time":"%s","detail":{}}' "$(date +%s)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)")

aws lambda invoke \
  --region ap-south-1 \
  --function-name fogmode-monitoring-invoker \
  --payload "$PAYLOAD" \
  /tmp/fogmode-staging-smoke.json

cat /tmp/fogmode-staging-smoke.json
```

- [ ] Result shows `status: "completed"`, `ok: true`, and no configuration/backend error.
- [ ] If a test journey/alert exists, confirm SNS publish count increases only for a controlled test topic/subscriber.
- [ ] Confirm SNS message contains `notification_id` and `fogmode_notification_id` attribute, and no passenger PII.
- [ ] Invoke again with the exact same payload; expect `duplicate: true` and no second monitoring cycle.
- [ ] If no notifications were generated, create a controlled staging test journey with mock data and trigger a simulated delay to verify SNS delivery.

---

## 6. Verify backend outbox acknowledgements

- [ ] Use an admin token to inspect outbox rows:

```bash
curl -fsS \
  "https://<backend-host>/api/v1/admin/notifications/outbox?status=failed&limit=50" \
  -H "Authorization: Bearer <admin-access-token>"
```

- [ ] Confirm successful test notifications have status `delivered`, `delivered_at` set, and `sns_message_id` recorded.
- [ ] Confirm no unexpected failed or exhausted rows.
- [ ] Check audit/structured logs for the smoke event ID and cycle ID; confirm no HMAC secret or signature appears.
- [ ] If a controlled failure test is performed, use only a staging test row, verify it remains `failed`/retryable, then requeue it explicitly with a reason and verify an `admin_audit_logs` record exists.

---

## 7. Inspect CloudWatch logs and DLQ

- [ ] Tail CloudWatch logs:

```bash
aws logs tail /aws/lambda/fogmode-monitoring-invoker \
  --since 10m \
  --region ap-south-1
```

- [ ] Confirm log group exists and retention is 14 days.
- [ ] Confirm structured JSON logs include event/cycle IDs and counts, without secrets or passenger PII.
- [ ] Confirm DLQ is empty:

```bash
aws sqs get-queue-attributes \
  --region ap-south-1 \
  --queue-url <DeadLetterQueueUrl> \
  --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible
```

- [ ] Confirm CloudWatch alarms exist for Lambda errors, DLQ depth, and failed/exhausted outbox rows; if not created, create them before enabling the schedule.
- [ ] Document DLQ inspection and manual redrive procedure before launch. Preserve failed events and investigate the cause before any redrive.

---

## 8. Enable scheduled execution only after explicit operator approval

- [ ] Smoke tests in Sections 4–7 passed and evidence is recorded.
- [ ] Budget and alarms are active.
- [ ] Operator approval explicitly recorded: `________________`
- [ ] Enable the EventBridge rule:

```bash
aws events enable-rule \
  --region ap-south-1 \
  --name fogmode-monitoring-schedule
```

- [ ] Watch the first scheduled invocation in CloudWatch Logs.
- [ ] Confirm no unexpected DLQ messages or failed/exhausted outbox rows after the first scheduled cycle.
- [ ] Monitor Lambda invocation count, CloudWatch log volume, SNS publishes/deliveries, and billing for the first day.

---

## Rollback quick reference

1. Disable the rule first: `aws events disable-rule --region ap-south-1 --name fogmode-monitoring-schedule`.
2. Let in-flight invocations finish; inspect CloudWatch logs, DLQ, and outbox.
3. Preserve database and outbox rows; set backend `SNS_OUTBOX_ENABLED=false` if needed.
4. Export DLQ data if needed, then delete the stack with `sam delete --stack-name fogmode-staging-aws --region ap-south-1` (or roll back to the last known-good template).
5. Do not drop the database or downgrade migrations automatically; restore from a verified backup only if planned.
6. Fix the cause, revalidate, smoke test with the schedule disabled, then re-enable after approval.

Reference documents:

- `docs/PHASE_10C_FINAL_READINESS_REPORT.md`
- `docs/PHASE_10C_AWS_DEPLOYMENT_PREFLIGHT.md`
- `docs/PHASE_10B_AWS_INTEGRATION_REPORT.md`
