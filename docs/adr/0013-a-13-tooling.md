# ADR 0013: Tooling: uv, ruff, mypy; pnpm, ESLint, vue-tsc

- **Decision ID:** A-13
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §2, §16 and §20

## Context

A solo project needs fast, strict tooling with committed lockfiles.

## Decision

Backend: **uv**, **ruff**, **mypy** (`--strict`, AG-01). Frontend: **pnpm**, **ESLint**, **vue-tsc**.

## Consequences

- All checks run in CI on every pull request.
- TypeScript is pinned to 6.0 for now (IMPLEMENTATION_PLAN SF-02).
