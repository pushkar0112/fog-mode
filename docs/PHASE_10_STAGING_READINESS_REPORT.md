# Fog Mode — Phase 10A Staging Deployment Readiness Report

Date: 2026-12-18
Scope: controlled staging readiness audit. No cloud resources were created or deployed. No commit or push was made. Flight Mode was not modified. No real RailRadar requests were made.

---

## 1. Executive summary

Fog Mode is **ready for controlled staging** after a small set of infrastructure and configuration changes. The application has real authentication, refresh-token rotation, CSRF protection, RBAC, PostgreSQL-backed rate limiting, persistent RailRadar quota and cache, a lease-locked monitoring scheduler, structured logs, and health/readiness probes.

**Verdict: ready for Phase 10B planning, with blockers that must be closed before public staging traffic.** The main blockers are deployment configuration, not application logic: HTTPS/TLS termination, staging secrets, a managed PostgreSQL plan with backups, trusted-proxy setup for client IPs, safe migration execution, and container runtime hardening.

**Recommended hosting platform: Render** for the first staging deployment. Estimated staging cost is about **$20–$33 per month** (estimate, see section 11). Railway is a close second for usage-based pricing; AWS costs more and adds operational work.

Regression results are at the Phase 9 baseline: **backend 123 passed**, **frontend 34 passed**, **Playwright 11 passed**, Ruff/ESLint/TypeScript/build passing. One test-isolation fix was needed in `backend/tests/test_railradar.py` (see section 2 and 14).

---

## 2. Current repository status

- Branch: `main`, HEAD `f4ff4d1` ("Add phases 8-9: train mode reliability, observability, and security hardening"), tracking `origin/main`.
- `git diff`: no tracked changes at audit start.
- Untracked files: `portfolio/` only. This is unrelated content (static portfolio page and Cloudflare Worker config), has no secrets, and was left untouched. It is not part of Fog Mode and should not be deployed.
- Ignored files: `.env`, `frontend/.env.local`, `frontend/.next/`, `frontend/node_modules/`, `frontend/next-env.d.ts`, `frontend/tsconfig.tsbuildinfo`, `backend/.venv/`, Python caches, Playwright reports/test results, and tool folders (`.cloud-attachments/`, `.freebuff/`).
- Sensitive configuration check: `.env` and `frontend/.env.local` are ignored and untracked. Both contain local-only database credentials; `.env` also has a configured real `RAILRADAR_API_KEY` (value never printed). No secrets were found in tracked files, the untracked `portfolio/` folder, or the built frontend bundle (`frontend/.next/static`). `frontend/.env.local` also contains backend database URLs; the frontend does not need them and they must not be copied to staging.
- Documentation reviewed: `FINAL_REVIEW.md`, `PRODUCTION_READINESS_REPORT.md`, `ARCHITECTURE.md`, `DEVELOPMENT.md`, `RELEASE_CANDIDATE_REPORT.md`, `README.md`, `.env.example`.

---

## 3. Backend readiness

