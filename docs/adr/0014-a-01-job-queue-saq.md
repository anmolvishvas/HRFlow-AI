# ADR 0014: Background jobs with SAQ behind the jobs wrapper

- **Decision ID:** A-01 (amended)
- **Status:** Accepted, 16 Dec 2026. Supersedes [0001](0001-a-01-job-queue-arq.md).
- **Source:** ARCHITECTURE.md §2.1, §10.9 and §20

## Context

ADR 0001 chose arq and asked for its status to be checked when Phase 3 started. At that point arq 0.28 (April 2026) required redis-py < 6, while the backend used redis-py 8. SAQ 0.26.5 (October 2026, MIT) requires redis-py < 8.

## Decision

Use **SAQ** with its Redis queue, called only through `core/jobs` (`enqueue`, `dispatch`) and `app/worker.py`. The backend uses redis-py 7.

## Consequences

- redis-py moves from 8 to 7, the newest version SAQ supports; revisit when SAQ allows 8.
- SAQ adds `croniter` (MIT) for cron jobs.
- Callers never import SAQ, so another swap stays contained.
