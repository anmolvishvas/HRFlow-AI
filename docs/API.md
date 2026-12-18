# HRFlow AI — API Design (API.md)

> **Status:** v0.2. All decisions in §16 (API-01 to API-07) approved as recommended (16 Dec 2026).
> **Date:** 16 Dec 2026
> **Sources of truth:** `PRD.md` (scope, roles §14, approval points §8), `ARCHITECTURE.md` (§7 auth, §9 API conventions, §10 AI, §11 environment, §13 errors) and `DATABASE.md` (tables, RLS, retention). This document defines **every HTTP endpoint the MVP needs** and every external integration. Where it differs from the abridged resource map in ARCHITECTURE §9.2, this document wins and the change is listed in §16.

---

## 0. How to use this document

### 0.1 Labels

- **Status.** Endpoints are `Proposed` until built; `STATUS.md` records which are `Partial` or `Implemented`. Mark an endpoint `Implemented` only when its route, permission check, tests (including cross-tenant tests) and OpenAPI entry exist. Use `Partial` when some of these are missing.
- **Priority.**
  - `[MVP]` = built for submission (the default; untagged endpoints are MVP).
  - `[SHOULD]` = built if time allows (matches PRD SHOULD items).
  - `[FUTURE]` = documented only, not to be built.
- **Decisions.** `[API-xx]` = refers to an approved decision in §16. `[ASSUMPTION]` = not yet verified.
- **Roles** in the permission columns:

  | Code | Role |
  |---|---|
  | SA | Super Admin |
  | OA | Org Admin |
  | HR | HR Manager |
  | RC | Recruiter |
  | MG | Manager |
  | EM | Employee |
  | Any | Any authenticated tenant user |

- **Scope suffixes:**

  | Suffix | Meaning |
  |---|---|
  | `(O)` | Own records only |
  | `(T)` | Team, through the reporting tree |
  | `(Ag)` | Aggregates only |

  No suffix means the whole organisation.

### 0.2 Rules this document follows

1. **Only required APIs.** Every endpoint maps to a PRD requirement or a DESIGN screen. There is no generic CRUD for tables nobody edits directly (for example, ledgers, stage history, audit).
2. **The server decides everything.** Role, scope and organisation are checked on the server for every request (§3). The client never sends `organisation_id`.
3. **No secrets in the browser.** The SPA holds only a short-lived access token in memory. Provider keys, signing secrets and encryption keys exist only in the API and worker processes (§12).
4. **One convention everywhere.** The same paths, error format, pagination and idempotency rules apply in every module (§2).

---

## 1. Communication overview

| Path | Protocol | Notes |
|---|---|---|
| Browser (Vue SPA) → API | HTTPS REST/JSON under `/api/v1`, SSE for streams | Same origin behind Caddy. No CORS in staging or production. |
| API → PostgreSQL | SQL (psycopg 3), app role, RLS | Tenant context set per transaction (DATABASE §8.2) |
| API → Redis | Redis protocol | Rate limits, lockout, permission cache, job queue (SAQ, A-01), circuit-breaker state. **IDs and counters only.** |
| API → Worker | Redis queue (SAQ) | Job payloads hold IDs only (ARCHITECTURE §10.9) |
| API / Worker → Object storage | S3 API | Private bucket; the browser downloads through signed URLs |
| API / Worker → Claude | HTTPS, official `anthropic` SDK | §9.2 |
| API / Worker → Gemini | HTTPS, official `google-genai` SDK | Generation and embeddings (§9.3) |
| Worker → Email | SMTP over TLS | Transactional outbox (§9.4) |
| Inbound webhooks | **None in the MVP** | §10 |

There is **no public or third-party API** in the MVP. The REST API exists for the HRFlow SPA only. OpenAPI documentation (`/api/v1/docs`) is served in `local` and `staging` only.

---

## 2. Conventions

### 2.1 URLs and methods

| Rule | Example |
|---|---|
| Base path `/api/v1`. Plural, kebab-case nouns. | `/leave-requests`, `/payroll-runs` |
| `GET` reads, `POST` creates, `PATCH` partially updates, `DELETE` removes (soft delete where DATABASE §2.1 says so). `PUT` is not used. | `PATCH /employees/{id}` |
| State changes that aren't plain field edits are **command sub-resources** with `POST`. | `POST /leave-requests/{id}/approve` |
| IDs are UUIDs. Malformed IDs return `404`, never `422`, so the response reveals nothing. | |
| "My" shortcuts for the current user, so the client never needs its own employee ID. | `GET /me/leave-balances`, `GET /me/payslips` |
| Platform endpoints live under `/api/v1/platform/*` and run with the platform database role. | |

### 2.2 Request and response bodies

- **JSON** (`application/json`, UTF-8), `snake_case` fields. Uploads use `multipart/form-data`.
- **Dates:**
  - Calendar dates are `YYYY-MM-DD`.
  - Timestamps are RFC 3339 in UTC (`2027-01-09T04:30:00Z`). The UI shows them in the organisation's time zone.
- **Money** is a **decimal string** (`"45250.00"`), never a JSON number, so precision survives JavaScript (PRD FR-PAY-09). Currency comes from organisation settings (INR in the MVP).
- **Enumerations** are lower-case strings matching DATABASE.md CHECK values.
- **Single resource:** the object itself. Creation returns `201` + the object + a `Location` header.
- **Collections:** `{ "items": [...], "page": 1, "page_size": 25, "total": 248 }`.
- **Responses are role-shaped.** The server picks a response schema variant by permission (for example `EmployeeSelfView`, `EmployeeTeamView`, `EmployeeHRView`). **Fields a caller may not see are not serialised at all.** They are not sent as null or hidden by the UI.
- **Restricted fields** (PAN, UAN, ESI, bank, IFSC, DOB, address, CTC) are returned only as hints (`"pan_hint": "••••4F"`). The full value requires the reveal endpoint (§5.3).
- **AI-generated fields** always carry provenance: `{ "ai": { "provider", "model", "prompt_version", "generated_at" } }`. The UI labels them (DESIGN §7).

### 2.3 Concurrency

- Consequential records return a `version` integer. These are employees, leave requests, regularisations, timesheets, change requests, payroll runs, applications, reviews, agent runs and proposed actions.
- `PATCH` requests and state commands on them **must** send `version` in the body. A stale version returns `409 conflict`, and the UI shows the reload callout (DESIGN §9).

### 2.4 Idempotency `[API-04]`

Retrying a request must never apply its effect twice. The MVP uses three mechanisms instead of a generic `Idempotency-Key` store:

| Kind | Mechanism | Repeat behaviour |
|---|---|---|
| **State commands** (approve, reject, lock, cancel, decide action) | Conditional state transition plus `version` | Repeating the same command on a record already in the target state returns `200` with the current resource (no-op). A different command (for example, reject after approve) returns `409`. |
| **Natural-key creates** | Database unique constraints: one payroll run per month, one timesheet per week, one application per candidate and job, one active agent run per subject (§7.8) | `409 conflict` with the existing resource's ID in `detail` |
| **Background work** | Job idempotency keys (ARCHITECTURE §10.9) | Re-enqueue returns the existing `job_id` |

The client never retries mutations automatically (ARCHITECTURE §13.2).

### 2.5 Long-running work

- Long-running work returns `202 Accepted` with `{ "job_id": "…", "status": "queued" }` and `Location: /api/v1/jobs/{job_id}`.
  - This covers ingestion, resume parsing, scoring, payroll calculation, payslip generation, agent runs and imports.
- `GET /jobs/{id}` → `{ id, job_type, status: queued|running|succeeded|failed, subject_type, subject_id, error, created_at, finished_at }`.
  - `error` is a safe summary only.
  - Jobs are tenant-scoped through RLS. Another organisation's job returns 404.
- Polling interval: 2 s for the first 30 s, then every 5 s. Where a domain status exists (document version, agent run), the client may poll that resource instead.

### 2.6 Pagination, filtering and sorting

| Parameter | Rule |
|---|---|
| `page`, `page_size` | Offset pagination. Default 25, maximum 100 (PRD NFR-PERF-05). An out-of-range page returns an empty `items`. |
| `sort` | One whitelisted field, `-` for descending (`sort=-created_at`). Each endpoint documents its allowed fields; the default is `-created_at` unless stated. |
| Filters | Explicit, whitelisted query parameters per endpoint (`status=pending&department_id=…`). Repeat a parameter for multiple values (`status=pending&status=approved`). Unknown parameters return `422`. |
| `q` | Free-text search where listed (directory, candidates, audit). Minimum 2 characters, maximum 100. |
| Date ranges | `from` / `to` (inclusive, `YYYY-MM-DD`). Maximum span 366 days unless stated. |

Cursor pagination is not used. Offset matches DESIGN tables ("Showing 1–25 of 248") and is fast enough at MVP volume.

### 2.7 Errors (RFC 9457 `application/problem+json`)

```
{
  "type": "https://hrflow.app/problems/validation-error",
  "title": "Validation failed",
  "status": 422,
  "detail": "2 fields are invalid.",
  "instance": "/api/v1/leave-requests",
  "request_id": "01JF…",
  "errors": [ { "field": "end_date", "code": "before_start", "message": "End date must be on or after start date." } ]
}
```

