# ADR 0006: Tenant isolation: shared schema, application scoping and forced RLS

- **Decision ID:** A-06 (= PRD D-06)
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §8.2 and §20

## Context

Every organisation's data must stay isolated, enforced on the server, and a single forgotten filter must not leak data.

## Decision

Shared database and schema scoped by `organisation_id`, with two layers: application filtering using the tenant context from the verified token, and Postgres **RLS** (`ENABLE` + `FORCE`) under a non-owner app role. A missing context shows no rows.

## Consequences

- Every transaction sets the tenant context; this is centralised in `core/db.py`.
- Tests must run against real Postgres with the app role, because RLS is invisible to mocks.
- Cross-tenant IDs return 404.
