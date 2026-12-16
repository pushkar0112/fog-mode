SHELL := /bin/bash
.DEFAULT_GOAL := help

BACKEND := backend
FRONTEND := frontend
VENV := $(BACKEND)/.venv
PY := .venv/bin/python
ENV_FILE := .env

.PHONY: help setup db-up db-down docker-up docker-down migrate seed backend frontend dev test test-backend test-frontend e2e lint reset-db demo-scenarios

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

setup: ## Create .env, Python venv, install backend + frontend dependencies
	@test -f $(ENV_FILE) || cp .env.example $(ENV_FILE)
	@test -f $(FRONTEND)/.env.local || cp .env.example $(FRONTEND)/.env.local
	cd $(BACKEND) && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev]"
	cd $(FRONTEND) && npm install

db-up: ## Start local PostgreSQL
	docker compose -f infrastructure/local/docker-compose.yml up -d
	@echo "Waiting for PostgreSQL..."
	@until docker exec fogmode-postgres pg_isready -U fogmode -d fogmode >/dev/null 2>&1; do sleep 1; done
	@echo "PostgreSQL ready."

db-down: ## Stop local PostgreSQL
	docker compose -f infrastructure/local/docker-compose.yml down

docker-up: ## Build and run PostgreSQL, API and web in containers
	docker compose -f infrastructure/local/docker-compose.yml --profile app up -d --build

docker-down: ## Stop containerized API and web (leaves PostgreSQL running)
	docker compose -f infrastructure/local/docker-compose.yml --profile app rm -sf web api

migrate: ## Apply Alembic migrations
	cd $(BACKEND) && $(PY) -m alembic upgrade head

seed: ## Load simulated demonstration data
	cd $(BACKEND) && $(PY) -m app.db.seed

backend: ## Run FastAPI (http://localhost:8000)
	cd $(BACKEND) && $(PY) -m uvicorn app.main:app --reload --port 8000

frontend: ## Run Next.js (http://localhost:3000)
	cd $(FRONTEND) && npm run dev

dev: ## Reminder: run `make db-up migrate seed` then backend/frontend in two terminals
	@echo "Run: make db-up && make migrate && make seed"
	@echo "Terminal 1: make backend"
	@echo "Terminal 2: make frontend"

test: test-backend test-frontend ## Run all unit/integration tests

test-backend: ## Run pytest (requires local Postgres)
	cd $(BACKEND) && $(PY) -m pytest -q

test-frontend: ## Run Vitest component tests
	cd $(FRONTEND) && npm run test

e2e: ## Run Playwright end-to-end tests (needs backend + frontend + seeded DB)
	cd $(FRONTEND) && npx playwright test

lint: ## Lint backend and frontend
	cd $(BACKEND) && $(PY) -m ruff check app tests
	cd $(FRONTEND) && npm run lint

reset-db: ## Drop + recreate schema, migrate, seed
	cd $(BACKEND) && $(PY) -m alembic downgrade base && $(PY) -m alembic upgrade head
	$(MAKE) seed

demo-scenarios: ## Print demo scenario instructions
	@echo "Open http://localhost:3000/demo for one-click scenario controls."
