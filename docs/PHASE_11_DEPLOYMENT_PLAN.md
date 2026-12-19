# Fog Mode — Phase 11 AWS Staging Deployment Plan

Date: 2026-12-18
Status: **PLAN ONLY — NOT EXECUTED.** No AWS resources were created, no deployment was run, no commit or push was made, and no RailRadar quota or SNS messages were used.

Architecture: **EC2 `t4g.small` + Docker Compose (`web`, `api`, `caddy`) + RDS PostgreSQL 16 `db.t4g.micro` Single-AZ + existing SAM stack (EventBridge → Lambda → SNS outbox)**, region `ap-south-1`, estimated **$34–$40/month** excluding domain/taxes.

Related documents:

- `docs/PHASE_11_AWS_STAGING_ARCHITECTURE.md`
- `docs/PHASE_11_AWS_COST_ESTIMATE.md`
- `docs/PHASE_10C_FINAL_READINESS_REPORT.md`
- `docs/DEPLOYMENT_CHECKLIST.md`

---

## 0. Approval gates

Do not start any provisioning step until the user approves:

- [ ] Architecture choice (EC2 Compose + RDS vs Lightsail fallback)
- [ ] AWS account, deployment role, and region `ap-south-1`
- [ ] Monthly budget threshold and alert email
- [ ] Staging domain/hostname and DNS plan
- [ ] Secret creation and IAM role creation
- [ ] `APP_ENV=staging` for demo/simulation vs stricter production behavior
- [ ] Mock provider for initial staging (`TRAIN_DATA_PROVIDER=mock`, cancels no RailRadar quota)
- [ ] No real SNS subscribers for first smoke tests
- [ ] Explicit approval before enabling EventBridge schedule

---

## 1. AWS account and region prerequisites

### Account prerequisites

- [ ] AWS account owned and billed by the approved account; root user not used.
- [ ] Billing owner and staging operator identified.
- [ ] AWS Budget created (for example, a small monthly staging budget) and billing alarm email verified.
- [ ] AWS CLI v2 configured with a named profile for the deployment role.
- [ ] SAM CLI installed on the operator machine (`sam --version` works; install per Phase 10C if missing).
- [ ] Domain/subdomain approved (for example, `staging.example.com`).
- [ ] Local repository at approved revision; do not deploy `portfolio/` or local `.env` files.

### Region prerequisites

- [ ] Region `ap-south-1` (Mumbai) confirmed, or approved alternative.
- [ ] Confirm EC2 ARM `t4g.small`, RDS PostgreSQL 16 `db.t4g.micro`, ECS/Lambda/SNS/SQS/Secrets Manager/ECR/CloudWatch are available in the chosen region.
- [ ] Confirm RDS PostgreSQL 16 is supported in RDS for the region.
- [ ] Confirm Route 53 hosted zone (or external DNS) can point the staging hostname to an Elastic IP.
- [ ] Confirm all commands use `--region ap-south-1`; no hardcoded region in the SAM template.

### Baseline identity check (planned, not run)

```bash
aws sts get-caller-identity
aws configure get region
```

---

## 2. IAM permissions

### Deployment role permissions

The deployment operator/role needs permission to create and manage:

- **VPC/network:** VPC, subnets, internet gateway, route tables, security groups, Elastic IP.
- **EC2:** launch/terminate instance, EBS volumes and snapshots, instance profile association, SSM permissions.
- **IAM:** create instance role/profile and inline policies; `iam:PassRole` for EC2.
- **RDS:** create/modify/delete DB subnet group and DB instance, parameter group, snapshots.
- **Secrets Manager:** create/update/describe the two staging secrets.
- **ECR:** create repositories, authenticate/push images, lifecycle policy.
- **CloudWatch:** log groups, metric filters, alarms, dashboards, retention.
- **Route 53 / ACM (if used):** hosted zone/record changes. ACM is not required with Caddy, but may be used if a future ALB is added.
- **SAM/CloudFormation:** deploy/update/delete `fogmode-staging-aws` stack, IAM roles, Lambda, SNS, SQS, EventBridge, CloudWatch logs.
- **Budgets:** create budget/alerts.

Do not use broad `AdministratorAccess` for day-to-day operation if a scoped deployment role can be used. Avoid root account access keys.

### EC2 runtime instance role (least privilege)

Create an instance profile for the staging EC2 instance with only:

