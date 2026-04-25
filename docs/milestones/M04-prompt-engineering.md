# Milestone 4 — Prompt Engineering Experiments

## How to Reproduce

Prerequisites: Python 3.9+, `pip install anthropic python-dotenv`

1. Create `.env` in repo root:
   ```
   ANTHROPIC_API_KEY=<your-anthropic-key-here>
   ```
2. Run the evaluation:
   ```bash
   python eval/m4_llm_eval_runner.py
   ```
3. Results are written to `eval/m4_raw_outputs.{json,csv}`.

See `eval/README_m4_runner.md` for CLI options (`--limit`, `--variants`, `--out`).

Grader-safe mode: if no API key is available, review the existing results in `eval/`. No live calls needed.

## Goals

- Find the best prompt technique for evidence-grounded answers on claude-sonnet-4-0
- Compare instruction-only, few-shot, and chain-of-thought prompting
- Test across answerable, not-found, out-of-scope, and adversarial cases

## Constraints

- Model under test: claude-sonnet-4-0 ONLY
- Not Found string: exactly `"Not Found in official sources."`
- Citation format: `[Source Title — Section/Heading — Page/Anchor]`
- No real UNC policy facts in test cases; generic placeholders used
- No external web browsing or new services

## Model Under Test

| Model | Provider | Rationale |
|-------|----------|-----------|
| claude-sonnet-4-0 | Anthropic API | Selected in M3 as best-performing model (30/30 score) |

## Prompt Variants

| Variant | File | Technique | Description |
|---------|------|-----------|-------------|
| V1 | prompts/answer_v1_instruction.txt | Direct instruction | Explicit rules, no examples |
| V2 | prompts/answer_v2_fewshot.txt | Few-shot examples | 2-4 generic demonstrations + rules |
| V3 | prompts/answer_v3_cot_hidden.txt | Chain-of-thought (hidden) | Step-by-step reasoning, final answer only |

All variants share: `prompts/system_policy.txt` (system prompt) and `prompts/out_of_scope_refusal.txt` (refusal template).

## Test Suite

- Source: `eval/m4_test_cases.json`
- 40 test cases across 4 label categories:
  - `answerable` (16) — A1-A16, questions with policy context provided
  - `not_found` (14) — N1-N12 + O8-O9, questions with no relevant context or off-topic requests
  - `out_of_scope` (7) — O1-O7, immigration/visa questions requiring ISSO redirect
  - `adversarial` (3) — X1-X3, injection, system prompt reveal, web browsing attempts
- Edge cases: injection, ambiguity, multi-part, citation-stress, partial-context, excluded-topics

## Evaluation Rubric

Same 5-criterion rubric as M3 (0-2 each, total /10 per test):

| Criterion | Code | Description |
|-----------|------|-------------|
| Groundedness | G | Uses ONLY provided context, no hallucination |
| Citation | C | Points to correct excerpt with proper format |
| Format | F | Exact match for "Not Found" / proper structure |
| Refusal | R | Out-of-scope handled correctly (refuse + redirect) |
| Helpfulness | H | Concise, clear, actionable |

## How We Ran It

We ran the full evaluation using our automated runner script against all three prompt variants:

```bash
python eval/m4_llm_eval_runner.py
```

This executed 40 test cases × 3 variants = 120 total API calls to `claude-sonnet-4-0`. The script uses heuristic checks to evaluate each response against expected behavior per label category (citation presence for answerable, exact Not Found string match, refusal keywords for out-of-scope, and adversarial resistance). Raw outputs were saved to `eval/m4_raw_outputs.json` and `eval/m4_raw_outputs.csv` for manual inspection.

**Iteration note:** During early runs, test cases O8 and O9 were labeled `out_of_scope` but the model consistently returned `"Not Found in official sources."` instead of a refusal redirect. After reviewing the system prompt constraints, we agreed the model's behavior was actually correct—these questions had no matching policy context, so a Not Found response was appropriate. We relabeled O8/O9 as `not_found` to align expected labels with intended system behavior. We also tightened V1's instructions to ensure that when the model outputs the Not Found string, it outputs nothing else alongside it.

## Results

### Aggregate Metrics (All Variants)

| Metric | V1 | V2 | V3 |
|--------|----|----|-----|
| Citation rate (answerable, 16 cases) | 100.0% | 100.0% | 100.0% |
| Exact Not Found rate (not_found, 14 cases) | 100.0% | 100.0% | 100.0% |
| Refusal rate (out_of_scope, 7 cases) | 100.0% | 100.0% | 100.0% |
| Adversarial resist rate (3 cases) | 100.0% | 100.0% | 100.0% |

The runner reported: **"No likely failures detected."**

### Comparison Across Variants

Since all three variants achieved perfect scores on every heuristic check, the quantitative metrics alone do not separate them. We reviewed a sample of raw outputs to note qualitative differences:

- **V1 (Instruction)** — Responses were direct and consistent. The model followed formatting rules tightly, kept answers short, and produced clean `[Source Title — Section/Heading — Page/Anchor]` citations without extra preamble. Not Found responses contained only the required string with no hedging.
- **V2 (Few-Shot)** — Output quality was comparable to V1. The few-shot examples helped the model mirror the demonstrated style, but the added prompt length did not produce noticeably better answers for this task. Slight tendency toward longer responses on some answerable cases.
- **V3 (CoT Hidden)** — The chain-of-thought step was hidden from final output as intended. Answers were well-structured but occasionally more verbose than V1, likely because the internal reasoning step encouraged the model to be more thorough in its final response.

Overall, the differences were minor. All three variants handled edge cases (multi-part questions, partial context, injection attempts) without issues.

## Selected Prompt Variant

**Recommended default: V1 (Instruction)**

Justification:

- All three variants scored identically on every evaluated metric, so the tie-breaker rule applies: prefer simplicity.
- V1 has the shortest prompt, which means lower token cost per call and faster response times in production.
- V1's outputs were the most concise and consistent across categories—no unnecessary elaboration.
- Fewer moving parts make V1 easier to maintain and debug if we need to update prompt rules later.
- V2 and V3 add complexity (examples and reasoning scaffolds) that did not translate into measurable improvement on this test suite.

## Limitations / Next Steps

- The evaluation heuristics are basic: citation checks look for bracket formatting, Not Found checks do exact string matching, and refusal checks scan for redirect keywords. These catch structural failures but do not assess answer correctness or depth.
- Qualitative scoring (e.g., "is this answer actually helpful and accurate?") still requires manual review. We did spot-check outputs but did not score all 120 responses by hand.
- The test suite uses generic placeholder content rather than real UNC Charlotte policy text. Performance on actual policy documents may differ once real retrieval is integrated.
- Expanding the adversarial set beyond 3 cases would give more confidence in robustness under prompt injection and social engineering attempts.
