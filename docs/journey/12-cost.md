# Chapter 12 — Cost Analysis

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## Why cost matters here

A stateless web service pays for compute once regardless of traffic.
An LLM-backed system pays an API toll on every request — and the toll
scales with token count, not with wall-clock time. A weak scope gate
means every greeting and every dining-hall question burns Anthropic
credits. A well-tuned architecture makes worst-case spend calculable
from code, not just estimated from intuition.

This chapter documents the per-request cost model, traces every number
to a file in the repository, and presents three usage-volume projections.
Prices are as of April 2026; each section notes the provider pricing page
to consult when rates change.

---

## Cost components per request

Each in-scope query invokes up to four external API calls. Out-of-scope
and greeting queries invoke zero.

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
    SC -->|Allowed| TS["Tool selection\nAnthropic — ~830 in, ~80 out\n~$0.004"]
    TS --> EMB["Embedding\nOpenAI — ~20 tokens\n~$0.000"]
    EMB --> WR{Weak\nretrieval?}
    WR -->|No — L2 distance OK| AG["Answer generation\nAnthropic — ~1,631 in, ~500 out\n~$0.012"]
    WR -->|Yes — refine cycle| RF["Refinement\nAnthropic — ~100 in, ~30 out\n~$0.001"]
    RF --> EMB2["Second embedding\nOpenAI — ~20 tokens\n~$0.000"]
    EMB2 --> AG
    AG --> SG["Suggestions\nAnthropic — ~877 in, ~30 out\n~$0.003"]
    SG --> DONE([Return answer])
