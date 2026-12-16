# ADR 0010: Hybrid retrieval with RRF and a relevance gate

- **Decision ID:** A-10 (= PRD D-09)
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §10.4 and §20

## Context

Policy questions mix exact terms (leave types, clause names) and paraphrases.

## Decision

Combine pgvector HNSW search with Postgres full-text search, fuse with **reciprocal rank fusion**, and apply a relevance gate. No reranker unless the evals show a need.

## Consequences

- No relevant passages means the fixed "not found" reply, with no generation.
- Retrieval quality is measured in `docs/evals/`.
