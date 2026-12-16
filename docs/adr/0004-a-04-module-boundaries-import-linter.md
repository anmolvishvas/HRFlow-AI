# ADR 0004: Enforce module boundaries with import-linter

- **Decision ID:** A-04
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §4.2 and §20

## Context

The modular monolith relies on modules calling each other only through public services, and on `payroll` and `leave` having no path to `app/ai`.

## Decision

Add lightweight **import-linter** contracts to CI.

## Consequences

- Contracts are added to CI once there are modules to check; the implementation plan does not yet schedule this.
- A contract may never be weakened to make a change pass (AGENTS §2.2).
- Code review is the fallback if a rule cannot be expressed.
