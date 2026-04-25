<!-- DRAFT: eval/README.md rewrite pending Phase 5B — runner table reflects pre-restructure layout -->

# Evaluation Suite

This directory contains all evaluation runners, test cases, and reports for the UNC Charlotte Academic Policy Assistant.

## Runners

| Runner | Test Cases | What It Evaluates |
|--------|:----------:|-------------------|
| `run_m5_streamlit_tests.py` | 24 | Core pipeline: answerable, not-found, OOS, adversarial |
| `run_m6_tests.py` | 8 | Source validation after corpus expansion (7→15 sources) |
| `run_m8_tests.py` | 23 | Upload mode: validation, cross-modal, safety |
| `run_m8_realworld_tests.py` | 35 | Real-world reliability: greetings, false positives, edge cases |
| `run_agent_tests.py` | 16 turns | Multi-turn: pronoun resolution, topic switching, OOS mid-conversation |
| `runners/retrieval_run.py` | 53 | Source-level recall@4 across single/multi/not-found queries |
| `runners/ragas_run.py` | 20 | RAGAS faithfulness + context precision |
| `run_load_test.py` | 10 × 3 | Concurrent load test at 1/3/5 users |
| `m4_llm_eval_runner.py` | 30 | M4 prompt engineering A/B comparisons |

## Running

```bash
# Unit tests (no API keys needed)
python -m pytest tests/ -v

# Integration tests (require ANTHROPIC_API_KEY + OPENAI_API_KEY)
python eval/run_m5_streamlit_tests.py
python eval/runners/ragas_run.py
python eval/runners/load_run.py
# etc.
```

## Reports

Results are saved as CSV and JSON in this directory. Key reports:
- `ragas_results.json` — faithfulness and context precision scores
- `load_test_report.json` — latency and throughput at 3 concurrency levels
- `retrieval_eval_report.json` — recall@4 for 53 queries
- `agent_test_report.json` — multi-turn conversation test results

## Notes

- All integration tests make live API calls and cost real tokens
- RAGAS evaluation uses OpenAI GPT-4 as the judge LLM
- Results have inherent non-determinism (LLM-generated); aggregate scores stable within ±0.02
