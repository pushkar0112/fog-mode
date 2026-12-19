# Fog Mode — Phase 11.1 Pre-Provisioning Technical Validation

Date: 2026-12-18
Status: validation only. No AWS resources were created. No deployment, commit, or push was made. No RailRadar quota or SNS messages were used.

This document records local and repository checks for the recommended Phase 11 architecture:

- EC2 `t4g.small` (ARM64) running Docker Compose (`web`, `api`, `caddy`)
- Amazon RDS for PostgreSQL 16 `db.t4g.micro` Single-AZ
- Existing EventBridge → Lambda → SNS outbox SAM stack, deployed with `ScheduleState=DISABLED`

AWS-specific checks were not executed. They are recorded as planned checks with expected evidence.

## 1. Validation summary

| Area | Result | Evidence |
| --- | --- | --- |
| ARM64 backend image | Pass | `docker build --platform linux/arm64` succeeded; image architecture is `arm64` |
| ARM64 frontend image | Pass | `docker build --platform linux/arm64` succeeded; image architecture is `arm64` |
| Backend Python compile | Pass | `uv run python -m compileall -q app` passed |
| Backend tests | Pass | `uv run pytest -q`: 144 passed, 1 warning |
| Frontend tests | Pass | `npm run test`: 34 passed |
| Frontend production build | Pass | `npm run build` completed successfully |
| Lambda handler compile | Pass | `python3.12 -m py_compile infrastructure/aws/lambda/handler.py` passed |
| Caddy configuration | Pass | `caddy validate` returned `Valid configuration` |
| Local Compose configuration | Pass | `docker compose ... config` returned valid configuration |
| Backend readiness probe | Pass | Container with no database returned HTTP 503 with `{"status":"not_ready","database":"unavailable"}` |
| Alembic availability in image | Pass | `alembic --version` returned `alembic 1.20.1` in the ARM64 image |
| AWS network isolation | Not executed | Plan-only check; no AWS resources exist |
| Real AWS TLS/DNS | Not executed | Plan-only check; no domain or certificate exists |
| AWS secrets/IAM | Not executed | Plan-only check; no roles or secrets exist |

## 2. ARM64 compatibility

### 2.1 Base images and native packages

- Backend base image: `python:3.12-slim`. This image supports `linux/arm64`.
- Frontend base image: `node:22-alpine`. This image supports `linux/arm64`.
- Database base image used locally: `postgres:16-alpine`. This image supports `linux/arm64`.
- Caddy base image: `caddy:2`. This image supports `linux/arm64`.

The ARM64 backend build installed all dependencies, including native packages:

- `psycopg-binary` installed the `aarch64` wheel.
- `argon2-cffi-bindings` installed the `aarch64` wheel.
- `uvloop`, `httptools`, `cffi`, and related native packages installed `aarch64` wheels.
- `fog-mode-api` was built and installed successfully.

The ARM64 frontend build completed `npm ci` and `npm run build` successfully. The Next.js standalone output was created.

### 2.2 Application tests on the target runtime

- Backend tests: 144 passed.
- Frontend tests: 34 passed.
- Frontend production build: completed successfully.
- Backend compile check: passed.

### 2.3 Lambda runtime note

The SAM template currently sets Lambda `Architectures: x86_64`. This is valid. The Lambda handler uses Python standard library plus optional `boto3`, which AWS provides in the Python 3.12 runtime. No native package build is required for the Lambda function. Changing it to ARM64 later is optional and would require its own test and deployment approval.

## 3. Docker Compose production configuration

### 3.1 What was validated locally

- The existing local Compose file parses successfully with `docker compose config`.
- It defines separate `postgres`, `api`, and `web` services.
- It uses restart policies and service health checks for PostgreSQL.
- API and web use profiles and separate ports.

### 3.2 What the staging Compose file must contain

The staging Compose file does not exist yet. Before deployment it must include:

- Services: `api`, `web`, `caddy`.
- No PostgreSQL container. The database is RDS.
- No migration command in the API start command. Migrations run as a separate one-off command.
- `restart: unless-stopped` for all three services.
- API health check using `/api/v1/ready`.
- Web health check using `/`.
- Caddy health check using its admin or HTTP endpoint.
- `stop_grace_period: 30s` for the API.
- A dedicated Docker network, for example `fogmode`.
- Only Caddy publishes host ports 80 and 443.
- API port 8000 and web port 3000 are not published on the host.
- A persistent volume for Caddy certificates and data.
- `BACKEND_INTERNAL_URL=http://api:8000` for the web service.
- `FORWARDED_ALLOW_IPS` set for uvicorn so rate limiting can use the real client IP.
- API image run as a non-root user.

