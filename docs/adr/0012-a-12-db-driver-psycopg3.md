# ADR 0012: psycopg 3 as the only database driver

- **Decision ID:** A-12
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §2.1 and §20

## Context

SQLAlchemy and the LangGraph Postgres checkpointer both need a driver.

## Decision

Use **psycopg 3** (async) for both.

## Consequences

- One driver to configure and upgrade; asyncpg was rejected because it would mean two.
