# HRFlow AI developer commands. Run `make help` for the list.
SHELL := /bin/bash
.DEFAULT_GOAL := help

COMPOSE := docker compose --env-file .env -f infra/compose/compose.yml -f infra/compose/compose.dev.yml
BACKEND := cd backend && uv run --env-file ../.env
FRONTEND := cd frontend && pnpm

.PHONY: help env dev up down logs services migrate seed bootstrap db-reset install lint format type test e2e check \
        backend-lint backend-format backend-type backend-test \
        frontend-lint frontend-format frontend-type frontend-test frontend-build

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

env: ## Create .env from .env.example if it does not exist
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example (local placeholders).")

dev: env ## Start the full dev stack (Postgres, Redis, API, worker, web) in the foreground
	$(COMPOSE) up --build

up: env ## Start the full dev stack in the background and wait until healthy
	$(COMPOSE) up --build --detach --wait

down: ## Stop the dev stack (keeps the database volume)
	$(COMPOSE) down

logs: ## Follow logs of the dev stack
	$(COMPOSE) logs --follow

services: env ## Start only Postgres and Redis (for running tests on the host)
	$(COMPOSE) up --detach --wait postgres redis

migrate: env ## Apply database migrations (owner role)
	$(COMPOSE) run --rm --build migrate

seed: env ## Load the synthetic demo data (local and staging only; safe to repeat)
	$(COMPOSE) run --rm --build api python -m app.seed

bootstrap: env ## Create the first Super Admin from BOOTSTRAP_SUPERADMIN_* (once per environment)
	$(COMPOSE) run --rm --build bootstrap

db-reset: ## Delete the local database volume (all local data); `make dev` recreates it
	$(COMPOSE) down
	docker volume rm --force hrflow_postgres-data

install: ## Install backend and frontend dependencies on the host
	cd backend && uv sync
	$(FRONTEND) install --frozen-lockfile

lint: backend-lint frontend-lint ## Lint backend and frontend
format: backend-format frontend-format ## Format backend and frontend
type: backend-type frontend-type ## Type-check backend and frontend
test: backend-test frontend-test ## Run all tests (needs `make services`; uses the <db>_test database)
e2e: env ## Run the Playwright journeys against a fresh e2e database (needs Docker, uv, pnpm)
	infra/scripts/e2e.sh
check: lint type test ## Lint, type and test (CI also runs e2e)

backend-lint:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .
backend-format:
	$(BACKEND) ruff format .
	$(BACKEND) ruff check --fix .
backend-type:
	$(BACKEND) mypy app tests migrations
backend-test:
	$(BACKEND) pytest

frontend-lint:
	$(FRONTEND) lint
	$(FRONTEND) format:check
frontend-format:
	$(FRONTEND) format
frontend-type:
	$(FRONTEND) type-check
frontend-test:
	$(FRONTEND) test
frontend-build:
	$(FRONTEND) build
