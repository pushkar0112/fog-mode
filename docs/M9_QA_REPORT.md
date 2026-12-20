# M9 QA report

## Verification

- Backend pytest against an isolated PostgreSQL database — 185 passed.
- Backend Ruff — passed.
- Frontend ESLint and TypeScript — passed.
- Next.js production build — passed.
- New sidebar persistence regression — 1 passed separately.
- Docker Compose configuration used by the Windows launcher — validated. The full launcher was not run against the existing shared stack.
- Frontend Vitest — 40 passed.
- Existing Playwright suite against an isolated seeded database — 20 passed.
- Alembic upgrade from an empty database — passed through f6a7b8c9d0e1.
- Browser tests exercised recovery and boarding, authentication, mobile navigation and companion flows.

The browser reported a Three.js Clock deprecation. The backend test suite reported a Starlette test client deprecation. Neither failed the suites.

Additional checks and limitations are recorded in the visual acceptance report.
