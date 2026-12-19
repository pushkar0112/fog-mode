# Fog Mode — Phase 11.2 Staging Deployment Runbook

Date: 2026-12-18
Status: RUNBOOK ONLY. Do not execute provisioning or deployment without approval.

Architecture: EC2 `t4g.small` + Docker Compose (`api`, `web`, `caddy`) + RDS PostgreSQL 16 `db.t4g.micro` Single-AZ + SAM stack with EventBridge `DISABLED`, in `ap-south-1`.

Estimated cost: about $34–$40 per month excluding domain and taxes.

## 0. Approval gates

Do not start until these are approved:

- [ ] Architecture: EC2 Compose + RDS, or Lightsail fallback.
- [ ] Region `ap-south-1`.
- [ ] Staging hostname and DNS provider.
- [ ] Monthly budget and alert email.
- [ ] Secret creation.
- [ ] IAM role creation.
- [ ] `APP_ENV=staging`.
- [ ] `TRAIN_DATA_PROVIDER=mock` and empty `RAILRADAR_API_KEY`.
- [ ] No real SNS subscribers for first smoke tests.
- [ ] Explicit approval before enabling EventBridge.

## 1. AWS account and region setup

```bash
aws sts get-caller-identity
aws configure get region
```

Confirm:

- Non-root deployment role.
- AWS CLI and SAM CLI installed.
- Budget and billing alarm configured.
- Approved staging hostname.

## 2. Create Secrets Manager secrets

Create `fogmode/staging/internal-hmac-secret`:

```json
{
  "hmac_secret": "<32 or more random characters>"
}
```

Create `fogmode/staging/backend-app`:

```json
{
  "auth_secret_key": "<48 or more random characters>",
  "database_url": "postgresql+psycopg://fogmode_app:<password>@<rds-endpoint>:5432/fogmode_staging?sslmode=require",
  "railradar_api_key": ""
}
```

Rules:

- Generate values with a password manager or `openssl rand -base64 48`.
- Do not paste values into chat, git, images, or Compose files.
- Do not give Lambda access to `fogmode/staging/backend-app`.

## 3. Create IAM roles

Create the EC2 instance role using:

- Trust policy: `infrastructure/aws/staging/iam/ec2-trust-policy.json`
- Permissions: `infrastructure/aws/staging/iam/ec2-instance-role-policy.json`

Create the EC2 instance profile and attach it to the instance.

The Lambda role is created by the SAM template. Its least-privilege policy is documented in:

- `infrastructure/aws/staging/iam/lambda-role-policy.json`

## 4. Provision network and RDS

Use `infrastructure/aws/staging/network-and-rds.yaml` as review-only IaC or create the resources manually.

Required settings:

- VPC `10.20.0.0/16`.
- Public subnet `10.20.1.0/24` for EC2.
- Private subnets `10.20.11.0/24` and `10.20.12.0/24` for RDS.
- Internet gateway and public route table.
- No NAT gateway.
- EC2 security group: inbound 80 and 443 only; outbound 443 and 5432 to RDS.
- RDS security group: inbound 5432 only from the EC2 security group.
- RDS PostgreSQL 16 `db.t4g.micro`, 20 GB gp3, encrypted, private, 7-day backups, deletion protection.

Verify:

```bash
aws rds describe-db-instances --region ap-south-1 --db-instance-identifier fogmode-staging-db
aws ec2 describe-security-groups --region ap-south-1 --group-ids <rds-security-group-id>
```

Check that `PubliclyAccessible` is `false` and that inbound 5432 comes only from the EC2 security group.

## 5. Provision EC2

Launch one EC2 `t4g.small` ARM64 instance:

- Ubuntu 24.04 LTS arm64 or Amazon Linux 2023 arm64.
- 30 GB gp3 encrypted root volume.
- Elastic IP attached.
- Least-privilege instance profile.
- SSM agent active.
- No inbound SSH port.

Install:

- Docker Engine
- Docker Compose plugin
- AWS CLI, if needed
- CloudWatch agent, if used

Create the deployment directory:

```bash
sudo mkdir -p /opt/fogmode
sudo chown root:root /opt/fogmode
```

Copy these files to `/opt/fogmode`:

- `infrastructure/aws/staging/docker-compose.yml`
- `infrastructure/aws/staging/Caddyfile`
- `infrastructure/aws/staging/env.staging.nonsecret.example`

Rename the nonsecret example to `env.staging.nonsecret` and edit non-secret values if needed.

## 6. Configure DNS and Caddy

Create a DNS A record:

```text
staging.example.com -> <EC2 Elastic IP>
```

Wait for DNS propagation. Then start Caddy through Compose after the API and web are healthy.

Caddy will obtain and renew the Let's Encrypt certificate automatically.

## 7. Build and push ARM64 images

Build both images for `linux/arm64`:

```bash
docker build --platform linux/arm64 -t fogmode-backend:arm64-validation -f backend/Dockerfile backend
docker build --platform linux/arm64 -t fogmode-frontend:arm64-validation -f frontend/Dockerfile frontend
```

Tag and push to private ECR repositories:

```bash
aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin <account>.dkr.ecr.ap-south-1.amazonaws.com
docker tag fogmode-backend:arm64-validation <account>.dkr.ecr.ap-south-1.amazonaws.com/fogmode-staging-api:<git-sha>
docker tag fogmode-frontend:arm64-validation <account>.dkr.ecr.ap-south-1.amazonaws.com/fogmode-staging-web:<git-sha>
docker push <account>.dkr.ecr.ap-south-1.amazonaws.com/fogmode-staging-api:<git-sha>
docker push <account>.dkr.ecr.ap-south-1.amazonaws.com/fogmode-staging-web:<git-sha>
```

Set ECR lifecycle policy to keep the last 5 to 10 images.

## 8. Fetch secrets on EC2

Use the instance role to fetch both secrets and write a root-only file:

```bash
sudo install -o root -g root -m 0600 /dev/null /opt/fogmode/env.staging.secrets
```

Merge the secret values into that file. Do not print the values. The file must contain:

```text
AUTH_SECRET_KEY=<from fogmode/staging/backend-app>
DATABASE_URL=<from fogmode/staging/backend-app>
INTERNAL_HMAC_SECRET=<from fogmode/staging/internal-hmac-secret>
```

The Compose file reads both non-secret and secret files through `env_file`.

## 9. Run migrations

Before the first migration, confirm RDS is reachable from EC2. Then run:

```bash
cd /opt/fogmode
docker compose -f docker-compose.yml run --rm api alembic upgrade head
docker compose -f docker-compose.yml run --rm api alembic current
```

Expected current revision: `b4c5d6e7f8a9`.

Bootstrap the staging admin:

```bash
docker compose -f docker-compose.yml run --rm \
  -e FOGMODE_ADMIN_PASSWORD="<temporary secret>" \
  api python -m app.db.bootstrap_admin \
  --email <admin-email> --name "<Admin Name>"
```

Do not seed live railway data. Use mock data only if approved.

## 10. Start staging services

Set image and host values:

```bash
export FOGMODE_API_IMAGE=<account>.dkr.ecr.ap-south-1.amazonaws.com/fogmode-staging-api:<git-sha>
export FOGMODE_WEB_IMAGE=<account>.dkr.ecr.ap-south-1.amazonaws.com/fogmode-staging-web:<git-sha>
export STAGING_HOSTNAME=staging.example.com
export FORWARDED_ALLOW_IPS=$(docker network inspect fogmode-staging -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}')
```

Start:

```bash
cd /opt/fogmode
docker compose -f docker-compose.yml up -d
docker compose -f docker-compose.yml ps
```

Verify:

```bash
curl -fsS https://staging.example.com/api/v1/health
curl -fsS https://staging.example.com/api/v1/ready
```

## 11. Deploy SAM stack with EventBridge disabled

Validate and build:

```bash
cd infrastructure/aws
sam validate --template-file template.yaml
sam build --template-file template.yaml
```

Deploy with `ScheduleState=DISABLED` using `infrastructure/aws/staging/samconfig.toml` or equivalent parameter overrides:

```bash
sam deploy --config-file infrastructure/aws/staging/samconfig.toml
```

Required overrides include:

```text
EnvironmentName=staging
BackendMonitoringUrl=https://staging.example.com/api/v1/internal/monitoring/run
MonitoringHmacSecretArn=<arn>
ScheduleState=DISABLED
```

Verify:

```bash
aws events describe-rule --region ap-south-1 --name fogmode-staging-monitoring-schedule
```

The state must be `DISABLED`.

## 12. Controlled smoke tests

Run these checks before enabling the schedule:

- `https://<hostname>/api/v1/health` and `/api/v1/ready` return healthy over TLS.
- HTTP redirects to HTTPS.
- Auth cookies include `Secure`, `HttpOnly`, and `SameSite=Lax`.
- Register and login through the staging UI.
- CSRF-protected write succeeds with a token and fails without one.
- Passenger isolation and IDOR checks pass.
- Admin outbox endpoints require admin access.
- Mock journey creation, simulation delay, risk transition, and notifications work.
- No RailRadar quota is used.
- Rate limiter distinguishes client IPs.
- Manual Lambda invoke with a fresh event ID returns `completed`.
- Repeating the same event ID returns `duplicate: true` and does not run a second cycle.
- Outbox row transitions from `pending` to `processing` to `delivered`.
- SNS message contains no PII.
- DLQ has zero messages.

Manual Lambda invoke example:

