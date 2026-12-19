# docs/evidence/

Original documents from the development of this project, kept as a record.
The running application does not use them.

`docs/journey/` is different: it explains the project to readers who are new
to it. The files here are kept as they were written at the time. Later
corrections are dated notes.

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
