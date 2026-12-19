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
        S1 -->|"opt, cpt, visa, grant or loan\nin a follow-up question"| S2
        S2 -->|"no"| R_oos
    end
    S1 -->|"allowed"| P2
    S2 -->|"yes"| P2

    subgraph P2["Phase 2 · Retrieval"]
        TS["Claude writes the search query\ntool_choice=any · retrieve_policy_chunks\nmax_tokens=256"]
        D["Dense\ntext-embedding-3-small\nChroma L2"]
        B["BM25\nrank-bm25\nOkapi"]
        RRF["RRF merge\nk = 60"]
        BOOST["Source-title boost\n102 colloquial synonyms\n0.30 L2 bonus\nchanges the order only"]
        TS --> D & B --> RRF --> BOOST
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
        GEN["Claude API, no tools\ntemp=0, max_tokens=2048\nsystem_policy.txt"]
        CIT["Source list from chunk metadata\n_build_citations()\nnever from LLM text"]
        SUG["Follow-up suggestions\nmax_tokens=120"]
        GEN --> CIT --> SUG
    end

    subgraph P6["Phase 6 · Emit"]
        EMT["MetaEvent · TokenEvent\nDoneEvent · CompleteEvent\nErrorEvent"]
    end

    P2 --> P3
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
topic buckets (counseling, ISSO/immigration, financial aid, student accounts,
housing, dining, parking). The lists match whole words only, so "bus" does not stop a
question about business. Some listed words also have an ordinary meaning. They do
not count in a few clear forms: "can I opt out", "the dean may grant an extension",
the due date of a thesis or a grade appeal. Any other wording goes to the office,
because a wrong answer about a work permit costs a student more than a second try.
A match returns immediately with an appropriate static response or refusal.

So the gate still refuses some policy questions. It refuses every question that names
counseling, mental health or health care, also when health is only the reason for a
withdrawal: a word list cannot tell a reason from a call for help. The same happens to
a question that names student organizations or parking only in passing.

Counseling is the first of these topics, so a message that names suicide and tuition
gets this office. Its list also has phrases such as "hurt myself" and "want to die", but
not every wording. The refusal names the counseling center, with its link and the
numbers 988 and 911.

**Layer 2 — LLM context check (cheap):** Only fires when an ambiguous short
token (`opt`, `cpt`, `grant`, `loan`, `visa`) appears in a message that has
conversation history. A single Claude call with `max_tokens=10` asks "yes/no:
is this about UNC Charlotte academic policies?" Fails open — if the API errors,
the query proceeds.

The gate returns one of five labels: `greeting`, `not_found_topic`,
`out_of_scope_refusal`, `input_invalid` (the question is too long), or
`allowed`. Only `allowed` reaches Phase 2.

---

## Phase 2 — Hybrid Retrieval

Two independent retrieval signals are merged:

**Dense retrieval:** The forced tool query is embedded via OpenAI
`text-embedding-3-small` and searched against the Chroma L2 index (346 chunks,
21 policy sources). Returns top `2×k` results with L2 distances.

**BM25:** `rank-bm25` Okapi BM25 over the same 346-chunk corpus (tokenized,
cached to disk at `data/chunks_text_cache.json` by ingest). Returns top `2×k`
ranked by BM25 score. BM25-only results receive a distance sentinel of `9999.0`.

**Reciprocal Rank Fusion (k=60):** Both lists are merged by RRF score
(1/(k + rank) summed across lists). The standard k=60 value from Cormack et al.
(2009) was used without tuning. No saved run tries another value.

**Source-title boost:** When the query matches a source title, directly or through a
102-entry map of everyday words (`COLLOQUIAL_SOURCE_MAP` in `src/constants.py`), the
chunks of that source get a 0.30 L2 distance bonus. This changes the order of the 6
chunks that were found. It does not bring in new ones.

---

## Phase 3 — Confidence Assessment

`src/pipeline/assess.py` computes retrieval confidence from the best real L2
distance across retrieved chunks. BM25-sentinel values (≥ 100) are excluded from
this calculation — only distances from actual vector search count.

| Condition | Confidence | Behaviour |
|---|---|---|
| best_dist < 0.85 | `HIGH` | Standard generation |
| best_dist < 1.05 | `GOOD` | Generation + hedging addendum |
| best_dist ≥ 1.05 | `LOW` | Trigger refinement (Phase 4) |

These thresholds live in `src/constants.py` as `CONFIDENCE_HIGH_THRESHOLD` and
`CONFIDENCE_GOOD_THRESHOLD`. `frontend/app.js` repeats both numbers for the color of
the answer card.

---

## Phase 4 — Context-Aware Refinement (LOW only)

When confidence is LOW, `src/pipeline/refine.py` generates a rewritten query
by telling the model which source section was retrieved and the actual distance.
This enables vocabulary correction rather than blind paraphrasing.

The refined query triggers a second retrieve → assess cycle. If the second search
finds any chunks, they replace the first ones. If confidence is still LOW, Claude
answers all the same, and the app puts a warning before and after the answer.

---

## Phase 5 — Generation and Citations

`src/pipeline/generate.py` sends the context and conversation history to Claude
(`temperature=0`, `max_tokens=2048`, `system_policy.txt`). Temperature zero makes the
answers vary less. Two runs can still give different text.

The pipeline uses the two-call pattern described in Chapter 04: Phase 2's
`make_tool_selection_call()` (in `src/pipeline_helpers.py`) uses
`tool_choice={"type": "any"}` to force the model to call
`retrieve_policy_chunks` and return a structured query; retrieval then
runs before generation. The generation call in `generate.py` has no `tools=` and no
`tool_choice=` (Chapter 04 explains why).

**The source list is built from chunk metadata, not from LLM output.**
`_build_citations()` makes it from the retrieved chunks' `source_title`, `section`,
`page_or_anchor`, and `official_url` fields, so every listed source is real. The model
also writes sources in brackets inside its answer, and one of those can be wrong. The
page turns a bracket into a link only when it matches a listed source.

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

Rate limiting: 30 requests per 60 seconds per IP, sliding window. `src/client_ip.py`
finds the visitor's address, and the counts are in a dictionary in `api/main.py`.
Questions and uploads also have a limit per day (Chapter 10). The Chroma collection is
opened at startup and kept in `app.state`. The BM25 index and the API clients are
created once and cached with `lru_cache`.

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

The three failure modes from the introduction, and what is done about each:

- **Hallucinated citations** — the source list comes from metadata, so every listed
  source is real. The brackets inside the answer are written by the model.
- **Training-data answers** — `tool_choice=any` puts search results in front of the model
  before it answers. The prompt tells it to use nothing else. No code checks that. The
  last RAGAS run measured a faithfulness of 0.7788 (Chapter 09).
- **Scope drift** — questions that match the word lists are stopped before any LLM token
  is spent. Other off-topic questions reach the model, and the prompt has to handle them.

The cost of this structure is latency. An answer takes three Claude calls and one
embedding call, and a weak first search adds one of each. In the load run of 30 March
2026 an answer took 7 to 65 seconds. The tradeoff was deliberate — accuracy over speed
for a policy assistant.
