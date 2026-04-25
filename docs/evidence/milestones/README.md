<!-- DRAFT: docs/evidence/milestones/README.md content authoring pending Phase 5B -->

# Milestone Evidence Archive

Raw data, test reports, runner scripts, and supporting artifacts
archived per milestone for portfolio fidelity.

## Structure

<!-- DRAFT: describe each subdirectory -->

| Directory | Contents |
|---|---|
| `M002/` | M002 unification verification report |
| `M03/` | LLM experiment raw outputs and score sheets |
| `M04/` | Prompt engineering test cases and LLM eval runner |
| `M06/` | Source expansion test cases, reports, and M6 runner |
| `M07/` | m7-product-foundation: audit closure and phase summaries |
| `M08/` | Multimodal test cases, reports, and runners (standard + real-world) |

## Notes

- Python files here (runners) are not active code — they reference pre-restructure paths
- JSON/CSV files are original outputs from the evaluation runs at the time of each milestone
- `docs/evidence/` is excluded from ruff linting; do not run these scripts directly
