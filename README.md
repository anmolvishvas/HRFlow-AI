# HRFlow AI

An intelligent, multi-tenant Human Resource Management and Workforce Intelligence platform with generative AI, retrieval-augmented answers and human-approved AI agents. HRFlow AI is the working name and may change.

An independent MCA Semester 4 Major Project (Parul University), built as a serious product rather than a CRUD demo.

> **Current state:** design phase. The product, design, architecture, database and API documents are written and approved. **No application code exists yet.** See [`STATUS.md`](STATUS.md) for the honest, per-requirement status.

## Documents

| Document | Contents |
|---|---|
| [`PRD.md`](PRD.md) | Product requirements: 15 modules, roles, journeys, human-approval points, success criteria |
| [`DESIGN.md`](DESIGN.md) | UI design system, AI interaction patterns, masking, states |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Modular monolith, multi-tenancy, AI architecture, deployment |
| [`DATABASE.md`](DATABASE.md) | Data model, ER diagrams, data dictionary, row-level security, retention |
| [`API.md`](API.md) | Endpoints, auth, streaming, external APIs, failure handling |
| [`AGENTS.md`](AGENTS.md) | Rules for coding agents and contributors |
| [`STATUS.md`](STATUS.md) | Implementation status: implemented / partial / proposed |

## Planned stack

- **Frontend:** Vue 3, TypeScript, Tailwind CSS, Vite
- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, arq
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

Not available yet. Setup instructions (`make dev`, `make seed`, `make test`) and the environment variable list will be added here in the same pull request that introduces them (see `AGENTS.md` §11.3).

## Contributing

Every change goes through its own branch and pull request using [`.github/pull_request_template.md`](.github/pull_request_template.md). Never commit directly to `main`. See [`AGENTS.md`](AGENTS.md).

## Data and confidentiality

All data used in development, tests and demos is synthetic. No real personal data and no employer or company confidential information is used anywhere in this project.
