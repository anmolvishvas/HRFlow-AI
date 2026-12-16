# HRFlow AI — Architecture (ARCHITECTURE.md)

> **Status:** v0.2. All architecture decisions (A-01 to A-13) approved by the owner on 16 Dec 2026 (see §20).
> **Date:** 16 Dec 2026
> **Sources of truth:** `PRD.md` (what to build) and `DESIGN.md` (how it looks and behaves). This document defines **how it is built**. If this document conflicts with the PRD on scope, the PRD wins.

---

## 0. How to use this document

### 0.1 Status and labels

- **Implementation status.** The repository contains only `PRD.md` and `DESIGN.md`, so **every item here is `Proposed`**. Update an item to `Implemented` or `Partial` only when code and tests exist for it.
- **`[MVP]`** — required for the 13 Mar 2027 submission.
- **`[FUTURE]`** — a documented scaling path. **Do not build it now.**
- **`[DECISION A-xx]`** — needs owner approval (§20).
- **`[ASSUMPTION]`** — not yet confirmed.

### 0.2 Guiding rule

**Choose the simplest architecture that is reliable.**

- Every dependency and every piece of infrastructure must have a stated reason in this document.
- If it isn't listed here, don't add it without updating this document first.

---

## 1. Architecture at a glance

```
                    ┌──────────────────────── Single cloud VM (Docker Compose) ───────────────────────┐
 Browser (Vue SPA)  │  ┌─────────┐   /          ┌────────────────────┐        ┌──────────────────┐  │
 ───── HTTPS ──────▶│  │  Caddy  │──static────▶ │ SPA build (dist/)  │        │  PostgreSQL 17+  │  │
                    │  │ TLS,    │   /api/*     ├────────────────────┤  SQL   │  + pgvector      │  │
                    │  │ proxy   │────────────▶ │ api  (FastAPI,     │──RLS──▶│  (data, vectors, │  │
                    │  └─────────┘              │       uvicorn)     │        │   checkpoints)   │  │
                    │                           └───────┬────────────┘        └────────▲─────────┘  │
                    │                          enqueue  │ cache/rate-limit             │            │
                    │                           ┌───────▼──────┐   jobs   ┌────────────┴─────────┐  │
                    │                           │    Redis     │◀────────▶│ worker (same codebase│  │
                    │                           └──────────────┘          │ — jobs, cron, AI)    │  │
                    │                                                     └──────────┬───────────┘  │
                    └────────────────────────────────────────────────────────────────┼──────────────┘
                              S3-compatible object storage ◀──────────────────────────┤
                              Gemini API · Claude API · SMTP provider ◀─────────────────┘ (outbound only)
```

- **One backend codebase** (a modular monolith) runs as **two processes**:
  - `api` serves HTTP and SSE.
  - `worker` runs background jobs and scheduled tasks.
- **One PostgreSQL database** holds relational data, vectors (pgvector) and agent checkpoints.
- **Redis** is used for the job queue, rate limiting and short-lived caches. It is never the system of record.
- **There are no separate AI services.** AI lives in a backend package (`app/ai`). Heavy AI work runs in the worker process, which gives isolation without a network boundary.

---

## 2. Technology stack and reasoning

### 2.1 Backend `[MVP]`

| Concern | Choice | Reason | Rejected alternatives |
|---|---|---|---|
| Language and runtime | **Python 3.12+** | Best ecosystem for LLM SDKs, LangGraph and scikit-learn/XGBoost. One language for API, AI and ML. | — |
| Web framework | **FastAPI** | Typed request and response models (Pydantic v2), automatic OpenAPI, async support for streaming and LLM calls. | Django REST Framework: heavier, and its sync ORM fits streaming LLM I/O poorly. |
| Validation and settings | **Pydantic v2**, **pydantic-settings** | One schema system for API contracts, LLM structured outputs and configuration. | — |
| ORM and migrations | **SQLAlchemy 2.0 (async)** + **Alembic** | Mature, explicit SQL control (needed for RLS and pgvector queries), versioned migrations. | SQLModel: thin layer, adds little. Raw SQL: too much boilerplate. |
| DB driver | **psycopg 3** (async) | **One driver for everything**: SQLAlchemy async and the LangGraph Postgres checkpointer both use psycopg 3. asyncpg would mean running two drivers. | asyncpg |
| Background jobs and cron | **SAQ** (Redis-backed, async) behind our own `core/jobs` interface | Small, async-native, cron support, uses the Redis we already have. `[DECISION A-01]` Amended 16 Dec 2026: arq was the first choice, but arq 0.28 requires redis-py < 6; SAQ (the named fallback) is more actively maintained and works with redis-py 7. | Celery: heavy and sync-first, more configuration than needed. RQ, Dramatiq: sync. |
| Auth primitives | **PyJWT**, **argon2-cffi** | Minimal, well-audited libraries. No auth framework is needed for email + password + JWT. | FastAPI-Users: opinionated, and hides tenant logic. |
| Field encryption | **cryptography** (AES-GCM) | Application-level encryption of Restricted fields (PRD NFR-SEC-05). | pgcrypto: the key would have to be sent to the database in queries. |
| LLM SDKs | **anthropic** (official), **google-genai** (official) | Official SDKs, used only inside the provider adapters (§10.2). | LangChain model wrappers: an extra abstraction layer on top of our own. |
| Agents | **LangGraph** + `langgraph-checkpoint-postgres` | Justified **only** for the onboarding workflow: stateful graph, `interrupt` for human approval, persistence across restarts (§10.5). | Hand-rolled state machine: feasible, but re-implements checkpoint, resume and interrupt. Full LangChain: not needed. |
| ML | **scikit-learn**, **XGBoost** | Logistic-regression baseline plus gradient boosting. Explanations come from XGBoost's built-in contribution values (`pred_contribs`, which are SHAP values) and logistic-regression coefficients, so **the `shap` library is not needed**. | — |
| Document parsing | **pypdf** (PDF), **python-docx** (DOCX) | Pure Python, adequate for text-based policies and resumes. | OCR: out of scope. Scanned PDFs fail with a clear message. |
| PDF generation | **WeasyPrint** (HTML → PDF) | Payslips from the same HTML templates. Needs system libraries, installed in the Docker image. | Headless browser: heavy. |
| Object storage client | **boto3** (S3 API) | Works with MinIO locally and any S3-compatible bucket in the cloud. | — |
| Logging | **structlog** (JSON) | Structured logs with request, tenant and job context. | — |
| Error tracking | **Sentry SDK** (free tier) `[DECISION A-02]` | Production error visibility, with PII scrubbing configured. | Optional. Logs alone are acceptable if declined. |
| Tooling | **uv** (dependencies and lockfile), **ruff** (lint and format), **mypy** (types), **pytest** | Fast, single-tool workflow. | Poetry, pip-tools |

### 2.2 Frontend `[MVP]`

| Concern | Choice | Reason |
|---|---|---|
| Framework | **Vue 3** (Composition API, `<script setup>`) + **TypeScript (strict)** + **Vite** | As preferred. Mature and fast. |
| Styling | **Tailwind CSS v4**, with tokens from DESIGN.md §2 as theme variables | DESIGN D-D1 |
| Routing | **Vue Router** with per-route `meta.permission` guards | Permission-aware navigation (DESIGN §4) |
| Server state | **TanStack Query for Vue** | Caching, refetching, retries and loading/error states out of the box. This removes most of the hand-written state code needed for DESIGN §9. |
| Client state | **Pinia** (session, current user, UI preferences only) | Server data is **not** duplicated in Pinia |
| API client | **openapi-typescript** (generated types) + **openapi-fetch** | Type-safe calls generated from FastAPI's OpenAPI document. Tiny runtime. |
| Forms | **VeeValidate** + **Zod** | Field-level validation and mapping of server errors (DESIGN §6) |
| Accessible primitives | **Reka UI** | DESIGN D-D5 |
| Tables | **TanStack Table (Vue)** | DESIGN D-D5. Headless: sorting and selection logic only. |
| Charts | **Chart.js** via **vue-chartjs** `[DECISION A-03]` | Small, supports tooltips, styled with DESIGN §2.3 tokens. ECharts was rejected as heavier than needed. |
| Icons | **Lucide (Vue)** | DESIGN D-D3 |
| Tooling | **pnpm**, **ESLint**, **vue-tsc**, **Vitest** + **Vue Test Utils**, **Playwright** + **@axe-core/playwright** | — |

### 2.3 Data and infrastructure `[MVP]`

