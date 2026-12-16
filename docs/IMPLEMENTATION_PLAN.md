# HRFlow AI — Implementation Plan (IMPLEMENTATION_PLAN.md)

> **Status:** v0.3, 16 Dec 2026. All decisions in §6 (PL-01 to PL-05, SF-01 to SF-08) approved by the owner.
> **Sources of truth:**
> - `PRD.md`: tiers §5, the 30 Jan definition §5.3, cut order §5.4, journeys §6, delivery plan §20.
> - `ARCHITECTURE.md`: structure §3–§4, AI §10, testing §16, deployment §17, checklist §18.
> - `DATABASE.md`, `API.md`, `DESIGN.md`, `AGENTS.md`.
>
> This plan **refines** PRD §20 into small phases and a weekly schedule. Where it differs from PRD §20, the difference is listed as a decision in §6.
> **Implementation status:** tracked in `STATUS.md`, never in this file.

---

## 0. Planning basis

### 0.1 Capacity

| Item | Value |
|---|---|
| Developer capacity | **25 h/week** (PRD D-02). Holiday weeks (21 Dec–3 Jan) are planned at **20 h** (PL-05, confirmed). |
| Remaining window | 16 Dec 2026 → 13 Mar 2027: about **295 h** (week 3 remainder ≈ 14 h, two holiday weeks at 20 h, nine weeks at 25 h, final week 20 h) |
| Reserved for documents, report, reviews, viva | About **45 h** (PRD §5.1), spread as 1–2 h/week plus most of the last two weeks |
| Available for build and test | About **250 h** |

**Honest assessment:** the phase estimates in §1 add up to about **290 h**:
- about **245 h** for the MUST path (the never-cut items plus everything PRD §5.3 needs for 30 Jan);
- about **30 h** of SHOULD items;
- about **14 h** of Tier 3 slices.

**So the MUST path fits with almost no margin, and the full plan is overcommitted by about 40 h**, concentrated in February.

- **Mitigations:**
  1. Keep Tier 3 slices strictly thin.
  2. Treat SHOULD items as optional until the 27 Feb review.
  3. Apply the cut order (PRD §5.4) **as soon as any phase slips by more than 3 working days**.
- The weekly check in §4.2 makes the slip visible early.

### 0.2 Sequencing rules

1. **Foundations before features.** Tenancy, RLS, auth, permissions, audit and errors come before any module.
2. **Deterministic data before AI.** Every AI feature is scheduled after the tables and deterministic logic it reads. For example, the Copilot leave tool comes after the leave engine, and the onboarding agent after employees, leave, learning and RAG.
3. **One vertical slice at a time.** Each phase ends with UI → API → DB working and tests green, merged through small PRs (AGENTS §11). Each phase is about 3–8 PRs.
4. **Deploy early.** A walking skeleton reaches staging in early January, not at the end of January (decision PL-01).
5. **Every phase updates `STATUS.md`, `README.md` and `.env.example` in the same PRs** where affected (AGENTS §10–§11).

### 0.3 Standard "definition of done" for every phase

This applies on top of each phase's specific completion criteria (AGENTS §16):

- [ ] Every new endpoint has integration tests: happy path, validation, 401, wrong role (403/404), another tenant's ID (404).
- [ ] Every new tenant table is registered in the isolation suite. The CI check that every tenant table has an RLS policy passes.
- [ ] Sensitive actions are audited. Approval gates (PRD §8) are tested where they apply.
- [ ] Lint, types (mypy strict, `vue-tsc`) and tests are green in CI. No test was skipped.
- [ ] The UI implements the DESIGN §9 states (loading, empty, error, forbidden, AI degraded where relevant).
- [ ] `STATUS.md` rows are updated with evidence (PR and test file).

---

## 1. Phase overview

| # | Phase | Modules | Window | Est. h | Review gate |
|---|---|---|---|---|---|
| 0 | Analysis and design documents | — | until 16 Dec | done | 12 Dec (passed) |
| 1 | Repository scaffold, dev stack, CI | infra | 16–23 Dec | 14 | |
| 2 | Database and tenancy foundation | core | 22–29 Dec | 16 | |
| 3 | Authentication, access and the async backbone | 1, notifications (email) | 28 Dec–5 Jan | 24 | |
| 4 | Organisation and employees | 2, documents (files) | 4–10 Jan | 22 | **9 Jan design review** |
| 5 | Walking-skeleton staging deployment | infra | 8–12 Jan | 6 | |
| 6 | Notifications, audit viewer, approvals inbox | supporting | 11–13 Jan | 8 | |
| 7 | Attendance | 3 | 12–15 Jan | 12 | |
| 8 | Leave (engine, ledger, requests, jobs) | 3 | 15–21 Jan | 22 | |
| 9 | LLM integration layer | 9 | 19–23 Jan | 16 | |
| 10 | Policy documents and RAG ingestion | 10 | 22–25 Jan | 10 | |
| 11 | Copilot (retrieval, streaming, citations, tools) | 10 | 25–28 Jan | 14 | |
| 12 | ATS basic pipeline and resume parsing | 4, 11 (parsing) | 27–30 Jan | 12 | **30 Jan development review** |
| 13 | AI screening and recruitment evaluation | 11 | 1–5 Feb | 12 | |
| 14 | Payroll | 5 | 4–11 Feb | 24 | |
| 15 | Learning slice | 8 | 11–12 Feb | 5 | |
| 16 | Onboarding agent | 12 | 12–18 Feb | 18 | |
| 17 | Performance and OKR | 6 | 17–19 Feb | 9 | |
| 18 | Tier 3 slices: skills, attrition, timesheets, automation | 14, 13, 7, 15 | 19–23 Feb | 14 (cut first) | |
| 19 | Dashboards, admin, compliance completion | supporting | runs alongside 7–18, finishing 23 Feb | 8 | |
| 20 | Test, evaluation, security, production deployment | all | 22–27 Feb | 16 | **27 Feb testing/deployment review** |
| 21 | Hardening, report, demo video, viva preparation | — | 1–13 Mar | 30 (≈10 build, 20 docs) | **13 Mar submission** |

