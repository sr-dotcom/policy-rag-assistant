# Hybrid Retrieval & Boosting

> 35 nodes · cohesion 0.09

## Key Concepts

- **retrieve_chunks_for_query()** (21 connections) — `src/pipeline_helpers.py`
- **pipeline_helpers.py** (12 connections) — `src/pipeline_helpers.py`
- **check_scope_gate()** (11 connections) — `src/pipeline_helpers.py`
- **test_pipeline_helpers.py** (9 connections) — `tests/test_pipeline_helpers.py`
- **parse_tool_response()** (8 connections) — `src/pipeline_helpers.py`
- **build_answer_messages()** (7 connections) — `src/pipeline_helpers.py`
- **handle_clarification_tool()** (7 connections) — `src/pipeline_helpers.py`
- **group_chunks_by_source()** (6 connections) — `src/pipeline_helpers.py`
- **TestCheckScopeGate** (6 connections) — `tests/test_pipeline_helpers.py`
- **TestGroupChunksBySource** (4 connections) — `tests/test_pipeline_helpers.py`
- **TestParseToolResponse** (4 connections) — `tests/test_pipeline_helpers.py`
- **_boost_by_source_title()** (3 connections) — `src/pipeline_helpers.py`
- **_safe_distance()** (3 connections) — `src/pipeline_helpers.py`
- **TestBuildAnswerMessages** (3 connections) — `tests/test_pipeline_helpers.py`
- **TestHandleClarificationTool** (3 connections) — `tests/test_pipeline_helpers.py`
- **test_empty_retrieval_returns_empty()** (2 connections) — `tests/test_pipeline_helpers.py`
- **test_official_mode_returns_chunks()** (2 connections) — `tests/test_pipeline_helpers.py`
- **.test_message_structure()** (2 connections) — `tests/test_pipeline_helpers.py`
- **.test_with_conversation_history()** (2 connections) — `tests/test_pipeline_helpers.py`
- **.test_allowed_returns_none()** (2 connections) — `tests/test_pipeline_helpers.py`
- **.test_greeting_returns_dict()** (2 connections) — `tests/test_pipeline_helpers.py`
- **.test_not_found_topic()** (2 connections) — `tests/test_pipeline_helpers.py`
- **.test_refusal_with_redirect()** (2 connections) — `tests/test_pipeline_helpers.py`
- **.test_upload_mode_uses_upload_not_found()** (2 connections) — `tests/test_pipeline_helpers.py`
- **.test_empty_input()** (2 connections) — `tests/test_pipeline_helpers.py`
- *... and 10 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `src/pipeline_helpers.py`
- `tests/test_pipeline_helpers.py`

## Audit Trail

- EXTRACTED: 86 (59%)
- INFERRED: 60 (41%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*