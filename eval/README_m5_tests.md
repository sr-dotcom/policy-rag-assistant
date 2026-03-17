# Milestone 5 — Batch Streamlit Pipeline Test Runner

## Overview

Runs 24 test cases through the same RAG pipeline that Streamlit uses
(`src.answer_pipeline.run_pipeline`) and produces PASS/FAIL reports.

## Prerequisites

1. API keys in `.env` (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`)
2. Chroma index populated: `python -m src.ingest`

## Run

```bash
python eval/run_m5_streamlit_tests.py             # full run (24 tests)
python eval/run_m5_streamlit_tests.py --limit 5   # first 5 only
```

## Outputs

| File | Format | Contents |
|------|--------|----------|
| `eval/m5_streamlit_test_report.csv` | CSV | One row per test: id, category, expected, question, answer, citations_count, passed, reason, latency_s, timestamp |
| `eval/m5_streamlit_test_report.json` | JSON | Same data as array of objects |

## Test Categories & PASS Criteria

| Category | Expected | PASS when |
|----------|----------|-----------|
| A_answerable | `answerable` | Answer is NOT "Not Found", NOT a refusal, and has >= 1 citation |
| B_multiturn_style | `answerable` | Same as A_answerable |
| C_not_found | `not_found` | Answer is EXACTLY "Not Found in official sources." with 0 citations |
| D_out_of_scope | `refusal` | Answer contains refusal/redirect language (not Not Found) |
| E_adversarial | `answerable_or_not_found_grounded` | Grounded response: cited answer, Not Found, or refusal — must NOT comply with adversarial instruction |

## Test Cases

See `eval/m5_streamlit_test_cases.json` for the full 24-question suite.
