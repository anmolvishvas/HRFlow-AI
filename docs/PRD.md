# HRFlow AI — Product Requirements Document (PRD)

> **Working name:** HRFlow AI — An Intelligent Human Resource Management and Workforce Intelligence Platform Powered by Generative AI, Large Language Models and Autonomous AI Agents
> **Document status:** v0.4 — all decisions in §17 approved as recommended (16 Dec 2026), except D-03, which needs input from the owner. D-16 was decided by the owner on 18 Dec 2026
> **Date:** 16 Dec 2026
> **Owner:** Project author (solo developer)
> **Context:** MCA Semester 4 Major Project, Parul University. Independent project built outside any employer; it contains no confidential employer information and must never reference any.
> **Repository:** `github.com/anmolvishvas/HRFlow-AI`

---

## 0. How to use this document

This PRD is the **source of truth** for the coding agent and the developer.

- **Implementation status:** the repository is empty (greenfield, no commits as of 16 Dec 2026). **Every requirement in this document is `Proposed`.** Nothing here is implemented.
- **Status labels** for later updates: `Implemented` (merged, tested, demoable) · `Partial` (some acceptance criteria met; the gaps listed) · `Proposed` (not started). Never mark a requirement `Implemented` without a passing test or a reproducible demo.
- **Priority labels:** `MUST` (MVP; the review fails without it) · `SHOULD` (planned for the tier; cut only under schedule pressure) · `COULD` (stretch; build only if ahead).
- **Tags:** `[ASSUMPTION]` is a fact assumed without confirmation. `[DECISION]` needs owner approval; see §17. `[RISK]` is a known risk; see §18.
- **Coding-agent rules:**
  1. Read the existing code and docs before changing anything.
  2. Do not add features that are not in this PRD.
  3. Prefer small, incremental, tested steps.
  4. Update the status labels truthfully.
  5. If a requirement is ambiguous or conflicts with another, stop and ask. Do not guess.

---

## 1. Problem statement

Small and mid-sized organisations (about 20–500 employees) run HR on spreadsheets, email and several disconnected tools. This causes five problems:

1. **Fragmented data.** Employee, attendance, leave, payroll, recruitment and performance data sit in separate tools. Answering a simple question ("who is on leave next week on my team?") takes manual work.
2. **Error-prone, rule-heavy processes.** Leave accrual, loss-of-pay and payroll calculations are done by hand. Errors in these processes hurt trust and can create legal exposure.
3. **HR is a bottleneck for policy questions.** Employees ask HR the same policy questions again and again ("how many casual leaves carry forward?"). The answers already exist in documents that nobody reads.
4. **Recruitment screening is slow and inconsistent.** Recruiters skim hundreds of resumes by hand and judge them against criteria that are often unstated.
5. **No forward-looking insight.** Attrition, skill gaps and workload problems are noticed only after the damage is done.

Existing HRMS products solve parts 1–2. Few use generative AI **responsibly**: grounded in the organisation's own documents, explainable, and with humans approving consequential decisions.

## 2. Value proposition

> **One multi-tenant HR platform where deterministic engines handle the rules, and AI handles the language, the search and the insight, always grounded, explainable and human-approved.**

| For | Value |
|---|---|
| **Organisations** | One system of record for people operations, with strict data isolation between organisations. |
| **HR Managers** | Rule-correct leave and payroll; fewer repetitive queries; AI-drafted documents and summaries they review and approve. |
| **Recruiters** | Faster, more consistent, explainable resume screening against explicit criteria, with blind scoring. |
| **Managers** | Team attendance, leave, OKRs and timesheets in one place; AI decision briefs on pending approvals. |
| **Employees** | Self-service for leave, attendance, payslips and goals; an HR Copilot that answers policy questions with citations. |

**Differentiator (for the academic evaluation):** a defensible split between **deterministic logic** (payroll, leave, permissions) and **AI** (unstructured text, retrieval, prediction). Every AI feature is justified, explainable, auditable and gated by a human.

## 3. Target users and personas

| Persona | Description | Primary goals |
|---|---|---|
| **Platform operator** (Super Admin) | Runs the HRFlow platform itself. | Onboard organisations; monitor platform health and AI usage. Must not browse tenant employee data. |
| **Org Admin** | IT/admin owner of one organisation's account. | Configure the organisation, users, roles, policies and AI settings. |
| **HR Manager** | Runs HR operations for the organisation. | Employee lifecycle, leave and attendance policy, payroll runs, performance cycles, policy documents. |
| **Recruiter** | Owns hiring. | Job postings, candidate pipeline, screening, interviews. |
| **Manager** | Leads a team (has direct reports). | Approve leave, timesheets and regularisations; run reviews; track OKRs; see team insights. |
| **Employee** | Every staff member. | Self-service: profile, attendance, leave, payslips, goals, learning, HR Copilot. |

`[ASSUMPTION]` The primary market is Indian SMEs: INR currency, Indian statutory payroll concepts, organisation-level time zone (default Asia/Kolkata), English UI only.

---

## 4. User roles

Roles are **additive**: one user can hold several. For example, an HR Manager is also an Employee, and a Manager is also an Employee. Every user except a Super Admin belongs to exactly one organisation (tenant) and has an Employee record.

| Role | Scope | Notes |
|---|---|---|
| **Super Admin** | Platform (cross-tenant) | Manages tenants, plans, platform AI settings and platform health. **No default access to tenant employee or personal data.** Support access to a tenant is out of scope for the MVP. |
| **Org Admin** | One organisation | Organisation settings, users and roles, AI settings, audit-log viewer, integrations. Has HR-level read access. Payroll approval goes to HR Manager unless `[DECISION D-11]` says otherwise. |
| **HR Manager** | One organisation | Full HR operations across the organisation, including payroll and sensitive personal data. |
| **Recruiter** | One organisation | Recruitment module only, plus a basic employee directory. No access to payroll, performance or personal sensitive data. |
| **Manager** | Direct and indirect reports (reporting tree) | Team-scoped approvals and views. Derived from the reporting line plus a role flag. |
| **Employee** | Self | Own data and self-service only, plus the organisation directory (non-sensitive fields). |

**Permission model.** RBAC with fine-grained permission strings (for example `leave.request.approve`). Roles map to permission sets, and each grant carries a **data scope**: `own` · `team` · `org` · `platform`. The server enforces every check; the UI hides controls only as a convenience.

`[DECISION D-01]` Custom roles: the MVP ships with the six fixed roles above. A UI for custom roles is `COULD`.

---

## 5. Module tiering (proposal; requires approval)

### 5.1 Capacity reality check

| Window | Dates | Calendar time | Purpose |
|---|---|---|---|
| Analysis review | 12 Dec 2026 | **already passed** | — |
| → Design review | 16 Dec → 9 Jan 2027 | ~3.5 weeks (includes year-end holidays) | Design artefacts **plus** the foundation build |
| → Development review (60–70%) | 9 Jan → 30 Jan | **3 weeks** | Tier 1 core working |
| → Testing/deployment review | 30 Jan → 27 Feb | 4 weeks | Tier 1 complete; Tier 2 and Tier 3 slices; deployment |
| → Final submission | 27 Feb → 13 Mar | 2 weeks | Hardening, report, **no new features** |

About **12.5 calendar weeks** remain. **Confirmed capacity (D-02): about 25 hours a week, roughly 310 hours in total.** That total includes documentation, report writing and review presentations.

Estimated budget (planning figures, not commitments):

| Bucket | Share | Hours |
|---|---|---|
| Design documents, report, review preparation, demo video | ~15% | ~45 h |
| Build and test: Tier 1 | ~55% of build | ~145 h |
| Build and test: Tier 2 | ~30% of build | ~80 h |
| Build and test: Tier 3 | ~15% of build | ~40 h |

> ⚠️ 25 h a week is the **low end** of the original assumption, so there is no slack. Review progress weekly against this PRD. Start the §5.4 cut order as soon as any phase in §20 slips by more than 3 working days. Do not wait for a review date to find out.

> ⚠️ **Scope flag: 15 modules at uniform depth is unrealistic for one developer in this window.** Even with tiering the plan is tight. It is achievable only if (a) the foundation build starts **before** the design review, (b) Tier 3 modules stay strictly thin, and (c) the cut order in §5.4 is followed without hesitation. "60–70% development" on 30 Jan is defined below as 60–70% of the **tiered** scope, not 60–70% of all 15 modules at full depth. Confirm with your guide that this interpretation is acceptable.
>
> ⚠️ **The 12 Dec analysis review has already passed.** Any feedback from it must be folded into this PRD before the design review. `[DECISION D-03]`

### 5.2 Proposed tiers

| Tier | Meaning | Rough share of effort |
|---|---|---|
| **Tier 1: full depth** | Complete feature set as specified; edge cases; tests; polished UI states. | ~55% |
| **Tier 2: solid but simpler** | Core workflow end to end with real persistence and permissions; fewer options and configurations. | ~30% |
| **Tier 3: thin vertical slice** | One real end-to-end path (UI → API → DB/AI → UI). No mocks, but minimal breadth. | ~15% |

