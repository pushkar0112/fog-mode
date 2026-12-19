#!/usr/bin/env bash
# Start the full Fog Mode demo locally: database, migration, seed, API and web.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi
if [[ ! -f frontend/.env.local ]]; then
  cp .env.example frontend/.env.local
  echo "Created frontend/.env.local from .env.example"
fi

if [[ ! -x backend/.venv/bin/python ]]; then
  echo "Backend virtualenv missing. Run 'make setup' first." >&2
  exit 1
fi
if [[ ! -d frontend/node_modules ]]; then
  echo "Frontend dependencies missing. Run 'make setup' first." >&2
  exit 1
fi

echo "Starting PostgreSQL..."
docker compose -f infrastructure/local/docker-compose.yml up -d
until docker exec fogmode-postgres pg_isready -U fogmode -d fogmode >/dev/null 2>&1; do
  sleep 1
done

echo "Applying migrations and seeding simulated demo data..."
(cd backend && ../backend/.venv/bin/python -m alembic upgrade head)
(cd backend && ../backend/.venv/bin/python -m app.db.seed)

cleanup() {
  trap - EXIT INT TERM
  kill $(jobs -p) 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "API  → http://localhost:8000/docs"
echo "App  → http://localhost:3000"
(cd backend && exec ../backend/.venv/bin/python -m uvicorn app.main:app --reload --port 8000) &
(cd frontend && exec npm run dev) &
wait
