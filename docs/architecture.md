# Architecture

**Last updated:** 2026-04-09 (corpus expansion to 21 docs, audience filtering, Streamlit removal)

## Data Flow

```
User question → app.py → PolicyAgent.stream()
  → run_pipeline_streaming()
    → check_scope_gate()         — keyword/regex + optional LLM context check
    → make_tool_selection_call() — forces tool use via Anthropic API
    → parse_tool_response()      — extract tool_use block
    → retrieve_chunks_for_query()— vector search + two-round refinement
    → build_answer_messages()    — format context as tool_result
    → client.messages.stream()   — streaming answer generation
  → app.py renders tokens + citations + suggestions
```

Early-exit paths (greeting, refusal, not-found, clarification) short-circuit
before retrieval and return immediately without any API cost beyond the
scope gate.

## Module Responsibilities

| Module | Lines | Responsibility |
|--------|------:|---------------|
| `api/main.py` | 787 | FastAPI app: health, query, stream, upload, feedback endpoints |
| `api/models.py` | 202 | Pydantic request/response models |
| `api/sessions.py` | 186 | Thread-safe LRU upload session manager |
| `src/agent.py` | 440 | PolicyAgent: Assess-Decide-Act loop (sync run + streaming passthrough) |
| `src/answer_pipeline.py` | 876 | Scope classification, pipeline orchestration, answer generation |
| `src/pipeline_helpers.py` | 553 | Shared helpers: scope gate, tool parsing, retrieval, message building |
| `src/retrieval.py` | 360 | Hybrid BM25+dense retrieval with RRF, audience filtering |
| `src/ingest.py` | 372 | Source text → paragraph chunks → embeddings → ChromaDB index |
| `src/pdf_utils.py` | 199 | Upload PDF validation, text extraction, ephemeral collection |
| `src/constants.py` | 290 | All named constants, thresholds, colloquial source map |
| `src/exceptions.py` | 21 | Custom exception hierarchy (auth, service, retrieval errors) |
| `src/clients.py` | 27 | Singleton API clients via `lru_cache` |
| `src/logging_config.py` | 42 | Centralized logging setup |
| `src/tool_schema.py` | 68 | Anthropic tool definition: `retrieve_policy_chunks` |

## Key Design Decisions

### 1. Forced tool calling
The first API call uses `tool_choice={"type": "any"}`, forcing the model
to call either `retrieve_policy_chunks` or `clarify_question`. The model
cannot answer from memory — every answerable question goes through
vector retrieval first. This eliminates hallucinated answers.

### 2. Two-round retrieval
If the best chunk's L2 distance exceeds `WEAK_RETRIEVAL_THRESHOLD` (1.05),
a second lightweight API call reformulates the search query, and retrieval
runs again. The better result set is used. This catches vocabulary
mismatches between user phrasing and corpus terminology.

### 3. Citations from chunk metadata
Citations are built deterministically from chunk metadata fields
(`source_title`, `section`, `page_or_anchor`) via `_build_citations()`.
The model's text output is never parsed for citation strings. This makes
citation lists structurally guaranteed to be non-empty for answered
questions and empty for not-found/refusal responses.

### 4. Two-layer scope gate
- **Layer 1 (deterministic):** Keyword substring matching and word-boundary
  regex. Zero API cost. Catches immigration, financial aid, housing,
  billing, medical, generic upload queries, and known not-found topics.
- **Layer 2 (LLM-assisted):** Only fires when Layer 1 produces an
  ambiguous match (e.g., "grants" in an academic probation conversation)
  AND conversation history exists. Uses a 10-token yes/no API call.
  Fails open — if the check errors, the question proceeds to retrieval.

### 5. Streaming with fallback cascade
The primary path uses `client.messages.stream()` for token-by-token
delivery. If streaming fails before any UI is rendered, it falls back
to `run_pipeline()` (non-streaming). If that also fails, a static
not-found message is returned. The UI never crashes.

### 6. Singleton clients and cached system prompt
API clients (`anthropic.Anthropic()`, `openai.OpenAI()`) are constructed
once per process via `lru_cache(maxsize=1)` in `src/clients.py`. The
system prompt is read from disk once and cached similarly. This eliminates
~6 client constructions per request.

## Error Handling

Custom exception hierarchy in `src/exceptions.py`:
- `APIAuthenticationError` — surfaces as user-facing error in app.py
  (not silently swallowed as "Not Found")
- `APIServiceError` — rate limit, timeout, server errors → user warning
- `RetrievalError` — vector store failures

All remaining broad `except Exception` catches have `as e` and a
comment justifying why the broad catch is intentional (e.g., PyMuPDF
raises various internal errors for corrupt PDFs).

## Security

See `docs/security_audit.md` for the full audit and red team results.
Key safeguards:
- Input validation: 500-char limit, sanitized before scope check prompt
- Upload size limit: 20MB
- Bounded embedding cache: 500 entries with LRU eviction
- Session rate limiting: 2-second minimum between queries
- API key validation at startup: missing keys halt the app immediately

## Testing

100 unit tests in `tests/` with fully mocked API clients — no live calls.
7 integration test suites in `eval/` covering regression, multi-turn,
retrieval quality, RAGAS faithfulness/context precision, and load testing.

Run unit tests:
```bash
python -m pytest tests/ -v
```
