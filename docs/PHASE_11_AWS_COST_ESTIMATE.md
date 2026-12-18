# Fog Mode — Phase 11 AWS Staging Cost Estimate

Date: 2026-12-18
Status: planning estimate only. No AWS resources were created and no cost was incurred.

## 1. How to read this estimate

This document separates:

1. **Verified reference prices** — public list prices checked on 2026-12-18 from AWS pages, AWS public price-list snapshots, or public price references. They are not account-specific quotes.
2. **Estimated totals** — calculated from those reference prices using the stated usage assumptions. Actual bills vary by region, free-tier eligibility, taxes, discounts, data transfer, and traffic.

**All estimates are in USD, in `ap-south-1` (Mumbai), for 730 hours per month, excluding taxes, domain registration, AWS Support, and exchange rates.** Verify the final numbers in the AWS Pricing Calculator and the AWS Billing console before approval.

Sources checked:

- AWS App Runner pricing and availability-change documentation.
- AWS ECS Express Mode documentation and FAQ.
- AWS Lambda, SNS, SQS, Secrets Manager, ELB, Fargate, VPC, Route 53, CloudWatch, EBS, RDS, and EC2 public pricing pages and price lists.
- AWS Lightsail instance and managed-database documentation/pricing.
- Public region price references (`aws-pricing.com`, `vmprices.com`, `infracompare.com`, `clowdey.ai`) for `ap-south-1` rates checked on 2026-12-18.

### Main assumptions

- One staging environment, one region: `ap-south-1`.
- EventBridge schedule every 5 minutes = **8,640 invocations/month**; schedule disabled until approval.
- Lambda: 128 MB, about 1 second average = about **1,106 GB-seconds/month**.
- SNS: low demo volume, up to **1,000 publishes and 1,000 email deliveries/month**; no real SMS; no real passenger subscribers.
- PostgreSQL: single small staging database, about 20 GB, low traffic.
- Logs: low staging log volume (roughly 17 MB/month Lambda logs and tens of MB for EC2/Docker), 14-day retention.
- No ALB for the recommended architecture; Caddy terminates TLS on the EC2 instance.
- No NAT gateway for the recommended architecture; EC2 is in a public subnet; RDS is private.
- No real SMS, OpenSearch, ElastiCache/Redis, CloudFront, WAF, or multi-AZ database unless explicitly stated.

## 2. Verified reference prices

These are reference list prices, not final quotes. Some regional rates come from public price references rather than a bill.

| Item | Region / unit | Reference price | Source type |
| --- | --- | --- | --- |
| EC2 `t4g.small` Linux on-demand | `ap-south-1` | **$0.0112/hour ≈ $8.18/month** | Public regional price reference checked 2026-12-18 |
| EC2 `t4g.micro` Linux on-demand | `ap-south-1` | **$0.0056/hour ≈ $4.09/month** | Same |
| EBS `gp3` storage | `ap-south-1` | **$0.0912/GB-month** | AWS public price reference |
| Public IPv4 address | AWS global | **$0.005/hour ≈ $3.65/month** | AWS VPC pricing |
| RDS PostgreSQL `db.t4g.micro` Single-AZ | `ap-south-1` | **~$0.021/hour ≈ $15.33/month** | Public RDS price reference; verify in calculator |
| RDS `gp3` storage | `ap-south-1` | **$0.131/GB-month** | Public price reference checked 2026-11/12 |
| RDS backup storage beyond free allocation | — | Up to total provisioned storage is free for automated backups; additional storage ~$0.095/GB-month (US reference) | AWS RDS pricing; verify region |
| Fargate Linux ARM | `ap-south-1` | **$0.02383/vCPU-hour + $0.00261/GB-hour** | Public regional Fargate reference |
| Fargate Linux x86 | `ap-south-1` | **$0.04256/vCPU-hour + $0.004655/GB-hour** | Same |
| Application Load Balancer | `ap-south-1` | **~$0.0239/hour ≈ $17.45/month** base + LCU charges (~$0.008/LCU-hour) | AWS ELB price list snapshot; verify |
| NAT gateway | AWS regional | **$0.045/hour ≈ $32.85/month** plus ~$0.045/GB processed | AWS VPC pricing |
| Secrets Manager | AWS | **$0.40/secret-month + $0.05 per 10,000 API calls** | AWS pricing page |
| EventBridge | AWS | Scheduled events normally $0; conservative upper bound ~$1/million events | AWS EventBridge pricing |
| Lambda | AWS | **$0.20/million requests + $0.0000167/GB-second**; free tier 1M requests + 400,000 GB-s/month | AWS Lambda pricing |
| SNS Standard | AWS | **$0.50/million publishes**; email **$2/100,000 deliveries**; HTTP **$0.06/100,000**; free tier 1M publishes, 1,000 email/month, 100,000 HTTP/month | AWS SNS pricing/FAQ |
| SQS Standard | AWS | **$0.40/million requests**; 1M requests/month free for all customers | AWS SQS pricing |
| CloudWatch Logs | AWS | ~**$0.50/GB ingest + $0.03/GB-month stored** after free allowance; often 5 GB/month free tier | AWS CloudWatch pricing |
| Route 53 hosted zone | AWS | **$0.50/month** for first 25 hosted zones; DNS queries ~$0.40/million | AWS Route 53 pricing |
| Lightsail Linux Small-2GB | `ap-south-1` available | **$12/month** (2 vCPU, 2 GB RAM, 60 GB SSD, included transfer) | AWS Lightsail documentation |
| Lightsail managed PostgreSQL Standard | `ap-south-1` available | **$15/month** for 1 GB RAM, 40 GB SSD, 100 GB transfer; HA $30/month | AWS Lightsail FAQ/docs; verify current bundle in console |
| App Runner | US list reference | Active **$0.064/vCPU-hour + $0.007/GB-hour**; provisioned memory **$0.007/GB-hour** | AWS App Runner pricing page; regional rates may differ |
| App Runner availability | Global | **Closed to new customers since April 30, 2026**; existing customers only | AWS App Runner end-of-support notice |

