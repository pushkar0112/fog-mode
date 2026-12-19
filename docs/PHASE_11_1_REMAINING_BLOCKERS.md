# Fog Mode — Phase 11.1 Remaining Blockers

Date: 2026-12-18
Status: planning only. No AWS resources were created. No deployment, commit, or push was made.

This document lists the remaining blockers before the recommended EC2 + Docker Compose + RDS staging architecture can be provisioned. It is based on the Phase 11 documents and the local validation in `docs/PHASE_11_1_PRE_PROVISIONING_VALIDATION.md`.

## 1. Hard blockers before public staging traffic

These items must be completed before any public staging URL is used.

1. **Staging Compose file does not exist yet.**
   - The repository has only `infrastructure/local/docker-compose.yml`.
   - A staging Compose file must define `api`, `web`, and `caddy` only.
   - It must not include a PostgreSQL container.
   - It must not run migrations inside the API start command.
   - It must define health checks, restart policies, network isolation, Caddy certificate volume, and direct `/api/*` routing.

2. **Backend container runs as root.**
   - `backend/Dockerfile` has no `USER` instruction.
   - Add a non-root user before public staging traffic.
   - Re-test file permissions, migrations, and health checks after the change.

3. **Backend Dockerfile has no `HEALTHCHECK`.**
   - Add a container health check using `/api/v1/ready`.
   - The image currently has no `curl`. Use a Python check or install `curl`.
   - Keep the health check lightweight and database-aware.

4. **Trusted proxy configuration is not yet verified.**
   - Caddy forwards client IP headers, but uvicorn must trust Caddy.
   - Set `--proxy-headers` and `FORWARDED_ALLOW_IPS` to the Caddy container or Docker network.
   - Verify that the PostgreSQL rate limiter buckets real client IPs.
   - Verify that a blocked client receives HTTP 429 as expected.

5. **No staging secrets exist.**
   - Create `fogmode/staging/internal-hmac-secret`.
   - Create `fogmode/staging/backend-app`.
   - Use strong random values from a password manager or `openssl rand`.
   - Do not store values in git, images, Compose files, or chat.

6. **No EC2 IAM instance role exists.**
   - Create the least-privilege role described in the deployment plan.
   - Attach it to the EC2 instance before starting containers.
   - Verify no long-lived AWS access keys are stored on the instance.

7. **No AWS network or database exists.**
   - Create the VPC, subnets, security groups, EC2 instance, Elastic IP, and RDS instance.
   - Keep RDS private and allow port 5432 only from the EC2 security group.
   - Enable RDS encryption, 7-day backups, deletion protection, and TLS.

8. **No domain or DNS record exists.**
   - Caddy needs a public DNS A record for Let's Encrypt.
   - Confirm the staging hostname and DNS provider before provisioning.

9. **No database migration has been run in AWS.**
   - Run `alembic upgrade head` as a one-off command.
   - Expected head: `b4c5d6e7f8a9`.
   - Bootstrap the staging admin separately.
   - Do not seed live railway data; use mock data only.

10. **No backup restore drill has been performed.**
    - Restore a snapshot or point-in-time recovery point into a temporary database.
    - Verify `alembic_version`, row counts, `/api/v1/ready`, and `/api/v1/health`.
    - Delete the temporary restore target after verification.

## 2. Monitoring and alerting blockers

These do not block a first manual smoke test, but they block a complete staging operations setup.

11. **No CloudWatch alarms exist yet.**
    - Create alarms for EC2 status, CPU, disk, memory, API readiness, RDS CPU, RDS storage, RDS connections, Lambda errors, DLQ depth, and budget thresholds.

12. **Outbox failure alarm needs an implementation path.**
    - CloudWatch cannot directly query PostgreSQL outbox rows.
    - Use the admin outbox endpoint, a small scheduled check on EC2, or a future custom metric.
    - Do not enable EventBridge until this failure mode is visible.

