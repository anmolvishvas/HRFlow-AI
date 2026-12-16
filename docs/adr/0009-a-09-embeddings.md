# ADR 0009: Gemini embeddings at 768 dimensions

- **Decision ID:** A-09 (= PRD D-08)
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §10.2, §10.4 and §20

## Context

RAG needs embeddings for policy documents within budget.

## Decision

Use a Gemini embedding model at **768 dimensions**; the model name and dimension are recorded on every chunk.

## Consequences

- The exact model is verified when Phase 10 starts.
- Recording the model per chunk allows re-embedding later without ambiguity.
