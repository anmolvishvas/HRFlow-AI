# docs/

All project documentation. `README.md` and `AGENTS.md` stay at the repository root (GitHub shows the README on the front page, and coding agents look for `AGENTS.md` there).

## Source-of-truth documents

| Document | Contents |
|---|---|
| [`PRD.md`](PRD.md) | Product requirements: 15 modules, roles, journeys, human-approval points, success criteria |
| [`DESIGN.md`](DESIGN.md) | UI design system, AI interaction patterns, masking, states |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Modular monolith, multi-tenancy, AI architecture, deployment |
| [`DATABASE.md`](DATABASE.md) | Data model, ER diagrams, data dictionary, row-level security, retention |
| [`API.md`](API.md) | Endpoints, auth, streaming, external APIs, failure handling |

## Planning and progress

| Document | Contents |
|---|---|
| [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) | Phases and weekly schedule |
| [`STATUS.md`](STATUS.md) | Implementation status: implemented / partial / proposed |

## Folders

| Folder | Contains |
|---|---|
| [`adr/`](adr/) | Architecture Decision Records, one per approved `A-` decision |
| [`api/`](api/) | Exported OpenAPI snapshots, one per release |
| [`evals/`](evals/) | RAG and resume-scoring eval sets and recorded results |
| [`model-cards/`](model-cards/) | Model cards for trained models (attrition) |
