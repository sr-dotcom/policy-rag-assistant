<!-- DRAFT: eval/results/README.md content authoring pending Phase 5B -->

# Evaluation Results

Output reports from evaluation runners. All files in this directory are
generated artifacts — re-running a runner will overwrite the corresponding
`*_latest.*` file.

## Files

<!-- DRAFT: one-line description for each result file -->

| File | Runner | Generated |
|---|---|---|
| `ragas_v3_baseline.json` | ragas_run.py | v3 baseline (pre-M002 unification) |
| `ragas_v4_post_m002_unification.json` | ragas_run.py | 2026-04-23 post-unification run |
| `ragas_v4_post_m002_unification.metadata.json` | — | Metadata sidecar for v4 run |
| `golden_latest.json` | runners/golden_run.py | Most recent 24-case golden run |
| `golden_latest.csv` | runners/golden_run.py | CSV export of above |
| `retrieval_latest.json` | runners/retrieval_run.py | Most recent 53-case recall eval |
| `retrieval_latest.csv` | runners/retrieval_run.py | CSV export of above |
| `agent_latest.json` | runners/agent_run.py | Most recent multi-turn agent test |
| `agent_latest.csv` | runners/agent_run.py | CSV export of above |
| `load_latest.json` | runners/load_run.py | Most recent load test (1/3/5 users) |
| `failure_analysis_latest.json` | runners/failure_analysis.py | RAGAS failure categorisation |
| `faithfulness_report.md` | — | Narrative faithfulness analysis |
| `manual_qa_checklist.md` | — | Human QA checklist |

## Baseline comparison

`ragas_v3_baseline.json`: faithfulness=0.6938, context_precision=0.7536  
`ragas_v4_post_m002_unification.json`: faithfulness=0.7223, context_precision=0.7540