- `AmazonSSMManagedInstanceCore` (Systems Manager Session Manager; no open SSH port needed).
- `secretsmanager:GetSecretValue` on the two staging secret ARNs only:
  - `fogmode/staging/internal-hmac-secret`
  - `fogmode/staging/backend-app`
- `ecr:GetAuthorizationToken`; `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`, `ecr:BatchCheckLayerAvailability` on the two staging repositories only.
- `logs:CreateLogStream`, `logs:PutLogEvents`, `logs:CreateLogGroup` on the staging EC2 log group only (if using CloudWatch agent).
- Optional: `cloudwatch:PutMetricData` for a custom outbox metric if added later.

No SNS publish permission on the EC2 role; only Lambda publishes SNS. No Secrets Manager write permission on the instance role.

---

## 3. Network architecture

### Planned VPC layout

| Resource | Planned setting |
| --- | --- |
| VPC | Dedicated staging VPC, `10.20.0.0/16`, DNS hostnames/support enabled, region `ap-south-1` |
| Public subnet | `10.20.1.0/24` in `ap-south-1a`; EC2 instance and internet gateway route |
| Private subnet A | `10.20.11.0/24` in `ap-south-1a` for RDS DB subnet group |
| Private subnet B | `10.20.12.0/24` in `ap-south-1b` for RDS DB subnet group (required for multi-AZ subnet group) |
| Internet gateway | Attached to VPC; public route `0.0.0.0/0` → IGW |
| NAT gateway | **Not created** (cost saving; EC2 is in public subnet) |
| EC2 Elastic IP | Attached to EC2; public IPv4 charge applies |

### Security groups

**EC2 security group (`fogmode-staging-ec2-sg`):**

