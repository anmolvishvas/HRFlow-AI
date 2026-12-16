# Architecture Decision Records

One short record per approved architecture decision (AGENTS §14). The decision tables in the source documents stay authoritative; an ADR records the context and consequences in one place.

## Index

| ADR | Decision ID | Title | Status |
|---|---|---|---|
| [0001](0001-a-01-job-queue-arq.md) | A-01 | Background jobs with arq behind an enqueue wrapper | Superseded by 0014 |
| [0002](0002-a-02-error-tracking-sentry.md) | A-02 | Error tracking with Sentry (optional) | Accepted |
| [0003](0003-a-03-charts-chartjs.md) | A-03 | Charts with Chart.js via vue-chartjs | Accepted |
| [0004](0004-a-04-module-boundaries-import-linter.md) | A-04 | Enforce module boundaries with import-linter | Accepted |
| [0005](0005-a-05-jwt-hs256.md) | A-05 | Sign JWTs with HS256 | Accepted |
| [0006](0006-a-06-tenant-isolation.md) | A-06 (= PRD D-06) | Tenant isolation: shared schema, application scoping and forced RLS | Accepted |
| [0007](0007-a-07-environments.md) | A-07 | Environments: staging from 30 Jan, production from 27 Feb on one VM | Accepted |
| [0008](0008-a-08-postgres-hosting.md) | A-08 | Self-hosted Postgres on the VM | Accepted |
| [0009](0009-a-09-embeddings.md) | A-09 (= PRD D-08) | Gemini embeddings at 768 dimensions | Accepted |
| [0010](0010-a-10-hybrid-retrieval.md) | A-10 (= PRD D-09) | Hybrid retrieval with RRF and a relevance gate | Accepted |
| [0011](0011-a-11-citations.md) | A-11 | Provider-neutral citation markers | Accepted |
| [0012](0012-a-12-db-driver-psycopg3.md) | A-12 | psycopg 3 as the only database driver | Accepted |
| [0013](0013-a-13-tooling.md) | A-13 | Tooling: uv, ruff, mypy; pnpm, ESLint, vue-tsc | Accepted |
| [0014](0014-a-01-job-queue-saq.md) | A-01 (amended) | Background jobs with SAQ behind the jobs wrapper | Accepted |

## Adding an ADR

1. Only after the owner approves the decision in its source document.
2. Copy the format of an existing record: decision ID, status and date, source section, then **Context**, **Decision** and **Consequences**, in a few lines each.
3. Name it `NNNN-<decision-id>-<short-title>.md` with the next number, and add it to the index in the same PR.
4. Never rewrite an accepted ADR. A changed decision gets a new ADR, and the old one's status becomes "Superseded by NNNN".
