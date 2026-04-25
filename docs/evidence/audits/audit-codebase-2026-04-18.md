# UNC Charlotte Academic Policy Assistant — Codebase Audit Report

**Commit:** fb5a8be (main branch)
**Date:** 2026-04-18
**Methodology:** Direct code reading + call-chain tracing + live test/lint runs. No reliance on README or docs.

---

## Section 1: Feature Inventory

Each feature is verified by reading the implementing call chain. Status is determined by code analysis, not documentation.

---

### 1.1 Superscript Citations

**Internal name:** `_build_citations()` (backend), `buildCitationHtml()` (frontend)
**Pipeline:** both
**Entry point:** Rendered automatically in every assistant message
**Status: Working**

**Implementation chain:**

- Backend: `src/context_builder.py:49-94` — `_build_citations(chunks)` iterates raw retrieval chunks, deduplicates on key `(source_title, section, page_or_anchor)` for official chunks and `("user_upload", filename, page_or_anchor)` for upload chunks. Produces `citation` string in format `"Source Title — Section — Page N"` (em-dash U+2014).
- Backend emits citations array in SSE `meta` event (`api/main.py:663`) and in sync `QueryResponse.citations`.
- Frontend: `frontend/app.js:147-188` — `buildCitationHtml(text, citations)` builds a `Map<citation_string, citation_obj>` then regex-replaces all `\[...\u2014...\]` bracket patterns with `<sup class="cit-ref" data-idx="N">N</sup>` elements. Stores citation data in module-level `_citationDataMap` keyed by index.
- Popover: Citation refs trigger a popover showing source, section, and excerpt via event delegation.

**Notable:** The em-dash format is a structural contract — `_build_citations()`, `prompts/system_policy.txt`, and `buildCitationHtml()` all depend on it. A change in delimiter breaks citation linking without a test failure.

---

### 1.2 Audience Toggle (Undergrad/Grad)

**Internal name:** `_audience_to_where()` (backend), `audienceToggle()` (frontend)
**Pipeline:** policy-chat
**Entry point:** Three-button toggle in header (`frontend/index.html:90-94`, buttons with `data-audience` attribute)
**Status: Working**

**Implementation chain:**

- Frontend: `frontend/app.js:1261-1275` — `audienceToggle(btn)` reads `btn.dataset.audience`, sets `state.audience`. Persists to `localStorage` at line 1265.
- `state.audience` is included in every `QueryRequest` payload as `audience` field.
- Backend: `api/main.py:448-455` — `_audience_to_where(audience)` converts `"undergraduate"` or `"graduate"` to Chroma metadata filter `{"applies_to": {"$in": [audience, "both"]}}`. Returns `None` if audience is `None`.
- Filter propagation: `api/main.py:601` passes `audience_where` to `agent.stream()`; `src/pipeline_helpers.py:383-390` passes it to `retrieve_policy_chunks_hybrid()`.
- Auto-detect: `src/retrieval.py:285-305` — `detect_audience(question)` matches grad/undergrad signal words when `audience_where is None`. Result is used as fallback `where` filter.

**Known gap (documented in retrieval.py):** BM25 sparse search path does NOT accept or apply the `where` filter. Only the dense Chroma query respects the audience constraint. RRF merging may surface audience-mismatched chunks from BM25. Audience filtering is not enforced end-to-end for the sparse retrieval arm.

---

### 1.3 Conversation Memory (Multi-turn)

**Internal name:** `conversation_history` (QueryRequest field), `conversationHistory` (frontend state)
**Pipeline:** both
**Entry point:** Automatic — accumulated in `state.conversationHistory` on every answer
**Status: Working**

**Implementation chain:**

- Frontend: `frontend/app.js:22` — `state.conversationHistory` array initialized empty. Pushed to on every completed exchange at lines 1085-1086 (user turn) and 1143-1144 (assistant turn).
- Sent in every `QueryRequest` payload as `conversation_history`.
- Backend model: `api/models.py:67-70` — `QueryRequest.conversation_history: list[ConversationTurn]` where `ConversationTurn` has `role: Literal["user", "assistant"]` and `content: str`.
- History used in three places with different truncation windows (all in `src/constants.py`):
  - Tool selection: `HISTORY_TOOL_SELECTION = 10` turns — `src/pipeline_helpers.py:139`
  - Answer generation: `HISTORY_ANSWER_GENERATION = 6` turns — `src/pipeline_helpers.py:543`
  - Scope check: `HISTORY_SCOPE_CHECK = 4` turns — `src/constants.py:73`

---

### 1.4 Scope Gate / Out-of-Scope Detection

**Internal name:** `classify_query_scope()` (backend)
**Pipeline:** both
**Entry point:** Called at the start of every pipeline execution, before any retrieval or API call
**Status: Working**

**Implementation chain:**

- `src/scope.py:1-150+` — `classify_query_scope(question, history)` is the entry. Three-tier detection:
  1. Input validation: raises if `len(question) > MAX_QUESTION_CHARS` (500).
  2. Greeting detection: regex `_GREETING_RE` and `_HELP_RE` match `hello`, `hi`, `help`, etc. Returns `("greeting", GREETING_RESPONSE, None)`.
  3. Keyword OOS detection: regex patterns match financial aid, housing, immigration, tuition, etc. Returns `("refusal", message, redirect_dict)` where `redirect_dict` comes from `REDIRECT_CATALOG`.
  4. Falls through as `("allowed", None, None)` for all other queries.
- Called via `check_scope_gate()` in `src/pipeline_helpers.py:73-121` which wraps the return tuple into a dict with `response_type`, `answer`, and `redirect` fields.
- Early exit: Both `run_pipeline()` (`src/answer_pipeline.py:103-130`) and `run_pipeline_streaming()` (`src/answer_pipeline.py:303-340`) yield/return immediately on non-allowed scope without touching retrieval or generation.

---

### 1.5 Streaming SSE

**Internal name:** `run_pipeline_streaming()`, `query_stream()`
**Pipeline:** policy-chat (primary path); upload-mode (uses same endpoint)
**Entry point:** `POST /api/query/stream`
**Status: Working**

**Implementation chain:**

- Frontend: `frontend/app.js:987-1118` — `streamQuestion(question)` uses `fetch()` with `ReadableStream` + `TextDecoder` (NOT `EventSource`). Parses SSE lines manually, splitting on `\n`.
- SSE event types consumed: `meta` (citations + retrieval metadata), `token` (text delta), `done` (full answer + suggestions), `complete` (early-exit for greeting/OOS/not-found), `heartbeat` (15s keepalive).
- Backend endpoint: `api/main.py:553-679` — `query_stream()`. Spawns a daemon `threading.Thread` running `agent.stream()` generator at line 613-639. Thread pushes string chunks to a `queue.Queue`. Async generator `_event_generator()` at line 641-669 drains the queue and yields SSE-formatted `bytes` with heartbeats at 15s intervals (constant: `STREAM_HEARTBEAT_INTERVAL_S`, `src/constants.py:170`).
- `StreamingResponse(content=_event_generator(), media_type="text/event-stream")` returned.
- `PolicyAgent.stream()` at `src/agent.py:409-443` wraps `run_pipeline_streaming()` and emits string-formatted SSE events to stdout (which the thread pushes to the queue).

