# FastAPI Backend — API Reference

**Base URL:** `http://localhost:8000` (dev) · `https://policy.gnsr.dev` (production)

All endpoints accept and return `application/json` unless noted otherwise.

---

## System

### `GET /api/health`

Returns service status, index size, model identifier, and server uptime.

**Response `200 OK`:**
```json
{
  "status": "ok",
  "index_chunks": 346,
  "model": "claude-sonnet-4-6",
  "uptime_s": 42.3
}
```

| Field | Type | Description |
|---|---|---|
| `status` | `"ok" \| "degraded"` | `"degraded"` when Chroma index is absent |
| `index_chunks` | `int` | Number of chunks in the official policy index |
| `model` | `str` | Active Anthropic generation model |
| `uptime_s` | `float` | Seconds since server startup |

---

## Query Endpoints

### `POST /api/query`

Synchronous RAG pipeline — returns the complete answer in one response.
Runs the same `answer()` pipeline as the stream, including the confidence
check and one query refinement.

**Request body:**
```json
{
  "question": "What GPA is required for the Dean's List?",
  "mode": "official",
  "conversation_history": [],
  "upload_session_id": null
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | `str` | ✅ | 1–500 characters |
| `mode` | `"official" \| "upload"` | — | Default: `"official"` |
| `conversation_history` | `ConversationTurn[]` | — | Earlier messages of the chat. Only the last 10 are used, and the first 4,000 bytes of each |
| `upload_session_id` | `str \| null` | Required when `mode="upload"` | ID from `POST /api/upload` |

**Response `200 OK`:**
```json
{
  "answer": "For the Dean's List, students need a GPA of at least 3.4...",
  "citations": [
    {
      "source_title": "Academic Distinctions",
      "section": "DEAN'S LIST",
      "page_or_anchor": "#dean-s-list",
      "official_url": "https://provost.charlotte.edu/policies/academic-distinctions/",
      "source_text": "Full-time students: Must maintain good academic standing...",
      "source_type": "official",
      "citation": "Academic Distinctions — DEAN'S LIST — #dean-s-list"
    }
  ],
  "response_type": "answer",
  "redirect": null,
  "retrieval_meta": {
    "retrieval_query": "Dean's List GPA requirement",
    "chunk_count": 6,
    "chunk_distances": [0.73, 0.81, 9999.0, 0.84, 9999.0, 9999.0],
    "sources_used": ["Academic Distinctions"],
    "model": "claude-sonnet-4-6",
    "embedding_model": "text-embedding-3-small"
  },
  "suggestions": [
    "What GPA qualifies for the Chancellor's List?",
    "Can part-time students qualify for the Dean's List?"
  ],
  "confidence": "high"
}
```

`response_type` values:

| Value | Meaning | `citations` | `retrieval_meta` |
|---|---|---|---|
| `"answer"` | Policy answer with citations | non-empty | present |
| `"not_found"` | No relevant corpus content | `[]` | present (if retrieval ran) |
| `"refusal"` | Out-of-scope topic | `[]` | absent |
| `"greeting"` | Hello / help intent | `[]` | absent |

`redirect` names the office to ask, for example
`{"office": "Office of Financial Aid", "url": "https://financialaid.charlotte.edu/"}`.
Only a `"refusal"` can have one, and it is `null` when there is no such office. The stream
sends the same object in its `complete` event.

`confidence` says how well the search matched the question. It is `null` when the search
did not run or returned no passages. The stream carries the same level in
`meta.retrieval_explanation.confidence_tier`:

| Value | Condition |
|---|---|
| `"high"` | Best real L2 distance < 0.85 |
| `"good"` | Best real L2 distance < 1.05 (hedging addendum applied) |
| `"low"` | Still 1.05 or more after one refinement; graduated partial answer returned |

**Error responses:**

| Status | Cause |
|---|---|
| `400` | `mode="upload"` without `upload_session_id` |
| `404` | `upload_session_id` not found or expired |
| `413` | Request larger than 1 MB |
| `422` | Request body validation failure (question too long, invalid mode, etc.) |
| `429` | Rate limit exceeded (30 req/min per IP) |
| `503` | Claude or OpenAI failed, or the daily limit is used up (see [Daily Limit](#daily-limit)) |

---

### `POST /api/query/stream`

SSE streaming variant. Sends Server-Sent Events as the answer generates.
Runs the same `answer()` pipeline as `POST /api/query`.

**Request body:** Same as `POST /api/query`. The `4xx` errors and the daily limit (`503`) are the same too, as JSON.

**Response:** `Content-Type: text/event-stream`

SSE event sequence for a policy answer:

```
data: {"type": "meta", "citations": [...], "retrieval_meta": {...}, "tool_calls": [...], "response_type": "answer", "redirect": null, "retrieval_explanation": {...}}

