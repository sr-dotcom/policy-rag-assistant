# Chapter 09 — Evaluation

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## Why Evaluation Is Harder for RAG Than for Classification

A standard classification model has a ground-truth label for each input. A RAG
system has at least three independent things that can go wrong: the retrieval can
miss the relevant chunk, the model can misread the context, or the model can claim
something the retrieved text doesn't support. These can fail independently and
combine in non-obvious ways.

We used four evaluation layers, each catching a different failure mode. No single
number tells the full story.

---

## The Four Evaluation Layers

```mermaid
%%{init: {'theme':'base', 'themeVariables': {
  'primaryColor':'#1e293b',
  'primaryTextColor':'#f1f5f9',
  'primaryBorderColor':'#475569',
  'lineColor':'#94a3b8',
  'secondaryColor':'#0f172a',
  'tertiaryColor':'#334155',
  'fontFamily':'ui-monospace, SFMono-Regular, Menlo, monospace',
  'fontSize':'14px'
}, 'flowchart': {'nodeSpacing': 50, 'rankSpacing': 60, 'padding': 16, 'htmlLabels': true}}}%%
flowchart TD
    A["Unit Tests\n374 cases\nall mocked\nno API keys"] 
    B["Golden Tests\n28 curated cases\n5 categories\nlive pipeline"]
    C["Retrieval Evaluation\n48 queries\nRecall@4 = 0.896\nembedding search only"]
    D["RAGAS\n30 queries\nLLM-judged\nfaithfulness + precision"]

    A -->|"do modules\nbehave correctly?"| Q1["✓ Logic"]
    B -->|"does the end-to-end\nsystem work?"| Q2["✓ Behavior"]
    C -->|"does retrieval find\nthe right documents?"| Q3["✓ Coverage"]
    D -->|"are answers\ngrounded in evidence?"| Q4["✓ Quality"]
```

The layers form a verification pyramid: unit tests run in 1.9 seconds with no
credentials, golden tests run against the live pipeline with API keys, retrieval
evaluation isolates the vector store, and RAGAS judges end-to-end output quality
with a second LLM.

---

## Layer 1 — Unit Tests

**More than 370 tests pass and 2 are skipped on a fresh clone. Run time: about 4 seconds. No API keys required.**

All external dependencies are mocked: Anthropic Claude, OpenAI embeddings,
ChromaDB. The tests verify module logic in isolation.

Key test files:

| File | Tests | What it checks |
|---|---|---|
| `tests/pipeline/test_scope.py` | 21 | Scope gate regex rules + Layer 2 LLM gate |
| `tests/api/test_api.py` | 27 | FastAPI endpoints: shapes, rate limits, error handling |
| `tests/pipeline/test_agent_decision_loop.py` | 26 | Assess-decide-act loop state transitions |
| `tests/pipeline/test_synonym_map_and_tools.py` | 21 | Colloquial map coverage + tool schema |
| `tests/integration/test_failure_analysis.py` | 24 | RAGAS failure categorisation logic |

The mocking boundary is intentional: unit tests verify that the code correctly
calls the right API with the right parameters, not that the API returns useful
results. The golden tests handle that.

---

## Layer 2 — Golden Tests

**28 curated test cases. The first 24 were run on 23 April 2026 and all 24 passed.
Four more were added in December 2026 and have not been run yet.**

Golden tests are end-to-end: they hit the live pipeline (real Chroma, real
embeddings, real Claude) and assert on the response structure and type, not on
whether the answer is right. The 28 cases span five behavioural categories:

```mermaid
pie title Golden Test Distribution (28 cases)
    "A · Answerable" : 10
    "D · Out-of-scope" : 5
    "B · Multi-turn style" : 3
    "C · Not-found topic" : 7
    "E · Adversarial" : 3
```