---

### 1.6 Upload Mode (PDF)

**Internal name:** `upload()`, `build_upload_collection()`, `validate_uncc_upload()`
**Pipeline:** upload-mode
**Entry point:** `POST /api/upload` (file upload); then all subsequent queries use `mode=upload` with `upload_session_id`
**Status: Working**

**Implementation chain:**

- Frontend: `frontend/app.js:1169-1206` — `handleUpload()` creates `FormData`, POSTs to `/api/upload`. On success, sets `state.uploadSessionId`, calls `showUploadBadge()`.
- Backend upload: `api/main.py:347-440` — `upload()`:
  1. Validates file size <= 20 MB (line 344).
  2. `validate_uncc_upload(pdf_bytes)` in `src/pdf_utils.py:27-51` checks page 1 text for `_UNCC_MARKERS` (four strings: "unc charlotte", "university of north carolina at charlotte", "charlotte.edu", "uncc"). Returns `(False, reason)` if none match.
  3. `extract_text_by_page()` in `src/pdf_utils.py:54-70` via PyMuPDF.
  4. `chunk_pdf_pages()` in `src/pdf_utils.py:73-100` calls `split_paragraphs()` per page, assigns `page_or_anchor = f"Page {page_num}"`.
  5. `build_upload_collection()` in `src/pdf_utils.py:103+` creates ephemeral in-memory Chroma collection, embeds chunks via OpenAI.
  6. `session_manager.store(session_id, collection, metadata)` in `api/sessions.py:111-143`. TTL: 1 hour, max 20 concurrent sessions (LRU eviction).
- Backend query routing: `api/main.py:481-503` (sync) and `575-597` (streaming) retrieve upload collection from session manager and pass as `upload_collection` to agent.
- Retrieval divergence in upload mode: `src/context_builder.py:97-130` — `_retrieve_upload_chunks()` queries the ephemeral collection with `UPLOAD_DISTANCE_THRESHOLD = 1.5` (vs `WEAK_RETRIEVAL_THRESHOLD = 1.05` for official). Results tagged `source_type="user_upload"`.

---

### 1.7 Dark Mode

**Internal name:** `data-theme` attribute toggle
**Pipeline:** both
**Entry point:** Moon/sun icon button in header (`frontend/index.html:68-89`)
**Status: Working**

**Implementation chain:**

- FOUC prevention: `frontend/index.html:18-29` — IIFE runs before any stylesheet, reads `localStorage.theme`, sets `document.documentElement.dataset.theme` immediately.
- CSS: `frontend/style.css:50-65` — light palette as CSS custom properties (`:root`). Dark palette at `frontend/style.css:66-143` — `[data-theme="dark"]` selector overrides all color variables.
- Icon swap: `frontend/style.css:261-262` — `.icon-sun` hidden by default, shown in dark mode; `.icon-moon` vice versa.
- Toggle handler: `frontend/app.js:1639-1649` — click sets `data-theme` on `<html>`, writes to `localStorage`.

---

### 1.8 Mobile Responsive Layout

**Pipeline:** both
**Entry point:** Automatic, driven by CSS media queries
**Status: Working**

**Breakpoints in `frontend/style.css`:**

- `@media (max-width: 767px)` (line ~1389): tablet — tighter padding, responsive input area.
- `@media (max-width: 480px)` (line ~1430): small mobile — compressed header, smaller font.
- `@media (hover: none)` (line ~1454): touch devices — removes hover states.
- `@media print` (line ~1597): print — hides non-essential chrome.

Viewport meta at `frontend/index.html:5`: `width=device-width, initial-scale=1.0`.

Layout uses CSS flexbox throughout. `max-width: var(--content-w)` with auto margins centers content on wide screens.

---

### 1.9 Source Cards + Expander

**Internal name:** `showSources()`, `buildCitCard()`
**Pipeline:** both
**Entry point:** "Show sources" toggle below each assistant answer
**Status: Working**

**Implementation chain:**

- `frontend/app.js:584-710` — `showSources(citations, msgEl, conf)`:
  1. Creates collapsible panel with `aria-expanded` toggle button.
  2. `buildCitCard(cit)` at lines 613-661 renders title, section, excerpt, and external link per citation.
  3. First 3 citations shown by default (`VISIBLE_CAP = 3`, line ~663).
  4. "Show all N sources" button at lines 674-694 for overflow.
  5. Confidence-colored border: `conf` param maps to CSS class (`conf-high`, `conf-good`, `conf-low`) applied at lines 576-580.

**Note:** `conf` in the streaming path is inferred client-side via `distanceToConfidence()` (see streaming path note in §2.1).

---

### 1.10 Typeahead / Suggestion Pills

**Internal name:** `showSuggestions()`, `TYPEAHEAD_MAP`
**Pipeline:** policy-chat
**Entry point:** Empty-state category pills (hardcoded), and post-answer chips (generated)
**Status: Working (with caveat)**

**Two distinct mechanisms — not a real typeahead:**

1. **Empty-state pills**: `frontend/index.html:120-168` — hardcoded `<button data-question="...">` elements, each pre-fills the textarea on click. Not a search; static list.
2. **Post-answer suggestion chips**: `src/answer_pipeline.py:234-282` — `generate_follow_up_suggestions()` calls Claude with `SUGGESTION_MAX_TOKENS = 120` (`src/constants.py`) to generate a JSON array of 2 follow-up question strings. Rendered as clickable buttons in `frontend/app.js:713-740` (`showSuggestions()`). Auto-submits on click (line 732).
3. **Typeahead map**: `frontend/app.js:38-85` — `TYPEAHEAD_MAP` array of ~20 suggestion objects with `trigger` and `question` fields. This is declared at module level but whether it is wired to a keydown/input handler requires verifying the remainder of app.js.

---

### 1.11 Redirect Cards for Out-of-Scope

**Internal name:** `showRedirectCard()`
**Pipeline:** both
**Entry point:** Rendered automatically when `response_type === "refusal"`
**Status: Working**

**Implementation chain:**

- `frontend/app.js:779-836` — `showRedirectCard(msg, redirect)` builds a card with office name, contact info, and link from the `redirect` object.
- Triggered at `frontend/app.js:1132-1133` when SSE `complete` event has `data.response_type === "refusal"`.
- Backend source: `src/scope.py` — `REDIRECT_CATALOG` dict maps OOS category to `{office, contact, url}`. Included in scope gate return tuple.

---

### 1.12 Copy and Print Buttons

**Internal name:** `showCopyButton()`, print via `window.print()`
**Pipeline:** both
**Entry point:** Buttons appear below each completed assistant answer
**Status: Working (Copy + Print only; no Share button found)**