## 3. Option cost summary

| Option | Assumed staging stack | Estimated monthly cost | Confidence / notes |
| --- | --- | --- | --- |
| **1. App Runner + managed PostgreSQL** | 2 App Runner services (0.25 vCPU / 0.5 GB), RDS `db.t4g.micro` Single-AZ, 20 GB gp3, Secrets Manager, Route 53, low logs | **~$35–$60/month** if account has existing access; **not available to new customers** | Estimate. US App Runner rates used; ap-south-1 and VPC connector charges not verified. Disqualified for new accounts. |
| **2. ECS Fargate + ALB + RDS** | 2 Fargate tasks (0.25 vCPU / 0.5 GB), 1 ALB, RDS `db.t4g.micro` Single-AZ, 20 GB gp3, public IPs, no NAT | **~$65–$100+/month** | Estimate. ARM tasks and low LCU; x86 and NAT gateway add cost. Prior Phase 10A estimate was ~$70–$100+. |
| **3a. EC2 + Docker Compose + RDS (recommended)** | EC2 `t4g.small`, 30 GB gp3, Elastic IP, RDS `db.t4g.micro` Single-AZ + 20 GB gp3, Secrets Manager (2), Route 53, ECR, CloudWatch, existing SAM stack | **~$34–$40/month** | Estimate based on verified regional unit prices. Excludes domain registration. Best balance. |
| **3b. EC2 + Docker Compose + self-hosted PostgreSQL** | EC2 `t4g.small`, 30 GB gp3, EBS snapshots, Elastic IP, Secrets Manager, Route 53, ECR, SAM stack | **~$17–$22/month** | Estimate. Cheapest AWS option with database, but no managed DB/PITR; manual backups/upgrades. |
| **4a. Lightsail + Lightsail managed PostgreSQL** | Lightsail Small-2GB instance + 1 GB standard managed PostgreSQL, Route 53, Secrets Manager, low logs/snapshots | **~$29–$34/month** | Estimate. Lowest cost and simplest. HA DB adds $15/month. Weaker secrets/IAM integration. |
| **4b. ECS Express Mode + RDS** | 2 Express services sharing one ALB, custom small ARM Fargate tasks, RDS Single-AZ | **~$65–$75/month** with custom small tasks; **~$90–$105/month** with default 1 vCPU / 2 GB tasks | Estimate. Express Mode has no extra fee; pay for Fargate, ALB, logs, data. Custom domain requires manual ALB/ACM edits. |

