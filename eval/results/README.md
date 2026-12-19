# eval/results/

Output from evaluation runners. All `*_latest.*` files are overwritten
each time the corresponding runner is executed.

## Files

| File | Runner | Notes |
|---|---|---|
| `ragas_v4_judge_gpt4o_mini.json` | `runners/ragas_run.py` | **Canonical current RAGAS** — gpt-4o-mini judge, 2026-04-26 |
| `ragas_v4_judge_gpt4o_mini.metadata.json` | — | Sidecar: judge config, baseline comparison |
| `ragas_v4_post_m002_unification.json` | `runners/ragas_run.py` | Historical — post-M002, Claude judge, 2026-04-23 |
| `ragas_v4_post_m002_unification.metadata.json` | — | Sidecar for above |
| `ragas_v3_baseline.json` | `runners/ragas_run.py` | Historical — pre-M002 baseline, Claude judge, 20 questions, 2026-03-31 |
| `golden_latest.json` | `runners/golden_run.py` | Last golden run, 2026-04-23: the first 24 cases (C25–C28 came later) |
| `golden_latest.csv` | `runners/golden_run.py` | CSV export |
| `retrieval_latest.json` | `runners/retrieval_run.py` | Last recall run, 2026-04-26: 53 queries, embedding search only |
| `retrieval_latest.csv` | `runners/retrieval_run.py` | CSV export |
| `agent_latest.json` | `runners/agent_run.py` | Last multi-turn run, 2026-03-21: before the pipeline was unified |
| `agent_latest.csv` | `runners/agent_run.py` | CSV export |
| `load_latest.json` | `runners/load_run.py` | Last load test, 2026-03-30 (concurrency 1/3/5): before the pipeline was unified |
| `failure_analysis_latest.json` | `runners/failure_analysis.py` | RAGAS failure categorisation (7 buckets), made from `ragas_v3_baseline.json` |
| `faithfulness_report.md` | — | Narrative faithfulness analysis |
| `manual_qa_checklist.md` | — | Human QA checklist |

## Canonical RAGAS scores (current)

`ragas_v4_judge_gpt4o_mini.json` — judge: gpt-4o-mini (independent, not the model under test)

| Metric | Score | Gate |
|---|---|---|
| Faithfulness | **0.7788** | ≥ 0.65 (PASS) |
| Context precision | **0.8976** | informational |

In this run the judge read chunks from embedding search, although the app had
answered from hybrid search, and the app used Claude Sonnet 4. The runner now gives
the judge the chunks the app used. The scores have not been measured again.

## RAGAS score history

| File | Judge | Faithfulness | Context precision |
|---|---|---|---|
| `ragas_v3_baseline.json` (20 questions) | Claude Sonnet 4 | 0.7136 | 0.6994 |
| `ragas_v4_post_m002_unification.json` | Claude Sonnet 4 | 0.7223 | 0.7540 |
| `ragas_v4_judge_gpt4o_mini.json` | gpt-4o-mini | **0.7788** | **0.8976** |

This table used to give 0.6938 and 0.7536 for the first file. Those are the scores of a
30-question run that was published on 9 April 2026 but not saved. The sidecar of the
second file still compares with them, and it names a commit that is not in this repository.

Scores across different judges are not directly comparable in absolute level —
compare runs that share a judge. See `docs/journey/09-evaluation.md` for the rationale.

## When to regenerate

| Trigger | Suite |
|---|---|
| Code change in `src/pipeline/` | Golden + RAGAS |
| Code change in `src/retrieval.py` or `src/ingest.py` | Retrieval + RAGAS |
| Corpus update (re-ingest) | All suites |
| Pre-release | All suites |