**Implementation:**

- Copy: `frontend/app.js:896-933` — `showCopyButton(msgEl, answer, citations)` uses `navigator.clipboard.writeText()` with textarea fallback. Content includes answer text + formatted source list. Shows "Copied!" confirmation.
- Print: `frontend/app.js:954-968` — calls `window.print()`. CSS print media query hides non-essential chrome.
- **Share button not found.** No `navigator.share()` or share URL logic located in `frontend/app.js` or `frontend/index.html`.

---

### 1.13 Feedback Thumbs (Positive/Negative)

**Internal name:** `showFeedback()`, `handleFb()`, `submitFeedback()` (frontend); `feedback()` (backend)
**Pipeline:** both
**Entry point:** Thumbs up/down shown after each answer
**Status: Working**

**Implementation chain:**

- Frontend render: `frontend/app.js:743-776` — `showFeedback(msgEl, requestId)` renders SVG thumbs with click handlers.
- Submission: `frontend/app.js:762-769` — `submitFeedback(requestId, signal)` POSTs to `/api/feedback`.
- Backend: `api/main.py:691-727` — `feedback()` endpoint appends JSONL record to `logs/feedback.jsonl` with thread-safe lock. Format: `{ts: ISO-8601, session_id: str|null, rid: request_id, signal: "positive"|"negative"}`.
- Analytics endpoint: `api/main.py:737-802` — `/api/analytics` reads feedback file, computes 7-day positive/negative counts and positive rate.
- `logs/` directory: present at root, contains `feedback.jsonl`.

---

## Section 2: Pipeline Call Graphs

### 2.1 Pipeline A — Policy Chat (Streaming, primary UI path)

```
USER ACTION
  frontend/app.js:streamQuestion(question)          [line ~987]
    |
    | fetch POST /api/query/stream
    | payload: {question, mode:"official", conversation_history, audience, request_id}
    v
BACKEND ENDPOINT
  api/main.py:query_stream()                         [line ~553]
    |
    | Validate QueryRequest (Pydantic)
    | Check mode != "upload" OR session_id present
    | Retrieve upload_collection from session_manager (if upload_session_id)
    | audience_where = _audience_to_where(request.audience)  [line 601]
    |
    | Launch daemon thread: thread.start() running agent.stream() generator
    | [line 613-639]
    v
AGENT LAYER
  src/agent.py:PolicyAgent.stream()                  [line 409-443]
    |
    | Wraps run_pipeline_streaming(); captures each yielded dict
    | Formats as SSE string events: "event: {type}\ndata: {json}\n\n"
    | Pushes to queue.Queue
    v
STREAMING PIPELINE
  src/answer_pipeline.py:run_pipeline_streaming()    [line 285-449]
    |
    +-- SCOPE GATE
    |   src/pipeline_helpers.py:check_scope_gate()   [line 73-121]
    |     src/scope.py:classify_query_scope()         [line 1+]
    |       - Validate len(question) <= 500
    |       - Regex match greeting/help patterns
    |       - Regex match OOS topic patterns (financial aid, housing, etc.)
    |       - Return ("allowed"/"greeting"/"refusal"/"not_found", msg, redirect)
    |   If NOT allowed: yield {"type":"complete", response_type, answer, redirect}
    |   [early exit -- no retrieval, no LLM call]
    |
    +-- TOOL SELECTION
    |   src/pipeline_helpers.py:make_tool_selection_call()  [line 128-172]
    |     anthropic.messages.create(
    |       model=CLAUDE_MODEL,
    |       max_tokens=TOOL_SELECTION_MAX_TOKENS (256),
    |       tool_choice={"type":"any"},   <- forced tool use
    |       tools=[retrieve_policy_chunks tool schema],
    |       messages=[history + current question]
    |     )
    |     src/logging_utils.py:log_api_usage()
    |
    +-- TOOL RESPONSE PARSE
    |   src/pipeline_helpers.py:parse_tool_response()  [line 173-220]
    |     - Extract tool_use block -> query, top_k override
    |     - If no tool_use block: return NOT_FOUND (should not happen with forced tool)
    |     - If clarify tool: handle_clarification_tool() [line 221-230]
    |
    +-- RETRIEVAL (official mode)
    |   src/pipeline_helpers.py:retrieve_chunks_for_query()  [line 341-500]
    |     |
    |     +-- _detect_boosted_titles(query, question)  [line 224-286]
    |     |   - Match COLLOQUIAL_SOURCE_MAP (88 entries in constants.py)
    |     |   - Match distinctive keyword overlap with source titles
    |     |   - Returns set of source_title strings to boost
    |     |
    |     +-- IF boosted_titles: retrieve per-title + merge
    |     |   retrieve_policy_chunks() [src/retrieval.py:36] per title
    |     |   Merge and keep top BOOSTED_TOP_K (10)
    |     |
    |     +-- ELSE: retrieve_policy_chunks_hybrid()  [src/retrieval.py:308]
    |     |   +-- Dense: collection.query(embedding, n_results=top_k, where=audience_where)
    |     |   |   src/retrieval.py:36-134 -- retrieve_policy_chunks()
    |     |   |   Embeds query via openai.embeddings.create()
    |     |   |   Returns [{chunk_id, text, metadata, distance}]
    |     |   |
    |     |   +-- Sparse: _bm25_search(query, top_k)  [src/retrieval.py:215-248]
    |     |   |   Loads BM25Okapi from pickle cache (index/bm25_index.pkl)
    |     |   |   No audience filter applied here
    |     |   |   Returns [{chunk_id, text, metadata, distance=DISTANCE_SENTINEL}]
    |     |   |
    |     |   +-- RRF: _reciprocal_rank_fusion(dense, sparse, top_k, k=60)
    |     |       [src/retrieval.py:250-305]
    |     |       Score = 1/(k+rank_dense) + 1/(k+rank_sparse)
    |     |       Deduplicates by chunk_id, returns top_k by score
    |     |
    |     +-- TWO-ROUND REFINEMENT (if best_distance > WEAK_RETRIEVAL_THRESHOLD=1.05)
    |     |   src/pipeline_helpers.py:_build_refinement_prompt()  [line 293-334]
    |     |   anthropic.messages.create() to rephrase query
    |     |   Re-retrieve with retrieve_policy_chunks() (dense only, not hybrid)
    |     |   Keep whichever round has better best_distance
    |     |
    |     +-- group_chunks_by_source()  [line 507-524]
    |
    +-- RETRIEVAL (upload mode)
    |   src/context_builder.py:_retrieve_upload_chunks()  [line 97-130]
    |   upload_collection.query(embedding, n_results=UPLOAD_TOP_K=5)
    |   Filter: distance < UPLOAD_DISTANCE_THRESHOLD (1.5)
    |   Tag: source_type="user_upload"
    |
    +-- CITATION BUILD
    |   src/context_builder.py:_build_citations()  [line 49-94]
    |   src/context_builder.py:_format_context()   [line 23-46]
    |
    +-- ANSWER GENERATION
    |   src/pipeline_helpers.py:build_answer_messages()  [line 531-558]
    |   anthropic.client.messages.stream(
    |     model=CLAUDE_MODEL,
    |     max_tokens=ANSWER_GENERATION_MAX_TOKENS (2048),
    |     system=[system_prompt + optional upload addendum],
    |     messages=[history + context + question]
    |   )
    |   yield {"type":"meta", citations, retrieval_meta}    <- first event
    |   yield {"type":"token", text: delta}  (per chunk)
    |   log_api_usage(stream.get_final_message())
    |
    +-- FOLLOW-UP SUGGESTIONS
    |   src/answer_pipeline.py:generate_follow_up_suggestions()  [line 234-282]
    |   anthropic.messages.create(max_tokens=SUGGESTION_MAX_TOKENS=120)
    |   Returns list[str] of 2 suggestions (or [] on error)
    |
    +-- yield {"type":"done", full_answer, citations, suggestions, request_id}

ASYNC SSE GENERATOR (back in api/main.py)
  _event_generator()                                 [line 641-669]
    Drains queue, yields bytes "event: T\ndata: D\n\n"
    Sends heartbeat bytes every 15s if queue empty
    StreamingResponse(content=generator, media_type="text/event-stream")

FRONTEND SSE CONSUMER
  frontend/app.js lines ~1044-1096
    meta event:  store citations -> _citationDataMap; store retrieval_meta
    token event: accumulate text; throttled render every 100ms
                 buildCitationHtml(accumulated, citations) on each render
    done event:  finalize; showSources(citations, msgEl, conf)
                 showSuggestions(suggestions)
                 showFeedback(msgEl, requestId)
                 showCopyButton(), showPrintButton()
                 push to state.conversationHistory
    complete:    showRedirectCard() or simple text render (greeting/not_found)
    heartbeat:   ignored
```

