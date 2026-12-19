# Fog Mode — Phase 11.2 Staging Configuration Report

Date: 2026-12-18
Status: configuration complete. No AWS resources were created. No deployment, commit, or push was made. No RailRadar quota or SNS messages were used.

## 1. Scope and result

Phase 11.2 closes the application and deployment-configuration blockers from `docs/PHASE_11_1_REMAINING_BLOCKERS.md`. The recommended architecture remains unchanged:

- EC2 `t4g.small` (ARM64) running Docker Compose (`api`, `web`, `caddy`)
- Amazon RDS for PostgreSQL 16 `db.t4g.micro` Single-AZ
- Existing SAM stack with EventBridge `DISABLED`

The repository now contains a staging Compose file, a production Caddyfile, a hardened backend image, deployment-time validation, and review-only AWS network, IAM, secret, CloudWatch, and SAM configuration.

## 2. Modified and created files

Application files:

- `backend/Dockerfile`: non-root `fogmode` user (uid 1000), owned application files, Python-based health check, no added runtime dependency.
- `backend/app/deployment_validation.py`: deployment-time staging environment validation.

Staging deployment files:

- `infrastructure/aws/staging/docker-compose.yml`
- `infrastructure/aws/staging/Caddyfile`
- `infrastructure/aws/staging/env.staging.nonsecret.example`
- `infrastructure/aws/staging/env.staging.secrets.example`

IAM and security files:

- `infrastructure/aws/staging/iam/ec2-trust-policy.json`
- `infrastructure/aws/staging/iam/ec2-instance-role-policy.json`
- `infrastructure/aws/staging/iam/lambda-role-policy.json`

AWS review-only IaC and configuration:

- `infrastructure/aws/staging/network-and-rds.yaml`
- `infrastructure/aws/staging/cloudwatch-and-alarms.yaml`
- `infrastructure/aws/staging/samconfig.toml`
- `infrastructure/aws/staging/secrets-manager.md`

Documentation:

- `docs/PHASE_11_2_STAGING_CONFIGURATION_REPORT.md`
- `docs/PHASE_11_2_DEPLOYMENT_RUNBOOK.md`

## 3. Backend container hardening

The backend image now:

- Runs as non-root user `fogmode` (uid 1000, gid 1000).
- Owns `/app` with `chown -R fogmode:fogmode /app`.
- Uses a health check against `/api/v1/ready` through Python `urllib`, so no `curl` package is needed.
- Keeps runtime dependencies limited to the package dependencies in `backend/pyproject.toml`.
- Starts uvicorn on port 8000. The staging Compose command adds `--proxy-headers` and `--forwarded-allow-ips`.

Verified image details:

- Architecture: `arm64`.
- Container user: `uid=1000(fogmode) gid=1000(fogmode)`.
- Python version: 3.12.16.

## 4. Staging Compose configuration

`infrastructure/aws/staging/docker-compose.yml` defines only:

- `api`
- `web`
- `caddy`

It does not define PostgreSQL. RDS is the database.

It includes:

- `restart: unless-stopped` for all services.
- `stop_grace_period: 30s` for the API.
- API health check using `/api/v1/ready`.
- Web health check using `/`.
- Caddy health is provided by the Caddy image and its configuration.
- A shared Docker network named `fogmode-staging`.
- Only Caddy publishes host ports 80 and 443.
- API port 8000 and web port 3000 are not published.
- Persistent volumes for Caddy data and configuration.
- `BACKEND_INTERNAL_URL=http://api:8000` for the web service.
- `FORWARDED_ALLOW_IPS` for uvicorn trusted-proxy handling.
- Deployment validation before API startup.

## 5. Caddy routing

`infrastructure/aws/staging/Caddyfile` routes:

- `/api/*` directly to `api:8000`.
- `/*` to `web:3000`.

This preserves:

- `X-FogMode-*` HMAC headers for Lambda.
- Browser `Origin` for CSRF checks.
- Caddy forwarded client IP headers.

Caddy also sets security headers and enables automatic HTTPS redirect.

## 6. Trusted proxy and rate limiting

The staging API command is:

```text
uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips 172.16.0.0/12
```

Local verification:

- Sent 240 requests from `10.0.0.20` through the container with `X-Forwarded-For`.
- The 241st request from the same IP returned HTTP 429.
- A request from `10.0.0.21` returned HTTP 200.
- This confirms that rate limits are bucketed by the forwarded client IP, not by the proxy IP.

Operators should narrow `FORWARDED_ALLOW_IPS` to the actual `fogmode-staging` subnet after provisioning.

## 7. Deployment-time environment validation

`backend/app/deployment_validation.py` validates:

- `APP_ENV=staging`
- `AUTH_SECRET_KEY` length
- `AUTH_COOKIE_SECURE=true`
- `AUTH_ALLOW_DEMO_FALLBACK=false`
- Exact HTTPS CORS origin
- `TRAIN_DATA_PROVIDER=mock`
- Empty `RAILRADAR_API_KEY`
- `MONITORING_SCHEDULER_ENABLED=false`
- `SNS_OUTBOX_ENABLED=true`
- `INTERNAL_HMAC_SECRET` length
- `DATABASE_URL` includes `sslmode=require`
- Positive rate limits
- Standard runtime validation from `Settings.validate_runtime()`

The module exits 0 on success and 1 with a problem list on failure. It does not print secret values.

Local test result:

- With default development values: validation failed as expected.
- With staging values: validation passed.

## 8. Secrets Manager configuration

