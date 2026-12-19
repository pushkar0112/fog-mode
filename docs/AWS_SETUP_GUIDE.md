# Fog Mode — AWS Setup and Deployment Guide

This guide lists exactly what the project owner must configure to deploy the AWS monitoring
integration. No AWS resources were provisioned during development. Do not run deployment commands
until billing and ownership are approved.

## 1. What is already implemented

- `infrastructure/aws/template.yaml` — SAM template with:
  - EventBridge scheduled rule (`MonitoringScheduleExpression`, default every 5 minutes, state
    `ENABLED`/`DISABLED`).
  - Python 3.12 Lambda (`handler.handler`) with reserved concurrency 1, 30 s timeout, 128 MB.
  - EventBridge → Lambda async invocation with 2 retries and an SQS dead-letter queue.
  - Lambda async invoke config with 2 retries and the same DLQ destination.
  - SNS topic for alerts, optional single-recipient isolation via `SnsDemoRecipientId`.
  - Least-privilege IAM role: `logs:CreateLogStream`, `logs:PutLogEvents`,
    `secretsmanager:GetSecretValue`, `sns:Publish`, `sqs:SendMessage`.
  - CloudWatch log group with configurable retention (default 14 days).
- `infrastructure/aws/lambda/handler.py` — validates EventBridge events, signs requests with
  HMAC-SHA256, calls the FastAPI internal monitoring endpoint, publishes ONLY claimed notification
  outbox rows to SNS (filtering by `SNS_DEMO_RECIPIENT_ID` when set), acknowledges delivery results
  with claim tokens, and raises retryable errors on transient backend/SNS/ack failures.
- Backend internal endpoints:
  - `POST /api/v1/internal/monitoring/run` — HMAC + timestamp + event-id checks, replay protection
    via `aws_monitoring_events`, lease-locked monitoring cycle, claims pending outbox rows.
  - `POST /api/v1/internal/notifications/delivery` — HMAC-authenticated delivery acknowledgement;
    updates only rows with a matching claim token.
- Backend notification outbox: `notification_delivery_outbox` with claim tokens, attempt counters,
  expiry recovery, retry limits, and deduplication.
- Structured JSON logs on Lambda (`fogmode.aws.lambda`) for start, completion, retryable failures,
  configuration errors, and SNS failures.

## 2. Local verification (already executed, no AWS credentials)

Tools installed in `backend/.venv/Scripts`:
- AWS CLI `1.46.3` (`aws --version`)
- AWS SAM CLI `1.175.0` (`sam --version`)
- cfn-lint `1.64.0` (`cfn-lint --version`)

Executed on 2026-12-19:
- `cfn-lint infrastructure/aws/template.yaml` → no findings.
- `AWS_DEFAULT_REGION=ap-south-1 sam validate -t infrastructure/aws/template.yaml` → valid.
- `AWS_DEFAULT_REGION=ap-south-1 sam validate -t infrastructure/aws/template.yaml --lint` → valid.
- `AWS_DEFAULT_REGION=ap-south-1 sam build -t infrastructure/aws/template.yaml --build-dir <temp>` →
  built successfully.
- `pytest -q tests/test_aws_integration.py` → 19 passed (HMAC, replay, lease, Lambda, SNS,
  retries, outbox claim tokens, failure injection, recipient isolation).

Not executed locally: `sam local invoke` (requires Docker Lambda image pull and a reachable HTTPS
backend) and any cloud deployment (requires owner credentials and billing approval).

## 3. Owner configuration required before deployment

1. **AWS account and region.** Use an approved account and region (staging files assume
   `ap-south-1`). Configure CLI credentials locally with `aws configure` or SSO. Never commit
   credentials or `.env` files.
2. **Backend HTTPS endpoint.** Deploy the FastAPI backend behind HTTPS (see
   `docs/PHASE_11_2_DEPLOYMENT_RUNBOOK.md` for the EC2/RDS staging runbook). Required URLs:
   - `BackendMonitoringUrl`: `https://<api-host>/api/v1/internal/monitoring/run`
   - `BackendDeliveryAckUrl`: leave empty to derive `/api/v1/internal/notifications/delivery`, or
     set it explicitly.
3. **HMAC secret.** Create a Secrets Manager secret in the same account/region containing a random
   value of at least 32 characters (for example key `hmac_secret`). Set the backend environment
   variable `INTERNAL_HMAC_SECRET` to the same value. Pass the secret ARN as
   `MonitoringHmacSecretArn`.
4. **Backend environment variables:**
   - `APP_ENV=production`
   - `INTERNAL_HMAC_SECRET=<same secret>`
   - `SNS_OUTBOX_ENABLED=true` (enables outbox rows so Lambda can publish notifications)
   - `MONITORING_SCHEDULER_ENABLED=false` when EventBridge is the only scheduler (avoid double
     scheduling), or keep the internal scheduler and set `ScheduleState=DISABLED` for the first
     deployment.
   - Database URL, session secret, allowed CORS origins, provider settings as needed. Use Secrets
     Manager/SSM Parameter Store, not plaintext files.
5. **SNS subscriptions.** After deployment, subscribe the approved alert destination (email or
   HTTPS endpoint) to the `AlertTopicArn` output. Never use real passenger personal data in demo
   deployments. To restrict the topic to one demo subscriber, set `SnsDemoRecipientId` to that
   passenger's UUID; the Lambda rejects outbox rows for other recipients.
6. **First deployment (controlled):**
   ```bash
   sam deploy \
     --template-file infrastructure/aws/template.yaml \
     --stack-name fogmode-monitoring-staging \
     --region ap-south-1 \
     --capabilities CAPABILITY_IAM \
     --parameter-overrides \
       EnvironmentName=staging \
       MonitoringScheduleExpression="rate(5 minutes)" \
       ScheduleState=DISABLED \
       BackendMonitoringUrl="https://<api-host>/api/v1/internal/monitoring/run" \
       MonitoringHmacSecretArn="<secret-arn>"
   ```
   Confirm the stack, IAM role, log group, SNS topic, and DLQ are as expected. Note: this creates
   billable resources (Lambda invocations, SNS messages, CloudWatch logs, SQS requests). Get owner
   approval first.
7. **Smoke test.** Set `ScheduleState=ENABLED` (or run one manual test invocation), then verify:
   - CloudWatch logs show `monitoring_invocation_started` and `monitoring_invocation_completed`.
   - The internal endpoint returns `status=completed` and `delivery_batch` rows are claimed.
   - SNS delivered notifications match the outbox rows, with no duplicate sends on EventBridge
     retry.
   - To test retries/DLQ: temporarily break the backend URL or HMAC secret and confirm Lambda
     retries then the message lands in the DLQ; restore configuration afterwards.
8. **Rollback.** Set `ScheduleState=DISABLED` or delete the CloudFormation stack. Delete the
   Secrets Manager secret and SNS subscriptions if they are no longer needed.

## 4. Security notes

- The Lambda never calls the train data provider directly and holds no provider or database
  credentials.
- The backend never publishes to SNS; Lambda is the single publisher path.
- Outbox claim tokens prevent duplicate or stale delivery acknowledgements.
- Recipient filtering is enforced in Lambda and outbox payloads contain no email addresses.
- Simulation endpoints are disabled when `APP_ENV=production`.

## 5. Cost outline

The default staging configuration is low-volume: one Lambda invocation every 5 minutes, one log
group with 14-day retention, one SNS topic, and one SQS DLQ. Costs depend on account usage and
region; see `docs/PHASE_11_AWS_COST_ESTIMATE.md` for the earlier estimate. No resources were
created in this workspace.
