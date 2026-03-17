# Milestones Directory

Weekly milestone documentation for the UNC Charlotte Academic Policy Assistant project.

## Milestone Workflow

Each milestone follows this approach:
1. Goal definition — what the milestone aims to achieve
2. Implementation — code and configuration changes
3. Evaluation — testing and scoring against rubrics
4. Documentation — results and rationale recorded here

## Directory Structure

```
docs/milestones/
├── README.md                    # This file
├── m3_llm_experiments.md        # Milestone 3: LLM comparison experiments
├── m4_prompt_experiments.md     # Milestone 4: Prompt engineering experiments
├── m6_report.md                 # Milestone 6: New sources + evaluation
├── m6_evidence.md               # Milestone 6: Supporting evidence
└── m7-product-foundation/        # M7 milestone closure docs
```

## Related Directories

- `eval/` — Evaluation runners, test cases, and output reports
- `src/` — Application source code
- `docs/milestone8_multimodal.md` — Milestone 8 multimodal capability documentation

## Milestone Index

| # | Name | Status | Summary |
|---|------|--------|---------|
| 3 | LLM Experiments | Complete | Compared gpt-4o-mini, claude-sonnet-4-0, llama3.1:8b for evidence-grounded Q&A |
| 4 | Prompt Experiments | Complete | Compared instruction, few-shot, CoT techniques on claude-sonnet-4-0 |
| 5 | Tool-Calling RAG Runtime | Complete | Tool-calling retrieval pipeline, 24 batch tests (24/24) |
| 6 | New Sources + Evaluation | Complete | Added 8 new policy sources (15 total), 8 new tests (8/8) |
| 7 | Product Foundation | Complete | URL-first citations, paragraph chunking, retrieval eval, operational stability |
| 8 | Multimodal PDF Upload | Complete | Two-mode assistant (official + uploaded PDF), 23 tests (23/23) |
| 9 | Stabilization + Demo Hardening | Complete | Pipeline fixes, upload threshold tuning, UI polish. M5: 24/24, M8: 23/23 |

## Outputs

Evaluation artifacts are stored in `eval/`:
- `m3_test_cases.json` — M3 test case definitions
- `m3_llm_eval_runner.ipynb` — M3 LLM comparison notebook
- `m4_test_cases.json` — M4 test cases (40 cases, 4 categories)
- `m4_llm_eval_runner.py` — M4 automated evaluation script
- `m5_streamlit_test_cases.json` — M5 batch test cases (24)
- `run_m5_streamlit_tests.py` — M5 test runner
- `m6_test_cases.json` — M6 test cases (8)
- `run_m6_tests.py` — M6 test runner
- `retrieval_eval_cases.json` — M7 retrieval eval (53 queries)
- `run_retrieval_eval.py` — M7 retrieval eval runner
- `faithfulness_report.md` — M7 faithfulness spot-check (12 answers)
- `m8_test_cases.json` — M8 multimodal test cases (23)
- `run_m8_tests.py` — M8 test runner
- `m8_realworld_test_cases.json` — M8 real-world test cases (37)
- `run_m8_realworld_tests.py` — M8 real-world test runner
- `m8_realworld_test_report_final.md` — M8 real-world reliability assessment