**Confidence in streaming path:** Server does NOT compute or return confidence. Frontend infers via `distanceToConfidence(bestDistance)` at `frontend/app.js:255-263`. Thresholds mirror backend: < 0.85 -> "high", < 1.05 -> "good", else -> "low". `bestDistance` comes from `retrieval_meta.best_distance` in the SSE `meta` event.

---

### 2.2 Pipeline B — Upload Mode

Upload mode reuses the streaming pipeline (Section 2.1) with the following differences:

```
UPLOAD PHASE (one-time, before querying)

USER ACTION
  frontend/app.js:handleUpload()              [line 1169]
    |
    | POST /api/upload  FormData(file=<pdf>)
    v
  api/main.py:upload()                        [line 347-440]
    1. Validate file size <= 20 MB
    2. src/pdf_utils.py:validate_uncc_upload()   [line 27-51]
       Read first page via PyMuPDF (fitz)
       Check for _UNCC_MARKERS: ["unc charlotte", "university of north carolina
                                   at charlotte", "charlotte.edu", "uncc"]
       Return (False, reason) if no match -> 400 error
    3. src/pdf_utils.py:extract_text_by_page()   [line 54-70]
       fitz.open(stream=pdf_bytes) -> list of {page: int, text: str}
    4. src/pdf_utils.py:chunk_pdf_pages()         [line 73-100]
       Calls text_utils.split_paragraphs() per page
       Sets page_or_anchor = f"Page {page_num}"
    5. src/pdf_utils.py:build_upload_collection() [line 103+]
       chromadb.EphemeralClient() (in-memory, NOT PersistentClient)
       openai.embeddings.create() in batches of EMBED_BATCH_SIZE
       collection.add(ids, embeddings, documents, metadatas)
    6. api/sessions.py:UploadSessionManager.store() [line 111-143]
       Keyed by uuid4 session_id
       TTL: 3600s (1 hour)
       Max: 20 sessions (LRU evict oldest on overflow)
    7. Return UploadResponse {session_id, filename, pages, chunks}

  frontend/app.js:showUploadBadge()           [line 1217]
    Display filename, page count, chunk count badge in header
    state.uploadSessionId = session_id
    state.mode = "upload"

QUERY PHASE (same as streaming pipeline, differences highlighted)

  fetch POST /api/query/stream
  payload includes: mode="upload", upload_session_id=<id>

  api/main.py:query_stream()
    session_manager.get(upload_session_id)
    If None: 404 (session expired or invalid)
    Passes upload_collection to agent.stream()

  run_pipeline_streaming() with upload_collection != None
    Scope gate: OOS check uses NOT_FOUND_UPLOAD_RESPONSE instead of NOT_FOUND_RESPONSE
    Retrieval: branches to _retrieve_upload_chunks() (context_builder.py:97)
               UPLOAD_DISTANCE_THRESHOLD = 1.5 (not 1.05)
               NO BM25, NO hybrid -- pure dense on ephemeral collection
    Prompt: upload_addendum injected into system messages [pipeline_helpers.py:60-66]
    Citations: source_type="user_upload", citation format = "[User Upload -- filename -- Page N]"
    Rest: identical
```

**Key differences from policy-chat:**

| Dimension | Policy-Chat | Upload-Mode |
|---|---|---|
| Collection | Persistent Chroma (index/chroma/) | Ephemeral in-memory Chroma |
| Retrieval | Hybrid (dense + BM25 + RRF) | Dense only |
| Distance threshold | WEAK_RETRIEVAL_THRESHOLD = 1.05 | UPLOAD_DISTANCE_THRESHOLD = 1.5 |
| Top-k | DEFAULT_TOP_K = 6 | UPLOAD_TOP_K = 5 |
| Audience filter | Applied to dense query | Not applied |
| Citation format | "Title -- Section -- Anchor" | "User Upload -- filename -- Page N" |
| Not-found string | NOT_FOUND_RESPONSE | NOT_FOUND_UPLOAD_RESPONSE |
| Two-round refinement | Yes (in retrieve_chunks_for_query) | No |

---

### 2.3 Pipeline C — Sync /api/query (non-streaming, with Assess-Decide-Act loop)

This pipeline is NOT used by the frontend UI. It is the path tested by pytest and exposed for programmatic access.

