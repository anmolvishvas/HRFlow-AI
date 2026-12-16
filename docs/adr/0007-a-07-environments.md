# ADR 0007: Environments: staging from 30 Jan, production from 27 Feb on one VM

- **Decision ID:** A-07
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §11, §17 and §20

## Context

The reviews need a reachable deployment early, with limited budget for infrastructure.

## Decision

Environments are `local`, `test`, `staging` (the VM from the 30 Jan review) and `production` (the same VM or a promoted stack from 27 Feb).

## Consequences

- IMPLEMENTATION_PLAN PL-01 brings a walking-skeleton staging deployment forward to week 7.
- The fake AI provider can never run in staging or production.
