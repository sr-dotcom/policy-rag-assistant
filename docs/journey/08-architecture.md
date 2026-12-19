# Chapter 08 — System Architecture

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## The Shape of the Problem

A policy Q&A system has three failure modes that a naive LLM-only approach can't
address: it can hallucinate citations, it can answer from training data instead of
the actual current policy, and it can wander into topics the system was never meant
to handle (immigration, financial aid, parking). The architecture here is a
direct structural answer to all three.

Every answer must be grounded in retrieved text. Every citation must come from
chunk metadata, not from anything the model says. And every request must pass a
scope gate before it touches the LLM.

---

## The Six-Phase Pipeline

The canonical pipeline lives in `src/pipeline/answer.py` and composes six discrete
phases. Each phase is a pure module — no shared state, no coupling to the others
except through the types they pass:

```
scope  →  retrieve  →  assess
                           ↓
                [refine → re-retrieve → re-assess]  (LOW only)
                           ↓
                       generate  →  emit
```

```mermaid
%%{init: {'theme':'base', 'themeVariables': {
  'primaryColor':'#1e293b',
  'primaryTextColor':'#f1f5f9',
  'primaryBorderColor':'#475569',
  'lineColor':'#94a3b8',
  'secondaryColor':'#0f172a',
  'tertiaryColor':'#334155',
  'fontFamily':'ui-monospace, SFMono-Regular, Menlo, monospace',
  'fontSize':'13px'
}, 'flowchart': {'nodeSpacing': 30, 'rankSpacing': 60, 'padding': 16, 'htmlLabels': true}}}%%
flowchart TD
    Q[/"User question"/] --> P1

    subgraph P1["Phase 1 · Scope Gate"]
        S1{"Layer 1\nregex / keyword"}
        S2{"Layer 2\nLLM yes/no\nmax_tokens=10"}
        S1 -->|"greeting"| R_greet["Static reply"]
        S1 -->|"not_found_topic"| R_nf["Not Found"]
        S1 -->|"out_of_scope_refusal"| R_oos["Refusal + redirect"]
        S1 -->|"allowed"| S2
        S2 -->|"OOS"| R_oos
        S2 -->|"allowed"| P2
    end

    subgraph P2["Phase 2 · Retrieval"]
        D["Dense\ntext-embedding-3-small\nChroma L2"]
        B["BM25\nrank-bm25\nOkapi"]
        RRF["RRF merge\nk = 60"]
        BOOST["Source-title boost\n102 colloquial synonyms\n+0.30 L2 bonus\nBOOSTED_TOP_K = 10"]
        D & B --> RRF --> BOOST
    end

    subgraph P3["Phase 3 · Assessment"]
        C{"best real L2\n(BM25 sentinels excluded)"}
        C -->|"< 0.85"| HIGH["HIGH"]
        C -->|"< 1.05"| GOOD["GOOD"]
        C -->|">= 1.05"| LOW["LOW"]
    end

    subgraph P4["Phase 4 · Refinement (LOW only)"]
        REF["Context-aware\nquery rewrite\nLLM told: source, section, distance"]
        RE2["Re-retrieve\nRe-assess"]
        REF --> RE2
        RE2 -->|"improved"| HIGH2["HIGH / GOOD"]
        RE2 -->|"still LOW"| PARTIAL["Graduated partial answer"]
    end

    subgraph P5["Phase 5 · Generation"]
        GEN["Claude API\ntool_choice=any · retrieve_policy_chunks\ntemp=0, max_tokens=2048\nsystem_policy.txt"]
        CIT["Citations from chunk metadata\n_build_citations()\nnever from LLM text"]
        SUG["Follow-up suggestions\nmax_tokens=120"]
        GEN --> CIT --> SUG
    end

    subgraph P6["Phase 6 · Emit"]
        EMT["MetaEvent · TokenEvent\nDoneEvent · CompleteEvent\nErrorEvent"]
    end

    P1 --> P2 --> P3
    LOW --> P4
    HIGH & GOOD & HIGH2 & PARTIAL --> P5
    P5 --> P6
    P6 --> OUT[/"Cited answer\nConfidence badge\nSuggestions"/]
```

---

## Phase 1 — Scope Gate

The scope gate (`src/pipeline/scope.py`) runs before any API call. It has two
layers, ordered cheapest-first:

**Layer 1 — Regex / keyword (zero cost):** Matches greeting patterns, known
not-found topics (dress code, library fees, parking tickets), and out-of-scope
topic buckets (ISSO/immigration, financial aid, student accounts, housing,
dining, parking). A match returns immediately with an appropriate static
response or refusal.

**Layer 2 — LLM context check (cheap):** Only fires when an ambiguous short
token (`opt`, `cpt`, `grant`, `loan`, `visa`) appears in a message that has
conversation history. A single Claude call with `max_tokens=10` asks "yes/no:
is this about UNC Charlotte academic policies?" Fails open — if the API errors,
the query proceeds.

The gate returns one of four labels: `greeting`, `not_found_topic`,
`out_of_scope_refusal`, or `allowed`. Only `allowed` reaches Phase 2.

---

## Phase 2 — Hybrid Retrieval

Two independent retrieval signals are merged:

**Dense retrieval:** The forced tool query is embedded via OpenAI
`text-embedding-3-small` and searched against the Chroma L2 index (346 chunks,
21 policy sources). Returns top `2×k` results with L2 distances.

