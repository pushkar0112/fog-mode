# Fog Mode — Phase 11 AWS Staging Architecture

Date: 2026-12-18
Status: planning only. No AWS resources were created. No deployment, commit, or push was made.

## 1. Executive summary

**Recommended architecture: single EC2 instance running Docker Compose (web, API, Caddy) with Amazon RDS for PostgreSQL 16 Single-AZ, plus the existing EventBridge → Lambda → SNS outbox SAM stack.**

Estimated recurring cost: **about $34–$40 per month** in `ap-south-1`, excluding the domain registration and taxes. See `docs/PHASE_11_AWS_COST_ESTIMATE.md` for assumptions and price sources.

Why this choice:

- **App Runner is not available to new AWS customers.** AWS closed App Runner to new customers starting April 30, 2026. Existing customers can continue, but the notice says AWS will not add new features. It is not a valid choice for a new Fog Mode staging account.
- **ECS Fargate + ALB + RDS costs much more and adds platform work.** The same small staging workload is roughly $65–$100+ per month, with VPC, ECS, ALB, target groups, IAM, and possibly a NAT gateway to manage.
- **EC2 + Docker Compose + RDS reuses the existing images and architecture.** One small ARM instance runs the existing frontend and backend containers behind Caddy. RDS provides managed PostgreSQL with automated backups and point-in-time recovery. No ALB, NAT gateway, ECS cluster, or Redis is required.
- **The existing AWS monitoring and SNS outbox design is preserved.** The SAM stack stays EventBridge → Lambda → SNS with the internal HMAC endpoints and PostgreSQL outbox. EventBridge starts disabled.
- **The hackathon deadline favors this path.** There is no ECS/ALB learning curve, and the existing Compose services, health endpoints, migrations, and tests are reused.

If the budget must be as low as possible and the team accepts simpler but less AWS-integrated secrets and operations, **Lightsail instance + Lightsail managed PostgreSQL** is the lower-cost fallback at about $29–$34 per month.

## 2. Current application shape and constraints

The existing repository and Phase 10C reports establish these facts:

| Area | Current state | Consequence for AWS |
| --- | --- | --- |
| Backend | FastAPI, Python 3.12, `uvicorn`, `backend/Dockerfile` | Runs as a small container. The current image runs as root and has no `HEALTHCHECK`; fix before public staging as a deployment hardening step. |
| Frontend | Next.js 16 standalone image, Node 22 Alpine, non-root `node` | Runs as a separate container. Browser API base is `/api/v1` on the same origin. |
| Database | PostgreSQL 16, Alembic head `b4c5d6e7f8a9` | Keep PostgreSQL. Do not move to DynamoDB. RDS for PostgreSQL 16 is a direct fit. |
| Cache / queue | PostgreSQL tables for cache, quota, rate limits, refresh tokens, scheduler lease; **no Redis or Celery** | Do not provision Redis or ElastiCache. Do not add Celery. |
| Monitoring scheduler | Background scheduler inside FastAPI uses a PostgreSQL lease; CLI worker exists; EventBridge → Lambda calls the internal endpoint | For AWS staging, set `MONITORING_SCHEDULER_ENABLED=false` so EventBridge is the only schedule; the PostgreSQL lease still protects if it is changed later. |
| Notifications | Lambda is the only SNS publisher. PostgreSQL outbox is claimed by Lambda and acknowledged through HMAC endpoints. | Preserve Lambda-only SNS publishing, outbox retries, admin requeue, and at-least-once delivery. |
| Internal API | `/api/v1/internal/monitoring/run` and `/api/v1/internal/notifications/delivery` require HMAC headers over the raw body | The public reverse proxy must preserve `X-FogMode-*` headers when routing internal endpoints to FastAPI. |
| Auth / CSRF | Cookie auth, CSRF double-submit, SameSite/Origin checks, PostgreSQL rate limits | One public HTTPS origin is strongly preferred. The backend needs trusted forwarded IP configuration behind Caddy. |
| Secrets | `AUTH_SECRET_KEY`, DB password, HMAC secret, optional RailRadar key | Use Secrets Manager for staging. Never bake secrets into images, compose files, or the SAM template. |
| Existing SAM stack | EventBridge rule, Lambda invoker, SNS topic, SQS DLQ, CloudWatch log group, IAM role | Deploy with `ScheduleState=DISABLED` first. Reuse `infrastructure/aws/template.yaml`; no rewrite needed. |
| Container images | `backend/Dockerfile`, `frontend/Dockerfile`, Compose file under `infrastructure/local/` | The images are reusable. Staging Compose should not run migrations inside every API restart; run migration as a separate one-off command. |

