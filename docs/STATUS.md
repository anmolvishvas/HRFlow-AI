# HRFlow AI — Implementation Status (STATUS.md)

> **Last updated:** 18 Dec 2026 (Phase 4, part 4m-2: reveal Restricted fields on the profile).
> **Rules:** see `AGENTS.md` §10. This file is the source for the academic report and must match `main` at every merge. Never mark anything `Implemented` without the evidence below, and never record a number that was not measured.

## Labels

| Label | Meaning |
|---|---|
| **Implemented** | Merged on `main`; permission and cross-tenant tests pass; required UI works end to end against real services; docs updated |
| **Partial** | Some of the above exists. The Notes column says exactly what is missing. |
| **Proposed** | Designed in the docs, no merged code |
| **Out of scope** | Excluded by the PRD |

## Summary

| Area | State |
|---|---|
| Product and design documents | PRD, DESIGN, ARCHITECTURE, DATABASE, API and AGENTS docs merged and approved, except PRD D-03 (open) |
| Application code | **Foundation only.** Backend and frontend skeletons, Docker Compose dev stack and CI exist. No HR feature, migration or deployment exists yet. |
| Functional requirements | 144 listed below: all `Proposed` or `Out of scope` |
| Tests, evals, measurements | None run yet |

## Functional requirements

Requirement text is shortened; `PRD.md` §7 is authoritative. Priority is the PRD priority.