Total ≈ 290 h of build and test (including ≈ 30 h of SHOULD items inside the phase estimates) against ≈ 250 h available. This is the overcommitment in §0.1. SHOULD items (PL-04) and Phase 18 (cut order) absorb it.

---

## 2. Phases in detail

### Phase 1 — Repository scaffold, dev stack and CI

- **Goal:** a clean clone runs `make dev`, `make test` and `make lint`, with CI green, before any feature exists.
- **Prerequisites:** approved docs (done).
- **Tasks:**
  1. Monorepo layout (ARCHITECTURE §3): `backend/`, `frontend/`, `infra/`, `docs/`, `ml/` (empty placeholder only when first needed), root `Makefile`, `.env.example`, `.gitignore`.
  2. `infra/compose/compose.yml` and `compose.dev.yml`: Postgres 17 + pgvector image, Redis (password), `api`, Vite dev server. The `worker` and Mailpit arrive in Phase 3 and MinIO in Phase 4 `[SF-01]`.
  3. Backend skeleton (`uv`):
     - `app/main.py` app factory;
     - `core/config.py` (typed settings; refuses to start on missing variables);
     - `core/logging.py` (structlog, request ID);
     - `core/errors.py` (problem+json handler);
     - `/health/live` and `/health/ready`.
  4. Frontend skeleton (`pnpm`): Vue 3 + Vite + TypeScript strict + Tailwind v4 with DESIGN §2 tokens, Vue Router, ESLint and Prettier, Vitest. Pinia and TanStack Query arrive with the Phase 3 frontend shell `[SF-05]`.
  5. `.github/workflows/ci.yml`:
     - backend: ruff, mypy strict, pytest with Postgres and Redis service containers;
     - frontend: ESLint, `vue-tsc`, Vitest, build;
     - dependency audit;
     - a check that no `VITE_` variable contains KEY, SECRET, TOKEN or PASSWORD.
  6. README "Getting started" section with the real commands. `STATUS.md` infrastructure rows updated.
- **Files and modules:** `Makefile`, `infra/compose/*`, `backend/pyproject.toml`, `backend/app/{main.py,core/config.py,core/logging.py,core/errors.py}`, `frontend/*`, `.github/workflows/ci.yml`, `.env.example`, `README.md`, `STATUS.md`.
- **Database and API changes:** none (no tables). `GET /health/live`, `GET /health/ready` (API §13).
- **Tests:**
  - Health endpoint tests.
  - An error handler test (problem+json shape, `X-Request-ID`).
  - Config refuses to start without required variables.
  - One frontend unit test (token formatter or app mount).
- **Completion criteria:** a fresh clone → `make dev` brings up all services; `make test` and `make lint` pass locally and in CI; README instructions verified by following them.

### Phase 2 — Database and tenancy foundation

- **Goal:** the multi-tenancy and audit machinery every module will use, proved by an isolation test before any business table exists.
- **Prerequisites:** Phase 1.
- **Tasks:**
  1. `infra/postgres/init`: roles `hrflow_owner`, `hrflow_app` (no `BYPASSRLS`), `hrflow_platform`; extensions `vector`, `citext`, `btree_gist`.
  2. Alembic setup (runs as the owner role).
     - Helper conventions for tenant tables: `[T]` columns, `UNIQUE (organisation_id, id)`, composite foreign keys, `ENABLE` + `FORCE` RLS, the `tenant_isolation` policy and grants (DATABASE §2, §8, §11.1).
     - `app_current_org()` and `app_current_user()` functions.
  3. `core/db.py` and `core/tenancy.py`: async engine; a tenant-context transaction that runs `SET LOCAL app.org_id` and `app.user_id`; a platform session using the platform role.
  4. Tables:
     - `organisations`, `organisation_settings`, `users`, `user_roles`;
     - `audit_logs` (append-only grants);
     - `background_jobs`, `files` (DATABASE §5.1, §5.15).
  5. `core/audit.py`: write in the same transaction, with "changed" markers for sensitive fields.
  6. **Isolation test harness:**
     - A registry of tenant tables and routes.
     - A CI test that queries `pg_policies` and fails if any table with `organisation_id` lacks the policy.
     - A cross-tenant read/write test at the SQL level using the app role.
  7. A seed generator skeleton (`app/seed`, fixed seed) that creates 3 organisations.
- **Files and modules:** `backend/migrations/*`, `backend/app/core/{db.py,tenancy.py,audit.py}`, `infra/postgres/init/*`, `backend/tests/isolation/*`, `backend/app/seed/*`.
- **Database and API changes:** the tables listed above (Implemented status only once tests pass). No endpoints.
- **Tests:**
  - Missing tenant context → zero rows.
  - Org A context cannot read or write org B rows.
  - Composite FK rejects cross-tenant references.
  - App role cannot UPDATE or DELETE `audit_logs`.
  - The `pg_policies` coverage check.
- **Completion criteria:** isolation tests pass in CI against real Postgres with RLS on; `make migrate` and `make seed` work; DATABASE §8 behaviour is demonstrated by tests.

### Phase 3 — Authentication, access and the async backbone

