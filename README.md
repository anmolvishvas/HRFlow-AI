# HRFlow AI

An intelligent, multi-tenant Human Resource Management and Workforce Intelligence platform with generative AI, retrieval-augmented answers and human-approved AI agents. HRFlow AI is the working name and may change.

An independent MCA Semester 4 Major Project (Parul University), built as a serious product rather than a CRUD demo.

> **Current state:** foundation build. The documents are approved and the project skeleton runs (backend, frontend, database, Redis, CI). **No HR features are implemented yet.** See [`STATUS.md`](docs/STATUS.md) for the honest, per-requirement status.

## Documents

| Document | Contents |
|---|---|
| [`PRD.md`](docs/PRD.md) | Product requirements: 15 modules, roles, journeys, human-approval points, success criteria |
| [`DESIGN.md`](docs/DESIGN.md) | UI design system, AI interaction patterns, masking, states |
| [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Modular monolith, multi-tenancy, AI architecture, deployment |
| [`DATABASE.md`](docs/DATABASE.md) | Data model, ER diagrams, data dictionary, row-level security, retention |
| [`API.md`](docs/API.md) | Endpoints, auth, streaming, external APIs, failure handling |
| [`AGENTS.md`](AGENTS.md) | Rules for coding agents and contributors |
| [`STATUS.md`](docs/STATUS.md) | Implementation status: implemented / partial / proposed |
| [`IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) | Phases and weekly schedule |

## Planned stack

- **Frontend:** Vue 3, TypeScript, Tailwind CSS, Vite
- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, SAQ
- **Data:** PostgreSQL 17 + pgvector, Redis, S3-compatible object storage
- **AI:** Claude and Gemini behind a provider-agnostic layer, LangGraph (onboarding agent only), scikit-learn / XGBoost
- **Infrastructure:** Docker Compose, Caddy, GitHub Actions, GHCR

## Core principles

- Payroll, leave and other rule-sensitive logic is deterministic code, never an LLM.
- Copilot answers are grounded in organisation documents, with validated citations.
- Agents propose; humans approve every consequential HR action.
- Strict organisation-level isolation, enforced on the server and in the database.
- Predictions are explainable and advisory only.
- Sensitive actions are audit-logged.

## Getting started

### Prerequisites

- Docker with Docker Compose v2, and `make`
- For running checks on the host: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 22 with pnpm 10 (`corepack enable`)

### Run the stack (one command)

```bash
make dev
```

On first run this creates `.env` from `.env.example` (local placeholder values only) and starts Postgres 17 + pgvector, Redis, the API (hot reload) and the web dev server. Before the API starts, a one-off `migrate` job applies the database migrations as the owner role.

On a fresh database volume, `infra/postgres/init` creates the three database roles (`hrflow_owner` for migrations, `hrflow_app` for the API, `hrflow_platform` for Super Admin queries), the `hrflow` and `hrflow_test` databases, and the extensions.

> **Upgrading from Phase 1:** the database roles are created only on a fresh volume, and `.env.example` gained new variables. Run `make db-reset`, replace `.env` with a new copy of `.env.example`, then `make dev`. This deletes local data (there is none yet).

> **Upgrading to Phase 4:** tenants now get default settings when they are created. A tenant created on an older local database has none (its settings answer 404): run `make db-reset`, then `make dev` and `make seed`. Copy the two `FIELD_ENCRYPTION_*` lines from `.env.example` into your `.env`: the API no longer starts without them.

| URL | What |
|---|---|
| http://localhost:5173 | Web app (Vite dev server; proxies `/api` to the API) |
| http://localhost:8000/api/v1/docs | API documentation (OpenAPI; local and staging only) |
| http://localhost:8000/api/v1/health/ready | Readiness (database and Redis) |
| http://localhost:8025 | Mailpit: every email the app sends locally |

`make up` starts the same stack in the background and waits until it is healthy; `make down` stops it.

### Commands

| Command | Does |
|---|---|
| `make dev` / `make up` / `make down` / `make logs` | Run, start in background, stop, follow logs |
| `make services` | Start only Postgres and Redis (for running tests on the host) |
| `make migrate` | Apply database migrations (also runs automatically before the API starts) |
| `make seed` | Load the synthetic demo data (3 fictional organisations for now); safe to run again |
| `make bootstrap` | Create the first Super Admin from `BOOTSTRAP_SUPERADMIN_*`; does nothing once one exists |
| `make db-reset` | Delete the local database volume; the next `make dev` recreates it |
| `make install` | Install backend (uv) and frontend (pnpm) dependencies on the host |
| `make lint` | Ruff (lint and format check), ESLint, Prettier check |
| `make format` | Apply Ruff and Prettier formatting |
| `make type` | mypy `--strict`, vue-tsc |
| `make test` | pytest (against real Postgres and Redis, in the `hrflow_test` database) and Vitest |
| `make e2e` | Playwright journeys with axe checks against a real stack: a fresh `hrflow_e2e` database, the api on port 8100, the worker and the web app on port 5174 (apart from `make dev`'s ports). Needs Docker, uv, pnpm and Chromium (`cd frontend && pnpm exec playwright install chromium`). Extra arguments go to `playwright test` (`infra/scripts/e2e.sh --headed`) |
| `make check` | Lint, type and test (CI also runs `make e2e`) |

After changing an endpoint or schema, refresh the frontend's API types (CI fails if they are stale):

```bash
cd backend && uv run --env-file ../.env python -m app.openapi ../frontend/openapi.json
```

```bash
cd frontend && pnpm api:generate
```

### Environment variables

All variables are listed in [`.env.example`](.env.example) (names and local placeholders only; never commit `.env`). The backend refuses to start if a required variable is missing or malformed.

| Variable | Required | Purpose |
|---|---|---|
| `APP_ENV` | yes | `local`, `test`, `staging`, `production` |
| `APP_BASE_URL` | yes | Public origin of the web app |
| `LOG_LEVEL` | no | Default `INFO` |
| `API_DOCS_ENABLED` | no | Default true except in production |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | yes (Compose) | Container superuser and database name; used only by `infra/postgres/init` |
| `DB_OWNER_PASSWORD`, `DB_APP_PASSWORD`, `DB_PLATFORM_PASSWORD` | yes (Compose) | Passwords for the three database roles |
| `REDIS_PASSWORD` | yes (Compose) | Local Redis password |
| `DATABASE_URL` | yes | App role connection (Compose overrides the host name inside containers) |
| `DATABASE_MIGRATION_URL` | migrations only | Owner role; given only to the `migrate` job, never to the API |
| `DATABASE_PLATFORM_URL` | yes | Platform role connection, for Super Admin queries |
| `REDIS_URL` | yes | Redis connection |
| `DB_POOL_SIZE` | no | Default 10 |
| `JWT_SECRET` | yes | Access-token signing secret, at least 32 bytes (`openssl rand -base64 48`) |
| `ACCESS_TOKEN_TTL_MIN` | no | Access-token lifetime in minutes, default 15 |
| `REFRESH_TOKEN_TTL_DAYS` | no | Refresh-token lifetime in days, default 7 |
| `INVITE_TOKEN_TTL_HOURS` | no | Invite link lifetime in hours, default 72 (1 to 168) |
| `RESET_TOKEN_TTL_MIN` | no | Password-reset link lifetime in minutes, default 30 (5 to 120) |
| `FIELD_ENCRYPTION_KEYS` | yes | Keys for Restricted fields: `id:base64key` entries separated by commas, each 32 random bytes (`echo "1:$(openssl rand -base64 32)"`). Keep a backup apart from the database: data encrypted with a lost key cannot be read |
| `FIELD_ENCRYPTION_ACTIVE_KEY_ID` | yes | The key ID new values are encrypted with (1 to 255) |
| `SMTP_HOST`, `SMTP_PORT` | yes | SMTP relay (Mailpit locally: `localhost`, `1025`) |
| `SMTP_SECURITY` | no | `starttls` (default), `tls`, or `none` (Mailpit; refused in staging and production) |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | no | SMTP login, if the relay needs one |
| `EMAIL_FROM` | yes | Sender address, for example `"HRFlow AI <no-reply@example.com>"` (quote it in `.env`) |
| `BOOTSTRAP_SUPERADMIN_EMAIL`, `BOOTSTRAP_SUPERADMIN_PASSWORD` | for `make bootstrap` only | The first Super Admin. The password is temporary (changed at first sign-in); remove both after bootstrap |

The frontend reads only `VITE_API_BASE_URL` (default `/api/v1`). `VITE_` variables are public by definition, and CI fails if one looks like a secret.

## Project structure

```
backend/     FastAPI app: app/core (config, logging, errors, db, redis, health), migrations/ (Alembic),
             tests/ (unit, integration, isolation)
frontend/    Vue 3 + TypeScript + Tailwind: src/{app,api,components,layouts,features,composables,lib,styles}
infra/       compose/ (base + dev), postgres/init (roles, databases), scripts/
.github/     CI workflow, pull request template, CODEOWNERS
docs/        PRD, DESIGN, ARCHITECTURE, DATABASE, API, IMPLEMENTATION_PLAN, STATUS;
             adr/ (decision records), api/, evals/, model-cards/
```

Modules (`backend/app/modules/*`, `frontend/src/features/*`) are added phase by phase per [`IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md).

## Contributing

Every change goes through its own branch and pull request using [`.github/pull_request_template.md`](.github/pull_request_template.md). Never commit directly to `main`. See [`AGENTS.md`](AGENTS.md).

### Branch protection for `main` (repository owner, AGENTS AG-04)

In GitHub: **Settings → Branches → Add branch ruleset** (or classic rule) for `main`:

1. **Require a pull request before merging.** Set required approvals to **0**: this is a solo project and GitHub does not let authors approve their own pull requests. Review happens through the PR template checklist.
2. **Require status checks to pass:** `Backend (ruff, mypy, pytest)`, `Frontend (eslint, prettier, vue-tsc, vitest, build)`, `Repository checks (public env, compose, dependency audit)`. Also enable "Require branches to be up to date before merging".
3. **Block force pushes** and **restrict deletions**.
4. Optional: require conversation resolution before merging.

The checks appear in the list only after CI has run once on a pull request.

## Data and confidentiality

All data used in development, tests and demos is synthetic. No real personal data and no employer or company confidential information is used anywhere in this project.