Documented in `infrastructure/aws/staging/secrets-manager.md`.

Secret names:

- `fogmode/staging/internal-hmac-secret`
- `fogmode/staging/backend-app`

Required fields are documented without values. Secret values must be generated and stored only in AWS Secrets Manager.

## 9. IAM policies

Review-only JSON policies are documented:

- `infrastructure/aws/staging/iam/ec2-trust-policy.json`
- `infrastructure/aws/staging/iam/ec2-instance-role-policy.json`
- `infrastructure/aws/staging/iam/lambda-role-policy.json`

EC2 permissions are limited to SSM, the two staging secrets, the two ECR repositories, and the staging log group. Lambda permissions are limited to its log group, the HMAC secret, the staging SNS topic, and the staging DLQ. The Lambda policy matches the existing SAM template.

## 10. RDS and network configuration

`infrastructure/aws/staging/network-and-rds.yaml` documents review-only CloudFormation resources for:

- VPC `10.20.0.0/16`
- One public subnet and two private subnets
- Internet gateway and public route table
- EC2 security group with inbound 80 and 443 only
- RDS security group with inbound 5432 only from the EC2 security group
- RDS DB subnet group in two private subnets
- RDS PostgreSQL 16 `db.t4g.micro`, 20 GB gp3, encrypted, private, 7-day backups, deletion protection

No AWS resources were created.

## 11. CloudWatch and alarms

`infrastructure/aws/staging/cloudwatch-and-alarms.yaml` documents review-only CloudWatch configuration for:

- EC2 log group with 14-day retention.
- EC2 status check, CPU, RDS CPU, RDS storage, RDS connections, Lambda errors, Lambda throttles, DLQ, and outbox alarms.

The outbox alarm is a placeholder for a custom metric because CloudWatch cannot query PostgreSQL directly. The runbook documents a small staging check that publishes `FogMode/Outbox/FailedOrExhaustedRows`.

## 12. EventBridge disabled by default

`infrastructure/aws/staging/samconfig.toml` sets:

```text
ScheduleState=DISABLED
```

The existing SAM template default remains `ENABLED`, so the staging deployment must pass `DISABLED` explicitly. The runbook repeats this requirement.

## 13. Migration, backup, and restore

Migration commands and restore drill steps are documented in `docs/PHASE_11_2_DEPLOYMENT_RUNBOOK.md`. Expected Alembic head remains `b4c5d6e7f8a9`.

## 14. Rollback and cleanup

Rollback and full cleanup steps are documented in `docs/PHASE_11_2_DEPLOYMENT_RUNBOOK.md`. The steps disable EventBridge first, restore previous image tags, and avoid automatic Alembic downgrades.

## 15. Actual test results

| Check | Result | Evidence |
| --- | --- | --- |
| Backend tests | Pass | `uv run pytest -q`: 144 passed, 1 warning |
| Frontend tests | Pass | `npm run test`: 34 passed |
| Frontend production build | Pass | `npm run build` completed successfully |
| Backend Python compile | Pass | `uv run python -m compileall -q app` |
| Lambda handler compile | Pass | `python3 -m py_compile infrastructure/aws/lambda/handler.py` |
| Backend ruff | Pass | `uv run ruff check app tests` |
| Backend ARM64 image | Pass | Architecture `arm64`; non-root user uid 1000 |
| Frontend ARM64 image | Pass | Architecture `arm64` |
| Staging Compose config | Pass | `docker compose config` returned valid configuration |
| Caddy config | Pass | `caddy validate` returned `Valid configuration` |
| Deployment validation (dev values) | Expected failure | Validation rejected development settings |
| Deployment validation (staging values) | Pass | Validation passed |
| Trusted proxy rate limiting | Pass | 429 after 240 requests; different forwarded IP returned 200 |
| Container communication | Pass | Backend ready 200, frontend root 200, frontend proxy 200 |

## 16. Remaining blockers

These items still require AWS provisioning or approval:

1. AWS account, region, budget, and billing alarm are not configured.
2. VPC, subnets, security groups, EC2, Elastic IP, and RDS are not created.
3. ECR repositories and image pushes are not done.
4. Secrets Manager secrets are not created.
5. EC2 IAM instance role is not created.
6. Domain, DNS, and TLS certificate flow are not configured.
7. Database migration and admin bootstrap are not run in AWS.
8. Backup restore drill is not performed.
9. CloudWatch alarms and log shipping are not created.
10. Outbox failed-row alarm needs the custom metric implementation.
11. SAM stack is not deployed, even with EventBridge disabled.
12. Approval decisions from `docs/PHASE_11_1_REMAINING_BLOCKERS.md` are still open.

## 17. Deployment prerequisites

Before provisioning, obtain approval for:

- Architecture and region `ap-south-1`
- Staging hostname and DNS provider
- Secret creation
- IAM role creation
- Monthly budget and alert email
- `APP_ENV=staging`
- Mock provider and empty RailRadar key
- No real SNS subscribers for first smoke tests
- Non-root backend image and health check
- Direct Caddy routing for `/api/*`
- EventBridge remaining disabled until smoke tests pass

## 18. Final verdict

The application and deployment-configuration blockers for Phase 11.2 are closed. The repository is ready for controlled AWS staging provisioning after the approval gates are satisfied and the remaining AWS resources are created using `docs/PHASE_11_2_DEPLOYMENT_RUNBOOK.md`.

No AWS resources were provisioned, deployed, committed, or pushed in this phase.