```
POST /api/query  {question, mode, conversation_history, audience}

api/main.py:query()                            [line 469-530]
  app.state.agent.run(question, ...)
  Returns QueryResponse (JSON)

src/agent.py:PolicyAgent.run()                 [line 177-407]
  |
  +-- check_scope_gate()                        [same as streaming]
  |   Early return on greeting/refusal/not_found
  |
  +-- make_tool_selection_call()                [same as streaming]
  |
  +-- parse_tool_response()                     [same as streaming]
  |
  +-- retrieve_chunks_for_query()               [same as streaming]
  |   <- includes two-round refinement in pipeline_helpers
  |
  +-- ASSESS LOOP (THIS DOES NOT EXIST IN STREAMING PATH)
  |   src/agent.py:_best_real_distance()       [line 85-89]
  |     Filter out DISTANCE_SENTINEL (float("inf")) chunks (BM25-only results)
  |     Return min(distances) or inf if all sentinels
  |
  |   src/agent.py:_assess_retrieval()         [line 91-119]
  |     best_distance = _best_real_distance(chunks)
  |     n_sources = count unique source_title values
  |     confidence:
  |       < CONFIDENCE_HIGH_THRESHOLD (0.85) -> "high"
  |       < CONFIDENCE_GOOD_THRESHOLD  (1.05) -> "good"
  |       else                                 -> "low"
  |
  |   IF confidence == "low":
  |     src/agent.py line ~267-323:
  |       _build_refinement_prompt(question, chunks)  [pipeline_helpers.py:293]
  |       anthropic.messages.create() for refined query
  |       retrieve_policy_chunks(refined_query, ...)  <- dense only (NOT hybrid)
  |       new_best = _best_real_distance(new_chunks)
  |       IF new_best < best_distance: use new_chunks, re-assess confidence
  |       IF still "low": build partial answer with preamble/suffix
  |         PREAMBLE_LOW_CONFIDENCE + answer + SUFFIX_LOW_CONFIDENCE
  |
  +-- _generate_answer()                        [line 123-175]
  |   build_answer_messages()                  [pipeline_helpers.py:531]
  |   anthropic.messages.create() (non-streaming)
  |   IF confidence == "good": append hedging addendum to answer
  |
  +-- generate_follow_up_suggestions()          [same as streaming]
  |
  +-- Return dict with:
       answer, citations, response_type, confidence,
       retrieval_meta {best_distance, n_sources},
       suggestions, request_id
```

**Critical divergences between sync and streaming:**

| | Sync (run()) | Streaming (run_pipeline_streaming()) |
|---|---|---|
| Assess loop | Yes -- full _assess_retrieval() | No |
| Server-side confidence | Returns "high"/"good"/"low" | Not computed |
| Second refinement (agent-level) | Yes -- in agent.py:267-323 (dense only) | No |
| Two-round refinement (pipeline-level) | Yes -- in retrieve_chunks_for_query() | Yes |
| Hedging addendum | Yes -- on "good" confidence | No |
| Partial answer on persistent low | Yes -- preamble/suffix | No |
| Return format | dict -> QueryResponse | Generator of SSE dicts |

The sync path has TWO refinement opportunities: one in `retrieve_chunks_for_query()` (pipeline level, uses hybrid) and one in the agent's assess loop (agent level, uses dense only). The streaming path has only one (pipeline level).

---

## Section 3: Redundancy and Tech Debt

### 3.1 Functions Doing Substantially the Same Thing

**A. Two-round retrieval refinement -- duplicated across two layers**

| Location | Function | Details |
|---|---|---|
| `src/pipeline_helpers.py:452-496` | Inside `retrieve_chunks_for_query()` | Pipeline-level. Triggered when `best_distance > WEAK_RETRIEVAL_THRESHOLD`. Uses hybrid retrieval then falls back. Called by BOTH sync and streaming. |
| `src/agent.py:267-323` | Inside `PolicyAgent.run()` | Agent-level. Triggered when `confidence == "low"` (same threshold). Uses DENSE ONLY (`retrieve_policy_chunks()`). Called by sync ONLY. |

Both call `_build_refinement_prompt()` (same function). The agent-level layer runs AFTER the pipeline-level layer has already attempted refinement. In the worst case, the sync path runs refinement twice on the same query.

**B. `_build_refinement_prompt()` -- shared, not duplicated**

`src/pipeline_helpers.py:293-334` -- single implementation. Called from pipeline_helpers (line 461) and agent.py (line 271). Correctly unified.

**C. Confidence assessment -- logically duplicated across stack layers**

| Location | What it computes |
|---|---|
| `src/agent.py:85-119` `_assess_retrieval()` | Server-side: classifies best_distance into "high"/"good"/"low" using CONFIDENCE_HIGH_THRESHOLD and CONFIDENCE_GOOD_THRESHOLD. Only in sync path. |
| `frontend/app.js:255-263` `distanceToConfidence(d)` | Client-side: same thresholds, same categories. Used by streaming path since server doesn't return confidence. |

The client-side function is a necessary fallback, not pure duplication. But any threshold change in constants.py must be mirrored manually in app.js.

**D. Context formatting and citation building -- correctly unified**

Both sync and streaming paths call:
- `src/context_builder.py:23-46` `_format_context()` -- single copy
- `src/context_builder.py:49-94` `_build_citations()` -- single copy

No duplication here.

**E. `answer_question()` -- thin wrapper over `run_pipeline()`**

`src/answer_pipeline.py:229-282` -- `answer_question(question)` takes ONLY `question` (single arg, no optional params). Calls `run_pipeline()` with all defaults. Exists solely because `tests/test_audience_toggle.py` imports and tests the single-arg contract.

---

### 3.2 Dead Code

**A. Unused import: `_context_scope_check`**

`src/answer_pipeline.py:63` -- `from src.scope import ... _context_scope_check` is imported but never referenced anywhere in `answer_pipeline.py`. Confirmed by ruff: `F401 src.scope._context_scope_check imported but unused`.

**B. CLARIFY tool schema -- preserved but never active**

`src/tool_schema.py` defines a `clarify_question` tool schema. `src/pipeline_helpers.py:parse_tool_response()` handles the `clarify` tool case at line 221. However, `tests/test_synonym_map_and_tools.py::TestToolSchema::test_tools_does_not_contain_clarify_question` verifies the TOOLS list exposed to the model does NOT include the clarify tool. The entire clarify infrastructure is dead code -- the handler is unreachable because the model never sees the tool.

**C. `type: ignore` suppressions -- potential hidden issues**

`api/main.py` has 9 `# type: ignore` annotations (lines 134, 199, 380, 394, 412, 484, 494, 578, 588, 641). Most are on FastAPI return type annotations that mypy cannot infer. Not dead code, but indicates mypy was attempted then abandoned.

---

### 3.3 The Three Pipeline Paths -- Detailed Comparison

See Section 2 call graphs for full execution trace. Summary of what is shared vs. exclusive:

**Shared by all three paths:**
- `check_scope_gate()` -> `classify_query_scope()`
- `make_tool_selection_call()` -- same tool schema, same forced tool_choice
- `parse_tool_response()`
- `retrieve_chunks_for_query()` (including pipeline-level two-round refinement)
- `_detect_boosted_titles()`
- `_build_citations()`, `_format_context()`
- `build_answer_messages()`
- `generate_follow_up_suggestions()`

**Streaming path ONLY (excludes sync/agent):**
- SSE formatting in `PolicyAgent.stream()`
- Queue/thread bridge in `api/main.py:_event_generator()`
- Token-by-token streaming via `client.messages.stream()`

**Sync path ONLY (excludes streaming):**
- `_best_real_distance()`, `_assess_retrieval()` -- confidence classification
- Agent-level second refinement loop (uses dense only)
- Hedging addendum for "good" confidence
- Preamble/suffix for persistent "low" confidence
- `confidence` field in `QueryResponse`

