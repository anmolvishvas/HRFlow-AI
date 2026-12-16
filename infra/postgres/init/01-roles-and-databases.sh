#!/usr/bin/env bash
# Creates the database roles and databases (DATABASE §8.1, ARCHITECTURE §6.3).
# Runs as the Postgres superuser: automatically on a fresh Docker volume
# (docker-entrypoint-initdb.d), and from CI against the service container.
# Idempotent: safe to run again; it also resets the role passwords.
#
#   hrflow_owner     owns every database object; used only by migrations
#   hrflow_app       api and worker; no BYPASSRLS, rights granted per table by migrations
#   hrflow_platform  Super Admin queries; rights granted per object by migrations
#
# Also creates "<POSTGRES_DB>_test" for the test suite, unless POSTGRES_DB
# already ends in "_test" (as in CI).
set -euo pipefail

: "${POSTGRES_USER:?}" "${POSTGRES_DB:?}"
: "${DB_OWNER_PASSWORD:?set in .env}" "${DB_APP_PASSWORD:?set in .env}" "${DB_PLATFORM_PASSWORD:?set in .env}"

run_psql() {
  psql --no-psqlrc -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" "$@"
}

run_psql --dbname "$POSTGRES_DB" \
  -v owner_pw="$DB_OWNER_PASSWORD" -v app_pw="$DB_APP_PASSWORD" -v platform_pw="$DB_PLATFORM_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE %I', r) FROM unnest(ARRAY['hrflow_owner', 'hrflow_app', 'hrflow_platform']) AS r
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) \gexec

ALTER ROLE hrflow_owner    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE hrflow_app      LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE hrflow_platform LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

SELECT format('ALTER ROLE hrflow_owner PASSWORD %L', :'owner_pw') \gexec
SELECT format('ALTER ROLE hrflow_app PASSWORD %L', :'app_pw') \gexec
SELECT format('ALTER ROLE hrflow_platform PASSWORD %L', :'platform_pw') \gexec
SQL

databases=("$POSTGRES_DB")
if [[ "$POSTGRES_DB" != *_test ]]; then
  databases+=("${POSTGRES_DB}_test")
fi

for db in "${databases[@]}"; do
  run_psql --dbname "$POSTGRES_DB" -v db="$db" <<'SQL'
SELECT format('CREATE DATABASE %I', :'db')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db') \gexec
SELECT format('ALTER DATABASE %I OWNER TO hrflow_owner', :'db') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db') \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO hrflow_app, hrflow_platform', :'db') \gexec
SQL

  # Extensions need the superuser; they are created once per database (DATABASE §1).
  run_psql --dbname "$db" <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS btree_gist;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO hrflow_app, hrflow_platform;
SQL
done