## 4. Recommended stack: EC2 Compose + RDS line items

Assumed configuration:

- EC2 `t4g.small` (2 vCPU, 2 GB ARM), public subnet, Elastic IP, 30 GB gp3.
- Docker Compose: Next.js `web`, FastAPI `api`, Caddy reverse proxy.
- RDS PostgreSQL 16 `db.t4g.micro` (1 GB RAM), Single-AZ, 20 GB gp3, 7-day automated backups, private subnets.
- Two Secrets Manager secrets: HMAC secret (Lambda + backend) and backend app secret (EC2 role).
- Private ECR repositories for `api` and `web` images; EC2 pulls via role.
- Route 53 hosted zone (domain registration separate).
- CloudWatch Logs/alarms within low/free tier.
- Existing SAM stack: EventBridge (disabled until approval), Lambda, SNS, SQS DLQ, CloudWatch logs.

| Line item | Monthly calculation | Low estimate | High estimate |
| --- | --- | --- | --- |
| EC2 `t4g.small` | 730h × $0.0112 | $8.18 | $8.18 |
| EBS gp3 30 GB | 30 × $0.0912 | $2.74 | $2.74 |
| Public IPv4 / Elastic IP | 730h × $0.005 | $3.65 | $3.65 |
| RDS `db.t4g.micro` Single-AZ | 730h × ~$0.021 | $15.33 | $15.33 |
| RDS gp3 20 GB | 20 × $0.131 | $2.62 | $2.62 |
| Route 53 hosted zone | $0.50/month | $0.50 | $0.50 |
| ECR image storage | ~0.5–1 GB private images | $0.00 | $0.20 |
| Secrets Manager | 2 secrets × $0.40 | $0.80 | $0.80 |
| CloudWatch Logs/alarms (EC2 + Docker) | low volume, 14-day retention | $0.50 | $1.50 |
| Existing SAM stack (EventBridge/Lambda/SNS/SQS/Lambda logs) | low volume, no SMS | $0.05 | $0.15 |
| Data transfer out | likely below 100 GB/month free allowance | $0.00 | $2.00 |
| **Subtotal, excluding domain** | | **$34.37** | **$37.67** |
| Domain registration (optional/existing) | ~$10–$15/year | ~$0.85 | ~$1.25 |
| **Estimated total** | | **~$35** | **~$39** |

**Planning figure:** **$34–$40 per month** excluding taxes and any existing domain.

Notes:

- If using the Lightsail-style shared secret approach and storing the backend app secret in a root-only env file, Secrets Manager drops from $0.80 to $0.40/month, saving $0.40/month. Not recommended for security.
- Adding a NAT gateway adds about **$33/month** plus data processing. Not needed in this architecture.
- Adding an ALB adds about **$17.45/month** base plus LCU/IPv4 charges. Not needed with Caddy.
- Multi-AZ RDS roughly doubles the database instance cost (about +$15/month instance + doubled storage/backup considerations).
- Real SMS can dominate SNS costs. Do not subscribe real SMS recipients during staging/demo.

## 5. Option 1: App Runner + managed PostgreSQL

Assume two services, each 0.25 vCPU / 0.5 GB, low traffic, using US list rates as a rough guide:

| Line item | Estimate |
| --- | --- |
| App Runner compute (2 services) | ~$10–$29/month depending on idle/active time; active-all-month estimate ~$28.50 |
| RDS PostgreSQL `db.t4g.micro` + 20 GB gp3 | ~$17.95/month |
| Secrets Manager (2) | ~$0.80/month |
| Route 53 / ECR / logs / data transfer | ~$1–$3/month |
| VPC connector (if required for private RDS) | extra; verify current pricing |
| **Estimated total** | **~$35–$60/month** |

**Status:** not available to new AWS customers since April 30, 2026. Existing App Runner customers can continue; new staging accounts should not plan around it.

## 6. Option 2: ECS Fargate + ALB + RDS PostgreSQL

Assumes ARM64 tasks to reduce cost, public subnets with public IPs, no NAT gateway, low LCU, single-AZ RDS.

