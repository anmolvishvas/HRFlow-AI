# ADR 0001: Background jobs with arq behind an enqueue wrapper

- **Decision ID:** A-01
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §2.1, §10.9 and §20

## Context

Imports, emails, accrual, embeddings, agent runs and payroll previews must run outside the request. Redis is already part of the stack.

## Decision

Use **arq** (async, Redis-backed, with cron) and call it only through `core/jobs.enqueue()`. SAQ is the fallback.

## Consequences

- arq has low maintenance activity; check its status when Phase 3 starts.
- Because callers only use `enqueue()`, swapping to SAQ is a contained change.
- Celery, RQ and Dramatiq were rejected as heavy or sync-first.