- **Goal:** journey J1 works: Super Admin creates a tenant → Org Admin accepts the invite → logs in, with RBAC on every request.
- **Prerequisites:** Phase 2.
- **Tasks:**
  1. `core/security.py`: Argon2id hashing, JWT (HS256, 15 min, `tv` claim), refresh tokens (hashed, families, rotation, reuse detection), cookie settings, CSRF header and `Origin` check (ARCHITECTURE §7.1).
  2. Tables `refresh_tokens`, `user_tokens`, `privacy_acknowledgements`. Security-definer auth lookup functions (DATABASE §8.5).
  3. `core/auth.py` (`current_user`; Redis cache of active status, token version and roles for 60 s) and `core/permissions.py` (permission registry from the PRD §14 matrix; `require(permission, scope, target)`; a CI check that every route declares a permission).
  4. `core/ratelimit.py`: login lockout (5 failures in 15 min) and the API §8 limits.
  5. **Async backbone:**
     - `core/jobs.py` (enqueue wrapper over SAQ, A-01 as amended) and `app/worker.py`;
     - `email_outbox` table + `core/email.py` (outbox writer, SMTP sender job with backoff; Mailpit locally);
     - `background_jobs` status endpoint.
  6. Module `auth` endpoints (API §5.1): login, refresh, logout, invites, password forgot/reset/change, `/me`, privacy notice, users and roles.
  7. Module `platform`: `POST /platform/tenants` (creates the organisation, default settings and the first Org Admin invite), list, suspend.
  8. **Frontend:**
     - `src/api` generated from OpenAPI (CI fails on mismatch);
     - auth store (access token in memory), silent refresh;
     - login, accept-invite, forgot/reset pages;
     - the AppShell layout and permission-aware navigation (DESIGN §3–§4);
     - the privacy-notice gate.
- **Files and modules:** `core/{security,auth,permissions,ratelimit,jobs,email}.py`, `modules/auth/*`, `modules/platform/*`, `app/worker.py`, `frontend/src/{app,api,layouts,features/auth}`.
- **Database and API changes:** tables `refresh_tokens`, `user_tokens`, `privacy_acknowledgements`, `email_outbox`. Endpoints from API §5.1, `/platform/tenants`, `GET /jobs/{id}`.
- **Tests:**
  - Token expiry, rotation and reuse revocation.
  - Lockout.
  - A deactivated user is rejected within 60 s.
  - No account enumeration on forgot-password.
  - Platform role cannot read tenant tables.
  - Outbox email sent once and retried on failure.
  - Permission-declaration check.
  - Playwright J1 (login → accept invite) with axe.
- **Completion criteria:** J1 is demonstrable locally; every auth endpoint has the standard tests; `STATUS.md` FR-AUTH-01…11 updated honestly (TOTP stays `Proposed`/COULD).

### Phase 4 — Organisation and employees

- **Goal:** the system of record that every module references; the J2 manual part (without salary, which arrives in Phase 14).
- **Prerequisites:** Phase 3.
- **Tasks:**
  1. **Field encryption** (`core/security.py`): AES-256-GCM with key ID and associated data (DATABASE §9.2), plus a key-rotation function.
  2. **Organisation:** settings endpoints; departments, designations, locations (API §5.2).
  3. **Employees:**
     - Tables: `employees`, `employee_sensitive`, `employee_job_history`.
     - Create with invite; role-shaped response schemas.
     - Lifecycle transitions; reporting-line cycle check.
     - Directory search and filters; audited reveal endpoint.
  4. **Files service** (`core/storage.py`, MinIO): upload validation by content and size; signed download URLs.
  5. `[SHOULD]`: employee documents, change requests (H16), org chart, CSV import. Build **only if on schedule**; otherwise left `Proposed`.
  6. **Frontend:**
     - directory (table pattern), employee profile tabs;
     - masked-field pattern with reveal (DESIGN §8.2);
     - create-employee form (VeeValidate + Zod).
  7. Seed: departments and about 300 synthetic employees across 3 tenants with reporting lines.
- **Files and modules:** `modules/{organisation,employees}/*`, `core/storage.py`, `frontend/src/features/{organisation,employees}`, `components/patterns/MaskedField`.
- **Database and API changes:** DATABASE §5.2–§5.3 tables; API §5.2 endpoints.
- **Tests:**
  - Restricted fields never serialised to unauthorised roles.
  - Reveal is audited and `no-store`.
  - Ciphertext moved to another row fails to decrypt.
  - Manager sees the team only; employee sees own record.
  - Cycle prevention.
  - Isolation registry extended.
- **Completion criteria (9 Jan design review demo):**
  - J1 plus J2 (without salary) work locally.
  - ERD, API outline and the docs are presented.
  - `STATUS.md` shows modules 1–2 as `Implemented` or `Partial`, with exact gaps.

### Phase 5 — Walking-skeleton staging deployment `[PL-01]`

- **Goal:** prove the deployment path a month early, so 30 Jan is not the first deploy.
- **Prerequisites:** Phase 3 (an app worth deploying). It can overlap Phase 4.
- **Tasks:**
  1. VM setup; `compose.prod.yml`; Caddy (TLS, security headers, SPA, `/api` proxy, SSE unbuffered).
  2. GHCR image builds on merge to `main`.
  3. A manual `deploy.yml`: pull → migrate (owner role, one-off container) → up → smoke `/health/ready`.
  4. Secrets as a `chmod 600` `.env` on the VM.
  5. A managed S3 bucket (or MinIO on the VM `[ASSUMPTION]` if no bucket is available yet).
- **Files and modules:** `infra/compose/compose.prod.yml`, `infra/caddy/Caddyfile`, `.github/workflows/deploy.yml`, `infra/scripts/deploy.sh`.
- **Database and API changes:** none.
- **Tests:** smoke check in the deploy workflow; manual login on the staging URL.
- **Completion criteria:**
  - A staging HTTPS URL serves the current `main`.
  - Rollback to the previous SHA was tried once.
  - `README.md` has a deployment section.

