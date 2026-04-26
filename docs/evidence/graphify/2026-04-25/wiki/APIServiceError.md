# APIServiceError

> God node · 53 connections · `src/exceptions.py`

## Connections by Relation

### calls
- [[run_pipeline()]] `INFERRED`
- [[make_tool_selection_call()]] `INFERRED`
- [[_generate_answer()]] `INFERRED`

### contains
- [[exceptions.py]] `EXTRACTED`

### inherits
- [[PolicyAssistantError]] `EXTRACTED`

### rationale_for
- [[Transient API error — rate limit, timeout, server error.]] `EXTRACTED`

### uses
- [[PolicyAgent]] `INFERRED`
- [[FastAPI application entry-point for the UNC Charlotte Academic Policy Assistant.]] `INFERRED`
- [[Serialize *obj* to JSON bytes, replacing non-finite floats with a large     fini]] `INFERRED`
- [[Return True if *ip* has exceeded the rate limit.      Keeps only timestamps with]] `INFERRED`
- [[Load shared resources once at startup; release on shutdown.]] `INFERRED`
- [[Enforce per-IP sliding-window rate limit before any endpoint runs.]] `INFERRED`
- [[Map authentication failures to 503 (service unavailable, not client error).]] `INFERRED`
- [[Map transient API errors to 503.]] `INFERRED`
- [[Return 422 with structured error details for invalid request bodies.]] `INFERRED`
- [[Convert a run_pipeline() result dict to a QueryResponse model instance.      Map]] `INFERRED`
- [[Return service status, index size, model name, and uptime.]] `INFERRED`
- [[Accept a PDF upload, validate it as UNC Charlotte content, embed it, and return]] `INFERRED`
- [[Convert explicit audience selection to a Chroma where-filter.      Returns a fil]] `INFERRED`
- [[Run the full RAG pipeline synchronously and return the complete answer.]] `INFERRED`
- [[Stream the RAG pipeline response as Server-Sent Events.      SSE event types:]] `INFERRED`
- [[Append a feedback signal to logs/feedback.jsonl.      Each line is a JSON object]] `INFERRED`
- [[Return aggregated feedback statistics for the trailing 7-day window.      Respon]] `INFERRED`
- [[# NOTE: Streaming path does not run the PolicyAgent assess loop.]] `INFERRED`
- [[Answer pipeline: tool-calling RAG with citation enforcement.  API calls per answ]] `INFERRED`
- [[Load and cache the system policy prompt from disk (read once per process).]] `INFERRED`

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*