| Line item | Low estimate | High estimate |
| --- | --- | --- |
| Fargate: 2 tasks × 0.25 vCPU / 0.5 GB ARM | $10.60 | $18.94 (if x86) |
| ALB base | $17.45 | $17.45 |
| ALB LCU | $1.00 | $5.00 |
| Public IPv4: ALB + two tasks | $7.30 | $10.95 |
| RDS `db.t4g.micro` + 20 GB gp3 | $17.95 | $17.95 |
| Secrets Manager (2), ECR, Route 53, logs | $1.50 | $3.50 |
| Data transfer | $0.00 | $3.00 |
| **Subtotal** | **~$56** | **~$77** |
| NAT gateway (if private tasks) | $0 | +$32.85+ and data processing |
| **Planning estimate** | **~$65/month** | **~$100+/month** |

Extra reasons cost can rise: multi-AZ RDS, x86 tasks, more replicas for frontend/API, longer Lambda/backend logs, ALB LCU at higher traffic, CloudWatch dashboards, WAF, or NAT gateway.

## 7. Option 3b: EC2 + self-hosted PostgreSQL

| Line item | Estimate |
| --- | --- |
| EC2 `t4g.small` | $8.18 |
| EBS gp3 30 GB (OS + Docker + Postgres data) | $2.74 |
| EBS snapshots (retained backups) | ~$1.00–$2.00 |
| Public IPv4 / Elastic IP | $3.65 |
| Route 53, ECR, Secrets Manager, logs, SAM stack, data transfer | ~$2.00–$4.50 |
| **Estimated total** | **~$17–$22/month** |

This removes the RDS cost but also removes managed PostgreSQL backups, point-in-time recovery, storage scaling, and DB patching. Not recommended for staging unless budget is the overriding constraint.

## 8. Option 4a: Lightsail + managed PostgreSQL

| Line item | Estimate |
| --- | --- |
| Lightsail Linux Small-2GB instance | $12.00 |
| Lightsail managed PostgreSQL 1 GB / 40 GB SSD (Standard) | $15.00 |
| Route 53 hosted zone | $0.50 |
| Secrets Manager (HMAC; or 2 secrets) | $0.40–$0.80 |
| ECR or image build storage | $0.00–$0.20 |
| CloudWatch/logs/instance snapshots | ~$1.00–$2.50 |
| Existing SAM stack | $0.05–$0.15 |
| **Estimated total** | **~$29–$34/month** |

High-availability Lightsail database is about **$30/month** for the DB, adding **~$15/month**. Lightsail includes public IPv4 and a transfer allowance in the instance bundle; verify Mumbai transfer allowances.

## 9. Option 4b: ECS Express Mode + RDS

| Line item | Custom small tasks (ARM) | Default tasks (1 vCPU / 2 GB ARM) |
| --- | --- | --- |
| Express Mode fee | $0 | $0 |
| Fargate: two services | ~$10.60 | ~$42.42 |
| Shared ALB + LCU + public IPv4 | ~$23–$29 | ~$23–$29 |
| RDS `db.t4g.micro` + 20 GB gp3 | ~$17.95 | ~$17.95 |
| Secrets Manager, ECR, Route 53, logs, data | ~$3–$6 | ~$3–$6 |
| **Estimated total** | **~$65–$75/month** | **~$90–$105/month** |

Custom domain requires manual changes to the ALB listener rule, ACM certificate, and Route 53 record. A private API service plus public frontend adds more networking work; the cost above assumes the simpler public-service setup.

## 10. Free-tier assumptions versus paid usage

| Service | Free-tier assumption | When paid usage starts |
| --- | --- | --- |
| Lambda | 1 million requests + 400,000 GB-s/month | Beyond free tier: $0.20/M requests + duration |
| SNS | 1M publishes + 1,000 email deliveries/month; HTTP 100,000 free | Publish/email/HTTP beyond free tier; SMS always varies by destination |
| SQS | 1M requests/month for all customers | $0.40/M standard requests beyond free tier |
| CloudWatch | 5 GB logs/data, 10 alarms, basic metrics within applicable free tier | Extra ingestion/storage/alarms/metrics |
| EventBridge | Scheduled AWS events normally no charge | Conservative $1/M custom events assumption if applicable |
| EC2 / RDS / EBS / IPv4 | New-account free trials may exist but are not assumed | Always-on staging is treated as paid |
| Secrets Manager | Trial only; not a permanent free tier | $0.40/secret-month + API calls |
| Lightsail | Limited AWS Free Tier credits/trial may exist | Fixed monthly bundle prices |
| Route 53 | No permanent free hosted zone | $0.50/month hosted zone + queries |