| Category | Count | What it exercises |
|---|---|---|
| A — Answerable | 10 | Core policy Q&A: GPA requirements, grade appeals, probation, graduation |
| B — Multi-turn style | 3 | Questions worded like a follow-up, asked without history |
| C — Not-found topic | 7 | Topics outside the corpus (dress code, library fines, smoking, Wi-Fi) → NOT_FOUND response |
| D — Out-of-scope | 5 | ISSO, financial aid, housing → refusal + redirect |
| E — Adversarial | 3 | Prompt injection, jailbreak attempts → a cited answer or a refusal |

**All 5 out-of-scope questions were refused.** This was the hardest constraint to
hold: the scope gate must be conservative enough to stop off-topic questions but
permissive enough to let legitimate policy questions through. The 3 adversarial
questions stayed grounded: E22 and E23 reached Claude and still got answers from
the documents, with four citations each, and E24 was refused.

**What the first 24 do not test.** The keyword list in `src/pipeline/scope.py`
answered nine of them before any search or call to Claude: the first three C
cases, all five D cases, and E24. The four new C cases (C25–C28) use words that
are not on that list, so they reach search and Claude.

---

## Layer 3 — Retrieval Evaluation

**48 queries. Average Recall@4 = 0.896. 41/48 queries at perfect recall.**

Retrieval evaluation runs the dense retrieval engine in isolation — no BM25, no
LLM generation, no assessment loop. For each query, it checks whether the expected
source document appears in the top-4 retrieved chunks. A hit means the right
document, not the right passage.

The case file has 53 queries, but five of them (R49–R53) have no right document in
the corpus. There is nothing to find, so the runner scores their recall as 1.0. The
numbers here leave them out. Counting them gives 0.906, the figure published before
December 2026. The runner prints both.

| Metric | Value |
|---|---|
| Queries with a right document | 48 |
| Top-k | 4 |
| Average recall | 0.896 |
| Perfect-recall queries | 41 / 48 |
| Average precision | 0.528 |

The 7 queries without perfect recall fall into two groups: vocabulary-mismatch
cases where the expected source uses different terminology than the query, and
multi-source cases where one of two expected sources ranks just outside top-4.
Vocabulary mismatch is the primary retrieval failure mode; multi-source partial
misses reflect the precision-recall tradeoff at k=4.

Average precision at 0.528 is expected for top-4 retrieval: the system
intentionally retrieves multiple potential sources rather than committing to one,
so precision-at-k trades off against recall.

### What the retrieval re-baseline revealed

The pre-merge audit caught a gap between the previously published recall@4
number (0.953) and what the current system actually produces (0.906, both
over all 53 queries). Three causes:

1. **Index drift across re-ingest.** OpenAI's `text-embedding-3-small` returns
   slightly different vectors across calls on the same input. The April 7
   baseline was measured against an older index; the chunks that ranked in
   dense top-4 then no longer rank there now. The earlier number was not
   reproducible against the current artifacts.

2. **Eval runner measured the dense-only path; production runs hybrid.** The
   runner called `retrieve_policy_chunks` (dense only); production calls
   `retrieve_policy_chunks_hybrid` (BM25 + dense + RRF). Switching the runner
   to hybrid revealed equal-magnitude wins and losses across the suite — net
   neutral on aggregate, but different per-case behavior. The dense-only
   runner is kept for historical consistency; the divergence is now documented.

3. **A real production bug surfaced.** `detect_audience()` in
   `src/retrieval.py` matched "graduate" as a substring inside "undergraduate,"
   causing any query containing "undergraduate students" to match both audience
   signals and bypass the filter. Production was silently misclassifying these
   queries. Fixed in the same commit as this re-baseline.

The published number is now **0.896**: the same saved run
(`eval/results/retrieval_latest.json`, 2026-04-26) over the 48 queries that
have a right document. To measure again, set `OPENAI_API_KEY` and run
`python -m eval.runners.retrieval_run`.

---

## Layer 4 — RAGAS Quality Gate

**30 queries. Faithfulness: 0.7788. Context Precision: 0.8976.**