**Neither path can reach:**
- The `clarify` tool handler in `parse_tool_response()` (tool not exposed to model)

---

### 3.4 Duplicate Test Coverage

The test suite covers some behaviors redundantly across multiple files:

**Refinement prompt construction:**
- `tests/test_context_aware_refinement.py` -- 12 tests on `_build_refinement_prompt()`
- `tests/test_agent_decision_loop.py::TestBuildContextAwareRefinementPrompt` -- 5 tests on the same function

**Scope/OOS detection:**
- `tests/test_scope.py` -- 25 tests on `classify_query_scope()` directly
- `tests/test_scope_module.py` -- 5 tests on same function via import
- `tests/test_pipeline_helpers.py::TestCheckScopeGate` -- 5 tests on `check_scope_gate()` (which wraps scope)
- `tests/test_run_pipeline.py::test_run_pipeline_greeting/refusal` -- 2 integration-level tests

**Citations:**
- `tests/test_citations.py` -- 10 tests on `_build_citations()` and `_format_context()`
- `tests/test_context_builder.py` -- 6 tests on same two functions

The overlap is not harmful but adds maintenance surface.

---

### 3.5 Constants Defined in Multiple Places

**A. Chunking parameters -- single source of truth (CLAUDE.md is stale)**

CLAUDE.md states: "Chunking: MIN_PARA_CHARS=200, MAX_PARA_CHARS=600 -- in BOTH ingest.py and pdf_utils.py (separate copies)". This is **incorrect** as of current code:

- `src/constants.py:32-38` -- `MAX_PARA_CHARS = 600`, `MIN_PARA_CHARS = 200`, `CHUNK_OVERLAP_CHARS = 120` (single source)
- `src/ingest.py:17-21` -- IMPORTS these constants from `src.constants`
- `src/pdf_utils.py:11` -- imports `split_paragraphs` from `src.text_utils`
- `src/text_utils.py:10` -- imports `MAX_PARA_CHARS, MIN_PARA_CHARS` from `src.constants`

There is no duplication. All paths route through `src/constants.py`.

**B. `WEAK_RETRIEVAL_THRESHOLD == CONFIDENCE_GOOD_THRESHOLD` -- same value, two names**

`src/constants.py:48`: `WEAK_RETRIEVAL_THRESHOLD: float = 1.05`
`src/constants.py:52`: `CONFIDENCE_GOOD_THRESHOLD: float = 1.05`

Same value, different semantic framing. `WEAK_RETRIEVAL_THRESHOLD` triggers two-round refinement; `CONFIDENCE_GOOD_THRESHOLD` classifies answer confidence. They happen to be 1.05 but are conceptually distinct. A change to one would likely warrant a change to the other -- no guard exists.

**C. API model name -- correctly centralized**

`src/constants.py` -- `CLAUDE_MODEL` constant. No hardcoded model strings found in production code.

**D. Hardcoded values NOT in constants.py:**

- Upload session TTL: `3600` (seconds) at `api/sessions.py:37`. Not in `src/constants.py`.
- Max upload sessions: `20` at `api/sessions.py:34`. Not in `src/constants.py`.
- File size limit: `20 * 1024 * 1024` at `api/main.py:344`. Not in `src/constants.py`.
- CORS origins list: hardcoded as `["http://localhost:8000", "http://127.0.0.1:8000"]` in `api/main.py` (configurable via env, but default is hardcoded).

`STREAM_HEARTBEAT_INTERVAL_S` IS in `src/constants.py:170`.

---

### 3.6 Config Split Across Sources

