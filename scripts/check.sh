#!/usr/bin/env bash
# Run the full unit/lint/build verification suite.
#
# End-to-end tests need both servers and a seeded database, so they are opt-in:
#   RUN_E2E=1 ./scripts/check.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -x backend/.venv/bin/python ]]; then
  echo "Backend virtualenv missing. Run 'make setup' first." >&2
  exit 1
fi

echo "==> Backend tests"
(cd backend && .venv/bin/python -m pytest -q -p no:logging)

echo "==> Backend lint"
(cd backend && .venv/bin/python -m ruff check app tests)

echo "==> Frontend type check"
(cd frontend && npx tsc --noEmit)

echo "==> Frontend lint"
(cd frontend && npm run lint)

echo "==> Frontend unit tests"
(cd frontend && npm test)

echo "==> Frontend production build"
(cd frontend && npm run build)

if [[ "${RUN_E2E:-0}" == "1" ]]; then
  echo "==> Playwright end-to-end tests"
  (cd frontend && npx playwright test)
else
  echo "Skipping Playwright. Run 'RUN_E2E=1 ./scripts/check.sh' with servers running."
fi

echo "All requested checks passed."
