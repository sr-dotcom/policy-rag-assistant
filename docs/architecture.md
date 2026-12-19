# Architecture

**Last updated:** 2026-12-18

## System Overview

FastAPI backend serving a vanilla HTML/CSS/JS frontend. No framework.
Entry point: `uvicorn api.main:app`. Frontend served via `StaticFiles`
mount at `/` with `html=True`.

## Request Lifecycle

`/api/query` and `/api/query/stream` run the same generator, `answer()` in
`src/pipeline/answer.py`. The stream sends each event to the browser as it
arrives. The sync endpoint collects the events into one JSON response.

```
Browser → POST /api/query/stream (SSE)
  → api/main.py: rate limit → producer thread → queue (heartbeat every 15s)
    → answer()
        1. scope()                      — keyword/regex + optional LLM yes/no
        2. make_tool_selection_call()   — Anthropic (forced tool_use, 256 tokens)
        3. parse_tool_response()        — the search query that Claude wrote
        4. retrieve()                   — hybrid retrieval (see below)
        5. assess()                     — HIGH, GOOD or LOW (see Confidence)
        6. refine()                     — LOW only: reword the query (60 tokens),
                                          then retrieve() and assess() once more
        7. yield {"type": "meta"}       — citations (from chunk metadata, not LLM
                                          output), retrieval_meta, retrieval_explanation
        8. generate()                   — Anthropic streaming (2048 tokens),
                                          one {"type": "token"} per delta
        9. generate_follow_up_suggestions() — Anthropic (120 tokens, 10s timeout)
       10. yield {"type": "done"}       — full answer + citations + suggestions

Early exits (greeting, refusal, not-found topic) yield {"type": "complete"}
and return before step 2, with no API call.
```

There is one exception to "no API call". If a question has a word such as "visa" or
"loan" and follows earlier turns, `scope()` asks Claude for a yes or no (10 tokens).
A failed tool call or an empty search also ends with `complete` and the not-found text.

## Retrieval Pipeline

21 documents → 346 paragraph-level chunks in ChromaDB.

```
Query → detect_audience()           — grad/undergrad/none from keywords, unless the
                                      user picked an audience in the UI
      → retrieve_policy_chunks()    — OpenAI text-embedding-3-small → Chroma L2 (2x top_k)
                                      where-filter: applies_to in [audience, "both"]
      → _bm25_search()              — rank-bm25 whitespace tokenizer (2x top_k),
                                      same audience filter
      → _reciprocal_rank_fusion()   — RRF merge, k=60, keeps top_k (6)
      → _detect_boosted_titles()    — colloquial map (102 entries) + keyword overlap
      → _boost_by_source_title()    — 0.30 L2 distance bonus for matching sources
      → group_chunks_by_source()    — cluster by source_id for coherent context
```

Two-round refinement: if the best L2 distance is 1.05 or more, a context-aware
prompt tells the model what was retrieved and asks for a vocabulary-
corrected rewrite. The chunks of the second search replace the first ones
whenever it finds any. The two distances are not compared.

### Chunk Metadata

Each chunk in Chroma carries 7 metadata fields:

| Field | Example | Purpose |
|---|---|---|
| `source_id` | `grading-ug` | Dedup key, grouping |
| `title` | `Grading (Undergraduate)` | Citation, source-title boosting |
| `official_url` | `https://provost.charlotte.edu/...` | Link to the official page |
| `section` | `Grade Point Average` | Citation, context header |
| `page_or_anchor` | `#grade-point-average` | Section part of the link. The official pages do not have these anchors, so a link opens the top of the page |
| `applies_to` | `undergraduate` / `graduate` / `both` | Audience filtering |
| `policy_type` | `grading` / `enrollment` / `standing` / `graduation` / `conduct` / `transfer` / `calendar` | Topic classification |

### Confidence

`assess()` rates each search, for both endpoints:

```
best_distance (real L2, BM25 sentinels excluded)
  < 0.85  → HIGH   → standard generation
  < 1.05  → GOOD   → generation + hedging addendum
  >= 1.05 → LOW    → one refinement, then assess() again
                      → still LOW: the answer gets a warning before and after it
```

## Module Responsibilities