| # | Module | Tier | Justification |
|---|---|---|---|
| 1 | Authentication & Access | **Tier 1** | Foundation for multi-tenancy and RBAC. Every module depends on it, and isolation is a non-negotiable principle. It must be correct first, and it must be done before the design review. |
| 2 | Employee & Organisation | **Tier 1** | System of record. Every other module references employees, departments and reporting lines. |
| 3 | Attendance & Leave | **Tier 1** | The best showcase of deterministic rule logic (accrual, balances, approvals). High daily use. It feeds payroll (loss of pay) and analytics. Its scope is bounded and well understood. |
| 9 | LLM Integration | **Tier 1** | Shared platform layer for every AI module (8 consumers). Building it once, properly, prevents duplicated, untestable AI code. Must be ready by mid-January. |
| 10 | AI HR Copilot & RAG | **Tier 1** | The flagship AI feature and the clearest academic contribution: grounded RAG with citations and access control. Best demonstration of "RAG only where grounding is needed". |
| 11 | AI Recruitment Intelligence | **Tier 1** | High-value, demoable AI with a clear evaluation story (structured extraction, explainable matching, blind scoring). Built on 9 with moderate extra effort. Depends on a Tier 2 ATS (module 4). |
| 4 | Recruitment & ATS | **Tier 2** | Needed as the substrate for 11. A simple job → candidate → stage pipeline is enough. Scheduling integrations and career portals add effort but little academic value. |
| 5 | Payroll & Compensation | **Tier 2** | Important for the "deterministic, not LLM" principle, but full Indian statutory payroll (complete TDS, state-wise rules, arrears, Form 16) is a product in itself. A configurable salary structure, loss of pay from attendance, configurable PF/ESI/PT tables, a draft → approve → lock run and payslips demonstrate the principle without the long tail. |
| 6 | Performance & OKR | **Tier 2** | Needed as the data source for 14. A review cycle plus OKRs with check-ins is enough. 360 feedback and calibration are out. |
| 12 | Multi-Agent HR System | **Tier 2** | Headline feature, but **one** genuine multi-step workflow (new-hire onboarding orchestration) with a human approval gate is worth more than several shallow "agents". Starts only after 9 is stable. |
| 7 | Project / Task / Timesheet | **Tier 3** | Peripheral to HR. Slice: projects → tasks → weekly timesheet → manager approval. It exists mainly to feed workload signals into 13 and 14. |
| 8 | Learning & Development | **Tier 3** | Slice: course catalogue → assignment → completion. It provides the recommendation target for 14 and the onboarding step for 12. |
| 13 | Predictive Workforce Intelligence | **Tier 3** | There is no real historical data, so the model can only be a demonstration of an explainable pipeline (see `[RISK R-04]`). Slice: attrition-risk scoring with feature-level explanations, shown to HR only. Deterministic workforce analytics (headcount, attrition rate, leave utilisation) belong to the analytics dashboards, not to this module. |
| 14 | AI Performance & Skills Intelligence | **Tier 3** | Slice: skill extraction to the organisation taxonomy → gap against role → recommended courses (from 8). Plus an AI review-draft summary for managers. |
| 15 | AI Workflow Automation & Decision Support | **Tier 3** | It **overlaps with 12**; see `[DECISION D-04]`. Slice: deterministic rule-based automations (scheduled triggers → notifications or tasks) plus an AI "decision brief" on pending approvals. |
| — | Supporting: documents, notifications, analytics dashboards, audit logs, compliance, admin | **Tier 1 for audit logs and notifications; Tier 2 for the rest** | Audit logging is a non-negotiable principle and must be built into the foundation. The others are built incrementally as modules need them. |

**D-05: Approved by the owner on 16 Dec 2026.** The tiering above is binding. Changing it requires an update to this PRD.

### 5.3 Definition of "60–70% complete" for the 30 Jan review

By 30 Jan 2027 the following must be `Implemented`:

- Modules 1, 2, 3 and 9 complete.
- Module 10 working end to end.
- Module 4 basic pipeline working.
- Module 11 resume parsing working.
- Audit log and in-app notifications working.
- Deployed to a staging URL.

Everything else may still be `Proposed` or `Partial`.

### 5.4 Cut order if behind schedule (cut from the top)

1. Module 15 → merge its decision brief into module 12 and drop the automations.
2. Module 7 → timesheets only (no projects or tasks UI; projects seeded).
3. Module 14 → skills extraction and gap only (drop the review-draft assistant).
4. Module 13 → replace the ML model with a transparent rule-based risk score, labelled as such.
5. Module 6 → OKRs only (drop review cycles).
6. Module 5 → drop ESI/PT; keep the salary structure, loss of pay and payslips.

**Never cut:** tenant isolation, RBAC, audit logging, human-approval gates, citations in RAG, tests for the payroll and leave engines.

---

## 6. Core user journeys

Each journey must work end to end in the final demo. Journeys J1–J6 are `MUST`; J7–J9 are `SHOULD`.

| ID | Journey | Actors | Modules |
|---|---|---|---|
| **J1** | **Organisation onboarding.** Super Admin creates a tenant → Org Admin accepts the invite and sets a password → configures org settings, departments and designations → invites HR. | Super Admin, Org Admin | 1, 2 |
| **J2** | **Employee onboarding (manual).** HR creates an employee (personal and job details, manager, salary structure, leave policy) → system sends an invite → employee logs in and completes the profile. | HR, Employee | 1, 2, 3, 5 |
| **J3** | **Leave request.** Employee checks balance → applies for leave (the system validates balance, overlaps and holidays) → manager is notified → approves or rejects with a comment → the balance ledger updates → the employee is notified → the audit log records it. | Employee, Manager | 3 |
| **J4** | **Attendance and regularisation.** Employee checks in and out → misses a check-out → requests a regularisation → manager approves → the monthly attendance summary is final for payroll. | Employee, Manager | 3 |
| **J5** | **Monthly payroll run.** HR starts a run for a month → the engine computes from salary structures and attendance (loss of pay) → HR reviews the draft, exceptions and totals → HR approves → the run locks → payslips are generated → employees view or download them. | HR, Employee | 3, 5 |
| **J6** | **Policy question via Copilot.** HR uploads the leave-policy PDF with audience "All employees" → it is indexed → an employee asks "Can I carry forward unused casual leave?" → gets an answer with citations to the document section → asks "What's my balance?" → the Copilot calls the leave-balance tool (own data only). | HR, Employee | 9, 10, 3 |
| **J7** | **Hiring with AI screening.** Recruiter creates a job (AI-assisted JD draft, edited by the human) with explicit must-have criteria → uploads resumes → the system parses them and produces blind match scores with evidence → recruiter reviews the ranking, moves candidates through stages → marks one hired → hands over to onboarding. | Recruiter, HR | 4, 9, 11 |
| **J8** | **Agentic onboarding.** HR starts "Onboard new hire" for the hired candidate → the agent workflow drafts the employee record, assigns a leave policy, proposes mandatory courses, builds a policy-based checklist and drafts a welcome email → **pauses** → HR reviews each proposed action and approves, edits or rejects it → approved actions are executed and audit-logged. | HR | 12, 2, 3, 8, 10 |
| **J9** | **Performance and skills.** Manager sets OKRs with the employee → check-ins during the cycle → at review time the manager gets an AI draft summary of OKR progress and feedback → edits it and assigns the rating **personally** → the employee sees skill gaps and recommended courses. | Manager, Employee | 6, 14, 8 |

---

## 7. Functional requirements by module

**Format:** `ID — Requirement — Priority`. Every requirement is currently `Proposed`. User stories follow the form *As a [role], I want [capability], so that [benefit]*. Acceptance criteria (AC) are listed for the critical stories.

### 7.1 Module 1: Authentication & Access (Tier 1)

**User stories**
- US-1.1 — As an Org Admin, I want to invite users by email with a role, so that only authorised people join my organisation.
- US-1.2 — As any user, I want to log in securely and stay logged in across page reloads, so that I don't re-enter credentials constantly.
- US-1.3 — As any user, I want to reset a forgotten password by email.
- US-1.4 — As an Org Admin, I want to assign and revoke roles and deactivate users, with the change effective immediately.
- US-1.5 — As a Super Admin, I want to create and suspend organisations without seeing their employee data.

| ID | Requirement | Priority |
|---|---|---|
| FR-AUTH-01 | Email + password login. Passwords hashed with Argon2id (or bcrypt). Minimum length 10; checked against a common-password list. | MUST |
| FR-AUTH-02 | JWT access token (short-lived, ~15 min) plus a rotating refresh token (~7 days) in an httpOnly, Secure, SameSite cookie. Refresh-token reuse detection revokes the token family. | MUST |
| FR-AUTH-03 | Logout revokes the refresh token server-side. | MUST |
| FR-AUTH-04 | Invitation flow: a single-use, expiring (72 h) tokenised link sent by email; the user sets a password on first use. | MUST |
| FR-AUTH-05 | Password reset via a single-use, expiring (30 min) link. The response must not reveal whether the email exists. | MUST |
| FR-AUTH-06 | RBAC: permission strings mapped to roles, with data scope (own/team/org/platform) enforced in a server-side dependency on **every** endpoint. Deny by default. | MUST |
| FR-AUTH-07 | Tenant context comes from the authenticated token, never from client-supplied IDs. Every tenant-owned query is filtered by `organisation_id`. Database row-level security is a second layer. `[DECISION D-06]` | MUST |
| FR-AUTH-08 | Login rate limiting and lockout (for example 5 failures in 15 min → temporary lock), implemented with Redis. | MUST |
| FR-AUTH-09 | Deactivating a user or changing a role takes effect within one access-token lifetime at most. Deactivation also revokes refresh tokens immediately. | MUST |
| FR-AUTH-10 | Audit events: login success and failure, logout, password reset, role change, user deactivation, invite sent. | MUST |
| FR-AUTH-11 | Super Admin tenant management: create, suspend and reactivate tenants; view tenant-level metadata (name, user count, AI usage) only. | MUST |
| FR-AUTH-12 | TOTP-based two-factor authentication, optional per user and enforceable per role. | COULD |
| FR-AUTH-13 | SSO (Google or Microsoft). | Out of scope |

**AC for FR-AUTH-07 (tenant isolation):**
- An authenticated user of Org A who requests any resource ID belonging to Org B gets `404`, not `403`. This avoids leaking that the resource exists.
- An automated test suite covers this for **every** tenant-owned resource type.
- Database-level isolation tests run in CI.

### 7.2 Module 2: Employee & Organisation (Tier 1)

**User stories**
- US-2.1 — As HR, I want to create and maintain employee records with job, personal and statutory details, so that there is one system of record.
- US-2.2 — As HR, I want to model departments, designations, locations and reporting lines, so that approvals route correctly.
- US-2.3 — As an Employee, I want to view and edit my allowed profile fields, with HR approval for sensitive changes such as bank details.
- US-2.4 — As any user, I want a searchable organisation directory and an org chart.

| ID | Requirement | Priority |
|---|---|---|
| FR-EMP-01 | Organisation settings: name, logo, time zone, financial year start, working days, default currency (INR). | MUST |
| FR-EMP-02 | CRUD for departments, designations and locations (soft delete; blocked while in use). | MUST |
| FR-EMP-03 | Employee record with these field groups: identity (code, name, work email), job (department, designation, location, manager, employment type, joining date, probation end, status), personal (DOB, gender, contact, address, emergency contact), statutory (PAN, UAN, ESI number; masked), bank (account and IFSC; masked). | MUST |
| FR-EMP-04 | Employee lifecycle status: `onboarding → active → notice → exited`. Exit requires HR action with an exit date and reason, and is audited. | MUST |
| FR-EMP-05 | Reporting line with cycle prevention (an employee cannot report to themselves or to a descendant). | MUST |
| FR-EMP-06 | Field-level access: sensitive fields (statutory, bank, salary, DOB, address) visible only to HR Manager and the employee themselves; masked in lists. | MUST |
| FR-EMP-07 | Employee self-service edits: contact and emergency details apply directly. Bank and statutory changes create a change request for HR approval. | SHOULD |
| FR-EMP-08 | Directory with search and filters (name, department, location), showing non-sensitive fields only. | MUST |
| FR-EMP-09 | Org chart view built from reporting lines. | SHOULD |
| FR-EMP-10 | Employee documents: upload and view (offer letter, ID proof), with per-document visibility (HR-only, or HR + employee). | SHOULD |
| FR-EMP-11 | Bulk import of employees via CSV with per-row validation errors (dry-run preview, then commit). | SHOULD |
| FR-EMP-12 | Audit: every create, update or exit of an employee record, recording which fields changed (old and new values for non-sensitive fields; "changed" only for sensitive ones). | MUST |