### 3.3 Validated image behavior

- The ARM64 backend image contains Alembic and can run migrations.
- The ARM64 backend readiness probe returns HTTP 503 when PostgreSQL is unavailable. This is the expected behavior for a failed dependency.
- The ARM64 frontend image builds the standalone Next.js server successfully.

## 4. Caddy routing

### 4.1 Configuration validated

The following Caddy configuration passed `caddy validate`:

```text
staging.example.com {
  handle /api/* {
    reverse_proxy api:8000
  }
  handle {
    reverse_proxy web:3000
  }
}
```

### 4.2 Header and cookie behavior

- Caddy routes `/api/*` directly to FastAPI. This avoids the Next.js proxy, which does not forward `X-FogMode-*`, `Origin`, or `X-Forwarded-For`.
- Lambda sends HMAC headers to `https://<staging-hostname>/api/v1/internal/monitoring/run`. With direct routing, FastAPI receives all HMAC headers.
- The browser sends `Origin` to Caddy. Caddy forwards it to FastAPI. FastAPI CSRF middleware can validate it.
- Caddy sets `X-Forwarded-For`, `X-Forwarded-Proto`, and `X-Forwarded-Host` by default. The backend must trust Caddy before using them.
- The backend already allows the request `Host` as a valid CSRF origin. With one public HTTPS origin and Caddy preserving `Host`, same-origin browser requests work.
- Auth cookies are set by FastAPI and returned through Caddy. The staging environment must set `AUTH_COOKIE_SECURE=true`.

### 4.3 Trusted proxy requirement

Uvicorn supports `--proxy-headers`. It also reads `FORWARDED_ALLOW_IPS` from the environment. The staging command must enable proxy headers and trust only the Caddy container or its Docker network. The rate limiter uses `request.client.host`, so this setting is required for correct per-client rate limiting. Without it, all browser requests can appear to come from one proxy IP.

### 4.4 TLS requirement

- Caddy needs a public DNS A record pointing to the EC2 Elastic IP.
- Caddy needs inbound ports 80 and 443.
- Caddy will obtain and renew the Let's Encrypt certificate automatically.
- HTTP requests redirect to HTTPS.

## 5. RDS network isolation

AWS resources were not created, so these checks are planned only.

Expected design:

- RDS is in two private subnets in two availability zones.
- RDS `PubliclyAccessible` is `false`.
- RDS security group allows inbound TCP 5432 only from the EC2 security group.
- EC2 is in a public subnet with an internet gateway route.
- No NAT gateway is used.
- `DATABASE_URL` uses `sslmode=require`.
- RDS parameter group enforces TLS with `rds.force_ssl=1`.
- Automated backups are retained for 7 days.
- Deletion protection is enabled.

Planned verification after provisioning:

```text
aws rds describe-db-instances --region ap-south-1 --db-instance-identifier fogmode-staging-db
aws ec2 describe-security-groups --region ap-south-1 --group-ids <rds-security-group-id>
```

Check that `PubliclyAccessible` is `false` and that inbound 5432 comes only from the EC2 security group.

## 6. Secrets Manager and EC2 IAM instance role

### 6.1 Repository and image checks

- No secrets are stored in `backend/Dockerfile` or `frontend/Dockerfile`.
- No secrets are stored in the SAM template except secret ARNs.
- Backend settings are loaded from environment variables.
- The frontend reads `BACKEND_INTERNAL_URL` at request time, so the same image works with different backend hosts.

### 6.2 Planned least-privilege design

- EC2 instance role:
  - `AmazonSSMManagedInstanceCore`
  - `secretsmanager:GetSecretValue` on the two staging secret ARNs only
  - ECR pull permissions on the two staging repositories only
  - CloudWatch Logs permissions on the staging log group only
- Lambda role:
  - CloudWatch Logs on its log group only
  - `secretsmanager:GetSecretValue` on the HMAC secret ARN only
  - `sns:Publish` on the staging topic only
  - `sqs:SendMessage` on the staging DLQ only
- No long-lived AWS access keys are stored on the EC2 instance.
- Secrets are fetched at boot or deploy time into a root-only file with mode `0600`.
- Secret values are not printed in logs or error responses.

### 6.3 Secret rotation note

The Lambda handler caches the HMAC secret in memory. After rotating the HMAC secret, redeploy or force a cold start of the Lambda function and update the backend at the same time.

## 7. TLS, domain, DNS, and secure cookies

### 7.1 What was validated locally

- Caddy configuration syntax is valid.
- Caddy can obtain and renew Let's Encrypt certificates when DNS and ports are correct.

### 7.2 Planned staging settings