### Module 1 — Authentication & Access

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-AUTH-01 | Email + password login | MUST | Partial | `backend/tests/integration/test_auth_sessions.py`, `backend/tests/unit/test_security.py` | `POST /auth/login` works against real services: Argon2id check, one generic 401 for every failure, constant-time path for unknown emails, lockout, per-IP limit, inactive user or organisation refused, audit. Login page works against the real API (`frontend/src/features/auth/LoginPage.spec.ts`): one generic message for wrong credentials, a lockout message, the request ID on unexpected errors, and a return to the requested page (same-app paths only). Covered by Playwright journey J1 (`frontend/e2e/j1-onboarding.spec.ts`) for the Super Admin and an Org Admin. Super Admins sign in through the same route, with no organisation in the token (`backend/tests/integration/test_super_admin_sign_in.py`, API-17). |
| FR-AUTH-02 | JWT access token (short-lived, ~15 min) plus a rotating refresh token (~7 days) in an httpOnly, Secure, Sam… | MUST | Partial | `backend/tests/integration/test_auth_sessions.py`, `backend/tests/unit/test_security.py` | Access token in the response body; refresh token in an `HttpOnly; Secure; SameSite=Strict` cookie on `/api/v1/auth`. `POST /auth/refresh` rotates it (CSRF header and `Origin` check); reusing a rotated token revokes the whole login and is audited. The SPA keeps the access token in memory only, restores the session on reload through the cookie, and on a 401 refreshes once (shared by concurrent calls) and retries (`frontend/src/api/client.spec.ts`, `frontend/src/features/auth/session.spec.ts`). The session-expired dialog (DESIGN §9.3) is pending: an ended session returns to sign-in. |
| FR-AUTH-03 | Logout revokes the refresh token server-side | MUST | Partial | `backend/tests/integration/test_auth_sessions.py` | `POST /auth/logout` revokes the login's token family, clears the cookie and is audited. The Sign out button calls it and ends the local session only once the server has; if the server cannot be reached, the user is told and stays signed in. The full user menu is pending (part 3i). |
| FR-AUTH-04 | Invitation flow: a single-use, expiring (72 h) tokenised link sent by email; the user sets a password on fi… | MUST | Partial | `backend/tests/integration/test_invites.py`, `backend/tests/unit/test_invite_email.py`, `backend/tests/integration/test_auth_functions.py` | API done: `POST /users/invite` (Org Admin; creates an `invited` user with roles and emails a single-use 72-hour link, token in the URL fragment), `POST /users/{id}/resend-invite` (Org Admin, HR; the older link stops working), `GET /auth/invites/{token}` and `POST /auth/invites/accept` (password policy; the link is used and the user activated in one transaction). Tested end to end through Mailpit, with 401, 403, other-organisation 404 and per-IP limit cases. Tenant creation sends the first Org Admin's invite (part 3h-2). The Accept invite page shows the organisation and email, checks the password, activates the account and explains a used or expired link (`frontend/src/features/auth/AcceptInvitePage.spec.ts`); tried in Chromium from a real Mailpit email through to sign-in. Playwright journey J1 opens the link from the real email in Mailpit and signs in afterwards (`frontend/e2e/j1-onboarding.spec.ts`). Missing: `employee_id` on invites (employees module, Phase 4). |
| FR-AUTH-05 | Password reset via a single-use, expiring (30 min) link | MUST | Partial | `backend/tests/integration/test_password_recovery.py`, `backend/tests/unit/test_password_email.py`, `backend/tests/integration/test_auth_functions.py` | API done: `POST /auth/password/forgot` (always 202, empty body; rate limited per IP and per email; emails a single-use 30-minute link with the token in the URL fragment, API-13), `POST /auth/password/reset` and `POST /auth/password/change` (both apply the password policy, bump `token_version`, revoke every refresh token and clear the cached session, so all sessions end at once). Tested end to end through Mailpit. The Forgot password page gives the same confirmation for any email; the Reset page reads the token from the link, removes it from the address bar, applies the password rules and offers a new link when it is used or expired (`ForgotPasswordPage.spec.ts`, `ResetPasswordPage.spec.ts`); tried in Chromium from a real Mailpit email through to sign-in with the new password. The signed-in Change password page (linked from the top bar until the user menu arrives) checks the fields, shows a wrong current password on its field, and on success sends the user to sign-in with a confirmation, because the change ends every session, this one included (`ChangePasswordPage.spec.ts`, `router.spec.ts`); tried in Chromium against the real API. Playwright journey J1 covers the forced change at the Super Admin's first sign-in (`frontend/e2e/j1-onboarding.spec.ts`). Missing: a Playwright test of the reset link (no PRD journey includes it yet). |
| FR-AUTH-06 | RBAC: permission strings mapped to roles, with data scope (own/team/org/platform) enforced in a server-side… | MUST | Partial | `backend/tests/unit/test_permissions.py`, `backend/tests/unit/test_route_permissions.py` | Permission registry with scopes, role grants for the Phase 3 rows of PRD §14 (users and roles, invites, tenants), `require(...)`, and a test that fails if any route lacks a permission declaration (API-08). Other modules' rows are added with their endpoints. Team-scope target resolution (reporting tree) arrives with employees in Phase 4. `POST /users/invite` and `POST /users/{id}/resend-invite` check their permission with `require` in the service (403 for other roles, tested). `GET /users` (Org Admin and HR, organisation scope) and `PATCH /users/{id}/roles` (Org Admin) work and are tested in `backend/tests/integration/test_user_management.py`; the user management screen is pending. In the app, the sidebar shows only destinations whose route permission the user holds (from `/me`), and a direct link to a page without it shows the 403 state without calling its API (`usePermission.spec.ts`, `navigation.spec.ts`, `AppShell.spec.ts`; tried in Chromium as Org Admin and Super Admin). This is display only; the server stays the authority. |
| FR-AUTH-07 | Tenant context comes from the authenticated token, never from client-supplied IDs | MUST | Partial | `backend/tests/integration/test_current_user.py` | `current_user` takes the organisation only from the verified token and loads the user inside that organisation's tenant context, so a token naming another organisation is rejected. No endpoints use it yet. |
| FR-AUTH-08 | Login rate limiting and lockout (for example 5 failures in 15 min → temporary lock), implemented with Redis | MUST | Partial | `backend/tests/integration/test_ratelimit.py`, `backend/tests/integration/test_auth_sessions.py` | Email lockout (5 failures in 15 min → 15 min) and login-per-IP and refresh-per-user limits are applied; default per-user limit on signed-in requests. Recovery limits (forgot password, invites) are applied with those endpoints. Client IP is read from the connection; deployment must enable uvicorn proxy headers. |
| FR-AUTH-09 | Deactivating a user or changing a role takes effect within one access-token lifetime at most | MUST | Partial | `backend/tests/integration/test_current_user.py`, `backend/tests/integration/test_user_management.py` | Every request checks user status, organisation status and token version from a 60 s Redis cache (database fallback if Redis is down). Role changes and deactivation bump `token_version` and clear the cache, so they take effect on the next request; deactivation also revokes refresh tokens (API-16). API done; the user management screen is pending (part 3i). |
| FR-AUTH-10 | Audit events: login success and failure, logout, password reset, role change, user deactivation, invite sent | MUST | Partial | `backend/tests/integration/test_auth_sessions.py` | Audited: login success, failure and lockout; refresh-token reuse; logout; password reset requested and completed; password change and failed change attempts. Failures for unknown emails are logged without the email (API-10). Invites sent, resent and accepted are audited (the invite entry records the roles granted). Role changes (old and new roles), deactivation and reactivation are audited (`backend/tests/integration/test_user_management.py`). Every listed event is now recorded by the API; kept Partial until the sign-in and admin screens (part 3i) exercise them end to end. |
| FR-AUTH-11 | Super Admin tenant management: create, suspend and reactivate tenants; view tenant-level metadata (name, us… | MUST | Partial | `backend/tests/integration/test_platform_tenants.py`, `backend/tests/integration/test_super_admin_sign_in.py`, `backend/tests/isolation/test_rls_coverage.py` | API done: `make bootstrap` creates the first Super Admin, who signs in without an organisation and must replace the bootstrap password before any platform route opens (403 `password-change-required`); `GET`/`POST`/`PATCH /platform/tenants` list tenants (name, slug, status, active and invited user counts), create one with its first Org Admin invite, and suspend or reactivate it (suspension ends its sessions at once). Tenant users get 404. All audited as platform events (DB-14, DB-15, API-17, API-18). A Super Admin still on the bootstrap password is held on the Change password page until it is replaced (`router.spec.ts`; tried in Chromium). The Tenants page lists tenant metadata (name, slug, status, active and invited users, created date), newest first, 25 to a page, with loading, empty and error states (`TenantsPage.spec.ts`; tried in Chromium against the real API). From the same page a Super Admin creates a tenant (dialog with client checks; a taken slug or email shows the server's reason and creates nothing) and suspends or reactivates one after a confirmation that names it (`TenantActions.spec.ts`). Tried in Chromium against the real API: a created tenant's invite arrived; after suspension the Org Admin's existing token and new sign-ins got 401; after reactivation sign-in worked. Missing: AI usage in the tenant metadata (needs `llm_call_logs`, Phase 9). |
| FR-AUTH-12 | TOTP-based two-factor authentication, optional per user and enforceable per role | COULD | Proposed | — | |
| FR-AUTH-13 | SSO (Google or Microsoft) | Out of scope | Out of scope | — | |

### Module 2 — Employee & Organisation

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-EMP-01 | Organisation settings: name, logo, time zone, financial year start, working days, default currency (INR) | MUST | Partial | `backend/tests/integration/test_organisation_settings.py` | `GET`/`PATCH /organisation/settings` (OA change, HR read; others 403; audited) for time zone, financial year start, working days, with currency read-only (INR). Every new tenant gets default settings. Missing: name and logo (`GET`/`PATCH /organisation`, needs the files service; API-19) and the settings screen. |
| FR-EMP-02 | CRUD for departments, designations and locations (soft delete; blocked while in use) | MUST | Partial | `backend/tests/integration/test_org_structure_api.py`, `backend/tests/integration/test_org_structure_tables.py`, `backend/tests/isolation/` | API done: list (every role), create, change and soft delete (OA and HR; others 403; other organisations' rows 404; audited), names unique among active rows (migration 0010). Missing: the "blocked while in use" check (not built: `organisation` may not read `employees`, ARCHITECTURE §4.2, so it needs a design decision), setting the department head (the column exists since migration 0011), the screens, and a check of the state code list against the ISO source. |
| FR-EMP-03 | Employee record with these field groups: identity (code, name, work email), job (department, designation, l… | MUST | Partial | `backend/tests/integration/test_employees_api.py`, `backend/tests/integration/test_employee_sensitive_api.py`, `backend/tests/integration/test_employee_tables.py`, `backend/tests/isolation/` | `POST /employees` (HR only; others 403) creates an `onboarding` employee with identity and job fields, a `joining` history entry and an audit entry, and can invite them with the Employee role (API-22). Restricted fields can be given on create or set with `PATCH /employees/{id}/sensitive` (HR only), encrypted per column with hints for PAN, UAN, ESI and bank account (API-23). `GET /employees/{id}` reads it, shaped by role (API-24). `PATCH /employees/{id}` (HR only) changes names, phone, probation end and job fields, appending a job history entry with a reason and date for job changes, with a version check (API-27; `backend/tests/integration/test_employee_update_api.py`). Tables: migrations 0011 and 0012 (DB-18, DB-19). Missing: the screens and the seed. |
| FR-EMP-04 | Employee lifecycle status: `onboarding → active → notice → exited` | MUST | Partial | `backend/tests/integration/test_employee_status_api.py`, `backend/tests/integration/test_employee_tables.py`, `backend/tests/isolation/` | Statuses and the exit-date rule are enforced by the table (migration 0011). `POST /employees/{id}/status` (HR only) allows only the listed transitions, needs a last working day and reason for notice and exit, deactivates the login on exit in the same transaction, and is audited (API-29). `GET /employees/{id}/job-history` lists job history newest first for HR and OA, and managers for their reporting tree (API-30; `backend/tests/integration/test_employee_job_history_api.py`). Missing: the screens. |
| FR-EMP-05 | Reporting line with cycle prevention (an employee cannot report to themselves or to a descendant) | MUST | Partial | `backend/tests/integration/test_employee_tables.py`, `backend/tests/integration/test_employee_update_api.py`, `backend/tests/isolation/` | The table rejects an employee reporting to themselves (migration 0011). `PATCH /employees/{id}` rejects a manager who is the employee or reports to them, directly or not (API-27; `backend/tests/integration/test_employee_update_api.py`). Missing: the screens. |
| FR-EMP-06 | Field-level access: sensitive fields (statutory, bank, salary, DOB, address) visible only to HR Manager and… | MUST | Partial | `backend/tests/integration/test_employee_profile_api.py`, `backend/tests/integration/test_employee_sensitive_api.py`, `backend/tests/integration/test_employee_reveal_api.py`, `frontend/src/features/employees/EmployeeProfilePage.spec.ts`, `frontend/src/features/employees/RestrictedDetails.spec.ts` | `GET /employees/{id}` returns role-shaped views: HR every field with hints, the employee their own profile with their hints, OA and managers (reporting tree) job and personal fields, others directory fields; fields outside a view are not serialised (API-24). Only HR sets Restricted fields; responses give hints, never values. `POST /employees/{id}/sensitive/{field}/reveal` returns one value in plain text to HR (any employee) or the employee (their own), with `Cache-Control: no-store`, audited with the field name only and limited to 30 per user per hour (API-26). Profile screen (`/employees/{id}`, linked from the directory): identity card and the fields of the caller's view; HR and the employee see Restricted fields masked (hints only, lock and "Restricted"); other views show a note that these are visible to HR and the employee only. "Reveal (logged)" fetches one value on request (never cached), shows it with "Revealed HH:MM · logged" for 60 seconds or until the page is left, and explains rate-limit and other failures. Missing: the job history and History tabs, and the "Viewing as" caption; the reveal time is shown in the browser's time zone, not the organisation's. |
| FR-EMP-07 | Employee self-service edits: contact and emergency details apply directly | SHOULD | Partial | `backend/tests/integration/test_employee_update_api.py` | `PATCH /employees/{id}` lets an employee change their own phone and emergency contact directly; other fields and other employees are 403; the emergency contact is stored encrypted and audited as "changed" (API-28). Missing: change requests for address, bank and statutory details (H16), and the screens. |
| FR-EMP-08 | Directory with search and filters (name, department, location), showing non-sensitive fields only | MUST | Partial | `backend/tests/integration/test_employee_directory_api.py`, `frontend/src/features/employees/EmployeesDirectoryPage.spec.ts` | API done: `GET /employees` (every role) with search over name, code and work email, filters by department, designation, location, manager and status, sort by name or joining date, paged; directory fields only, with each row's manager name (API-32); the Employee role lists active and notice employees only (API-25). Screen: People ops → Employees, with search, department, location and status filters (onboarding and exited offered only to roles that can see them), the DESIGN §13 columns, paging and the loading, empty, no-results and error states. Missing: no stacked-card layout below 1024 px, page-size menu or Playwright journey; department, designation and location names come from the first 100 of each list. |
| FR-EMP-09 | Org chart view built from reporting lines | SHOULD | Partial | `backend/tests/integration/test_employee_org_chart_api.py` | API done: `GET /employees/org-chart` (every role) returns active and notice employees with name, designation title and manager, for the organisation or a subtree, capped at 2,000 nodes (API-31). Missing: the org chart screen. |
| FR-EMP-10 | Employee documents: upload and view (offer letter, ID proof), with per-document visibility (HR-only, or HR… | SHOULD | Proposed | — | |
| FR-EMP-11 | Bulk import of employees via CSV with per-row validation errors (dry-run preview, then commit) | SHOULD | Proposed | — | |
| FR-EMP-12 | Audit: every create, update or exit of an employee record, recording which fields changed (old and new valu… | MUST | Partial | `backend/tests/integration/test_employees_api.py`, `backend/tests/integration/test_employee_sensitive_api.py` | Creating an employee is audited with the values set, and Restricted fields as "changed" on create and on `PATCH /employees/{id}/sensitive`. Missing: updates and exits (no such routes yet). |

### Module 3 — Attendance & Leave

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-ATT-01 | Web check-in and check-out (server timestamp; organisation time zone) | MUST | Proposed | — | |
| FR-ATT-02 | Daily attendance status computed deterministically: present / absent / half-day / on-leave / holiday / week… | MUST | Proposed | — | |
| FR-ATT-03 | Regularisation request (date, corrected times, reason) → manager approval → status recomputed | MUST | Proposed | — | |
| FR-ATT-04 | Monthly attendance summary per employee (payable days, loss-of-pay days), locked once a payroll run is appr… | MUST | Proposed | — | |
| FR-ATT-05 | Holiday calendar per organisation (optionally per location) | MUST | Proposed | — | |
| FR-LV-01 | Leave types configurable per organisation: name, code, paid/unpaid, annual quota, accrual (yearly upfront o… | MUST | Proposed | — | |
| FR-LV-02 | Leave policy assigned to employees (default per organisation; override per employee) | MUST | Proposed | — | |
| FR-LV-03 | Leave balance is a ledger | MUST | Proposed | — | |
| FR-LV-04 | Leave application validation: sufficient balance (unless unpaid), no overlap with existing leave, excludes… | MUST | Proposed | — | |
| FR-LV-05 | Approval flow: single-level (reporting manager) | MUST | Proposed | — | |
| FR-LV-06 | Accrual and year-end carry-forward run as idempotent scheduled jobs | MUST | Proposed | — | |
| FR-LV-07 | HR manual adjustment with a mandatory reason; audited | MUST | Proposed | — | |
| FR-LV-08 | Team leave calendar for managers; organisation calendar for HR | SHOULD | Proposed | — | |
| FR-LV-09 | Multi-level approval chains, configurable | COULD | Proposed | — | |
| FR-LV-10 | Biometric or GPS attendance integration | Out of scope | Out of scope | — | |

### Module 4 — Recruitment & ATS

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-ATS-01 | Job opening: title, department, location, employment type, openings, description, structured criteria (must… | MUST | Proposed | — | |
| FR-ATS-02 | Candidate: name, contact, resume file (PDF/DOCX; size limit 5 MB), source, linked job(s) | MUST | Proposed | — | |
| FR-ATS-03 | Fixed pipeline stages: Applied → Screening → Interview → Offer → Hired / Rejected | MUST | Proposed | — | |
| FR-ATS-04 | Interview record: date and time (entered manually), interviewers (employees), structured feedback (rating p… | SHOULD | Proposed | — | |
| FR-ATS-05 | Moving a candidate to Rejected or Offer is a human action only (see §11) | MUST | Proposed | — | |
| FR-ATS-06 | Hired candidate → "Convert to employee" pre-fills an employee draft (the entry point for module 12's workflow) | MUST | Proposed | — | |
| FR-ATS-07 | Candidate data retention: purge or anonymise rejected candidates after a configurable period (default 180 d… | SHOULD | Proposed | — | |
| FR-ATS-08 | Public careers page or apply form | COULD | Proposed | — | |
| FR-ATS-09 | Calendar or video-meeting integration; job-board posting | Out of scope | Out of scope | — | |

### Module 5 — Payroll & Compensation

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-PAY-01 | Salary components: earnings and deductions | MUST | Proposed | — | |
| FR-PAY-02 | Salary structure assigned per employee with an effective date (history preserved; revisions take effect fro… | MUST | Proposed | — | |
| FR-PAY-03 | Statutory rules as configurable, versioned rule tables with effective dates: PF (employee/employer rate and… | MUST | Proposed | — | |
| FR-PAY-04 | Loss of pay computed from the locked attendance summary (FR-ATT-04) | MUST | Proposed | — | |
| FR-PAY-05 | Income tax (TDS): entered manually as a monthly deduction per employee | MUST | Proposed | — | |
| FR-PAY-06 | Payroll run lifecycle: `draft → under_review → approved → locked` | MUST | Proposed | — | |
| FR-PAY-07 | Approval and lock require an HR Manager | MUST | Proposed | — | |
| FR-PAY-08 | Payslip PDF per employee per locked run, showing the components and the calculation basis | MUST | Proposed | — | |
| FR-PAY-09 | Monetary values use fixed-point decimals (never floats) | MUST | Proposed | — | |
| FR-PAY-10 | Payroll register export (CSV) for a locked run | SHOULD | Proposed | — | |
| FR-PAY-11 | Bank file generation, Form 16, arrears, full and final settlement, reimbursements | Out of scope | Out of scope | — | |

### Module 6 — Performance & OKR

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-PERF-01 | OKRs: an objective (owner, period, visibility) with 1–5 key results (metric type: % / number / boolean; sta… | MUST | Proposed | — | |
| FR-PERF-02 | Check-ins on key results: value update plus a comment, with history kept | MUST | Proposed | — | |
| FR-PERF-03 | Review cycle created by HR: period, participants, self-review form, manager-review form, rating scale (conf… | SHOULD | Proposed | — | |
| FR-PERF-04 | Review flow: self-review → manager review → shared with the employee → employee acknowledges | SHOULD | Proposed | — | |
| FR-PERF-05 | Continuous feedback notes (manager → report, private to HR, the manager and the employee) | COULD | Proposed | — | |
| FR-PERF-06 | 360 feedback, calibration, bell-curve normalisation | Out of scope | Out of scope | — | |

### Module 7 — Project / Task / Timesheet

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-PRJ-01 | Projects: name, client (free text), manager, members, status | MUST | Proposed | — | |
| FR-PRJ-02 | Tasks: title, project, assignee, status (todo/in-progress/done), due date | SHOULD | Proposed | — | |
| FR-PRJ-03 | Weekly timesheet: hours per project (and optionally per task) per day → submit → manager approves or rejects | MUST | Proposed | — | |
| FR-PRJ-04 | Approved timesheet hours are available as a workload signal for modules 13 and 14 | SHOULD | Proposed | — | |
| FR-PRJ-05 | Billing, invoicing, Gantt charts, dependencies | Out of scope | Out of scope | — | |

### Module 8 — Learning & Development

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-LND-01 | Course catalogue: title, description, external URL or uploaded file, duration, skills tagged (from the orga… | MUST | Proposed | — | |
| FR-LND-02 | Assign a course to an employee (by HR, a manager, or as an approved AI recommendation) with a due date | MUST | Proposed | — | |
| FR-LND-03 | Employee marks it complete; the manager or HR sees the completion status | MUST | Proposed | — | |
| FR-LND-04 | Quizzes, SCORM, certificates, content authoring | Out of scope | Out of scope | — | |

### Module 9 — LLM Integration

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-LLM-01 | Provider-agnostic interface with four capabilities: (a) text generation with streaming, (b) structured outp… | MUST | Proposed | — | |
| FR-LLM-02 | Per-feature model routing via configuration (feature → provider + model + parameters) | MUST | Proposed | — | |
| FR-LLM-03 | Timeouts, bounded retries with backoff on transient errors, and an optional fallback provider per feature | MUST | Proposed | — | |
| FR-LLM-04 | Structured-output validation: on a schema failure, retry once with the validation error; if it still fails… | MUST | Proposed | — | |
| FR-LLM-05 | Prompt templates are version-controlled files with an identifier and a version | MUST | Proposed | — | |
| FR-LLM-06 | LLM call log per call: tenant, user, feature, provider, model, prompt version, input/output token counts, l… | MUST | Proposed | — | |
| FR-LLM-07 | Per-tenant AI controls: master on/off, per-feature on/off, monthly token budget with a soft warning (80%) a… | MUST | Proposed | — | New tenants get the default settings (AI on, no feature overrides, 2,000,000 tokens a month; PRD D-16), but nothing reads or changes them yet. |
| FR-LLM-08 | PII minimisation: the data each feature may send is declared in an allow-list | MUST | Proposed | — | |
| FR-LLM-09 | AI usage dashboard for Org Admin (per tenant) and Super Admin (aggregate only) | SHOULD | Proposed | — | |
| FR-LLM-10 | Deterministic test doubles for providers in automated tests | MUST | Proposed | — | |

### Module 10 — AI HR Copilot & RAG

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-RAG-01 | HR or Org Admin uploads policy documents (PDF, DOCX, MD, TXT; ≤ 20 MB) with title, category, audience (all… | MUST | Proposed | — | |
| FR-RAG-02 | Asynchronous ingestion pipeline: extract text → chunk with structure awareness (keep headings and section n… | MUST | Proposed | — | |
| FR-RAG-03 | Retrieval is filtered in the database query by `organisation_id` AND the caller's allowed audiences, before… | MUST | Proposed | — | |
| FR-RAG-04 | Answers must include citations (document title, section or page, link to the source passage) | MUST | Proposed | — | |
| FR-RAG-05 | Refusal when not grounded | MUST | Proposed | — | |
| FR-RAG-06 | Tools (read-only, scoped to the caller): `get_my_leave_balance`, `get_my_upcoming_leaves`, `get_my_attendan… | MUST | Proposed | — | |
| FR-RAG-07 | The Copilot cannot take write actions (it cannot apply for leave or change data) | MUST | Proposed | — | |
| FR-RAG-08 | Streaming responses; conversation history per user (persisted, deletable by the user); thumbs-up/down feedb… | MUST | Proposed | — | |
| FR-RAG-09 | Prompt-injection hardening: retrieved text is treated as data, not instructions | MUST | Proposed | — | |
| FR-RAG-10 | Document versioning: replacing a document re-indexes it, and old chunks are removed | MUST | Proposed | — | |
| FR-RAG-11 | Evaluation set: ≥ 30 questions with expected source sections (including ≥ 5 unanswerable and ≥ 3 cross-audi… | MUST | Proposed | — | |
| FR-RAG-12 | HR view: most-asked topics and unanswered questions (to identify policy gaps) | COULD | Proposed | — | |

### Module 11 — AI Recruitment Intelligence

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-AIR-01 | Resume parsing → structured profile (skills, experience entries with dates, education, certifications, tota… | MUST | Proposed | — | |
| FR-AIR-02 | Blind scoring: the scoring input excludes name, email, phone, photo, address, gender, age or DOB, marital s… | MUST | Proposed | — | |
| FR-AIR-03 | Match score per criterion: met / partially met / not met / no evidence, each with quoted evidence from the… | MUST | Proposed | — | |
| FR-AIR-04 | Semantic pre-ranking (embedding similarity between the job criteria and the profile) for large candidate pools | SHOULD | Proposed | — | |
| FR-AIR-05 | Ranking is advisory | MUST | Proposed | — | |
| FR-AIR-06 | JD draft generation from title, level and criteria; the human edits before publishing | SHOULD | Proposed | — | |
| FR-AIR-07 | Interview question generation per candidate (criteria plus identified gaps) | SHOULD | Proposed | — | |
| FR-AIR-08 | Every AI score is stored with prompt version, model, timestamp and evidence, so re-runs are comparable and… | MUST | Proposed | — | |
| FR-AIR-09 | Evaluation: on a labelled set of ≥ 20 synthetic resumes against 2 jobs, report the agreement between AI per… | MUST | Proposed | — | |

### Module 12 — Multi-Agent HR System

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-AGT-01 | Workflow "Onboard new hire", started by HR from a Hired candidate or a draft employee | MUST | Proposed | — | |
| FR-AGT-02 | Graph nodes: Supervisor/Planner → Records agent (drafts the employee record fields from candidate and offer… | MUST | Proposed | — | |
| FR-AGT-03 | Output is a set of proposed actions (typed: `create_employee`, `assign_leave_policy`, `assign_course`, `cre… | MUST | Proposed | — | |
| FR-AGT-04 | HR approves, edits or rejects each action individually | MUST | Proposed | — | |
| FR-AGT-05 | Workflow state is persisted (LangGraph checkpointer on Postgres), so a paused workflow survives restarts an… | MUST | Proposed | — | |
| FR-AGT-06 | Run trace visible to HR: steps, tools called, outcome; failures shown per step with a retry option | SHOULD | Proposed | — | |
| FR-AGT-07 | Guardrails: a maximum number of steps and tool calls per run, a token budget per run, and a tool allow-list… | MUST | Proposed | — | |
| FR-AGT-08 | A second workflow (for example offboarding) | COULD | Proposed | — | |

### Module 13 — Predictive Workforce Intelligence

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-PRED-01 | Attrition-risk model (scikit-learn logistic regression baseline and XGBoost) trained offline | MUST | Proposed | — | |
| FR-PRED-02 | Scoring uses only features available in HRFlow's schema (tenure, leave usage, loss-of-pay days, timesheet o… | MUST | Proposed | — | |
| FR-PRED-03 | Each score is shown as a band (low/medium/high), not a precise probability, with the top contributing facto… | MUST | Proposed | — | |
| FR-PRED-04 | Visible to HR Manager (individual level, audited on access) and to Org Admin | MUST | Proposed | — | |
| FR-PRED-05 | A permanent disclaimer: "Advisory only | MUST | Proposed | — | |
| FR-PRED-06 | Scheduled batch scoring (weekly) with model-version tracking | SHOULD | Proposed | — | |
| FR-PRED-07 | Headcount or leave-demand forecasting | Out of scope | Out of scope | — | |

### Module 14 — AI Performance & Skills Intelligence

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-SKL-01 | Organisation skill taxonomy (name, category, synonyms), seeded and editable by HR | MUST | Proposed | — | |
| FR-SKL-02 | AI-extracted skills shown as suggestions; the employee or manager confirms before they are added to the pro… | MUST | Proposed | — | |
| FR-SKL-03 | Role skill profile (designation → required skills with target level) | MUST | Proposed | — | |
| FR-SKL-04 | Course recommendations for gaps (from the module 8 catalogue) | SHOULD | Proposed | — | |
| FR-SKL-05 | Review draft summary from OKR progress and feedback notes | SHOULD | Proposed | — | |

### Module 15 — AI Workflow Automation & Decision Support

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-AUTO-01 | Automation rules from a fixed set of trigger types: probation end in N days, approval pending > N days, doc… | MUST | Proposed | — | |
| FR-AUTO-02 | Rules evaluated by an idempotent scheduled job; executions logged | MUST | Proposed | — | |
| FR-AUTO-03 | Decision brief on a leave-approval screen: team members on leave in the same period, project deadlines in t… | SHOULD | Proposed | — | |
| FR-AUTO-04 | The decision brief makes no approve/reject recommendation | MUST | Proposed | — | |

### Supporting capabilities

| ID | Requirement (short) | Priority | Status | Evidence | Notes |
|---|---|---|---|---|---|
| FR-DOC-01 | Central file service: upload validation (type by content, not only by extension; size limits), virus scanni… | MUST | Proposed | — | |
| FR-NOT-01 | In-app notification centre (unread count, mark read, deep links) | MUST | Proposed | — | |
| FR-NOT-02 | Transactional email for invites, password resets, approval requests and decisions, payslip published | MUST | Partial | `backend/tests/integration/test_email_outbox.py` | `email_outbox` table (migration 0006) and `core/email.queue_email`, which writes a pending email in the caller's transaction. The worker's sender (`core/email.send_due`, every 30 s, or at once after `nudge_sender`) finds due rows across organisations (migration 0007, DB-13), claims each with a 5-minute lease, sends it over SMTP (STARTTLS, TLS, or plain for Mailpit only) with a Message-ID from the outbox ID, retries 5 attempts with waits of 1, 5, 15 and 60 minutes (API-11), and clears parameters once sent or failed (API-12). Tested against Mailpit (`tests/integration/test_email_sender.py`, `tests/unit/test_email_message.py`). Templates are owned by their modules and passed to the sender by the worker: `password_reset` (part 3g-1) and `invite` (part 3g-2) are registered. Missing: the other templates (approval request, decision, payslip published, welcome; a queued email without a template fails as 'template not available'), and the email log endpoints. |
| FR-NOT-03 | Per-user email preferences for non-critical notifications | COULD | Proposed | — | |
| FR-AUD-01 | Append-only audit log: who (user, role), what (action, entity type, entity ID), when, tenant, IP, user agen… | MUST | Partial | `tests/integration/test_audit.py` | Table and writer exist (actor, roles, action, entity, outcome, request ID, change summary with sensitive fields as "changed"). No feature records entries yet; IP and user agent are not yet passed by any caller. |
| FR-AUD-02 | Audit viewer for Org Admin and HR Manager with filters (actor, entity, action, date) | MUST | Proposed | — | |
| FR-AUD-03 | Audit entries cannot be edited or deleted through the application | MUST | Partial | `tests/isolation/test_tenant_isolation.py`, `test_rls_coverage.py` | Edits and deletes are refused by database grants (app role has INSERT and SELECT only). Configurable retention is not built. |
| FR-ANL-01 | Role-based home dashboards | MUST | Proposed | — | |
| FR-CMP-01 | Privacy notice shown on first login (what data is collected and why, AI processing disclosure) | MUST | Partial | `backend/tests/integration/test_me_and_privacy.py`, `backend/tests/isolation/` | API done: the notice text (`app/core/data/privacy_notice.md`, version `2026-12-v1`, API-15; covers data held and why, who sees it, AI processing, retention), `GET /privacy-notice`, `POST /privacy-notice/acknowledge` (current version only; append-only record), and the request check: until the current notice is acknowledged, every route except `/auth/*`, `/me` and `/privacy-notice/*` returns 403 `privacy-ack-required` (the default `CurrentUser` dependency, so new routes get it). The notice screen gates the app: a tenant user who has not acknowledged the current version is sent to it from any page (and brought back after), sees the notice rendered from Markdown without `v-html` (`SafeMarkdown`), and can acknowledge or sign out; a newer version released meanwhile is reloaded. Changing the password stays possible. Afterwards the notice stays readable at `/privacy-notice` (`PrivacyNoticePage.spec.ts`, `router.spec.ts`, `SafeMarkdown.spec.ts`, `markdown.spec.ts`); tried in Chromium against the real API. Playwright journey J1 shows the gate to a new Org Admin, checks it with axe and acknowledges it (`frontend/e2e/j1-onboarding.spec.ts`). Super Admins have no privacy gate: they hold no tenant data and get 404 from tenant routes, `/privacy-notice/*` included (API-17). |
| FR-CMP-02 | Employee "My data" view: all personal data held about them, exportable as JSON/CSV | SHOULD | Proposed | — | |
| FR-CMP-03 | Data deletion or anonymisation for exited employees and rejected candidates after the retention period, run… | SHOULD | Proposed | — | |
| FR-CMP-04 | The product states that it is *designed with India's Digital Personal Data Protection Act, 2023 principles… | MUST | Proposed | — | |
| FR-ADM-01 | Org Admin settings: organisation profile, users and roles, leave and attendance settings, payroll settings… | MUST | Partial | `backend/tests/integration/test_organisation_settings.py`, `backend/tests/integration/test_user_management.py` | APIs for users and roles (FR-AUTH-06) and for organisation settings: leave year start, attendance thresholds (full and half day minutes), LOP proration and retention periods (DATABASE §9.6). Missing: organisation profile, AI settings (FR-LLM-07), automation rules, and every settings screen. |
| FR-ADM-02 | Super Admin console: tenants, platform health (service status, queue depth), aggregate AI usage | MUST | Partial | `backend/tests/integration/test_platform_tenants.py` | Tenants API done (see FR-AUTH-11). The console lists, creates, suspends and reactivates tenants (see FR-AUTH-11). Missing: `GET /platform/health`, `GET /platform/ai-usage` and their screens. |

## Success criteria and measurements (PRD §19.3)

| ID | Criterion | Result | Date / source |
|---|---|---|---|
| SC-01 | Tenant-isolation test suite | Not yet measured | — |
| SC-02 | Payroll golden tests and leave-engine tests, ≥ 90% coverage | Not yet measured | — |
| SC-03 | RAG evaluation (≥ 30 questions) | Not yet measured | — |
| SC-04 | Resume criterion-scoring agreement (≥ 20 resumes) | Not yet measured | — |
| SC-05 | Human-approval gates | Not yet measured | — |
| SC-06 | E2E journeys J1–J6 | J1 (Phase 3 steps: tenant creation to the Org Admin's first sign-in) passed locally with `make e2e`, 18 Dec 2026; J1's Phase 4 steps and J2–J6 not built | `frontend/e2e/j1-onboarding.spec.ts` |
| SC-07 | Performance (NFR-PERF-01, NFR-PERF-02) | Not yet measured | — |
| SC-08 | Security self-assessment (ASVS L1, dependency audit) | Not yet measured | — |
| SC-09 | Deployment (HTTPS URL, backups, restore test) | Not yet measured | — |

## Infrastructure

| Item | Status | Notes |
|---|---|---|
| Repository layout (ARCHITECTURE §3) | Partial | `backend/`, `frontend/`, `infra/compose`, `infra/scripts`, `.github/` and `docs/` (project documents, adr, api, evals, model-cards) exist; ADRs A-01 to A-13 recorded. `infra/postgres/init` and `backend/migrations` exist. `ml/`, `infra/caddy` and module packages are added by the phases that use them. |
| Backend foundation (config, logging, errors, DB engine, Redis, health) | Partial | Typed settings, structured logs with request IDs, problem+json errors, `/health/live` and `/health/ready` with tests. Tenant context, auth, permissions, audit and background jobs are described in their own rows; storage and email are later phases. Field encryption (DATABASE §9.2, NFR-SEC-05): `FieldCipher` in `core/security.py` encrypts with AES-256-GCM, binding each value to its table, column, row and organisation, with key IDs for rotation; keys come from `FIELD_ENCRYPTION_KEYS` (`tests/unit/test_field_encryption.py`). `employee_sensitive` uses it (API-23); the rotation re-encrypt job is not built. Settings errors never echo the rejected value. |
| Frontend foundation (tokens, routing, shared components) | Partial | DESIGN §2 tokens as Tailwind theme, self-hosted Inter, AppShell, AuthLayout, base routes (home, not found, sign-in) with a session guard, HfButton, HfBadge, HfInput, PageHeader, formatters, masking, status-tone map. The API client is typed from the generated OpenAPI schema (`frontend/openapi.json` → `src/api/schema.d.ts`); CI fails when either is stale (`backend/tests/unit/test_openapi.py` and the frontend job). Pinia holds the session. Forms use VeeValidate 4 with Zod 4 through a small adapter (`src/lib/typedSchema.ts`), plus HfInput (hint and error) and FormAlert. The router holds account gates (password change, privacy notice) and, when a session ends on an app page, goes to sign-in, with a confirmation after a password change. A session that expires while the user works (its refresh is refused) opens the session-expired dialog over the page instead (DESIGN §9.3, D-D16): the page and anything typed stay, the user signs in again with the password or signs out, and every query is fetched again after sign-in (`SessionExpiredDialog.spec.ts`, `session.spec.ts`, `query.spec.ts`); tried in Chromium against the real API with a half-filled Create tenant dialog. Saves that fail because the session ended say so. `SafeMarkdown` renders trusted server Markdown (headings, paragraphs, lists, bold) as text nodes; the full sanitising renderer for AI output (ARCHITECTURE §12.3) is still to come. The shell has a grouped, permission-aware sidebar with Lucide icons (`src/app/navigation.ts`), a Reka UI user menu (email, roles, organisation, Change password, Sign out; keyboard-operable), and the 403 state for pages whose `meta.permission` the user lacks. Server data uses TanStack Query (GETs retried once, mutations never; the cache is cleared when a session ends). Missing: the collapsible sidebar (DESIGN §4.2 rule 6), mobile navigation (§4.4), the top-bar search, notifications and Copilot button, and skeleton timing (§9.1). |
| Docker Compose (dev and prod) | Partial | Dev stack: Postgres 17 + pgvector (roles created on init), Redis, migrate job, API, worker (`saq app.worker.settings`), Mailpit (http://localhost:8025), web (`make dev`). The worker service is validated with `docker compose config` and its command was run outside Docker; the worker container itself has not been run yet. MinIO and the prod file arrive with the phases that use them. |
| CI (lint, types, tests, isolation, E2E, audits) | Partial | On every PR: ruff, mypy strict, pytest (real Postgres, Redis and Mailpit), ESLint, Prettier, vue-tsc, Vitest, build, backend image build, public-env check, Compose validation, pip-audit, pnpm audit (high). Migrations are applied, reversed and re-applied; the isolation suite (RLS coverage of every table, organisations isolation) runs with pytest. E2E: `make e2e` runs the Playwright journeys (J1 so far) with axe checks against a fresh database, Redis, Mailpit, the real api and worker (part 3i-6); failure screenshots are kept 7 days. Branch protection: owner to enable (README). |
| Database migrations, RLS, roles | Partial | Roles `hrflow_owner`, `hrflow_app`, `hrflow_platform` (no BYPASSRLS); Alembic as owner; `app_current_org()`, `app_current_user()`, `set_updated_at()`; `organisations` with forced RLS and its DATABASE §8.3 policies; registry test fails on any table without RLS. Tests: `tests/isolation/`, `tests/integration/test_migrations.py`. The app opens every transaction through `Database.transaction(TenantContext)` (`SET LOCAL` via `set_config`), and Super Admin queries through a separate `PlatformDatabase` (`tests/integration/test_tenant_transactions.py`). Migration 0002 adds `users`, `user_roles`, `organisation_settings` and `files` with forced RLS and composite tenant foreign keys; the isolation suite runs cross-tenant read, insert, update, delete and move attempts against every registered tenant table, plus cross-tenant foreign-key attempts (`tests/isolation/test_tenant_isolation.py`). Migration 0003 adds `audit_logs` (app role INSERT and SELECT only, checked by `test_app_role_grants_match_the_registry`) and `background_jobs`; `core/audit.record` writes entries in the caller's transaction with sensitive fields recorded only as "changed" (`tests/integration/test_audit.py`). `background_jobs` is used by `core/jobs` (see Background jobs). Platform-level audit events and platform jobs (`organisation_id` NULL) are not yet reachable by any role; the platform role gets access with the platform module. Migration 0004 adds `refresh_tokens` and `user_tokens` (no app grant; reached only through nine `SECURITY DEFINER` auth functions with a fixed search path, checked by `test_security_definer_functions_are_the_listed_ones`) and `privacy_acknowledgements`. Migration 0005 adds a tenth definer function, `jobs_stale_queued` (DB-11), with a SELECT-only `jobs_definer` owner policy on `background_jobs`. Migration 0006 adds `email_outbox` (tenant table, registered in the isolation suite; DB-12). Migration 0007 adds an eleventh definer function, `email_due_outbox` (DB-13), with a SELECT-only `email_definer` owner policy. Migration 0010 adds `departments`, `designations` and `locations` (soft delete, names unique among active rows; DB-17), registered in the isolation suite. Migration 0011 adds `employees`, `employee_sensitive` and the append-only `employee_job_history`, plus `departments.head_employee_id` (DB-18), registered in the isolation suite. 0012 lets `employee_job_history` hold several entries for one date, so a same-day change can be corrected (DB-19). `purge_expired` (DATABASE §8.5) is not built yet. |
| Background jobs (ARCHITECTURE §10.9, API §2.5) | Partial | SAQ behind `core/jobs` (A-01 as amended, ADR 0014). `enqueue` writes the `background_jobs` row in the caller's transaction (idempotency key per organisation and job type); `dispatch` queues the job's IDs after commit and logs, without raising, if Redis is down. `app/worker.py` claims the row in the job's tenant context, runs the handler for its type, retries up to 3 attempts with backoff and stores only a safe error summary. `GET /jobs/{id}` (`jobs.job.read`: own for every role, org for OA and HR; other users' and other organisations' jobs return 404). Tests: `tests/integration/test_jobs.py`. A sweep in the worker (cron, every minute) re-dispatches tenant jobs still `queued` after 2 minutes, at most 500 per run, through the definer function `jobs_stale_queued` (migration 0005, DB-11; `tests/integration/test_job_sweep.py`). Missing: no job types are registered yet (the email sender is the first); a job cancelled by its timeout stays `running` (see Known limitations). |
| Synthetic seed data (3 tenants) | Partial | `make seed` creates 3 fictional organisations with the platform role and their default settings through the organisation service, idempotently, and is refused in production (`tests/integration/test_seed.py`). Users, employees and history are added by later phases through their services. |
| Deployment (VM, Caddy, GHCR) | Proposed | |
| Backups and restore test | Proposed | |

## Known limitations

- Reloading the Reset password or Accept invite page after opening an emailed link shows the invalid-link state, because the page removes the token from the address bar; opening the email link again works.
- The working endpoints are sign-in, password recovery, invites, users and roles, `/me`, the privacy notice, organisation settings, departments, designations, locations and job status. Only sign-in, sign-out, password recovery, invite acceptance, change password, the privacy notice, tenant management, the employees directory and the employee profile have screens so far. Other requirements marked Partial have database tables or core building blocks only; everything else is design only.
- Super Admins cannot use forgot or reset: a Super Admin who loses the password needs an operator with database access. Their `last_login_at` is not recorded.
- Background jobs: a job that SAQ cancels on its timeout is retried by SAQ, but if its last attempt times out the `background_jobs` row stays `running`. A job whose dispatch failed waits up to about 3 minutes for the sweep.
- Email: a send interrupted during its fifth and last attempt stays `sending` (it is not sent again, and not marked `failed`).
- Password recovery: a forgot request for an active account does a little more work (a token and an outbox row) than one for an unknown email, so response times differ by a few milliseconds. The answer itself is identical; not yet measured.
- Invites: because emails are unique across organisations (DB-01), inviting an address that has an account in another organisation returns 409, which tells the Org Admin that the address is registered somewhere (API-14).
- Creating a tenant creates its default settings, but not yet its leave types or salary components (DATABASE §11.2): each arrives with the module that owns it (API-18). A tenant created before part 4a has no settings row, so its settings answer 404; `make db-reset` (or `make seed` for the demo tenants) fixes a local database.
- `pnpm audit` reports 4 moderate-severity advisories in development dependencies (CI fails only on high or critical); to be reviewed when dependencies are next upgraded.

## Open decisions

- PRD **D-03**: feedback from the 12 Dec analysis review.
- **Malformed IDs**: API §2.1 says a malformed ID in the path returns 404, but every route with an ID returns 422 (and `test_job_status_rejects_a_malformed_id` expects 422). To be fixed in one place, in its own PR, once the owner confirms 404.