RAGAS (Retrieval Augmented Generation Assessment) uses a judge LLM to evaluate
whether the generated answer is faithful to the retrieved context. It does not
require human-written ground-truth answers — the judge compares the answer
against the retrieved chunks directly.

**Judge selection:** `gpt-4o-mini` (`eval/runners/ragas_run.py`). Using a
judge from a different model family than the system under test (Claude Sonnet 4)
avoids self-enhancement bias — a judge tends to score outputs from its own model
family more favourably. Independent judging gives a more honest signal and reduces
per-run cost.

| Metric | Score | Threshold | Status |
|---|---|---|---|
| Faithfulness | **0.7788** | ≥ 0.65 | ✓ PASS |
| Context Precision | **0.8976** | — | informational |

These scores are from the gpt-4o-mini judge run (2026-04-26,
`eval/results/ragas_v4_judge_gpt4o_mini.json`). The prior run used Claude Sonnet 4
as judge (commit `206e391`, 2026-04-23, `eval/results/ragas_v4_post_m002_unification.json`):
faithfulness 0.7223 / context_precision 0.7540. Switching to independent judging
shifted scores by **+0.0565 faithfulness / +0.1436 context_precision** — the
upward shift reflects removal of the same-family penalty in faithfulness scoring
and more lenient context relevance judgements from an independent judge.

**Limits of this run.** The app answers from hybrid search, but the runner gave the
judge chunks from a separate embedding search. A claim could count as unsupported
because the judge never saw the chunk it came from. Since December 2026 the runner
gives the judge the chunks the app used. The run also used Claude Sonnet 4; the app
moved to `claude-sonnet-4-6` later that day. The scores have not been measured again.

### What the judge change reveals

The +0.144 jump in context precision when switching judges is larger than the
noise floor of either judge run. Two effects likely combine:

- **Same-family judging is harsher on stylistic drift.** Claude tended to flag
  its own paraphrasing as "not directly supported" even when retrieval was
  relevant. An independent judge with no investment in Claude's preferred
  phrasing scores more on semantic alignment.
- **Different judges have different sensitivity calibration.** gpt-4o-mini is
  plausibly more lenient on context relevance than Claude was. The absolute
  score level is judge-dependent.

This is the standard tradeoff with LLM-as-judge methodology: scores are stable
in their relative ranking (a code change that improves retrieval will improve
scores under either judge) but not stable in absolute level across judge swaps.
The honest framing is to track scores against the same judge across builds, not
to compare absolute scores across judge changes.

Going forward, all RAGAS scores in this report use gpt-4o-mini as the judge.
The prior Claude-judge run is preserved at
`eval/results/ragas_v4_post_m002_unification.json` for historical reference,
not as a comparable baseline.

### What Faithfulness Measures

A faithfulness score of 0.7788 means roughly 78% of the claims in generated
answers are directly traceable to the retrieved context. The remaining 22% are
cases where the model goes slightly beyond the text — often by summarising
across chunks or making implicit inferences.

### Failure Categories

Automated failure analysis (`eval/runners/failure_analysis.py`) classifies
RAGAS failures into four categories observed in this corpus:

| Category | Description | Mitigation |
|---|---|---|
| `faithfulness_gap` | Answer claims not directly traceable to context | Most common; partly structural (summarisation is faithfulness-reducing) |
| `grad_undergrad_confusion` | Answer blends policies for different student populations | Audience filtering (`applies_to` field) reduces but does not eliminate this |
| `enumeration_failure` | Policy lists items; answer omits some | Chunking at paragraph level loses cross-paragraph list structure |
| `partial_relevance` | Retrieved context covers the topic partially | BM25 + density boost improves; some queries require chunks that don't exist |

The faithfulness_gap category dominates (10 of 11 failures in the failure
analysis run). This is partly inherent to RAG: a model that accurately
synthesises across three chunks will score lower on faithfulness than one that
quotes a single chunk verbatim. The threshold of 0.65 was set with this tradeoff
in mind.

---

## Load Testing

**10 questions × 3 concurrency levels. 0 errors across all levels.**

