# Fog Mode frontend

Next.js 16 App Router client for the Fog Mode train-connection risk monitor.

## Run

From the repository root, prefer the Makefile so the environment and backend are set up:

```bash
make setup
make db-up migrate seed
make backend   # terminal 1
make frontend  # terminal 2
```

Or from this directory:

```bash
npm install
npm run dev    # http://localhost:3000
```

`frontend/.env.local` must contain:

```dotenv
NEXT_PUBLIC_API_BASE_URL=/api/v1
BACKEND_INTERNAL_URL=http://127.0.0.1:8000
```

Requests to `/api/*` are proxied to the FastAPI service at request time by
`app/api/[...path]/route.ts`, which reads `BACKEND_INTERNAL_URL` from the runtime environment.

## Structure

- `app/` — landing page and application routes (`dashboard`, `planner`, journeys, risk,
  alternatives, notifications, settings, demo).
- `components/layout/app-shell.tsx` — sidebar, mobile drawer and shared refresh action.
- `components/risk/` — verdict badge, risk meter, connection evidence card.
- `services/api.ts` — typed API client; `types/api.ts` mirrors backend schemas.
- `lib/` — formatting, risk labels/ordering, class-name helper and fetch wrapper.
- `e2e/` — Playwright specs.

## Scripts

```bash
npm run dev        # development server
npm test           # Vitest + Testing Library
npm run lint       # ESLint
npx tsc --noEmit   # type check
npm run build      # production build
npx playwright test
```

Playwright needs Chromium (`npx playwright install chromium`) and a seeded backend. Use
`http://localhost:3000` as the base URL. All railway data shown is simulated.

See `../docs/DEVELOPMENT.md` for the demo walkthrough and troubleshooting.
