# AGENTS.md — Rules for coding agents working on HRFlow AI

> **Status:** v0.3 (18 Dec 2026). All decisions in §17 (AG-01 to AG-05) approved as recommended. Applies to every AI coding agent and every human contributor.
> **Sources of truth, in this order** (all in `docs/`):
> 1. `PRD.md` — what to build.
> 2. `ARCHITECTURE.md` — how it is structured.
> 3. `DATABASE.md` — data model, RLS, retention.
> 4. `API.md` — endpoints and integrations.
> 5. `DESIGN.md` — UI.
>
> `IMPLEMENTATION_PLAN.md` and `STATUS.md` are also in `docs/`. This file and `README.md` stay at the repository root.
>
> When code and these documents disagree, **stop and report it**. Do not silently follow either one. Changing a source-of-truth document is a decision for the owner (see §13).

---

## 0. The ten rules that matter most

1. **Inspect before you change.** Read the relevant docs and the existing code first, and follow the patterns already there.
2. **One change → one branch → one pull request.** Never commit to `main` (§11).
3. **Deterministic logic never uses an LLM.** This covers payroll, leave, attendance, permissions, approvals and metrics (§9.1).
4. **Every data access is organisation-scoped and permission-checked on the server** (§7).
5. **No mocks where real functionality is expected.** Unfinished work is labelled `Partial` in `STATUS.md` (§10).
6. **`STATUS.md` always tells the truth.** Never claim something is implemented, tested or measured unless it is (§10).
7. **No personal data in logs, prompts, errors, fixtures or commits** beyond what the task strictly requires (§8).
8. **No secrets in code, commits, the frontend bundle or logs** (§8).
9. **Consequential HR actions need explicit human approval.** AI proposes; humans decide (§9.2).
10. **Small, focused changes.** No unrelated edits, no speculative abstractions, no new dependencies without justification (§3, §5).

---

## 1. Before writing any code

1. **Read the task's sources.** These are:
   - the PRD requirement IDs (`FR-…`, `NFR-…`, `H…`);
   - the ARCHITECTURE section;
   - the DATABASE.md tables;
   - the API.md endpoints;
   - the DESIGN.md screens or patterns involved.