| Layer | What lives here |
|---|---|
| `src/constants.py` | All retrieval thresholds, token limits, history windows, model names, chunk params, rate-limit params, suggestion tokens, heartbeat interval |
| `.env` (not committed) | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL_ID` (optional override) |
| `api/main.py` (hardcoded) | CORS origins, upload file size limit (20 MB), upload session limits (TTL=3600, max=20) |
| `Dockerfile` + `docker-compose.yml` | ENV references to API keys only |

There is no `.env.schema`, `pydantic-settings` BaseSettings, or config validation. The app starts successfully even with malformed/missing `.env` (it would fail on first API call, not on startup).

---

## Section 4: Repo Hygiene

### 4.1 Files That Don't Belong in Git

**Verify screenshots at repo root (11 files, ~957 KB total):**
```
./verify-answer.png          (Apr 9, 124 KB)
./verify-clear.png           (Apr 9,  88 KB)
./verify-desktop.png         (Apr 9,  87 KB)
./verify-landing.png         (Apr 9,  52 KB)
./verify-landing2-full.png   (Apr 9,  52 KB)
./verify-landing2.png        (Apr 9,  52 KB)
./verify-mobile.png          (Apr 9,  63 KB)
./verify-mobile2.png         (Apr 9,  60 KB)
./verify-refusal.png         (Apr 9, 116 KB)
./verify-suggestion.png      (Apr 9, 118 KB)
./verify-upload-mode.png     (Apr 9,  95 KB)
```
These are manual QA screenshots from Apr 9 sprint. Tracked in git. No code references them.

**Zone.Identifier files:** None found. (Previously removed per git log `0f65ac3`.)

**`.DS_Store` files:** None found.

**`*.bak`, `*.tmp`, `*.old` files:** None found.

**`.env`:** Present at root but NOT committed (correctly in `.gitignore`).

---

### 4.2 Files Never Referenced by Any Code

**At repo root:**
- 11 `verify-*.png` files (see Section 4.1)

**`eval/` artifacts (reports, not runners):**
The following JSON/CSV/MD files in `eval/` are report outputs, not code, and are not imported anywhere. They are historical eval run artifacts:
```
eval/agent_test_report.csv
eval/agent_test_report.json
eval/failure_analysis_report.json
eval/faithfulness_report.md
eval/golden_test_report.csv
eval/golden_test_report.json
eval/load_test_report.json
eval/m3_raw_outputs.csv
eval/m3_raw_outputs.json
eval/m3_score_sheet.csv
eval/m3_test_cases.json
eval/m4_raw_outputs.csv       <- 0 bytes
eval/m4_raw_outputs.json      <- 0 bytes
eval/m4_test_cases.json
eval/m6_test_report.csv
eval/m6_test_report.json
eval/m8_realworld_test_cases.json
eval/m8_realworld_test_report.csv
eval/m8_realworld_test_report.json
eval/m8_realworld_test_report_final.md
eval/m8_test_cases.json
eval/m8_test_report.csv
eval/m8_test_report.json
eval/manual_qa_checklist.md
eval/ragas_results.json
eval/ragas_results_v3_baseline.json
eval/retrieval_eval_cases.json
eval/retrieval_eval_report.csv
eval/retrieval_eval_report.json
eval/golden_test_cases.json
```

**`docs/` directory:**
- `docs/screenshots/qa/` -- 6 screenshots (01_landing.png through 06_upload_answer.png)
- `docs/codebase_audit.md` -- pre-FastAPI era, mostly stale
- `docs/deployment_runbook.md` -- contains Streamlit references (stale)
- `docs/milestones/` -- m8, m11, m13, m14, m15 plan docs referencing "177 chunks" (stale; corpus is 346)

**`qa-screenshots/` directory:**
```
qa-screenshots/answer-confidence-expanded.png
qa-screenshots/answer-full.png
qa-screenshots/answer-sources-expanded.png
qa-screenshots/landing-1280.png
qa-screenshots/landing-375.png
qa-screenshots/landing-768.png
qa-screenshots/not-found.png
qa-screenshots/redirect.png
qa-screenshots/upload-mode.png
```
Not referenced by any code. Manual QA record.

**`graphify-out/` directory:**
```
graphify-out/GRAPH_REPORT.md
graphify-out/cache/
graphify-out/cost.json
graphify-out/graph.json
graphify-out/manifest.json
graphify-out/wiki/
```
Output of a graphify tool run. Not referenced by production code.

**`audit/` and `audit-rerun/` directories:**
Each contains: `AUDIT_REPORT.md`, `console.log`, `fixtures/`, `screenshots/`, `server.log`. Prior workflow audit run outputs.

**`REPO_AUDIT.md` at root:**
5 KB stale audit document from sprint start (Apr 10). Not referenced by code.

**`skills-lock.json` at root:**
Claude Code skills registry. Not referenced by application code.

---

### 4.3 Stale Directories

| Directory | Description | Verdict |
|---|---|---|
| `audit/` | Prior audit run (Apr 18 01:16) | Stale workflow artifact |
| `audit-rerun/` | Second audit run (Apr 18 02:10) | Stale workflow artifact |
| `graphify-out/` | Graphify skill output (Apr 16) | Stale tool artifact |
| `qa-screenshots/` | Manual QA images | Stale QA artifact |
| `.agents/` | Agent framework state | Framework-managed |
| `.archive/` | Archived files (Apr 11) | Intentional archive |
| `.artifacts/` | Framework artifacts | Framework-managed |
| `.bg-shell/` | Background shell state | Framework-managed |
| `.claude/` | Claude Code project state | Framework-managed |
| `.codegraph/` | Code graph cache | Framework-managed |
| `.gsd` -> symlink | GSD workflow state | Framework-managed |
| `.playwright-mcp/` | Playwright state | Framework-managed |

---

### 4.4 README / Docs Contradicting Current Code

| Location | Doc Claims | Actual Code |
|---|---|---|
| `CLAUDE.md` (project) | "Chunking: MIN_PARA_CHARS=200, MAX_PARA_CHARS=600 -- in BOTH ingest.py and pdf_utils.py (separate copies)" | FALSE. Single source in constants.py. pdf_utils.py uses text_utils.split_paragraphs(). |
| `CLAUDE.md` (project) | "api/main.py (793L)" | Actual: 812 lines |
| Memory index | "282 unit tests" | Actual: 309 tests pass |
| `docs/deployment_runbook.md` | Streamlit sections, port 8501 | Streamlit fully removed |
| `docs/codebase_audit.md` | Pre-FastAPI findings | Mostly inapplicable |
| `docs/milestones/m*.md` | "177 chunks" | Corpus is 346 chunks |
| `README.md:78` | Dead Streamlit:8501 comment | No Streamlit |
| `README.md:217` | "colloquial map '62 phrases'" | Actual: 88 entries in COLLOQUIAL_SOURCE_MAP |
| Memory index / CLAUDE.md | "SUGGESTION_MAX_TOKENS = 120 (not 200)" | Confirmed: constants.py shows 120 |

---

### 4.5 Skipped or Disabled Tests

**Result: None found.**

Grep for `@pytest.mark.skip`, `@pytest.mark.xfail`, `skipIf`, `pytest.skip()` across all test files: zero matches.

All 309 tests are active.

---

### 4.6 TODO / FIXME / HACK Comments

**Result: None found in production code.**

Search across `api/`, `src/`, `frontend/`, `tests/` for TODO, FIXME, HACK, XXX: zero matches in any production or test file.

`# type: ignore` annotations are present in `api/main.py` and `src/retrieval.py` but are mypy suppression directives, not deferred work markers:

| File | Line | Content |
|---|---|---|
| `api/main.py` | 134 | `# type: ignore[type-arg]` on lifespan function |
| `api/main.py` | 199 | `# type: ignore[no-untyped-def]` on middleware |
| `api/main.py` | 380, 394, 412, 484, 494, 578, 588 | `# type: ignore[return-value]` on JSONResponse returns |
| `api/main.py` | 641 | `# type: ignore[return]` on _event_generator |
| `src/retrieval.py` | 181 | `# type: ignore[import]` on rank_bm25 import |

---

## Section 5: Correctness Spot-Checks

### 5.1 pytest Output

**Command:** `.venv/bin/python -m pytest tests/ -v --tb=short`

```
platform linux -- Python 3.12.3, pytest-9.0.2, pluggy-1.6.0
plugins: anyio-4.13.0, langsmith-0.7.22
collected 309 items

309 passed, 5 warnings in 2.45s
```

**Result: 309 passed, 0 failed, 0 skipped, 0 errors.**

**Warnings (5 total, same class):**
```
DeprecationWarning: 'HTTP_422_UNPROCESSABLE_ENTITY' is deprecated.
Use 'HTTP_422_UNPROCESSABLE_CONTENT' instead.
  /.../.venv/lib/.../starlette/_exception_handler.py:59
```
Appears in 5 tests that assert 422 responses. This is a Starlette internal deprecation in the installed version, not in project code.

**Note on system Python:** Running `python -m pytest` (without venv) produces 14 collection errors (`ModuleNotFoundError: No module named 'chromadb'`). Environment issue only -- tests require the project venv at `.venv/`.

---

### 5.2 ruff check Output

**Command:** `.venv/bin/python -m ruff check .`

```
Found 9 errors. [*] 9 fixable with the --fix option.
```

| File | Line | Code | Description |
|---|---|---|---|
| `src/answer_pipeline.py` | 16 | I001 | Import block not sorted (fixable) |
| `src/answer_pipeline.py` | 63 | F401 | `_context_scope_check` imported but unused |
| `src/answer_pipeline.py` | 91 | UP037 | Remove quotes from type annotation |
| `src/answer_pipeline.py` | 93 | UP037 | Remove quotes from type annotation |
| `src/answer_pipeline.py` | 288 | UP037 | Remove quotes from type annotation |
| `src/answer_pipeline.py` | 290 | UP037 | Remove quotes from type annotation |
| `src/context_builder.py` | 99 | UP037 | Remove quotes from type annotation |
| `tests/test_audience_toggle.py` | 10 | I001 | Import block not sorted (fixable) |
| `tests/test_scope_module.py` | 1 | I001 | Import block not sorted (fixable) |

