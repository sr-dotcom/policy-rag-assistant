# docs/

Documentation for the Academic Policy Assistant.

## Layout

| Path | Purpose |
|---|---|
| `journey/` | 13-chapter narrative of how the system was built and every major decision |
| `evidence/` | Supporting artifacts: audits, screenshots, research, original course submissions |
| `api.md` | FastAPI endpoint reference |
| `architecture.md` | Architecture overview (current state) |
| `deployment.md` | Operational deployment runbook |
| `operations/runbook.md` | Post-deploy health checks, E2E smoke suite, rollback procedure |
| `implementation_blueprint.md` | Implementation reference document |

## Where to start

| If you're a... | Read first |
|---|---|
| Reviewer with 20 minutes | `journey/08-architecture.md`, `journey/09-evaluation.md` |
| Engineer evaluating judgment | Add `journey/12-cost.md`, `journey/13-lessons.md` |
| Operator running this system | `deployment.md`, `journey/11-deployment.md`, `operations/runbook.md` |
| Course instructor | `evidence/milestones/` for original submissions |
| Someone extending the system | `journey/06-rag-pipeline.md`, `journey/08-architecture.md` |

## journey/ vs evidence/

`journey/` is authored for portfolio readers — current-state form, recruiter
grade. `evidence/` is the archive of original artifacts as produced during
development. They serve different audiences. See each subdirectory's README.

Full chapter index: [`journey/README.md`](journey/README.md)
