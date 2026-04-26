# docs/evidence/

Supporting artifacts preserved for portfolio fidelity. Files here are
historical — they are not consumed by the running application.

Distinct from `docs/journey/`: journey is the portfolio narrative in
current-state form. Evidence is the archive of original artifacts as
produced. They serve different audiences.

## Layout

| Directory | Contents |
|---|---|
| `audits/` | Code, architecture, security, and UI audit reports (2026-04-18 – 2026-04-25) |
| `milestones/` | Original course milestone submissions (M02–M15 + M002 internal milestone) |
| `screenshots/` | Three categories: `current/` (6 UX shots), `audit/` (52 captures), `verification/` (16 smoke-test captures) |
| `planning/` | Pre-implementation planning documents |
| `research/` | Research notes: production readiness, Layer 2 scope gate design |
| `graphify/` | Knowledge graph snapshots of the codebase (dated) |
| `dev-tooling/` | Project-specific IDE and tooling configuration archived at restructure time |

## Notes

- `docs/evidence/` is excluded from ruff linting — archived Python files
  may reference pre-restructure paths and will not pass current lint rules
- Journey chapters cite into this archive where helpful; evidence files do
  not link back to journey