### Phase 6 — Notifications, audit viewer and approvals inbox

- **Goal:** the supporting plumbing that the leave and attendance approvals need (Tier 1 per PRD §5.2).
- **Prerequisites:** Phase 4.
- **Tasks:**
  1. `notifications` table and service (written in the same transaction); bell with unread count (60 s poll).
  2. Audit viewer with filters and CSV export (FR-AUD-02).
  3. The `v_pending_approvals` view with `GET /approvals` and `/approvals/count`. Each later phase adds its item type to the view.
- **Files and modules:** `modules/{notifications,audit_log}/*`, the approvals view migration, `frontend/src/features/{notifications,audit,approvals}`.
- **Database and API changes:** `notifications`; the view; API §5.1/§11.3/§14 endpoints.
- **Tests:**
  - A user only sees their own notifications (RLS user policy).
  - The audit log cannot be modified through the API.
  - Audit export is itself audited.
- **Completion criteria:** notifications and the audit viewer work end to end; `STATUS.md` updated.

### Phase 7 — Attendance

- **Goal:** journey J4: punches → daily status → regularisation → monthly summary.
- **Prerequisites:** Phases 4 and 6.
- **Tasks:**
  1. Tables: `holidays`, `attendance_sessions`, `attendance_days`, `regularisations`, `attendance_month_summaries`.
  2. **Deterministic computation of the daily status:** thresholds from organisation settings; holidays and weekly offs. Leave status is filled in once Phase 8 lands. The calculation is a pure function in `attendance` with no I/O.
  3. Check-in and check-out endpoints; regularisation flow (H4) with approval inbox items.
  4. Monthly summary job (idempotent); the locked-summary trigger (DATABASE §6.2).
  5. **UI:** check-in card, my attendance calendar, team attendance for managers, regularisation form.
  6. Seed: 12 months of synthetic attendance.
- **Database and API changes:** DATABASE §5.4 and holidays; API §5.3 (attendance).
- **Tests:**
  - Status-computation unit tests (boundaries at the half-day and full-day thresholds; holidays; time zones).
  - One open session at a time.
  - A locked month rejects changes.
  - Manager approves team members only.
- **Completion criteria:** J4 works locally and on staging; unit tests cover every status branch.

### Phase 8 — Leave (engine, ledger, requests, jobs)

- **Goal:** journey J3 with a deterministic, fully tested leave engine (the never-cut item).
- **Prerequisites:** Phase 7 (working days and holidays).
- **Tasks:**
  1. Tables: `leave_types`, `leave_policies`, `leave_policy_items`, `leave_requests` (exclusion constraint), `leave_ledger_entries` (append-only); the `v_leave_balances` view.
  2. **`leave/engine`** (pure functions):
     - day count (half days, holidays, weekly offs);
     - validation (balance, notice, maximum consecutive days, overlap);
     - accrual (yearly upfront or monthly, joiner proration);
     - carry-forward and lapse.
  3. Endpoints (API §5.3 leave): preview, apply, approve/reject (H3), cancel with reversal, adjustments (H5), balances, ledger, team calendar.
  4. Jobs `leave_accrual` and `year_end_carry_forward` (idempotency keys).
  5. Attendance integration: approved leave → `on_leave` day status.
  6. **UI:** balance cards, the apply form with live preview, my requests, the manager approval view inside the approvals inbox.
- **Database and API changes:** DATABASE §5.5; API §5.3 leave.
- **Tests:**
  - **Engine golden tests and ≥ 90% coverage** (PRD SC-02).
  - Overlap rejected by the database even under concurrent requests.
  - A manager cannot approve their own request.
  - Approval writes exactly one debit.
  - A re-run accrual job is a no-op.
  - Playwright J3.
- **Completion criteria:** J3 works on staging; engine coverage ≥ 90% measured in CI and recorded in `STATUS.md` with the date.

### Phase 9 — LLM integration layer

- **Goal:** one tested gateway for all AI features (module 9), ready before any AI feature.
- **Prerequisites:** Phase 3 (users, organisations, settings). It is independent of Phases 7–8, so it can start in parallel if ahead.
- **Tasks:**
  1. `app/ai/llm`:
     - the provider interface (`generate`, `stream`, `structured`, `tool_step`, `embed`);
     - **Claude adapter** (official SDK; structured output; strict tools; refusal and `max_tokens` handling; prompt caching; effort per feature);
     - **Gemini adapter** (generation and embeddings);
     - **fake adapter** for tests (start-up check: impossible to enable in staging or production).
  2. Router: per-feature routing configuration (model IDs only here); timeouts; circuit breaker in Redis; fallback; the `X-AI-Degraded` signal.
  3. Budget pre-check and reconciliation in Redis; the `llm_call_logs` table (metadata only; debug bodies encrypted with 7-day purge).
  4. Prompt registry (versioned files); output validation with one repair attempt (ARCHITECTURE §10.7).
  5. Admin endpoints: AI settings, usage, call log (API §6.1). The UI uses the AI settings page.
  6. **A small provider comparison harness** (feeds PRD D-20). It runs manually and records real results.
- **Database and API changes:** `llm_call_logs`, `ai_outputs`; API §6.1 endpoints.
- **Tests (fake provider only):**
  - success, timeout, transient error, refusal → fallback;
  - circuit open; invalid output → repair → error;
  - budget exceeded; feature disabled;
  - call log written without bodies;
  - streaming yields deltas and final usage.