2. **Read the existing code** in the module you will touch and in one similar module. Reuse its structure, naming, error types, test style and helpers.
3. **Check `STATUS.md`** for what exists, what is partial, and known gaps.
4. **State a short plan** before large changes: files to touch, tables, endpoints, tests. Keep the plan inside the task's scope.
5. **If the task conflicts with the docs** (for example a missing table, an endpoint that isn't in API.md, or a rule that contradicts the PRD), **stop and ask**. Do not invent a schema or endpoint to make code work.
6. **Challenge weak instructions.** If a request would break a non-negotiable principle (§9), say so and propose the compliant alternative instead of complying.

---

## 2. Folder structure

Follow ARCHITECTURE §3 exactly. Do not create new top-level folders or new module packages without an approved decision.

```
backend/app/core/            cross-cutting only (config, db, tenancy, auth, permissions, audit, errors, jobs, storage, email, logging)
backend/app/modules/<m>/     api.py · schemas.py · service.py · repository.py · models.py · policies.py · jobs.py · engine/ (leave, payroll only)
backend/app/ai/              llm/ · prompts/ · rag/ · agents/ · guards/ · ml/   (no HTTP routes)
backend/migrations/          Alembic (tables, RLS policies, grants)
backend/tests/               unit/ · integration/ · isolation/ · fixtures/
frontend/src/                app/ · api/ · components/ui/ · components/patterns/ · layouts/ · features/<module>/ · composables/ · lib/ · styles/
ml/                          offline training only (not deployed)
infra/                       compose, caddy, postgres init, scripts
docs/                        source-of-truth documents, STATUS, plan · adr/ · api/ · evals/ · model-cards/
```

### 2.1 Backend layering (ARCHITECTURE §4)

| Layer | May | Must not |
|---|---|---|
| `api.py` (router) | Parse the request, depend on `current_user`, call **one** service function, choose the response schema | Contain business rules, SQL, or permission logic beyond the dependency |
| `service.py` | Business rules, permission and scope checks (`policies.py`), transactions, audit, notifications, job enqueue, calls to other modules' **public service functions** | Import FastAPI, `Request` or HTTP status codes; touch another module's repository or models |
| `repository.py` | SQL for **this module's own tables** | Contain business decisions; query other modules' tables |
| `engine/` | Pure functions: input data → result | Do any I/O (DB, Redis, HTTP, clock, random); import `app/ai` |
| `app/ai/*` | Provider calls, prompts, retrieval, validation | Write domain data directly (only its own artefacts) |

### 2.2 Module boundaries

- A module **owns its tables**.
- Cross-module access goes **only** through the other module's `service.py` public functions.
- No import cycles. Follow the dependency direction in ARCHITECTURE §4.2.
- The import-linter contract in CI must pass. Do not weaken a contract to make a change pass.
- `payroll` and `leave` must have **no import path to `app/ai`**.

### 2.3 Frontend structure

| Folder | Contains |
|---|---|
| `components/ui/` | DESIGN §5 primitives (Button, Input, Badge…). No business logic and no API calls. |
| `components/patterns/` | Composed patterns from DESIGN §5/§7/§8 (AI output card, source card, masked field, approval card, agent timeline) |
| `features/<module>/` | Pages, module-specific components and TanStack Query hooks for one module |
| `composables/` | Shared logic (`usePermission`, `useStream`, `useJobStatus`) |
| `lib/` | Pure helpers (money, date, masking formatters, status-tone map) |
| `api/` | **Generated** OpenAPI types and the thin client. Never edit generated files by hand. |

---

## 3. Code quality and naming

### 3.1 General

- Write **clear, boring code**. Prefer explicit over clever.
- Make the **smallest change that fully solves the task**. Do not refactor, reformat or rename code you were not asked to touch. If a refactor is needed, it gets its own PR.
- **No dead code.** No commented-out blocks, no unused exports, no placeholder functions that pretend to work.
- **No speculative abstraction.** No base classes, plugin systems or configuration options for needs that don't exist yet (ARCHITECTURE §19 lists what is deliberately deferred).
- **Comments explain why, not what.** Reference requirement IDs where a rule comes from the PRD (`# FR-LV-04: overlapping requests are rejected`).
- **Functions stay short and single-purpose.** Split once one does two jobs or reads poorly.

### 3.2 Naming

| Item | Convention | Example |
|---|---|---|
| Python modules, functions, variables | `snake_case` | `get_locked_month_summary` |
| Python classes, Pydantic models | `PascalCase` | `LeaveRequestCreate`, `EmployeeHRView` |
| Constants | `UPPER_SNAKE_CASE` | `MAX_TOOL_ROUNDS` |
| Database tables and columns | As in DATABASE.md §2.4 (plural `snake_case`, `_id`, `_at`, `_on`, `_enc`) | `leave_ledger_entries.effective_date` |
| API paths and fields | As in API.md §2 (kebab-case paths, `snake_case` JSON) | `/leave-requests`, `start_date` |
| Permissions | `<module>.<resource>.<action>` | `leave.request.approve` |
| AI feature keys, prompt files | `<area>.<feature>`, `<feature>/<name>.v<N>.md` | `copilot.answer`, `copilot/answer.v3.md` |
| Vue components | `PascalCase.vue`, prefix shared primitives with `Hf` | `HfButton.vue`, `LeaveRequestForm.vue` |
| Composables | `useX` | `useStream` |
| TypeScript types and interfaces | `PascalCase`; no `I` prefix | `LeaveBalance` |
| Tests | `test_<behaviour>` describing the expected outcome | `test_manager_cannot_approve_own_leave` |

Use the **domain words from the PRD and DATABASE.md** (for example "regularisation", "payroll run", "proposed action"). Do not introduce synonyms.

### 3.3 Formatting and linting

| Area | Tools |
|---|---|
| Backend | `ruff format` + `ruff check` |
| Frontend | ESLint + Prettier (via ESLint config) |
| Both | CI fails on any lint error |

Do not disable a rule inline without a comment saying why. Never disable one project-wide to get a change through.

---

## 4. Component and code reuse

- **Search before you write.**
  - Check `components/ui`, `components/patterns`, `composables`, `lib`, `core` and the target module for an existing solution.
  - Extend an existing component with a prop **only if** the new use is the same concept. Otherwise compose a new one from primitives.
- **Use the established patterns. Do not re-implement them:**

  | Concern | Use |
  |---|---|
  | Errors | `core/errors.py` exceptions → problem+json |
  | Audit | `core/audit.record` |
  | Notifications and email | Outbox writers |
  | Background work | `core/jobs.enqueue` |
  | AI calls | `app/ai/llm` |
  | Streaming | `useStream` |
  | Background job status | `useJobStatus` |
  | Masked values | The masked-field pattern |
  | AI output | The AI output card (labelled AI, with provenance) |

- **UI must follow DESIGN.md:**
  - Tokens only, with no raw hex values or magic spacing in components.
  - The DESIGN §9 states: loading, empty, error, forbidden, AI degraded.
  - Accessible primitives (Reka UI).
- **Never copy-paste** a block for the third time. Extract it, in the same PR, only if the extraction is small and in scope.

---

## 5. Dependency management

| Rule | Detail |
|---|---|
| Package managers | Backend and `ml/`: **uv** (`pyproject.toml` + `uv.lock`). Frontend: **pnpm** (`pnpm-lock.yaml`). Never use pip, npm or yarn directly. |
| Lockfiles | Always committed, and updated in the same PR as the manifest change |
| Adding a dependency | Only when the standard library or an existing dependency can't reasonably do the job. The PR description must state **why**, the alternatives considered, its licence, and its maintenance status. Prefer the libraries already chosen in ARCHITECTURE §2. |
| Forbidden without an approved decision | LangChain model wrappers (use `app/ai/llm`); a second ORM or HTTP client; Celery; a UI component framework (Vuetify and similar); Qdrant or another vector database; `shap` (use `pred_contribs`); any SDK that sends data to an unlisted third party |
| Versions | Pin through lockfiles. Upgrade in dedicated `chore(deps)` PRs, never mixed with feature work. |
| Security | `pip-audit` / `pnpm audit` must show no open critical or high issues (PRD SC-08) |
| Licences | Permissive licences only (MIT, BSD, Apache-2.0, ISC). Check before adding. Exception: MPL-2.0 for unmodified development-only tools that never ship in the app bundle or images (`[AG-05]`, for example `axe-core`). |

---

## 6. Type safety

### 6.1 Python

- **Type hints on every function signature**, including return types, and on class attributes.
- **mypy `--strict`** for `backend/app/` `[AG-01]`. ARCHITECTURE §16 required strict only for `core` and engines, but it is cheaper to start strict on a greenfield codebase than to tighten later. Exemptions are per-module in `pyproject.toml`, each with a comment and a `STATUS.md` note.
- No bare `Any` in new code. Untyped third-party libraries get a narrow typed wrapper at the boundary.
- **Pydantic v2 models** for every API request and response, every LLM structured output, every `jsonb` column shape named in DATABASE.md, and every job payload.
- **Money:** `decimal.Decimal` only, never `float`. **Dates:** `datetime.date` for calendar dates and timezone-aware `datetime` for timestamps. Naive datetimes are a bug.
- **Enumerations:** `StrEnum` matching the DATABASE.md CHECK values.

### 6.2 TypeScript

- `"strict": true` plus `noUncheckedIndexedAccess`, `noImplicitOverride` and `exactOptionalPropertyTypes` in `tsconfig`. `vue-tsc --noEmit` must pass in CI.
- **No `any`, no `@ts-ignore`.** `@ts-expect-error` is allowed only with a comment and a linked issue.
- **API types come only from the generated OpenAPI client.** Never hand-write a type that mirrors a backend schema. Regenerate types in the same PR as the backend change.
- **Money from the API is a decimal string.** Format it with the `lib` money formatter. Never convert to `Number` for arithmetic in the UI.
- Form schemas use Zod, aligned with the generated types.

---

## 7. Database and API access (always organisation-scoped)

### 7.1 Tenancy (DATABASE §8, API §3)

- Every request and every job runs inside a **tenant-context transaction** (`core/db.py`). It sets `app.org_id` and `app.user_id` from the **verified token** or the **job payload**, never from client input.
- **Never accept `organisation_id` from the client.** Request schemas must not contain it.
- **RLS is a safety net, not the authorisation model.** Services still filter by organisation explicitly and check permission and scope.
- **Never:**
  - connect with the owner role at runtime;
  - use `BYPASSRLS`;
  - add `SECURITY DEFINER` functions beyond those listed in DATABASE §8.5;
  - disable RLS "temporarily".
- **Every new tenant table** must be created in a migration together with:
  - its `organisation_id`;
  - `UNIQUE (organisation_id, id)`;
  - composite foreign keys;
  - `ENABLE` and `FORCE ROW LEVEL SECURITY`;
  - the tenant policy and grants;
  - its isolation-test registration (DATABASE §11.1).
- **Cross-tenant IDs return 404**, never 403 and never data.

### 7.2 Authorisation

- **Every endpoint declares a permission.** CI fails if a route has none.
- **Checks run in services** (`require(permission, scope, target)`), not only in routers or the UI. The frontend's permission checks are for display only.
- **Response schemas are chosen by permission** (`EmployeeSelfView`, `EmployeeHRView`…). Never return a full model and rely on the UI to hide fields.
- **Restricted fields:** only through the audited reveal endpoints, and never in list responses.

### 7.3 Data access rules

| Rule | Detail |
|---|---|
| SQL | Through SQLAlchemy with bound parameters. **Never build SQL by string formatting** with user input. Raw SQL is allowed for pgvector, full-text search and recursive CTEs, always parameterised, and stays in the repository. |
| Transactions | One transaction per request or job step. Audit entries, outbox rows and job rows are written **in the same transaction** as the change they describe. |
| Concurrency | Consequential updates check `version` and raise `Conflict` when it is stale (API §2.3) |
| History | Never `UPDATE` or `DELETE` append-only tables (ledger, stage history, audit, LLM log). Effective-dated records are closed and replaced, not overwritten (DATABASE §0.2). |
| Migrations | Alembic only; never edit the database by hand. Use expand → contract and keep backward compatibility for one release. One migration per logical change. Never edit a migration that has been merged; add a new one. |
| Schema changes | Must match DATABASE.md. If the schema needs to change, update DATABASE.md in the **same PR** and flag it for the owner's approval. |
| API changes | Must match API.md: paths, error types, pagination, idempotency. New or changed endpoints update API.md in the **same PR**. |
| Pagination | List endpoints are paginated (default 25, maximum 100). No unbounded queries. |

---

## 8. Security, secrets and personal data

### 8.1 Secrets

- Secrets come **only** from environment variables through `core/config.py` (ARCHITECTURE §11, API §12).
- **Never commit:**
  - real `.env` files;
  - keys, tokens or passwords;
  - provider API keys;
  - test credentials that work anywhere real.

  `.env.example` lists names with placeholder values only.
- **Frontend:** only `VITE_API_BASE_URL` and `VITE_APP_ENV`. Nothing secret is ever prefixed `VITE_`. Provider calls happen **only** on the server.
- **Never print, log or return** secrets, tokens, cookies, `Authorization` headers or encryption keys, including in error messages and test output.
- **If a secret is ever committed:** stop, tell the owner, and treat it as compromised (rotate it). Rewriting history alone is not enough.

### 8.2 Personal data (PRD §15, DATABASE §9)

| Where | Rule |
|---|---|
| **Logs** | Method, route template, status, duration and IDs only (`request_id`, `org_id`, `user_id`, entity IDs). **Never** request or response bodies, names, emails, phone numbers, salary, Restricted fields, resume text, document text, prompts or model outputs. |
| **LLM prompts** | Only fields on the feature's **allow-list context builder** (ARCHITECTURE §10.3). **Never** Restricted data (bank, PAN, UAN, ESI, salary, DOB, address). Blind scoring strips identity fields. Send the minimum the task needs. |
| **Errors** | User-facing messages contain no other person's data and no internals |
| **Job payloads and Redis** | IDs and counters only |
| **Fixtures, seeds, tests, screenshots, docs** | **Synthetic data only** from the seed generator (fixed seed). Never real people, real company data or anything from the owner's employer. |
| **Commits and PRs** | No personal data, no real emails, no customer or employer information |

### 8.3 Web security

- Validate all input server-side with Pydantic.
- Check uploads by **content** and size; parse them only in the worker.
- Never render user or AI content with `v-html`. AI markdown goes through the sanitising renderer.
- Keep the CSRF rules for cookie endpoints (API §2.8).
- Apply the rate limits from API §8 to any new endpoint in a matching category.

---

## 9. HRFlow-specific rules

### 9.1 Deterministic logic

- **Never use an LLM** for:
  - payroll;
  - leave days, balances, accrual or carry-forward;
  - attendance status;
  - statutory deductions;
  - permissions;
  - approvals routing;
  - dashboard metrics;
  - risk banding thresholds;
  - any rule-sensitive calculation.
- These live in pure engines or SQL, with **golden tests**. The payroll engine needs ≥ 90% line coverage.
- The **same applies to values inside AI features.** Total experience, overall candidate score, skill gap and decision-brief facts are **computed in code** and only explained by the model (ARCHITECTURE §10.6).

### 9.2 AI features

- **All model calls go through `app/ai/llm`.** Never import `anthropic` or `google-genai` outside the adapters.
- **Model IDs live only in the routing configuration.** Never hard-code them in feature code or prompts.
- **Prompts are versioned files.** Any change bumps the version. The version is stored with every AI artefact.
- **Every AI output is validated** (Pydantic plus semantic checks) before it is stored or shown. Invalid output gets one repair attempt, then the manual path.
- **RAG answers must carry server-validated citations.** No relevant passages means the fixed "not found" reply, with no generation.
- **AI never writes domain data or makes decisions.**
  - It produces drafts, scores, suggestions and proposals.
  - Agents propose; a human approves each consequential action (PRD §8, H1–H16) before execution.
  - Never add a code path that executes, approves, rejects, rates or moves a stage automatically.
- **Predictions are advisory**: bands plus explanations, never wired to any employment action.
- **Retries:** only where safe (API §9.5). Never retry after streamed output has started. Never retry an executed agent action. Keep the idempotency guards in API §7.8 intact.
- **Never call real providers in automated tests.** Use the fake provider adapter. Real-provider evaluations run manually (`make eval-*`) and their results are recorded honestly in `docs/evals/`.

### 9.3 No mocks in place of real functionality

- **The fake provider exists for tests only.** It must be impossible to enable in `staging` or `production` (checked at start-up).
- **Never ship** hard-coded responses, stubbed endpoints, fake data returned from a "real" endpoint, or UI screens backed by static JSON while presenting them as working features.
- **If a feature is incomplete**, either:
  - leave it out of the UI; or
  - show it with a visible "not yet available" state.

  In both cases, mark it `Partial` or `Proposed` in `STATUS.md` with what is missing.
- **Demo data** comes only from the synthetic seed, loaded into a real database through real services.

---

## 10. STATUS.md: the single truth about progress

`STATUS.md` is what the academic report is written from. **It must match reality at every merge.**

### 10.1 Labels

| Label | Meaning |
|---|---|
| **Implemented** | Code merged on `main`; permission and cross-tenant tests pass; required UI works end to end against real services; docs updated |
| **Partial** | Some of the above exists. **State exactly what is missing** (for example "API done, UI pending", "no isolation tests yet", "Gemini fallback not wired"). |
| **Proposed** | Designed in the docs, no merged code |
| **Out of scope** | Excluded by the PRD |

### 10.2 Format

One table per PRD module:

| Column | Content |
|---|---|
| Requirement ID | PRD ID |
| Status | One of the labels in §10.1 |
| Evidence | PR link, test file, eval file |
| Notes | What is missing or limited |

Plus these sections:

- **Known limitations.**
- **Measured results:** eval scores, coverage and performance numbers, **with date and source**, copied from real runs only.
- **Last updated:** date and PR number.

### 10.3 Rules

- **Update `STATUS.md` in the same PR** as any change that affects a feature's status.
- **Never mark something `Implemented` because code exists.** It needs the evidence in §10.1.
- **Never write a number you did not measure.** No coverage, accuracy, latency or eval figures without a recorded run. If a measurement hasn't been taken, write "not yet measured".
- **Downgrade status immediately** when a regression or gap is found.

---

## 11. Git and pull request discipline

### 11.1 Branches

- **Never commit or push to `main`.** All changes, including one-line fixes and docs, go through a branch and a pull request.
- **One branch per change**, created from the **latest `origin/main`**. Do not stack branches on unmerged PRs.
- **Branch names:** `<type>/<short-kebab-description>`, for example `feat/leave-request-api`, `fix/payroll-rounding`, `docs/status-update`, `chore/deps-fastapi`.
- If `main` moves while a PR is open, **merge `origin/main` into the branch**. Never force-push over someone else's commits, and never rewrite history on a shared branch.

### 11.2 Commits

- **Small commits**, each building and passing tests where practical, each doing one thing.
- **Conventional Commits:** `<type>(<scope>): <imperative summary>`, 72 characters or fewer.
  - **Types:** `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `chore`, `build`, `ci`.
  - **Scope:** the module or area (`leave`, `payroll`, `copilot`, `ai-llm`, `db`, `api`, `ui`, `infra`).
  - **Examples:** `feat(leave): add overlap check to leave request creation`, `fix(payroll): round PT using slab upper bound`.
- **The body explains why** and references requirement IDs (`Refs FR-LV-04`).
- **Commits are authored by the repository owner's configured Git identity.** Do not add AI attribution trailers or co-author lines unless the owner asks for them.
- Never commit generated build output, secrets, `.env` files, large binaries or real data.

### 11.3 Pull requests

- **Every PR uses `.github/pull_request_template.md`.** Fill every section: write "N/A" where a section doesn't apply, never delete it.
- **One concern per PR.** A PR mixing a feature, a refactor and a dependency upgrade must be split.
- **Target size:** under about 400 changed lines, excluding lockfiles and generated files. Split larger work into a sequence of reviewable PRs, each leaving `main` working.
- **The PR description states:**
  - what changed and why;
  - the requirement IDs;
  - how it was tested, with real commands and real results;
  - screenshots for UI changes;
  - migrations and env var changes;
  - the `STATUS.md` changes;
  - any decision needing the owner's approval.
- **Never claim a test passed unless it ran in this change.** If something was not tested, say so.
- **Updated in the same PR:**

  | Document | Updated when |
  |---|---|
  | `README.md` | Setup, commands, prerequisites or environment variables change |
  | `STATUS.md` | A feature's status changes (§10) |
  | `.env.example` | Env vars are added, renamed or removed |
  | `API.md` / `DATABASE.md` | Endpoints or schema change |
  | `docs/adr/` | A new architectural decision is taken (once approved) |

- **CI must be green before merge.** Never skip, disable, delete or loosen a test, lint rule, type check or coverage gate to get green. Fix the cause or report the blocker.
- **The owner reviews and merges.** Agents **never merge PRs and never approve their own work.** Where the owner prefers to open PRs themselves, the agent pushes the branch and provides the filled-in template text and the compare link.

---

## 12. Error handling

### 12.1 Backend (ARCHITECTURE §13, API §2.7)

- **Raise typed domain exceptions** from `core/errors.py` (`ValidationError`, `NotFound`, `Forbidden`, `Conflict`, `RateLimited`, `AIDisabled`, `BudgetExceeded`, `ProviderUnavailable`, `OutputValidationError`). One handler maps them to problem+json.
- **Never** return ad-hoc error dictionaries, raise `HTTPException` from services, or swallow exceptions (`except Exception: pass`).
- Catch only exceptions you can handle. Let others propagate so the transaction rolls back.
- **Validation errors** carry a stable `code` per field and a human-readable message (DESIGN §9).
- **Background jobs:** retry with backoff only when the job is idempotent. Record failures in `background_jobs` with a safe summary.
- **External calls** (LLM, embeddings, storage, SMTP) always have explicit timeouts and follow the failure rules in API §9.5 and §13.

### 12.2 Frontend

- **Errors:** turn problem+json into the typed `ApiError`. Map it to the DESIGN §9 state (401 refresh, 403/404 templates, 409 callout, 422 field errors, AI degraded or unavailable callouts, with the manual path kept).
- **Retries:** TanStack Query retries GETs once. **Mutations are never retried automatically.**
- **Request ID:** always show it on unexpected errors, so the error can be traced in logs.

---

## 13. Testing

| Change | Required tests (ARCHITECTURE §16) |
|---|---|
| Engine logic (leave, payroll) | Unit golden tests covering normal, boundary and invalid cases. Coverage ≥ 90%. |
| New or changed endpoint | Integration test against **real Postgres + Redis with RLS on**. Must cover: happy path; validation failure; **no token (401)**; **wrong role (403/404)**; **another tenant's ID (404)**. |
| New tenant table or route | Registered in the **isolation suite** (release blocker) |
| Consequential action (PRD §8) | Test that it cannot happen without the explicit human step, and that agents cannot call it directly |
| AI pipeline | Tests with the **fake provider**: success, invalid output (repair then fail), refusal, timeout, fallback, budget exceeded, disabled. Plus the semantic validators (citations, evidence quotes, forbidden fields). |
| Streaming | Event order and the error event after the stream has started |
| Frontend | Vitest for formatters, masking, permission composable and patterns. Playwright for affected journeys (`--trace off` by default). axe checks on new pages. |
| Bug fix | A test that fails before the fix and passes after |

### 13.1 Test rules

- **Tests must be deterministic:**
  - no real network or real providers;
  - frozen time where time matters;
  - a fixed random seed;
  - data built from factories, with no dependence on demo data.
- **Never skip, mark xfail, quarantine or delete a test** to make CI pass. A test may only be removed with an explanation in the PR, when the behaviour itself was removed.
- **Report test results honestly:**
  - include the exact commands run and their outcome;
  - if something could not be run (for example E2E needs Docker), say so.
- **Coverage gates** (engines ≥ 90%, services ≥ 70%) may not be lowered.

### 13.2 Commands

These are defined in the root `Makefile`; use them rather than ad-hoc invocations.

| Command | Runs |
|---|---|
| `make lint` | Linters |
| `make type` | Type checks |
| `make test` | Unit and integration tests |
| `make test-isolation` | Cross-tenant isolation suite |
| `make e2e` | Playwright journeys |
| `make eval-rag`, `make eval-resume` | Real-provider evaluations; manual, they cost money |

---

## 14. Documentation

- **Source-of-truth docs** are PRD, DESIGN, ARCHITECTURE, DATABASE and API.
  - Implementation must follow them.
  - When implementation shows a doc is wrong or incomplete, update the doc **in the same PR** and list the change as needing the owner's approval. Never silently diverge.
- **Decisions** use the IDs already in the docs (`D-`, `D-D`, `A-`, `DB-`, `API-`, `AG-`). Approved architectural decisions get a short ADR in `docs/adr/`.
- **Code documentation:**
  - Docstrings on public service functions, engine functions, AI pipeline entry points and non-obvious helpers. Say what it does, its inputs and outputs, and the requirement ID.
  - No docstrings that just repeat the function name.
- **`README.md`** covers prerequisites, setup (`make dev`, `make seed`), commands, the environment variables table (names only) and project structure. It must work for a fresh clone.
- **API documentation** is generated from FastAPI (OpenAPI). Export a snapshot to `docs/api/` per release.
- **Evals and the model card:** `docs/evals/` and `docs/model-cards/` record date, models, prompt versions, dataset and real results, including failures.
- **No confidential or employer information** in any document, example or test.

---

## 15. Scope control

- **Do only what the task asks.** Mention unrelated problems you notice in the PR description or as a follow-up; don't fix them in the same PR.
- **No new features beyond the PRD** without the owner's approval. Features marked `[FUTURE]`, `COULD` or `Out of scope` stay unbuilt unless the owner explicitly schedules them.
- **Avoid rewrites.** Change the existing code incrementally, preserving its behaviour, unless the task is the rewrite.
- **Respect the review dates** (9 Jan, 30 Jan, 27 Feb, 13 Mar). Prefer finishing a vertical slice end to end over starting several in parallel.

---

## 16. Definition of done (checklist for every PR)

- [ ] Relevant docs and existing code were read; patterns reused
- [ ] Branch from the latest `main`; small conventional commits; no unrelated changes
- [ ] Types: mypy strict and `vue-tsc` pass; no `any` or ignores added
- [ ] Organisation scoping, permission declaration and role-shaped responses on every new endpoint
- [ ] No LLM in deterministic logic; AI output validated; human approval kept for consequential actions
- [ ] No secrets; no personal data in logs, prompts, fixtures or the PR
- [ ] Tests added (including 401/403/404 cross-tenant); all CI checks green, nothing skipped
- [ ] README, STATUS, `.env.example`, API/DATABASE docs updated where affected
- [ ] PR uses the template, with honest test evidence and any decisions flagged for the owner

---

## 17. Decisions

AG-01 to AG-04 approved as recommended by the owner on 16 Dec 2026; AG-05 on 18 Dec 2026.

| ID | Decision | Approved choice |
|---|---|---|
| AG-01 | mypy strictness | `--strict` for all of `backend/app/` from the start (ARCHITECTURE §16 required it only for `core` and engines), with documented per-module exemptions |
| AG-02 | PR size target | About 400 changed lines, excluding lockfiles and generated files. Larger work is split into a sequence of PRs. |
| AG-03 | Repository files that AGENTS.md depends on | `.github/pull_request_template.md` added by the owner (PR #11). `STATUS.md` (every requirement `Proposed`) and a minimal `README.md` follow in a separate PR. |
| AG-04 | Branch protection on `main` | Require a PR and passing CI before merge (GitHub setting, done by the owner) once CI exists. Until then, "never commit to `main`" is enforced by this document. |
| AG-05 | MPL-2.0 development tools | Allowed when unmodified, development-only and never shipped in the app bundle or images. First use: `@axe-core/playwright` and `axe-core` (ARCHITECTURE §2) for the accessibility checks in Playwright journeys |