### Important routing finding

The Next.js proxy at `frontend/app/api/[...path]/route.ts` forwards only a selected set of headers: `accept`, `content-type`, `x-request-id`, `cookie`, `x-csrf-token`, and `authorization`. It does **not** forward `X-FogMode-Timestamp`, `X-FogMode-Event-Id`, `X-FogMode-Signature`, `X-FogMode-Request-Id`, `Origin`, or `X-Forwarded-For`.

Therefore, in staging, Caddy should route `/api/*` **directly to the FastAPI container**, not through Next.js:

```text
Internet 443 ──▶ Caddy ──▶ /api/* ──▶ api:8000 (FastAPI, preserves HMAC and proxy headers)
                         └─▶ /*     ──▶ web:3000 (Next.js pages and static assets)
```

This keeps one public origin, preserves HMAC headers for Lambda, preserves the browser `Origin` header for CSRF checks, and lets FastAPI see the real client IP when Caddy's forwarded headers are trusted. No application code change is required for this routing.

## 3. Options compared

All prices below are planning estimates in USD for `ap-south-1`, using 730 hours per month. They are not account-specific quotes. See the cost document for assumptions and sources.

| Option | Estimated monthly cost | Deployment complexity | HTTPS | Database connectivity | Secrets management | Scaling / reliability | Operational maintenance |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **1. App Runner + managed PostgreSQL** | ~$35–$60 if existing customer; **not available to new customers** | Low in theory: two services + RDS; VPC connector and IAM still needed | Built-in HTTPS and AWS URL | Private RDS through App Runner VPC connector; connector has extra cost and setup | Secrets Manager integration possible; separate service roles | Managed scaling and health checks; service closed to new customers and no new features planned | Low platform ops, but a dead-end AWS service for a new account |
| **2. ECS Fargate + RDS PostgreSQL** | ~$65–$100+; NAT gateway can add ~$33+ | High: VPC/subnets, ECR, ECS cluster/task definitions, ALB, target groups, security groups, IAM, logs | ALB with ACM certificate and Route 53; HTTP→HTTPS redirect | Fargate tasks in public subnets with public IPs, or private subnets + NAT; RDS in private subnets | Task execution role + Secrets Manager `valueFrom`; good IAM control | Best scaling and multi-AZ options; ALB health checks; more moving parts | Highest: ECS deployments, ALB, task definitions, VPC, IAM, patching images |
| **3. EC2 + Docker Compose + PostgreSQL** | **~$34–$40 with RDS**; ~$17–$22 with self-hosted Postgres | Medium-low: one VPC, one EC2, one RDS, Caddy, Compose, ECR or local image build | Caddy auto-TLS (Let's Encrypt) or existing certificate; port 80/443 only | EC2 public subnet → RDS private subnets via security group; no NAT required | EC2 IAM role → Secrets Manager; SSM Session Manager instead of SSH | Single instance / single-AZ. RDS automated backups/PITR; restart via Compose/systemd; manual vertical resize | Medium-low: OS patching, image deploys, Caddy renewal, RDS managed by AWS |
| **4a. Simpler: Lightsail + managed PostgreSQL** | **~$29–$34** | Lowest: Lightsail instance + managed DB + firewall + DNS | Caddy auto-TLS on instance (or Lightsail load balancer at extra cost) | Private Lightsail managed DB; accessible only by Lightsail resources by default | Manual root-only env file or deploy-time fetch; no EC2-style instance role with Secrets Manager | Single instance, single-AZ; Lightsail DB has 7-day PITR and HA option at double cost | Low; fewer AWS controls and no SSM/IAM instance role |
| **4b. Simpler AWS-recommended: ECS Express Mode + RDS** | ~$65–$75 with custom small tasks; ~$90–$105 with default 1 vCPU / 2 GB tasks | Medium: AWS creates ECS service, ALB, TLS, scaling; custom domain and two-service routing still need manual ALB/ACM changes | Built-in HTTPS URL; custom domain by editing ALB listener/ACM/Route 53 | RDS in private subnets; Express services need VPC/subnet and NAT or public subnet choices | Task execution role + Secrets Manager | Good managed scaling; canary deployments only; ALB shared across up to 25 services | Lower than raw ECS, higher than EC2; newer service with less operational familiarity |

### 3.1 App Runner + managed PostgreSQL

- **Cost:** roughly $35–$60 per month if the account already has App Runner access. Two small services (0.25 vCPU / 0.5 GB) at US list rates are about $28/month if active all month, less when idle; RDS adds about $18/month, plus Secrets Manager, VPC connector, logs, and data transfer. App Runner region-specific rates and connector charges must be verified in the console.
- **Deployment complexity:** Low relative to ECS, but still needs two services, a VPC connector for private RDS, IAM, and container images.
- **HTTPS:** Built-in managed HTTPS and an AWS-provided URL; custom domain requires additional configuration.
- **Database connectivity:** Private RDS requires a VPC connector; public RDS is not recommended.
- **Secrets management:** Can use Secrets Manager references and IAM service roles; verify current App Runner secret support before use.
- **Scaling and reliability:** Automatic scaling and health checks are good.
- **Operational maintenance:** Low, but **the service is closed to new AWS customers** and AWS plans no new features. New staging accounts cannot select this option. It is not recommended.

### 3.2 ECS Fargate + RDS PostgreSQL

- **Cost:** about $65–$100+ per month. Two small ARM Fargate tasks (0.25 vCPU / 0.5 GB) cost about $10.60/month; x86 is about $18.94/month. ALB base is about $17.45/month plus LCU and public IPv4 charges; tasks in public subnets also get public IPv4 charges (~$7.30/month for two). RDS adds about $18/month. A NAT gateway adds about $33/month plus data processing if tasks use private subnets. Multi-AZ RDS roughly doubles the database cost.
- **Deployment complexity:** High for a hackathon: ECR, ECS cluster, task definitions, service, ALB listener/target groups, security groups, IAM execution/task roles, VPC routing, CloudWatch logs/alarms.
- **HTTPS:** ALB with ACM certificate and Route 53 alias; HTTP redirect to HTTPS. Requires a domain/ACM setup.
- **Database connectivity:** RDS in private subnets; tasks either in public subnets with public IPs and tight security groups, or private subnets with NAT. Private service-to-service communication needs Cloud Map/service discovery or an internal ALB.
- **Secrets management:** Strong: task execution role reads specific Secrets Manager ARNs via `valueFrom`; task role stays minimal.
- **Scaling and reliability:** Best of the options: multi-AZ, auto scaling, health checks, rolling deployments. Useful later when Fog Mode has real traffic.
- **Operational maintenance:** Highest: more AWS resources to configure, monitor, patch images, and troubleshoot. Overkill for a single-instance staging environment.

### 3.3 EC2 + Docker Compose + PostgreSQL

Two variants are possible:

- **3a. EC2 + RDS PostgreSQL (recommended):** about **$34–$40/month**. Managed database backups/PITR, cloud-managed DB patching, private database subnet, and EC2 IAM role for Secrets Manager/SSM/CloudWatch. This is the best balance for AWS staging.
- **3b. EC2 + PostgreSQL container on the same instance:** about **$17–$22/month**. Cheapest AWS option with a database, but backups, restore tests, major upgrades, and disk tuning become your job. Not recommended for staging unless cost is the only constraint; no managed point-in-time recovery.

For variant 3a:

- **Deployment complexity:** Medium-low. One custom VPC, one public subnet for EC2, two private subnets for the RDS subnet group, one security group pair, one EC2 instance, one RDS instance, one Elastic IP, Caddy, and Docker Compose. No ALB, NAT, ECS, or managed cache.
- **HTTPS:** Caddy on the instance obtains/renews Let's Encrypt certificates automatically. Ports 80 and 443 are the only inbound public ports. An existing certificate can be mounted instead if preferred.
- **Database connectivity:** RDS is not publicly accessible. Its security group accepts TCP 5432 only from the EC2 security group. `DATABASE_URL` uses `sslmode=require`; TLS is enforced on RDS. No NAT gateway is needed because EC2 is in a public subnet and RDS is private.
- **Secrets management:** EC2 instance role reads only the required Secrets Manager secret ARNs. No long-lived AWS access keys on the instance. Secrets are fetched at boot/deploy and written to a root-only file or tmpfs environment file with mode `0600`.
- **Scaling and reliability:** Single instance and single-AZ database; not highly available. RDS automated backups (7 days) and EC2 EBS snapshots provide recovery. The API scheduler lease allows later multi-instance scaling if needed. Caddy and Compose use restart policies; CloudWatch alarms watch instance and application health.
- **Operational maintenance:** OS security patches via SSM Session Manager (no open SSH port), Docker image updates through ECR image tags, Caddy auto-renewal, RDS minor-version maintenance handled by AWS, backup/restore drill before enabling the schedule.

### 3.4 Simpler suitable AWS architecture: Lightsail + managed PostgreSQL

This is the lowest-cost and lowest-setup AWS option.

- **Cost:** about **$29–$34/month**: Lightsail Small-2GB Linux instance $12/month, Lightsail managed PostgreSQL 1 GB / 40 GB SSD $15/month, plus Route 53 hosted zone ($0.50), small snapshot storage, ECR/registry or build storage, Secrets Manager for the HMAC secret ($0.40), and low monitoring/log costs. High-availability database is double the $15 database price ($30/month).
- **Deployment complexity:** Lowest. Lightsail console/API creates the instance and database; firewall rules are simple; Docker Compose + Caddy run on the instance.
- **HTTPS:** Caddy with Let's Encrypt on the instance, or a Lightsail load balancer ($18/month) with a free Lightsail certificate. Caddy avoids the load balancer cost.
- **Database connectivity:** Lightsail managed PostgreSQL is private by default and accepts connections only from Lightsail resources in the same account; data is encrypted at rest and in transit. PostgreSQL 12–16 versions are listed in Lightsail documentation; confirm PostgreSQL 16 and the required extensions/parameters in the chosen region before creating it.
- **Secrets management:** Weakest integration. Lightsail instances do not have an EC2-style IAM instance profile for Secrets Manager. Secrets must be copied to a root-only environment file during deploy, or fetched with temporary credentials from an operator machine. Do not put long-lived AWS access keys on the instance.
- **Scaling and reliability:** Single instance, single-AZ database with 7-day point-in-time restore. Manual vertical resize only. No auto scaling.
- **Operational maintenance:** Low, but fewer AWS-native controls (no SSM, no EC2 IAM role, simpler firewall/metrics, manual OS access via SSH key). Good for a very tight hackathon deadline; slightly less secure and less integrated than EC2 + RDS.

### 3.5 Simpler AWS-recommended option: ECS Express Mode + RDS

AWS recommends ECS Express Mode as the replacement path for App Runner. It creates a Fargate service, ALB with HTTPS, auto scaling, logs, and a default URL. There is no extra Express Mode charge; you pay for Fargate, ALB, logs, and data transfer.

- **Cost:** about $65–$75/month with custom small ARM tasks, or about $90–$105/month with the default 1 vCPU / 2 GB task size. Two Express services can share one ALB, reducing cost versus raw ECS.
- **Deployment complexity:** Medium. Two services, two task definitions, custom domain editing on the ALB listener, ACM certificate, Route 53 record, and subnet/security-group choices.
- **HTTPS:** Built-in HTTPS URL; custom domain requires editing the ALB host-header rule and adding an ACM certificate as documented by AWS.
- **Database connectivity:** RDS in private subnets; public subnet tasks get public IPs, or private subnets need a NAT gateway. A private API service behind an internal ALB and a public frontend adds CloudFront/VPC-origin or similar complexity for server-side proxying.
- **Secrets management:** Task execution role + Secrets Manager; good.
- **Scaling and reliability:** Good managed scaling; canary deployment only; ALB shared up to 25 services.
- **Operational maintenance:** Less than raw ECS, but still more AWS pieces than EC2 Compose. Newer service with fewer team runbooks; not the best choice for a fast hackathon staging deployment.

## 4. Recommended architecture

```text
                         Route 53 / DNS (optional; domain A record)
                                      │
                              Elastic IP (HTTPS 443)
                                      │
                       ┌──────────────▼──────────────┐
                       │ EC2 t4g.small (ARM), Docker  │  security group: 80/443 inbound only
                       │ ┌──────────┐  ┌──────────┐  │  (SSM Session Manager, no SSH port)
                       │ │ web:3000 │  │ api:8000 │  │
                       │ │ Next.js  │  │ FastAPI  │  │
                       │ └────┬─────┘  └────┬─────┘  │
                       │      │  Caddy :443  │        │
                       │      │  /api/* ─────┼──▶ api │
                       │      └── /* ───────┘         │
                       └───────┬──────────────┬──────┘
                               │              │ private subnet, 5432 only from EC2 SG
                               │              ▼
                               │     ┌─────────────────────┐
                               │     │ RDS PostgreSQL 16    │
                               │     │ db.t4g.micro         │
                               │     │ Single-AZ, 20 GB gp3 │
                               │     │ backups 7 days       │
                               │     └─────────────────────┘
                               │
                               │ HTTPS + HMAC (Lambda calls public staging hostname)
                    ┌──────────▼──────────────────────────────┐
                    │ Existing SAM stack (ap-south-1)         │
                    │ EventBridge (initially DISABLED)        │
                    │   └─▶ Lambda monitoring invoker         │
                    │         ├─ Secrets Manager: HMAC secret │
                    │         ├─ SNS topic (no real subs)     │
                    │         └─ SQS DLQ + CloudWatch logs    │
                    └─────────────────────────────────────────┘

Secrets Manager: HMAC secret (Lambda + backend) and backend app secret (EC2 role only)
ECR: private api/web images; EC2 pulls via instance role
CloudWatch: EC2/Docker logs, RDS metrics, alarms, budget alerts
```

### Request flows

- **Browser:** `https://staging.example.com` → Caddy → Next.js. Browser `/api/v1/*` calls → Caddy → FastAPI directly. One origin keeps cookies and CSRF simple.
- **Lambda monitoring:** Lambda signs its request to `https://staging.example.com/api/v1/internal/monitoring/run`; Caddy forwards `/api/*` directly to FastAPI, so all `X-FogMode-*` and `X-FogMode-Signature` headers pass unchanged. The ack URL is derived by replacing `/monitoring/run` with `/notifications/delivery`.
- **Lambda secret:** Lambda reads only `fogmode/staging/internal-hmac-secret` from Secrets Manager through its existing SAM execution role.
- **Backend secret:** EC2 instance role reads `fogmode/staging/backend-app` (and the HMAC secret) at deploy/boot; no AWS keys are stored on disk.
- **Monitoring:** `MONITORING_SCHEDULER_ENABLED=false` on the backend. EventBridge invokes Lambda; Lambda calls the backend; backend creates notifications + outbox rows atomically; Lambda publishes SNS and acknowledges. Outbox rows retry through claim leases; failed exhausted rows can be inspected/requeued by an admin.

## 5. Why this architecture over the alternatives

| Criterion | EC2 Compose + RDS (recommended) | ECS Fargate + ALB + RDS | Lightsail + managed DB | App Runner |
| --- | --- | --- | --- | --- |
| Cost for small staging | ~$34–$40/month | ~$65–$100+/month | ~$29–$34/month | Not available to new customers |
| Hackathon setup time | Low-medium | High | Lowest | N/A |
| Reuses existing Dockerfiles/Compose | Yes | Yes | Yes | Yes |
| Managed PostgreSQL backups/PITR | Yes (RDS) | Yes (RDS) | Yes (7-day PITR) | Yes (RDS) |
| IAM instance role + Secrets Manager + SSM | Yes | Yes (task roles) | No EC2-style instance role | Service role |
| HTTPS without ALB cost | Yes (Caddy) | No (ALB required) | Yes (Caddy) | Built-in |
| Multi-AZ / auto scaling | No (staging acceptable) | Yes | No | N/A |
| Extra AWS services to manage | EC2, RDS, EBS, EIP, ECR | ECS, Fargate, ALB, RDS, ECR, NAT optional | Lightsail instance + DB | App Runner, RDS, VPC connector |

The extra **$5–$8/month** over Lightsail buys EC2 IAM roles, SSM Session Manager without an open SSH port, native Secrets Manager access, CloudWatch agent integration, and RDS PostgreSQL management. That is the better AWS staging baseline for a small team and a short-lived staging environment.

## 6. Preserved architecture and required deployment changes

Preserved:

- FastAPI application and PostgreSQL 16 data model.
- Next.js frontend and single-origin `/api/v1` browser path.
- Alembic migrations through `b4c5d6e7f8a9`.
- PostgreSQL-based cache, quota, rate limits, refresh tokens, and scheduler lease.
- No Redis or Celery.
- EventBridge → Lambda → internal HMAC endpoint → PostgreSQL outbox → SNS pipeline.
- Lambda is the only SNS publisher; outbox retry, claim-token acknowledgement, and admin requeue behavior remain unchanged.
- Existing local development and Docker Compose workflow remains available.

Deployment preparation changes (not app redesign):

1. Add a staging Compose file/override with `api`, `web`, `caddy`, health checks, `restart: unless-stopped`, `stop_grace_period: 30s`, and a separate one-off migration command.
2. Run the backend container as a non-root user and add a health check; this is a staging hardening item identified in Phase 10A.
3. Configure uvicorn/trusted proxy settings so rate limiting uses the real client IP forwarded by Caddy.
4. Add CloudWatch agent/systemd logging and alarms; the SAM template currently has no alarms.
5. Add a CloudWatch/RDS backup/restore drill and an outbox failed-row alarm before enabling the schedule.
6. Keep the existing SAM template unchanged for this phase; deploy it with `ScheduleState=DISABLED`.

## 7. Recommendation and decisions requiring approval

**Recommendation:** deploy the first controlled AWS staging environment as **EC2 `t4g.small` + Docker Compose (`web`, `api`, `caddy`) + RDS PostgreSQL 16 `db.t4g.micro` Single-AZ + existing SAM stack with EventBridge disabled**, in `ap-south-1`, estimated at **$34–$40/month** excluding domain/taxes.

Decisions requiring your approval before any provisioning:

1. **Architecture:** approve EC2 Compose + RDS, or choose Lightsail + managed PostgreSQL for lowest cost.
2. **Region:** approve `ap-south-1` (Mumbai) or choose another region.
3. **Domain and DNS:** provide the staging hostname and DNS provider; decide whether to use an existing domain or create a Route 53 hosted zone. Caddy needs a public DNS record for Let's Encrypt.
4. **Backend `APP_ENV`:** use `staging` for the hackathon demo (simulation endpoints remain available) with production-like secure cookies, no demo fallback, and exact CORS origin. Confirm if you want stricter `production` behavior instead.
5. **RailRadar key:** keep `TRAIN_DATA_PROVIDER=mock` and empty `RAILRADAR_API_KEY` for initial staging; approve any live-data use separately.
6. **Secret ownership:** approve creating two Secrets Manager secrets (HMAC and backend app secret) and the EC2 instance role.
7. **Image registry:** approve private ECR repositories for immutable `api` and `web` images (built off-instance for ARM64), or approve building on the instance.
8. **SNS subscriptions:** approve no real subscribers for the first smoke tests; decide whether a test email/webhook subscription is needed later.
9. **Budget limit and alarms:** approve a monthly budget threshold and alarm notification email.
10. **Backend hardening timing:** approve adding a non-root backend user and health check before public staging traffic.
11. **Schedule enablement:** EventBridge must stay `DISABLED` until smoke tests pass and you explicitly approve enabling it.

No provisioning or deployment has been performed. The next step after approval is to create the deployment configuration files, then follow `docs/PHASE_11_DEPLOYMENT_PLAN.md` and `docs/DEPLOYMENT_CHECKLIST.md` step by step.