- **Completion criteria:**
  - All failure paths in API §9.5 are covered by tests.
  - One real call per provider succeeds on staging (manual, recorded).
  - Module 9 is `Implemented` in `STATUS.md`.

### Phase 10 — Policy documents and RAG ingestion

- **Goal:** HR uploads a policy and sees it reach `ready` (J6, first half).
- **Prerequisites:** Phases 4 (files), 9 (embeddings).
- **Tasks:**
  1. Tables `policy_documents`, `document_versions`, `document_chunks` (HNSW and GIN indexes).
  2. The `ingest_document` job: extract (pypdf, python-docx) → normalise → structure-aware chunking with section path and pages → batched embeddings → store in one transaction; replace previous chunks.
  3. Endpoints: upload, versions, ingestion status, retry, audience change, delete, download (API §6.2).
  4. **UI:** document list with status, upload, failure reasons.
  5. Synthetic policy documents written for the project (leave, attendance, conduct) and added to the seed.
- **Tests:**
  - Chunker unit tests (section boundaries, page ranges, overlap).
  - Failed extraction → `failed` with a reason.
  - A new version stays inactive until `ready`.
  - Isolation of chunks.
- **Completion criteria:** a seeded PDF ingests on staging; chunk citation metadata is correct for sample sections.

### Phase 11 — Copilot (retrieval, streaming, citations, tools)

- **Goal:** journey J6 end to end. This is the flagship AI feature.
- **Prerequisites:** Phases 8 (leave balance tool), 10.
- **Tasks:**
  1. **Hybrid retrieval in one RLS-scoped SQL query:**
     - audience filter;
     - vector top 20 + full-text top 20 → RRF → top 6;
     - relevance gate.
  2. Copilot service:
     - tool routing (at most 3 rounds);
     - tools: `search_policies`, `get_my_leave_balance`, `get_my_upcoming_leaves`, `get_my_attendance_summary`, `get_holiday_list`, plus `get_team_on_leave` for managers;
     - not-found without generation.
  3. The SSE endpoint with the API §7.2 event types; server-side citation validation and snapshots; client-disconnect handling.
  4. Conversations, messages, citations and feedback tables and endpoints.
  5. **UI:** chat with streaming (`useStream` over fetch), fact blocks, source cards, the not-found state, feedback.
  6. **RAG evaluation set:** 30+ questions in `docs/evals/rag/`, including unanswerable questions and cross-audience leak attempts. First real run recorded.
- **Tests:**
  - Citation validator (invalid markers stripped; zero valid citations → not-found).
  - An employee never retrieves `hr_only` chunks.
  - Tools enforce own and team scope.
  - SSE event order and errors after the stream has started.
  - Playwright J6 with the fake provider.
- **Completion criteria:** J6 works on staging with real providers; the eval is run once and the results are recorded honestly (PRD SC-03 target: ≥ 80% correct with citations, 0 leaks).

### Phase 12 — ATS basic pipeline and resume parsing

- **Goal:** module 4 basic pipeline plus module 11 parsing (PRD §5.3).
- **Prerequisites:** Phases 4 (files), 9.
- **Tasks:**
  1. Tables: `job_openings`, `job_criteria`, `candidates`, `applications`, `application_stage_history`, `parsed_resumes`.
  2. Endpoints: job openings, criteria, candidates (duplicate detection), applications, stage moves (H8, always human), convert to employee (API §5.4).
  3. The `parse_resume` job: extract text → `structured(ParsedResume)` → total experience computed in code → recruiter correction endpoint.
  4. **UI:** jobs list, the pipeline as a list (DESIGN D-D12), candidate detail with the parsed profile and correction form.
  5. Synthetic resumes (≥ 20) and 2 jobs in the seed.
- **Tests:**
  - Stage history is append-only.
  - Rejection requires a reason.
  - No AI path moves stages.
  - Parse cache by file hash.
  - Parsed experience is computed, not taken from the model.
- **Completion criteria — 30 Jan review (PRD §5.3):** on staging, all of the following are `Implemented` with evidence:
  - Modules 1, 2, 3, 9.
  - Module 10 end to end.
  - The module 4 basic pipeline.
  - Module 11 parsing.
  - Audit and notifications.

  Anything incomplete is marked `Partial` with what's missing, and the cut order is applied.

### Phase 13 — AI screening and recruitment evaluation

- **Goal:** module 11 complete. This is journey J7.
- **Prerequisites:** Phase 12.
- **Tasks:**
  1. Tables `application_scores`, `criterion_scores`.
  2. The scoring job:
     - blind context (identity fields removed before the prompt);
     - `structured(CriterionJudgements)`;
     - evidence quotes verified as exact substrings;
     - overall score computed in code;
     - stale flag tied to `criteria_version`.
  3. Recruiter overrides (audited).
  4. Ranked pipeline UI with the AI output card, evidence quotes and an advisory notice.
  5. `[SHOULD]`: JD draft and interview questions (`ai_outputs`), and semantic pre-ranking (FR-AIR-04). **Only if on schedule.**
  6. **Evaluation (FR-AIR-09):** a manual rubric for ≥ 20 resumes × 2 jobs; measure agreement; record it in `docs/evals/` honestly, including disagreements.
- **Tests:**
  - Identity fields never present in the scoring prompt.
  - A non-substring quote becomes "no evidence".
  - Overall score computed deterministically.
  - No endpoint rejects or advances candidates by score.
- **Completion criteria:** J7 works on staging; the evaluation result is recorded with date, model and prompt version.

### Phase 14 — Payroll

