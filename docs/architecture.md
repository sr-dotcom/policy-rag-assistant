# Architecture

**Last updated:** 2026-04-09

## System Overview

FastAPI backend serving a vanilla HTML/CSS/JS frontend. No framework.
Entry point: `uvicorn api.main:app`. Frontend served via `StaticFiles`
mount at `/` with `html=True`.

## Request Lifecycle

```
Browser → POST /api/query/stream (SSE)
  → api/main.py: rate limit → spawn producer thread
    → PolicyAgent.stream()
      → run_pipeline_streaming()
        1. check_scope_gate()          — keyword/regex + optional LLM yes/no
        2. make_tool_selection_call()   — Anthropic (forced tool_use, 256 tokens)
        3. parse_tool_response()        — extract query + top_k
        4. retrieve_chunks_for_query()  — hybrid retrieval (see below)
        5. _build_citations()           — from chunk metadata, not LLM output
        6. yield {"type": "meta"}       — citations + retrieval_meta to frontend
        7. client.messages.stream()     — Anthropic streaming (2048 tokens)
        8. yield {"type": "token"}      — one per delta
        9. generate_follow_up_suggestions() — Anthropic (120 tokens, 10s timeout)
       10. yield {"type": "done"}       — full answer + suggestions

Early exits (greeting, refusal, not-found) yield {"type": "complete"}
and return before step 2. Zero API cost for scope-gated queries.
```

The sync `/api/query` endpoint uses `PolicyAgent.run()` which adds an
Assess-Decide-Act loop between steps 4 and 7 (see Known Limitations).

## Retrieval Pipeline

21 documents → 346 paragraph-level chunks in ChromaDB.

```
Query → detect_audience()           — grad/undergrad/none from keywords
      → retrieve_policy_chunks()    — OpenAI text-embedding-3-small → Chroma L2 (2x top_k)
                                      where-filter: applies_to in [audience, "both"]
      → _bm25_search()             — rank-bm25 whitespace tokenizer (2x top_k, UNFILTERED)
      → _reciprocal_rank_fusion()   — RRF merge, k=60
      → _detect_boosted_titles()    — colloquial map (88 entries) + keyword overlap
      → _boost_by_source_title()    — 0.30 L2 distance bonus for matching sources
      → group_chunks_by_source()    — cluster by source_id for coherent context
```

Two-round refinement: if best L2 distance > 1.05, a context-aware
prompt tells the model what was retrieved and asks for a vocabulary-
corrected rewrite. If the rewrite improves distance, those chunks
replace the originals.

### Chunk Metadata

Each chunk in Chroma carries 7 metadata fields:

| Field | Example | Purpose |
|---|---|---|
| `source_id` | `grading-ug` | Dedup key, grouping |
| `title` | `Grading (Undergraduate)` | Citation, source-title boosting |
| `official_url` | `https://provost.charlotte.edu/...` | Deep links in UI |
| `section` | `Grade Point Average` | Citation, context header |
| `page_or_anchor` | `#grade-point-average` | URL fragment for deep links |
| `applies_to` | `undergraduate` / `graduate` / `both` | Audience filtering |
| `policy_type` | `grading` / `enrollment` / `standing` / `graduation` / `conduct` / `transfer` / `calendar` | Topic classification |

### PolicyAgent Assess-Decide-Act Loop (sync only)

After retrieval, `PolicyAgent.run()` assesses quality:

```
best_distance (real L2, BM25 sentinels excluded)
  < 0.85  → HIGH   → standard generation
  < 1.05  → GOOD   → generation + hedging addendum
  >= 1.05 → LOW    → context-aware query refinement
                      → if improved: re-assess and generate
                      → if not improved: graduated partial answer
```

## Module Responsibilities

| Module | Responsibility |
|--------|---------------|
| `api/main.py` | FastAPI app: health, query, stream, upload, feedback, analytics, static files |
| `api/models.py` | Pydantic request/response models (QueryRequest, QueryResponse, CitationItem) |
| `api/sessions.py` | Thread-safe LRU upload session manager (20 sessions, 1h TTL) |
| `src/pipeline/answer.py` | Six-phase pipeline orchestrator: `answer()` (sync) and `stream()` (SSE) |
| `src/pipeline/scope.py` | Scope gate: regex layer + optional LLM yes/no layer |
| `src/pipeline/generate.py` | Streaming generation, citation building, follow-up suggestions |
| `src/pipeline_helpers.py` | Shared helpers: tool parsing, retrieval orchestration, message building |
| `src/retrieval.py` | Dense + BM25 + RRF hybrid retrieval, audience detection |
| `src/ingest.py` | CSV registry → documents → paragraph chunks → embeddings → ChromaDB |
| `src/constants.py` | All thresholds, model names, colloquial source map (88 entries) |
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

- `frontend/index.html` — shell with ARIA roles, mode toggle, 8 topic cards
- `frontend/style.css` — design system: Inter font, UNC Charlotte green (#00703C)
- `frontend/app.js` — state machine, SSE via fetch+ReadableStream, marked.js+DOMPurify
- `frontend/vendor/` — marked.min.js, purify.min.js (vendored, no CDN)
- `frontend/fonts/` — Inter woff2 weights 400/500/600/700 (local, no CDN)

UI components: source chips (deep-linked to official URLs), expandable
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

`golden-tests.yml` and `ragas.yml` have not run in this repository: GitHub showed
0 runs of both on 18 December 2026. Both need API keys. GitHub skips them until the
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
| Colloquial map entries | 88 |

## Known Limitations

1. **Streaming skips the assess loop.** `PolicyAgent.stream()` delegates
   directly to `run_pipeline_streaming()`, which does not run the
   Assess-Decide-Act quality assessment. The sync `/api/query` endpoint
   gets graduated confidence; streaming does not.

2. **Confidence divergence.** Streaming responses do not include a
   server-computed `confidence` field. The frontend computes confidence
   client-side via `distanceToConfidence()` in app.js using a simpler
   distance-threshold algorithm that does not consider source diversity.
   The sync endpoint uses the agent's `_assess_retrieval()`.

3. **BM25 not filtered by audience.** `detect_audience()` produces a
   Chroma where-filter applied to the dense retrieval path only. BM25
   searches the full 346-chunk corpus regardless of audience signal.
   RRF merge may surface audience-mismatched chunks from BM25.

4. **No client-side request timeout enforcement.** API clients use
   configured timeouts (60s Anthropic, 30s OpenAI) but the SSE
   producer thread has no hard deadline. The frontend's 60s abort
   timer is the ultimate safety net.

5. **Streaming skips source-diversity confidence.** The frontend's
   `distanceToConfidence()` uses a simple distance threshold and
   does not consider source diversity across chunks. The sync assess
   loop accounts for source count; the streaming path does not.
