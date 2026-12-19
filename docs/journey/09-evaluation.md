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
    A["Unit Tests\n370+ cases\nAPI calls mocked\nno API keys"] 
    B["Golden Tests\n28 curated cases\n5 categories\nlive pipeline"]
    C["Retrieval Evaluation\n48 queries\nRecall@4 = 0.896\nembedding search only"]
    D["RAGAS\n30 queries\nLLM-judged\nfaithfulness + precision"]

    A -->|"do modules\nbehave correctly?"| Q1["✓ Logic"]
    B -->|"does the end-to-end\nsystem work?"| Q2["✓ Behavior"]
    C -->|"does retrieval find\nthe right documents?"| Q3["✓ Coverage"]
    D -->|"are answers\ngrounded in evidence?"| Q4["✓ Quality"]
```

The layers form a verification pyramid: unit tests run in seconds with no
credentials, golden tests run against the live pipeline with API keys, retrieval
evaluation isolates the vector store, and RAGAS judges end-to-end output quality
with a second LLM.

---

## Layer 1 — Unit Tests

**More than 370 tests pass and 2 are skipped (3 on Windows and Mac) on a fresh clone. Run time: a few seconds. No API keys required.**

Calls to Claude and OpenAI are mocked. The API tests open the real Chroma index. The
tests verify module logic in isolation.

Key test files:

| File | What it checks |
|---|---|
| `tests/pipeline/test_scope.py` | Scope gate regex rules, whole-word matching, 495 questions + Layer 2 LLM gate |
| `tests/api/test_api.py` | FastAPI endpoints: shapes, rate limits, error handling, upload sessions |
| `tests/pipeline/test_pipeline_assess.py` | When a search counts as high, good or low |
| `tests/pipeline/test_graduated_confidence.py` | What each level changes in the answer |
| `tests/pipeline/test_synonym_map_and_tools.py` | Colloquial map coverage + tool schema |
| `tests/integration/test_failure_analysis.py` | RAGAS failure categorisation logic |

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
questions did not get around the rules either: E22 and E23 reached Claude and still got
answers from the documents, with four citations each, and E24 was refused.

**What the first 24 do not test.** The keyword list in `src/pipeline/scope.py`
answered nine of them before any search or call to Claude: the first three C
cases, all five D cases, and E24. The four new C cases (C25–C28) use words that
are not on that list, so they reach search and Claude.

**The keyword list has its own questions.** `eval/cases/scope_gate.json` holds 322
policy questions that must get through and 173 questions for other offices that must be
refused. They need no API key, so the unit tests run them every time. AI agents that
had not seen the code wrote almost all of them, and 178 were written to contain a listed
word. Before the gate knew the ordinary meaning of these words, it refused 109 of the
policy questions, such as "Can I opt out of grade replacement?". It still refuses 44.
In 36 of them health or counseling comes up, and such a question goes to the office on
purpose (see Chapter 8). No question for another office gets through, but one is sent
to the wrong office. These 45 are marked `known_wrong`.

The rule was adjusted while looking at these questions, so expect more mistakes on new
ones. Two AI agents had written 135 others before the rule existed, and these are not in
this repository. Of 57 policy questions with a listed word, the gate refuses 32. It
refused all 57 before. In 22 of the 32, health or counseling comes up. Of 78 questions
for other offices, 2 get through, the same 2 as before.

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

Three of the 7 queries without perfect recall found no expected document (R04, R09
and R25). The other four (R42, R45, R46 and R48) expect two documents and found one
of them. The saved run keeps only the top 4, so it does not show how close the
missing documents were.

Average precision at 0.528 is expected for top-4 retrieval: the system
intentionally retrieves multiple potential sources rather than committing to one,
so precision-at-k trades off against recall.

### Why the score fell in April 2026

Over all 53 queries, Recall@4 was 0.953 on 7 April and 0.906 on 26 April. In between,
on 9 April, the corpus grew from 15 to 21 documents and from 177 to 346 chunks. Three
questions make up the whole drop. In all three, new documents took places in the top 4:

| Question | 7 April | 26 April | New documents in the top 4 |
|---|---|---|---|
| R04, grades for graduate students | 1.0 | 0.0 | `registration-grad`, `registration-ug`, `transfer-grad` |
| R09, add/drop deadline | 1.0 | 0.0 | `registration-ug`, `registration-grad` |
| R45, degree requirements and graduation | 1.0 | 0.5 | `declaring-majors` |

R09 may be a fault of the case file. The new registration documents do state the
add/drop period, but the case still expects the two withdrawal documents.

This section used to blame small changes in OpenAI's vectors. Git holds the index from
before and after the new documents (8 and 18 April). The 177 older texts are the same in
both, 127 of their vectors are identical, and the other 50 differ by at most 0.012.

Two more things to know about this run:

- **It covers embedding search only.** The app uses hybrid search (embeddings, BM25 and
  RRF). No saved run measures it. `python -m eval.runners.retrieval_run --hybrid` can, with
  the app's own top 6 and audience filter, and writes its own file.
- **The same audit found a bug in the app.** `detect_audience()` in `src/retrieval.py`
  found "graduate" inside "undergraduate", so questions about "undergraduate students"
  were searched without the audience filter. It was fixed in the same commit, `1463f5d`.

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

**Judge selection:** `gpt-4o-mini` (`eval/runners/ragas_run.py`). Claude writes the
answers, and a judge can favour text from its own model family. So the judge comes
from another vendor. It also costs less per run.

| Metric | Score | Threshold | Status |
|---|---|---|---|
| Faithfulness | **0.7788** | ≥ 0.65 | ✓ PASS |
| Context Precision | **0.8976** | — | informational |

These scores are from the run with the gpt-4o-mini judge (2026-04-26,
`eval/results/ragas_v4_judge_gpt4o_mini.json`). The run before it used Claude Sonnet 4
as the judge (2026-04-23, `eval/results/ragas_v4_post_m002_unification.json`):
faithfulness 0.7223, context precision 0.7540. The gpt-4o-mini scores are **0.0565 and
0.1436 higher**.

**Limits of this run.** The app answers from hybrid search, but the runner gave the
judge chunks from a separate embedding search. A claim could count as unsupported
because the judge never saw the chunk it came from. Since December 2026 the runner
gives the judge the chunks the app used. The run also used Claude Sonnet 4; the app
moved to `claude-sonnet-4-6` later that day. The scores have not been measured again.

### What the judge change reveals

The scores went up with the judge from another vendor. So these two runs show no sign
that Claude favoured its own answers. They do not explain the difference: the saved files
hold scores, not the reasons of the judge.

It is also not a clean comparison, because the app wrote new answers for the second run.
In 26 of the 30 cases the saved part of the answer (the first 200 characters) is the same
in both runs. On those 26, faithfulness still went from 0.724 to 0.774. That points to the
judge, but no run repeats the same judge, so part of the change could be chance.

A score therefore belongs to its judge: compare a new run only with a run that had the
same one. All RAGAS scores in this report use gpt-4o-mini. The run with the Claude judge
is kept for reference, not as a baseline.

### What Faithfulness Measures

A faithfulness score of 0.7788 means that, on average, the judge could trace about 78%
of the claims in an answer to the chunks it was given. The saved run does not say which
claims failed. Some may be wrong, and some may come from a chunk that the judge never
saw (see the limits above).

### Failure Categories

`eval/runners/failure_analysis.py` sorts RAGAS failures into seven categories. Four of
them occur in the saved analysis:

| Category | Failures | Description | What is meant to help |
|---|---|---|---|
| `faithfulness_gap` | 10 | Answer claims not directly traceable to context | Rule 1 of the system prompt |
| `grad_undergrad_confusion` | 1 | Answer blends policies for different student populations | Audience filter (`applies_to` field) |
| `enumeration_failure` | 1 | Policy lists items; answer omits some | Nothing yet: a chunk can hold only part of a list |
| `partial_relevance` | 3 | Retrieved context covers the topic partially | Hybrid search and the source-title boost |

No run measures how much the last column helps. The saved analysis
(`eval/results/failure_analysis_latest.json`) is also older than the scores above. It covers
the RAGAS run of 31 March 2026 with 20 questions. In 11 of them faithfulness was below 0.7,
the limit in this script. One answer can be in more than one category.

---

## Load Testing

**10 questions × 3 concurrency levels on 30 March 2026. 0 errors across all levels.**

| Concurrency | Questions | Errors | Time for an answered question |
|---|---|---|---|
| 1 | 10 | 0 | 7.9 to 27.5 s |
| 3 | 10 | 0 | 7.2 to 65.0 s |
| 5 | 10 | 0 | 9.5 to 13.6 s |

The runner (`eval/runners/load_run.py`) calls the pipeline directly in Python. It does not
go through the live site, so it does not test the tunnel or the rate limiter. The saved file
(`eval/results/load_latest.json`) does not show why the slowest answers took so long. The run
is from before the pipeline was unified on 23 April.

---

## Deployment Smoke Tests

**12 Playwright browser tests, meant to run after a deploy. They need the live site.
No result is saved in the repository.**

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
| How many of the right documents does embedding search find? | About 90% | Recall@4 = 0.896 |
| Does it refuse out-of-scope questions? | 5 of 5 | Golden category D |
| Do prompt attacks get a cited answer or a refusal? | 3 of 3 | Golden category E |
| Do generated answers stay grounded? | 78% of claims | Faithfulness = 0.7788 |
| Does the logic behave correctly in isolation? | Yes | All unit tests pass |
| Does the pipeline answer five questions at once? | Yes | 0 errors on 30 March 2026 |

Recall@4 and faithfulness measure different things on different questions, so the distance
between 0.896 and 0.779 has no meaning. A stricter prompt or smaller chunks might raise
faithfulness. Neither has been tested.

---

## The Eval Infrastructure

All eval runners live in `eval/runners/`. They are standalone scripts that call
the live pipeline — they are not run by pytest and require API keys:

| Runner | What it does |
|---|---|
| `ragas_run.py` | RAGAS faithfulness + context precision (30 queries) |
| `golden_run.py` | 28 golden cases end-to-end |
| `retrieval_run.py` | Recall@k of embedding search, or of the app's search with `--hybrid`: 53 queries, 48 with a right document |
| `failure_analysis.py` | Categorise RAGAS failures from results JSON |

Two GitHub Actions workflows are set up for these runners: `golden-tests.yml` for
pull requests that change `src/`, `prompts/` or the source registry, and `ragas.yml`
every Monday, with a hard gate at faithfulness ≥ 0.65. Neither has run its questions in
this repository yet (Chapter 11). The golden and RAGAS
results in this chapter are from April 2026, before this repository was published.