| `type` suffix | HTTP | When |
|---|---|---|
| `validation-error` | 422 | Schema or domain-rule failure. `errors[]` lists each field with a stable `code`. |
| `unauthenticated` | 401 | Missing, expired or revoked access token |
| `forbidden` | 403 | Authenticated, in the right organisation, but lacking the permission or scope |
| `privacy-ack-required` | 403 | The current privacy notice is not yet acknowledged (§3.2 step 4) |
| `password-change-required` | 403 | A Super Admin has not yet replaced the bootstrap password; every `/platform/*` route refuses until they do `[API-18]` |
| `not-found` | 404 | Does not exist **or belongs to another organisation** (never 403, so IDs can't be probed) |
| `conflict` | 409 | Stale `version`, invalid state transition, duplicate natural key |
| `payload-too-large` | 413 | Upload over the size limit |
| `unsupported-media-type` | 415 | File type not allowed (checked by content) |
| `rate-limited` | 429 | Includes a `Retry-After` header (seconds) |
| `ai-disabled` | 409 | The AI feature is turned off for the tenant |
| `ai-budget-exceeded` | 403 | The tenant's monthly token budget is exhausted |
| `ai-output-invalid` | 502 | The model output failed validation after one repair attempt |
| `ai-unavailable` | 503 | Primary and fallback providers both failed, or the circuit is open with no fallback. Includes `Retry-After`. |
| `internal-error` | 500 | Generic message only. Details go to logs and Sentry. |

**Rules:**
- Validation messages are written for end users (DESIGN §9).
- Errors never contain stack traces, SQL, provider responses, other users' data or secrets.
- Every response carries `X-Request-ID`. The SPA may send its own ULID, which is accepted if well-formed; otherwise the server generates one.
- **Every AI endpoint has a manual path.** An AI error never blocks the deterministic workflow it assists (PRD principle).

### 2.8 Standard headers

| Header | Direction | Purpose |
|---|---|---|
| `Authorization: Bearer <jwt>` | Request | All endpoints except the public auth endpoints |
| `X-Requested-With: HRFlow` | Request | **Required** on cookie-authenticated auth endpoints (CSRF defence, ARCHITECTURE §7.1) |
| `X-Request-ID` | Both | Correlation |
| `Retry-After` | Response | On 429 and 503 |
| `Cache-Control: no-store` | Response | On every authenticated response (personal data must not be cached by browsers or proxies) |
| `X-AI-Degraded: fallback` | Response | Set when a fallback provider served the request. The UI shows the "AI degraded" notice (DESIGN §9.3). |

---

## 3. Authentication and authorisation

### 3.1 Authentication (ARCHITECTURE §7.1)

- **Access token:** a JWT (HS256, 15 min), returned in the login and refresh response bodies and kept **in memory** by the SPA. It is never put in `localStorage` or URLs.
- **Refresh token:** opaque and rotated, held in an `HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth` cookie. Reusing a rotated token revokes the whole token family.
- **Claims:** `sub`, `org`, `tv`, `iat`, `exp`, `jti`. **Roles are never read from the token.**

### 3.2 Per-request checks (in this order; on every endpoint)

| # | Check | Failure |
|---|---|---|
| 1 | Rate limit (§8) | 429 |
| 2 | JWT signature and expiry | 401 |
| 3 | User active, organisation active, `tv` matches (Redis cache 60 s → DB) | 401 |
| 4 | Privacy notice acknowledged (FR-CMP-01), except on `/auth/*`, `/me` and `/privacy-notice/*` | 403 `privacy-ack-required` |
| 5 | **Tenant context** `SET LOCAL app.org_id` and `app.user_id` from the verified token. RLS applies from here on. | (fails closed: no rows) |
| 6 | **Permission and scope** in the service: `require(permission, scope, target)`. Team scope uses the reporting tree. | 403 or 404 (§2.7) |
| 7 | Field-level response schema chosen by permission | Fields omitted |
| 8 | Audit entry written in the same transaction for sensitive actions (§11.3) | Rolls back with the action |

- **Platform endpoints** (`/platform/*`) require `is_platform_admin` and run with the `hrflow_platform` role, which has no grants on employee tables.
- Org-scoped users calling `/platform/*`, and Super Admins calling tenant endpoints, get `404`.
- **Every endpoint has an automated test** for: no token (401), wrong role (403/404), another tenant's ID (404), and the allowed role (2xx). CI fails if a route is registered without a permission declaration.

### 3.3 Permission naming

`<module>.<resource>.<action>` with an allowed scope set, for example `leave.request.approve: {team, org}`. The role → permission mapping is the PRD §14 matrix, held in a code registry. The tables below show the **effective roles** for readability.

- **Route declarations** `[API-08]`: every route declares its access as one registered permission, `authenticated` (any signed-in user; the service checks the rest) or `public`. The declaration appears in OpenAPI as `x-permission`. A test reads the OpenAPI document and fails if a route has no declaration, names an unknown permission, is `public` but authenticates, or is not `public` but does not.
- **Scope coverage** `[API-08]`: a grant at `org` scope also allows `team` and `own` actions. A grant at `team` does not include `own`, so a manager's own records need an explicit `own` grant. `platform` covers only `platform`.
- **Super Admin** is not stored as a role. It is derived from `users.is_platform_admin` and holds only `platform` permissions.

---

## 4. Endpoint catalogue conventions

Each module table lists: **Method + path · Purpose · Roles (scope) · Notes / PRD ref.** List endpoints support pagination (§2.6) unless marked "small list" (≤ 200 rows, returned whole as `{items}`).

---

## 5. Core module endpoints

### 5.1 Module 1 — Authentication and access

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `POST /auth/login` | Email + password → `{access_token, token_type: "bearer", expires_in}` `[API-10]`; sets the refresh cookie | Public | FR-AUTH-01. Lockout after 5 failures for one email in 15 min, plus a per-IP request limit (FR-AUTH-08, §8). The same generic error for unknown email or wrong password. |
| `POST /auth/refresh` | Rotate the refresh cookie → new access token (same body as login) | Cookie | Requires `X-Requested-With`; checks `Origin` (403 otherwise) |
| `POST /auth/logout` | Revoke the refresh token family and clear the cookie | Cookie | 204, also when there is no valid session. Same CSRF checks as refresh. |
| `GET /auth/invites/{token}` | Validate an invite token → `{email, organisation_name}` | Public | The token is hashed and compared; 404 if invalid, used or expired, or if the organisation is no longer active. `Cache-Control: no-store`. |
| `POST /auth/invites/accept` | Set a password from an invite and activate the user `{token, password}` → 204 | Public | FR-AUTH-04. Password policy is validated server-side (field `password`). A bad link is 422 `{field: "token", code: "invalid_or_expired"}`, as for resets. The user then signs in. Audited. `[API-14]` |
| `POST /auth/password/forgot` | Send a reset email | Public | **Always 202** with an empty body, whether or not the email exists (no account enumeration). Only active users of active organisations get an email; the link is `{APP_BASE_URL}/reset-password#token=…` `[API-13]`. |
| `POST /auth/password/reset` | Set a new password with a reset token `{token, new_password}` → 204 | Public | Bumps `token_version` and revokes every refresh token: all sessions end. An invalid, used or expired link is 422 with `errors[0]` `{field: "token", code: "invalid_or_expired"}` `[API-13]`. |
| `POST /auth/password/change` | Change password `{current_password, new_password}` → 204 | Any | Bumps `token_version` and revokes every refresh token, so this session ends too. A wrong current password is 422 `{field: "current_password", code: "incorrect"}` and is audited. Super Admins use it too; their new password must differ from the current one (422 `same_as_current`), and it ends the forced change of the bootstrap password `[API-17]`. |
| `GET /me` | Current user, organisation summary, roles, **effective permissions**, linked employee ID, privacy acknowledgement status → `{id, email, status, organisation {id, name}, roles[], permissions {key: scopes[]}, employee_id, privacy_notice {notice_version, acknowledged, acknowledged_at}}` | Any | The SPA uses permissions for display only; the server re-checks every call. `employee_id` is null until the employees module (Phase 4). `Cache-Control: no-store`. Also `password_change_required`. For a Super Admin: `organisation` and `privacy_notice` are null, roles are `["super_admin"]`, and `password_change_required` is true until the bootstrap password is changed `[API-17]`. |
| `GET /privacy-notice` | Current privacy notice and version → `{version, body, acknowledged_at}` | Any | FR-CMP-01. `body` is Markdown, rendered with the sanitising renderer. One platform-wide notice, versioned with the code `[API-15]`. |
| `POST /privacy-notice/acknowledge` | Record acknowledgement `{notice_version}` → 204 | Any | Only the current version: an older one is 409 `[API-15]`. Acknowledging again changes nothing. Access to other routes opens at once (the cached session state is cleared). |
| `GET /users` | List users → page of `{id, email, status, roles, last_login_at, created_at, version}` | OA, HR (read) | FR-AUTH-06. Paged (§2.2). `status` filters and may repeat (`invited`, `active`, `deactivated`). `sort`: `created_at` (default `-created_at`), `email`, each with an optional `-`. Unknown parameters are 422 `[API-16]`. |
| `POST /users/invite` | Invite a user `{email, roles[], employee_id?}` → 201 `{id, email, status, roles}` | OA | Sends an invite through the outbox; the link is `{APP_BASE_URL}/accept-invite#token=…`. An email already used by any account, in any organisation, is 409 `[API-14]`. `employee_id` arrives with the employees module (Phase 4). HR invites employees through `POST /employees` (§5.2). Audited with the roles granted. |
| `PATCH /users/{id}/roles` | Replace roles `{roles[], version}` → 200 user | OA | FR-AUTH-06. `version` is the user's `version` from the list; stale is 409 `[API-16]`. Sending the current roles changes nothing. Otherwise bumps `token_version` and takes effect at once (the cached session state is cleared). An Org Admin cannot remove their own `org_admin` role (409). 404 for an unknown user or another organisation's. Audited with old and new roles. |
| `POST /users/{id}/deactivate` · `/reactivate` | Change status → 200 user | OA | FR-AUTH-09. Deactivation ends access at once: it bumps `token_version`, revokes refresh tokens and clears the cached session state. An Org Admin cannot deactivate themselves (409). Reactivation returns a user who never set a password to `invited` `[API-16]`. Repeating either command changes nothing. 404 for an unknown user or another organisation's. Audited. |
| `POST /users/{id}/resend-invite` | New invite token → 202, empty body | OA, HR | The earlier link stops working. 409 if the user has already accepted; 404 for an unknown user or another organisation's. Audited. |

`[FUTURE]` TOTP endpoints (FR-AUTH-12).

### 5.2 Module 2 — Employee and organisation

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /organisation` · `PATCH /organisation` | Profile (name, logo) | Any (read) · OA | |
| `GET /organisation/settings` · `PATCH` | Time zone, working days, attendance thresholds, payroll settings, retention | OA (F), HR (R) | FR-EMP-01, FR-ADM-01. AI settings are separate (§6.1). `PATCH` changes only the fields sent; `retention_days` is replaced whole. Sending the current values changes nothing. `currency` is read-only (INR). A half day shorter than a full day is checked on the combined values (422 `half_day_not_shorter`). Audited with old and new values `[API-19]`. |
| `GET/POST /departments` · `PATCH/DELETE /departments/{id}` | Departments `{name, code}` | Any (read) · OA, HR | FR-EMP-02. Small list, paged, active rows by name. Create 201; delete 204 (soft delete). A name already used by an active row is 409. Delete is blocked (409) while employees are assigned (with the employees module). Audited `[API-20]`. |
| `GET/POST /designations` · `PATCH/DELETE /designations/{id}` | Designations `{title, level}` | Same | Same as departments; `title` is the unique name |
| `GET/POST /locations` · `PATCH/DELETE /locations/{id}` | Locations `{name, city, state_code}` (with `state_code` for PT) | Same | Same as departments. `state_code` must be a current ISO 3166-2:IN code without the `IN-` prefix; `country_code` is read-only (`IN`). |
| `GET /employees` | Directory: `q`, `department_id`, `location_id`, `designation_id`, `status`, `manager_id`; sort `name` (default), `date_of_joining` | Any | FR-EMP-08. Non-sensitive fields only (`EmployeeDirectoryView`), plus `manager_name` on each row `[API-32]`. Employee role sees `active` and `notice` employees only. `[API-25]` |
| `GET /employees/org-chart` | Tree `{items: [{id, name, designation, manager_id}], truncated}` for the organisation, or the subtree from `?root_id=` | Any | FR-EMP-09 `[SHOULD]`. Active and notice employees only, as a flat list the client arranges by `manager_id`; capped at 2,000 nodes. An unknown, inactive or other organisation's root is 404 `[API-31]` |
| `POST /employees` | Create employee (lifecycle `onboarding`) `{employee_code, first_name, last_name?, work_email, phone?, department_id, designation_id, location_id, manager_id?, employment_type, date_of_joining, probation_end_date?, sensitive?, invite?}` → 201 employee | HR | FR-EMP-03, H1. Restricted inputs are encrypted on write. Audited. Writes `employee_job_history` (`joining`). A code or work email already used in the organisation is 409; an unusable department, designation, location or manager is 422 `not_found`. `invite: true` creates a login with the Employee role in the same transaction; an email with a login anywhere is 409 and nothing is created `[API-22]`. `sensitive` takes the same fields as `PATCH /employees/{id}/sensitive` and is not echoed back `[API-23]`. |
| `GET /employees/{id}` | Employee profile, shaped by role; `view` is `hr`, `self`, `profile` or `directory` | HR, OA (R), MG (T), EM (O), others (directory view) | FR-EMP-06. HR: every field and Restricted field hints. The employee: their profile and their own hints. OA, and managers for their reporting tree: job and personal fields. Others: directory fields; for the Employee role, onboarding and exited employees are 404 `[API-24]`. |
| `PATCH /employees/{id}` | Update job or personal fields `{version, first_name?, last_name?, phone?, probation_end_date?, department_id?, designation_id?, location_id?, manager_id?, employment_type?, emergency_contact?, change_reason?, effective_from?}` → 200, the caller's view of the employee (as `GET /employees/{id}`) | HR. EM (O): `phone` and `emergency_contact` only `[API-28]` | Job attribute changes write `employee_job_history` with `change_reason` (`transfer`, `promotion`, `manager_change`, `correction`) effective on `effective_from`. Manager changes are checked for cycles (FR-EMP-05): 422 `own_manager` or `cycle`. Stale `version` or an exited employee is 409. Audited with old and new values `[API-27]`. |
| `POST /employees/{id}/status` | Lifecycle transition `{status: active|notice|exited, exit_date?, exit_reason?, version}` → 200, the caller's view of the employee | HR | FR-EMP-04, H1. Only valid transitions are allowed (others 409). Exiting deactivates the user in the same transaction. Asking for the current status changes nothing. Audited `[API-29]`. |
| `POST /employees/{id}/sensitive/{field}/reveal` | Return one Restricted value in plain text | HR, EM (O) | **`Cache-Control: no-store`**. `field` ∈ `pan, uan, esi_number, bank_account, bank_ifsc, date_of_birth, gender, personal_address, emergency_contact`. Returns `{field, value}`; `value` is a string, or an object for `emergency_contact`. Audited as `employees.sensitive.reveal` with the field name only. Rate-limited (§8). An empty field is 404. `[API-02]` `[API-26]` |
| `PATCH /employees/{id}/sensitive` | Set Restricted fields directly `{date_of_birth?, gender?, personal_address?, emergency_contact? {name, relation, phone}, pan?, uan?, esi_number?, bank_account?, bank_ifsc?}` → `{pan_hint, uan_hint, esi_hint, bank_account_hint, recorded[]}` | HR | Audited with "changed" markers only. Fields left out keep their value; `null` clears one. Never returns the values `[API-23]`. |
| `GET /employees/{id}/job-history` | Job history, newest first: `page`, `page_size` → `Page[{id, effective_from, department_id, designation_id, location_id, manager_id, employment_type, change_reason, recorded_by, created_at}]` | HR, OA (R), MG (T) | Others 403; another organisation's or an unknown employee 404 `[API-30]` |
| `GET /employees/{id}/documents` · `POST` (multipart) | List and upload employee documents `{category, title, visibility, expires_on?}` | HR (F), EM (O, `hr_and_employee` only, read) | FR-EMP-10 |
| `DELETE /employees/{id}/documents/{doc_id}` | Soft delete | HR | |
| `POST /change-requests` | Employee requests a bank, statutory or personal change `{field_group, values}` | EM (O) | FR-EMP-07. Values are encrypted on receipt and never echoed back in full. |
| `GET /change-requests` | List: `status`, `employee_id` | HR (org), EM (O) | |
| `POST /change-requests/{id}/approve` · `/reject` · `/cancel` | Decide `{version, comment?}` | HR (approve, reject; H16). EM (O, cancel while pending) | Approval applies the values to `employee_sensitive` in the same transaction. Audited. |
| `POST /employees/import` (multipart CSV) | **Dry run**: validate and return per-row errors plus a preview token | HR | FR-EMP-11 `[SHOULD]`. Up to 500 rows. |
| `POST /employees/import/{preview_id}/commit` | Commit a validated preview | HR | 202 + job. All rows or none. |

### 5.3 Module 3 — Attendance and leave

**Attendance**

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /me/attendance/today` | Open session, today's status and worked minutes | Any with an employee record | |
| `POST /me/attendance/check-in` · `/check-out` | Punch in or out (server time) | Same | FR-ATT-01. Check-in with an open session returns 409. Check-out with none returns 409. |
| `GET /attendance/days` | Daily status: `employee_id`, `from`, `to`, `status` | HR (org), OA (R), MG (T), EM (O) | FR-ATT-02. A team view for a single date is `?date=`. |
| `GET /attendance/summaries` | Monthly summaries: `month`, `employee_id`, `department_id` | HR, OA (R), MG (T), EM (O) | FR-ATT-04 |
| `POST /regularisations` | Request a correction `{work_date, check_in_at, check_out_at, reason}` | EM (O) | FR-ATT-03. Blocked (409) if the month is locked. |
| `GET /regularisations` | List: `status`, `employee_id` | HR, MG (T), EM (O) | |
| `POST /regularisations/{id}/approve` · `/reject` · `/cancel` | Decide `{version, comment?}` | MG (T), HR (approve, reject; H4). EM (O, cancel) | Approval recomputes the attendance day |
| `GET/POST /holidays` · `PATCH/DELETE /holidays/{id}` | Holiday calendar: `year`, `location_id` | Any (read) · HR | FR-ATT-05. Small list. |

**Leave**

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET/POST /leave-types` · `PATCH/DELETE /leave-types/{id}` | Leave types | Any (read) · HR | FR-LV-01. Small list. |
| `GET/POST /leave-policies` · `GET/PATCH /leave-policies/{id}` | Policies, with nested `items[]` per leave type | Any (read) · HR | FR-LV-02 |
| `POST /employees/{id}/leave-policy` | Assign a policy `{leave_policy_id}` | HR | Audited |
| `GET /me/leave-balances` · `GET /leave-balances?employee_id=` | Balances per type for the leave year (computed from the ledger) | Any (O) · HR, MG (T) | FR-LV-03 |
| `GET /leave-balances/{employee_id}/ledger` | Ledger entries: `leave_type_id`, `from`, `to` | HR, EM (O) | Explains every balance change |
| `POST /leave-requests/preview` | Calculate days, check balance, overlap and rules **without saving** `{leave_type_id, start_date, end_date, start_half, end_half}` → `{days, balance_after, warnings[], errors[]}` | Any (O) | Powers the live form (DESIGN). Deterministic. |
| `POST /leave-requests` | Apply | Any (O) | FR-LV-04. The server recomputes everything; the client's `days` is ignored. Overlap returns 409. |
| `GET /leave-requests` | List: `status`, `employee_id`, `from`, `to`, `leave_type_id` | HR (org), MG (T), EM (O) | |
| `GET /leave-requests/{id}` | Detail | Same | |
| `POST /leave-requests/{id}/approve` · `/reject` | Decide `{version, comment}` (comment required to reject) | MG (T), HR (fallback; H3) | FR-LV-05. Approval writes a `debit` ledger entry in the same transaction. A manager cannot approve their own request. |
| `POST /leave-requests/{id}/cancel` | Cancel `{version}` | EM (O) before the start date. HR any time. | Writes a `reversal` entry if it was approved |
| `POST /leave-adjustments` | Manual ledger adjustment `{employee_id, leave_type_id, days, reason}` | HR | FR-LV-07, H5. Reason required. Audited. |
| `GET /leave-requests/team-calendar` | Approved and pending leave for the team: `from`, `to` | MG (T), HR | Manager home widget and decision brief input |

### 5.4 Module 4 — Recruitment and ATS

`[API-01]` Job openings live at `/job-openings` (not `/jobs`), because `/jobs/{id}` is the background-job resource (§2.5).

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /job-openings` · `POST` | List (`status`, `department_id`) · create | HR, RC (F), OA (R), MG (R, own department) | FR-ATS-01 |
| `GET/PATCH /job-openings/{id}` | Detail · edit `{…, version}` | Same | |
| `POST /job-openings/{id}/criteria` | Replace the criteria list `{criteria: [{kind, description, weight}]}` | HR, RC | Increments `criteria_version`. Existing scores are shown as stale. |
| `POST /job-openings/{id}/status` | `{status: open|on_hold|closed, version}` | HR, RC | |
| `GET /candidates` · `POST` (multipart: fields + resume) | List (`q`, `source`) · create | HR, RC (F), OA (R) | FR-ATS-02. Duplicate email returns 409 with the existing candidate ID. |
| `GET/PATCH /candidates/{id}` | Detail · edit | Same | |
| `POST /candidates/{id}/resume` (multipart) | Upload a new resume | HR, RC | Triggers parsing if AI is enabled (§6.3) |
| `GET /applications` | Pipeline for a job: `job_opening_id` (required), `stage`; sort `-score`, `-stage_changed_at` | HR, RC, OA (R), MG (R, own department) | FR-ATS-03. Includes the latest score summary and stale flag. |
| `POST /applications` | Attach a candidate to a job `{candidate_id, job_opening_id}` | HR, RC | |
| `GET /applications/{id}` | Detail with stage history, interviews, latest score | Same | |
| `POST /applications/{id}/stage` | Move stage `{to_stage, reason?, version}` (reason required for `rejected`) | HR, RC (H8) | **Always a human call**. No AI path moves stages (FR-AIR-05). Audited. |
| `POST /applications/{id}/convert` | Create an employee from a hired application (prefilled `POST /employees`) | HR | Requires stage `hired`. Returns the new employee. |
| `GET /interviews` · `POST /applications/{id}/interviews` | List (`from`, `to`, `interviewer=me`) · schedule `{scheduled_at, mode, interviewer_employee_ids[]}` | HR, RC (F); MG, EM (assigned, read) | FR-ATS-04 |
| `PATCH /interviews/{id}` | Reschedule or cancel | HR, RC | |
| `POST /interviews/{id}/feedback` | Submit own feedback `{criterion_ratings[], recommendation, notes}` | Assigned interviewer | One per interviewer; editable until the application leaves `interview` |

### 5.5 Module 5 — Payroll and compensation (deterministic; no AI endpoints)

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET/POST /salary-components` · `PATCH/DELETE /salary-components/{id}` | Components | HR | FR-PAY-01. Small list. |
| `GET/POST /salary-structures` · `GET/PATCH /salary-structures/{id}` | Structures with nested `components[]` | HR | Validated for circular dependencies |
| `GET /employees/{id}/salary-assignments` | Assignment history (CTC as hint `"₹ ••••"` until revealed) | HR | |
| `POST /employees/{id}/salary-assignments` | New effective-dated assignment `{salary_structure_id, annual_ctc, effective_from, change_reason}` | HR | FR-PAY-02, H7. Closes the previous assignment. Overlap returns 409. Audited. |
| `POST /employees/{id}/salary-assignments/{aid}/reveal` | Return the CTC value | HR | Audited |
| `POST /salary-structures/{id}/preview` | Break down a sample CTC `{annual_ctc}` → components | HR | No persistence; for checking a structure |
| `GET /statutory-rules` · `POST` · `PATCH /statutory-rules/{id}` | PF, ESI, PT rules (effective-dated) | HR | FR-PAY-03. Overlap returns 409. `source_reference` required. |
| `GET /payroll-runs` · `POST` | List · create a draft run `{period_month}` | HR | One per month (409 on duplicate) |
| `GET /payroll-runs/{id}` | Run detail with totals, status, exception count | HR | |
| `POST /payroll-runs/{id}/calculate` | Compute or recompute the draft | HR | 202 + job (`run_payroll`). Allowed in `draft` and `under_review`. Requires the month's attendance to be summarised. |
| `GET /payroll-runs/{id}/results` | Per-employee results: `has_exceptions`, `department_id`, `q` | HR | FR-PAY-06. Exceptions first. |
| `GET /payroll-runs/{id}/results/{result_id}` | Component lines with calculation basis | HR | |
| `POST /payroll-runs/{id}/adjustments` · `DELETE …/adjustments/{adj_id}` | Manual TDS and corrections `{employee_id, adjustment_type, amount, reason}` | HR | FR-PAY-05. Draft or review only. Marks the run for recalculation. |
| `POST /payroll-runs/{id}/submit-review` | `draft → under_review` `{version}` | HR | Blocked while exceptions are unresolved, unless each is acknowledged `{acknowledged_exceptions[]}` |
| `POST /payroll-runs/{id}/approve` | `under_review → approved` `{version}` | HR (H6) | Locks the month's attendance summaries. Audited. |
| `POST /payroll-runs/{id}/lock` | `approved → locked` `{version}` | HR (H6) | FR-PAY-07. Immutable from here on. 202 + job (`generate_payslips`). Audited. |
| `POST /payroll-runs/{id}/publish` | Make payslips visible to employees and notify them | HR | |
| `GET /payroll-runs/{id}/register.csv` | Payroll register export | HR | FR-PAY-10 `[SHOULD]`. Locked runs only. Audited. |
| `GET /me/payslips` | Own published payslips (period, net pay) | Any (O) | FR-PAY-08 |
| `GET /payslips/{result_id}/download` | 302 to a 5-minute signed URL for the PDF | HR, EM (O, published only) | Audited for HR access |

### 5.6 Module 6 — Performance and OKR

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /objectives` · `POST` | List (`owner_employee_id`, `period`, `status`) · create with nested `key_results[]` (1–5) | EM (O), MG (T), HR/OA (R) | FR-PERF-01. Visibility (`private`, `team`, `organisation`) is enforced server-side. |
| `GET/PATCH/DELETE /objectives/{id}` | Detail · edit · cancel | Owner, MG (T) | |
| `POST /key-results/{id}/check-ins` | Progress update `{value, comment?}` | Owner, MG (T) | FR-PERF-02. Append-only. |
| `GET /key-results/{id}/check-ins` | History | Same as objective visibility | |
| `GET /review-cycles` · `POST` · `PATCH /review-cycles/{id}` | Configure cycles | HR | FR-PERF-03 |
| `POST /review-cycles/{id}/activate` · `/close` | Activate (creates a review per active employee) · close | HR | |
| `GET /reviews` | List: `review_cycle_id`, `status`, `employee_id` | HR (R), MG (T), EM (O) | |
| `GET /reviews/{id}` | Detail | Reviewee, reviewer, HR | |
| `PATCH /reviews/{id}/self` | Save self-assessment draft `{self_assessment, version}` | Reviewee | |
| `POST /reviews/{id}/self/submit` | Submit self-assessment | Reviewee | |
| `PATCH /reviews/{id}/manager` | Save manager assessment and rating `{manager_assessment, rating, used_ai_draft, version}` | Reviewer (MG T) | FR-PERF-04, H10. **The rating is always set by the reviewer.** |
| `POST /reviews/{id}/manager/submit` · `/share` | Submit · share with the employee | Reviewer | |
| `POST /reviews/{id}/acknowledge` | Employee acknowledges | Reviewee | |

### 5.7 Module 7 — Projects, tasks and timesheets

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /projects` · `POST` | List (`status`, `member=me`) · create | MG (F), HR/OA (R), EM (assigned, read) | FR-PRJ-01 |
| `GET/PATCH /projects/{id}` | Detail · edit | MG (project manager), HR/OA (R) | |
| `POST /projects/{id}/members` · `DELETE /projects/{id}/members/{employee_id}` | Manage members | Project manager | |
| `GET /tasks` · `POST /projects/{id}/tasks` | List (`project_id`, `assignee=me`, `status`, `due_before`) · create | MG (F), EM (assigned) | FR-PRJ-02 |
| `PATCH /tasks/{id}` | Edit; assignees may change `status` only | MG, assignee | |
| `GET /me/timesheets/{week_start}` | Own week (created as a draft on first read) | Any (O) | FR-PRJ-03 |
| `POST /timesheets/{id}/entries` | Replace the week's entries `{entries: [{project_id, task_id?, work_date, hours}], version}` | Owner (draft or rejected only) | Validates ≤ 24 h a day and project membership |
| `POST /timesheets/{id}/submit` | Submit `{version}` | Owner | |
| `GET /timesheets` | List: `status`, `employee_id`, `week_start` | MG (T), HR (R) | |
| `POST /timesheets/{id}/approve` · `/reject` | Decide `{version, comment?}` | MG (T) | |
| `GET /projects/{id}/hours` | Hours by member and task | Project manager, HR | FR-PRJ-04 |

### 5.8 Module 8 — Learning and development

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /courses` · `POST` · `PATCH/DELETE /courses/{id}` | Catalogue (with `skill_ids[]`) | Any (read) · HR | FR-LND-01 |
| `GET /course-assignments` · `POST` | List (`employee_id`, `status`) · assign `{course_id, employee_ids[], due_on?}` | HR (org), MG (T), EM (O, read) | FR-LND-02, H12. `source` is set by the server, never by the client. |
| `POST /course-assignments/{id}/complete` | Mark completed | Assignee | FR-LND-03 |
| `POST /course-assignments/{id}/cancel` | Cancel | HR, MG (T) | |

---

## 6. AI module endpoints

**Common rules for every AI endpoint:**
1. The feature toggle and budget are checked **before** any provider call (`409 ai-disabled`, `403 ai-budget-exceeded`).
2. Inputs pass through the feature's **allow-list context builder**. Restricted fields are never decrypted for AI (§11.2).
3. Outputs are validated (schema plus semantic checks) before they are stored or returned (ARCHITECTURE §10.7).
4. Responses include `ai` provenance (§2.2), and the `X-AI-Degraded` header when a fallback served the request.
5. **AI output is a draft or advice.** None of these endpoints writes domain data other than its own artefacts.

### 6.1 Module 9 — LLM integration (administration)

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /admin/ai-settings` · `PATCH` | Master switch, feature toggles, monthly token budget, debug logging window `{llm_debug_logging_until}` (max 7 days ahead) | OA (F), HR (R) | FR-LLM-07. Changes are audited. |
| `GET /admin/ai-usage` | Usage this month: tokens, estimated cost, calls by feature and outcome, budget % | OA, HR (R) | FR-LLM-09 `[SHOULD]`. Aggregated from `llm_call_logs`. |
| `GET /admin/llm-calls` | Call log metadata: `feature`, `outcome`, `from`, `to` | OA | Metadata only. Debug bodies are never returned through the API; they exist for direct inspection by the owner during development only. |

There are **no endpoints that accept a model name, prompt or provider from the client.** Routing is server configuration (ARCHITECTURE §10.2).

### 6.2 Module 10 — HR Copilot and RAG

**Policy documents**

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /policy-documents` | List with current version status: `category`, `audience` | OA, HR (all). Others: only audiences they may read (titles only) | FR-RAG-01 |
| `POST /policy-documents` (multipart: file + `{title, category, audience, effective_date?}`) | Upload → creates version 1 (`queued`) | OA, HR | **202** + `{document_id, version_id, job_id}`. PDF, DOCX, MD, TXT; ≤ 20 MB; type checked by content. |
| `POST /policy-documents/{id}/versions` (multipart) | Replace with a new version | OA, HR | 202. The previous version stays active until the new one is `ready`. |
| `GET /policy-documents/{id}` | Detail with version list | OA, HR | |
| `GET /policy-documents/{id}/versions/{vid}/status` | **Ingestion status** `{status: queued|processing|ready|failed|superseded, failure_reason?, page_count, chunk_count, processed_at}` | OA, HR | Polled by the UI (§2.5) |
| `POST /policy-documents/{id}/versions/{vid}/retry` | Re-enqueue a failed ingestion | OA, HR | Idempotent on `version_id` |
| `PATCH /policy-documents/{id}` | Title, category, **audience**, effective date | OA, HR | An audience change takes effect on the next retrieval (no re-index) |
| `DELETE /policy-documents/{id}` | Soft delete; chunks deleted | OA, HR | Old answers keep their citation snapshots |
| `GET /policy-documents/{id}/download` | 302 to a signed URL | Readers allowed by audience | Used by citation links |

**Copilot**

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /copilot/conversations` · `POST` | Own conversations · start one | Any (O only; RLS user policy) | FR-RAG-08 |
| `GET /copilot/conversations/{id}` | Messages with citations | Owner | |
| `DELETE /copilot/conversations/{id}` | Delete | Owner | |
| `POST /copilot/conversations/{id}/messages` | **Ask a question → SSE stream** `{content}` (≤ 2,000 characters) | Owner | §7.2. Rate-limited (§8). |
| `POST /copilot/messages/{id}/feedback` | `{rating: 1|-1, comment?, reported_incorrect_source?}` | Owner | FR-RAG-06 |

### 6.3 Module 11 — AI recruitment intelligence

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `POST /candidates/{id}/parse` | Parse the current resume | HR, RC | 202 + job (`parse_resume`). Cached by file hash + prompt version. |
| `GET /candidates/{id}/parsed-resume` | Extracted and corrected data with status | HR, RC | FR-AIR-01 |
| `PATCH /candidates/{id}/parsed-resume` | Save the recruiter's corrections `{corrected}` | HR, RC | Corrected data is used for scoring |
| `POST /job-openings/{id}/screening` | Score applications `{application_ids[]?}` (default: all unscored or stale in `applied`/`screening`) | HR, RC | FR-AIR-03. 202 + job. Maximum 50 per request. |
| `GET /applications/{id}/score` | Latest score: per-criterion judgement, evidence quotes, explanation, provenance, stale flag | HR, RC | FR-AIR-08 |
| `POST /applications/{id}/score/criteria/{criterion_id}/override` | Recruiter override `{judgement, reason}` | HR, RC | Audited |
| `POST /job-openings/draft-description` | JD draft `{title, level, department_id, criteria[]}` → `{draft}` | HR, RC | FR-AIR-06 `[SHOULD]`. Synchronous (≤ 30 s). Not saved until the user edits and saves the job. |
| `POST /applications/{id}/interview-questions` | Questions from criteria and identified gaps | HR, RC | FR-AIR-07 `[SHOULD]`. Synchronous, cached by input hash. |

Ranking order (`sort=-score` on `GET /applications`) is **advisory**. There is no endpoint that rejects or advances candidates by score.

### 6.4 Module 12 — Multi-agent HR system (onboarding)

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `POST /agent-runs` | Start onboarding `{workflow: "onboarding", subject_type: "application", subject_id}` | HR (H13) | FR-AGT-01. **202** + `{run_id, job_id}`. One active run per subject (409 with the existing `run_id`). |
| `GET /agent-runs` | List: `status`, `workflow` | HR | |
| `GET /agent-runs/{id}` | Run status, counters, errors | HR | |
| `GET /agent-runs/{id}/steps` | Timeline steps (masked details): `?after_step=` | HR | FR-AGT-06. Polling fallback for the stream. |
| `GET /agent-runs/{id}/events` | **SSE stream** of run updates | HR | §7.3 |
| `GET /agent-runs/{id}/actions` | Proposed actions with payload, rationale, sources, status | HR | FR-AGT-03 |
| `POST /agent-runs/{id}/actions/{aid}/approve` | Approve as proposed `{version}` | HR (H13/H14) | FR-AGT-04 |
| `POST /agent-runs/{id}/actions/{aid}/edit` | Approve with an edited payload `{edited_payload, version}` | HR | `edited_payload` is validated against the action type's schema and the editor's permissions |
| `POST /agent-runs/{id}/actions/{aid}/reject` | Reject `{reason, version}` | HR | |
| `POST /agent-runs/{id}/cancel` | Cancel `{version}` | HR | Allowed in `running` or `waiting_for_approval`. Executed actions are not undone. |
| `POST /agent-runs/{id}/retry` | Retry a `failed` run from its last checkpoint | HR | 202. Already executed actions are skipped (§7.8). |

**Execution trigger:** when the last pending action is decided, the server enqueues `resume_agent_run` once, using a conditional status update from `waiting_for_approval` to `executing`. The client never calls an "execute" endpoint.

### 6.5 Module 13 — Predictive workforce intelligence

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /insights/attrition` | Latest score per employee: `band`, `department_id`; sort `-band` | OA, HR | FR-PRED-01/03. **Each call is audited** (`insight.attrition.list`). |
| `GET /insights/attrition/{employee_id}` | Band, confidence, top factors in plain language, model version, `scored_at`, model card link | OA, HR | FR-PRED-04. Audited (`insight.attrition.view`). |
| `GET /insights/attrition/summary` | Counts per band by department or team | OA, HR (org), MG (Ag, T) | Groups smaller than 5 are suppressed (`"suppressed": true`) |
| `GET /insights/models/attrition` | Active model version: metrics, features, training data note, model card | OA, HR | FR-PRED-06 |

There is no endpoint that writes employment data based on a score. Scoring runs only in the weekly worker job.

### 6.6 Module 14 — AI performance and skills intelligence

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `POST /reviews/{id}/draft` | AI review draft from OKRs and check-ins → `{summary, strengths, development_areas}` | Reviewer (MG T) | FR-SKL-05, H10. Synchronous. **The schema has no rating field.** Saved as an `ai_outputs` row; inserting text into the review is a normal `PATCH` with `used_ai_draft: true`. |
| `GET/POST /skills` · `PATCH/DELETE /skills/{id}` | Taxonomy with synonyms | Any (read) · HR | FR-SKL-01 |
| `GET /designations/{id}/skill-requirements` · `POST` (replace list) | Role profile `{requirements: [{skill_id, required_level}]}` | Any (read) · HR | FR-SKL-03 |
| `GET /employees/{id}/skills` | Skills with status (suggested, confirmed, rejected) | EM (O), MG (T), HR | |
| `POST /employees/{id}/skills` | Add a skill manually `{skill_id, level}` | EM (O), MG (T), HR | |
| `POST /employees/{id}/skills/extract` | AI extraction from the parsed resume or a pasted text `{source: "resume"|"text", text?}` (≤ 10,000 characters) | EM (O), HR | FR-SKL-02. Creates `suggested` rows only. |
| `POST /employee-skills/{id}/confirm` · `/reject` | Decide a suggestion `{level?}` | EM (O), MG (T), HR (H11) | |
| `GET /employees/{id}/skill-gap` | Gap against the designation's profile (computed in code) | EM (O), MG (T), HR | FR-SKL-03 |
| `GET /employees/{id}/course-recommendations` | Courses covering gap skills (deterministic match; optional AI rationale) | EM (O), MG (T), HR | FR-SKL-04. Assignment stays a human call (§5.8). |

### 6.7 Module 15 — AI workflow automation and decision support

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /automation-rules` · `POST` · `PATCH/DELETE /automation-rules/{id}` | Rules (trigger type, threshold, action, target role) | OA, HR | FR-AUTO-01. Only the fixed trigger and action types are accepted. |
| `GET /automation-rules/{id}/executions` | Recent firings: `from`, `to`, `outcome` | OA, HR | FR-AUTO-02 |
| `POST /leave-requests/{id}/decision-brief` | AI brief for an approver: team coverage, overlapping leave, deadlines → `{summary, facts[], considerations[]}` | MG (T, approver of the request), HR | FR-AUTO-03. **No recommendation field.** Cached per request version. Facts are computed in code and passed to the model. |

---

## 7. Streaming, uploads and asynchronous status

### 7.1 SSE transport rules `[API-03]`

- **Transport:** `text/event-stream`, consumed with `fetch()` streaming in the SPA, **not** `EventSource`.
  - `EventSource` cannot send an `Authorization` header and only supports `GET`.
  - The alternative would put the token in the URL, where it leaks into logs. **Tokens are never put in URLs.**
- **Headers:** `Cache-Control: no-store`, `X-Accel-Buffering: no`. Caddy is configured to not buffer `/api/v1/copilot/*` and `/api/v1/agent-runs/*/events`.
- **Event format:** each event has `event:` (type), `id:` (sequence number) and `data:` (one JSON object).
- **Keep-alive:** a comment line every 15 s.
- **Timeouts:** idle timeout 60 s with no events. Copilot streams have a hard maximum of 90 s.
- **Ordering:** errors **after** the stream has started arrive as an `error` event, not an HTTP status. Errors **before** the stream starts (auth, validation, rate limit, disabled, budget) are normal problem+json responses.

### 7.2 Copilot answer stream — `POST /copilot/conversations/{id}/messages`

| Event | `data` | When |
|---|---|---|
| `message` | `{user_message_id, assistant_message_id}` | First, after the user message is saved |
| `status` | `{stage: "routing"|"searching"|"reading"|"writing"}` | Progress for the UI (DESIGN §7.1) |
| `fact` | `{tool, label, value}` | Deterministic tool results (for example a leave balance), rendered separately from generated text |
| `sources` | `[{marker, document_title, section_path, page_start}]` | After retrieval, before generation |
| `token` | `{text}` | Generated text deltas |
| `citations` | `[{marker, chunk_id, document_id, version_id, document_title, section_path, page_start, excerpt, url}]` | After the stream ends and **server-side citation validation** has run. This is the authoritative list; markers missing from it are removed from the final text. |
| `replace` | `{content, reason: "invalid_citations"|"not_found"}` | When validation replaces the streamed text (no valid citations), so the UI swaps it for the not-found state |
| `done` | `{status: "complete"|"not_found", usage: {input_tokens, output_tokens}, degraded: bool}` | Last event on success |
| `error` | `{type, title, retryable: bool}` | Failure after start (same `type` values as §2.7) |

**Behaviour:**
- **Not found:** if retrieval finds no relevant passages for a policy question, the server sends `status` → `replace` (fixed not-found text) → `done` **without calling the generator** (PRD FR-RAG-05).
- **Client disconnect:** generation is cancelled, and the assistant message is saved with `status: stopped` and the text received so far, with no citations. A "Stop" button simply aborts the fetch.
- **No automatic retry** once the stream has started (§9.5). The user can ask again.
- **Reconnect:** there is no stream resumption. After a dropped connection the client reloads the conversation with `GET /copilot/conversations/{id}`.

### 7.3 Agent run stream — `GET /agent-runs/{id}/events`

| Event | `data` |
|---|---|
| `run` | `{status, node_count, tool_call_count}`, sent first and on every status change |
| `step` | `{step_index, node, kind, status, summary, started_at, finished_at}` (masked; no payloads) |
| `actions` | `{pending_count}` when proposals are ready (status `waiting_for_approval`) |
| `done` | `{status}` when the run ends (`completed`, `completed_with_rejections`, `failed`, `cancelled`) |

- **Source:** the stream reads `agent_runs` and `agent_run_steps` (the database is the source of truth). The worker writes the steps.
- **Resumption:** `Last-Event-ID` resumes after that step index.
- **Fallback:** if streaming isn't available, the UI polls `GET /agent-runs/{id}/steps?after_step=n` every 2 s.
- The stream closes after `done`, or after 10 minutes, after which the client polls.

### 7.4 Uploads

| Purpose | Endpoint | Types (checked by content) | Max size |
|---|---|---|---|
| Policy document | `POST /policy-documents`, `…/versions` | PDF, DOCX, MD, TXT | 20 MB |
| Resume | `POST /candidates`, `/candidates/{id}/resume` | PDF, DOCX | 5 MB |
| Employee document | `POST /employees/{id}/documents` | PDF, PNG, JPEG | 10 MB |
| Course material | `POST /courses` (optional file) | PDF | 20 MB |
| Logo | `PATCH /organisation` (multipart) | PNG, JPEG, SVG (sanitised) | 1 MB |
| Employee import | `POST /employees/import` | CSV (UTF-8) | 2 MB / 500 rows |

**Rules:**
- Uploads are stored under tenant-prefixed random keys. The response never contains storage keys.
- Downloads always go through an authorised endpoint, which issues a **302 to a 5-minute signed URL** with `Content-Disposition: attachment`.
- Parsing happens only in the worker.

### 7.5 Asynchronous status

| Work | Start | Status resource |
|---|---|---|
| Document ingestion | Upload / retry | `GET /policy-documents/{id}/versions/{vid}/status` |
| Resume parsing | `POST /candidates/{id}/parse` (or on upload) | `GET /candidates/{id}/parsed-resume` (`status`) |
| Screening | `POST /job-openings/{id}/screening` | `GET /jobs/{job_id}` |
| Payroll calculation, payslips | `/calculate`, `/lock` | `GET /payroll-runs/{id}` + `GET /jobs/{job_id}` |
| Agent run | `POST /agent-runs` | `GET /agent-runs/{id}`, `/events`, `/steps` |
| Employee import | `/import/{preview_id}/commit` | `GET /jobs/{job_id}` |

### 7.6 Approvals inbox

| Method + path | Purpose | Roles |
|---|---|---|
| `GET /approvals` | Unified pending items for the caller: leave, regularisation, timesheet, change request, payroll review, agent action. Filters: `type`. Each item has `{type, id, requester, summary, source: "human"|"agent", created_at, link_path}`. | MG, HR (scoped) |
| `GET /approvals/count` | Badge count by type | Same |

Decisions use each item's own command endpoint. The inbox is read-only (from the view `v_pending_approvals`, DATABASE §7).

### 7.7 Agent action decision rules

- **Allowed transitions:**
  - `pending → approved | edited | rejected`;
  - `approved | edited → executed | failed`, set by the worker only.
- **Repeated or conflicting decisions:**
  - Repeating the same decision returns 200 with no change.
  - A different decision on an action that has already been decided returns 409.
  - Any decision after the run is `cancelled` returns 409.
- **Who executes:** execution runs **as the deciding HR user**, with their permissions re-checked at execution time. If that user has since lost the permission, the action becomes `failed` with `execution_error: "permission_revoked"`.

### 7.8 No duplicate agent actions

| Risk | Guard |
|---|---|
| Two runs for the same hire | One active run per `(subject_type, subject_id)`. The service checks this, backed by a partial unique index on `agent_runs` (DATABASE.md v0.3, `[API-04]`). |
| Graph node retried after a crash | Nodes only write run state and proposals. Proposals are upserted by `(agent_run_id, proposal_key)` (unique in DATABASE.md), so a re-run node replaces rather than duplicates. |
| Resume job enqueued twice | The job key is `run_id`, and the conditional status claim `waiting_for_approval → executing` lets only one worker proceed |
| Action executed twice | The worker claims each action with a conditional update (`status IN (approved, edited) AND executed_at IS NULL`). The domain write, `executed_at` and the audit entry are committed **in one transaction**. A retry skips executed actions. |
| Duplicate email | `send_email` inserts into `email_outbox` in that same transaction, so there is exactly one outbox row per action. The SMTP sender is at-least-once (§9.4). |
| Duplicate employee | `create_employee` checks `work_email` and `employee_code` uniqueness. A conflict fails the action instead of creating a second record. |

---

## 8. Rate limiting

Limits are fixed windows in Redis, keyed by user (authenticated) or IP (public). Exceeding a limit returns `429` + `Retry-After`. The values are `[ASSUMPTION]` starting points, held in code configuration.

- Emails and IP addresses are hashed before they become Redis keys.
- Per-user limits run once the token's signature has been verified, because the user ID comes from the token.
- The login lockout counts failures for an email whether or not an account exists, so it reveals nothing about which emails are registered. A locked email gets `429` + `Retry-After` even with the right password.

| Scope | Limit |
|---|---|
| `POST /auth/login` | 5 failures per email in 15 min → 15-minute lockout. 20 requests per IP per minute. |
| `/auth/password/forgot`, `/auth/password/reset`, `/auth/invites/*` | 5 per IP per 15 min (shared); 3 per email per hour where the request names an email `[API-13]` |
| `/auth/refresh` | 30 per user per minute |
| Default (authenticated) | 300 per user per minute |
| Copilot messages | 20 per user per minute and 200 per user per day |
| Synchronous AI drafts (JD, questions, review draft, brief, skills extraction) | 10 per user per minute |
| Screening and parse triggers | 10 per user per minute (each request ≤ 50 applications) |
| Agent run start | 5 per user per hour |
| Sensitive reveal | 30 per user per hour (also audited) |
| Uploads | 30 per user per hour |
| Exports (CSV) | 10 per user per hour |

**Further limits:**
- **Tenant budget:** AI calls are also bounded by the tenant's monthly token budget (FR-LLM-07). This is independent of request rate.
- **Concurrency:** at most 2 open SSE streams per user. A third returns 429.

---

## 9. External APIs

### 9.1 Provider layer (applies to every LLM call)

| Concern | Rule |
|---|---|
| Access | Only through the internal `LLMClient` (ARCHITECTURE §10.2). Feature code never imports provider SDKs. |
| Credentials | `ANTHROPIC_API_KEY` and `GEMINI_API_KEY` exist only in the API and worker containers. They are never returned, logged or sent to the browser. |
| Routing | Per feature key: primary provider/model and fallback provider/model, set in code configuration and overridable by environment. **Model IDs appear only there.** |
| Data sent | Allow-listed fields only. **No Restricted data** (FR-LLM-08). Resume scoring is blind (identity removed). Untrusted text goes in delimited data blocks. |
| Logging | One `llm_call_logs` row per call (metadata only). Bodies are stored only while the tenant's debug window is on (7-day purge). |
| Budget | Redis pre-check before the call; reconciled from actual usage after it |
| Terms | Use paid API tiers whose terms exclude training on API data. `[ASSUMPTION]` Verify current terms before the demo (PRD NFR-PRV-02). |

### 9.2 Anthropic Claude (Messages API)

| Item | Value |
|---|---|
| SDK | Official `anthropic` Python SDK |
| Default model | `claude-opus-5-5` (configuration only). Per-feature choice after measurement (PRD D-20). |
| Used for | Copilot answers (streaming), structured extraction and scoring, drafts, agent node steps (as routed) |
| Structured output | JSON schema via `output_config.format`; strict tool schemas; `tool_choice: auto` (forced tool choice is not supported on current models, so prompts name the tool) |
| Effort | Set explicitly per feature (the default model's default is `medium`) |
| Stop reasons | Checked before reading content. `refusal` → `ProviderRefusal` → fallback route. `max_tokens` → truncation error (structured) or a truncated message (stream, `done.status = complete` with a notice). |
| Prompt caching | `cache_control` on the stable system prompt and tools; cache-read tokens logged |
| SDK retries | SDK default (2) for connection errors, 408/409/429/5xx, **before any output is received**. No extra retry loop on top. |

### 9.3 Google Gemini (generation and embeddings)

| Item | Value |
|---|---|
| SDK | Official `google-genai` Python SDK |
| Generation | Fallback or primary per feature (decided by the D-20 comparison). Response schema for structured output; function calling normalised to the internal tool-call shape. |
| Embeddings | `EMBEDDING_MODEL` (`[ASSUMPTION]` `gemini-embedding-001`, verify at implementation) at `EMBEDDING_DIM=768`. Task type `retrieval-document` for chunks and `retrieval-query` for questions. Batches of ≤ 100 texts. |
| Embedding fallback | **None.** Vectors from different models are not comparable. If embedding fails: ingestion jobs retry with backoff and then mark the version `failed`, and the Copilot falls back to **full-text-only retrieval** for that request (`degraded: true`). |
| Retries | SDK retry for transient errors, plus the job-level retry for ingestion (max 3, exponential backoff) |

### 9.4 Email (SMTP)

| Item | Value |
|---|---|
| Protocol | SMTP with STARTTLS or TLS to a transactional email provider `[ASSUMPTION]` (provider chosen at deployment; any SMTP relay works; Mailpit locally) |
| Path | Services insert into `email_outbox` **in the same transaction** as the change. The worker job `send_email_outbox` sends. Nothing is sent synchronously from a request. |
| Templates | `invite`, `password_reset`, `approval_request`, `decision`, `payslip_published`, `welcome` (agent action) |
| Content rule | No Restricted data and no salary figures in email. Payslip emails contain a link to log in, not the payslip. Template parameters are cleared from the outbox once the email is sent or has finally failed, so links carrying tokens do not stay in the database `[API-12]`. |
| Retry | Up to 5 attempts, waiting 1, 5, 15 and 60 minutes between them, then `failed` `[API-11]`. A permanent SMTP rejection (5xx) or a template problem fails at once. A send interrupted by a worker stop is retried after a 5-minute lease and counts as an attempt. Failures are visible to OA/HR in the email log, with a summary that holds no address and no server reply text. |
| Delivery semantics | At-least-once: a crash between SMTP acceptance and the status update can cause one duplicate. This is acceptable for notifications. Each message has a stable `Message-ID` from `outbox_id`, so mail clients can deduplicate. |
| Bounces | Not processed in the MVP (no inbound webhook) |

| Method + path | Purpose | Roles |
|---|---|---|
| `GET /admin/email-log` | Outbox status: `status`, `from`, `to` (recipient shown masked) | OA, HR |
| `POST /admin/email-log/{id}/retry` | Re-queue a `failed` email | OA, HR |

### 9.5 LLM failure handling

| Failure | Detection | Handling |
|---|---|---|
| **Timeout** | Per-feature deadline (for example 20 s structured, 30 s drafts, 60 s stream, 90 s hard cap on a Copilot stream) | Treated as a provider failure → fallback rule below |
| **Transient error** (connection, 429, 5xx, overloaded) | SDK error types | SDK retries (2) **only before any output has been received**. Then the fallback provider is tried once, if configured for the feature. |
| **Refusal** | `stop_reason = refusal` / safety block | Fallback provider once. If that also refuses, return a "can't help with that" message; for drafts, the manual path. |
| **Circuit open** | 5 failures in 60 s per provider (Redis) | Route directly to the fallback for 2 minutes. `X-AI-Degraded` is set. |
| **Invalid output** | Pydantic or semantic validation | **One** repair attempt with the validation error appended, then `502 ai-output-invalid` → manual-entry state |
| **Budget exhausted / disabled** | Pre-check | No call is made: `403 ai-budget-exceeded` / `409 ai-disabled` |
| **Both providers down** | After the fallback fails | `503 ai-unavailable` + `Retry-After`. Background jobs retry with backoff (max 3), then `failed` with a visible reason. |

**When retries are safe:**

| Situation | Retry? | Why |
|---|---|---|
| Before the first streamed token | Yes (SDK, then fallback) | Nothing has been shown or stored |
| After the first streamed token | **No** | The user has seen partial output. Error event; the user decides whether to ask again. |
| Structured extraction, scoring, drafts | Yes | Pure functions of their input. Results are cached or upserted by input hash, so a repeat doesn't duplicate. |
| Agent graph nodes | Yes (from the checkpoint) | Nodes have no side effects outside run state (§7.8) |
| Agent action execution | **No blind retry.** Execution is claimed once; a failed action becomes `failed` with its error, and only a human-initiated run retry re-attempts **unexecuted** actions. | Consequential writes |
| Payroll, leave, attendance | Not applicable | No LLM is involved |

**Not done:** there is no silent model downgrade, no cross-provider retry of the same streamed answer after output has started, and no retry that could produce a second agent side effect.

### 9.6 Object storage (S3-compatible)

- **Store:** MinIO locally, any S3-compatible store in deployment.
- **Access:** the server uses an access key and secret held only in server environment variables.
- **Browser access:** only 5-minute presigned `GET` URLs generated by the API. The browser never uploads directly to storage in the MVP, because all uploads pass through the API for type and size validation.
- **Failure:** if storage is unavailable, uploads and downloads return `503 storage-unavailable`. Ingestion jobs retry.

---

## 10. Webhooks

| Direction | MVP | Reason |
|---|---|---|
| Inbound (email bounces, provider callbacks) | **None** | No feature needs them. Email bounces are out of scope, and LLM calls are synchronous or polled. |
| Outbound (to customer systems) | **None** | There are no third-party integrations in scope (PRD). |
| `[FUTURE]` | Signed outbound webhooks (HMAC-SHA256, timestamped, retried) for events such as `employee.created` and `payroll_run.locked`, and inbound bounce handling | Only if an integration requirement appears |

---

## 11. Data privacy in the API

### 11.1 Response shaping and masking

| Data class (DATABASE §9.1) | API behaviour |
|---|---|
| Restricted | Hints only (`pan_hint`, last 4). Full value only from a `reveal` endpoint: permission check, audit entry, `no-store`. Never in list responses, exports (except the payroll register's net pay), notifications, emails, SSE events or AI inputs. |
| Confidential | Returned only to roles with the PRD §14 permission. Payroll amounts go to HR and the owning employee. Attrition data goes to OA and HR (individual views audited); managers get aggregates with groups of 5 or more. |
| Personal | Directory fields go to the organisation. Phone is masked for non-HR viewers. Candidate data goes to HR and RC only. |

### 11.2 AI boundary

- Context builders take typed objects and **cannot access encrypted fields**.
- Copilot tools act **as the calling user**, with the same permission checks as the REST endpoints. A manager's `get_team_on_leave` uses team scope.
- Retrieval filters by audience **inside the same SQL query, under RLS**.
- Agent step details returned by the API are **masked** (no raw payloads with personal data in the timeline).

### 11.3 Audited API actions

These are written in the same transaction as the action: `actor`, `source`, `action`, `entity`, `outcome`, and `changes` with sensitive values marked "changed".

- **Auth and users:** login successes, failures and lockouts; refresh-token reuse; logout; password reset requests, resets, changes and failed change attempts; invites sent, resent and accepted; role changes; deactivation and reactivation. A failure for an email with no account has no organisation to audit under, so it is logged without the email instead `[API-10]`. Super Admin sign-in, refresh-token reuse, logout and password changes, and the bootstrap itself, are platform events: audited with no organisation, and visible only to the platform role `[API-17]`.
- **Employees:** employee create, status change and exit; any `reveal`; sensitive field updates; change-request decisions.
- **Pay and leave:** salary assignment create and reveal; statutory rule changes; payroll approve, lock, publish and register export; leave adjustments.
- **Recruitment:** application stage changes; score overrides.
- **Approvals and AI:** agent run start and cancel; each action decision and execution; AI settings changes.
- **Insights:** attrition list and individual views.
- **Admin and data:** retention runs; audit exports.
- **Denials:** permission denials on sensitive endpoints (`outcome: denied`).

| Method + path | Purpose | Roles |
|---|---|---|
| `GET /audit-log` | Filters: `actor_user_id`, `entity_type`, `entity_id`, `action`, `from`, `to`, `q` | OA, HR (R) (FR-AUD-02) |
| `GET /audit-log/export.csv` | Same filters, maximum 50,000 rows | OA, HR (the export itself is audited) |

There are no endpoints that edit or delete audit entries (FR-AUD-03).

### 11.4 Privacy and compliance endpoints

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /me/data-export` | Own personal data as JSON (profile, attendance, leave, payslip list, reviews shared with them, skills, Copilot conversations) | Any (O) | FR-CMP-02 `[SHOULD]`. Restricted values are included **only** with `?include_restricted=true` (re-authentication with password required, audited). |
| `GET /admin/retention` · `PATCH` | Retention settings per category | OA | |
| `POST /admin/retention/run` | Run the retention purge now (otherwise it runs daily) | OA | FR-CMP-03 `[SHOULD]`. 202 + job. Audited. |

### 11.5 Logging rules

- **Request logs:** method, route template (not the raw URL), status, duration, `request_id`, `org_id`, `user_id`.
- **Never logged:** bodies, query strings with personal data, tokens, cookies, `Authorization` headers.
- Sentry is configured with personal-data scrubbing.

---

## 12. Environment variables

**Server only.** Every variable below is read by the API and worker through one typed `Settings` object. **The app refuses to start** if a required variable is missing or invalid (ARCHITECTURE §11).

| Group | Variable | Req. | Purpose |
|---|---|---|---|
| App | `APP_ENV` | ✔ | `local`, `test`, `staging`, `production` |
| | `APP_BASE_URL` | ✔ | Public origin; used for email links and the `Origin` check |
| | `LOG_LEVEL` | | Default `INFO` |
| | `ALLOWED_ORIGINS` | | `local` only (Vite dev server). Rejected in `staging` and `production`. |
| | `API_DOCS_ENABLED` | | Default `true` in local and staging, `false` in production |
| Database | `DATABASE_URL` | ✔ | App role (`hrflow_app`) |
| | `DATABASE_PLATFORM_URL` | ✔ | Platform role (`hrflow_platform`) for `/platform/*` |
| | `DATABASE_MIGRATION_URL` | ✔ (migrate job only) | Owner role; **not** given to the API or worker containers |
| | `DB_POOL_SIZE` | | Default 10 |
| Redis | `REDIS_URL` | ✔ | Includes password |
| Auth | `JWT_SECRET` | ✔ | ≥ 32 random bytes |
| | `ACCESS_TOKEN_TTL_MIN` | | Default 15 |
| | `REFRESH_TOKEN_TTL_DAYS` | | Default 7 |
| | `INVITE_TOKEN_TTL_HOURS`, `RESET_TOKEN_TTL_MIN` | | Default 72, 30 |
| Encryption | `FIELD_ENCRYPTION_KEYS` | ✔ | `key_id:base64key` entries separated by commas, for rotation; IDs 1–255, each key 32 bytes `[API-21]` |
| | `FIELD_ENCRYPTION_ACTIVE_KEY_ID` | ✔ | Must name one of the keys |
| Storage | `S3_ENDPOINT`, `S3_BUCKET`, `S3_REGION` | ✔ | |
| | `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | ✔ | |
| | `SIGNED_URL_TTL_SEC` | | Default 300 |
| Email | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_SECURITY`, `EMAIL_FROM` | ✔ (username and password optional) | `SMTP_SECURITY` is `starttls` (default), `tls`, or `none`; `none` (Mailpit) is refused in staging and production |
| AI | `ANTHROPIC_API_KEY` | ✔ (if any feature routes to Claude) | |
| | `GEMINI_API_KEY` | ✔ | Required for embeddings |
| | `AI_ROUTING_OVERRIDES` | | Optional JSON: per-feature provider and model overrides (validated against known feature keys) |
| | `AI_DEFAULT_MONTHLY_TOKEN_BUDGET` | ✔ | Default for new tenants (amount pending PRD D-16) |
| | `EMBEDDING_MODEL`, `EMBEDDING_DIM` | ✔ | `EMBEDDING_DIM` must equal the database column dimension (768); checked at start |
| ML | `ATTRITION_MODEL_VERSION` | ✔ (worker) | Active model artefact |
| Observability | `SENTRY_DSN` | | Optional |
| Bootstrap | `BOOTSTRAP_SUPERADMIN_EMAIL`, `BOOTSTRAP_SUPERADMIN_PASSWORD` | First deploy only | Read only by `make bootstrap`, which creates the first Super Admin once. Forced password change on first login; remove after bootstrap |

**Frontend (build-time, public):**

| Variable | Purpose |
|---|---|
| `VITE_API_BASE_URL` | Default `/api/v1` (same origin) |
| `VITE_APP_ENV` | For display only (environment badge) |

**Rules:**
- The frontend bundle contains **no secrets**. Anything prefixed `VITE_` is public by definition. CI fails if a `VITE_` variable name contains `KEY`, `SECRET`, `TOKEN` or `PASSWORD`.
- Rate limits, timeouts and routing defaults live in code configuration, not the environment.

---

## 13. Failure handling (non-AI)

| Dependency | Failure | Behaviour |
|---|---|---|
| PostgreSQL | Unavailable | `503`; `/health/ready` fails; no partial writes (single transaction per request) |
| Redis | Unavailable | **Fail closed** for login lockout and rate limits on auth endpoints (503). Permission cache falls back to the database. Other rate limits fail open with a logged warning. Jobs: the `background_jobs` row is committed with the change and enqueued after commit; if the enqueue fails, a sweep in the worker re-enqueues rows still `queued` after 2 minutes, every minute (DATABASE §8.5, DB-11). |
| Worker down | Jobs not processed | Requests still succeed with `202`. Jobs stay `queued` and the UI shows the queued state. The platform health endpoint shows queue depth. |
| Object storage | Unavailable | `503 storage-unavailable` for uploads and downloads |
| SMTP | Unavailable | Outbox retries; no user-facing failure |

| Method + path | Purpose | Roles |
|---|---|---|
| `GET /health/live` | Process up | Public (no details) |
| `GET /health/ready` | Database, Redis and storage reachable | Internal (Caddy and Compose health checks); returns no details publicly |
| `GET /platform/health` | Service status, queue depth, failed jobs (24 h), provider circuit state | SA |

---

## 14. Supporting module endpoints

| Method + path | Purpose | Roles | Notes |
|---|---|---|---|
| `GET /notifications` | Own notifications: `unread_only` | Any (O) | FR-NOT-01 |
| `GET /notifications/unread-count` | Bell badge | Any (O) | Polled every 60 s (no SSE) |
| `POST /notifications/{id}/read` · `POST /notifications/read-all` | Mark read | Any (O) | |
| `GET /dashboard` | Role-based home widgets in one call: employee (balances, today, tasks, pending), manager (team today, approvals, team on leave), HR/OA (headcount, joiners and exits, attrition rate, leave utilisation, payroll cost trend, open positions) | Any (shaped by role) | FR-ANL-01. Deterministic SQL. Cached 60 s per user. |
| `GET /analytics/{report}` | `report` ∈ `headcount`, `leave-utilisation`, `payroll-cost`, `recruitment-funnel`, `attendance`; filters `from`, `to`, `department_id` | OA, HR (org), MG (T), RC (recruitment only) | Whitelisted reports only |
| `GET /jobs/{id}` | Background job status | The user who enqueued it, OA, HR | §2.5. Permission `jobs.job.read`: `own` for every tenant role, `org` for OA and HR. Another user's job without `org` scope returns 404, like another organisation's. |
| `GET /files/{id}/download` | 302 to a signed URL for files without a domain endpoint (course material, logo) | Readers of the owning resource | |
| `GET /platform/tenants` · `POST` · `PATCH /platform/tenants/{id}` | List tenants → page of `{id, name, slug, status, active_users, invited_users, created_at, updated_at}`; create `{name, slug, admin_email}` → 201 tenant, with the first Org Admin invite; `PATCH {status}` (`active`, `suspended`) → 200 tenant | SA | FR-AUTH-11, FR-ADM-02. Metadata only: no access to tenant employee data. List: paged, `status` filter (repeatable), `sort` `created_at` (default `-created_at`) or `name`, unknown parameters 422. Create: a taken slug, or an `admin_email` that already has an account, is 409 and creates nothing. Suspension ends the tenant's sessions at once; setting the current status again changes nothing. Tenant users get 404; a Super Admin on the bootstrap password gets 403 `password-change-required`. All audited as platform events `[API-18]`. |
| `GET /platform/ai-usage` | Aggregate usage per tenant (tokens, cost, calls) | SA | FR-LLM-09 |

---

## 15. Traceability: journeys → endpoints

| Journey (PRD §6) | Key endpoints |
|---|---|
| J1 Organisation onboarding | `POST /platform/tenants` → `/auth/invites/accept` → `/organisation/settings`, `/departments`, `/users/invite` |
| J2 Employee onboarding | `POST /employees` (invite) → `/employees/{id}/salary-assignments` → `/employees/{id}/leave-policy` |
| J3 Leave request | `/leave-requests/preview` → `POST /leave-requests` → `/approvals` → `/leave-requests/{id}/decision-brief` → `/approve` |
| J4 Attendance | `/me/attendance/check-in` / `check-out` → `/regularisations` → `/approve` |
| J5 Payroll run | `POST /payroll-runs` → `/calculate` → `/results` → `/adjustments` → `/submit-review` → `/approve` → `/lock` → `/publish` → `/me/payslips` |
| J6 Copilot question | `POST /copilot/conversations/{id}/messages` (SSE) → `/policy-documents/{id}/download` (citation) |
| J7 Hiring with AI screening | `/job-openings` → `/candidates` → `/candidates/{id}/parse` → `/job-openings/{id}/screening` → `/applications/{id}/score` → `/applications/{id}/stage` |
| J8 Agentic onboarding | `POST /agent-runs` → `/events` (SSE) → `/actions` → `/actions/{aid}/approve|edit|reject` → `/agent-runs/{id}` |
| J9 Performance and skills | `/objectives` → `/key-results/{id}/check-ins` → `/reviews/{id}/draft` → `PATCH /reviews/{id}/manager` → `/employees/{id}/skills/extract` → `/employee-skills/{id}/confirm` → `/course-assignments` |

---

## 16. Decisions

All approved as recommended by the owner on 16 Dec 2026.

| ID | Decision | Approved choice |
|---|---|---|
| API-01 | Job openings path | Use `/job-openings`. `/jobs` stays the background-job resource (ARCHITECTURE §9.2 used `/jobs` for both; that collides). |
| API-02 | Command syntax for reveal | `POST …/sensitive/{field}/reveal`, matching every other command sub-resource, instead of the `:reveal` suffix in ARCHITECTURE §7.2 |
| API-03 | Streaming transport | SSE over `fetch()` for both the Copilot and agent runs; no tokens in URLs; a polling fallback for agent runs. WebSockets are not needed. |
| API-04 | Idempotency approach | State-machine commands, unique constraints and job keys instead of a generic `Idempotency-Key` store. **Applied in DATABASE.md v0.3:** a partial unique index on `agent_runs (organisation_id, subject_type, subject_id) WHERE status IN ('running','waiting_for_approval','executing')`, and `proposed_actions.proposal_key`, unique per run. |
| API-05 | Rate-limit values (§8) | Approve as starting values; tune from logs after the 30 Jan review |
| API-06 | No webhooks in the MVP | Confirm (no integration in scope) |
| API-07 | Email provider | Any SMTP relay, chosen at deployment (Mailpit locally); no provider-specific API |
| API-08 | Route access declarations and scope coverage (§3.3) | `x-permission` declaration on every route (permission, `authenticated` or `public`), checked from OpenAPI; `org` covers `team` and `own`, `team` does not cover `own`. Approved by the owner on 16 Dec 2026. |
| API-09 | Login lockout wording (§5.1, §8) | §5.1 said "per email and per IP"; §8 is the detailed rule: 5 failures per email in 15 min lock that email for 15 min, and the IP is limited to 20 login requests a minute. §5.1 now matches §8. Approved by the owner on 16 Dec 2026. |
| API-10 | Login response body and login-failure auditing (§5.1, §11.3) | Login and refresh return `{access_token, token_type: "bearer", expires_in}`. Login failures are audited for existing tenant users; failures for unknown emails are logged without the email. Approved by the owner on 16 Dec 2026. |
| API-11 | Email retry schedule (§9.4) | §9.4 listed five waits (1, 5, 15, 60, 240 min) for at most 5 attempts, which only need four. Chosen: 5 attempts with waits of 1, 5, 15 and 60 min. Approved by the owner on 16 Dec 2026. |
| API-12 | Email parameters after delivery (§9.4) | Invite and reset emails carry a token in their link, and the outbox stores parameters as plain JSON. The sender clears `template_params` once an email is sent or has finally failed. Encrypting them is left until field encryption exists. Approved by the owner on 16 Dec 2026. |
| API-13 | Password recovery details (§5.1, §8) | (1) The reset link carries its token in the URL fragment (`/reset-password#token=…`), which browsers never send to a server, so it stays out of proxy logs and `Referer` headers; the SPA reads it and posts it. (2) `POST /auth/password/reset` shares the recovery per-IP limit, so tokens cannot be guessed at the default rate. (3) A bad link is a 422 on `token` with code `invalid_or_expired`, the same for unknown, used and expired links. Approved by the owner on 17 Dec 2026. |
| API-14 | Invite details (§5.1) | (1) Invite links follow API-13: `/accept-invite#token=…`, and the invite routes share the recovery per-IP limit. (2) `POST /users/invite` answers 409 for an email used by any account, because emails are unique across organisations (DB-01); this tells an Org Admin that the address has an account somewhere, which cannot be avoided while emails stay global. (3) Accepting returns 204 and does not sign the user in; they sign in next, which keeps one sign-in path. (4) Resend answers 202 with an empty body, like forgot. Approved by the owner on 17 Dec 2026. |
| API-15 | Privacy notice source and versions (§5.1) | No document said where the notice text lives. Chosen: one platform-wide notice, a Markdown file shipped with the backend (`app/core/data/privacy_notice.md`) with its version (`PRIVACY_NOTICE_VERSION`) in code, so it is reviewed and released like code. Changing the text means a new version, and every user acknowledges again. Only the current version can be acknowledged (older is 409). Per-organisation notices are not supported. Approved by the owner on 17 Dec 2026. |
| API-16 | User management details (§5.1) | (1) A user's `version` is `users.token_version`, which every role or status change bumps, so one counter serves both optimistic concurrency and session invalidation. (2) An Org Admin cannot remove their own `org_admin` role or deactivate themselves, so the acting admin always remains; another admin can still do either. (3) Reactivating a user who never set a password returns them to `invited`, so they finish through the invite flow. (4) Repeating a command with no change answers 200 with the current user, without an audit entry. (5) Collection routes reject unknown query parameters with 422 (§2.6). (6) `POST /users/invite` sends no `Location` header (§2.2) because there is no `GET /users/{id}`; the response body carries the `id`. Approved by the owner on 17 Dec 2026. |
| API-17 | Super Admin sessions (§3.2, §5.1, §11.3) | (1) Super Admins sign in, refresh and log out through the same `/auth/*` routes; their token has no `org` claim. (2) Their state is read on every request through a SECURITY DEFINER lookup, without the Redis cache, so a change applies at once. (3) They get 404 from tenant routes, `/privacy-notice/*` included; only `/me` and `/auth/password/change` serve both kinds of user. (4) They have no privacy gate: they hold no tenant data, and the acknowledgement table is tenant-scoped. (5) `/me` adds `password_change_required`; for a Super Admin, `organisation` and `privacy_notice` are null. (6) A Super Admin's new password must differ from the current one, so the forced change replaces the bootstrap password. (7) Their sign-in events, including failed logins, are audited as platform events with no organisation (amends API-10). Forgot and reset do not apply to Super Admins. Approved by the owner on 17 Dec 2026. |
| API-18 | Tenant management details (§14) | (1) One permission, `platform.tenant.manage`, covers listing too (PRD §14: "Manage tenants", Super Admin only). (2) `/platform/*` routes refuse a Super Admin on the bootstrap password with 403 `password-change-required` (DB-14). (3) Create checks that `admin_email` has no account before creating anything; if the invite still fails, the new organisation is deleted again (DB-15). (4) The first Org Admin's invite is audited in the new tenant with no actor user and the `super_admin` role, because the Super Admin is not a member. (5) `PATCH` takes only `status`, without `version`: one idempotent field cannot lose an update. (6) Suspension clears the tenant's cached session states, so it applies at once. (7) No `GET /platform/tenants/{id}` and so no `Location` header on create; the body carries the tenant. (8) Tenant defaults (`organisation_settings`, leave types, salary components; DATABASE §11.2) are created by the modules that own them, when those are built. Approved by the owner on 17 Dec 2026. |
| API-19 | Organisation settings details (§5.2) | (1) Permissions `organisation.settings.read` (OA, HR) and `organisation.settings.manage` (OA), org scope (PRD §14). (2) No `version`: settings are not on the §2.3 list, and `PATCH` sends only the fields it changes. (3) `null` is refused (422) rather than read as "keep", because every column is required. (4) `working_days` are distinct ISO weekdays, returned sorted. (5) `timezone` must be an IANA name; the `tzdata` package is a direct dependency so the list does not depend on the image. (6) Retention values are 1 to 3660 days, `audit_logs` at least 365 (DATABASE §9.6); unknown categories are refused. (7) An organisation with no settings row (created before tenant defaults) gets 404. (8) `GET/PATCH /organisation` (name and logo) is deferred: the logo needs the files service, and `organisations` is written only by the platform role. Approved by the owner on 18 Dec 2026. |
| API-20 | Departments, designations and locations (§5.2) | (1) One permission pair for the three lists, following PRD §14's single row: `organisation.structure.read` (every tenant role) and `organisation.structure.manage` (OA, HR), org scope. (2) No `version`: they are not on the §2.3 list. `PATCH` changes only the fields sent; `null` clears an optional field (`code`, `level`, `city`) and is refused for the name and `state_code`. (3) Names are trimmed and inner spaces collapsed; uniqueness is case-insensitive among active rows, and a clash is 409 `conflict`. (4) No `GET /{id}`, so create sends no `Location` header; the body carries the row. (5) Lists take only `page` and `page_size`, sorted by name; deleted rows are never returned, and a deleted row is 404 to `PATCH` and `DELETE`. (6) Delete is a soft delete. Until employees exist, nothing blocks it. (7) The state code list (36 codes, ISO 3166-2:IN after its 2023 update) is in code and must be checked against the ISO source before payroll uses it (PRD R-05). Approved by the owner on 18 Dec 2026. |
| API-21 | Field-encryption keys and settings errors (§12; DATABASE §9.2) | (1) `FIELD_ENCRYPTION_KEYS` is `1:<base64>,2:<base64>`: IDs 1–255 (the ciphertext's first byte; 0 is never used), each key exactly 32 bytes, no repeated IDs; the API refuses to start otherwise, and the active ID must be one of them. (2) Encrypted values are UTF-8 text; callers format numbers and dates as text. (3) A value that fails to decrypt (unknown key, another row, column or tenant, or tampered) raises one error type whose message never contains the value. (4) Settings errors never echo the rejected input (`hide_input_in_errors`), so a malformed key or a short `JWT_SECRET` stays out of start-up logs. (5) The re-encrypt job for rotation (ARCHITECTURE §12.4) is built once encrypted columns exist; `FieldCipher.needs_reencryption` is its building block. Approved by the owner on 18 Dec 2026. |
| API-22 | Creating employees (§5.2) | (1) Permission `employees.employee.create`, HR Manager only (PRD §14 "Create, exit employee", H1). (2) The body takes the identity and job fields only; unknown fields such as `organisation_id` or `status` are refused, and the status is always `onboarding`. Names are trimmed with inner spaces collapsed; spaces, hyphens and brackets are removed from `phone`, which must then be E.164. (3) Restricted fields are not accepted yet: they arrive in the next part as an optional `sensitive` object on this route and on `PATCH /employees/{id}/sensitive`. (4) A department, designation or location that is unknown, deleted or another organisation's, and a manager who is unknown, exited or another organisation's, are 422 with code `not_found` on that field (the IDs are in the body, not the path, so they are not 404). A probation end before joining is 422 `before_joining`. (5) A code or work email (case-insensitive) already used in the organisation is 409 `conflict` naming which; a retried request therefore cannot create a duplicate (API-04). (6) `invite: true` creates the login for the work email with the Employee role, links it as `user_id` and queues the invite email, in the same transaction as the employee; an address that has a login in any organisation is 409 and nothing is created. Audited as `auth.user.invite` and `employees.employee.create`. (7) The `joining` history entry is effective on `date_of_joining`. (8) There is no `GET /employees/{id}` yet, so create sends no `Location` header; the body carries the employee. (9) Cross-module calls that must share the caller's transaction take its session: `auth.service.invite_in_transaction` and `organisation.service.inactive_structure`. Approved by the owner on 18 Dec 2026. |
| API-23 | Restricted employee fields (§5.2) | (1) Permission `employees.sensitive.manage`, HR Manager only (PRD §14). Creating an employee with Restricted values needs it as well as `employees.employee.create`. The employee's own read and change requests come with FR-EMP-06 and FR-EMP-07. (2) Formats, after removing spaces and upper-casing: PAN `^[A-Z]{5}[0-9]{4}[A-Z]$`; UAN 12 digits; ESI insurance number 10 digits; bank account 9–18 digits; IFSC `^[A-Z]{4}0[A-Z0-9]{6}$`. The ESI and bank account lengths must be checked against official sources before payroll uses them (PRD R-05). (3) Date of birth from 1900 and before the joining date (422 `after_joining`); gender is one of `female`, `male`, `other`, `prefer_not_to_say`; the address is trimmed, keeps line breaks and is 1–500 characters; the emergency contact is `{name, relation, phone}` with the employee name and phone rules. (4) Each value is encrypted as text (ISO date, enum value, compact JSON for the emergency contact) with its column, employee and organisation as associated data (DATABASE §9.2). Hints are the last 4 characters of PAN, UAN, ESI number and bank account only. (5) `PATCH` has no `version` (`employee_sensitive` is not in §2.3's list): the last write wins. Fields left out keep their value; `null` clears a field and its hint; every field sent is audited as "changed", without comparing old values, which would need decrypting; an empty body changes nothing. On create, `null` values are ignored. (6) Responses carry hints and the list of fields with a value, never values; the create response does not include them. Approved by the owner on 18 Dec 2026. |
| API-24 | Role-shaped employee profiles (§5.2) | (1) Four schemas, each with only its own fields, told apart by `view`: `hr` (`EmployeeHRView`: all columns plus `sensitive` hints), `self` (`EmployeeSelfView`: profile plus the caller's own hints), `profile` (`EmployeeProfileView`: directory fields plus phone, joining, probation and exit dates and `version`) and `directory` (`EmployeeDirectoryView`: code, names, work email, department, designation, location, manager, employment type, status). `exit_reason`, `user_id` and timestamps are HR only. (2) The first that applies wins: HR (`employees.employee.read` and `employees.sensitive.read` at org scope) → `hr`; the caller's own record → `self` (or `profile` without `employees.sensitive.read` own, as for an Org Admin, D-11); Org Admin (org) or a manager for an employee below them in the reporting line (team) → `profile`; anyone else → `directory`. (3) New permissions: `employees.directory.read` (every role; the route's declared permission), `employees.directory.read_inactive` (every role but Employee), `employees.employee.read` (OA and HR org, manager team, employee own) and `employees.sensitive.read` (HR org, employee own). (4) Team means anywhere below the caller's own employee record, found by walking up the target's managers; a cycle cannot stall it. A manager without an employee record has no team. A manager's own record needs the Employee role's own grant. (5) For the Employee role, onboarding and exited employees other than themselves are 404, so their existence is not disclosed. (6) Reading a profile is not audited; revealing a Restricted value will be (`employee.sensitive.reveal`). (7) `POST /employees` now sends `Location: /api/v1/employees/{id}` (§2.2), replacing API-22 (8). Approved by the owner on 18 Dec 2026. |
| API-25 | Employee directory (§5.2) | (1) Items are `EmployeeDirectoryView` for every role, HR included: the list never carries phone, dates or hints (DATABASE §9.1: Restricted data is never in lists). (2) `q` (2–100 characters) matches the full name (first and last), employee code or work email, ignoring case; `%`, `_` and `\` in it are matched literally. (3) The ID filters and `status` may be repeated and match any of their values; different filters must all match. (4) The default sort is `name` (first name, then last name, ignoring case), not `-created_at` (§2.6 allows an endpoint to state its own); `id` breaks ties so pages are stable. (5) For the Employee role, results are always limited to `active` and `notice`: asking for `onboarding` or `exited` returns an empty page, not 403. (6) The permission is `employees.directory.read` (API-24). Approved by the owner on 18 Dec 2026. |
| API-26 | Revealing a Restricted employee field (§5.2) | (1) New permission `employees.sensitive.reveal`: HR org, the Employee role own (D-11: not OA). A manager or Org Admin may reveal their own fields only if they also hold the Employee role. Another employee in the same organisation is 403; another organisation's or an unknown employee is 404. (2) `gender` is added to the fields that can be revealed: it is stored encrypted like the others (API-23), so without this nobody could read it back. (3) The response is `{field, value}`: `value` is the stored text (ISO date for `date_of_birth`), or the emergency contact object. (4) The audit action is `employees.sensitive.reveal`, following the `<module>.<resource>.<action>` names used elsewhere, instead of `employee.sensitive.reveal`; `changes` holds `{"field": …}` and never the value. (5) The §8 limit (30 per user per hour) counts every permitted attempt, including those for an empty field, so the limit also bounds probing; it fails open when Redis is down (§13: only auth limits fail closed), so reveals still work and are still audited. (6) An empty field is 404 and is not audited. Approved by the owner on 18 Dec 2026. |
| API-27 | HR changes to employees (§5.2) | (1) New permission `employees.employee.update`, HR Manager only (PRD §14 "Employee record: job and personal"). The Employee role's own contact and emergency edits come in a later part. (2) Editable: `first_name`, `last_name`, `phone`, `probation_end_date` and the job fields `department_id`, `designation_id`, `location_id`, `manager_id`, `employment_type`. Not editable here: `employee_code`, `work_email` (it must stay in step with the login) and `date_of_joining` (the `joining` history entry holds it); status and exit go through `POST /employees/{id}/status`. Fields left out keep their value; `null` clears only `last_name`, `phone`, `probation_end_date` and `manager_id`. (3) A changed job field needs `change_reason` and `effective_from` (422 `required`); giving them without a job change is 422 `no_job_change`. `effective_from` may not be before the latest history entry (`before_latest_change`) nor after today in the organisation's timezone, or the joining date if that is later (`in_future`), so `employees` always holds the values in force and an onboarding employee can be corrected on their joining date (DB-19). Future-dated changes are not supported. (4) A new manager who is the employee is `own_manager`; one who reports to the employee, directly or not, is `cycle`; an unknown or exited one is `not_found`. A department, designation or location is checked only when it changes, so one deleted since does not block other edits. (5) Fields whose value does not change are ignored; if nothing changes, the response is the current employee with no new version and no audit entry. (6) A stale `version` or an exited employee is 409. (7) Audited as `employees.employee.update` with old and new values, plus `job_change: {change_reason, effective_from}`. Approved by the owner on 18 Dec 2026. |
| API-28 | The employee's own contact details (§5.2, FR-EMP-07) | (1) New permission `employees.contact.update`, Employee role, own scope only: a user without the Employee role (for example only Manager) cannot use it on their own record, as with D-11. (2) With it, `PATCH /employees/{id}` accepts only `version`, `phone` and `emergency_contact` for the caller's own record; any other field, or another employee's record, is 403. These apply directly (FR-EMP-07); personal address, bank and statutory details go through change requests (H16). (3) `emergency_contact` (HR may send it too) is encrypted into `employee_sensitive`; `null` clears it. It counts as changed only if it differs from the stored value, and is audited as "changed", never the value. (4) Any change, including the emergency contact alone, bumps the employee's `version`. (5) Amends API-27: the response is the caller's view of the employee, as `GET /employees/{id}` returns it (`hr` for HR, `self` for the employee), instead of `Employee`, so the employee never receives HR-only fields such as `exit_reason`. Approved by the owner on 18 Dec 2026. |
| API-29 | Employee lifecycle transitions (§5.2, FR-EMP-04) | (1) New permission `employees.status.change`, HR Manager only (PRD §14 "Create, exit employee", H1). (2) Allowed: `onboarding → active`, `active → notice`, `active → exited` (exit without notice), `notice → active` (resignation withdrawn; the exit fields are cleared) and `notice → exited`. Any other move, including leaving `exited` and `onboarding → exited`, is 409. `onboarding` cannot be asked for (422). (3) `active` from `onboarding` needs the joining date to have come, in the organisation's timezone (422 `before_joining` on `status`); exit fields with `active` are 422 `not_allowed`. (4) `notice` and `exited` need `exit_date` (the last working day) and `exit_reason` (422 `required`); from `notice`, the planned ones are kept if left out. `exit_date` is never before joining (`before_joining`); for `notice` it is today or later (`in_past`), for `exited` today or earlier (`in_future`). (5) Exiting deactivates the employee's login in the same transaction, as `POST /users/{id}/deactivate` does (token version bumped, refresh tokens revoked, audited as `auth.user.deactivate`); the cached session state is cleared after commit, so access ends at once. HR cannot exit their own record (409). (6) Asking for the current status returns 200 with no change, whatever the `version` (§2.4); otherwise a stale `version` is 409. (7) Audited as `employees.employee.status_change` with old and new status and exit date, and `exit_reason` as "changed" (it is Confidential and HR-only, API-24). (8) Status changes write no job history entry: it holds job attributes only (DATABASE §5.3). Approved by the owner on 18 Dec 2026. |
| API-30 | Job history (§5.2) | (1) New permission `employees.job_history.read`: HR Manager and Org Admin (org), Manager (team). Team means below the manager in the reporting line (API-24); it excludes the manager's own history, and an employee does not see their own history through this route. Others are 403; another organisation's or an unknown employee is 404. (2) Entries are sorted newest first (`effective_from`, then `created_at`, both descending), so for one date the entry in force comes first (DB-19). No other sort or filter. (3) Paged like every list (default 25, at most 100). (4) Each entry carries the job fields, `change_reason`, `recorded_by` (a user ID) and `created_at`. (5) Reading is not audited. Approved by the owner on 18 Dec 2026. |
| API-31 | Org chart (§5.2, FR-EMP-09) | (1) The tree is returned as a flat list of nodes `{id, name, designation, manager_id}`, sorted by name; the client builds the tree from `manager_id`. A node whose `manager_id` is null or not in the list is a root. (2) Only `active` and `notice` employees appear, for every role (the Employee role sees no others anywhere, API-25); someone reporting to an onboarding or exited manager becomes a root. (3) `name` is first and last name; `designation` is the designation's title, read through `organisation.service.designation_titles` in the same transaction, deleted designations included. (4) With `root_id`, the root comes first, then everyone below it by name. An unknown, onboarding, exited or other organisation's root is 404. (5) Lists are never unbounded (§2.6), but a chart is not paged: it is capped at 2,000 nodes with `truncated: true` when cut, well above the planned ~300 employees per organisation. (6) The permission is `employees.directory.read` (every role), as for the directory. Not audited. Approved by the owner on 18 Dec 2026. |
| API-32 | Manager names in the directory list (§5.2) | (1) Each `GET /employees` item is `EmployeeDirectoryItem`: the directory fields plus `manager_name` (first and last name, or null without a manager), so the directory table (DESIGN §13) can show the manager without one request per row. (2) The name is the manager's whatever their status, as `manager_id` already points at them; it is a directory-level field. (3) `GET /employees/{id}` is unchanged. (4) Amends API-25 (1): items carry this one extra field. Approved by the owner on 18 Dec 2026. |
