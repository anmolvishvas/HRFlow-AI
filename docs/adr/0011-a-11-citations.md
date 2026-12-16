# ADR 0011: Provider-neutral citation markers

- **Decision ID:** A-11
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §10.4 and §20

## Context

Copilot answers must cite policy passages, whichever provider answered.

## Decision

The prompt requires `[n]` markers; the server parses and validates them against the provided chunks, stripping and flagging any that do not match.

## Consequences

- Works identically for Claude and Gemini.
- Provider-native citation features are not used.
