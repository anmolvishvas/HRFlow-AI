# ADR 0002: Error tracking with Sentry (optional)

- **Decision ID:** A-02
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §2.1, §15 and §20

## Context

Production errors need visibility beyond logs, without leaking personal data.

## Decision

Use the **Sentry** free tier with `send_default_pii = false` and a scrubbing hook. It is optional; logs alone are acceptable if it is not set up.

## Consequences

- Personal data rules in AGENTS §8.2 apply to everything sent to Sentry.
- The DSN comes from the environment and is unset locally.