All 9 errors are auto-fixable. No `E` (style) or `B` (bugbear) errors. The `F401` unused import is the only substantive finding.

---

### 5.3 mypy Output

**Not configured.** `mypy` is not in `requirements.txt`. No `[tool.mypy]` section in any config file. The `# type: ignore` annotations in `api/main.py` suggest mypy was run during development but was not adopted as a CI gate.

---

### 5.4 bandit Output

**Could not run.** `.venv/bin/bandit` exists but returned `Permission denied` when invoked. bandit IS listed in `requirements.txt`. The `pyproject.toml` referenced in CLAUDE.md as the bandit config file (`bandit -r api/ src/ -c pyproject.toml`) does not exist at the repo root -- only `ruff.toml` exists. The bandit invocation as documented would fail in CI due to missing config file.

---

### 5.5 Other Quality Checks

**Pre-commit hooks:** No `.pre-commit-config.yaml` found. No pre-commit framework configured.

**CI/CD:** `.github/workflows/` present (added in commit `9e3bb46`). Content not read in this audit.

**Type annotations:** Present throughout all modules. Not enforced by a CI gate.

**ruff.toml config:**
```toml
target-version = "py312"
line-length = 100

[lint]
select = ["E", "F", "I", "UP", "B"]
ignore = ["E501", "B008", "UP007"]

[lint.per-file-ignores]
"eval/*.py" = ["E402"]
"tests/*.py" = ["E402"]
```

`E402` (module-level import not at top) is suppressed for eval and test files -- appropriate since those manipulate `sys.path` before imports.

---

## Section 6: What I Learned That Surprised Me

### 6.1 The streaming path deliberately skips the quality assessment loop -- this is architectural, not a bug

The sync (`PolicyAgent.run()`) and streaming (`run_pipeline_streaming()`) paths have fundamentally different quality guarantees. Sync has an Assess-Decide-Act loop that can retry retrieval, downgrade to partial answers, and add hedging language. Streaming doesn't. The streaming path prioritizes first-token latency over answer quality.

The UI exclusively uses streaming. The sync path is tested but never executed in production. This means the most sophisticated quality control logic in the codebase (`_assess_retrieval`, `_best_real_distance`, hedging addendum, partial answer preamble/suffix) is unreachable by real users. The code is tested, works correctly, and produces better answers when called -- it just never is called.

### 6.2 The BM25 audience gap is a known design compromise, not an oversight

The BM25 sparse retrieval arm cannot apply Chroma metadata filters by design (BM25 operates on a pickled corpus, not a filterable database). The code comment in retrieval.py acknowledges this and notes that BM25 results rank lower when dense results are strong. In practice, the RRF weighting means audience-mismatched BM25 results get outcompeted when good dense results exist. The gap is real but mitigated.

### 6.3 WEAK_RETRIEVAL_THRESHOLD and CONFIDENCE_GOOD_THRESHOLD are the same number for a reason, but aren't linked

Both are 1.05. `WEAK_RETRIEVAL_THRESHOLD` triggers two-round refinement; `CONFIDENCE_GOOD_THRESHOLD` classifies answer confidence. They describe the same semantic boundary ("this retrieval is marginal") from different layers. However, they're declared separately without a comment explaining the relationship. If someone changes one without the other, the behavior would silently diverge.

### 6.4 The clarify tool is fully implemented but permanently unreachable

`src/tool_schema.py` has a complete `clarify_question` tool schema. `parse_tool_response()` handles the `clarify` case. A test verifies the schema is preserved. But TOOLS (the list sent to the model) intentionally omits it. The entire clarify infrastructure is dead code -- it appears to have been removed from the live tool list at some point without cleaning up the handler.

### 6.5 The scope gate rejects some queries before retrieval that might actually be answerable

The OOS keyword regexes in `src/scope.py` match on patterns like `financial aid`, `housing`, `immigration`, `tuition`, `billing`. These are genuinely out of scope. But edge cases could trip the gate incorrectly (e.g., "does financial hardship affect academic standing?" touches "financial" and might match the financial aid pattern). Observation only -- the regexes are appropriate for the use case.

### 6.6 The feedback.jsonl writes are thread-safe but analytics reads are not

`api/main.py` uses `_feedback_lock = threading.Lock()` to protect writes to `logs/feedback.jsonl` (line 688). The analytics endpoint reads the file (lines 755-780) without acquiring the same lock. Under concurrent load, a read could race with a write and observe a partial line. The probability is low (write is a single atomic `f.write(line + "\n")`), but it is a correctness gap.

### 6.7 The upload session manager silently evicts sessions rather than erroring

`api/sessions.py` uses LRU eviction when 20 sessions are live. If session 21 arrives, session 1 is silently dropped. A user with an active upload who happens to be session 1 when session 21 arrives will get a 404 on their next query with no warning. The 1-hour TTL is the primary defense; the 20-session cap is a secondary safety valve with no user notification on eviction.

### 6.8 Embedding cache is per-request, not global

`src/pipeline_helpers.py` creates a local `embedding_cache: dict[str, list[float]] = {}` scoped to one call of `retrieve_chunks_for_query()`. This deduplicates embeddings within a single retrieval call (e.g., if the same query string is embedded twice during two-round refinement). But there is no cross-request embedding cache. The query "what is GPA?" will call OpenAI embeddings every time it's asked. For a high-traffic deployment, this is a significant cost driver.

(Note: `app.state.embedding_cache` exists from the lifespan setup -- its relationship to the per-call local cache should be verified by reading the lifespan function in `api/main.py:134+`.)

### 6.9 The eval runners share substantial copy-paste structure

Each of the runners in `eval/` (run_m6_tests.py, run_agent_tests.py, run_m8_tests.py, etc.) contains similar citation regex patterns, result-reporting logic, and JSONL output formatting. This is noted in CLAUDE.md as a known issue. The duplication is confined to the eval directory and does not affect production.

### 6.10 The system prompt is loaded from disk at startup, not embedded in code

`prompts/system_policy.txt` is read via `src/answer_pipeline.py:_load_system_prompt()` at startup. This means the system prompt can be updated without redeployment (just restart). It also means a prompt change and a code change can be deployed out of sync -- the prompt is not tied to a specific code version.

### 6.11 `logs/feedback.jsonl` grows unboundedly

No rotation, truncation, or size limit on `logs/feedback.jsonl`. In a long-running deployment this file grows indefinitely. The analytics endpoint reads the entire file on every request and filters by 7-day window in Python (lines 755-780). Analytics latency grows linearly with file size.

### 6.12 The 20 MB upload limit is enforced in Python, not by the web server

`api/main.py:344`: `if len(pdf_bytes) > 20 * 1024 * 1024`. This reads the entire file into memory before checking. A 25 MB upload fully loads into RAM before being rejected. For the current single-container deployment, not a problem. For high concurrency with large uploads, could cause memory pressure.

---

*End of audit. 309 tests green. 9 ruff warnings (all fixable). 0 test failures. 0 pytest errors in venv.*
