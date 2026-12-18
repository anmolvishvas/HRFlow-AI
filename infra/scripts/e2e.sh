#!/usr/bin/env bash
# Runs the Playwright journeys against a real stack (ARCHITECTURE §16): `make e2e`.
#
# Every run starts from an empty "<POSTGRES_DB>_e2e" database, Redis database 1 and
# the bootstrap Super Admin below, so a journey always sees the same first state.
# The api (port 8100) and web (port 5174) are separate from the dev stack's 8000 and
# 5173, so a running `make dev` is not touched. Postgres, Redis and Mailpit come
# from the dev compose file. Extra arguments go to `playwright test`.
set -euo pipefail

cd "$(dirname "$0")/../.."
test -f .env || { echo "No .env: run 'make env' first." >&2; exit 1; }
set -a
# shellcheck disable=SC1091
. ./.env
set +a

compose=(docker compose --env-file .env -f infra/compose/compose.yml -f infra/compose/compose.dev.yml)
"${compose[@]}" up --detach --wait postgres redis mailpit

db="${POSTGRES_DB}_e2e"
"${compose[@]}" exec -T postgres sh -c 'psql --no-psqlrc -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres' <<SQL
DROP DATABASE IF EXISTS "$db" WITH (FORCE);
CREATE DATABASE "$db" OWNER hrflow_owner;
REVOKE ALL ON DATABASE "$db" FROM PUBLIC;
GRANT CONNECT ON DATABASE "$db" TO hrflow_app, hrflow_platform;
\c "$db"
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS btree_gist;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO hrflow_app, hrflow_platform;
SQL
# Rate-limit and lockout counters from an earlier run would change what the journeys see.
"${compose[@]}" exec -T redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli -n 1 FLUSHDB' >/dev/null

export APP_BASE_URL=http://localhost:5174
export DATABASE_URL="postgresql+psycopg://hrflow_app:${DB_APP_PASSWORD}@localhost:5432/${db}"
export DATABASE_MIGRATION_URL="postgresql+psycopg://hrflow_owner:${DB_OWNER_PASSWORD}@localhost:5432/${db}"
export DATABASE_PLATFORM_URL="postgresql+psycopg://hrflow_platform:${DB_PLATFORM_PASSWORD}@localhost:5432/${db}"
export REDIS_URL="redis://:${REDIS_PASSWORD}@localhost:6379/1"
export SMTP_HOST=localhost SMTP_PORT=1025 SMTP_SECURITY=none
# Synthetic, test-only values: this account exists only in the throwaway e2e database.
export E2E_SUPERADMIN_EMAIL=e2e.operator@example.test
export E2E_SUPERADMIN_PASSWORD=e2e-only-temporary-pass

(cd backend && uv run alembic upgrade head)
(cd backend && BOOTSTRAP_SUPERADMIN_EMAIL="$E2E_SUPERADMIN_EMAIL" \
  BOOTSTRAP_SUPERADMIN_PASSWORD="$E2E_SUPERADMIN_PASSWORD" uv run python -m app.seed.bootstrap)

pids=()
trap 'kill "${pids[@]}" 2>/dev/null || true' EXIT
# No access log: invite tokens travel in URL paths (GET /auth/invites/{token}).
(cd backend && exec uv run uvicorn app.asgi:app --port 8100 --no-access-log) &
pids+=($!)
(cd backend && exec uv run saq app.worker.settings) &
pids+=($!)
for _ in $(seq 60); do
  curl --silent --fail --output /dev/null http://localhost:8100/api/v1/health/ready && break
  sleep 1
done

cd frontend
pnpm exec playwright test "$@"