| Area | Status | Notes / evidence |
| --- | --- | --- |
| FastAPI production startup | Ready with config | `Settings.validate_runtime()` runs in FastAPI lifespan. Tested directly: `APP_ENV=production` fails on missing/short `AUTH_SECRET_KEY`, `AUTH_COOKIE_SECURE=false`, `AUTH_ALLOW_DEMO_FALLBACK=true`, and `CORS_ORIGINS=*`; a valid production settings set passes. Database connectivity failure logs an error and `/api/v1/ready` returns `503`; the process still starts and reports degraded `/api/v1/health`. |
| Authentication / refresh rotation | Ready | Argon2id passwords, HS256 access tokens (15 min), hashed opaque refresh tokens (7 days), row-locked rotation with reuse revocation, logout revocation. Covered by `test_auth.py` and `test_release_security.py`. |
| CSRF / CORS | Ready for same-origin proxy | Double-submit cookie + `X-CSRF-Token` and `Origin` allowlist on unsafe cookie requests. `CORS_ORIGINS` must be the exact public HTTPS origin. `allow_credentials=False` means browser traffic must use the same-origin frontend proxy; direct cross-origin cookie calls will not work. |
| Database pooling | Weak / default | `create_engine` uses `pool_pre_ping=True` and SQLAlchemy defaults (`pool_size=5`, `max_overflow=10`, `pool_recycle` unset). No environment overrides and no statement timeout. Check managed Postgres connection limits before horizontal scaling. |
| Alembic migrations | Ready | 7 migrations through `e1f2a3b4c5d6`; every migration has `downgrade()`. Fresh temp DB `upgrade head` + `check` passed with no drift. Compose runs `alembic upgrade head && uvicorn`; staging should run migrations as a separate one-off job before traffic. |
| Scheduler lifecycle / lease | Ready | `BackgroundMonitoringScheduler` starts/stops in lifespan; PostgreSQL lease in `monitoring_scheduler_state`; renewal loss stops the cycle; owner-only state writes; 5-second locked retry; optional CLI worker `python -m app.workers.monitor` shares the same lease. Lease, lease-loss, restart takeover, and multi-worker behavior tested. |
| RailRadar quota / cache | Ready | Persistent quota rows with `SELECT ... FOR UPDATE`, separate schedule/live/other/failed counters, monthly/per-minute limits, emergency reserve, fail-closed on DB errors; shared PostgreSQL cache plus per-process L1 cache. Read-only check of the live local DB row: 2026-12 `used=5/500`, schedule 3, live 2, other 0, failed 0, header remaining 491. No live calls made in Phase 10A. |
| Rate limiting | Ready with proxy caveat | PostgreSQL buckets: 20/min auth and 240/min general API, shared across workers. Uses `request.client.host`; behind a reverse proxy, configure trusted forwarded headers (`FORWARDED_ALLOW_IPS` / platform setting) or all clients will share the proxy IP. If the DB is unreachable, rate limiting fails open. |
| Health / readiness | Ready | `/api/v1/health` checks DB and provider, returns safe `degraded`; `/api/v1/ready` returns `503` with safe JSON when DB is down; `/api/v1/health/provider`, `/api/v1/monitoring/status`, `/api/v1/admin/monitoring` expose safe diagnostics. |
| Logging / errors | Ready | JSON access and application logs include request ID, path, status, latency, worker/cycle IDs; error envelope has stable codes and no stack traces or DB details. No external log sink is configured. |
| OpenAPI docs | Gap | `/`, `/docs`, and `/openapi.json` remain enabled in production. Decide whether to disable or protect them for staging. |

---

## 4. Frontend readiness

| Area | Status | Notes |
| --- | --- | --- |
| Production build | Ready | `next build` succeeded with standalone output; 16 app routes plus `/_not-found`. Rebuild ran in Phase 10A. |
| API base URL | Ready | Browser uses `NEXT_PUBLIC_API_BASE_URL` (default `/api/v1`, a path, not a host). Server-side proxy reads `BACKEND_INTERNAL_URL` per request at runtime. |
| Cookie / CSRF forwarding | Ready | `frontend/app/api/[...path]/route.ts` forwards `cookie`, `x-csrf-token`, and `authorization`; forwards `set-cookie` back. Browser `lib/api.ts` reads the non-HttpOnly CSRF cookie and sends `X-CSRF-Token` on unsafe methods. |
| Auth persistence | Ready | HttpOnly access/refresh cookies set by API through the same-origin proxy; `services/api.ts` calls `/auth/refresh`; login/register/logout pages exist. |
| Error handling | Ready | Shared API error envelope handling with status, code, details; proxy returns `502 backend_unreachable` when the API is unreachable. |
| Mobile responsiveness | Verified by tests | Existing Playwright mobile project (390×844) passed both mobile specs; no manual device-lab review in this pass. |
| Env/secret exposure | Safe | Only `NEXT_PUBLIC_API_BASE_URL` is public, and its default is the relative path `/api/v1`. Static bundle scan found no `RAILRADAR_API_KEY`, `AUTH_SECRET_KEY`, `DATABASE_URL`, or token strings. Do not put secrets in any `NEXT_PUBLIC_*` variable. `BACKEND_INTERNAL_URL` is server-only. |
| Frontend container | Ready | Multi-stage standalone image, runs as non-root `node`, default runtime `BACKEND_INTERNAL_URL`. |

---

## 5. Security readiness

Verified controls:

- Production startup fails safely for missing/short `AUTH_SECRET_KEY`, insecure cookie flag, demo fallback enabled, or wildcard CORS (tested directly with `Settings.validate_runtime()`).
- RBAC: `/api/v1/admin/*` requires `ADMIN`; public registration always creates `PASSENGER`; admin bootstrap is CLI-only (`python -m app.db.bootstrap_admin`) and requires a strong password. No default admin password exists.
- IDOR: journey, risk, alternatives, monitoring, notifications, and settings are scoped to the authenticated user. Tests cover two-user isolation and admin-only access.
- CSRF, cookie attributes (`HttpOnly`, `SameSite=Lax`, `Secure` in production), origin checks, and refresh-token rotation/reuse revocation are implemented and tested.
- Secrets are not logged or returned by provider/monitoring/health diagnostics; `.env` is ignored; no tracked secret found.
- Simulation endpoints are blocked when `APP_ENV=production`; `monitoring/run?force=true` is blocked in production (`403`).
- Dependency scans from Phase 7: `pip-audit` 0 vulnerabilities, `npm audit` 0 vulnerabilities; not re-run in Phase 10A.