- **Goal:** journey J5 with a deterministic, golden-tested payroll engine. This also completes J2 (salary).
- **Prerequisites:** Phases 7 (locked summaries), 4 (employees, encryption).
- **Tasks:**
  1. Tables: salary components, structures, structure components, salary assignments (encrypted CTC, exclusion constraint), `statutory_rules`, `payroll_runs`, `payroll_results`, `payroll_result_lines`, `payroll_adjustments`; locked-run triggers.
  2. **`payroll/engine`** (pure functions, `Decimal`):
     - structure evaluation;
     - loss-of-pay proration (calendar or working days);
     - PF/ESI/PT from effective-dated rules;
     - manual TDS;
     - exceptions;
     - the documented rounding rule.
  3. **Run workflow:** draft → calculate (job) → review → approve (H6, locks attendance) → lock → `generate_payslips` (WeasyPrint) → publish.
  4. Statutory rule seed values **checked by hand against official sources**, with `source_reference` (PRD R-05). The disclaimer is shown in the UI.
  5. **UI:** structures, assignments with reveal, run review with exceptions first, payslip list and download.
  6. `[SHOULD]`: register CSV export.
- **Tests:**
  - **≥ 15 golden payroll scenarios and ≥ 90% engine coverage.**
  - Locked run immutable (trigger).
  - Only HR can approve and lock.
  - Employees see only their own published payslips.
  - CTC never appears in logs or lists.
  - Playwright J5.
- **Completion criteria:** J5 works on staging; golden tests and coverage are recorded in `STATUS.md`.

### Phase 15 — Learning slice

- **Goal:** module 8 Tier 3 slice, needed by the onboarding agent and skills.
- **Prerequisites:** Phase 4.
- **Tasks:**
  1. Tables: `courses`, `course_skills` (skills table created here, minimal), `course_assignments`.
  2. Catalogue, assign (H12, `source` set by the server), complete; employee and manager views.
- **Tests:** permissions (manager assigns to the team only); completion by the assignee only.
- **Completion criteria:** catalogue → assignment → completion works end to end.

### Phase 16 — Onboarding agent

- **Goal:** journey J8: one genuine multi-step agent workflow with a human approval gate (module 12).
- **Prerequisites:** Phases 4, 8, 11 (policy search), 12 (hired application), 15 (courses), 9.
- **Tasks:**
  1. Tables `agent_runs` (one active run per subject), `agent_run_steps`, `proposed_actions` (`proposal_key`); LangGraph Postgres checkpointer in the `langgraph` schema.
  2. **Graph:** supervisor → records → policy → learning → comms → assemble proposals → interrupt → execute approved → finalize, with per-node allow-listed read-only tools and guardrails (12 nodes, 10 tool calls).
  3. Decision endpoints (approve, edit, reject); a single resume enqueue via a conditional status claim; execution **as the deciding HR user** through normal services in one transaction per action (API §7.7–§7.8).
  4. SSE run events with a polling fallback; the timeline UI with masked details; the proposed-action cards (DESIGN §7.2–§7.3).
- **Tests:**
  - **Nothing executes without a decision** (PRD SC-05).
  - A duplicate resume or retried job does not execute twice.
  - Rejected actions are never executed.
  - A permission revoked between decision and execution → `failed`.
  - The run survives a worker restart (checkpoint).
  - Agents cannot call write services directly.
- **Completion criteria:** J8 works on staging with real providers; approval-gate tests pass.

### Phase 17 — Performance and OKR

- **Goal:** module 6 Tier 2. It is the data source for skills (the review draft) and attrition (rating trend).
- **Prerequisites:** Phase 4.
- **Tasks:**
  1. `objectives`, `key_results`, `key_result_checkins` (progress computed, never stored).
  2. `[SHOULD]` review cycles and reviews (the rating is set only by the manager).
  3. UI for OKRs and check-ins; review forms if built.
- **Tests:** 1–5 key results per objective; visibility enforced; no AI path writes `rating`.
- **Completion criteria:** OKRs with check-ins end to end. If review cycles are cut (cut order step 5), `STATUS.md` says so.

### Phase 18 — Tier 3 slices (built in this order; cut from the end)

- **Goal:** one real end-to-end path each, no mocks. **This phase absorbs the schedule risk.**

| Order | Slice | Depends on | Thin path | Cut order step (PRD §5.4) |
|---|---|---|---|---|
| 18a | **Skills (14)** | 4, 12 (parsed resumes), 15, 17 | Taxonomy → AI extraction to `suggested` → human confirm (H11) → gap in code → course recommendations. Review draft (FR-SKL-05) only if 17 has reviews. | Step 3: drop the review draft first |
| 18b | **Attrition (13)** | 7, 8, 4 (job history), 17 | `ml/`: synthetic dataset → train LR + XGBoost → evaluate → model card. Worker `score_attrition` → bands + `pred_contribs` explanations → HR-only audited views; manager aggregates with a minimum group of 5. | Step 4: a labelled rule-based score instead of ML |
| 18c | **Timesheets (7)** | 4 | Projects (seeded if cut) → weekly timesheet → manager approval → hours report | Step 2: timesheets only |
| 18d | **Automation (15)** | 6, 8, 18c | Fixed trigger rules → notifications (idempotent daily job); the decision brief on a leave approval (facts in code, no recommendation field) | Step 1: cut first |

- **Tests:**
  - Per slice: the standard set (§0.3).
  - Plus: no protected attributes in features (18b); manager group-size suppression (18b); the brief schema has no recommendation (18d); suggestions never become `confirmed` without a human (18a).
- **Completion criteria:** each slice that is built has one demonstrable path; each slice that is cut is marked accordingly in `STATUS.md`, with the cut-order reason.

### Phase 19 — Dashboards, admin and compliance completion (alongside Phases 7–18)

