# Chapter 12 — Cost Analysis

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## Why cost matters here

A stateless web service pays for compute once regardless of traffic.
An LLM-backed system pays an API toll on every request — and the toll
scales with token count, not with wall-clock time. A weak scope gate
means every greeting and every dining-hall question burns Anthropic
credits.

This chapter estimates the cost of one request, names the file or the
price behind each number, and presents three usage-volume projections.
No saved run has measured the real cost. Prices are as of April 2026; each
section notes the provider pricing page to consult when rates change.

---

## Cost components per request

An answered question takes four API calls: three to Claude and one to
OpenAI. A weak first search adds one of each. Greetings and questions on
the off-topic word lists take none.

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
}}}%%
flowchart TD
    Q([User query]) --> SC{Scope gate\nsrc/pipeline/scope.py}
    SC -->|OOS / greeting\n0 API calls| R0["$0.000\nReturn canned response"]
    SC -->|Allowed| TS["Tool selection\nAnthropic — ~900 in, ~80 out\n~$0.004"]
    TS --> EMB["Embedding\nOpenAI — ~20 tokens\n~$0.000"]
    EMB --> WR{Weak\nretrieval?}
    WR -->|No — L2 distance OK| AG["Answer generation\nAnthropic — ~1,700 in, ~500 out\n~$0.013"]
    WR -->|Yes — refine cycle| RF["Refinement\nAnthropic — ~100 in, ~30 out\n~$0.001"]
    RF --> EMB2["Second embedding\nOpenAI — ~20 tokens\n~$0.000"]
    EMB2 --> AG
    AG --> SG["Suggestions\nAnthropic — ~700 in, ~30 out\n~$0.003"]
    SG --> DONE([Return answer])
