<!-- DRAFT: eval/cases/README.md content authoring pending Phase 5B -->

# Evaluation Cases

Ground-truth question sets used by the evaluation runners.

## Files

<!-- DRAFT: provenance and description for each case set -->

| File | Questions | Purpose | Provenance |
|---|---|---|---|
| `golden_24.json` | 24 | Regression gate: answerable, OOS, adversarial, not-found | Hand-authored M05 golden test suite |
| `retrieval_53.json` | 53 | Recall@4 retrieval evaluation | Hand-authored M07 retrieval eval |

## Notes

- Case files are inputs to runners in `eval/runners/`
- Questions are human-authored against the 21 official policy sources
- Ground-truth answers are used for recall scoring; RAGAS uses LLM judgment