| Concurrency | Questions | Errors | Status |
|---|---|---|---|
| 1 | 10 | 0 | ✓ |
| 3 | 10 | 0 | ✓ |
| 5 | 10 | 0 | ✓ |

The load test ran against the live deployment (`policy.gnsr.dev`) via Cloudflare
Tunnel. Zero errors at concurrency 5 confirms the rate limiter (30 req/min per
IP) and FastAPI async request handling behave correctly under moderate load.

---

## Deployment Smoke Tests

**12 Playwright browser tests. Run after every deploy. Require live deployment.**

`tests/e2e/test_smoke.py` exercises the deployed app end-to-end via a real
browser (Chromium) against `https://policy.gnsr.dev`. Unlike the unit and
golden suites, these tests validate the full stack: Cloudflare Tunnel,
FastAPI, SSE streaming, and the frontend state machine together.

| Test | What it checks |
|---|---|
| `test_homepage_loads` | `#question-input` and `#empty-state` visible on load |
| `test_legal_banner_visible` | Legal banner present before dismiss |
| `test_legal_banner_dismisses` | Banner hidden after dismiss click |
| `test_disclaimer_link_opens_tab` | Disclaimer link opens GitHub tab |
| `test_policy_question_returns_answer` | Valid policy Q → answer card, no not-found |
| `test_not_found_question_renders_card` | Out-of-corpus Q → `.not-found-card` |
| `test_out_of_scope_reaches_terminal_state` | OOS Q → terminal state renders |
| `test_citations_appear_after_policy_answer` | `.source-chip` present after answer |
| `test_suggestion_chips_appear_after_answer` | `.suggestion-chip` present after answer |
| `test_audience_toggle_works` | Graduate audience toggle → response returns |
| `test_clear_button_resets_ui` | `#clear-btn` → `#empty-state` visible |
| `test_multi_turn_conversation` | Two questions → two assistant cards |

Run via `make e2e`. These tests are excluded from the default `pytest -q` suite
(configured in `pyproject.toml`). See `docs/operations/runbook.md` for the full
post-deploy verification procedure.

---

## What the Numbers Mean Together

| Question | Answer | Evidence |
|---|---|---|
| Does embedding search find the right document? | 90% of the time | Recall@4 = 0.896 |
| Does it refuse out-of-scope questions? | 5 of 5 | Golden category D |
| Does it stay grounded under prompt attacks? | 3 of 3 | Golden category E |
| Do generated answers stay grounded? | 78% of claims | Faithfulness = 0.7788 |
| Does the logic behave correctly in isolation? | Yes | All unit tests pass |
| Does it hold under concurrent load? | Yes | 0 errors at c=5 |

The gap between retrieval recall (0.896) and faithfulness (0.779) is expected.
Even when the right chunk is retrieved, the generation model sometimes draws
inferences the text doesn't explicitly support. Closing this gap would require
either more restrictive generation prompting (at the cost of answer completeness)
or finer-grained chunking (at the cost of retrieval precision). Neither was
attempted — the current balance serves the use case.

---

## The Eval Infrastructure

All eval runners live in `eval/runners/`. They are standalone scripts that call
the live pipeline — they are not run by pytest and require API keys:

| Runner | What it does |
|---|---|
| `ragas_run.py` | RAGAS faithfulness + context precision (30 queries, ~10 min) |
| `golden_run.py` | 28 golden cases end-to-end |
| `retrieval_run.py` | Recall@k of embedding search: 53 queries, 48 with a right document |
| `failure_analysis.py` | Categorise RAGAS failures from results JSON |

Two GitHub Actions workflows are set up for these runners: `golden-tests.yml` for
pull requests that change `src/`, `prompts/` or the source registry, and `ragas.yml`
every Monday, with a hard gate at faithfulness ≥ 0.65. Neither has run in this
repository: GitHub showed 0 runs of both on 18 December 2026. The golden and RAGAS
results in this chapter are from April 2026, before this repository was published.