**BM25:** `rank-bm25` Okapi BM25 over the same 346-chunk corpus (tokenized,
cached to disk at `eval/bm25_text_cache.json` by ingest). Returns top `2×k`
ranked by BM25 score. BM25-only results receive a distance sentinel of `9999.0`.

**Reciprocal Rank Fusion (k=60):** Both lists are merged by RRF score
(1/(k + rank) summed across lists). The standard k=60 value from Cormack et al.
(2009) was used without tuning — it performed well out of the box.

**Source-title boost:** A second targeted retrieval fires when the query matches
a known source title via a 102-entry colloquial synonym map (`COLLOQUIAL_SOURCE_MAP`
in `src/constants.py`). Matched sources receive a 0.30 L2 distance bonus and
retrieval at `BOOSTED_TOP_K=10` instead of the default 6.

---

## Phase 3 — Confidence Assessment

`src/pipeline/assess.py` computes retrieval confidence from the best real L2
distance across retrieved chunks. BM25-sentinel values (≥ 100) are excluded from
this calculation — only distances from actual vector search count.

| Condition | Confidence | Behaviour |
|---|---|---|
| best_dist < 0.85 | `HIGH` | Standard generation |
| best_dist < 1.05 | `GOOD` | Generation + hedging addendum |
| best_dist ≥ 1.05 | `LOW` | Trigger refinement (Phase 5) |

These thresholds live in `src/constants.py` as `CONFIDENCE_HIGH_THRESHOLD` and
`CONFIDENCE_GOOD_THRESHOLD`. They are the single source of truth — never
hardcoded elsewhere.

---

## Phase 4 — Context-Aware Refinement (LOW only)

When confidence is LOW, `src/pipeline/refine.py` generates a rewritten query
by telling the model which source section was retrieved and the actual distance.
This enables vocabulary correction rather than blind paraphrasing.

The refined query triggers a second retrieve → assess cycle. If confidence
improves, the system proceeds to generation with the new chunks. If it remains
LOW, the pipeline emits a graduated partial answer that acknowledges the
retrieval weakness rather than refusing.

---

## Phase 5 — Generation and Citations

`src/pipeline/generate.py` sends the context and conversation history to Claude
(`temperature=0`, `max_tokens=2048`, `system_policy.txt`). Temperature zero
gives deterministic, reproducible answers.

The pipeline uses the two-call pattern described in Chapter 04: Phase 2's
`make_tool_selection_call()` (in `src/pipeline_helpers.py`) uses
`tool_choice={"type": "any"}` to force the model to call
`retrieve_policy_chunks` and return a structured query; retrieval then
runs before generation. The generation call in `generate.py` uses
`tool_choice={"type": "none"}` with `tools=TOOLS` still present — the schema
must be re-specified on the second call because the conversation history
contains a tool-use block, but calling is suppressed so generation runs clean.

**Citations are built from chunk metadata, not from LLM output.** After
generation, `_build_citations()` constructs citation objects directly from the
retrieved chunks' `source_title`, `section`, `page_or_anchor`, and `official_url`
fields. The model cannot hallucinate a citation, because no citation text it
produces is used.

A separate follow-up suggestions call (`max_tokens=120`) generates
context-appropriate next questions.

---

## The Streaming Path

`app.js` always uses the SSE streaming endpoint (`POST /api/query/stream`). The
streaming path in `src/pipeline/answer.py` is the same six-phase pipeline
yielding typed event dataclasses (`MetaEvent`, `TokenEvent`, `DoneEvent`,
`CompleteEvent`, `ErrorEvent`) via `src/pipeline/emit.py`.

The canonical `src/pipeline/answer.py` path used by all FastAPI endpoints
includes the assess-decide-act loop in both sync and streaming modes. The
legacy monolithic pipeline module that previously skipped the assess loop on
the streaming path was removed during the M002 unification sprint (commit
`db5149f`).

---

## FastAPI Backend

Six endpoints served by `api/main.py`:

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | GET | Service status, chunk count, uptime |
| `/api/query` | POST | Synchronous answer (same `answer()` pipeline) |
| `/api/query/stream` | POST | SSE streaming answer |
| `/api/upload` | POST | Validate + embed a UNC Charlotte PDF |
| `/api/feedback` | POST | Thumbs up/down |
| `/api/analytics` | GET | 7-day feedback aggregate |

Rate limiting: 30 requests/minute per IP, sliding window, `X-Forwarded-For`
aware. Object lifecycle (Chroma client, BM25 index, rate-limit state) managed
via FastAPI `lifespan` and `app.state` — no module-level singletons, no
`@cache` decorators.

---

## Deployment

The application runs as a single Docker container (`policy-assistant`) behind a
Cloudflare Tunnel (`cloudflared`). The Chroma index is part of the image, so there
is no volume and no rebuild on restart. The frontend is served as FastAPI
`StaticFiles` from `frontend/`, so there is no separate web server. The live app
runs on an Oracle Ampere A1 server (arm64).

```
User → Cloudflare Tunnel → FastAPI :8000 → SSE stream → app.js
                                        ↓
                                  Chroma PersistentClient
                                  (index/chroma/, SQLite)
```

---

## What the Architecture Gets Right

The three failure modes from the introduction are addressed structurally:

- **Hallucinated citations** — impossible, because citations come from metadata.
- **Training-data answers** — impossible, because `tool_choice=any` forces retrieval.
- **Scope drift** — blocked at the scope gate before any LLM token is spent.

The cost of this structure is latency: every query makes at least one API call
(generation with forced tool use) and sometimes two or more (scope Layer 2
check, refinement). The tradeoff was deliberate — accuracy over speed for a
policy assistant.