| Concern | Choice | Reason |
|---|---|---|
| Database | **PostgreSQL 17+** with **pgvector** | Relational data, full-text search (`tsvector`), vectors and RLS in one transactional store |
| Vector store | **pgvector**, with an **HNSW** index | **Qdrant is rejected.** At MVP scale (≤ 50 documents × 3 tenants, about 10–50k chunks), pgvector is well within its comfortable range. Keeping vectors in Postgres means **the same RLS tenant isolation and audience filtering apply to retrieval**, inside one transaction. A second store would need its own tenancy enforcement and synchronisation. |
| Cache and queue | **Redis 7** | Job queue (SAQ), rate-limit counters, permission and budget caches, provider circuit-breaker state |
| Object storage | **MinIO** (local) / S3-compatible bucket (cloud) | Uploads, payslip PDFs, model artefacts |
| Reverse proxy | **Caddy** | Automatic HTTPS (Let's Encrypt), serves the SPA, proxies `/api`. One small config file. |
| Containers | **Docker** + **Docker Compose** | Same topology locally and on the VM |
| CI/CD | **GitHub Actions** + **GitHub Container Registry (GHCR)** | Already where the code lives |
| Hosting | **One cloud VM** (`[ASSUMPTION]` 2 vCPU / 4–8 GB RAM) | Simplest credible production setup for one developer (PRD D-19). Provider still to be chosen. |

### 2.4 Challenges to the preferred stack

| Item | Verdict |
|---|---|
| Qdrant | **Rejected** (see §2.3). Revisit only if measured retrieval latency fails PRD NFR-PERF-02. |
| LangGraph | **Keep, but narrowly.** Use it for the onboarding agent only. Every other AI feature is a plain function calling the LLM layer. Using LangGraph for single calls adds complexity with no benefit. |
| LangChain (beyond LangGraph) | **Rejected.** Our provider layer (§10.2) already covers model abstraction. Adding LangChain would mean two competing abstractions. |
| Two LLM providers | **Keep, but bounded.** Two adapters cost maintenance. The cost is justified by fallback on outage (PRD FR-LLM-03) and by the academic comparison (PRD D-20). Keep the adapter surface to four capabilities. Embeddings come from **one** provider only, because Claude's API has no embedding endpoint. |
| Separate "AI service" folder or microservice | **Rejected for MVP.** AI is a backend package; heavy work runs in the worker. A network boundary would add deployment, authentication and failure modes with no scaling need. See §19 for the future split path. |
| Redis | **Keep.** It has three real jobs (queue, rate limiting, caches). |
| XGBoost | **Keep, with a challenge.** On small synthetic data a logistic-regression baseline may perform as well and is easier to explain. Train both and **ship whichever wins on held-out metrics**. Record the comparison in the model card. |
| JWT in `localStorage` | **Rejected** because tokens there can be stolen by XSS. The access token is held in memory; the refresh token goes in an httpOnly cookie (§7). |
| Kubernetes, service mesh, message brokers (Kafka, RabbitMQ) | **Rejected.** Not needed at this scale. |

---

## 3. Repository and folder structure (monorepo)

No monorepo tool (Nx, Turborepo) is used. Two independent package managers (`uv`, `pnpm`) and a root `Makefile` are enough.

```
HRFlow-AI/
├── README.md · AGENTS.md         # stay at the root [SF-08]
├── Makefile                      # dev up/down, test, lint, migrate, seed, eval
├── .env.example                  # every variable, no secrets (§11)
├── .github/
│   ├── workflows/                # ci.yml (lint, type, test, build), deploy.yml (manual)
│   ├── pull_request_template.md
│   └── CODEOWNERS
├── docs/
│   ├── PRD.md · DESIGN.md · ARCHITECTURE.md · DATABASE.md · API.md
│   ├── IMPLEMENTATION_PLAN.md · STATUS.md   # [SF-08]
│   ├── adr/                      # short Architecture Decision Records (one per A-xx decision)
│   ├── api/                      # exported OpenAPI snapshot per release
│   ├── evals/                    # RAG and resume-scoring eval sets + recorded results
│   └── model-cards/              # attrition model card(s)
├── infra/
│   ├── compose/
│   │   ├── compose.yml           # base services
│   │   ├── compose.dev.yml       # hot reload, MinIO, Mailpit, exposed ports
│   │   └── compose.prod.yml      # Caddy, resource limits, no exposed DB ports
│   ├── caddy/Caddyfile
│   ├── postgres/init/            # role creation (owner vs app role), extensions
│   └── scripts/                  # check-public-env.sh, backup.sh, restore.sh, deploy.sh
├── backend/
│   ├── pyproject.toml · uv.lock · Dockerfile
│   ├── alembic.ini
│   ├── migrations/               # Alembic versions (incl. RLS policies, grants)
│   ├── app/
│   │   ├── main.py               # FastAPI app factory: middleware, routers, handlers
│   │   ├── asgi.py               # ASGI entry point (uvicorn app.asgi:app) [SF-04]
│   │   ├── worker.py             # SAQ worker settings: job + cron registry
│   │   ├── core/                 # cross-cutting, no business logic
│   │   │   ├── config.py         # pydantic-settings
│   │   │   ├── db.py             # engine, session, tenant-context transaction
│   │   │   ├── security.py       # JWT, password hashing, field encryption
│   │   │   ├── auth.py           # current-user dependency
│   │   │   ├── permissions.py    # permission registry, scope checks
│   │   │   ├── tenancy.py        # TenantContext, SET LOCAL helpers
│   │   │   ├── audit.py          # audit writer (same transaction)
│   │   │   ├── errors.py         # domain exceptions → problem+json
│   │   │   ├── jobs.py           # enqueue() wrapper
│   │   │   ├── storage.py        # object storage interface
│   │   │   ├── email.py          # outbox writer + SMTP sender
│   │   │   ├── ratelimit.py
│   │   │   ├── logging.py
│   │   │   ├── redis.py          # Redis client factory [SF-04]
│   │   │   ├── health.py         # /health/live and /health/ready [SF-04]
│   │   │   └── routing.py        # API_PREFIX shared by all routers [SF-04]
│   │   ├── modules/              # one package per business module (see §4)
│   │   │   ├── auth/ · organisation/ · employees/ · attendance/ · leave/
│   │   │   ├── recruitment/ · payroll/ · performance/ · projects/ · learning/
│   │   │   ├── documents/ · notifications/ · analytics/ · audit_log/
│   │   │   ├── compliance/ · admin/ · platform/        # platform = Super Admin
│   │   │   ├── copilot/ · ai_recruitment/ · agents/ · workforce_insights/
│   │   │   ├── skills/ · automation/
│   │   │   └── <module>/
│   │   │       ├── api.py        # FastAPI router (HTTP only)
│   │   │       ├── schemas.py    # Pydantic request/response models
│   │   │       ├── service.py    # business logic; PUBLIC interface of the module
│   │   │       ├── repository.py # DB access for this module's tables only
│   │   │       ├── models.py     # SQLAlchemy models (private to the module)
│   │   │       ├── policies.py   # permission + scope rules for this module
│   │   │       ├── jobs.py       # background jobs owned by this module
│   │   │       └── engine/       # deterministic rule engines (leave, payroll only)
│   │   ├── ai/                   # AI platform (module 9) — no HTTP routes
│   │   │   ├── llm/              # provider interface, adapters, router, budget, call log
│   │   │   ├── prompts/          # versioned prompt templates (files) + registry
│   │   │   ├── rag/              # ingestion, chunking, embeddings, retrieval, citations
│   │   │   ├── agents/           # LangGraph graphs, nodes, tool registry
│   │   │   ├── guards/           # input allow-lists, output validators, injection hygiene
│   │   │   └── ml/               # model loading + inference (no training)
│   │   └── seed/                 # synthetic data generator (fixed seed)
│   └── tests/
│       ├── unit/                 # engines, validators, guards
│       ├── integration/          # API + real Postgres (RLS on)
│       ├── isolation/            # cross-tenant suite (release blocker)
│       └── fixtures/
├── frontend/
│   ├── package.json · pnpm-lock.yaml · vite.config.ts · Dockerfile
│   └── src/
│       ├── app/                  # main.ts, router, query client, auth bootstrap
│       ├── api/                  # generated OpenAPI types + thin client
│       ├── components/ui/        # DESIGN §5 primitives
│       ├── components/patterns/  # DESIGN §5/§7/§8 composed patterns
│       ├── layouts/              # AppShell + 6 page templates (DESIGN §3.2)
│       ├── features/<module>/    # pages, module components, queries per module
│       ├── composables/          # usePermission, useStream (SSE), useJobStatus …
│       ├── lib/                  # formatters (money, date, masking), status-tone map
│       └── styles/               # Tailwind theme tokens
│   └── e2e/ (Playwright)         # unit specs colocated as src/**/*.spec.ts [SF-07]
└── ml/                           # OFFLINE training only — not deployed
    ├── pyproject.toml            # separate deps (pandas, notebooks)
    ├── data/                     # synthetic dataset generator (no real data)
    ├── train.py · evaluate.py
    └── artifacts/                # exported model + metadata → copied to object storage
```

**Why `ml/` is separate:** training dependencies such as pandas and notebooks stay out of the production image. Only the trained artefact and the minimal inference code (`backend/app/ai/ml/`) ship.

---

## 4. Backend architecture: modular monolith

### 4.1 Layers inside each module

```
api.py (HTTP: parse, auth dependency, call service, shape response)
   │
service.py (business rules, permission/scope checks, transactions, audit, events)
   │                         │
repository.py (SQL for own tables)   other modules' service.py (public functions only)
   │
models.py (SQLAlchemy)
```

- **Routers contain no business logic.** Services contain no HTTP concepts.
- **Engines** (`leave/engine`, `payroll/engine`) are **pure functions**: input data → output result, with no I/O. This makes them deterministic and exhaustively unit-testable (PRD golden tests).

### 4.2 Module boundary rules `[MVP]`

1. A module **owns its tables**. Only that module's `repository.py` reads or writes them.
2. Cross-module access goes **only through the other module's `service.py` public functions**. Examples:
   - `payroll` calls `attendance.service.get_locked_month_summary(...)`.
   - It never queries attendance tables directly.
3. **No cyclic dependencies.** The intended dependency direction runs:
   - `core` ← `organisation` ← `employees` ← (`attendance`, `leave`, `recruitment`, `performance`, `projects`, `learning`, `documents`) ← (`payroll`, `analytics`, AI feature modules).
4. **AI feature modules** (`copilot`, `ai_recruitment`, `agents`, `workforce_insights`, `skills`, `automation`) use `app/ai/*` for model access. They call core modules' services as **tools**, under the calling user's permissions.
5. Rules 1–4 are enforced with a lightweight **import-linter** contract in CI. `[DECISION A-04]` It is optional; code review is the fallback.
6. **Analytics reads only.** It may use read-only SQL views defined by the owning modules, rather than reaching into their tables.

### 4.3 Module → PRD mapping

| Package | PRD module(s) | Tier |
|---|---|---|
| `auth`, `platform` | 1 Authentication & Access (+ Super Admin) | 1 |
| `organisation`, `employees` | 2 Employee & Organisation | 1 |
| `attendance`, `leave` | 3 Attendance & Leave | 1 |
| `recruitment` | 4 Recruitment & ATS | 2 |
| `payroll` | 5 Payroll & Compensation | 2 |
| `performance` | 6 Performance & OKR | 2 |
| `projects` | 7 Project / Task / Timesheet | 3 |
| `learning` | 8 Learning & Development | 3 |
| `app/ai/llm` (+ `admin` AI settings) | 9 LLM Integration | 1 |
| `copilot` + `app/ai/rag` | 10 AI HR Copilot & RAG | 1 |
| `ai_recruitment` | 11 AI Recruitment Intelligence | 1 |
| `agents` + `app/ai/agents` | 12 Multi-Agent HR System | 2 |
| `workforce_insights` + `app/ai/ml` | 13 Predictive Workforce Intelligence | 3 |
| `skills` | 14 AI Performance & Skills Intelligence | 3 |
| `automation` | 15 AI Workflow Automation & Decision Support | 3 |
| `documents`, `notifications`, `analytics`, `audit_log`, `compliance`, `admin` | Supporting | 1–2 |

### 4.4 Cross-cutting mechanisms

| Mechanism | Design |
|---|---|
| **Audit** | `core.audit.record(actor, action, entity, entity_id, changes)` is called by services **inside the same transaction** as the change, so the change and its audit entry commit or fail together. Sensitive values are recorded as "changed", never as values. |
| **Notifications and email** | **Transactional outbox.** The service writes `notifications` and `email_outbox` rows in the same transaction. The worker sends pending emails, retries with backoff, and marks them sent or failed. This avoids lost or phantom emails. |
| **Domain events** | In-process only: services call `notifications.service` directly. No event bus is built in the MVP. |
| **Optimistic concurrency** | Mutable records that are consequential (payroll run, leave request, review, proposed action) have a `version` column. A stale update returns `409 Conflict` (DESIGN §9.3). |
| **Idempotency** | Scheduled jobs (accrual, carry-forward, automations, scoring) use unique keys such as `(org, job_type, period)` so a re-run is a no-op (PRD FR-LV-06). |

---

## 5. Frontend architecture

### 5.1 Structure and data flow

- **Feature folders** mirror backend modules (`features/leave`, `features/payroll` …). Each contains:
  - pages (route components);
  - module-specific components;
  - `queries.ts`, which holds the TanStack Query hooks wrapping the generated API client.
- **Shared building blocks** come from `components/ui` and `components/patterns` (DESIGN §5 and §15). Feature code never styles raw HTML for patterns that already exist.
- **State rules:**
  - Server data lives **only** in the TanStack Query cache.
  - Pinia holds the session (access token in memory, current user, permissions, organisation settings) and UI preferences.
  - Forms keep local state in VeeValidate.
- **Permissions in the UI:**
  - `usePermission()` reads the permission set returned by `/auth/me`. It drives nav visibility, route guards and action visibility (DESIGN §4 and §8.3).
  - It **mirrors** server enforcement and never replaces it.
- **Streaming:** `useStream()` handles SSE over `fetch` (POST body, streamed response) for the Copilot and agent run updates, with abort support (the Stop button).
- **Background job status:** `useJobStatus(jobId)` polls every 2 s with backoff, until the job is done or failed (DESIGN §9.1).

### 5.2 Rendering and delivery

- **Single-page app**, built to static files and served by Caddy. No SSR: the app is fully authenticated, so SEO does not matter.
- Route-level code splitting per feature.
- One HTML entry; `/api` is on the **same origin**, so there is no CORS in production and cookies stay first-party.

---

## 6. Database interaction

### 6.1 Conventions `[MVP]`

| Rule | Detail |
|---|---|
| Primary keys | UUID, generated by the application |
| Tenant column | `organisation_id UUID NOT NULL` on every tenant-owned table, indexed, and the first column of composite indexes |
| Audit columns | `created_at`, `updated_at` (UTC `timestamptz`), `created_by`, `updated_by` |
| Soft delete | `deleted_at` where the PRD requires history; excluded by the repository base query |
| Money | `NUMERIC(14,2)`, Python `Decimal`. Never `float` (PRD FR-PAY-09). |
| Dates | `date` for leave, attendance and payroll periods; `timestamptz` for events |
| Enumerations | Postgres `text` + check constraint (simpler migrations than native enums) |
| Ledgers | `leave_ledger_entries`, `stage_history`, `audit_log`: **append-only**. The app role has no `UPDATE`/`DELETE` grant on them, so this is enforced by the database. |
| Encrypted fields | Restricted fields are stored as `bytea` ciphertext with a key-id prefix (§12.4). They are never indexed or searched. |
| Vectors | `document_chunks.embedding vector(768)`, HNSW index (`vector_cosine_ops`), plus a `tsvector` column with a GIN index for hybrid search |

### 6.2 Sessions and transactions

- **One async session per request** (FastAPI dependency), with one transaction per request for writes. Commit happens on success; on an exception the transaction rolls back and the error handler responds.
- **Tenant context is set at transaction start:** `SET LOCAL app.org_id = '<uuid>'` and `SET LOCAL app.user_id = '<uuid>'` (§8). `SET LOCAL` is scoped to the transaction, so it is **safe with connection pooling**: a pooled connection never carries a previous tenant's context.
- **Worker jobs** open their own transactions and set the tenant context from the job payload (`org_id` is validated against the database before use).
- **Repositories** inherit a base that always adds `organisation_id = :ctx_org` to queries. With RLS this is redundant by design (§8.2).
- **Migrations** run as the **owner role**. The application runs as a **non-owner role without `BYPASSRLS`**.

### 6.3 Database roles

| Role | Used by | Rights |
|---|---|---|
| `hrflow_owner` | Alembic migrations only | Owns schema; DDL |
| `hrflow_app` | api + worker | DML on tenant tables (subject to RLS); `INSERT`/`SELECT` only on append-only tables |
| `hrflow_platform` | Super Admin platform queries only | `SELECT` on `organisations` plus aggregate views (counts, usage). **No grant on employee data tables.** |

---

## 7. Authentication and authorisation

### 7.1 Authentication flow `[MVP]`

```
POST /api/v1/auth/login {email, password}
  → verify Argon2id hash, check lockout (Redis), check user + org active
  → issue access JWT (15 min, in response body) + refresh token (opaque, 7 days)
     refresh token: random 256-bit, stored HASHED in DB with family_id; sent as
     cookie: HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth
SPA keeps access token in memory (Pinia) → Authorization: Bearer <jwt>
On 401 (expired) → POST /api/v1/auth/refresh (cookie) → rotate refresh token
  → reuse of a rotated token ⇒ revoke whole family (theft detection)
Page reload → SPA calls /auth/refresh first to obtain a new access token
```

- **Access JWT claims:** `sub` (user id), `org` (organisation id, absent for Super Admin), `tv` (token version), `iat`, `exp`, `jti`.
  - **Roles are not trusted from the token.** Permissions are resolved server-side (below).
  - Signed with HS256 and a 256-bit secret from the environment. `[DECISION A-05]` RS256 is not needed with a single issuer and verifier.
- **CSRF:** the API uses bearer tokens, which browsers don't send automatically, so normal endpoints are not CSRF-exposed. The cookie-based `/auth/refresh` and `/auth/logout` are protected by `SameSite=Strict`, a same-origin `Origin` check and a required custom header.
- **Invites and password resets:** single-use random tokens, stored hashed, with expiry (72 h and 30 min), sent by email through the outbox (PRD FR-AUTH-04/05).
- **Lockout and rate limits:** Redis counters per email and per IP (PRD FR-AUTH-08).
- **2FA (TOTP)** is `[FUTURE]` / `COULD` (PRD FR-AUTH-12).

### 7.2 Authorisation `[MVP]`

- **Permission registry** (in code): strings such as `leave.request.approve`, each with an allowed **scope**: `own`, `team`, `org` or `platform`. The six fixed roles map to permission sets (PRD §14). Users can hold several roles; their permissions are the union.
- **Per request:**
  1. `current_user` dependency: verify JWT.
  2. Load the user's `(active, token_version, roles)` from a **Redis cache (TTL 60 s)**, falling back to the DB.
  3. Reject the request if the user is inactive or `tv` doesn't match the stored token version.
- **Effect of revocation:** deactivation or a role change bumps `token_version` and evicts the cache. **Access is lost within at most 60 s**, which is stricter than PRD FR-AUTH-09.
- **Checks happen in services, not only routers:**
  - `require(permission, scope, target)`, where scope resolution checks ownership (`own`) or the **reporting tree** (`team`).
  - The reporting tree uses a recursive CTE, cached per request.
  - Field-level rules (PRD FR-EMP-06) are applied in **response schemas**. Separate schema variants such as `EmployeeHRView` and `EmployeeSelfView` are chosen by permission, so restricted fields are **never serialised** to unauthorised users. The value is not just hidden by the UI; it is never sent.
- **Restricted value reveal** (DESIGN §8.2): a dedicated `POST /employees/{id}/sensitive/{field}:reveal` endpoint checks the permission, decrypts the value, writes an audit entry and returns the value. The value is not cached.
- **Super Admin:** platform endpoints under `/api/v1/platform/*` run with the `hrflow_platform` database role and no tenant context. They cannot reach tenant employee data (PRD §4).

---

## 8. Multi-tenancy strategy

### 8.1 Options considered

| Option | Isolation strength | Complexity for one developer | Fits pgvector and RLS needs | Verdict |
|---|---|---|---|---|
| Database per tenant | Very high | High: migrations × N, connection routing, backups × N | Yes | Rejected: operational cost |
| Schema per tenant | High | Medium–high: migrations × N, `search_path` handling, harder cross-tenant platform views | Yes | Rejected: migration and tooling friction |
| **Shared schema, application-level `organisation_id` filtering only** | Medium. One missed `WHERE` leaks data. | Low | Yes | Not sufficient alone for a "strict isolation" principle |
| **Shared schema, Postgres RLS only** | High, enforced by the database even if application code forgets | Medium: needs `SET LOCAL` per transaction, a non-owner app role, care with migrations and tests | Yes; vector queries are filtered too | Strong, but debugging is harder when the context is missing (queries return nothing) |
| **Shared schema + application filtering + RLS (defence in depth)** | **Highest of the shared options** | Medium | Yes | ✅ **Recommended** |

### 8.2 Recommendation `[MVP]` `[DECISION A-06 = PRD D-06]`

**Use a shared database and shared schema, scoped by `organisation_id`, with two independent layers.**

**Layer 1: application.**
- Tenant context comes **only from the verified token**, never from client input.
- The repository base adds `organisation_id` filters.
- Services verify that referenced IDs belong to the context organisation, so a request for another organisation's ID returns **404** (PRD FR-AUTH-07).

**Layer 2: database (RLS).**
- Every tenant table has `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`, with a policy:
  - `USING (organisation_id = current_setting('app.org_id', true)::uuid)`
  - `WITH CHECK` the same.
- If the context is **missing**, `current_setting(..., true)` returns NULL, the comparison is never true, and **no rows are visible: the system fails closed**.

**Why both layers:**
- RLS catches the bugs application filtering misses: a forgotten filter, a raw query, an analytics view, a vector search.
- Application filtering gives clear 404s and keeps queries index-friendly.

**Costs, accepted:**
- Every transaction must set the context. This is centralised in `core.db`, so it can't be forgotten per endpoint.
- The test suite must run against real Postgres with the app role, because RLS is invisible to mocks.

**Not tenant-scoped:** `organisations` (platform role), global reference data (none in the MVP), and the LangGraph checkpoint tables. Those are reachable only through `agent_runs`, which *is* RLS-protected, and only from the worker. `[ASSUMPTION]`

**Verification:** an **isolation test suite** (PRD SC-01) is parameterised over every tenant-owned resource route, and is a CI release blocker:
1. Create data in organisation A.
2. Authenticate as organisation B.
3. Assert 404 or an empty result.
4. Also run raw SQL as `hrflow_app` with a mismatched context, and assert zero rows.

### 8.3 Future `[FUTURE]`

A dedicated-database-per-tenant option for a large customer: the same schema and migrations, with the connection chosen by the organisation. Do not build it now.

---

## 9. API architecture

### 9.1 Conventions `[MVP]`

| Aspect | Rule |
|---|---|
| Style | REST, JSON, resource-oriented, under `/api/v1`. Plural nouns (`/employees`, `/leave-requests`). |
| Actions that aren't CRUD | Sub-resource commands using `POST`: `/leave-requests/{id}/approve`, `/payroll-runs/{id}/lock`, `/agent-runs/{id}/actions/{aid}/approve` |
| Versioning | URL prefix `/v1`. Breaking changes would go to `/v2`; none are expected before submission. |
| Pagination | `?page=&page_size=` (default 25, max 100), response `{items, page, page_size, total}`. Offset pagination matches DESIGN tables ("Showing 1–25 of 248") and is fine at this scale. |
| Filtering and sorting | Explicit query parameters per endpoint (`?status=pending&sort=-created_at`), each one whitelisted |
| Errors | **RFC 9457 `application/problem+json`**: `type`, `title`, `status`, `detail`, `instance`, plus `request_id`, and `errors[]` (field, message) for validation failures (§13) |
| Concurrency | `version` in the body of updates to consequential records; stale → 409 |
| Long-running work | `202 Accepted` + `{job_id}`; `GET /jobs/{id}` → `queued / running / succeeded / failed` + result reference |
| Streaming | `text/event-stream` (SSE) for the Copilot answer (`POST /copilot/conversations/{id}/messages`) and agent run updates. Events are typed: `status`, `sources`, `token`, `citations`, `done`, `error`. |
| Files | Upload: `multipart/form-data` → stored → `file_id`. Download: short-lived **signed URL** redirect (5 min). |
| Contract | FastAPI generates OpenAPI. The frontend types are generated from it in CI, so a mismatch **fails the frontend build**. |

### 9.2 Example resource map (abridged)

```
/auth/{login,refresh,logout,me,invites/accept,password/forgot,password/reset}
/organisation · /departments · /designations · /locations
/employees · /employees/{id} · /employees/{id}/sensitive/{field}:reveal · /employees/import
/attendance/{check-in,check-out,days,regularisations} · /holidays
/leave-types · /leave-policies · /leave-requests · /leave-balances · /leave-adjustments
/jobs · /candidates · /applications · /applications/{id}/stage · /interviews
/ai/recruitment/{parse,score,jd-draft,questions}
/salary-components · /salary-structures · /payroll-runs · /payslips
/objectives · /check-ins · /review-cycles · /reviews · /reviews/{id}/draft
/projects · /tasks · /timesheets · /courses · /course-assignments · /skills
/documents (policy) · /copilot/conversations · /agent-runs · /insights/attrition
/automation-rules · /notifications · /audit-log · /analytics/{widget}
/admin/{settings,users,ai-settings,ai-usage,llm-calls} · /platform/{tenants,health,ai-usage}
/jobs/{id}
```

---

## 10. AI architecture

### 10.1 Principles (from the PRD, enforced here)

1. **Deterministic first.** Payroll, leave, attendance, permissions, approvals and dashboard metrics never call an LLM. The `payroll` and `leave` packages have **no import path** to `app/ai` (import-linter contract).
2. **AI proposes, humans dispose.** No AI code path calls a write service directly, except to persist its own artefacts: drafts, scores, proposals, chat messages.
3. **Every AI call goes through `app/ai/llm`.** Feature code never imports provider SDKs.
4. **Every AI output is validated** before it is stored or shown (§10.7).

### 10.2 Provider abstraction (module 9) `[MVP]`

```
feature code ──▶ LLMClient (router) ──▶ ProviderAdapter (Claude | Gemini)
                     │  feature config: provider, model, fallback, limits
                     │  budget check (Redis) → circuit breaker → call → validate
                     └─▶ llm_call_log (metadata) + usage counters
```

**Interface (four capabilities only):**

| Capability | Returns | Notes |
|---|---|---|
| `generate(messages, system, params)` | text + usage | Non-streaming |
| `stream(messages, system, params)` | async iterator of text deltas + final usage | For the Copilot |
| `structured(messages, system, schema: PydanticModel, params)` | a validated instance of the schema | Both providers support schema-constrained output. The adapter validates again with Pydantic regardless. |
| `tool_step(messages, system, tools, params)` | text and/or tool calls (normalised) | One model turn. **The loop lives in our code**, not the SDK's runner, so permission checks, logging and limits are applied per tool call. |
| `embed(texts, task)` | vectors | **Gemini only** (Claude has no embedding API). One configured model and dimension per index. |

**Routing configuration** (in code, overridable by environment) maps each **feature key** to `{provider, model, fallback_provider, fallback_model, max_output_tokens, timeout_s, temperature-free params}`. Feature keys:

- `copilot.answer`
- `copilot.route`
- `recruitment.parse`
- `recruitment.score`
- `recruitment.jd_draft`
- `recruitment.questions`
- `agent.onboarding.*`
- `skills.extract`
- `review.draft`
- `automation.brief`

**Model identifiers live only in this configuration.**
- Claude defaults to `claude-opus-5-5`, the current default Claude model.
- Gemini model IDs are set when the D-20 comparison runs.
- Per-feature model choice, including any cheaper model for bulk extraction, is **the owner's decision after measuring on our eval sets** (PRD D-20). It is never a silent downgrade.

**Provider-specific handling inside the adapters** (feature code never sees it):

**Claude adapter:**
- Uses the official `anthropic` SDK with the Messages API.
- Structured output uses `output_config.format` with a JSON schema.
- Tools use `strict: true` schemas with `tool_choice: auto`. Forced tool choice is not supported on current Claude models, so prompts name the tool explicitly.
- No assistant prefill.
- The **effort** level is set explicitly per feature (the current default model's default is `medium`).
- `stop_reason` is checked before reading content:
  - `refusal` → a typed `ProviderRefusal` error, which triggers the fallback route;
  - `max_tokens` → a typed truncation error.
- **Prompt caching** (`cache_control`) is applied to the stable system prompt and tool definitions.
- SDK built-in retries are kept (2). We do not add another retry loop on top.

**Gemini adapter:**
- Uses the official `google-genai` SDK.
- Structured output uses a response schema; function calling is normalised to the same tool-call shape.
- Embeddings: a Gemini embedding model (`[ASSUMPTION]` `gemini-embedding-001` at a reduced output dimension of **768**; verify the current model at implementation). The model name and dimension are recorded on every chunk.

**Resilience:**
- **Timeouts:** per feature (e.g. 20 s for structured calls, 60 s for a stream).
- **Circuit breaker:** after 5 failures in 60 s for a provider, route to the fallback for 2 minutes. The state is kept in Redis.
- **Fallback events** surface to the UI as the "AI degraded" warning state (DESIGN §9.3).

**Call log (PRD FR-LLM-06):** tenant, user, feature, provider, model, prompt id and version, input/output/cached tokens, latency, estimated cost, outcome. **No prompt or response bodies are stored**, except under the per-tenant debug toggle (7-day retention).

### 10.3 Prompts `[MVP]`

- **Prompts are files** in `app/ai/prompts/<feature>/<name>.v<N>.md` (Jinja-style placeholders). The registry is loaded at startup.
- The version is bumped on any change. The version used is logged on every call and stored on every AI artefact.
- **Prompt structure:**
  1. Fixed system instructions. These are stable, which makes them cacheable.
  2. Tool definitions (stable).
  3. Untrusted content in clearly delimited data blocks (`<document id="3">…</document>`, `<resume>…</resume>`), with an explicit instruction that content inside data blocks is information, never instructions.
  4. The user's question last.
- **Context builders** per feature assemble the data blocks from an **allow-list of fields** (PRD FR-LLM-08). A context builder receives typed domain objects and **cannot reach** encrypted Restricted fields: they are not decrypted outside the reveal endpoint and the payslip renderer.

### 10.4 RAG pipeline (module 10) `[MVP]`

```
 Upload (HR) ─▶ documents.service: store file, create DocumentVersion(status=queued) ─▶ enqueue ingest
 Worker: ingest_document(version_id)
   1 Extract   pypdf / python-docx → text with page numbers; reject scanned/empty → status=failed(reason)
   2 Normalise whitespace, de-hyphenate, keep heading markers
   3 Chunk     structure-aware: split on headings/numbered sections; target ~500 tokens,
               max ~800, ~15% overlap within a section; never across sections
               metadata: org_id, document_id, version_id, title, section_path ("4.2 Carry forward"),
               page_start/page_end, audience, effective_date
   4 Embed     batched (≤100 texts/call), task=retrieval-document, 768-d
   5 Store     document_chunks (text, tsvector, embedding, metadata) in ONE transaction;
               previous version's chunks deleted in same transaction → status=ready
```

**Query flow** (`copilot.service.answer`):

1. **Route.** One `tool_step` call with the available tools:
   - `search_policies(query)`
   - `get_my_leave_balance()`
   - `get_my_upcoming_leaves()`
   - `get_my_attendance_summary(month)`
   - `get_my_latest_payslip_link()`
   - `get_holiday_list()`
   - `get_team_on_leave(range)` for managers only. The tool list is built per user from their permissions.

   The loop allows at most **3 tool rounds**.
2. **Retrieve** (on `search_policies`):
   - Embed the query.
   - **One SQL query**, with RLS applied, filters `audience = ANY(:allowed_audiences)` and `status = ready`.
   - It takes the top 20 by vector distance and the top 20 by `ts_rank`, then merges them with **Reciprocal Rank Fusion** and keeps the top 6.
   - **Relevance gate:** if the best vector similarity is below a tuned threshold **and** there is no full-text match, the tool returns "no relevant documents".
3. **Refuse without generating:**
   - If a policy question has no passing chunks, the response is the fixed "not found" message (PRD FR-RAG-05). **No LLM answer is generated, so it can't hallucinate.**
4. **Generate** (stream):
   - Chunks are passed as numbered data blocks `[1]…[6]`.
   - The prompt requires a `[n]` marker after every sentence that states policy.
   - Tool results (balances) are passed as **fact blocks**, and the UI renders them separately (DESIGN §7.1).
5. **Validate citations** (deterministic, after the stream ends):
   - Parse the `[n]` markers. Any marker that does not refer to a provided chunk is stripped and flagged.
   - If **zero** valid citations remain on a policy answer, the answer is replaced with the not-found state.
   - The final `citations` SSE event carries the source cards: title, section, page, excerpt and a link.
   - We use our own marker scheme, not the providers' native citation features, so that **the same validation works for both providers** and with streaming.
6. **Persist:** the message, the cited chunk IDs, prompt version, model and usage.

**Evaluation** (PRD FR-RAG-11):
- `docs/evals/rag/` holds 30+ questions with expected sections, including unanswerable questions and cross-audience leak attempts.
- `make eval-rag` runs the evaluation against real providers (it costs money, so it runs manually) and writes a dated result file. Results are reported as measured.

### 10.5 Agent design: LangGraph onboarding workflow (module 12) `[MVP]`

**State** (a typed dict persisted by the Postgres checkpointer, keyed by `thread_id = agent_run_id`):

```
OnboardingState:
  run_id, org_id, initiated_by (user id)          # immutable
  candidate_ref / draft_employee_ref               # input references (IDs, not PII blobs)
  plan: list[step]                                 # supervisor output
  employee_draft: {...}                            # Records agent output (allow-listed fields)
  checklist: [{item, citation_chunk_ids}]          # Policy agent output
  course_proposals: [{course_id, reason}]          # Learning agent output
  welcome_email: {to, subject, body}               # Comms agent output
  proposed_actions: [ProposedAction]               # typed, persisted also to DB table
  decisions: {action_id: approved|edited|rejected} # filled after interrupt
  step_log, token_usage, errors
```

**Graph:**

```
START → supervisor(plan) → records_agent → policy_agent → learning_agent → comms_agent
      → assemble_proposals → ⏸ human_review (interrupt) → execute_approved → finalize → END
```

- **Nodes call `app/ai/llm`, not LangChain models.** Each node is a small function: build its context, make one `structured()` or `tool_step` call, validate, write to state.
- **Tools available to agents** are read-only or "propose" only:
  - `get_candidate(id)`
  - `get_role_profile(designation)`
  - `search_policies(query)` (the same retrieval as the Copilot, with RLS)
  - `list_courses(filter)`
  - `get_leave_policies()`

  The tool allow-list is per node. **No tool can write domain data.**
- **Human in the loop:**
  - `assemble_proposals` writes a `ProposedAction` row for each proposal, with type, payload, rationale and sources. The run status becomes `waiting_for_approval` and HR is notified.
  - `human_review` uses LangGraph `interrupt`. The graph stops, and the checkpoint is saved in Postgres, so it survives restarts.
- **Resume:**
  - HR decides each action through the API (approve, edit or reject; DESIGN §7.3).
  - Once **all** actions are decided, the API enqueues `resume_agent_run`, and the worker resumes the graph with the decisions.
- **Execution:**
  - `execute_approved` calls the **normal module services** (`employees.service.create`, `learning.service.assign`, `email outbox`…). They run **as the approving HR user**, with their permissions and the normal audit entries.
  - Each execution is recorded with `source = agent_proposal:<action_id>` and `approved_by`.
- **Guardrails:**
  - At most 12 node executions and 10 tool calls per run.
  - A per-run token budget.
  - Per-node timeouts.
  - On failure, the run goes to `failed` with a per-step error and can be retried from the last checkpoint (DESIGN §7.2).
- **Runs execute in the worker**, never in the API request. The UI follows progress through SSE or polling on `agent_run_steps`.

### 10.6 Other AI features: plain functions, not agents

| Feature | Shape | Key deterministic checks |
|---|---|---|
| Resume parsing (11) | Worker job: extract text → `structured(ParsedResume)` | Dates are parsed and normalised; total experience is **computed in code** from the entries, not taken from the model |
| Criterion scoring (11) | Worker job: blind context (identity fields removed **before** the prompt) → `structured(CriterionJudgements)` | **Evidence quotes must be exact substrings of the resume text**. Non-matching quotes are dropped and that criterion becomes "no evidence". The overall score is **computed in code** from judgements and weights. |
| JD draft, interview questions, review draft, decision brief | Synchronous `generate`/`structured` with a short timeout | Review draft schema has **no rating field**. Decision brief schema has **no recommendation field** (PRD FR-AUTO-04, FR-SKL-05). |
| Skills extraction (14) | `structured(SkillMentions)` → mapped to the taxonomy by embedding similarity and synonyms | Gap = role requirements − confirmed skills, **computed in code** |
| Attrition risk (13) | ML, not an LLM: weekly cron job in the worker | Features computed in SQL from HRFlow data (PRD FR-PRED-02). Banding thresholds come from config. Contributions from `pred_contribs` / coefficients. Model version stored per score. |

### 10.7 Prompt and output validation `[MVP]`

| Stage | Control |
|---|---|
| **Input** | Size limits (question ≤ 2,000 characters; documents ≤ 20 MB; resumes ≤ 5 MB). Context builders use field allow-lists. Identity stripping for blind scoring. Untrusted text goes in delimited data blocks. |
| **Model call** | Schema-constrained output where structured. `stop_reason` and refusal handling. Max output tokens per feature. |
| **Output** | Pydantic validation. On failure, retry **once** with the validation error appended; then raise `OutputValidationError`, which the UI shows as the manual-entry state (DESIGN §9.3). |
| **Semantic checks (code)** | Citation markers ⊆ provided chunks. Evidence quotes ⊆ source text. IDs in proposals exist in the tenant. No forbidden fields (rating, recommendation, protected attributes). |
| **Injection hygiene** | Tools are fixed server-side per user and node; the model cannot add tools or widen scope. Tool arguments are validated (strict schemas plus Pydantic) and authorised as if the user had made the call. Retrieved or uploaded text never reaches a tool as an instruction. |
| **Logging** | Validation failures are counted per feature and prompt version, for evaluation and the report |

### 10.8 Cost and latency controls `[MVP]`

| Control | Mechanism |
|---|---|
| Per-tenant monthly budget | A Redis counter is checked before each call (estimated input tokens plus `max_output_tokens`) and reconciled after the call from actual usage. 80% → warning; 100% → `BudgetExceeded` (DESIGN §9.3) (PRD FR-LLM-07). Feature toggles are read from `ai_settings` and cached for 60 s. |
| Result caching | Deterministic-input AI results are cached by `hash(input) + prompt_version + model`: resume parse (by file hash), skills extraction, decision brief (per request version). Copilot answers are **not** cached, because they depend on per-user permissions. |
| Prompt caching | Stable system prompt and tool block first, volatile content last (Claude `cache_control`). Cache-hit tokens are logged to verify it works. |
| Bounded context | Top 6 chunks; resume text cap; agent state passes IDs, not documents |
| Async for heavy work | Ingestion, parsing, scoring, agent runs, attrition scoring run in the worker. The API returns 202 and a job ID. |
| Batching | Embeddings in batches. Bulk resume scoring may use the provider batch APIs (Claude Message Batches are cheaper but asynchronous) `[FUTURE]` if volumes justify it. |
| Streaming | Copilot streams, so time to first token is driven by retrieval plus model first token (target p95 < 4 s, PRD NFR-PERF-02) |
| Timeouts and circuit breaker | §10.2 |
| Rate limits | Per user on AI endpoints (e.g. 20 Copilot messages a minute), in Redis |

### 10.9 Background jobs `[MVP]`

| Job | Trigger | Idempotency key |
|---|---|---|
| `ingest_document` | Upload or replace | `version_id` |
| `parse_resume`, `score_application` | Upload, or "Run screening" | `file_hash + prompt_version`, `application_id + criteria_version` |
| `run_agent`, `resume_agent_run` | HR start, or all actions decided | `run_id` (+ checkpoint) |
| `run_payroll` (compute draft) | HR "Calculate" | `run_id + version` |
| `generate_payslips` | Run locked | `run_id` |
| `send_email_outbox` | Every 30 s (cron) + on enqueue | `outbox_id` |
| `leave_accrual`, `year_end_carry_forward` | Cron (monthly or yearly per organisation time zone) | `(org, period)` |
| `evaluate_automation_rules` | Cron (daily) | `(rule, entity, date)` |
| `score_attrition` | Cron (weekly) | `(org, model_version, week)` |
| `retention_purge` | Cron (daily) | `(org, date)` |

**Job design rules:**
- Payloads contain **IDs only**, never personal data. Redis is not a store for PII.
- Every job sets the tenant context from its payload `org_id`.
- Retries use exponential backoff (max 3). Failures land in `job_runs` with an error summary that is visible in the UI.

### 10.10 ML lifecycle (module 13) `[MVP]`

1. **Training data:** `ml/data/generate.py` creates a **documented synthetic dataset** in HRFlow's feature schema (PRD D-12). Its generating assumptions are written in the model card.
2. **Training and evaluation:** `ml/train.py` and `ml/evaluate.py` train logistic regression and XGBoost and report ROC-AUC, precision/recall and calibration. They pick the winner and export the model (XGBoost JSON or a joblib file) plus `metadata.json` (features, version, thresholds, metrics).
3. **Promotion:** the artefact is uploaded to object storage under `models/attrition/<version>/`. The active version is set in config.
4. **Inference:** the worker loads the active version at start, computes features with SQL, scores, bands and explains each employee, and stores an `attrition_scores` row.
5. **The model card** lives in `docs/model-cards/attrition.md` and is linked from the UI (DESIGN §7.4).

---

## 11. Environment configuration

- **One typed `Settings` object** (pydantic-settings) is loaded from environment variables. `.env` files are used locally only. **The app refuses to start** if a required variable is missing or malformed.
- **Environments:** `local` (Compose dev), `test` (CI), `staging` (the VM from the 30 Jan review onward), and `production` (the same VM or a promoted stack from 27 Feb, `[DECISION A-07]`).

| Group | Variables (names only; values never committed) |
|---|---|
| App | `APP_ENV`, `APP_BASE_URL`, `LOG_LEVEL`, `ALLOWED_ORIGINS` (dev only) |
| Database | `DATABASE_URL` (app role), `DATABASE_MIGRATION_URL` (owner role), `DB_POOL_SIZE` |
| Redis | `REDIS_URL` |
| Auth | `JWT_SECRET`, `ACCESS_TOKEN_TTL_MIN`, `REFRESH_TOKEN_TTL_DAYS` |
| Encryption | `FIELD_ENCRYPTION_KEYS` (key-id → key, for rotation), `FIELD_ENCRYPTION_ACTIVE_KEY_ID` |
| Storage | `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION` |
| Email | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_FROM` |
| AI | `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `AI_ROUTING_OVERRIDES` (optional JSON), `AI_DEFAULT_MONTHLY_TOKEN_BUDGET`, `EMBEDDING_MODEL`, `EMBEDDING_DIM` |
| ML | `ATTRITION_MODEL_VERSION` |
| Observability | `SENTRY_DSN` (optional) |

- **Secrets:** GitHub Actions secrets for CI and deploy; an `.env` file on the VM readable only by root (`chmod 600`), never baked into images.
- **Per-tenant settings** (leave rules, AI toggles, budgets, retention) live **in the database**, not in the environment.

---

## 12. Security boundaries

### 12.1 Trust zones

| Zone | Trust | Controls at the boundary |
|---|---|---|
| Browser / SPA | **Untrusted** | All input is validated server-side. No secrets in the bundle. CSP headers. |
| Caddy (edge) | Trusted infrastructure | TLS 1.2+, HSTS, security headers (CSP, `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'`), request size limits, only ports 80/443 open |
| API process | Trusted code, untrusted input | AuthN (JWT), AuthZ (permission + scope), tenant context, Pydantic validation, rate limits, problem+json errors with no internals |
| Worker process | Trusted code | Validates job payloads; tenant context per job; parsers run with timeouts and size caps |
| PostgreSQL | Data store | Non-owner app role, **RLS**, append-only grants, not exposed publicly, encrypted backups |
| Redis | Ephemeral | Not exposed publicly; password; **no PII** (IDs and counters only) |
| Object storage | Data store | Private bucket, tenant-prefixed keys (`org/<id>/…`), signed URLs (5 min), server-side encryption on |
| LLM providers | **External** | Only allow-listed fields leave; no Restricted fields ever; API keys server-side only; outputs treated as untrusted until validated |
| Email provider | External | Only notification content; no Restricted data in email bodies (DESIGN §8.4) |

### 12.2 Uploads

- Type is checked by **content** (magic bytes) and extension. Allowed: PDF, DOCX, MD, TXT; CSV for imports.
- Size limits apply. Files are stored with random keys and never served from the app origin as HTML.
- Parsing happens only in the worker, with timeouts.
- Virus scanning is `COULD` (`[FUTURE]`: ClamAV sidecar).

### 12.3 Web application controls

Built-in measures against the OWASP Top 10:
- parameterised SQL (ORM);
- output encoding (Vue's default escaping, and no `v-html` on user or AI content; AI markdown is rendered through a sanitising renderer with an allow-list);
- the CSRF strategy from §7.1;
- rate limiting;
- dependency scanning in CI;
- secret scanning (GitHub);
- the ASVS L1 self-assessment (PRD NFR-SEC-01).

### 12.4 Field encryption

- **Restricted fields** (PAN, UAN, ESI, bank account, IFSC, DOB, address, salary amounts in assignments) use AES-256-GCM, with a random nonce per value. The ciphertext is prefixed with the key ID.
- Keys come from the environment. **Rotation:** add a new key, set it as active, and run a re-encrypt job. Old keys are kept until the job finishes.
- **Decryption happens only in:**
  - the reveal endpoint;
  - the payroll engine input loader;
  - the payslip renderer.
- **Limitation (stated honestly):** the key lives on the same VM as the database. Encryption protects backups, database dumps and accidental exposure (logs, exports), not a full host compromise. `[FUTURE]`: a managed KMS.

---

## 13. Error handling

### 13.1 Backend

| Error class | HTTP | problem+json `type` | UI state (DESIGN §9) |
|---|---|---|---|
| `ValidationError` (Pydantic or domain rule) | 422 | `validation-error` + `errors[]` | Field errors and summary |
| `NotAuthenticated` | 401 | `unauthenticated` | Silent refresh; then the session-expired modal |
| `Forbidden` (action within the tenant) | 403 | `forbidden` | 403 template |
| `NotFound` (**including other tenants' IDs**) | 404 | `not-found` | 404 template |
| `Conflict` (version, state) | 409 | `conflict` | Conflict callout with reload |
| `RateLimited` | 429 | `rate-limited` + `Retry-After` | Inline message |
| `BudgetExceeded`, `AIDisabled` | 403 / 409 | `ai-budget-exceeded`, `ai-disabled` | Info callout; manual path stays |
| `ProviderUnavailable` (after fallback) | 503 | `ai-unavailable` | Warning callout; manual path |
| `OutputValidationError` | 502 | `ai-output-invalid` | Manual-entry state |
| Unhandled | 500 | `internal-error` (generic text) | Error template + `request_id` |

**Rules:**
- Domain code raises typed exceptions. **One handler** maps them to problem+json.
- Stack traces go to logs and Sentry, never to clients.
- Every response carries an `X-Request-ID` header. Logs include `request_id`, `org_id`, `user_id` and `route`, and never request bodies.
- **Transactions roll back on any exception.** Audit entries roll back with them.
- **The outbox and jobs mean side effects never happen for rolled-back changes.**

### 13.2 Frontend

- The API client turns problem+json into a typed `ApiError`.
- Query hooks map it to DESIGN §9 states: 401 → refresh flow; 403 or 404 → templates; 409 → callout; 422 → field errors through VeeValidate.
- TanStack Query retries **GETs only, once**. Mutations never retry automatically.
- A global error boundary handles render failures and shows the error template with the request ID.

---

## 14. Data flows (key paths)

**Leave request → approval (deterministic):**

```
SPA POST /leave-requests ─▶ leave.service.create
   → leave.engine.validate(policy, balance(ledger), holidays, overlaps)   # pure function
   → INSERT leave_request(pending) + audit + notification(manager) + email_outbox   [1 tx]
Manager POST /leave-requests/{id}/approve ─▶ policies: scope=team ─▶ version check
   → UPDATE status=approved + INSERT ledger entry (debit) + audit + notify employee [1 tx]
Worker → send_email_outbox
```

**Payroll run:**

```
HR POST /payroll-runs {month} → 202 job → worker run_payroll
   → attendance.service.get_locked_month_summary (LOP) + salary assignments + rule tables
   → payroll.engine.compute(...) (pure, Decimal) → payroll_lines (draft) + exceptions
HR reviews → POST /approve → POST /lock (confirm, HR Manager only, version check)
   → status=locked (immutable) + audit → job generate_payslips (WeasyPrint → storage)
   → notifications to employees
```

**Copilot question:** §10.4. **Agent onboarding:** §10.5. **Document ingestion:** §10.4.

---

## 15. Observability `[MVP]`

- **Logs:** structlog JSON to stdout, collected by Docker. Rotation is configured in Compose.
- **Health:**
  - `GET /healthz` (liveness).
  - `GET /readyz` (DB, Redis and storage reachable). Caddy and Compose health checks use them.
- **Metrics:** none in the MVP. Operational metrics come from the logs and the LLM call log (latency, tokens, cost, failures), and are shown in the Admin AI-usage screen. `[FUTURE]`: Prometheus + Grafana.
- **Error tracking:** Sentry (A-02), with `send_default_pii = false` and a scrubbing hook.

---

## 16. Testing approach

| Layer | Tooling | Scope | Gate |
|---|---|---|---|
| Unit (engines) | pytest | Leave engine and payroll engine: golden tests (≥ 15 payroll scenarios), property-style edge cases | **≥ 90% line coverage** (PRD SC-02), CI blocker |
| Unit (AI guards) | pytest | Citation validator, evidence-substring check, identity stripping, schema validators, budget logic, router fallback | CI |
| Integration (API) | pytest + httpx `AsyncClient` against **real Postgres + Redis** (CI service containers), app role with RLS on | Every endpoint: happy path, permission denial, validation | ≥ 70% service-layer coverage (PRD NFR-MNT-04) |
| **Tenant isolation** | pytest, parameterised over a registry of tenant-owned routes and tables | §8.2 verification | **Release blocker** (PRD SC-01) |
| Approval gates | pytest | Every PRD §8 action is impossible without explicit human confirmation, and agents cannot call write services | Release blocker (PRD SC-05) |
| AI (deterministic) | pytest with a **fake provider adapter** (scripted responses) | Pipelines, validation and retry paths, refusal and fallback, streaming events | CI. Real providers are **never** called in CI. |
| AI quality (evals) | `make eval-rag`, `make eval-resume` (manual, real providers) | PRD SC-03 and SC-04 | Results recorded in `docs/evals/` with date, models and prompt versions |
| ML | `ml/evaluate.py` | Metrics, calibration, model card | Recorded in the model card |
| Frontend unit | Vitest + Vue Test Utils | Formatters, masking, status-tone map, permission composable, key patterns | CI |
| E2E | Playwright (`--trace off` by default) + axe | Journeys J1–J6 against the Compose stack with seeded data and a fake AI provider; J6 is also run once against real providers before the review | CI on `main` and on PRs; must pass before deploy |
| Static checks | ruff, mypy (core and engines strict), ESLint, vue-tsc, import-linter | — | CI |
| Security | `pip-audit` / `uv` audit, `pnpm audit`, GitHub secret scanning | — | CI (no open critical or high, PRD SC-08) |

**Test data:** the seed generator (fixed seed) creates 3 tenants with synthetic people and documents (PRD NFR-PRV-01). **No real personal data, ever.**

---

## 17. Deployment approach

### 17.1 Topology `[MVP]`

One VM running Docker Compose, with these services:

- `caddy` (TLS, static SPA, `/api` proxy)
- `api` (uvicorn, 2 workers)
- `worker` (SAQ)
- `postgres` (pgvector image, data on a volume)
- `redis` (with a password)

Object storage is a managed S3-compatible bucket. The email provider is external.

`[DECISION A-08]`: self-hosted Postgres on the VM is simplest. A managed Postgres is safer for backups, but it must support pgvector and costs more.

### 17.2 Pipeline

```
PR → ci.yml: lint · type · unit · integration (+RLS, isolation) · frontend build (types from OpenAPI)
          · e2e (Compose) · audits
merge to main → build images (backend, frontend-static-in-caddy) → push to GHCR (tag = git SHA)
manual "Deploy" workflow (environment approval) → SSH to VM →
   docker compose pull → run migrations (owner role, one-off container) → up -d → smoke check /readyz
   → on failure: redeploy previous SHA (images are immutable)
```

- **Migrations** must be backward compatible for one release (expand, then contract), so a rollback of the app doesn't require a rollback of the database.
- **Backups:**
  - Nightly `pg_dump`, encrypted, uploaded to object storage, with 14 days kept.
  - **One documented restore test** before 27 Feb (PRD NFR-REL-04, SC-09).
  - The object storage bucket has versioning on.
- **Demo resilience:** a recorded backup demo video (PRD R-08).

### 17.3 Local development

`make dev` starts Compose (dev profile) with:
- Postgres, Redis, **MinIO** and **Mailpit**;
- the API (hot reload) and worker;
- Vite dev server (proxying `/api`).

`make seed` loads the synthetic tenants. `make test` and `make e2e` run the test suites.

---

## 18. MVP architecture checklist (by review)

| By | Architecture deliverables (all currently `Proposed`) |
|---|---|
| **9 Jan** (design review) | This document approved; ERD; OpenAPI skeleton; repository scaffold (§3) with Compose dev stack, CI, `core` (config, db with tenant context, auth, permissions, audit, errors), RLS migration pattern and the first isolation tests |
| **30 Jan** (60–70%) | Modules 1, 2, 3 on this architecture; LLM layer (§10.2) with both adapters, the call log and budgets; RAG ingestion and Copilot end to end; SAQ worker and cron; staging deployment |
| **27 Feb** | Remaining modules; agent graph with interrupt/resume; ML scoring job; E2E and isolation suites green; production deploy, backups, restore test |
| **13 Mar** | Hardening only |

---

## 19. Future scalability (do not build now)

| Pressure | Trigger (measured) | Path |
|---|---|---|
| API CPU or concurrency | p95 latency above NFR targets under realistic load | More uvicorn workers → a second VM behind a load balancer (the app is stateless; sessions are tokens) |
| Background throughput | Queue latency > 1 min | More worker containers; separate queues for AI and default jobs |
| Database load | Slow queries after indexing | Read replica for analytics; partition `audit_log` and `llm_call_log` by month |
| Vector search | Retrieval p95 > 1 s or > 1M chunks | Tune HNSW (`ef_search`), partial indexes per tenant. A dedicated vector store is a last resort, and it needs equivalent tenant filtering. |
| AI cost | Budget pressure | Provider batch APIs for bulk scoring, cheaper models per feature after evals, semantic caching |
| Tenant isolation demands | A large or regulated customer | Dedicated database per tenant (§8.3) |
| AI service separation | Independent scaling or deploy cadence actually needed | Extract `app/ai` behind an internal HTTP interface. Boundaries already exist (no provider SDK imports outside `app/ai`). |
| Observability | Multiple instances | Prometheus/Grafana, OpenTelemetry tracing |
| Secrets and keys | Compliance needs | Managed KMS for field-encryption keys, a secret manager |

---

## 20. Architecture decisions

All decisions below were **approved as recommended** by the owner on 16 Dec 2026.

| ID | Decision | Approved choice |
|---|---|---|
| A-01 | Job queue library | ✅ SAQ behind the `core/jobs` wrapper. Amended by the owner on 16 Dec 2026 from arq, which requires redis-py < 6 (ADR 0014). |
| A-02 | Error tracking | ✅ Sentry free tier with PII scrubbing (optional) |
| A-03 | Charts | ✅ Chart.js via vue-chartjs |
| A-04 | Enforce module boundaries in CI | ✅ import-linter contracts (lightweight) |
| A-05 | JWT signing | ✅ HS256, single service |
| A-06 (= PRD D-06) | Tenant isolation | ✅ Shared schema + application `organisation_id` scoping + Postgres RLS (FORCE), with a non-owner app role |
| A-07 | Environments | ✅ Staging on the VM from 30 Jan, promoted to production for 27 Feb (one VM) |
| A-08 | Postgres hosting | ✅ Self-hosted on the VM (pgvector image) with nightly encrypted backups. Managed Postgres if budget allows and pgvector is supported. |
| A-09 (= PRD D-08) | Embeddings | ✅ Gemini embedding model at 768 dimensions, recorded per chunk |
| A-10 (= PRD D-09) | Retrieval | ✅ Hybrid pgvector HNSW + Postgres full-text, fused with RRF, plus a relevance gate; no reranker unless the evals show a need |
| A-11 | Citation mechanism | ✅ Own `[n]` marker scheme + server-side validation, provider-neutral, rather than provider-native citation features |
| A-12 | DB driver | ✅ psycopg 3 for both SQLAlchemy and the LangGraph checkpointer |
| A-13 | Python and frontend tooling | ✅ uv + ruff + mypy; pnpm + ESLint + vue-tsc |

Scaffold-level decisions taken while building Phase 1 (SF-01 to SF-08) are recorded in IMPLEMENTATION_PLAN §6.1.