```

Retrieval counts as weak when the best chunk has an L2 distance of 1.05 or
more (`CONFIDENCE_GOOD_THRESHOLD`, `src/constants.py`).

---

## Token economics

All token counts below are estimated at 4 chars per token, derived from
file sizes measured in the repository. Prices are as of April 2026; see
`anthropic.com/pricing` and `openai.com/pricing` for current rates.

**Measured inputs:**

| Component | Chars | Tokens (est.) | Source |
|-----------|------:|:-------------:|--------|
| System prompt | 2,980 | ~745 | `prompts/system_policy.txt` (`wc -c`) |
| Prompt of the suggestions call | 729 | ~182 | `src/pipeline/generate.py` |
| Tool schema (`TOOLS` JSON) | 532 | ~133 | `src/tool_schema.py` TOOLS list |
| Average chunk | 538 | ~134 | `data/chunks_text_cache.json` (346 chunks) |
| 6-chunk context | — | ~854 | 6 × 134 + ~50 formatting |
| Typical user question | ~60 | ~20 | heuristic |

**Per-call token budgets** (from `src/constants.py`):

| Call | `max_tokens` constant | Typical output |
|------|----------------------:|:--------------:|
| Tool selection | `TOOL_SELECTION_MAX_TOKENS = 256` | ~80 |
| Refinement | `REFINEMENT_MAX_TOKENS = 60` | ~30 |
| Answer generation | `ANSWER_GENERATION_MAX_TOKENS = 2048` | ~500 |
| Suggestions | `SUGGESTION_MAX_TOKENS = 120` | ~30 |
| Scope check (Layer 2) | `SCOPE_CHECK_MAX_TOKENS = 10` | ~1 |

**Path A — OOS / greeting (scope gate exits):**

Zero API calls. The scope gate (`src/pipeline/scope.py`) uses regex and
keyword matching — no token spend. Cost: **$0.000**. One exception: a word
such as "visa" or "loan" in a follow-up question leads to one yes/no call.  
Verified: load test queries "hello" and "What dining plans are available?"
completed in 0.000 s at all concurrency levels.

**Path B — Typical answerable query (no refinement):**

| API Call | Input tokens | Output tokens | Cost (Apr 2026) |
|----------|:-----------:|:-------------:|----------------:|
| Tool selection | 745 + 133 + 20 = 898 | ~80 | $0.00269 + $0.00120 = **$0.00389** |
| Embedding | ~20 | — | **~$0.000** |
| Answer generation | 745 + 854 + 80 + 20 = 1,699 | ~500 | $0.00510 + $0.00750 = **$0.01260** |
| Suggestions | 182 + 20 + 500 = 702 | ~30 | $0.00211 + $0.00045 = **$0.00256** |
| **Total Path B** | **~3,299** | **~610** | **~$0.0190** |

This is a first question in a chat. In a longer chat, earlier messages are sent
along and add input tokens.

Pricing basis: Anthropic Claude Sonnet 4.6 (`claude-sonnet-4-6`)
at $3.00/1M input, $15.00/1M output (as of April 2026;
see `anthropic.com/pricing`). OpenAI `text-embedding-3-small` at
$0.020/1M tokens (see `openai.com/pricing`).

**Path C — Weak retrieval with refinement:**

Adds one refinement call and one second embedding on top of Path B:

| Extra Call | Input tokens | Output tokens | Additional cost |
|------------|:-----------:|:-------------:|----------------:|
| Refinement | ~100 | ~30 | $0.00030 + $0.00045 = **$0.00075** |
| Second embedding | ~20 | — | **~$0.000** |
| **Total Path C** | | | **~$0.0198** |

---

## One-time costs

**Corpus ingest:** 346 chunks × ~134 avg tokens = ~46,364 tokens.  
Cost: 46,364 × $0.020/1M = **$0.00093 — under one cent per ingest run.**  
Chunk count verified from `data/chunks_metadata_build.json` (346 entries).
The corpus was ingested once to build the committed Chroma index; every
container rebuild reuses the baked-in index — no re-ingest at deploy time.

**RAGAS evaluation:** 30 cases (`eval/results/ragas_v4_judge_gpt4o_mini.json`).
The RAGAS runner uses `gpt-4o-mini` as the independent judge
(`eval/runners/ragas_run.py`):

```python
evaluator_llm = LangchainLLMWrapper(
    ChatOpenAI(model="gpt-4o-mini", max_tokens=8192)
)
```

`gpt-4o-mini` is used so that the judge does not come from the same model family
as the answers. Each evaluation case invokes multiple judge calls (faithfulness statement
generation and verification; context precision per-chunk). Estimated:
~4,000 input tokens × 30 cases = ~120,000 tokens input; ~150 output
tokens × 30 cases = ~4,500 tokens output.  
Estimated RAGAS run cost: 120,000 × $0.15/1M + 4,500 × $0.60/1M
≈ **$0.018 + $0.003 ≈ ~$0.02 per full eval run** (as of April 2026;
see `openai.com/pricing` for current gpt-4o-mini rates).

This would be a recurring cost: the weekly `ragas.yml` CI workflow is set up for
every Monday at 06:00 UTC, at ~$0.02/week ≈ **~$0.08/month** in OpenAI
evaluation spend — roughly 20× cheaper than the prior Claude-judge approach. That is
the judge alone. Each run also has the app answer the 30 questions with Claude, at the
per-query cost above. The workflow has not run in this repository yet (Chapter 11).

---

## Recurring infrastructure cost

This table is for the first deployment, on the home server. The live app has since moved
to an Oracle server (Chapter 11). The cost of that server is not recorded here.

| Resource | Monthly cost | Notes |
|----------|:------------:|-------|
| Homelab server | $0 | Already owned; electricity is not counted |
| Cloudflare Tunnel | $0 | Free tier, no bandwidth limits |
| Domain registration | ~$1 | `gnsr.dev` via Cloudflare Registrar (~$12/year) |
| GitHub Actions | $0 | Free tier for public repositories |
| **Total infra** | **~$1/month** | |

At 100 queries a month, ~$1 is a large part of the total (the API costs ~$1.50).
At 1,000 queries it is small next to the API (~$15).

---

## Projections

Blended cost per query assumes this query mix, which is not taken from real
traffic: 70% answerable
(Path B, ~$0.019), 20% OOS/greeting (Path A, $0.000), 10% adversarial
(goes through full retrieval in the current pipeline — same as Path B).
Blended: 0.80 × $0.019 + 0.20 × $0.000 = **$0.0152/query**.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {
  'primaryColor':'#1e293b',
  'primaryTextColor':'#f1f5f9',
  'primaryBorderColor':'#475569',
  'lineColor':'#94a3b8',
  'secondaryColor':'#0f172a',
  'tertiaryColor':'#334155',
  'fontFamily':'ui-monospace, SFMono-Regular, Menlo, monospace',
  'fontSize':'14px',
  'xyChart': {
    'plotColorPalette': '#0ea5e9',
    'backgroundColor': '#1e293b',
    'titleColor': '#f1f5f9',
    'xAxisLabelColor': '#cbd5e1',
    'yAxisLabelColor': '#cbd5e1',
    'xAxisTickColor': '#94a3b8',
    'yAxisTickColor': '#94a3b8',
    'xAxisLineColor': '#475569',
    'yAxisLineColor': '#475569'
  }
}}}%%
xychart-beta
  title "Projected monthly API cost (USD)"
  x-axis ["100 q/month", "1,000 q/month", "10,000 q/month"]
  y-axis "USD" 0 --> 165
  bar [1.52, 15.20, 152.00]
```

| Scenario | Queries/month | Monthly API cost | Binding constraint |
|----------|:-------------:|:----------------:|-------------------|
| Course demo | 100 | **~$1.50** | None — well within any spend cap |
| Department pilot | 1,000 | **~$15** | Rate limit (30 req/60s/IP) may throttle bursty access |
| Scaled deployment | 10,000 | **~$152** | Daily limit (100 questions and uploads); not tested at this volume |

