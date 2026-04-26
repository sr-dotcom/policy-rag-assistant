# Answer Pipeline Core

> 124 nodes · cohesion 0.04

## Key Concepts

- **APIAuthenticationError** (53 connections) — `src/exceptions.py`
- **APIServiceError** (53 connections) — `src/exceptions.py`
- **QueryResponse** (36 connections) — `api/models.py`
- **QueryRequest** (33 connections) — `api/models.py`
- **HealthResponse** (21 connections) — `api/models.py`
- **UploadResponse** (21 connections) — `api/models.py`
- **FeedbackRequest** (20 connections) — `api/models.py`
- **main.py** (17 connections) — `api/main.py`
- **make_tool_selection_call()** (13 connections) — `src/pipeline_helpers.py`
- **_generate_answer()** (9 connections) — `src/agent.py`
- **models.py** (9 connections) — `api/models.py`
- **FastAPI application entry-point for the UNC Charlotte Academic Policy Assistant.** (9 connections) — `api/main.py`
- **Return True if *ip* has exceeded the rate limit.      Keeps only timestamps with** (9 connections) — `api/main.py`
- **Load shared resources once at startup; release on shutdown.** (9 connections) — `api/main.py`
- **Enforce per-IP sliding-window rate limit before any endpoint runs.** (9 connections) — `api/main.py`
- **Map authentication failures to 503 (service unavailable, not client error).** (9 connections) — `api/main.py`
- **Map transient API errors to 503.** (9 connections) — `api/main.py`
- **Return 422 with structured error details for invalid request bodies.** (9 connections) — `api/main.py`
- **Convert a run_pipeline() result dict to a QueryResponse model instance.      Map** (9 connections) — `api/main.py`
- **Return service status, index size, model name, and uptime.** (9 connections) — `api/main.py`
- **Accept a PDF upload, validate it as UNC Charlotte content, embed it, and return** (9 connections) — `api/main.py`
- **Convert explicit audience selection to a Chroma where-filter.      Returns a fil** (9 connections) — `api/main.py`
- **Run the full RAG pipeline synchronously and return the complete answer.** (9 connections) — `api/main.py`
- **# NOTE: Streaming path does not run the PolicyAgent assess loop.** (9 connections) — `api/main.py`
- **Stream the RAG pipeline response as Server-Sent Events.      SSE event types:** (9 connections) — `api/main.py`
- *... and 99 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `api/main.py`
- `api/models.py`
- `src/agent.py`
- `src/answer_pipeline.py`
- `src/exceptions.py`
- `src/logging_config.py`
- `src/pipeline_helpers.py`
- `tests/test_audience_toggle.py`
- `tests/test_error_paths.py`
- `tests/test_graduated_confidence.py`

## Audit Trail

- EXTRACTED: 234 (32%)
- INFERRED: 495 (68%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*