data: {"type": "token", "text": "For the Dean"}

data: {"type": "token", "text": "'s List, students need"}

...

data: {"type": "done", "full_answer": "...", "response_type": "answer", "citations": [...], "suggestions": [...]}
```

SSE event types:

| Type | Payload fields | Meaning |
|---|---|---|
| `meta` | `citations`, `retrieval_meta`, `tool_calls`, `response_type`, `redirect`, `retrieval_explanation` | First event; citations ready |
| `token` | `text: str` | One streaming text delta |
| `done` | `full_answer`, `response_type`, `citations`, `suggestions` | Stream complete |
| `complete` | `answer`, `response_type`, `citations`, `suggestions`, `retrieval_meta`, `tool_calls`, `redirect` | The whole response at once: early exit (scope gate / not_found), or, after `meta`, an answer whose first try failed |
| `error` | `error: str` | Claude or OpenAI failed; `token` text that came before is not a full answer |
| `heartbeat` | `type: "heartbeat"` | Keepalive every 15 s; ignore |

**Note on `chunk_distances`:** BM25-only chunks carry a sentinel distance of `9999.0` (clamped from Python `float('inf')` which is invalid JSON). Client-side confidence calculation must filter out values `>= 100` before averaging.

---

## Upload

### `POST /api/upload`

Upload a UNC Charlotte PDF, validate it, embed it, and receive a session ID for use in subsequent queries.

**Request:** `multipart/form-data`

| Field | Type | Description |
|---|---|---|
| `file` | `File` | PDF file, max 20 MB, must contain UNC Charlotte content markers |

**Response `200 OK`:**
```json
{
  "upload_session_id": "7c9e6679742540de944be07fc1f90ae7",
  "page_count": 3,
  "chunk_count": 14,
  "filename": "academic_integrity_policy.pdf"
}
```

**Error responses:**

| Status | Cause |
|---|---|
| `400` | PDF rejected (not a UNC Charlotte document, or not readable within 15 seconds) |
| `413` | File exceeds 20 MB limit, or its text has more than 5,000 passages |
| `422` | No file provided |
| `503` | OpenAI could not embed the PDF, or the daily limit is used up |

---

## Feedback & Analytics

### `POST /api/feedback`

Record a thumbs-up or thumbs-down signal for a completed query turn.

**Request body:**
```json
{
  "request_id": "abc12345",
  "signal": "positive",
  "session_id": null
}
```

| Field | Type | Description |
|---|---|---|
| `request_id` | `str` | Opaque ID from the frontend (e.g. `newRequestId()` return value), 64 characters at most |
| `signal` | `"positive" \| "negative"` | |
| `session_id` | `str \| null` | Optional client session identifier, 64 characters at most |

**Response `200 OK`:**
```json
{"status": "recorded"}
```

---

### `GET /api/analytics`

Returns aggregated feedback statistics for the trailing 7-day window.

**Response `200 OK`:**
```json
{
  "period_days": 7,
  "total_feedback": 47,
  "positive": 38,
  "negative": 9,
  "positive_rate": 0.8085
}
```

`positive_rate` is `null` when `total_feedback` is 0.

---

## Rate Limiting

All endpoints and the files of the page share a per-IP sliding-window rate limit:
- **30 requests per 60-second window**
- `src/client_ip.py` finds the IP behind the proxy. An IPv6 address counts by its first 64 bits
- Exceeded limit returns `HTTP 429` with `retry_after_s: 60.0`

---

## Daily Limit

Questions and uploads cost money. The app takes **100 of them a day** (UTC) from all
visitors together, and 50 from one IP. After that it returns `HTTP 503`, with the same text in
`error` and `detail`.

---

## CORS

CORS is configured via the `CORS_ORIGINS` environment variable.

**Default (development):** `http://localhost:3000,http://localhost:8000`

**Production:** Set `CORS_ORIGINS=https://policy.gnsr.dev` in `.env` before deployment.
`allow_credentials=True` is safe when paired with an explicit (non-wildcard) origins list.