### 7.3 Module 3: Attendance & Leave (Tier 1, deterministic)

**User stories**
- US-3.1 — As an Employee, I want to check in and out from the web app, so that my attendance is recorded.
- US-3.2 — As an Employee, I want to request regularisation for missed or incorrect punches.
- US-3.3 — As an Employee, I want to see my leave balances and apply for leave with immediate validation.
- US-3.4 — As a Manager, I want to approve or reject leave and regularisations for my team, with a team calendar for context.
- US-3.5 — As HR, I want to configure leave types, accrual, carry-forward and holidays per organisation.

| ID | Requirement | Priority |
|---|---|---|
| FR-ATT-01 | Web check-in and check-out (server timestamp; organisation time zone). One open session at a time. | MUST |
| FR-ATT-02 | Daily attendance status computed deterministically: present / absent / half-day / on-leave / holiday / weekly-off. Thresholds are configurable per organisation (for example minimum hours for a full day). | MUST |
| FR-ATT-03 | Regularisation request (date, corrected times, reason) → manager approval → status recomputed. Audited. | MUST |
| FR-ATT-04 | Monthly attendance summary per employee (payable days, loss-of-pay days), **locked** once a payroll run is approved for that month. | MUST |
| FR-ATT-05 | Holiday calendar per organisation (optionally per location). | MUST |
| FR-LV-01 | Leave types configurable per organisation: name, code, paid/unpaid, annual quota, accrual (yearly upfront or monthly), carry-forward cap, encashable flag (informational only), half-day allowed, minimum notice, maximum consecutive days. | MUST |
| FR-LV-02 | Leave policy assigned to employees (default per organisation; override per employee). Proration for mid-year joiners. | MUST |
| FR-LV-03 | **Leave balance is a ledger.** Every change (accrual, application, cancellation, carry-forward, manual adjustment) is an immutable ledger entry. The balance is derived from the entries. | MUST |
| FR-LV-04 | Leave application validation: sufficient balance (unless unpaid), no overlap with existing leave, excludes holidays and weekly-offs from the day count, respects half-day rules and notice rules. Errors are specific. | MUST |
| FR-LV-05 | Approval flow: single-level (reporting manager). If there is no manager, it falls back to HR. Approve or reject with a comment; the employee may cancel before the leave starts (cancelling after approval reverses the ledger entry). | MUST |
| FR-LV-06 | Accrual and year-end carry-forward run as idempotent scheduled jobs. A re-run never double-accrues. | MUST |
| FR-LV-07 | HR manual adjustment with a mandatory reason; audited. | MUST |
| FR-LV-08 | Team leave calendar for managers; organisation calendar for HR. | SHOULD |
| FR-LV-09 | Multi-level approval chains, configurable. (Built under module 15 if kept.) | COULD |
| FR-LV-10 | Biometric or GPS attendance integration. | Out of scope |

**AC for FR-LV-03/04/06:**
- Unit tests cover these cases: accrual for a mid-month joiner, carry-forward cap, an application spanning a holiday, overlapping leave, an insufficient balance, cancellation after approval, and an idempotent accrual re-run.
- Target coverage for the leave engine is **≥ 90% line coverage**.

### 7.4 Module 4: Recruitment & ATS (Tier 2)

**User stories**
- US-4.1 — As a Recruiter, I want to create job openings with explicit must-have and nice-to-have criteria.
- US-4.2 — As a Recruiter, I want to add candidates (upload a resume, enter details) and track them through pipeline stages.
- US-4.3 — As a Recruiter, I want to record interview feedback and a final decision.