- Inbound 443/TCP from `0.0.0.0/0` (public HTTPS).
- Inbound 80/TCP from `0.0.0.0/0` (Let's Encrypt HTTP challenge and HTTP→HTTPS redirect).
- No inbound SSH port 22. Use SSM Session Manager only.
- Outbound 443/TCP to internet (Let's Encrypt, ECR, Secrets Manager, CloudWatch, SSM, package updates).
- Outbound 5432/TCP to RDS security group only (or allow within VPC to RDS SG).

**RDS security group (`fogmode-staging-rds-sg`):**

- Inbound 5432/TCP **only** from the EC2 security group.
- No inbound from `0.0.0.0/0`.
- RDS `PubliclyAccessible=false`.

### TLS and reverse proxy path

- Caddy container binds host ports 80 and 443.
- Caddy obtains/renews Let's Encrypt certificate for the staging hostname; DNS A record points to the EC2 Elastic IP.
- Caddy routes:
  - `/api/*` → `api:8000` directly. **Do not route `/api/*` through Next.js.** This preserves `X-FogMode-*` HMAC headers, `Origin`, and forwarded client IP.
  - `/*` → `web:3000` (Next.js pages and static assets).
- HTTP port 80 redirects to HTTPS 443.
- Only ports 80 and 443 are reachable from the internet on EC2. FastAPI port 8000 and Next.js port 3000 are bound inside Docker only, not published on the host.

---

## 4. Backend hosting (EC2 + Docker Compose)

### Instance plan

- [ ] Launch one EC2 `t4g.small` (ARM64, 2 vCPU, 2 GB RAM) running Ubuntu 24.04 LTS arm64 or Amazon Linux 2023 arm64.
- [ ] 30 GB gp3 root/data EBS volume; encrypted at rest.
- [ ] Attach Elastic IP; associate with instance.
- [ ] Instance profile with least-privilege role from Section 2.
- [ ] SSM agent active; no inbound SSH rule.
- [ ] Install Docker Engine, Docker Compose plugin, AWS CLI (or use instance role + boto3 helper), and a small secrets-fetch script.
- [ ] Configure EBS automatic snapshots (daily, retain 7 snapshots) or AWS Backup plan.
- [ ] Configure CloudWatch agent for system/disk metrics and log shipping (or Docker `awslogs` driver for `api`/`web`/`caddy` logs to CloudWatch Logs with 14-day retention).

### Staging Compose design

Add a staging-only Compose file (for example `infrastructure/aws/staging/docker-compose.yml`) with:

- `api`: backend image from ECR (immutable tag/digest), command `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="<Caddy container/network CIDR>"`; env from root-only generated env file; `restart: unless-stopped`; `stop_grace_period: 30s`; health check `curl -fsS http://127.0.0.1:8000/api/v1/ready` (install curl in image or use Python check); internal network `fogmode`; no host port.
- `web`: frontend image from ECR; env `BACKEND_INTERNAL_URL=http://api:8000`, `NEXT_PUBLIC_API_BASE_URL=/api/v1`; `restart: unless-stopped`; health check `/`; internal network; no host port.
- `caddy`: official Caddy image; mounts Caddyfile and persistent certificate/data volumes; ports `80:80`, `443:443`; `restart: unless-stopped`; networks `fogmode` and host ports.
- A named volume for Caddy data/certs only. Application is stateless; PostgreSQL data is on RDS, not a Docker volume.
- No PostgreSQL container in the staging Compose file.
- Do not run `alembic upgrade head` in the API start command. Run it as a separate one-off `docker compose run --rm api alembic upgrade head` after a backup.

### Image build and deployment

- [ ] Build `api` and `web` images for `linux/arm64` off-instance (developer machine or CI with `docker buildx`), tag with git revision, push to private ECR repositories `fogmode-staging-api` and `fogmode-staging-web`.
- [ ] Set ECR lifecycle policy to keep the last 5–10 images.
- [ ] On EC2, login to ECR via instance role (`aws ecr get-login-password`), pull exact tags/digests, `docker compose up -d`.
- [ ] Keep previous image tags on the instance for rollback.
- [ ] Deployment runbook: fetch secrets into root-only file mode `0600` → backup check → one-off migration → `docker compose pull` → `docker compose up -d` → verify `/api/v1/ready`, `/api/v1/health`, `/`, login, and scheduler disabled.

### Required pre-staging hardening

- [ ] Run backend container as a non-root user. Current `backend/Dockerfile` runs as root; add a non-root user or Compose `user:` override and test migrations/read access.
- [ ] Add API/web health checks and configure systemd/Compose restart policy.
- [ ] Verify trusted proxy client IP behavior: Caddy sets `X-Forwarded-For`; uvicorn must trust only Caddy's Docker network; verify rate limits bucket real client IPs, not the Caddy container IP.
- [ ] Confirm simulation endpoints are available only under `APP_ENV=staging` and not exposed accidentally to public production traffic.
- [ ] Consider protecting or disabling `/docs`, `/openapi.json`, and `/` redirect if they should not be public in staging.

---

## 5. PostgreSQL provisioning and migrations

### RDS configuration plan

- [ ] Engine: **PostgreSQL 16** (matching local/test).
- [ ] Instance class: `db.t4g.micro` (2 vCPU, 1 GiB RAM), Single-AZ for staging.
- [ ] Storage: 20 GB gp3, storage encryption enabled (AWS-managed key acceptable for staging; customer-managed KMS optional).
- [ ] `PubliclyAccessible=false`; place in the two private subnets; RDS security group only accepts EC2 SG on 5432.
- [ ] Automated backups retained for **7 days**; deletion protection enabled.
- [ ] Preferred maintenance/backup windows in a low-traffic window; note `ap-south-1` local maintenance times.
- [ ] Parameter group: enforce TLS with `rds.force_ssl=1` (or equivalent); confirm parameter group applies to PostgreSQL 16.
- [ ] Database name `fogmode_staging`; dedicated user `fogmode_app` with strong generated password stored in Secrets Manager; do not use the RDS master admin user for the app.
- [ ] Confirm storage autoscaling setting or set a small max storage threshold to avoid surprise; monitor free storage.
- [ ] Run a baseline restore test into a temporary RDS instance or snapshot before relying on backups.

### Database connection

- `DATABASE_URL=postgresql+psycopg://fogmode_app:<password>@<rds-endpoint>:5432/fogmode_staging?sslmode=require`
- Store in Secrets Manager `fogmode/staging/backend-app`; load only on the EC2 instance into a root-only env file.
- Pool settings: current SQLAlchemy defaults (`pool_size=5`, `max_overflow=10`) are sufficient for one API instance; verify against `db.t4g.micro` connection limit before scaling.
- No public database endpoint; no local Docker Postgres in staging.

### Migrations and admin bootstrap

- [ ] Before first migration, confirm RDS is reachable from EC2 and a fresh backup/snapshot exists.
- [ ] Run one-off migration from the EC2 Compose API container with backend env loaded:

```bash
docker compose -f /opt/fogmode/docker-compose.yml run --rm api alembic upgrade head
docker compose -f /opt/fogmode/docker-compose.yml run --rm api alembic current
```

Expected head: **`b4c5d6e7f8a9`**.

- [ ] Confirm `alembic check` or schema matches models with no drift; do not run `alembic downgrade` automatically.
- [ ] Bootstrap the staging admin using the CLI with a strong password supplied from Secrets Manager or a temporary secure environment variable; do not store the admin password in Compose or git:

```bash
docker compose -f /opt/fogmode/docker-compose.yml run --rm \
  -e FOGMODE_ADMIN_PASSWORD="<temporary secret>" \
  api python -m app.db.bootstrap_admin \
  --email <admin-email> --name "<Admin Name>"
```

- [ ] Do not seed production/live data. If mock demo data is needed, run the existing seed command only in staging and record that it is test data.
- [ ] Run a restore test: restore latest snapshot to a temporary database/instance, verify `alembic_version`, row counts, and `/api/v1/ready` pointing at the restored DB with scheduler disabled, then delete the temporary restore target.

---

## 6. Secrets Manager configuration

Two secrets, separate permissions:

1. **`fogmode/staging/internal-hmac-secret`**
   - JSON: `{"hmac_secret":"<32+ random characters>"}`
   - Read by Lambda (existing SAM role, `FOGMODE_HMAC_SECRET_ARN`) and by backend EC2 instance.
   - Same value used as backend `INTERNAL_HMAC_SECRET`.
   - This is the same secret structure expected by `infrastructure/aws/lambda/handler.py`.

2. **`fogmode/staging/backend-app`**
   - JSON containing backend auth/database values, for example:
     ```json
     {
       "auth_secret_key": "<48+ random characters, different from HMAC secret>",
       "database_url": "postgresql+psycopg://fogmode_app:<password>@<rds-endpoint>:5432/fogmode_staging?sslmode=require",
       "railradar_api_key": ""
     }
     ```
   - Read only by the EC2 instance role. Lambda role must **not** have access.
   - No secret value in the Compose file, image, SAM parameters, git repository, or CloudWatch logs.

Setup process (planned, not executed):

- [ ] Generate random values locally with a password manager or `openssl rand -base64 48`; do not paste values into chat or git.
- [ ] Create both secrets with `aws secretsmanager create-secret --region ap-south-1 ...` or console.
- [ ] Attach the EC2 instance role policy allowing `GetSecretValue` on these two ARNs only.
- [ ] Fetch secret JSON at deploy/boot into `/run/fogmode/env` (tmpfs) or `/etc/fogmode/env` with owner root, mode `0600`; export into Compose via `env_file`; never print values.
- [ ] Rotate secrets only with a planned process; warm Lambda containers cache the HMAC secret, so force a cold start/redeploy Lambda after rotation and update backend simultaneously.
- [ ] Confirm no secrets in CloudWatch logs or error responses.

---

## 7. HTTPS and CORS

- [ ] Create DNS A record for `<staging-hostname>` pointing to the EC2 Elastic IP. If using Route 53, create hosted zone (~$0.50/month) and alias/A record.
- [ ] Install Caddy with automatic HTTPS (`staging.example.com { ... }`); ensure ports 80/443 are open and DNS resolves before first start.
- [ ] Caddy routes `/api/*` to `api:8000` and `/*` to `web:3000`; HTTP redirects to HTTPS.
- [ ] Confirm certificate renewal works (Caddy stores certs in a persistent volume).
- [ ] Backend staging environment:
  ```text
  APP_ENV=staging
  CORS_ORIGINS=https://<staging-hostname>
  AUTH_COOKIE_SECURE=true
  AUTH_ALLOW_DEMO_FALLBACK=false
  AUTH_SECRET_KEY=<from backend-app secret>
  DATABASE_URL=<from backend-app secret>
  INTERNAL_HMAC_SECRET=<from internal-hmac-secret>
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
- [ ] Frontend environment:
  ```text
  NEXT_PUBLIC_API_BASE_URL=/api/v1
  BACKEND_INTERNAL_URL=http://api:8000
  ```
- [ ] Confirm browser API calls, auth cookies, CSRF writes, and redirects all use `https://<staging-hostname>` as one origin.
- [ ] Confirm backend sees real client IP via Caddy forwarded headers and rate limits are not all bucketed under one proxy IP.
- [ ] Confirm internal endpoints are reachable over HTTPS from Lambda and reject unsigned requests with `401`/`503`.

### `APP_ENV` decision

Use `APP_ENV=staging` for the hackathon staging deployment so simulation endpoints remain available for the demo. Still set `AUTH_COOKIE_SECURE=true`, `AUTH_ALLOW_DEMO_FALLBACK=false`, and exact HTTPS `CORS_ORIGINS`. If simulation must be disabled, use `APP_ENV=production` and accept that simulation endpoints are blocked. This decision needs approval.

---

## 8. Lambda and SNS configuration

Use the existing `infrastructure/aws/template.yaml`; do not rewrite the delivery logic.

### SAM parameters (planned)

| Parameter | Planned value |
| --- | --- |
| `EnvironmentName` | `staging` |
| `BackendMonitoringUrl` | `https://<staging-hostname>/api/v1/internal/monitoring/run` |
| `BackendDeliveryAckUrl` | empty (derives `.../notifications/delivery`) unless a different URL is approved |
| `MonitoringHmacSecretArn` | ARN of `fogmode/staging/internal-hmac-secret` |
| `MonitoringScheduleExpression` | `rate(5 minutes)` |
| `ScheduleState` | **`DISABLED`** for first deployment |
| `SnsTopicName` | `fogmode-staging-alerts` (or approved name) |
| `DeadLetterQueueName` | `fogmode-staging-monitoring-dlq` |
| `LambdaFunctionName` | `fogmode-staging-monitoring-invoker` |
| `RuleName` | `fogmode-staging-monitoring-schedule` |
| `LogRetentionDays` | `14` |
| `BackendTimeoutSeconds` | `20` |
| `HmacMaxSkewSeconds` | `300` |

### Verify before and after deploy

- [ ] Lambda environment contains `FOGMODE_HMAC_SECRET_ARN`, not the secret value.
- [ ] Lambda role has only logs on its log group, `secretsmanager:GetSecretValue` on the HMAC secret ARN, `sns:Publish` on the alert topic, and `sqs:SendMessage` on the DLQ.
- [ ] EventBridge invoke permission is scoped to the rule ARN.
- [ ] SQS queue policy allows `events.amazonaws.com` only from the rule ARN; SQS-managed SSE and 14-day retention are set.
- [ ] Lambda reserved concurrency 1, timeout 30s, memory 128 MB.
- [ ] EventBridge target retry policy 2 attempts / 3600s; Lambda async retry config and on-failure DLQ present.
- [ ] SNS topic has no real passenger subscriptions for initial smoke tests.
- [ ] Outbox admin endpoints work for the staging admin user (`GET/POST /api/v1/admin/notifications/outbox...`).
- [ ] At-least-once delivery understood: subscribers deduplicate with `notification_id` / `fogmode_notification_id`. Requeue never touches delivered rows.
- [ ] SNS DLQ inspection/redrive runbook reviewed: disable rule, inspect messages in SQS, fix root cause and HMAC/backend issue, then redrive or resend with same event ID only after verification; preserve messages first.

---

## 9. EventBridge initially disabled

- [ ] Deploy the SAM stack with `ScheduleState=DISABLED`.
- [ ] Verify `aws events describe-rule --region ap-south-1 --name fogmode-staging-monitoring-schedule` reports `State: DISABLED`.
- [ ] Do not enable the rule during initial deployment or smoke-test setup.
- [ ] Run only controlled manual Lambda invocations.
- [ ] Enable the rule only after smoke tests pass and explicit approval is recorded (deployment sequence Step 8).

---

## 10. Deployment sequence

Do not run this sequence until approved. Start with account/region and budget checks, then proceed in order.

1. **Validate AWS account and region.**
   - Confirm identity, account, region `ap-south-1`, permissions, budget/billing alarm, SAM CLI, selected domain.
2. **Configure secrets.**
   - Create `fogmode/staging/internal-hmac-secret` and `fogmode/staging/backend-app` in Secrets Manager; create IAM roles/policies with least privilege; note secret ARNs.
3. **Prepare a reachable HTTPS backend.**
   - Create VPC/subnets/SGs/RDS/EC2/Elastic IP, install Docker/Compose/Caddy, configure DNS, fetch secrets, deploy `api` and `web` images, run migrations to `b4c5d6e7f8a9`, bootstrap admin, verify HTTPS, `/health`, `/ready`, login, CSRF, outbox admin access, and internal HMAC rejection for unsigned requests.
4. **Deploy SAM stack with EventBridge disabled.**
   - Validate/build template, deploy `fogmode-staging-aws` with `ScheduleState=DISABLED`, verify Lambda/SNS/DLQ/log group/IAM and rule state `DISABLED`.
5. **Verify Lambda and SNS using controlled test events.**
   - Manually invoke Lambda with a fresh event ID; check `completed`/`ok` response, logs, SNS publish count with no real subscriber, no PII, and duplicate event behavior (`duplicate: true`, no second cycle). Use mock provider; no RailRadar calls.
6. **Verify backend outbox acknowledgements.**
   - Create a controlled mock journey alert; confirm notification + outbox row created atomically; Lambda claims batch; SNS publish acknowledged; outbox row `delivered` with `delivered_at` and `sns_message_id`; no failed/exhausted rows; verify admin outbox list works and audit logging remains intact.
7. **Inspect CloudWatch logs and DLQ.**
   - Confirm 14-day log retention, structured logs, no secrets/signatures/PII, DLQ empty, alarms active (EC2 status, API readiness, RDS storage/connections, Lambda errors, DLQ depth, failed/exhausted outbox rows), budget alerts active.
8. **Enable scheduled execution only after explicit operator approval.**
   - Record approval, run `aws events enable-rule`, watch first scheduled cycle in CloudWatch, confirm no DLQ/outbox failures, monitor cost and logs for 24–48 hours.

### Smoke test checklist details

- [ ] `https://<hostname>/api/v1/health` and `/api/v1/ready` return healthy over TLS.
- [ ] HTTP redirects to HTTPS; cookies include `Secure`, `HttpOnly`, `SameSite=Lax`.
- [ ] Register/login through staging UI; CSRF-protected write succeeds with token and fails without token from untrusted origin.
- [ ] Two-passenger isolation/IDOR checks pass; passenger gets `403` on admin outbox endpoints.
- [ ] Mock journey creation, simulation delay, risk transition, notifications, and monitoring lifecycle work (existing Playwright flows can be adapted as smoke checks; do not consume RailRadar quota).
- [ ] Rate limiter distinguishes client IPs via Caddy forwarded headers; verify a blocked/throttled request returns `429` as expected.
- [ ] Manual Lambda invoke with fresh event ID returns `completed`; repeat same payload returns `duplicate: true` and no second cycle.
- [ ] Outbox row transitions `pending → processing → delivered`; SNS message has notification ID, no PII; fake/test subscriber deduplicates if used.
- [ ] `GET /api/v1/admin/notifications/outbox?status=failed` shows no unexpected rows; audit table has no unexpected entries.
- [ ] CloudWatch log group retention 14 days; DLQ `ApproximateNumberOfMessages` = 0.
- [ ] Database restore test from latest snapshot/PITR into temporary instance succeeds, then delete temporary restore.
- [ ] Live RailRadar quota unchanged (no real RailRadar calls); no real SNS messages to real subscribers.

---

## 11. Monitoring and alarms

### CloudWatch alarms (minimum staging)

- EC2 status check failed (instance and system) → alarm; optionally EC2 auto-recovery.
- EC2 CPU > 80% for 10 minutes; disk usage > 80%; memory > 85% (requires CloudWatch agent).
- API readiness: Route 53 health check or external probe on `https://<hostname>/api/v1/ready`; alert on 2 consecutive failures (Route 53 health checks may add small monthly cost; verify).
- RDS: CPU > 80%, free storage < 20%, database connections near limit, backup/restore failure if available.
- Lambda: `Errors` > 0 over 5 minutes; `Throttles` > 0.
- SQS DLQ: `ApproximateNumberOfMessagesVisible` > 0.
- Outbox: failed or exhausted rows > 0. Use the admin endpoint or a small scheduled EC2/CloudWatch task to publish a custom metric; no silent failure allowed.
- Billing: AWS Budget threshold alerts at 50%, 80%, and 100% of approved budget; CloudWatch billing alarm for estimated charges.
- Log retention: 14 days for Lambda and EC2/Docker logs; do not log secrets, signatures, or passenger PII.

### Operational checks

- [ ] CloudWatch Logs Insights queries documented for event ID, cycle ID, request ID, error rate, and outbox requeues.
- [ ] RDS backup status and restore drill recorded.
- [ ] SNS topic metrics monitored; no real SMS endpoints.
- [ ] Admin outbox requeue procedure tested in staging on a controlled failed row; delivered rows never requeued.
- [ ] DLQ inspection/redrive procedure documented: disable rule, fetch messages with `aws sqs receive-message`, inspect, fix cause, then redrive or replay; preserve messages and avoid duplicate monitoring cycles by reusing event IDs only after confirming idempotency.

---

## 12. Rollback and cleanup

### Application rollback (no infrastructure deletion)

1. Disable EventBridge rule (`aws events disable-rule --region ap-south-1 --name fogmode-staging-monitoring-schedule`).
2. Stop new scheduled invocations; let in-flight Lambda finish.
3. On EC2, pull and start the previous known-good image tags; verify `/api/v1/ready`, `/api/v1/health`, login, and outbox status.
4. If a migration caused issues, restore RDS from the pre-migration snapshot or point-in-time backup into a new DB instance; do not run automatic downgrades. Repoint `DATABASE_URL` only after verification.
5. Keep pending outbox rows and database data; do not delete them during rollback. If backend publishing should stop, set `SNS_OUTBOX_ENABLED=false` and keep in-app notifications working.
6. Keep the SAM stack and logs for diagnosis; only delete after export/inspection.

### Full cleanup (only when staging is retired and approved)

Order matters to preserve data and avoid stranded charges:

1. Disable EventBridge rule.
2. Export any needed DLQ messages and final RDS snapshot/logs.
3. Delete SAM stack: `sam delete --stack-name fogmode-staging-aws --region ap-south-1`.
4. Stop/remove Compose services on EC2; keep logs/snapshots if investigation is needed.
5. Delete ECR repositories/images (`fogmode-staging-api`, `fogmode-staging-web`).
6. Delete DNS record; delete Route 53 hosted zone only if it was created only for Fog Mode.
7. Delete Secrets Manager secrets only after backend and Lambda no longer need them; schedule deletion with recovery window if required.
8. Delete RDS instance only after final snapshot (or if explicitly discarding staging data); delete DB subnet group/parameter group.
9. Terminate EC2, release Elastic IP, delete EBS snapshots and volume; delete security groups, subnets, route tables, internet gateway, VPC.
10. Remove CloudWatch log groups/alarms only if no retention requirement remains.
11. Confirm no remaining resources with cost in the AWS Billing/Cost Explorer and record cleanup.

---

## 13. Deployment prerequisites checklist (exact)

- [ ] Approved architecture, region `ap-south-1`, and monthly budget.
- [ ] AWS CLI and SAM CLI installed and authenticated to the approved non-root role.
- [ ] Domain/subdomain and DNS access approved.
- [ ] Staging Secrets Manager secret ARNs created and permissions scoped.
- [ ] EC2 instance role, VPC, subnets, security groups, Elastic IP, and RDS PostgreSQL 16 provisioned per plan.
- [ ] RDS encrypted, private, backed up (7 days), deletion protection enabled, TLS required.
- [ ] EC2 non-root Docker setup, SSM access, Docker/Compose/Caddy, ECR images built for `linux/arm64`.
- [ ] Backend staging env reviewed: `APP_ENV=staging` decision, secure cookies, demo fallback false, exact CORS origin, `INTERNAL_HMAC_SECRET` match, `SNS_OUTBOX_ENABLED=true`, `MONITORING_SCHEDULER_ENABLED=false`, `TRAIN_DATA_PROVIDER=mock`, empty RailRadar key.
- [ ] Database migrated to `b4c5d6e7f8a9`; admin bootstrapped; restore drill done.
- [ ] Caddy DNS/HTTPS works; `/api/*` routes directly to FastAPI; HMAC headers and client IPs preserved.
- [ ] Existing SAM template validated/built; deployed with `ScheduleState=DISABLED`; no real SNS subscribers.
- [ ] Controlled Lambda invoke, duplicate event, outbox acknowledgement, CloudWatch, DLQ, and alarms verified.
- [ ] Explicit operator approval recorded before `aws events enable-rule`.

**End of plan. Do not execute provisioning or deployment without approval.**
