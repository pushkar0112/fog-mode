# Fog Mode — Release Candidate Security & Readiness Report

Date: 2026-12-17
Release Candidate: Phase 7 (`e1f2a3b4c5d6` head)

**Final Verdict: `READY FOR CONTROLLED STAGING`** (and ready for public production once deployed behind HTTPS/TLS with production environment secrets, `APP_ENV=production`, and operational monitoring/backups configured).

---

## 1. Security Verification Results

| Area | Verification & Evidence | Result |
| --- | --- | --- |
| CSRF protection | `CSRFMiddleware` (`app/core/csrf.py`) enforces `Origin` allowlist + double-submit `X-CSRF-Token` vs `fogmode_csrf_token` (`hmac.compare_digest`) on all cookie-authenticated `POST`/`PUT`/`PATCH`/`DELETE` requests (`test_release_security.py`). Frontend `lib/api.ts` + `/api/[...path]/route.ts` attach & forward `X-CSRF-Token`. | **Verified** |
| Admin provisioning | `RegisterRequest` uses `ConfigDict(extra="forbid")` (`role` manipulation -> `422`); public registration always assigns `PASSENGER`. No default admin password exists. Admins are provisioned only via `python -m app.db.bootstrap_admin` (min 12-char password). | **Verified** |
| RBAC & IDOR | `require_roles(UserRole.ADMIN)` protects `/api/v1/admin/*` (`403` for passengers). `test_auth.py` and `test_api.py` verify passengers cannot read/mutate/delete/monitor other passengers' journeys or see their notifications (`404`). | **Verified** |
| Token lifecycle & concurrency | 15m HS256 JWT access tokens (`PyJWT`), 7d SHA-256 hashed refresh tokens (`refresh_tokens`), rotation with `SELECT ... FOR UPDATE` (`test_concurrent_refresh_requests_allow_only_one_rotation`: 1x `200`, 3x `401`), reuse detection revoking token family, and logout revocation. | **Verified** |
| Cookie attributes | `fogmode_access_token` (`HttpOnly`, `SameSite=Lax`, `path=/`, `Secure` in prod), `fogmode_refresh_token` (`HttpOnly`, `SameSite=Lax`, `path=/api/v1/auth`, `Secure` in prod), `fogmode_csrf_token` (`HttpOnly=False`, `SameSite=Lax`, `path=/`, `Secure` in prod). | **Verified** |
| Production startup gates | `Settings.validate_runtime()` called in FastAPI `lifespan` rejects invalid `APP_ENV`, `AUTH_SECRET_KEY < 32` chars, `AUTH_COOKIE_SECURE=false`, `AUTH_ALLOW_DEMO_FALLBACK=true`, and `CORS_ORIGINS=*` (`test_release_security.py`). | **Verified** |
| Distributed rate limiting | PostgreSQL `rate_limit_buckets` (`20/min` auth, `240/min` API) verified across workers (`test_auth.py`). | **Verified** |
| Dependency CVEs | `pytest` upgraded to `9.2.0` (`pytest>=9.0.3,<10.0`). `pip-audit`: **0 known vulnerabilities**. `npm audit`: **0 vulnerabilities**. | **Clean** |

---

## 2. Secure Admin Bootstrap Procedure

```bash
cd backend
FOGMODE_ADMIN_PASSWORD="<12+ character strong password>" \
  .venv/bin/python -m app.db.bootstrap_admin \
  --email admin@yourdomain.com \
  --name "Operations Admin"
```

Never store admin passwords in `.env`, Compose files, or Git.

---

## 3. Production Configuration Checklist

- [ ] `APP_ENV=production`
- [ ] `AUTH_SECRET_KEY` set to a 32+ byte cryptographically random secret
- [ ] `AUTH_COOKIE_SECURE=true` (behind HTTPS/TLS reverse proxy)
- [ ] `AUTH_ALLOW_DEMO_FALLBACK=false`
- [ ] `CORS_ORIGINS` set to explicit HTTPS origin(s) (never `*`)
- [ ] `DATABASE_URL` pointing to managed PostgreSQL with strong credentials and automated backups
- [ ] `TRAIN_DATA_PROVIDER=railradar` with valid `RAILRADAR_API_KEY` (or `mock` for non-live demos)

---

## 4. Final Regression Counts

| Check | Command | Result |
| --- | --- | --- |
| Backend Pytest | `backend/.venv/bin/python -m pytest -q -p no:logging` | **104 passed**, 0 failed |
| Backend Ruff | `cd backend && .venv/bin/python -m ruff check app tests` | **All checks passed** |
| Backend `pip-audit` | `cd backend && .venv/bin/pip-audit` | **0 vulnerabilities** (`pytest 9.2.0`) |
| Frontend `npm audit` | `cd frontend && npm audit --json` | **0 vulnerabilities** |
| Frontend Vitest | `cd frontend && npm test` | **25 passed** across 6 files |
| Frontend ESLint & TypeScript | `cd frontend && npm run lint && npx tsc --noEmit` | **Exit 0**, no errors |
| Frontend production build | `rm -rf frontend/.next && cd frontend && npm run build` | **Succeeded** (15 routes + `/_not-found`) |
| Alembic migrations | `alembic upgrade head` + `alembic check` on temp DB | **Passed** (`e1f2a3b4c5d6`, no drift) |
| Playwright E2E | `npx playwright test` (ports `18001`/`13001`, temp seeded DB) | **7 passed** (6 desktop + 1 mobile) in 13.2s |

---

## 5. Remaining Known Limitations & Why Verdict Is `READY FOR CONTROLLED STAGING`

- Live HTTPS/TLS termination and reverse-proxy deployment have not yet been exercised in a live staging/cloud environment (only local HTTP/Docker Compose was tested).
- Automated backups, external log aggregation, and cloud secret-manager integration are not configured locally.
- AWS and Bedrock integrations are intentionally excluded from this milestone.