- **Goal:** the supporting MUST items, finished incrementally as their data appears.
- **Tasks:**
  1. **Home dashboard** (FR-ANL-01): each module phase adds its widgets (deterministic SQL views, 60 s cache).
  2. Org Admin settings pages (FR-ADM-01).
  3. Super Admin console: tenants, health, queue depth, aggregate AI usage (FR-ADM-02).
  4. Privacy notice (done in Phase 3); the DPDP statement (FR-CMP-04).
  5. `[SHOULD]` My data export, retention purge job.
- **Tests:** dashboard numbers match source tables in fixtures; Super Admin cannot see employee data.
- **Completion criteria:** all supporting MUST rows in `STATUS.md` are `Implemented` or have an explicit gap.

### Phase 20 — Test, evaluation, security and production deployment

- **Goal:** the 27 Feb testing and deployment review. **No new features from 22 Feb.**
- **Prerequisites:** all built phases.
- **Tasks:**
  1. Full Playwright J1–J6 (MUST) plus J7–J9 where built, against the Compose stack; axe checks.
  2. Isolation suite and approval-gate suite green (release blockers).
  3. Final eval runs: RAG (SC-03), resume agreement (SC-04), D-20 provider comparison; record results.
  4. Performance check at demo scale (NFR-PERF-01/02, SC-07), measured and recorded.
  5. ASVS L1 self-assessment checklist; dependency audit (SC-08).
  6. Production deployment; nightly encrypted backups; **one documented restore test**, followed by the isolation suite on the restored data (SC-09).
  7. Recorded backup demo video (PRD R-08).
- **Completion criteria:** SC-01 to SC-09 have **measured** results (or an honest "not met") in `STATUS.md`; the production URL works.

### Phase 21 — Hardening, report, demo and viva (1–13 Mar)

- **Goal:** submit a working, honestly documented project. **Bug fixes only.**
- **Tasks:**
  1. Fix bugs found in the review and E2E runs. Each fix has a regression test.
  2. Academic report written **from `STATUS.md` and the recorded evaluation results**: architecture, ER diagram, data dictionary (DATABASE.md), API (OpenAPI snapshot in `docs/api/`), testing, AI evaluation, limitations.
  3. Model card and evaluation documents finalised.
  4. Final demo video; viva preparation (likely questions on tenancy, RAG grounding, agent approval gates, payroll determinism, model limitations).
  5. Final `README.md` and `STATUS.md` check against `main`; tag a release.
- **Completion criteria:** submission on 13 Mar with `STATUS.md` matching the submitted build.

---

## 3. Weekly schedule (1 Dec 2026 – 13 Mar 2027)

Weeks run Monday to Sunday; review dates are Saturdays. Hours are planning figures.

| Wk | Dates | Hours | Plan | Milestone and check |
|---|---|---|---|---|
| 1 | 1–6 Dec | — | Analysis (problem, users, scope). Work before the repository is not recorded here. | |
| 2 | 7–13 Dec | — | Analysis review preparation | **12 Dec analysis review (passed).** Feedback outstanding → PRD D-03. |
| 3 | 14–20 Dec | 25 | **Done:** PRD, DESIGN, ARCHITECTURE, DATABASE, API, AGENTS, STATUS (16 Dec). **Remaining:** Phase 1 scaffold, dev stack, CI (~14 h) | CI green on an empty skeleton |
| 4 | 21–27 Dec | 20 | Phase 1 finish; **Phase 2** database and tenancy foundation | Isolation tests pass in CI |
| 5 | 28 Dec–3 Jan | 20 | **Phase 3** auth, RBAC, outbox, worker, frontend shell | J1 locally |
| 6 | 4–10 Jan | 25 | Phase 3 finish; **Phase 4** organisation and employees; design review slides (~4 h) | **9 Jan design review:** docs + J1/J2 demo |
| 7 | 11–17 Jan | 25 | Phase 4 finish; **Phase 5** staging deploy; **Phase 6** notifications, audit, inbox; **Phase 7** attendance | Staging URL live; J4 |
| 8 | 18–24 Jan | 25 | **Phase 8** leave engine and flows; **Phase 9** LLM layer | J3 on staging; engine coverage ≥ 90% |
| 9 | 25–31 Jan | 25 | Phase 9 finish; **Phases 10–11** RAG and Copilot; **Phase 12** ATS + parsing; review slides (~3 h) | **30 Jan review: 60–70% of tiered scope on staging** (PRD §5.3) |
| 10 | 1–7 Feb | 25 | **Phase 13** AI screening + evaluation; **Phase 14** payroll starts (tables, engine) | J7. **Check:** if Phase 12 or 13 slipped → apply cut step 1 (drop module 15). |
| 11 | 8–14 Feb | 25 | **Phase 14** payroll finish (runs, payslips); **Phase 15** learning slice | J5 on staging; golden tests |
| 12 | 15–21 Feb | 25 | **Phase 16** onboarding agent; **Phase 17** OKRs (+ reviews if on time) | J8. **Check:** decide which Tier 3 slices fit; apply cut steps 2–4 as needed. |
| 13 | 22–28 Feb | 25 | **Phase 18** remaining Tier 3 slices (Mon–Tue only); **Phase 20** tests, evals, security, production deploy, backup and restore (Tue–Fri) | **27 Feb testing/deployment review.** Feature freeze from 24 Feb. |
| 14 | 1–7 Mar | 25 | **Phase 21:** bug fixes (~10 h); report writing (~15 h) | Report draft complete |
| 15 | 8–13 Mar | 20 | Report final; demo video; viva preparation; final STATUS check; release tag | **13 Mar final submission** |