```text
APP_ENV=staging
CORS_ORIGINS=https://<staging-hostname>
AUTH_COOKIE_SECURE=true
AUTH_ALLOW_DEMO_FALLBACK=false
INTERNAL_HMAC_SECRET=<from Secrets Manager>
SNS_OUTBOX_ENABLED=true
MONITORING_SCHEDULER_ENABLED=false
TRAIN_DATA_PROVIDER=mock
RAILRADAR_API_KEY=
```

```text
NEXT_PUBLIC_API_BASE_URL=/api/v1
BACKEND_INTERNAL_URL=http://api:8000
```

### 7.3 Cookie and CSRF behavior

- The backend sets secure auth cookies when `AUTH_COOKIE_SECURE=true`.
- CSRF middleware allows the request `Host` as a valid origin. With one public HTTPS origin, same-origin state-changing requests work.
- Caddy must preserve the `Host` header and forward browser requests directly to FastAPI for `/api/*`.
- The `Origin` header from the browser must reach FastAPI unchanged.

## 8. Database migration and backup/restore procedure

### 8.1 Validated facts

- Alembic is installed in the backend container.
- The expected migration head is `b4c5d6e7f8a9`.
- The readiness probe returns HTTP 503 when PostgreSQL is unavailable.
- Backend tests passed: 144.
- Phase 10C recorded an Alembic fresh-head check with no drift.

### 8.2 Planned migration steps

1. Create or restore a database backup.
2. Run the one-off migration command:

```text
docker compose -f /opt/fogmode/docker-compose.yml run --rm api alembic upgrade head
docker compose -f /opt/fogmode/docker-compose.yml run --rm api alembic current
```

3. Confirm the current revision is `b4c5d6e7f8a9`.
4. Bootstrap the staging admin with `python -m app.db.bootstrap_admin`.
5. Do not run migrations automatically on every API restart.

### 8.3 Planned backup and restore checks

- RDS automated backups retained for 7 days.
- Pre-migration manual snapshot or point-in-time recovery point recorded.
- Restore latest backup into a temporary database or instance.
- Verify `alembic_version`, row counts, `/api/v1/ready`, and `/api/v1/health`.
- Delete the temporary restore target after verification.

## 9. EC2 restart and recovery procedure

### 9.1 Planned recovery steps

1. Disable EventBridge rule.
2. Stop and restart the Compose services on EC2.
3. Verify `/api/v1/ready`, `/api/v1/health`, login, CSRF write, and outbox status.
4. If needed, pull previous image tags and restart.
5. If a migration caused failure, restore RDS from a snapshot or point-in-time recovery point.
6. Do not run automatic Alembic downgrades.

### 9.2 Planned alarms

- EC2 status check failure.
- EC2 CPU above 80% for 10 minutes.
- Disk usage above 80%.
- Memory above 85% when the CloudWatch agent is installed.
- API readiness failure on 2 consecutive checks.
- RDS CPU above 80%.
- RDS free storage below 20%.
- RDS connections near the limit.
- Lambda errors greater than 0.
- SQS DLQ messages greater than 0.
- Failed or exhausted outbox rows greater than 0.
- AWS Budget threshold alerts at 50%, 80%, and 100%.

## 10. EventBridge disabled by default

### 10.1 Template support

The SAM template already supports `ScheduleState` with allowed values `ENABLED` and `DISABLED`. The default is `ENABLED`, so staging deployment must explicitly pass `DISABLED`.

### 10.2 Lambda handler validation

- The Lambda handler compiles with Python 3.12.
- Phase 10C recorded SAM `validate` and `build` as passed in a temporary SAM CLI 1.175.0 environment.
- The handler requires HTTPS backend URLs. The staging monitoring URL must be `https://<staging-hostname>/api/v1/internal/monitoring/run`.
- The handler derives the delivery acknowledgement URL by replacing `/monitoring/run` with `/notifications/delivery`.
- The handler validates EventBridge event source, detail type, event ID, time, and optional action.
- The handler uses claim tokens and acknowledges delivered or failed SNS results.

### 10.3 Deployment requirement

- Deploy with `ScheduleState=DISABLED`.
- Verify the EventBridge rule state is `DISABLED`.
- Run only manual Lambda invocations during smoke tests.
- Enable the schedule only after smoke tests pass and explicit approval is recorded.

## 11. Conclusion

The recommended EC2 + Docker Compose + RDS architecture is technically viable for staging. Local checks passed for ARM64 images, application tests, production frontend build, Caddy routing, Compose configuration, Lambda handler compilation, and readiness behavior. AWS-specific networking, IAM, secrets, DNS, TLS, backup restore, monitoring, and budget checks still require provisioning and are listed as remaining blockers.
