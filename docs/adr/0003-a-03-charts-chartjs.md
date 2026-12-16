# ADR 0003: Charts with Chart.js via vue-chartjs

- **Decision ID:** A-03
- **Status:** Accepted, 16 Dec 2026
- **Source:** ARCHITECTURE.md §2.2 and §20

## Context

Dashboards need a small set of charts with tooltips, styled with DESIGN tokens.

## Decision

Use **Chart.js** through **vue-chartjs**.

## Consequences

- ECharts was rejected as heavier than needed.
- Chart colours come from DESIGN §2.3 tokens, never raw values.