Do not rely on free-tier eligibility for staging cost. The recommended estimate assumes paid usage for EC2, RDS, EBS, and IPv4.

## 11. Cost drivers and review points

1. **Domain / DNS:** Route 53 hosted zone is $0.50/month; domain registration is about $10–$15/year and billed separately.
2. **NAT gateway:** avoid it. About $33/month plus data processing; not needed for EC2 Compose + RDS.
3. **ALB:** avoid it for the first staging deployment. About $17.45/month base plus LCU/IPv4; Caddy covers TLS.
4. **Multi-AZ RDS:** better availability, roughly double database compute cost. Not required for staging; plan before production.
5. **Fargate architecture:** ARM64 tasks are about half the cost of x86 in `ap-south-1`; build multi-arch images if choosing ECS later.
6. **SNS SMS / real subscribers:** can quickly exceed compute costs. Use no real SMS; keep email/HTTP test subscriptions controlled.
7. **RailRadar quota:** does not change AWS infrastructure cost directly, but real API calls require an approved key; keep `TRAIN_DATA_PROVIDER=mock` for staging baseline.
8. **Logs and retention:** keep 14-day retention for staging; avoid debug logging; put CloudWatch logs for Docker on a rotation/retention policy.
9. **Snapshots and backups:** RDS automated backups up to provisioned size are included; additional retention/snapshots and EBS snapshots add small storage charges. Retain 7 daily backups for staging.
10. **Data transfer:** first 100 GB/month out is generally free; demo traffic should be far below that. Monitor if public video/assets are added (Flight Mode 3D assets are served by Next.js and could add transfer, but still likely small for staging).

## 12. Cost safeguards to apply before deployment

- Create an AWS Budget (for example, a small monthly staging budget) and a billing alarm before creating resources.
- Deploy the SAM stack with `ScheduleState=DISABLED`; enable only after controlled smoke tests and approval.
- Set backend `MONITORING_SCHEDULER_ENABLED=false`; EventBridge is the only scheduler.
- Keep `MonitoringScheduleExpression` at `rate(5 minutes)` or slower.
- Keep Lambda reserved concurrency 1, timeout 30 seconds, memory 128 MB, retries 2 / max age 3600 seconds.
- Keep outbox limits at max attempts 5, batch limit 50, lease 60 seconds.
- Keep CloudWatch retention at 14 days or less; use `LOG_LEVEL=INFO`.
- Use no real SNS subscribers for smoke tests; no real SMS.
- Keep `TRAIN_DATA_PROVIDER=mock` and empty RailRadar key unless a live-data budget is approved.
- Avoid NAT gateway, ALB, Multi-AZ RDS, CloudFront/WAF, and extra environments until needed.
- Add CloudWatch alarms for EC2 status/CPU/disk, API readiness, RDS storage/connections, Lambda errors, DLQ depth, and failed/exhausted outbox rows.
- Review Cost Explorer after the first 24–48 hours and after the first scheduled week.

## 13. Estimate confidence and what must be verified before purchase

Verified or directly seen from public sources:

- App Runner closed to new customers.
- EC2 `t4g.small` and `t4g.micro` `ap-south-1` rates, EBS gp3 rate, public IPv4 rate, Fargate ARM/x86 `ap-south-1` rates, ALB base rate, Secrets Manager rate, Route 53 hosted zone rate, Lightsail bundle prices, SNS/Lambda/SQS/CloudWatch rates, RDS `db.t4g.micro` `ap-south-1` price and gp3 storage rate.
- ECS Express Mode has no extra service fee and shares an ALB across services.

Must be verified in the AWS console / Pricing Calculator before approval:

- Current RDS PostgreSQL 16 engine support and final RDS `db.t4g.micro` price in `ap-south-1` (including any promotions or free trial).
- Current Lightsail PostgreSQL 16 availability and `ap-south-1` transfer allowance.
- App Runner regional rates and VPC connector charges only if the account is an existing App Runner customer.
- Any taxes, credits, Savings Plans, or account-specific discounts.
- Actual data transfer and CloudWatch log volume after deployment.

**No purchase or deployment should happen until the pricing is confirmed and the architecture decision is approved.**
