<!-- DRAFT: docs/evidence/README.md content authoring pending Phase 5B -->

# Evidence Archive

Archived development artifacts preserved for portfolio fidelity.
Files here are **historical** — they are not consumed by the running application.

## Structure

<!-- DRAFT: describe each subdirectory -->

| Directory | Contents |
|---|---|
| `audits/` | Code and architecture audit reports (2026-04-18 – 2026-04-25) |
| `dev-tooling/` | Project-specific IDE and tooling configuration (CLAUDE.md, MCP config, skills) |
| `graphify/2026-04-25/` | Knowledge graph export: 2131 nodes, 4125 edges, 146 communities |
| `milestones/M##/` | Raw data, test reports, and runner scripts archived per milestone |
| `planning/` | Implementation planning documents (Feb–Mar 2026) |
| `research/` | Background research documents (production readiness, Layer 2) |
| `screenshots/` | UI screenshots: audit captures, verification runs, current state |

## Notes

- `docs/evidence/` is excluded from ruff linting (archived Python files may have style issues)
- References inside these files point to original paths (pre-restructure) for historical accuracy
