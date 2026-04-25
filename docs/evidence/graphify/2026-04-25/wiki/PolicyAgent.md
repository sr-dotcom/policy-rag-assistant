# PolicyAgent

> God node · 84 connections · `src/agent.py`

## Connections by Relation

### calls
- [[test_high_confidence_in_result()]] `INFERRED`
- [[test_good_confidence_in_result()]] `INFERRED`
- [[test_high_confidence_path()]] `INFERRED`
- [[test_good_confidence_path()]] `INFERRED`
- [[test_low_confidence_refines_and_improves()]] `INFERRED`
- [[test_low_confidence_no_improvement_returns_partial()]] `INFERRED`
- [[test_partial_answer_has_preamble()]] `INFERRED`
- [[test_not_found_answer_from_partial_returns_not_found()]] `INFERRED`
- [[test_policy_agent_stream()]] `INFERRED`
- [[test_policy_agent_stream_logs()]] `INFERRED`
- [[lifespan()]] `INFERRED`
- [[test_empty_retrieval_returns_not_found()]] `INFERRED`
- [[.test_scope_gate_greeting_short_circuits()]] `INFERRED`
- [[.test_scope_gate_refusal_short_circuits()]] `INFERRED`
- [[test_policy_agent_run()]] `INFERRED`
- [[test_policy_agent_run_logs()]] `INFERRED`
- [[test_policy_agent_run_reraises()]] `INFERRED`
- [[._make_agent_with_mocks()]] `INFERRED`

### contains
- [[agent.py]] `EXTRACTED`

### method
- [[.run()]] `EXTRACTED`
- [[.stream()]] `EXTRACTED`

### rationale_for
- [[Entry-point agent implementing an Assess-Decide-Act loop.      After retrieving]] `EXTRACTED`

### uses
- [[EmbeddingError]] `INFERRED`
- [[APIAuthenticationError]] `INFERRED`
- [[APIServiceError]] `INFERRED`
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

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*