13. **No log retention or log shipping configuration exists yet.**
    - Set CloudWatch log retention to 14 days.
    - Ship EC2, Docker, and Lambda logs to CloudWatch.
    - Confirm logs do not contain secrets, signatures, or passenger PII.

14. **No budget alarm exists yet.**
    - Create an AWS Budget with threshold alerts.
    - Set the approved monthly staging budget before provisioning.

## 3. Deployment configuration blockers

15. **SAM stack must be deployed with `ScheduleState=DISABLED`.**
    - The template default is `ENABLED`.
    - Pass `DISABLED` explicitly during the first deployment.

16. **No ECR repositories exist yet.**
    - Create private repositories for `api` and `web`.
    - Build both images for `linux/arm64`.
    - Push immutable tags or digests.
    - Set lifecycle policy to keep the last 5 to 10 images.

17. **No Route 53 or DNS setup exists yet.**
    - Create or reuse a hosted zone.
    - Add an A record from the staging hostname to the EC2 Elastic IP.
    - Confirm DNS propagation before starting Caddy.

18. **No Caddy production configuration file exists yet.**
    - Create the production Caddyfile with `/api/*` routed to `api:8000` and `/*` routed to `web:3000`.
    - Add a persistent volume for certificates and data.
    - Verify HTTP redirects to HTTPS.

19. **No CloudWatch agent configuration exists yet.**
    - Install and configure the agent for CPU, memory, disk, and log shipping.
    - Verify the agent starts after EC2 reboot.

## 4. Application and code decisions still open

20. **`APP_ENV` choice is not approved.**
    - Use `staging` to keep simulation endpoints available for the hackathon demo.
    - Use `production` to disable simulation endpoints.
    - In both cases, set secure cookies, no demo fallback, and exact HTTPS CORS.

21. **Simulation and demo data policy is not approved.**
    - Confirm whether mock demo data will be seeded in staging.
    - Confirm that no live RailRadar calls will be made without approval.

22. **SNS subscriber policy is not approved.**
    - Confirm no real subscribers for initial smoke tests.
    - Decide whether a controlled test email or webhook subscription is needed later.

23. **RailRadar live data is not approved.**
    - Keep `TRAIN_DATA_PROVIDER=mock` and `RAILRADAR_API_KEY=` empty for initial staging.
    - Approve any live provider use separately.

## 5. Validated items that are no longer blockers

These checks passed during Phase 11.1 validation:

- Backend ARM64 image builds successfully.
- Frontend ARM64 image builds successfully.
- Backend Python compile passes.
- Backend tests pass: 144.
- Frontend tests pass: 34.
- Frontend production build passes.
- Lambda handler compiles with Python 3.12.
- Caddy configuration validates.
- Local Compose configuration validates.
- Backend readiness probe returns 503 when PostgreSQL is unavailable.
- Alembic is available in the backend image.
- The SAM template supports `ScheduleState=DISABLED`.
- Phase 10C recorded SAM `validate` and `build` as passed.

## 6. Decisions requiring your approval

1. Approve the EC2 Compose + RDS architecture, or choose the Lightsail fallback.
2. Approve region `ap-south-1`, or choose another region.
3. Approve the staging hostname and DNS provider.
4. Approve creating the two Secrets Manager secrets.
5. Approve creating the EC2 IAM instance role and SAM stack IAM role.
6. Approve the monthly budget threshold and alert email.
7. Approve `APP_ENV=staging` for the hackathon demo, or choose stricter production behavior.
8. Approve keeping `TRAIN_DATA_PROVIDER=mock` and no RailRadar calls initially.
9. Approve no real SNS subscribers for first smoke tests.
10. Approve adding a non-root user and health check to the backend Docker image before public traffic.
11. Approve the Caddy routing that sends `/api/*` directly to FastAPI.
12. Approve EventBridge remaining disabled until smoke tests pass and you explicitly enable it.

No provisioning or deployment should start until these decisions are approved and the hard blockers are resolved.