| Module | Responsibility |
|--------|---------------|
| `api/main.py` | FastAPI app: health, query, stream, upload, feedback, analytics, static files |
| `api/models.py` | Pydantic request/response models (QueryRequest, QueryResponse, CitationItem) |
| `api/sessions.py` | Thread-safe LRU upload session manager (20 sessions, 1h TTL) |
| `src/pipeline/answer.py` | Six-phase pipeline orchestrator: `answer()`, used by both query endpoints |
| `src/pipeline/scope.py` | Scope gate: regex layer + optional LLM yes/no layer |
| `src/pipeline/retrieve.py` | Hybrid search, source-title boost, `meta` event |
| `src/pipeline/assess.py` | Confidence level from the best distance |
| `src/pipeline/refine.py` | One LLM rewrite of a query with a weak result |
| `src/pipeline/generate.py` | Streaming generation, not-found check, follow-up suggestions |
| `src/pipeline/emit.py` | Event types for the stream |
| `src/pipeline_helpers.py` | Shared helpers: tool-selection call, tool parsing, source boost, message building |
| `src/context_builder.py` | Prompt context, citation building, search in an uploaded PDF |
| `src/retrieval.py` | Dense + BM25 + RRF hybrid retrieval, audience detection |
| `src/ingest.py` | CSV registry → documents → paragraph chunks → embeddings → ChromaDB |
| `src/constants.py` | All thresholds, model names, colloquial source map (102 entries) |
| `src/tool_schema.py` | Anthropic tool definition: retrieve_policy_chunks |
| `src/pdf_utils.py` | Upload PDF: validation, extraction, chunking, ephemeral collection |
| `src/clients.py` | Singleton API clients with timeout configuration |
| `src/client_ip.py` | The visitor's real IP address behind the proxy, for the rate limit and the access log |
| `src/exceptions.py` | Custom exception hierarchy: auth, service, embedding, retrieval |
| `src/text_utils.py` | Paragraph splitting shared by ingest and pdf_utils |
| `src/logging_config.py` | Root logger configuration |
| `src/logging_utils.py` | Request IDs, API usage logging, cost tracking |

## Frontend

Vanilla HTML/CSS/JS. No build step. No framework.

- `frontend/index.html` — shell with ARIA roles, audience and mode toggles, topic buttons in five groups
- `frontend/style.css` — design system: Inter font, UNC Charlotte green (#00703C)
- `frontend/app.js` — state machine, SSE via fetch+ReadableStream, marked.js+DOMPurify
- `frontend/vendor/` — marked.min.js, purify.min.js (vendored, no CDN)
- `frontend/fonts/` — Inter woff2 weights 400/500/600/700 (local, no CDN)

UI components: source chips (linked to the official pages), expandable
confidence panel, collapsible source detail cards, suggestion chips
(auto-submit on click), redirect cards for out-of-scope topics,
feedback thumbs up/down, scroll-to-latest pill.

## Deployment

```
docker compose up -d
```

One service: `policy-assistant` — FastAPI + frontend on :8000, healthcheck on /api/health.
It runs the image that `docker-compose.yml` names, from ghcr.io. The Chroma index is part
of that image, so there is no volume and no ingest step. The Cloudflare Tunnel is not part
of this Compose file (see [Chapter 11](journey/11-deployment.md)).

The live app runs on an Oracle Ampere A1 server (arm64).

## CI/CD

5 GitHub Actions workflows:

| Workflow | Trigger | Jobs |
|---|---|---|
| `ci.yml` | push to main/feature/**, PRs to main | Unit tests, ruff lint, bandit security scan |
| `multiarch.yml` | push to main, manual workflow_dispatch | Build the image for amd64 and arm64 and push it to ghcr.io; does not update the live app |
| `docker.yml` | PRs changing Dockerfile/requirements | Docker build, .env exclusion, non-root user, /api/health check |
| `golden-tests.yml` | PRs changing src/prompts/data | M5 golden tests (28 cases, requires API keys) |
| `ragas.yml` | Weekly scheduled run (Monday 06:00 UTC) + manual workflow_dispatch | RAGAS faithfulness + context precision (30 cases) |

`golden-tests.yml` and `ragas.yml` have not run their questions in this repository
yet. Both need API keys. GitHub skips them until the
keys are stored and the repository variable `RUN_PAID_EVALS` is `true`.

## Current Metrics

| Metric | Value |
|---|---|
| Documents | 21 |
| Chunks | 346 |
| Unit tests | More than 370 (all mocked, no API keys) |
| RAGAS cases | 30 |
| Faithfulness | 0.7788 |
| Context precision | 0.8976 |
| Colloquial map entries | 102 |

## Known Limitations

1. **Two confidence labels can disagree.** The "Why this answer?" panel
   shows the level from `assess()`, which uses the best distance. The
   colored border of the answer card comes from `distanceToConfidence()`
   in app.js, which uses the average distance.

2. **`/api/query` does not return the confidence level.** The stream
   carries it in `meta.retrieval_explanation.confidence_tier`. The
   `confidence` field of the JSON response is always `null`.

3. **The page can show the wrong sources after a second search.** Claude
   answers from the chunks of the second search, and `done.citations`
   lists them. The `meta` event still carries the citations of the first
   search, and those are the ones app.js shows.

4. **No client-side request timeout enforcement.** API clients use
   configured timeouts (60s Anthropic, 30s OpenAI) but the SSE
   producer thread has no hard deadline. The frontend's 60s abort
   timer is the ultimate safety net.

5. **Source count does not affect confidence.** `assess()` asks for at
   least one source (`_HIGH_CONF_MIN_SOURCES = 1`), so an answer that
   rests on one document can still be HIGH.
