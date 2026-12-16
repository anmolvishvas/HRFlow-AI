# ADR 0008: Self-hosted Postgres on the VM

- **Decision ID:** A-08
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §17.1 and §20

## Context

The database needs pgvector and reliable backups within a student budget.

## Decision

Self-host Postgres (pgvector image) on the VM with nightly encrypted backups. Move to a managed Postgres if budget allows and it supports pgvector.

## Consequences

- Backups and a tested restore are part of the deployment phase (PRD SC-09).
