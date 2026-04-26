# QueryResponse

> God node · 36 connections · `api/models.py`

## Connections by Relation

### calls
- [[_build_query_response()]] `INFERRED`
- [[.test_confidence_high()]] `INFERRED`
- [[.test_confidence_good()]] `INFERRED`
- [[.test_confidence_low()]] `INFERRED`
- [[.test_confidence_none_default()]] `INFERRED`
- [[.test_invalid_confidence_rejected()]] `INFERRED`

### contains
- [[models.py]] `EXTRACTED`

### inherits
- [[BaseModel]] `EXTRACTED`

### rationale_for
- [[Response body for POST /api/query (non-streaming).]] `EXTRACTED`

### uses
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
- [[TestQueryResponseConfidenceField]] `INFERRED`
- [[TestConfidenceLabels]] `INFERRED`
- [[TestConfidenceInPipelineResult]] `INFERRED`

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*