| ID | Requirement | Priority |
|---|---|---|
| FR-ATS-01 | Job opening: title, department, location, employment type, openings, description, **structured criteria** (must-have skills, experience range, qualifications, nice-to-haves), and status (draft/open/on-hold/closed). | MUST |
| FR-ATS-02 | Candidate: name, contact, resume file (PDF/DOCX; size limit 5 MB), source, linked job(s). Duplicate detection by email. | MUST |
| FR-ATS-03 | Fixed pipeline stages: Applied → Screening → Interview → Offer → Hired / Rejected. Stage changes are logged in a history with actor and timestamp. | MUST |
| FR-ATS-04 | Interview record: date and time (entered manually), interviewers (employees), structured feedback (rating per criterion and notes), recommendation. | SHOULD |
| FR-ATS-05 | Moving a candidate to Rejected or Offer is a **human action only** (see §11). | MUST |
| FR-ATS-06 | Hired candidate → "Convert to employee" pre-fills an employee draft (the entry point for module 12's workflow). | MUST |
| FR-ATS-07 | Candidate data retention: purge or anonymise rejected candidates after a configurable period (default 180 days). `[ASSUMPTION]` | SHOULD |
| FR-ATS-08 | Public careers page or apply form. | COULD |
| FR-ATS-09 | Calendar or video-meeting integration; job-board posting. | Out of scope |

### 7.5 Module 5: Payroll & Compensation (Tier 2, deterministic, never an LLM)

**User stories**
- US-5.1 — As HR, I want to define salary structures from components, so that pay is computed consistently.
- US-5.2 — As HR, I want to run monthly payroll, review a draft with exceptions, and approve and lock it.
- US-5.3 — As an Employee, I want to view and download my payslips.

| ID | Requirement | Priority |
|---|---|---|
| FR-PAY-01 | Salary components: earnings and deductions. Each component is either a fixed amount, a percentage of another component (for example HRA as % of Basic), or a statutory component. Formula evaluation is a **safe, whitelisted expression evaluator or a fixed component-type set**, never arbitrary code execution. | MUST |
| FR-PAY-02 | Salary structure assigned per employee with an effective date (history preserved; revisions take effect from the effective date). | MUST |
| FR-PAY-03 | Statutory rules as **configurable, versioned rule tables** with effective dates: PF (employee/employer rate and wage ceiling), ESI (rates and eligibility threshold), Professional Tax (slab table per state). Seed values must be checked by the developer against current official sources and recorded with a citation in the seed file. `[RISK R-05]` | MUST (PF), SHOULD (ESI, PT) |
| FR-PAY-04 | Loss of pay computed from the locked attendance summary (FR-ATT-04). Proration method configurable (calendar days or working days). | MUST |
| FR-PAY-05 | Income tax (TDS): **entered manually** as a monthly deduction per employee. Full TDS computation is out of scope. `[DECISION D-07]` | MUST (manual) |
| FR-PAY-06 | Payroll run lifecycle: `draft → under_review → approved → locked`. Recompute is allowed only in draft. Exceptions report: negative net pay, missing salary structure, missing bank details, zero attendance. | MUST |
| FR-PAY-07 | **Approval and lock require an HR Manager.** A locked run is immutable; corrections go through adjustments in a later run. | MUST |
| FR-PAY-08 | Payslip PDF per employee per locked run, showing the components and the calculation basis. Employees see only their own. | MUST |
| FR-PAY-09 | Monetary values use fixed-point decimals (never floats). The rounding rule is documented and tested. | MUST |
| FR-PAY-10 | Payroll register export (CSV) for a locked run. | SHOULD |
| FR-PAY-11 | Bank file generation, Form 16, arrears, full and final settlement, reimbursements. | Out of scope |

**AC:**
- A **golden-test** suite (`≥ 15` hand-calculated scenarios) covers proration, loss of pay, the PF ceiling, ESI eligibility, a mid-month joiner, a mid-month exit and a salary revision.
- The engine produces identical output on re-run (deterministic).
- Target line coverage for the payroll engine is ≥ 90%.

### 7.6 Module 6: Performance & OKR (Tier 2)

| ID | Requirement | Priority |
|---|---|---|
| FR-PERF-01 | OKRs: an objective (owner, period, visibility) with 1–5 key results (metric type: % / number / boolean; start, target and current values). Progress is computed deterministically from the key results. | MUST |
| FR-PERF-02 | Check-ins on key results: value update plus a comment, with history kept. | MUST |
| FR-PERF-03 | Review cycle created by HR: period, participants, self-review form, manager-review form, rating scale (configurable, for example 1–5). | SHOULD |
| FR-PERF-04 | Review flow: self-review → manager review → shared with the employee → employee acknowledges. **The rating is set by the manager only.** | SHOULD |
| FR-PERF-05 | Continuous feedback notes (manager → report, private to HR, the manager and the employee). | COULD |
| FR-PERF-06 | 360 feedback, calibration, bell-curve normalisation. | Out of scope |

### 7.7 Module 7: Project / Task / Timesheet (Tier 3)

| ID | Requirement | Priority |
|---|---|---|
| FR-PRJ-01 | Projects: name, client (free text), manager, members, status. | MUST (slice) |
| FR-PRJ-02 | Tasks: title, project, assignee, status (todo/in-progress/done), due date. List view only; no Kanban. | SHOULD |
| FR-PRJ-03 | Weekly timesheet: hours per project (and optionally per task) per day → submit → manager approves or rejects. | MUST (slice) |
| FR-PRJ-04 | Approved timesheet hours are available as a workload signal for modules 13 and 14. | SHOULD |
| FR-PRJ-05 | Billing, invoicing, Gantt charts, dependencies. | Out of scope |

### 7.8 Module 8: Learning & Development (Tier 3)

| ID | Requirement | Priority |
|---|---|---|
| FR-LND-01 | Course catalogue: title, description, external URL or uploaded file, duration, skills tagged (from the organisation skill taxonomy), mandatory flag. | MUST (slice) |
| FR-LND-02 | Assign a course to an employee (by HR, a manager, or as an approved AI recommendation) with a due date. | MUST (slice) |
| FR-LND-03 | Employee marks it complete; the manager or HR sees the completion status. | MUST (slice) |
| FR-LND-04 | Quizzes, SCORM, certificates, content authoring. | Out of scope |

### 7.9 Module 9: LLM Integration Layer (Tier 1, platform)

**HR problem:** none directly. This is the infrastructure every AI feature depends on.

**Why it is needed:** without one layer, each feature would call a provider directly. That leads to duplicated prompts, no cost control, no audit trail, no fallback, and code that cannot be tested.

| ID | Requirement | Priority |
|---|---|---|
| FR-LLM-01 | Provider-agnostic interface with four capabilities: (a) text generation with streaming, (b) **structured output** validated against a schema (Pydantic), (c) tool/function calling, (d) embeddings. Adapters for **Gemini** and **Claude**. | MUST |
| FR-LLM-02 | Per-feature model routing via configuration (feature → provider + model + parameters). Model identifiers live in configuration, never hard-coded in feature code. | MUST |
| FR-LLM-03 | Timeouts, bounded retries with backoff on transient errors, and an optional **fallback provider** per feature. | MUST |
| FR-LLM-04 | Structured-output validation: on a schema failure, retry once with the validation error; if it still fails, return a typed error to the caller. Invalid output must never be passed through silently. | MUST |
| FR-LLM-05 | Prompt templates are version-controlled files with an identifier and a version. The version used is recorded on every call. | MUST |
| FR-LLM-06 | **LLM call log** per call: tenant, user, feature, provider, model, prompt version, input/output token counts, latency, estimated cost, status. **Full prompt and response bodies are not stored by default**; storing them is a per-tenant debug toggle with a retention limit. | MUST |
| FR-LLM-07 | Per-tenant AI controls: master on/off, per-feature on/off, monthly token budget with a soft warning (80%) and a hard stop (100%). | MUST |
| FR-LLM-08 | PII minimisation: the data each feature may send is declared in an allow-list. Statutory IDs, bank details and salary are **never** sent to an LLM. Resume scoring strips the identity fields (§7.11). | MUST |
| FR-LLM-09 | AI usage dashboard for Org Admin (per tenant) and Super Admin (aggregate only). | SHOULD |
| FR-LLM-10 | Deterministic test doubles for providers in automated tests. Mocks are allowed **only in tests**, never in the running product. | MUST |

`[DECISION D-08]` Embeddings provider: Claude's API does not provide an embedding model, so use **Gemini embeddings**, or a local open-source embedding model as a fallback. Changing embedding model or dimension requires re-indexing. The embedding model and dimension are fixed per index and recorded on every chunk.

### 7.10 Module 10: AI HR Copilot & RAG Assistant (Tier 1)

**HR problem:** employees repeatedly ask HR policy questions whose answers sit in long documents. HR spends time on repetitive answers, and employees wait or guess.

**Why AI:** questions arrive in free-form language and the answers are buried in unstructured documents. Keyword search returns documents, not answers. An FAQ needs constant manual upkeep. RAG produces a direct answer **grounded in, and cited to, the organisation's own documents**.

**What stays deterministic:** personal data such as leave balances and payslips comes from permission-checked **tools** that call the same deterministic services. The LLM only phrases the tool result; it never computes or guesses balances.

| ID | Requirement | Priority |
|---|---|---|
| FR-RAG-01 | HR or Org Admin uploads policy documents (PDF, DOCX, MD, TXT; ≤ 20 MB) with title, category, **audience** (all employees / managers / HR only) and effective date. | MUST |
| FR-RAG-02 | Asynchronous ingestion pipeline: extract text → chunk with structure awareness (keep headings and section numbers; page number stored) → embed → store in **pgvector** with `organisation_id`, document ID, audience, page and section. Ingestion status is visible: queued / processing / ready / failed (with reason). | MUST |
| FR-RAG-03 | Retrieval is filtered **in the database query** by `organisation_id` AND the caller's allowed audiences, **before** similarity ranking. Hybrid retrieval: vector plus Postgres full-text, merged. `[DECISION D-09]` | MUST |
| FR-RAG-04 | Answers must include **citations** (document title, section or page, link to the source passage). Every factual claim must map to retrieved text. | MUST |
| FR-RAG-05 | **Refusal when not grounded.** If no retrieved chunk passes the relevance threshold, the Copilot says it could not find this in the organisation's documents and suggests contacting HR. It does not answer from general knowledge on policy questions. | MUST |
| FR-RAG-06 | Tools (read-only, scoped to the caller): `get_my_leave_balance`, `get_my_upcoming_leaves`, `get_my_attendance_summary(month)`, `get_my_latest_payslip_link`, `get_holiday_list`. A manager additionally gets `get_team_on_leave(date_range)`. Tools run under the caller's permissions; the LLM cannot widen their scope. | MUST |
| FR-RAG-07 | The Copilot **cannot take write actions** (it cannot apply for leave or change data). It may deep-link to the relevant form, pre-filled. | MUST |
| FR-RAG-08 | Streaming responses; conversation history per user (persisted, deletable by the user); thumbs-up/down feedback with an optional comment. | MUST (streaming, history), SHOULD (feedback) |
| FR-RAG-09 | Prompt-injection hardening: retrieved text is treated as data, not instructions. The system prompt is fixed. Tool access is fixed by the server, not by the model. | MUST |
| FR-RAG-10 | Document versioning: replacing a document re-indexes it, and old chunks are removed. Deleting a document removes its chunks. | MUST |
| FR-RAG-11 | Evaluation set: ≥ 30 questions with expected source sections (including ≥ 5 unanswerable and ≥ 3 cross-audience-leak attempts). Run as a scripted evaluation; results recorded in the project report. | MUST |
| FR-RAG-12 | HR view: most-asked topics and unanswered questions (to identify policy gaps). | COULD |

### 7.11 Module 11: AI Recruitment Intelligence (Tier 1)

| Feature | HR problem | Why AI rather than deterministic logic |
|---|---|---|
| **Resume parsing** | Recruiters re-type resume data; formats vary wildly. | Resumes are unstructured, layout-diverse text. Rule or regex parsers break on format variety. LLM structured extraction into a fixed schema handles the variety. Output is validated and editable. |
| **Explainable match scoring** | Manual screening is slow and inconsistent across recruiters. | Matching "5 years of backend experience with Python" against varied phrasing needs semantic understanding. Keyword match misses synonyms and context. AI scores against the recruiter's **explicit** criteria and quotes evidence, so the score is auditable. |
| **JD drafting assistant** | Writing job descriptions is time-consuming and inconsistent. | Language generation. The human edits and publishes. |
| **Interview question generation** | Interviewers improvise unstructured questions. | Generates role- and candidate-specific questions from the criteria and the gaps found. |

| ID | Requirement | Priority |
|---|---|---|
| FR-AIR-01 | Resume parsing → structured profile (skills, experience entries with dates, education, certifications, total experience). Shown to the recruiter for correction; the corrected version is the source of truth. | MUST |
| FR-AIR-02 | **Blind scoring:** the scoring input excludes name, email, phone, photo, address, gender, age or DOB, marital status, and the names of educational institutions. `[DECISION D-10]` | MUST |
| FR-AIR-03 | Match score per criterion: met / partially met / not met / no evidence, each with **quoted evidence** from the resume, plus an overall score computed **deterministically** from the per-criterion results and configured weights. The LLM does not output the overall number. | MUST |
| FR-AIR-04 | Semantic pre-ranking (embedding similarity between the job criteria and the profile) for large candidate pools. LLM criterion scoring runs on the top N (configurable) or on demand. | SHOULD |
| FR-AIR-05 | Ranking is **advisory**. The UI states that scores are AI-generated and must be reviewed. **No automatic rejection or stage movement.** | MUST |
| FR-AIR-06 | JD draft generation from title, level and criteria; the human edits before publishing. | SHOULD |
| FR-AIR-07 | Interview question generation per candidate (criteria plus identified gaps). | SHOULD |
| FR-AIR-08 | Every AI score is stored with prompt version, model, timestamp and evidence, so re-runs are comparable and auditable. | MUST |
| FR-AIR-09 | Evaluation: on a labelled set of ≥ 20 synthetic resumes against 2 jobs, report the agreement between AI per-criterion judgements and a manual rubric. Document the results honestly in the report, including failures. | MUST |

### 7.12 Module 12: Multi-Agent HR System (Tier 2)

**HR problem:** onboarding a new hire touches many steps across modules: employee record, leave policy, mandatory training, policy checklist, welcome communication. Steps get missed and the process is slow.

**Why agents (and not a fixed script):** some steps are deterministic, and those are implemented as **tools**. The workflow is still a genuine multi-step, tool-using task. The agent must interpret unstructured inputs (offer details, recruiter notes, role), decide which policies and courses apply (retrieval plus reasoning), and produce documents (checklist, email). A fixed script cannot choose relevant policies or draft contextual content.

**What stays deterministic:** every write. Agents only **propose** actions. Execution happens through the normal service layer after human approval.

> **Honest framing:** this is a LangGraph **supervisor graph with specialised sub-agents and tools** for **one** workflow. It is not a general autonomous HR agent. Describe it this way in the report.

| ID | Requirement | Priority |
|---|---|---|
| FR-AGT-01 | Workflow "Onboard new hire", started by HR from a Hired candidate or a draft employee. | MUST |
| FR-AGT-02 | Graph nodes: **Supervisor/Planner** → **Records agent** (drafts the employee record fields from candidate and offer data) → **Policy agent** (uses Copilot retrieval to build an onboarding checklist with citations) → **Learning agent** (proposes mandatory and role-relevant courses from the catalogue) → **Communications agent** (drafts the welcome email) → **Human approval interrupt**. | MUST |
| FR-AGT-03 | Output is a set of **proposed actions** (typed: `create_employee`, `assign_leave_policy`, `assign_course`, `create_checklist`, `send_email`), each with a rationale. Shown in an **Action Review** screen. | MUST |
| FR-AGT-04 | HR approves, edits or rejects each action individually. Only approved actions execute, through the standard service layer with the HR user's permissions. Each execution is audited with the source "agent-proposed, approved by X". | MUST |
| FR-AGT-05 | Workflow state is persisted (LangGraph checkpointer on Postgres), so a paused workflow survives restarts and can be resumed. | MUST |
| FR-AGT-06 | Run trace visible to HR: steps, tools called, outcome; failures shown per step with a retry option. | SHOULD |
| FR-AGT-07 | Guardrails: a maximum number of steps and tool calls per run, a token budget per run, and a tool allow-list per agent. Tools available to agents are read-only or "propose" only. | MUST |
| FR-AGT-08 | A second workflow (for example offboarding). | COULD |

### 7.13 Module 13: Predictive Workforce Intelligence (Tier 3)

**HR problem:** attrition is noticed only after the employee resigns.

**Why ML:** attrition risk depends on a combination of signals (tenure, leave patterns, overtime, time since last raise, rating trend). Hand-written thresholds cannot weigh these jointly. A supervised model can, **if** trained on representative data.

| ID | Requirement | Priority |
|---|---|---|
| FR-PRED-01 | Attrition-risk model (scikit-learn logistic regression baseline and XGBoost) trained offline. The training data source, feature list and evaluation metrics (ROC-AUC, precision/recall, calibration) are documented in a **model card**. `[RISK R-04]` `[DECISION D-12]` | MUST (slice) |
| FR-PRED-02 | Scoring uses only features available in HRFlow's schema (tenure, leave usage, loss-of-pay days, timesheet overtime, rating trend, time since last salary revision, manager change count). **Never** protected attributes (gender, age, marital status). | MUST |
| FR-PRED-03 | Each score is shown as a **band** (low/medium/high), not a precise probability, with the top contributing factors (SHAP values or coefficient contributions) in plain language. | MUST |
| FR-PRED-04 | Visible to HR Manager (individual level, audited on access) and to Org Admin. Managers see team-level aggregates only. `[DECISION D-13]` **Never shown to the employee's peers.** | MUST |
| FR-PRED-05 | A permanent disclaimer: "Advisory only. Not to be used as the sole basis for any employment decision." No action buttons that imply consequences (for example no "start PIP"). | MUST |
| FR-PRED-06 | Scheduled batch scoring (weekly) with model-version tracking. | SHOULD |
| FR-PRED-07 | Headcount or leave-demand forecasting. | Out of scope |

### 7.14 Module 14: AI Performance & Skills Intelligence (Tier 3)

| Feature | HR problem | Why AI |
|---|---|---|
| **Skills extraction and normalisation** | Skills data is missing or inconsistent ("JS", "Javascript", "ECMAScript"), so skill gaps can't be found. | Extracting skills from free text (resume, project descriptions, self-description) and mapping synonyms to a taxonomy needs semantic understanding. Exact string matching fails. |
| **Skill gap → course recommendation** | Training is assigned generically. | Gap computation is **deterministic** (role required skills minus employee skills). AI helps only with mapping skills and with ranking courses by semantic relevance. |
| **Review draft assistant** | Managers write reviews from memory, with recency bias, and slowly. | Summarising OKR check-ins and feedback notes into a draft is a language task. **The manager writes the final review and assigns the rating.** |

| ID | Requirement | Priority |
|---|---|---|
| FR-SKL-01 | Organisation skill taxonomy (name, category, synonyms), seeded and editable by HR. | MUST (slice) |
| FR-SKL-02 | AI-extracted skills shown as **suggestions**; the employee or manager confirms before they are added to the profile. | MUST (slice) |
| FR-SKL-03 | Role skill profile (designation → required skills with target level). Gap computed deterministically. | MUST (slice) |
| FR-SKL-04 | Course recommendations for gaps (from the module 8 catalogue). Assignment requires a manager or HR action. | SHOULD |
| FR-SKL-05 | Review draft summary from OKR progress and feedback notes. Clearly labelled as an AI draft; editable; **the AI never proposes a rating.** | SHOULD |

### 7.15 Module 15: AI Workflow Automation & Decision Support (Tier 3)

`[DECISION D-04]` Module 15 overlaps with module 12. The proposed split: **module 12 = agentic multi-step workflows; module 15 = deterministic automations plus an AI decision brief for approvers.** Alternative: merge 15 into 12 and present 14 modules. Merging is recommended if the schedule slips (cut-order item 1).

| Feature | HR problem | Why AI / why not |
|---|---|---|
| **Rule-based automations** | Routine reminders are missed (probation ending, document expiry, pending approvals ageing). | **Not AI.** These are deterministic scheduled triggers. They are included because "automation" does not need an LLM. |
| **AI decision brief** | Approvers lack context. A manager approving leave doesn't see team overlap, upcoming deadlines or the relevant policy clause. | The facts (overlap, deadlines, balance) are gathered **deterministically**. AI is used only to synthesise them, with the cited policy clause, into a short brief. The decision stays human. |

| ID | Requirement | Priority |
|---|---|---|
| FR-AUTO-01 | Automation rules from a **fixed set of trigger types**: probation end in N days, approval pending > N days, document expiring in N days, birthday or work anniversary. Action types: in-app or email notification to the configured role. Rule builder: trigger → condition fields → action. No arbitrary scripting. | MUST (slice) |
| FR-AUTO-02 | Rules evaluated by an idempotent scheduled job; executions logged. | MUST (slice) |
| FR-AUTO-03 | Decision brief on a leave-approval screen: team members on leave in the same period, project deadlines in the period (from module 7), the employee's balance, and the relevant policy clause with a citation (from module 10). Generated on demand; cached per request version. | SHOULD |
| FR-AUTO-04 | The decision brief makes no approve/reject recommendation. It presents facts and policy only. `[DECISION D-14]` | MUST |

### 7.16 Supporting capabilities

| Area | ID | Requirement | Priority | Tier |
|---|---|---|---|---|
| **Audit logs** | FR-AUD-01 | Append-only audit log: who (user, role), what (action, entity type, entity ID), when, tenant, IP, user agent, outcome, and a change summary (sensitive values never stored in clear). | MUST | 1 |
| | FR-AUD-02 | Audit viewer for Org Admin and HR Manager with filters (actor, entity, action, date). Export as CSV. | MUST | 1 |
| | FR-AUD-03 | Audit entries cannot be edited or deleted through the application. Retention configurable (default 2 years). `[ASSUMPTION]` | MUST | 1 |
| **Notifications** | FR-NOT-01 | In-app notification centre (unread count, mark read, deep links). | MUST | 1 |
| | FR-NOT-02 | Transactional email for invites, password resets, approval requests and decisions, payslip published. Sent asynchronously with retry; failures logged. | MUST | 1 |
| | FR-NOT-03 | Per-user email preferences for non-critical notifications. | COULD | — |
| **Documents** | FR-DOC-01 | Central file service: upload validation (type by content, not only by extension; size limits), virus scanning `COULD`, private storage, short-lived signed download URLs, tenant-scoped paths. | MUST | 2 |
| **Analytics dashboards** | FR-ANL-01 | Role-based home dashboards. Employee: balances, today's attendance, tasks, pending actions. Manager: team attendance today, pending approvals, team on leave. HR: headcount, joiners and exits, attrition rate, leave utilisation, payroll cost trend, open positions. All **deterministic SQL aggregates**. | MUST (core widgets) | 2 |
| **Compliance & privacy** | FR-CMP-01 | Privacy notice shown on first login (what data is collected and why, AI processing disclosure). Acknowledgement recorded. | MUST | 2 |
| | FR-CMP-02 | Employee "My data" view: all personal data held about them, exportable as JSON/CSV. | SHOULD | 2 |
| | FR-CMP-03 | Data deletion or anonymisation for exited employees and rejected candidates after the retention period, run by Org Admin. Payroll records are retained per statutory retention needs. `[ASSUMPTION]` | SHOULD | 2 |
| | FR-CMP-04 | The product states that it is *designed with India's Digital Personal Data Protection Act, 2023 principles in mind*. It **does not claim legal compliance**. | MUST | — |
| **Admin** | FR-ADM-01 | Org Admin settings: organisation profile, users and roles, leave and attendance settings, payroll settings, AI settings (FR-LLM-07), automation rules, retention settings. | MUST | 2 |
| | FR-ADM-02 | Super Admin console: tenants, platform health (service status, queue depth), aggregate AI usage. | MUST | 2 |

---

## 8. Human-approval points (consequential actions)

**Rule:** no AI component, agent or automation may execute any action in this table. AI may **draft or propose**. A human with the listed permission must **explicitly confirm**, and the confirmation is audit-logged with the actor, timestamp and (if applicable) the AI artefact it was based on.

| # | Consequential action | Who approves | AI involvement allowed | Module |
|---|---|---|---|---|
| H1 | Create, activate or exit an employee | HR Manager | Agent may pre-fill a draft | 2, 12 |
| H2 | Change role or permissions; deactivate a user | Org Admin | None | 1 |
| H3 | Approve or reject leave; cancel approved leave | Manager (HR fallback) | Decision brief (facts only) | 3, 15 |
| H4 | Approve attendance regularisation | Manager | None | 3 |
| H5 | Manual leave-balance adjustment | HR Manager (reason mandatory) | None | 3 |
| H6 | Approve and lock a payroll run; publish payslips | HR Manager | **None. Payroll has no AI in its computation path.** | 5 |
| H7 | Salary structure assignment or revision | HR Manager | None | 5 |
| H8 | Move a candidate to Rejected or Offer; mark Hired | Recruiter / HR | AI score and evidence as advisory input | 4, 11 |
| H9 | Publish a job description | Recruiter | AI draft | 4, 11 |
| H10 | Final performance rating and review | Manager (HR visibility) | AI summary draft; **never a rating** | 6, 14 |
| H11 | Add AI-extracted skills to a profile | Employee or Manager | AI suggestions | 14 |
| H12 | Assign courses | Manager / HR | AI recommendations | 8, 14 |
| H13 | Execute any agent-proposed action (create record, assign policy or course, send email) | HR Manager | Agent proposal | 12 |
| H14 | Send any external email drafted by AI | The sending user | AI draft | 12 |
| H15 | Act on an attrition-risk insight | HR Manager (outside the system) | Advisory score only; no in-app consequential action | 13 |
| H16 | Bank or statutory detail change requested by an employee | HR Manager | None | 2 |

---

## 9. AI feature justification summary

| AI feature | HR problem | Why AI (not deterministic) | Deterministic parts | Fallback if AI unavailable or disabled |
|---|---|---|---|---|
| Copilot RAG (10) | Repetitive policy queries | Free-form questions over unstructured documents | Access filtering, tools for personal data | Document search list plus "contact HR" |
| Copilot tools (10) | Employees can't find their own data quickly | Natural-language intent → tool selection | Tool results computed by core services | Normal self-service pages |
| Resume parsing (11) | Manual data entry; inconsistent formats | Layout-diverse unstructured text | Schema validation; human correction | Manual entry form |
| Match scoring (11) | Slow, inconsistent screening | Semantic matching of evidence to criteria | Overall score formula, weights, blind-field stripping | Manual screening |
| JD and question drafting (11) | Time-consuming writing | Language generation | — | Manual writing |
| Onboarding agents (12) | Multi-step, cross-module onboarding misses | Choosing relevant policies and courses; drafting content | All writes via services after approval | Manual onboarding via standard screens |
| Attrition risk (13) | Late detection of attrition | Joint weighting of many signals (ML, not an LLM) | Feature computation; banding | Deterministic analytics dashboards |
| Skills extraction (14) | Missing or inconsistent skills data | Synonym and semantic mapping from free text | Gap computation | Manual skill entry |
| Review draft (14) | Recency bias; slow writing | Summarising notes | OKR progress maths | Manual writing |
| Decision brief (15) | Approvers lack context | Synthesis of facts plus a policy clause | Fact gathering | Facts shown as a plain list without a summary |

**Explicitly *not* AI:** payroll computation, leave balances and accrual, attendance status, permissions, approvals, automation triggers, dashboard metrics, overall candidate score arithmetic.

---

## 10. Non-functional requirements

### 10.1 Security
| ID | Requirement |
|---|---|
| NFR-SEC-01 | OWASP Top 10 mitigations. Target the **OWASP ASVS Level 1** checklist for authentication, sessions, access control and input validation. Record the self-assessment in the report. |
| NFR-SEC-02 | Tenant isolation enforced server-side on every query, with automated cross-tenant tests in CI. This is a **release blocker**. |
| NFR-SEC-03 | TLS in deployed environments; secure headers (CSP, HSTS, X-Frame-Options, etc.); CORS allow-list. |
| NFR-SEC-04 | Secrets only in environment variables or a secret store; never committed. Secret scanning in CI. |
| NFR-SEC-05 | Restricted fields (bank, statutory IDs) encrypted at application level, with masking in UI, logs and exports by default. |
| NFR-SEC-06 | Input validation through Pydantic schemas on every endpoint. Parameterised queries only (ORM). File uploads validated by content type and size. |
| NFR-SEC-07 | Rate limiting on authentication, AI endpoints and file uploads. |
| NFR-SEC-08 | Dependency vulnerability scanning in CI (Python and npm). |

### 10.2 Privacy and responsible AI
| ID | Requirement |
|---|---|
| NFR-PRV-01 | **Only synthetic data** in development, demos and evaluation. No real persons' resumes or employee data. Synthetic data is generated by a seed script. |
| NFR-PRV-02 | Data minimisation to LLMs per the FR-LLM-08 allow-list. Use provider API tiers whose terms exclude training on API data. `[ASSUMPTION]` Verify each provider's current terms before the demo. |
| NFR-PRV-03 | Every AI output in the UI is labelled as AI-generated, with model or provider and timestamp available on hover or in details. |
| NFR-PRV-04 | No AI-only consequential decision (§8). Predictions are advisory and explainable. Protected attributes are excluded from scoring and prediction features. |
| NFR-PRV-05 | Logs contain no personal data beyond IDs. No prompt bodies are logged by default. |

### 10.3 Performance (at demo scale)
`[ASSUMPTION]` Demo scale is 3 tenants, ≤ 300 employees each, ≤ 500 candidates, ≤ 50 policy documents per tenant.

| ID | Requirement |
|---|---|
| NFR-PERF-01 | Non-AI API p95 < 300 ms at demo scale (excluding file uploads and PDF generation). |
| NFR-PERF-02 | Copilot time to first streamed token: p95 < 4 s. Full answer p95 < 15 s. |
| NFR-PERF-03 | Resume parse plus score: < 30 s per resume, processed asynchronously with progress visible. |
| NFR-PERF-04 | Payroll run for 300 employees completes in < 60 s. |
| NFR-PERF-05 | Lists paginated server-side (default 25, max 100). |

### 10.4 Reliability and operability
| ID | Requirement |
|---|---|
| NFR-REL-01 | Long-running and AI work (ingestion, parsing, payroll run, agent runs, scheduled jobs, email) runs in a background worker with a Redis-backed queue. Jobs are idempotent and retry safely. `[DECISION D-15]` |
| NFR-REL-02 | AI provider failure never breaks a core (non-AI) workflow. |
| NFR-REL-03 | Structured JSON logs with request ID and tenant ID; health and readiness endpoints; error tracking. |
| NFR-REL-04 | Database migrations versioned (Alembic). Daily automated database backup in the deployed environment, with one restore tested and documented. |

### 10.5 Usability and accessibility
| ID | Requirement |
|---|---|
| NFR-UX-01 | Responsive: full support on desktop ≥ 1280 px; usable on tablet and mobile for employee self-service (attendance, leave, Copilot, payslips). |
| NFR-UX-02 | Target WCAG 2.1 AA on core flows: keyboard navigation, focus states, contrast, labels, ARIA live regions for streamed AI text. |
| NFR-UX-03 | Consistent loading, empty and error states (§13). |
| NFR-UX-04 | English only; INR formatting (en-IN); dates shown in the organisation's time zone. |

### 10.6 Maintainability and quality
| ID | Requirement |
|---|---|
| NFR-MNT-01 | Modular monolith: one FastAPI backend with clear module boundaries (routers, services, repositories per module). **No microservices.** |
| NFR-MNT-02 | Typed code: Python type hints with mypy on core modules; TypeScript strict mode. |
| NFR-MNT-03 | CI on every push: lint, type check, unit tests, tenant-isolation tests, build. |
| NFR-MNT-04 | Test targets: ≥ 90% line coverage on the payroll and leave engines; ≥ 70% on the service layer overall; Playwright E2E for journeys J1–J6. |
| NFR-MNT-05 | API documented through FastAPI OpenAPI. A typed frontend client is generated from it, or written by hand. |

### 10.7 Cost
| ID | Requirement |
|---|---|
| NFR-COST-01 | Monthly LLM spend for development plus demo stays within an owner-defined cap. `[DECISION D-16]` Per-tenant budgets (FR-LLM-07) enforce it. |
| NFR-COST-02 | Hosting uses a single small VM or free or low-cost tiers. |

---

## 11. Technology stack (assessed)

| Layer | Choice | Assessment |
|---|---|---|
| Frontend | Vue 3 + TypeScript + Tailwind CSS + Vue Router + Pinia | ✅ Sound. Add a headless or accessible component primitive library instead of hand-building dialogs, menus and comboboxes. `[DECISION D-17]` |
| Backend | Python + FastAPI (REST) + SQLAlchemy 2.x + Pydantic v2 + Alembic | ✅ Sound; strong fit for the AI and ML ecosystem. |
| Database | PostgreSQL + pgvector | ✅ Sufficient. **Do not add Qdrant.** At ≤ tens of thousands of chunks, pgvector with an HNSW index is adequate. It keeps tenant filtering in the same transactional database, which is simpler and safer for isolation. Revisit only if measured retrieval latency fails NFR-PERF-02. |
| Cache / queue | Redis | ✅ Used for the job queue, rate limiting and short-lived caches. |
| Background jobs | A lightweight Redis-based worker (for example arq or RQ) | ⚠️ Not in the original stack, but **needed** for ingestion, parsing, payroll, agents, email and schedules. Celery is heavier than needed. `[DECISION D-15]` |
| LLM | Gemini and Claude behind our own interface (FR-LLM-01), using the official SDKs | ✅ Do **not** route all LLM calls through LangChain abstractions. Use LangGraph **only** in module 12. |
| Agents | LangGraph (module 12 only) | ✅ Justified for a stateful, interruptible human-in-the-loop graph with persistence. |
| ML | scikit-learn, XGBoost, SHAP (explanations) | ✅ Appropriate for module 13. |
| Documents | PDF/DOCX text extraction library; server-side HTML→PDF for payslips | ✅ Standard. |
| File storage | S3-compatible object storage (MinIO locally; a cloud bucket when deployed) behind a storage interface | ✅ Keeps uploads out of the database and the container filesystem. |
| Email | SMTP through a transactional email provider; Mailpit locally | `[DECISION D-18]` Choose the provider. |
| Auth | JWT access token plus rotating refresh-token cookie; RBAC | ✅ As specified. |
| Infra | Docker + Docker Compose; GitHub Actions CI; deploy to **one cloud VM with Compose** plus HTTPS via a reverse proxy | ✅ Simplest credible production deployment for one developer. Kubernetes is explicitly out of scope. `[DECISION D-19]` Choose the cloud provider. |
| Multi-tenancy | Shared database, shared schema, `organisation_id` on every tenant table, plus Postgres row-level security as defence in depth | `[DECISION D-06]` |

---

## 12. Pages and screens

`R` = required for the tier; `S` = slice or simplified.

### 12.1 Public and authentication
- Login · Forgot password · Reset password · Accept invite / set password · 403 / 404 / 500 / maintenance pages

### 12.2 Common (all roles)
- Role-based Home dashboard
- Notification centre
- My profile (with "My data" export)
- HR Copilot: a chat panel available from every page, plus a full-page view with history

### 12.3 Employee self-service
- My attendance: check-in/out, calendar, regularisation requests
- My leave: balances, apply, history, holiday list
- My payslips: list and PDF view
- My goals (OKRs and check-ins)
- My reviews
- My skills: confirmed skills and AI suggestions
- My learning: assigned courses
- My timesheets
- Organisation directory and org chart

### 12.4 Manager
- Team overview
- Approvals inbox: leave, regularisation and timesheets, with decision brief
- Team calendar
- Team OKRs
- Team reviews, with the review editor and AI draft panel
- Team skills gap
- Team attrition overview (aggregate; per D-13)

### 12.5 HR Manager
- Employees list → employee detail (tabs: profile, job, documents, leave, attendance, salary, performance, skills, audit)
- Create / import employees
- Org structure: departments, designations, locations
- Leave settings: types and policies; holiday calendar; balance adjustments
- Attendance settings and monthly summaries
- Payroll: components, salary structures, statutory tables, runs (list → run detail with exceptions → approve/lock), payslips
- Performance cycles
- Policy documents: upload, ingestion status, audience
- Learning catalogue and assignments
- Skill taxonomy and role skill profiles
- Workforce insights (attrition risk, HR-only)
- Onboarding agent: start, run trace, **Action Review**
- Automation rules
- Change requests inbox
- Analytics

### 12.6 Recruiter
- Jobs list → job detail: criteria editor, AI JD draft, pipeline board/list, ranked candidates
- Candidate detail: resume viewer, parsed profile editor, criterion-by-criterion AI evidence, stage history, interviews, AI interview questions

### 12.7 Org Admin
- Organisation settings
- Users and roles
- AI settings and usage
- Audit log
- Data retention and privacy
- Notification templates (`COULD`)

### 12.8 Super Admin
- Tenants list → tenant detail (metadata only)
- Create tenant
- Platform health
- Platform AI usage (aggregate)

---

## 13. Loading, empty and error states

### 13.1 Global patterns (all screens)
| State | Behaviour |
|---|---|
| **Initial loading** | Skeleton placeholders that match the layout. No full-page spinners after the first app load. |
| **Background refresh** | Keep showing existing data with a subtle refresh indicator. |
| **Submitting** | Disable the submit button, show an inline spinner, prevent double submit. Optimistic updates only for low-risk toggles (for example marking a notification read). |
| **Empty (first use)** | Explain what belongs here and offer a primary action. Example: "No leave types yet. Create your first leave type." Role-aware: show the action only to users who can take it. |
| **Empty (filtered)** | "No results match these filters," with a clear-filters action. |
| **Validation error** | Inline, field-level messages taken from server validation. A summary at the top for long forms. Never lose the user's input. |
| **Permission denied (403)** | "You don't have access to this." No details about the resource. |
| **Not found (404)** | Used for missing **and** cross-tenant resources alike. |
| **Conflict (409)** | For example "This payroll run was locked by another user." Offer a reload. |
| **Server or network error** | Non-technical message plus a retry button plus a request ID for support. Auto-retry idempotent GETs once. |
| **Session expired** | Silent token refresh. On failure, redirect to login and return to the original page afterwards. |
| **Offline** | Banner: "You're offline. Changes can't be saved." |

### 13.2 AI-specific states
| State | Behaviour |
|---|---|
| **AI thinking or streaming** | Typing indicator, then streamed tokens. A visible "Stop" button. An ARIA live region. |
| **Grounded answer** | Citations rendered as clickable chips. Clicking one opens the source passage. |
| **Not found in documents** | Explicit message (FR-RAG-05) with a "Contact HR" suggestion. Never a fabricated answer. |
| **AI disabled for this organisation or feature** | The feature is hidden or shows "AI features are turned off by your administrator." The core workflow stays fully usable. |
| **Budget exhausted** | "Your organisation's AI usage limit for this month has been reached." Non-AI paths remain available. |
| **Provider error or timeout** | "The AI service is temporarily unavailable. Try again." The fallback provider is used silently if configured. Core workflows are unaffected. |
| **Async AI job** (ingestion, parsing, scoring, agent run) | Status badge: queued / processing / ready / failed. The failure reason is shown, with a retry action. The list updates when the job completes (polling or server-sent events). |
| **Structured output invalid** | "Couldn't process this automatically. Please review or enter it manually." The manual form opens. |
| **Agent awaiting approval** | Prominent banner plus a notification: "N proposed actions are waiting for your review." |
| **Low-confidence or partial AI result** | For example, a criterion with "no evidence" is shown as such and never as "not met". |

---

## 14. Roles and permissions matrix

Legend: **F** = full (create, read, update, delete within scope) · **R** = read · **A** = approve · **O** = own records only · **T** = team (reporting tree) · **Ag** = aggregate only · **—** = no access.

Org-scoped roles (Org Admin to Employee) act only inside their own organisation. Super Admin has no access to tenant data rows unless stated.

| Capability | Super Admin | Org Admin | HR Manager | Recruiter | Manager | Employee |
|---|---|---|---|---|---|---|
| Manage tenants | F | — | — | — | — | — |
| Platform health and aggregate AI usage | R | — | — | — | — | — |
| Organisation settings | — | F | R | — | — | — |
| Users and role assignment | — | F | R | — | — | — |
| AI settings and tenant AI usage | — | F | R | — | — | — |
| Audit log | — | R | R | — | — | — |
| Departments, designations, locations | — | F | F | R | R | R |
| Employee directory (non-sensitive) | — | R | R | R | R | R |
| Employee record: job and personal | — | R | F | — | R(T) | R/U(O)¹ |
| Employee record: sensitive (bank, statutory, DOB, address) | — | — ² | F | — | — | R(O), request change |
| Create, exit employee | — | — | F (H1) | — | — | — |
| Attendance check-in/out | — | O | O | O | O | O |
| Attendance records | — | R | F | — | R(T) | R(O) |
| Regularisation | — | — | A, F | — | A(T) | Request(O) |
| Leave apply | — | O | O | O | O | O |
| Leave approve | — | — | A (fallback) | — | A(T) | — |
| Leave types, policies, holidays | — | R | F | — | R | R |
| Leave balance adjustment | — | — | F (H5) | — | — | — |
| Salary structures and components | — | — | F | — | — | — |
| Payroll run: compute, review | — | — | F | — | — | — |
| Payroll run: approve and lock | — | — ³ | A (H6) | — | — | — |
| Payslips | — | — | R | — | — | R(O) |
| Jobs and candidates | — | R | F | F | R (jobs in own dept.)⁴ | — |
| Candidate stage decisions | — | — | A | A (H8) | — | — |
| AI resume parsing, scoring, JD and question drafts | — | — | F | F | — | — |
| Interview feedback | — | — | F | F | F (assigned interviews) | F (assigned interviews) |
| OKRs | — | R | R | — | F(T) | F(O) |
| Review cycles: configure | — | — | F | — | — | — |
| Reviews: write and rate | — | — | R | — | F(T) (H10) | Self-review(O) |
| AI review draft | — | — | — | — | F(T) | — |
| Projects, tasks | — | R | R | — | F | R/U (assigned) |
| Timesheets | — | — | R | — | A(T) | F(O) |
| Courses and catalogue | — | R | F | — | R | R |
| Course assignment | — | — | F | — | F(T) | — |
| Skill taxonomy and role profiles | — | R | F | — | R | R |
| Skills (confirm AI suggestions) | — | — | F | — | F(T) | F(O) |
| Policy documents: upload, manage | — | F | F | — | — | — |
| HR Copilot (audience-filtered) | — | ✔ | ✔ | ✔ | ✔ (+ team tool) | ✔ |
| Attrition risk: individual | — | R | R (audited) | — | — ⁵ | — |
| Attrition risk: aggregate | — | R | R | — | Ag(T) ⁵ | — |
| Onboarding agent: start and approve actions | — | — | F (H13) | — | — | — |
| Automation rules | — | F | F | — | — | — |
| Decision brief | — | — | ✔ | — | ✔ (on own approvals) | — |
| Analytics dashboards | — | Org | Org | Recruitment | Team | Own |
| Change-request approval (bank/statutory) | — | — | A (H16) | — | — | — |

**Notes**
1. Employees may update contact and emergency fields only. Other fields are read-only or go through a change request.
2. `[DECISION D-11]` Should Org Admin see sensitive data and approve payroll? The recommendation is **no**: separation of duties, with the admin configuring the system and HR operating it. If the organisation is small and one person holds both roles, assign both roles to that person explicitly.
3. As note 2.
4. `[ASSUMPTION]` Hiring managers can view jobs for their department, and candidates only when assigned as an interviewer.
5. `[DECISION D-13]` Recommendation: managers do not see individual risk scores, which reduces the risk of misuse.

---

## 15. Data requirements

### 15.1 Data classification
| Class | Examples | Handling |
|---|---|---|
| **Public** | Organisation name, job titles of open positions | No restriction |
| **Internal** | Directory fields, department, designation, OKRs (per visibility) | Tenant-only |
| **Confidential** | Attendance, leave, reviews, ratings, candidate profiles, AI scores, attrition risk | Role- and scope-restricted; audited access for attrition risk |
| **Restricted** | Bank details, PAN, UAN, ESI number, salary, DOB, address | Encrypted at application level; masked by default; HR plus the owning employee only; **never sent to an LLM** |

### 15.2 Core entities (logical; final ERD due at the design review)

Every tenant-owned entity carries `id` (UUID), `organisation_id`, `created_at`, `updated_at`, `created_by`, `updated_by`, and soft-delete where applicable.

| Area | Entities |
|---|---|
| Tenancy and auth | Organisation, User, Role, Permission, RolePermission, UserRole, RefreshToken, Invitation, PasswordResetToken |
| Organisation | Department, Designation, Location, OrgSettings |
| Employee | Employee, EmployeeSensitive (encrypted fields), EmployeeDocument, ChangeRequest, EmploymentHistory |
| Attendance | AttendanceSession (punches), AttendanceDay (computed status), Regularisation, Holiday, AttendanceMonthSummary (with locked flag) |
| Leave | LeaveType, LeavePolicy, LeavePolicyAssignment, LeaveRequest, **LeaveLedgerEntry** |
| Payroll | SalaryComponent, SalaryStructure, EmployeeSalaryAssignment (effective-dated), StatutoryRuleTable (versioned, effective-dated), PayrollRun, PayrollLine (per employee per component), Payslip, ManualTaxEntry |
| Recruitment | JobOpening, JobCriterion, Candidate, CandidateApplication, StageHistory, Interview, InterviewFeedback, ParsedResume, CandidateScore, CriterionScore (with evidence) |
| Performance | Objective, KeyResult, CheckIn, ReviewCycle, Review, ReviewDraft (AI), FeedbackNote |
| Projects | Project, ProjectMember, Task, TimesheetWeek, TimesheetEntry |
| Learning | Course, CourseSkill, CourseAssignment |
| Skills | Skill (taxonomy with synonyms), EmployeeSkill (source: manual / AI-confirmed), RoleSkillRequirement, SkillSuggestion |
| AI platform | LLMCallLog, PromptTemplateVersion (in repo, referenced by ID), AISettings (per tenant), AIUsageMonthly |
| RAG | PolicyDocument, DocumentVersion, DocumentChunk (text, embedding vector, page, section, audience), CopilotConversation, CopilotMessage (with citations), CopilotFeedback |
| Agents | AgentRun, AgentStep, ProposedAction (status: pending / approved / edited / rejected / executed / failed), LangGraph checkpoint tables |
| Prediction | ModelVersion (with model-card reference), AttritionScore (band, top factors, model version, scored_at) |
| Automation | AutomationRule, AutomationExecution, DecisionBrief (cached) |
| Supporting | Notification, EmailOutbox, FileObject, AuditLog, PrivacyAcknowledgement, RetentionPolicy |

### 15.3 Data rules
- Money uses fixed-point decimals. Dates and times are stored in UTC and displayed in the organisation's time zone. Payroll and leave are date-based (no time zone shifts).
- History is preserved for salary assignments, leave (ledger), stage changes, statutory rules and documents. Nothing that affects pay is overwritten in place.
- Every AI output is stored with provenance: model, provider, prompt version, timestamp and (for RAG) source chunk IDs.
- **Synthetic seed data** (`MUST`): a script creates 3 demo tenants with realistic but fictitious employees, attendance and leave history, payroll configuration, policy documents written for the project, jobs, synthetic resumes, OKRs, courses and skills. It is reproducible from a fixed seed.

### 15.4 Retention (defaults; configurable; `[ASSUMPTION]`, not legal advice)
| Data | Default retention |
|---|---|
| Rejected candidates | 180 days, then anonymised |
| Exited employee personal data | Configurable; payroll records kept per statutory requirements |
| Audit logs | 2 years |
| LLM call logs (metadata) | 1 year; prompt bodies (if debug enabled) 7 days |
| Copilot conversations | Until deleted by the user, or 1 year |

---

## 16. Integrations

| Integration | Purpose | Requirements | Priority |
|---|---|---|---|
| **Google Gemini API** | Generation, structured output, tool calling, **embeddings** | Through module 9 only; key in environment; per-feature model config; timeouts and retries | MUST |
| **Anthropic Claude API** | Generation, structured output, tool calling | Through module 9 only; used as primary or fallback per feature `[DECISION D-20]` | MUST |
| **Email (SMTP / transactional provider)** | Invites, resets, approvals, payslip notices, agent-drafted emails (after approval) | Outbox table plus async sender with retry; templates; local capture with Mailpit; SPF/DKIM on the sending domain when deployed | MUST |
| **Object storage (S3-compatible)** | Resumes, policy documents, employee documents, payslip PDFs | Private bucket, tenant-prefixed keys, signed URLs | MUST |
| **Error tracking** | Runtime error visibility | Free-tier hosted service or self-hosted; PII scrubbing | SHOULD |
| Calendar, SSO, biometric devices, job boards, banks, accounting | — | — | Out of scope |

---

## 17. Decisions

Approved as recommended by the owner on 16 Dec 2026, except **D-03**, which needs input from the owner and remains open. **D-16** was decided by the owner on 18 Dec 2026.

| ID | Decision | Outcome |
|---|---|---|
| D-01 | Custom roles in the MVP? | ✅ **Approved** (16 Dec 2026): no custom roles. Six fixed roles. |
| D-02 | Realistic weekly hours available? | ✅ **Decided:** about 25 h a week (~310 h in total). See §5.1. |
| D-03 | Incorporate feedback from the 12 Dec analysis review | ⏳ **Open:** needs the feedback from the 12 Dec review. Update this PRD before 9 Jan. |
| D-04 | Module 15 vs module 12 overlap | ✅ **Approved** (16 Dec 2026): keep both, with the split in §7.15. Merge 15 into 12 if behind. |
| D-05 | Module tiering (§5.2) | ✅ **Approved** as proposed (16 Dec 2026). |
| D-06 | Tenant isolation mechanism | ✅ **Decided** (ARCHITECTURE A-06, 16 Dec 2026): shared schema plus `organisation_id` plus Postgres RLS as a second layer. |
| D-07 | TDS handling | ✅ **Approved** (16 Dec 2026): manual monthly TDS entry; full computation out of scope. |
| D-08 | Embedding provider | ✅ **Decided** (ARCHITECTURE A-09, 16 Dec 2026): Gemini embeddings at 768 dimensions, with the model and dimension fixed per index. |
| D-09 | Retrieval method | ✅ **Decided** (ARCHITECTURE A-10, 16 Dec 2026): hybrid (pgvector plus Postgres full-text). Reranking only if the evaluation shows it is needed. |
| D-10 | Blind-scoring field list | ✅ **Approved** (16 Dec 2026): the field list in FR-AIR-02, including institution names. |
| D-11 | Org Admin access to sensitive data and payroll approval | ✅ **Approved** (16 Dec 2026): no. Separation of duties. |
| D-12 | Attrition model training data | ✅ **Approved** (16 Dec 2026): train on a documented synthetic dataset generated from HRFlow's own schema, with openly stated assumptions, and label the model a **pipeline demonstration**, not a validated predictor. |
| D-13 | Manager visibility of attrition risk | ✅ **Approved** (16 Dec 2026): team aggregate only. |
| D-14 | Decision brief gives no recommendation | ✅ **Approved** (16 Dec 2026): facts and policy only; no recommendation. |
| D-15 | Background job library | ✅ **Decided** (ARCHITECTURE A-01, 16 Dec 2026): SAQ behind an `enqueue()` wrapper (amended from arq, which requires an old redis-py). Not Celery. |
| D-16 | Monthly LLM budget cap | ✅ **Decided** (18 Dec 2026): 2,000,000 tokens per tenant per month, the default `ai_monthly_token_budget` every new tenant gets (FR-LLM-07). An Org Admin can change it in the AI settings. |
| D-17 | Vue component library | ✅ **Decided** (DESIGN D-D5, 16 Dec 2026): Reka UI primitives plus TanStack Table, styled with Tailwind. |
| D-18 | Email provider | ✅ **Approved** (16 Dec 2026): a transactional provider with a free tier; Mailpit for development. The specific provider is chosen at deployment setup. |
| D-19 | Cloud host | ✅ **Approved** (16 Dec 2026): a single VM with Docker Compose and self-hosted Postgres with nightly backups (ARCHITECTURE A-07, A-08). The specific cloud provider is chosen at deployment setup. |
| D-20 | Default LLM per feature | ✅ **Approved** (16 Dec 2026): decide per feature after a small comparison on our own evaluation sets (quality, latency, cost). Record the result in the report. |
| D-21 | Product name | ✅ **Approved** (16 Dec 2026): keep "HRFlow AI" as the working name. Check for naming conflicts before final submission. |

---

## 18. Risks

| ID | Risk | Likelihood / impact | Mitigation |
|---|---|---|---|
| R-01 | **Scope exceeds solo capacity** | High / High | Tiering, the cut order (§5.4), building foundations before 9 Jan, weekly status review against this PRD |
| R-02 | Cross-tenant data leak | Medium / Critical | Server-side scoping, RLS, isolation test suite as a release blocker |
| R-03 | LLM hallucination in policy answers | Medium / High | Grounding threshold, citations, refusal behaviour, evaluation set |
| R-04 | **No real data for the attrition model**; results not meaningful | High / Medium | Honest model card; advisory banding; fall back to a rule-based score per the cut order |
| R-05 | Statutory payroll values outdated or incorrect | Medium / High | Configurable, effective-dated rule tables with cited sources; a disclaimer that this is an academic project, not certified payroll software |
| R-06 | Bias in AI resume scoring | Medium / High | Blind scoring, explicit criteria, evidence quotes, no auto-reject, agreement evaluation |
| R-07 | LLM API cost overrun or quota limits | Medium / Medium | Budgets, caching of deterministic-input results, small models where adequate, test doubles in CI |
| R-08 | Provider API changes or outage during the demo | Low / High | Fallback provider; a recorded backup demo video |
| R-09 | Year-end holidays reduce capacity before the design review | High / Medium | Front-load design documents; keep the foundation build small |

---

## 19. MVP scope, out of scope, success criteria

### 19.1 MVP (final submission, 13 Mar 2027)
- All Tier 1 modules (1, 2, 3, 9, 10, 11) and supporting audit logging and notifications: `MUST` items complete.
- All Tier 2 modules (4, 5, 6, 12): `MUST` items complete.
- All Tier 3 modules (7, 8, 13, 14, 15): one end-to-end slice each, as defined, subject to the cut order.
- Journeys J1–J6 demoable end to end. J7–J9 demoable unless cut.
- Deployed over HTTPS with synthetic seed data, CI green, and documented evaluation results.

### 19.2 Out of scope (explicit)
- Native mobile apps
- SSO
- Biometric or GPS attendance
- Full TDS computation, Form 16, bank files, arrears, full and final settlement, reimbursements and expenses
- Candidate portal
- Calendar, video and job-board integrations
- 360 feedback and calibration
- SCORM or quiz authoring
- Project billing
- Multi-currency and multi-language
- Custom-role builder
- Headcount forecasting
- Any autonomous AI action without human approval
- Microservices or Kubernetes
- Qdrant or any separate vector database
- Fine-tuning models
- Real personal data

### 19.3 Success criteria
`[ASSUMPTION]` These are proposed targets. Measure and report the actual values honestly, including any misses.

| # | Criterion | Target |
|---|---|---|
| SC-01 | Tenant-isolation test suite | 100% pass; covers every tenant-owned resource type |
| SC-02 | Payroll golden tests and leave-engine tests | 100% pass; ≥ 90% line coverage on both engines |
| SC-03 | RAG evaluation (≥ 30 questions) | ≥ 80% correct answers with correct citation; 100% of unanswerable questions refused; **0** cross-audience leaks |
| SC-04 | Resume criterion-scoring agreement with manual rubric (≥ 20 resumes) | Reported honestly. Target ≥ 75% per-criterion agreement. Disagreements analysed |
| SC-05 | Human-approval gates | 100% of §8 actions are impossible to execute without an explicit human confirmation (verified by tests) |
| SC-06 | E2E journeys J1–J6 | Automated Playwright tests pass on the deployed build |
| SC-07 | Performance | NFR-PERF-01 and NFR-PERF-02 met at demo scale (measured, reported) |
| SC-08 | Security self-assessment | ASVS L1 checklist completed; no open critical or high dependency vulnerabilities |
| SC-09 | Deployment | Public HTTPS URL, automated backups, a documented restore test |
| SC-10 | Review milestones | 30 Jan: §5.3 met. 27 Feb: deployed, testing complete. 13 Mar: report and demo submitted |

---

## 20. Delivery plan aligned to the reviews

| Phase | Window | Deliverables |
|---|---|---|
| **P0: Design + foundation** | 16 Dec → 9 Jan | PRD approved (this document). Architecture document, ERD, API outline, wireframes for key screens, AI design (RAG, agent graph, evaluation plan). **Also built:** repo skeleton, Docker Compose, CI, auth, tenancy, RBAC, audit log, base Vue layout. |
| **P1: Core + AI platform** | 9 Jan → 30 Jan | Modules 2 and 3 complete; module 9 complete; module 10 end to end; module 4 basic; module 11 parsing; notifications; staging deployment. **Review: 60–70% of tiered scope.** |
| **P2: Breadth** | 30 Jan → 20 Feb | Module 11 complete; module 5; module 6; module 12; Tier 3 slices (7, 8, 13, 14, 15) per the cut order. |
| **P3: Test + deploy** | 20 Feb → 27 Feb | E2E tests, evaluation runs, security checklist, production deployment, backups. **Review.** |
| **P4: Hardening + report** | 27 Feb → 13 Mar | Bug fixes only, documentation, project report, demo video. **No new features.** |

---

## 21. Glossary

| Term | Meaning |
|---|---|
| Tenant / Organisation | One customer organisation; its data is isolated from every other tenant |
| LOP | Loss of pay: unpaid days deducted from salary |
| PF / ESI / PT / TDS | Indian statutory payroll items: Provident Fund, Employees' State Insurance, Professional Tax, Tax Deducted at Source |
| RAG | Retrieval-Augmented Generation: the LLM answers using retrieved document passages |
| RLS | PostgreSQL Row-Level Security |
| HITL | Human-in-the-loop: a human approves before an action executes |
| OKR | Objectives and Key Results |
| Model card | A document describing an ML model's data, features, metrics, limitations and intended use |