Add ~$1 of infrastructure to each row for the total monthly spend. Once the
weekly RAGAS check runs, it adds ~$0.08 for the judge, plus the 30 answers
that Claude writes in each run.

---

## Cost defenses already in place

Each defense is in a specific place in the code:

**Rate limit — `src/constants.py`:**
`RATE_LIMIT_REQUESTS = 30`, `RATE_LIMIT_WINDOW_S = 60.0`. A sliding window
allows each IP address 30 requests per 60 seconds. At ~$0.019 per question,
30 questions cost about $0.57.

**Daily limit (`src/constants.py`):**
`MAX_PAID_REQUESTS_PER_DAY = 100`, `MAX_PAID_REQUESTS_PER_VISITOR = 50`. Counts
questions and uploads. At ~$0.019 per question, a full day costs about $1.90.
Long chats cost more.

**Scope gate — `src/pipeline/scope.py`:**
Greetings and questions that match its word lists (dining, visa and others)
get a fixed reply before any API call. An off-topic question in other words
is not caught, and goes through the whole pipeline.

**One refinement at most — `src/pipeline/answer.py`:**
There is no retry loop. The rewording call can write at most 60 tokens
(`REFINEMENT_MAX_TOKENS`).

**Output token caps — `src/constants.py`:**
Five separate `max_tokens` constants, one per kind of call.
`SCOPE_CHECK_MAX_TOKENS = 10` for a yes/no answer;
`ANSWER_GENERATION_MAX_TOKENS = 2048` for full cited answers.

**Provider spend caps:**
Hard monthly limits set at Anthropic and OpenAI dashboards. These are
the final backstop — if any of the above fail, spending stops at the
configured cap. Not in code; configured at the provider console.

---

## What M14 projected vs. what we know now

The M14 submission (March 2026) computed per-query cost as ~$0.017 for
Path B. The same method gives ~$0.019 for the current pipeline. The
~$0.002 increase (~10%) comes mostly from two changes:

**System prompt growth:** `prompts/system_policy.txt` grew from 1,579
chars (~394 tokens, M14) to 2,980 chars (~745 tokens) in April 2026. Two
calls send it: tool selection and answer generation. Impact: ~351 more
tokens in each, +~$0.002/query.

**Tool schema reduction:** M14 included `clarify_question` in `TOOLS`
(~398 tokens total for two tools). After M14, `clarify_question` was
removed from the active list (see `src/tool_schema.py`). The current
`TOOLS` schema is ~133 tokens. Impact: -~$0.0008 on tool selection input.

**Net:** system prompt growth slightly outweighs schema reduction →
+~$0.002 per answerable query vs. M14.

**RAGAS judge model:** M14 did not give a cost for RAGAS. The runner used
Claude Sonnet 4 as the judge until 26 April 2026, and has used `gpt-4o-mini`
since (`eval/runners/ragas_run.py`), at ~$0.02 per run for the judge.

**Adversarial path:** M14 showed adversarial queries costing ~$0.003 via
the `clarify_question` tool. With that tool removed, adversarial queries
now go through full retrieval and answer generation — same cost as an
answerable query (~$0.019). The load test's "clarification" response type
(2.168 s at concurrency 1) predates this change.

---

## Cost regression risk and what would catch it

There is no CI assertion on per-query token count or average response
length. A prompt change that increased typical output from 500 to 700
tokens would cost almost 20% more per query and would not fail any build
today. (200 tokens more in the answer, and again in the input of the
suggestions call: $0.0036.)

**What catches it now:**
- The weekly `ragas.yml` run, once it runs, includes the OpenAI (gpt-4o-mini judge) call —
  its token counts are visible in the provider dashboard.
- `src/logging_utils.py` writes an `api_usage` log line with `cost_usd` for
  every finished call that a question needs. Nothing adds them up yet.
- Provider dashboards show the spend afterwards.

**What does not catch it:**
- No CI threshold on tokens-per-query. It would need live API calls in CI.
  `golden-tests.yml` is set up to make them, but it does not check cost.
- No alerting when spend exceeds a daily threshold.
- No automated rollback when a prompt change causes a cost spike.

These gaps are documented as deferred in Chapter 11.

---

## What this analysis buys

- The estimate can be checked: every input is a file size, a constant or a
  published price.
- Unit tests cover the scope gate, the rate limit and the daily limit, so
  removing one of them fails the build. For the `max_tokens` caps, the tests only check that
  each one is above zero.
- The ingest cost is under $0.01 and does not recur at deploy time —
  the committed Chroma index eliminates re-embedding on every container
  start.

## What it doesn't buy

- No claim of cost-optimality. There is no model cascade (Haiku for
  simple queries, Sonnet for complex), no full-answer response cache
  for repeated questions, and no Anthropic prompt caching for the
  system prompt prefix.
- No projection above 10,000 queries/month. The app has not been tested at
  such a volume.
- No per-tenant cost allocation. All API usage is billed to one key.
  If deployed to multiple courses, there is no breakdown by cohort.