```bash
aws lambda invoke --region ap-south-1 --function-name fogmode-staging-monitoring-invoker --payload '{"version":"0","id":"<fresh-event-id>","detail-type":"Scheduled Event","source":"aws.events","time":"2026-12-18T00:00:00Z","detail":{}}' /tmp/scratchpad/lambda-response.json
cat /tmp/scratchpad/lambda-response.json
```

## 13. Monitoring and alarms

Create the alarms documented in `infrastructure/aws/staging/cloudwatch-and-alarms.yaml` or equivalent AWS CLI commands.

Minimum alarms:

- EC2 status check failed.
- EC2 CPU above 80% for 10 minutes.
- Disk usage above 80%.
- Memory above 85% when the CloudWatch agent is installed.
- API readiness failure on 2 consecutive checks.
- RDS CPU above 80%.
- RDS free storage below 20%.
- RDS connections near the limit.
- Lambda errors greater than 0.
- Lambda throttles greater than 0.
- SQS DLQ messages greater than 0.
- Outbox failed or exhausted rows greater than 0.
- AWS Budget thresholds at 50%, 80%, and 100%.

For the outbox alarm, publish a custom metric from a small staging check because CloudWatch cannot query PostgreSQL. The check should call the admin outbox endpoint and publish `FogMode/Outbox/FailedOrExhaustedRows` with value 0 or the failed count.

Set CloudWatch log retention to 14 days for Lambda and EC2/Docker logs.

## 14. Backup and restore drill

Before relying on backups:

1. Create a manual RDS snapshot or record a point-in-time recovery time.
2. Restore into a temporary RDS instance.
3. Point a temporary API configuration at the restored database.
4. Verify `alembic_version`, row counts, `/api/v1/ready`, and `/api/v1/health`.
5. Delete the temporary restore target.

Do not delete the temporary target before verification.

## 15. Enable EventBridge

Only after smoke tests pass and explicit approval is recorded:

```bash
aws events enable-rule --region ap-south-1 --name fogmode-staging-monitoring-schedule
```

Watch the first scheduled cycle in CloudWatch. Confirm:

- No DLQ messages.
- No failed or exhausted outbox rows.
- No Lambda errors.
- Cost and logs remain normal for 24 to 48 hours.

## 16. Rollback

Application rollback without infrastructure deletion:

1. Disable EventBridge:

```bash
aws events disable-rule --region ap-south-1 --name fogmode-staging-monitoring-schedule
```

2. On EC2, pull and start the previous known-good image tags.
3. Verify `/api/v1/ready`, `/api/v1/health`, login, and outbox status.
4. If a migration caused failure, restore RDS from the pre-migration snapshot or point-in-time recovery point into a new DB instance. Do not run automatic Alembic downgrades.
5. If backend publishing should stop, set `SNS_OUTBOX_ENABLED=false` while keeping in-app notifications working.
6. Keep pending outbox rows and database data.

## 17. Full cleanup

Only when staging is retired and approved. Order matters:

1. Disable EventBridge rule.
2. Export needed DLQ messages, logs, and final RDS snapshot.
3. Delete SAM stack:

```bash
sam delete --stack-name fogmode-staging-aws --region ap-south-1
```

4. Stop and remove Compose services on EC2.
5. Delete ECR repositories and images.
6. Delete DNS record and hosted zone if created only for Fog Mode.
7. Delete Secrets Manager secrets after backend and Lambda no longer need them. Use the recovery window if required.
8. Delete RDS instance after final snapshot, then DB subnet group and parameter group.
9. Terminate EC2, release Elastic IP, delete EBS snapshots and volume, then security groups, subnets, route tables, internet gateway, and VPC.
10. Remove CloudWatch log groups and alarms if no retention requirement remains.
11. Confirm no remaining billable resources in Cost Explorer.

## 18. Deployment prerequisites checklist

- [ ] Approved architecture, region, budget, hostname, and DNS.
- [ ] AWS CLI and SAM CLI installed and authenticated.
- [ ] Secrets created.
- [ ] IAM roles created.
- [ ] VPC, subnets, security groups, EC2, Elastic IP, and RDS created.
- [ ] RDS encrypted, private, backed up, deletion protection enabled, TLS required.
- [ ] ECR images built for `linux/arm64` and pushed.
- [ ] Backend non-root image and health check verified.
- [ ] Staging env reviewed and validated.
- [ ] Database migrated to `b4c5d6e7f8a9`.
- [ ] Admin bootstrapped.
- [ ] Restore drill completed.
- [ ] Caddy DNS and HTTPS verified.
- [ ] `/api/*` routes directly to FastAPI.
- [ ] SAM template validated and built.
- [ ] SAM deployed with `ScheduleState=DISABLED`.
- [ ] Controlled Lambda invoke and duplicate event verified.
- [ ] Outbox acknowledgement verified.
- [ ] CloudWatch logs, DLQ, and alarms verified.
- [ ] Explicit approval recorded before enabling EventBridge.