**Buffer:** there is no free buffer week; the plan is overcommitted by about 40 h (§0.1). The **planned buffer is the cut order**: the SHOULD items (about 30 h) and Phase 18 (about 14 h) are the release valve. Documentation time is protected in weeks 6, 9, 14 and 15 and must not be spent on features.

---

## 4. Risk control during the build

### 4.1 Critical path

```
scaffold → tenancy/RLS → auth/RBAC → employees → attendance → leave ──┐
                                   └→ LLM layer → RAG ingestion → Copilot (needs leave tool) ─┤→ 30 Jan
                                                 └→ ATS → parsing ─────────────────────────────┘
leave + attendance → payroll        ATS + parsing → screening
employees + leave + learning + Copilot retrieval + ATS → onboarding agent
OKRs + parsing + learning → skills;  attendance + leave + OKRs → attrition
```

Anything off this path (SHOULD items, Tier 3) is scheduled only after the path it depends on is green.

### 4.2 Weekly check (every Sunday, about 30 min, inside the documentation hours)

1. Update `STATUS.md` from what is actually merged.
2. Compare against the week's milestone in §3. **If a phase is more than 3 working days behind, apply the next cut-order step that week** (PRD §5.1). Do not wait for a review.
3. Record real measurements only (coverage, eval results).

### 4.3 Never cut (PRD §5.4)

Tenant isolation, RBAC, audit logging, human-approval gates, citations in RAG, and tests for the payroll and leave engines.

---

## 5. Recommended first task

**Phase 1, task 1–3: create the repository scaffold, dev stack and backend skeleton with CI**, as one small PR on the branch `chore/repo-scaffold`:

1. Root `Makefile` (`dev`, `test`, `lint`, `type`), `.gitignore`, `.env.example` (names from API §12 with placeholders).
2. `infra/compose/compose.yml` + `compose.dev.yml` with Postgres 17 + pgvector and Redis (MinIO and Mailpit later, SF-01).
3. `backend/` with `uv`, FastAPI app factory, typed settings, structlog, problem+json handler, `/health/live` and `/health/ready`, and their tests.
4. `.github/workflows/ci.yml` running ruff, mypy `--strict` and pytest against service containers.
5. `README.md` "Getting started" with the verified commands; `STATUS.md` infrastructure rows updated (scaffold `Partial`: frontend pending).

**Why first:** every later phase depends on it. It contains no business decisions, so it is low-risk. It proves CI from the first PR, which is what AGENTS AG-04 branch protection needs. The frontend skeleton follows as the next PR.

---

## 6. Decisions

All approved as recommended by the owner on 16 Dec 2026.

| ID | Decision | Approved choice |
|---|---|---|
| PL-01 | Deploy a walking skeleton to staging in week 7 (mid-January) instead of in week 9 as implied by PRD §20 | Approve. It removes the biggest late surprise before the 30 Jan review. |
| PL-02 | Feature freeze from **24 Feb** (PRD §20 says 20 Feb) | Approve. February is overcommitted; Phase 20 still has 3–4 days before the review. |
| PL-03 | Order of Tier 3 slices: skills → attrition → timesheets → automation (the reverse of the cut order, so cuts remove the last-built slices first) | Approve |
| PL-04 | SHOULD items (employee documents, change requests, org chart, CSV import, JD draft, interview questions, pre-ranking, review cycles, register export, my-data export) are built **only** when the current week's milestone is met | Approve |
| PL-05 | Holiday weeks (21 Dec–3 Jan) planned at 20 h instead of 25 h | Confirmed: 20 h/week for those two weeks |

### 6.1 Scaffold decisions (Phase 1)

Taken while building the scaffold (PR #17) and its follow-ups. SF-01 to SF-07 approved as recommended; SF-08 requested by the owner. All on 16 Dec 2026.

| ID | Decision | Approved choice |
|---|---|---|
| SF-01 | Services not used yet | The `worker` and Mailpit are added in Phase 3, MinIO in Phase 4, with the code that uses them. `.env.example` lists only variables the code reads; each phase adds its own. |
| SF-02 | TypeScript version | Pinned to `~6.0` until `vue-tsc` and `typescript-eslint` support TypeScript 7. Upgraded in a `chore(deps)` PR. |
| SF-03 | Installing uv in the backend image | `pip install "uv==0.11.*"` from PyPI rather than copying it from the ghcr.io image. Same result; one fewer registry. |
| SF-04 | Backend files beyond ARCHITECTURE §3 | `app/asgi.py` (ASGI entry point), `core/redis.py` (client factory), `core/health.py` (health router), `core/routing.py` (`API_PREFIX`, so logged route templates are complete). ARCHITECTURE §3 updated. |
| SF-05 | Frontend dependencies and files not used yet | Pinia, TanStack Query, Reka UI and Lucide are added with their first use (Phase 3 shell). No frontend Dockerfile until the Phase 5 deployment. No `ALLOWED_ORIGINS` while the Vite dev proxy and the production reverse proxy serve one origin. |
| SF-06 | Branch protection on `main` (completes AG-04) | Ruleset: pull request required with 0 approvals (GitHub does not allow self-approval), the three CI jobs required and up to date, force pushes and deletion blocked. Set by the owner; steps in README. |
| SF-07 | Location of frontend unit tests | Colocated `src/**/*.spec.ts` next to the code they test, with Playwright journeys in `frontend/e2e/` (replaces the separate `frontend/tests/` in ARCHITECTURE §3). |
| SF-08 | Location of the project documents | Requested by the owner: PRD, DESIGN, ARCHITECTURE, DATABASE, API, IMPLEMENTATION_PLAN and STATUS live in `docs/`. `README.md` and `AGENTS.md` stay at the root, where GitHub and coding agents look for them. |