Staging security configuration to set (placeholders only; never commit real values):

```text
APP_ENV=production
AUTH_SECRET_KEY=<48+ random bytes, base64/urlsafe; generate with a password manager or `openssl rand -base64 48`>
AUTH_COOKIE_SECURE=true
AUTH_ALLOW_DEMO_FALLBACK=false
CORS_ORIGINS=https://<staging-frontend-domain>
DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:<port>/<db>?sslmode=require
TRAIN_DATA_PROVIDER=railradar                # or "mock" if live data is not wanted in staging
RAILRADAR_API_KEY=<staging RailRadar key>     # never reuse local key in logs/chat; never print
RAILRADAR_BASE_URL=https://api.railradar.in
RAILRADAR_MONTHLY_REQUEST_LIMIT=500
RAILRADAR_MINUTE_REQUEST_LIMIT=30
RAILRADAR_EMERGENCY_RESERVE=25
RAILRADAR_FALLBACK_TO_MOCK=false
MONITORING_SCHEDULER_ENABLED=true
MONITORING_CYCLE_INTERVAL_SECONDS=300
RATE_LIMIT_PER_MINUTE=240
AUTH_RATE_LIMIT_PER_MINUTE=20
NEXT_PUBLIC_API_BASE_URL=/api/v1               # frontend build/runtime; safe public value
BACKEND_INTERNAL_URL=http://<private-api-host>:8000   # frontend server-side only
```

Secure setup notes:

- Store values in the hosting provider's encrypted env/secret store; restrict who can view them; rotate `AUTH_SECRET_KEY` and `RAILRADAR_API_KEY` before production, and after any exposure.
- Set `CORS_ORIGINS` to the exact HTTPS origin(s); never `*`. Append extras with commas, no spaces.
- Keep `TRAIN_DATA_PROVIDER=railradar` only when a staging key and quota budget are approved. Set `mock` otherwise. Do not run live acceptance without a written request budget.
- Run migrations in a release job using the same image and env; do not ship migrations inside every web replica's start command for staging.
- Bootstrap the first staging admin interactively with `FOGMODE_ADMIN_PASSWORD` supplied from the secret store, not stored in `.env` or Compose.
- If a separate API hostname is used, the browser should still call the frontend's `/api/*` proxy. Direct cross-origin cookie auth would need CORS credentials and `SameSite=None`; that is a code change and is not recommended for Phase 10B.

---

## 6. Infrastructure gaps

Existing assets: `backend/Dockerfile`, `frontend/Dockerfile`, both `.dockerignore` files, and `infrastructure/local/docker-compose.yml` (Postgres default profile; API/web under `app` profile).

Capabilities:

- **Separate frontend/backend deployment:** supported. Both images are standalone; frontend talks to backend through `BACKEND_INTERNAL_URL` over a private network. The same image works at runtime.
- **Managed PostgreSQL:** supported. `DATABASE_URL` is env-driven; Alembic supports upgrade/check; no local DB files are required. Set TLS in the connection URL.
- **Migrations before traffic:** Compose chains migrations and API start; for staging, run `alembic upgrade head` as a separate release/one-off command, with a backup before migration.
- **HTTPS / secure cookies:** requires platform TLS or a reverse proxy. No TLS is configured in the repo. `AUTH_COOKIE_SECURE=true` requires HTTPS at the public origin.
- **Persistent storage:** only PostgreSQL needs persistence. Containers are stateless; no uploads or local files are used. RailRadar quota, cache, scheduler lease, rate limits, refresh tokens, and app data are all in PostgreSQL.
- **Graceful shutdown:** FastAPI lifespan stops the scheduler and waits up to 5 seconds; lease checks stop the cycle between journeys. Set a container stop grace period of at least 30 seconds.
- **Health checks:** endpoints exist, but neither Dockerfile defines `HEALTHCHECK`, and Compose API/web services define no health check. Add platform checks to `/api/v1/ready` (and `/api/v1/health`).
- **Restart policies:** Compose uses `restart: unless-stopped` for API/web/Postgres. Managed platforms restart automatically, but run at least one API replica with scheduler enabled (the lease prevents duplicate cycles).

Infrastructure changes needed for staging:

1. Add a platform health check for the API using `/api/v1/ready`, and for the web service using `/`.
2. Run the API as a non-root user in the backend image.
3. Separate migration execution from the API start command.
4. Configure trusted proxy headers/forwarded IP handling at the platform or uvicorn; otherwise rate-limit keys use the proxy IP.
5. Configure TLS and HTTPS-only origin/cookies.
6. Set stop grace period and platform restart policy.
7. Configure managed PostgreSQL with automated backups/PITR and a staging backup schedule.
8. Add log aggregation/alerting for structured JSON logs (platform log drain or equivalent).
9. Decide the policy for `/docs` and OpenAPI in production (disable or protect).
10. Optionally make DB pool size/timeouts env-configured before multiple API replicas.

---

## 7. Database and backup readiness

Current database:

- PostgreSQL 16 (Docker container `fogmode-postgres` locally); test database `fogmode_test`.
- Schema revision `e1f2a3b4c5d6`; fresh temp DB `upgrade head` + `alembic check` passed with no drift; seed created 10 stations, 10 trains, 5 journeys.
- All 7 migrations define `downgrade()`. Downgrades are destructive for data tables; never use them as the normal rollback. Prefer restore from backup or forward-fix migrations.

Backup strategy for staging:

- Use managed PostgreSQL automated daily backups plus point-in-time recovery if the provider supports it (Render paid Postgres includes automated backups/PITR; check the chosen plan's retention). Keep at least **7 daily backups and 4 weekly backups**, encrypted, off-host.
- Add a scheduled logical backup (`pg_dump --format=custom --no-owner`) to encrypted object storage if the provider's backups are not sufficient or not exportable. Retain at least 14 days of dumps for staging; production should have longer retention and tested PITR.
- Back up before every migration. Do not back up by copying the local Compose volume for staging.
- Test restores into a **new temporary database**, never over the live one.

Restore procedure (summary; full local procedure is in `docs/DEVELOPMENT.md`):

1. Create a new database from the backup (`pg_restore` for custom format or `psql -v ON_ERROR_STOP=1` for plain SQL).
2. Verify `alembic_version`, row counts, foreign-key/orphan checks, and quota consistency (`requests_used` equals category sum and request-log count).
3. Point a non-production API instance at the restored database with `MONITORING_SCHEDULER_ENABLED=false`; check `/api/v1/ready`, `/api/v1/health`, and diagnostics.
4. Switch traffic only during a change window, then enable the scheduler after verification.

Migration rollback/recovery:

- Every migration has `downgrade()`, but restore-from-backup is the primary rollback method.
- For forward fixes, use expand/contract: add compatible columns/tables, deploy code, backfill, then remove old fields in a later release.
- Keep the previous application image available for rollback. After a rollback, run `alembic current` and verify schema compatibility.
- Data retention: keep user/account data and journey history per product policy; delete rate-limit buckets and expired cache entries routinely (already pruned lazily); keep monthly quota rows for audit; staging data can be reset periodically.

Disaster recovery:

- Single-region staging: restore from latest backup into a new database and redeploy the known-good image. Record RPO (backup interval) and RTO (restore + deploy time) after the first restore drill. Multi-region/HA is not justified for staging.
- Application secrets live in the platform secret store, not in the database backup. Losing secrets requires rotating them, which invalidates sessions.

---

## 8. Monitoring strategy (staging)

Use platform health checks plus structured logs and existing JSON endpoints. No external alert sink is configured yet; at minimum route logs to the platform log viewer and set alerts on the checks below.

| Area | Signal / endpoint | Suggested staging alert |
| --- | --- | --- |
| Backend availability | `GET /api/v1/ready` (503 when DB down), `GET /api/v1/health` (`degraded`), platform restart events | Alert on 2 consecutive readiness failures or any restart loop |
| API errors / latency | Access logs: `status_code`, `duration_ms`, `request_id`; HTTP 5xx rate; p95 latency | Alert on 5xx rate > 1% over 5 min or p95 > 1s over 10 min |
| Scheduler health | `GET /api/v1/admin/monitoring` (admin) or `/api/v1/monitoring/status`: `scheduler.running`, `lease_active`, `last_cycle_completed_at`, `next_cycle_at`, `last_error`, `stopped_quota`, `lease_lost` | Alert if no completed cycle within 2× `MONITORING_CYCLE_INTERVAL_SECONDS`, or `last_error` is set for 2 cycles |
| RailRadar quota | Same endpoints: `quota.monthly_used`, `monthly_remaining`, `monthly_limit`, `minute_remaining`, `failed_requests`, `last_successful_provider_update_at` | Warn at 70% used; alert at 90% or reserve-25 reached; alert on failed request spike or stale provider update |
| Cache behavior | `quota.cache_hit_rate`, hits/misses/shared hits, cache entry counts | Watch hit rate trend; investigate a sharp miss increase (may mean cache TTL/config mismatch). Counters are per process, so compare replicas separately |
| Stale live data | Provider `last_data_at`; `GET /api/v1/trains/{number}/status` `source_updated_at` vs fetch time; journey risk `UNKNOWN`/stale reasons | Alert when tracked trains stay stale beyond `RISK_STALE_DATA_SECONDS` (900s) with active journeys |
| Auth failures | Access logs for 401/403 on `/auth/*`, rate-limit 429s, refresh token reuse code `refresh_token_reused` | Alert on spike in 401 login failures or `refresh_token_reused`; block obvious credential stuffing |
| Notification delivery failures | Monitor cycle logs (`errors`, `stopped_quota`) and notification rows | Alert if monitor cycles report errors, or if expected alert counts drop to zero for active monitored journeys. Email/SMS are logging-only adapters |
| Database | Managed DB CPU, connections, storage, backup success | Alert on connection saturation, storage > 80%, or backup failure |
| Web | HTTP status, 502 `backend_unreachable`, build/deploy failures | Alert on web 5xx or proxy 502 |

Log guidance: logs are JSON to stdout with `request_id`, `cycle_id`, `worker_id`, `status_code`, `duration_ms`, `errors`, `stopped_quota`, `lease_lost`. Configure the platform log retention for at least 7 days (staging) and more for production.

---

## 9. Multi-user testing strategy

Automated coverage already present: `test_auth.py`, `test_release_security.py`, `test_phase9_reliability.py`, `test_background_scheduler.py`, `test_persistent_quota.py`, `test_hardening.py`, and the Playwright `auth.spec.ts` / `monitoring-workflow.spec.ts`.

Staging verification plan (all steps use mocked data or no live provider calls unless a separate budget is approved):

1. **Two independent passengers:** register account A and account B via the public UI/API; confirm both get distinct user IDs, sessions, and dashboards. Verify account B cannot see A's journeys, notifications, or settings.
2. **IDOR:** with B's token/cookies, call A's `GET/PUT/DELETE /journeys/{id}`, `/journeys/{id}/risk`, `/journeys/{id}/alternatives`, monitoring activate/pause/resume/stop, and notification read/mark-all endpoints; expect `404` or scoped empty results. Verify `/settings` returns/updates only B's settings.
3. **Auth / refresh rotation:** log in, wait for/force an access-token expiry, call `/auth/refresh`; confirm new cookies and that the old refresh token is rejected. Reuse an already-rotated refresh token and confirm the whole token family is revoked (`401 refresh_token_reused`).
4. **Logout / revoked sessions:** log out A; confirm the refresh cookie is cleared and the old refresh token cannot be used. Confirm B's session is unaffected.
5. **CSRF:** with A's cookies, send an unsafe request without `X-CSRF-Token`, with a mismatched token, and with an unlisted `Origin`; expect `403`. Then send a valid token + origin; expect success. Verify the same for login-required writes.
6. **Admin-only endpoints:** create a passenger and an admin (via `bootstrap_admin` on staging); passenger gets `403` on `/api/v1/admin/users` and `/api/v1/admin/monitoring`; admin gets `200`. Confirm public registration cannot set a role (`extra="forbid"` → `422`).
7. **Rate limits:** send requests above the auth limit (20/min) and the general limit (240/min) from the same client; expect `429` with `Retry-After`. Verify limits are shared across two API replicas (same PostgreSQL buckets) and that proxy-forwarded client IPs are distinguished, not collapsed into one bucket.
8. **Scheduler coordination across workers:** run two API replicas (or one API plus the CLI worker) with monitoring enabled and a temporary test journey; confirm only one worker acquires the lease, the other logs `skipped_locked`, and scheduler diagnostics show a single active worker and completed cycle. Do not use live RailRadar data; use the mock provider or a separate staging test database.
9. **Quota exhaustion / recovery:** in an isolated staging test database with a low monthly limit and **no live provider key** (or a mock quota manager), reserve requests until the limit/reserve is reached; confirm requests fail safely with no overrun, monitoring stops with `stopped_quota`, and the next month (or reduced counter in test data) restores availability. Never exhaust the real 500/month RailRadar quota during testing.
10. **HTTPS behavior:** verify cookies carry `Secure`, HTTP redirects to HTTPS, and login/refresh/CSRF work through the frontend proxy on the staging domain. Verify `APP_ENV=production` disables simulation routes.
11. **Browser checks:** desktop and mobile (390×844) login, journey creation, monitoring, notifications, and Flight Mode load. Use the existing Playwright suite as a smoke check against staging only with seeded/test data, not production-like live quotas.

---

## 10. Hosting platform comparison

Details below are from vendor pricing pages and recent public comparisons checked on 2026-12-18. Verify prices and plan features in the provider console before purchase.

| Criterion | AWS (ECS Fargate + RDS + ALB, or similar) | Render | Railway |
| --- | --- | --- | --- |
| Cost for small staging (estimate) | ~$70–$100+/month: 2 small Fargate tasks ~$36, ALB ~$16–$22, RDS PostgreSQL `db.t4g.micro` ~$11.5 + 20 GB gp3 ~$2.3, IPv4/egress/logs extra; NAT gateway adds ~$33+ if used | ~$20–$33/month: two web services at $7 each ($14) + PostgreSQL from $6 (256 MB) or $19 (1 GB) + bandwidth; Hobby workspace $0 | ~$10–$30/month: Hobby $5 minimum including $5 credits; usage ~$20/vCPU-month + $10/GB RAM-month across 3 small services and a Postgres volume; free tier limited/credits |
| Managed PostgreSQL | RDS for PostgreSQL, mature; Multi-AZ/backups/PITR available, more configuration | Managed Render PostgreSQL; paid plans include automated backups/PITR; free database expires after 30 days and is not for staging | Managed Postgres template with volume; backups/PITR are opt-in; check plan limits |
| Deployment simplicity | High effort: VPC, subnets, security groups, load balancer, certificates, IAM/ECR, separate DB subnet group, logging | Low: connect Git repo, Dockerfile builds, env/secret UI, private network, managed TLS, health checks, auto deploy | Low–medium: connect repo, Nixpacks/Dockerfile builds, env variables, volumes, managed TLS; usage-based dashboard |
| Reliability | Very high when configured correctly (Multi-AZ, ALB, health checks); cost of misconfiguration is high | Good for staging/production; managed TLS, health checks, restarts, regional services, 99.9% class availability goals on paid plans; free tier spins down | Good; 99.9% availability target on Hobby, 99.99% on Pro; serialized/usage-based; free tier can sleep |
| Scaling | Very granular (ECS/Fargate, auto-scaling, RDS scaling), but more platform work | Simple vertical plans and manual horizontal scaling; good for Fog Mode's low volume | Usage-based vertical scaling and up to multiple replicas; easy for spiky/idle workloads |
| Operational complexity | Highest (IAM, VPC, cost monitoring, patching) | Low; platform handles hosts, TLS, deploys, logs | Low–medium; more billing variability and fewer guardrails |
| Fit for Fog Mode staging | Overkill for Phase 10B | **Best fit**: predictable cost, simple ops, managed Postgres with backups, private service networking | Good alternative if usage stays low and variable; less predictable monthly bill |

**Recommendation: Render** for controlled staging. Use two web services (API and web) plus one managed PostgreSQL instance in one region. The frontend web service reads `BACKEND_INTERNAL_URL` pointing to the API's private address; browser traffic stays on the single public web origin. Start on the Hobby workspace with paid web instances and the paid Postgres plan needed for backups; keep the API at one replica initially (scheduler lease still protects if scaled later).

Note: AWS App Runner is reported as closed to new customers as of late 2026; if AWS is chosen later, use ECS/Fargate or another supported compute option and budget accordingly.

---

## 11. Estimated monthly staging costs

**All numbers are rough estimates in USD, excluding taxes, domain registration, exchange rates, support plans, and unexpected overages. Verify current provider pricing before purchase.** Checked against vendor pricing pages on 2026-12-18 (Render paid web from $7/month and managed Postgres from $6/month; Railway Hobby from $5/month; AWS RDS `db.t4g.micro` ~$0.016/hour plus storage, Fargate ~$0.04048/vCPU-hour and ~$0.004445/GB-hour, ALB from ~$16–$22/month).

| Platform | Assumed staging stack | Estimated monthly cost |
| --- | --- | --- |
| Render | 2 paid web services (API + web) at $7 each + PostgreSQL $6 (small) to $19 (1 GB/backups) + small egress | **$20–$33** |
| Railway | Hobby $5 minimum + usage for API, web, and PostgreSQL (~0.25 vCPU/0.5 GB each, mostly idle) + volume | **$10–$30** (usage-dependent) |
| AWS | ECS Fargate 2 small tasks + ALB + RDS `db.t4g.micro` Single-AZ + 20 GB gp3 + IPv4/egress/logs; NAT gateway avoided if possible | **$70–$100+** (ALB/NAT/logs can push higher) |

Optional costs not included: domain name (~$10–$15/year), external log/metrics service, email/SMS gateway (not implemented; logging only), backup storage beyond provider retention, extra environments.

---

## 12. Deployment blockers

Must close before staging receives public traffic:

1. **Production secrets:** `AUTH_SECRET_KEY` is empty in the local `.env`; production intentionally refuses to start without a 32+ char secret. Set staging secrets in the platform secret store.
2. **HTTPS/TLS:** staging must serve HTTPS; set `AUTH_COOKIE_SECURE=true`, `CORS_ORIGINS` to the exact HTTPS origin, and redirect HTTP to HTTPS at the platform/edge.
3. **Managed PostgreSQL + backups:** provision a staging database with TLS (`sslmode=require` where supported), confirmed automated backups/PITR, and a restore test before real staging data.
4. **Safe migration execution:** run `alembic upgrade head` as a separate release step after a backup; do not rely on concurrent app replicas running startup migrations.
5. **Trusted proxy/client IP setup:** configure forwarded headers at the platform or run uvicorn with trusted proxy settings; otherwise distributed rate limits bucket all traffic under the proxy IP.
6. **Registry/image and env parity:** build and pin both images from the same `f4ff4d1` revision; do not include `portfolio/`, local `.env` files, or local DB URLs. Set `BACKEND_INTERNAL_URL` to the private API address.
7. **Admin bootstrap:** create the staging admin through the CLI with a secret-provided password; no default admin exists.
8. **Live-provider quota policy:** explicitly choose staging provider (`railradar` with an approved staging key and request budget, or `mock`). Do not let staging tests consume the shared 500/month quota without approval; remaining local quota is 491 for 2026-12.

Recommended hardening before or immediately after first staging deploy (not hard launch blockers):

- Backend container non-root user and explicit `HEALTHCHECK`; Compose/platform health checks for API and web.
- Disable or protect `/docs`, `/openapi.json`, and `/` redirect in production.
- Configure DB pool size/recycle/timeout env variables and verify against managed Postgres connection limits.
- Add external log drain/alerting for `stopped_quota`, scheduler errors, readiness failures, and auth failure spikes.
- Add `stop_grace_period` (30s+) for API so the scheduler can stop cleanly.
- Schedule restore drills; record RPO/RTO.
- Remove or ignore the unrelated untracked `portfolio/` folder; never deploy it.

---

## 13. Recommended deployment architecture

```text
                HTTPS (platform-managed TLS, custom domain)
                                │
                     ┌──────────▼──────────┐
                     │  Render Web Service │  Next.js standalone image
                     │  public origin      │  /api/* proxy (same origin)
                     └──────────┬──────────┘
                                │ private network (BACKEND_INTERNAL_URL)
                     ┌──────────▼──────────┐
                     │  Render Web Service │  FastAPI (uvicorn, 1 replica initially)
                     │  API (private)      │  lifespan scheduler + lease
                     └──────────┬──────────┘
                                │ TLS PostgreSQL connection
                     ┌──────────▼──────────┐
                     │  Render PostgreSQL  │  automated backups/PITR
                     │  paid managed plan  │  persistent data, quota, cache, leases
                     └─────────────────────┘
```

- One public origin (frontend) keeps cookies and CSRF simple and avoids CORS credential changes.
- API is reachable only through the frontend proxy and private network; do not expose a second public browser API origin.
- Keep the background scheduler inside the API process for the first staging phase (single replica). The PostgreSQL lease allows safe scaling later; the optional CLI worker uses the same lease if you move scheduling out of the API.
- Bootstrap admin: run `python -m app.db.bootstrap_admin --email <admin-email> --name "<name>"` as a one-off job with `FOGMODE_ADMIN_PASSWORD` from the secret store.
- Release flow: backup DB → run migrations as a one-off job → deploy API → deploy web (or deploy both with migration gate) → verify `/api/v1/ready`, `/api/v1/health`, login, CSRF write, and scheduler diagnostics.
- Rollback: redeploy the previous image and restore the pre-migration backup if a schema rollback is needed.

---

## 14. Exact next steps for Phase 10B

Do not start Phase 10B until the hosting platform is explicitly approved and Phase 10B is authorized.

1. **Platform decision:** user approves Render (recommended) or chooses Railway/AWS. Do not provision resources until then.
2. **Prepare deployment files (no cloud changes first):**
   - Add staging deployment config (e.g. `render.yaml` or equivalent) defining API web service, web service, managed PostgreSQL, health checks, env placeholders, and one-off migration command.
   - Add backend non-root user and `HEALTHCHECK`; make DB migration command separate from the API start command for staging.
   - Decide and implement trusted-proxy/forwarded-header settings for the chosen platform.
   - Decide the `/docs`/OpenAPI production setting.
   - Add `.env.staging.example` with placeholders only; never real secrets.
3. **Provision staging resources:** create the Render project/workspace, managed PostgreSQL, API and web services in one region. Store secrets in the provider's env/secret store. Enable TLS and custom domain (or use the provider subdomain for initial checks). Confirm automated backups and retention.
4. **Deploy and migrate:** deploy revision `f4ff4d1` (or the approved staging commit if the user authorizes committing Phase 10B changes); run `alembic upgrade head` as a one-off job after a backup; verify `alembic current` equals `e1f2a3b4c5d6`; bootstrap the admin; seed only test data if needed, not live production data.
5. **Verify startup gates:** test with an intentionally missing production env in a scratch service or confirm logs show production validation passes; verify `/api/v1/ready` 200 and `/api/v1/health` 200 with `APP_ENV=production`, demo fallback disabled, secure cookies, and HTTPS redirect.
6. **Run staging verification:** execute the multi-user plan in section 9 against staging with mock/test data (or an approved, budgeted RailRadar test only if explicitly authorized). Run the existing Playwright suite as a read-only smoke test against staging data; report results honestly.
7. **Monitoring and backup drill:** configure health checks, log retention, and alerts from section 8; perform one restore into a temporary database and record the result; verify quota/cache diagnostics and scheduler lease behavior across two API replicas if scaling is planned.
8. **Capture evidence and report:** record URLs, test counts, any failures, remaining RailRadar quota, backup/restore results, and open issues. Do not commit/push or change Flight Mode unless the user explicitly asks.

### Phase 10A regression verification (completed)

| Check | Command / method | Result |
| --- | --- | --- |
| Backend pytest | `backend/.venv/bin/python -m pytest -q -p no:logging` with mock provider, empty RailRadar key, scheduler off | **123 passed**, 1 Starlette/httpx deprecation warning |
| Backend Ruff | `backend/.venv/bin/python -m ruff check app tests scripts/phase9_load_test.py` | **All checks passed** |
| Frontend Vitest | `cd frontend && npx vitest run` | **34 passed** across 7 files |
| Frontend ESLint | `cd frontend && npm run lint` | Exit 0 |
| TypeScript | `cd frontend && npx tsc --noEmit` | Exit 0 |
| Production build | `cd frontend && npm run build` | Success (16 app routes + `/_not-found`) |
| Playwright | Production build + temp seeded DB on ports `18041`/`13041` | **11 passed** (9 desktop + 2 mobile) in 8.2s |
| Alembic | Temp DB `fogmode_phase10_e2e`: `upgrade head` + `check` | Passed (`e1f2a3b4c5d6`, no drift) |
| Production settings check | Direct `Settings.validate_runtime()` cases | All invalid production configs rejected; valid config accepted |
| Secret scan | Tracked files, untracked `portfolio/`, `.next/static` | No secrets found; `.env` / `.env.local` ignored |
| Live quota check | Read-only SQL on `railradar_quota_months` | 2026-12 `used=5/500`, remaining 491; **0 live requests consumed in Phase 10A** |

**Honest difference from Phase 9 baseline:** the first full backend run failed 1 of 123 tests: `test_railradar.py::test_explicit_mock_fallback_is_labelled_simulated`. Cause: an earlier test in the full suite (`test_phase9_reliability.py`) leaves a live `TrainStatusSnapshot` for train `FM1001` on `2026-12-17`; the fallback-to-mock test then read that persisted live snapshot and returned `is_live=True`, so it passed when run alone but failed in the full suite. Phase 10A added test-only cleanup of that train/date snapshot in `test_railradar.py` (plus a `select` import) so the test is isolated. No production code was changed. After the fix the full suite passes **123/123** and Ruff passes. This changed `backend/tests/test_railradar.py` only; no commit or push was made.

**Cleanup:** temporary e2e API/web servers on ports `18041`/`13041` were stopped, temporary database `fogmode_phase10_e2e` was dropped (0 `fogmode_phase10*` databases remain), and temporary logs/test artifacts were removed. Existing dev servers/containers on ports 3000/8000 were not modified. Docker Desktop was started locally to run the PostgreSQL test container; existing containers were left untouched.
