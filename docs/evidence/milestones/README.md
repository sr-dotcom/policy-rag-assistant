# docs/evidence/milestones/

Original course milestone submissions for DSBA 6010 / ITIS 6010, Spring 2026.
Preserved as produced. Not all milestones have an evidence directory —
some had no supplementary artifacts beyond the submitted document.

## Directories

| Directory | Milestone | Contents |
|---|---|---|
| `M02/` | Project Proposal | `M02-proposal.pdf` |
| `M03/` | LLM Experiments | Evidence report, raw outputs (JSON/CSV), score sheet, test cases |
| `M04/` | Prompt Engineering | Evidence report, LLM eval runner, test cases |
| `M06/` | Fine-tuning Decision | Evidence report, M6 runner, test cases, test report |
| `M07/` | RAG Pipeline (product foundation) | Audit closure, phase summaries (`m7-product-foundation/`) |
| `M08/` | Multimodal | Evidence report, standard + real-world test cases, reports, runners |
| `M11/` | Performance | `M11-performance.md` |
| `M12/` | Security Audit | `M12-security-audit.md` |
| `M13/` | Deployment | `M13-deployment.md` |
| `M14/` | Cost Analysis | `M14-cost-analysis.md` |
| `M15/` | Final Report | `M15-final-report.md` |
| `M002/` | Pipeline Unification (internal) | `verification-report.md` |

Milestones M01, M05, M09, and M10 are not archived here (no supplementary
artifacts committed).

## Relationship to the journey chapters

Milestone submissions describe what was decided at submission time. Journey
chapters describe the system in its current state. The two diverge where the
system evolved post-submission — most notably the M002 unification sprint
(April 2026) which collapsed three divergent execution paths into one
canonical generator. See `docs/journey/13-lessons.md` for what changed.

## Notes

- Python runner files in these directories are not active code — they
  reference pre-restructure paths and will not run without modification
- JSON/CSV files are original outputs from evaluation runs at the time of
  each milestone; they do not reflect the current system's performance
