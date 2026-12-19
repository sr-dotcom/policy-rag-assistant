# eval/

Evaluation suites for the Academic Policy Assistant. Runners exercise the
live system; results record performance over time; cases define correctness.

## Layout

| Directory | What's there |
|---|---|
| `runners/` | Seven executable runners + one helper (`_pipeline_drain.py`) |
| `cases/` | Input test cases with ground-truth labels |
| `results/` | JSON and CSV output from running each runner |
| `fixtures/` | Canned SSE responses for the regression oracle |

## Runners

| Script | Cases | What it measures | Cadence |
|---|---|---|---|
| `runners/golden_run.py` | 28 (from `cases/golden_28.json`) | Pipeline regression: answerable, OOS, adversarial, not-found | Manual; pull requests (not run yet) |
| `runners/ragas_run.py` | 30 (internal) | RAGAS faithfulness + context precision (gpt-4o-mini judge) | Manual; weekly (not run yet) |
| `runners/retrieval_run.py` | 53 (from `cases/retrieval_53.json`) | Source-level Recall@4 of embedding search. With `--hybrid`: Recall@6 of the search that the app uses (not run yet) | Manual |
| `runners/agent_run.py` | Multi-turn | Multi-turn pronoun resolution, topic switching | Manual |
| `runners/load_run.py` | Synthetic | Concurrency 1 / 3 / 5 users, latency, error rate | Manual |
| `runners/failure_analysis.py` | Last RAGAS output | Categorise failures into 7 buckets | Manual |
| `runners/sse_baseline_capture.py` | — | Capture live SSE responses as canned fixtures | Manual |

The pull-request and weekly workflows are set up, but they have not run these questions
on GitHub yet. The saved golden and RAGAS results are from
April 2026, before this repository was published.

## Run

```bash
# Requires ANTHROPIC_API_KEY and OPENAI_API_KEY
python -m eval.runners.golden_run
python -m eval.runners.ragas_run
python -m eval.runners.retrieval_run
python -m eval.runners.retrieval_run --hybrid
python -m eval.runners.agent_run
python -m eval.runners.load_run

# Needs no keys, but reads the output of ragas_run
python -m eval.runners.failure_analysis
```

These runners write to `eval/results/` and overwrite the `*_latest.*` files, except
the RAGAS runner. It writes `eval/ragas_results.json`, which git ignores. To keep a
run, copy it to `eval/results/` under a new name.

## Interpreting results

See `eval/results/README.md` for what each output file represents and which
baseline it compares against.

See `docs/journey/09-evaluation.md` for the methodology behind each suite,
including the gpt-4o-mini judge selection rationale.