```

Weak retrieval is triggered when the best-chunk L2 distance exceeds
`WEAK_RETRIEVAL_THRESHOLD = 1.05` (`src/constants.py:48`). In the load
test (`eval/results/load_latest.json`, 2026-03-30), the "grade appeal"
query ran 27.5 s at concurrency 1 — the only query with a latency spike
consistent with a two-round refinement cycle.

---

## Token economics

All token counts below are estimated at 4 chars per token, derived from
file sizes measured in the repository. Prices are as of April 2026; see
`anthropic.com/pricing` and `openai.com/pricing` for current rates.

**Measured inputs:**

| Component | Chars | Tokens (est.) | Source |
|-----------|------:|:-------------:|--------|
| System prompt | 2,710 | ~677 | `prompts/system_policy.txt` (`wc -c`) |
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
keyword matching — no token spend. Cost: **$0.000**.  
Verified: load test queries "hello" and "What dining plans are available?"
completed in 0.000 s at all concurrency levels.

**Path B — Typical answerable query (no refinement):**

| API Call | Input tokens | Output tokens | Cost (Apr 2026) |
|----------|:-----------:|:-------------:|----------------:|
| Tool selection | 677 + 133 + 20 = 830 | ~80 | $0.00249 + $0.00120 = **$0.00369** |
| Embedding | ~20 | — | **~$0.000** |
| Answer generation | 677 + 854 + 80 + 20 = 1,631 | ~500 | $0.00489 + $0.00750 = **$0.01239** |
| Suggestions | 677 + 200 = 877 | ~30 | $0.00263 + $0.00045 = **$0.00308** |
| **Total Path B** | **~3,358** | **~610** | **~$0.0192** |

Pricing basis: Anthropic Claude Sonnet 4 (`claude-sonnet-4-6`)
at $3.00/1M input, $15.00/1M output (as of April 2026;
see `anthropic.com/pricing`). OpenAI `text-embedding-3-small` at
$0.020/1M tokens (see `openai.com/pricing`).

**Path C — Weak retrieval with refinement:**

Adds one refinement call and one second embedding on top of Path B:

| Extra Call | Input tokens | Output tokens | Additional cost |
|------------|:-----------:|:-------------:|----------------:|
| Refinement | ~100 | ~30 | $0.00030 + $0.00045 = **$0.00075** |
| Second embedding | ~20 | — | **~$0.000** |
| **Total Path C** | | | **~$0.0199** |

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

`gpt-4o-mini` is used rather than Claude to avoid same-family self-enhancement
bias. Each evaluation case invokes multiple judge calls (faithfulness statement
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
per-query cost above. The workflow has not run in this repository yet (0 runs on GitHub
on 18 December 2026).

---

## Recurring infrastructure cost

| Resource | Monthly cost | Notes |
|----------|:------------:|-------|
| Homelab server | $0 | Sunk cost — electricity is fixed overhead |
| Cloudflare Tunnel | $0 | Free tier, no bandwidth limits |
| Domain registration | ~$1 | `gnsr.dev` via Cloudflare Registrar (~$12/year) |
| GitHub Actions | $0 | Free tier for public repositories |
| **Total infra** | **~$1/month** | |

The infrastructure cost is negligible relative to API spend at any usage
volume above ~100 queries/month.

---

## Projections

Blended cost per query assumes a typical query mix: 70% answerable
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
| Scaled deployment | 10,000 | **~$152** | Single-host throughput, ChromaDB becomes a bottleneck |

Add ~$1 of infrastructure to each row for the total monthly spend. Once the
weekly RAGAS check runs, it adds ~$0.08 for the judge, plus the 30 answers
that Claude writes in each run.

---

## Cost defenses already in place

Each defense maps to a specific code path, not a vague claim:

**Rate limit — `src/constants.py:130–131`:**
`RATE_LIMIT_REQUESTS = 30`, `RATE_LIMIT_WINDOW_S = 60.0`. An IP-based
token bucket prevents a single client from burning more than 30 queries
per 60 seconds. At $0.019/query, worst-case spend from one IP is capped
at $0.57/minute.

**Scope gate — `src/pipeline/scope.py`:**
OOS and greeting queries exit before any API call. Zero tokens burned on
dining-hall questions, visa questions, or greetings. Structurally
enforced — not heuristic.

**Bounded refinement — `src/constants.py:48`:**
`WEAK_RETRIEVAL_THRESHOLD = 1.05`. The refine cycle runs at most once per
query. There is no unbounded retry loop. The refinement call uses
`REFINEMENT_MAX_TOKENS = 60` — the smallest token budget of any
Anthropic call.

**Output token caps — `src/constants.py`:**
Five separate `max_tokens` constants, each tuned to the minimum the call
needs. `SCOPE_CHECK_MAX_TOKENS = 10` for a yes/no answer;
`ANSWER_GENERATION_MAX_TOKENS = 2048` for full cited answers. No call
runs open-ended.

**Provider spend caps:**
Hard monthly limits set at Anthropic and OpenAI dashboards. These are
the final backstop — if any of the above fail, spending stops at the
configured cap. Not in code; configured at the provider console.

---

## What M14 projected vs. what we know now

The M14 submission (March 2026) computed per-query cost as ~$0.017 for
Path B. The current canonical pipeline yields ~$0.019. The ~$0.002
increase (~12%) comes from two changes:

**System prompt growth:** `prompts/system_policy.txt` grew from ~1,579
chars (~394 tokens, M14) to 2,710 chars (~677 tokens, current) during
corpus expansion and the assess-decide-act framing introduced in the
M002 pipeline unification. This adds ~283 tokens to every Anthropic
call. Impact: +~$0.002/query across three calls.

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
tokens would cost ~3% more per query and would not fail any build today.

**What catches it now:**
- The weekly `ragas.yml` run, once it runs, includes the OpenAI (gpt-4o-mini judge) call —
  its token counts are visible in the provider dashboard.
- `src/logging_utils.py` emits `api_usage` log lines with `cost_usd`
  per call. In production, `docker compose logs` reveals per-request
  spend. With `LOG_FORMAT=json`, these lines are machine-parseable.
- Provider dashboards show monthly spend trajectories with 24-hour lag.

**What does not catch it:**
- No CI threshold on tokens-per-query (would require a live API call in
  CI, which golden-tests.yml already does but does not assert on cost).
- No alerting when spend exceeds a daily threshold.
- No automated rollback when a prompt change causes a cost spike.

These gaps are documented as deferred in Chapter 11.

---

## What this analysis buys

- Worst-case spend per query is computable from `src/constants.py` alone:
  `max_tokens` constants set an upper bound on output cost; prompt sizes
  set an upper bound on input cost.
- Cost defenses are architectural (scope gate, rate limit, `max_tokens`
  caps) rather than heuristic. They cannot be accidentally removed
  without breaking the pipeline or failing tests.
- The ingest cost is under $0.01 and does not recur at deploy time —
  the committed Chroma index eliminates re-embedding on every container
  start.
- Reproducible: the load test in `eval/results/load_latest.json` and
  the RAGAS eval in `eval/results/ragas_v4_post_m002_unification.json`
  give a concrete record of what was observed at a given commit.

## What it doesn't buy

- No claim of cost-optimality. There is no model cascade (Haiku for
  simple queries, Sonnet for complex), no full-answer response cache
  for repeated questions, and no Anthropic prompt caching for the
  system prompt prefix.
- No projection above 10,000 queries/month with confidence. At that
  volume, single-host throughput, in-process ChromaDB, and the absence
  of a shared embedding cache become uncharacterized bottlenecks.
- No per-tenant cost allocation. All API usage is billed to one key.
  If deployed to multiple courses, there is no breakdown by cohort.
