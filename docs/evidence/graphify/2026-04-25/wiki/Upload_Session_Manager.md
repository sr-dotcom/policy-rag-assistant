# Upload Session Manager

> 70 nodes · cohesion 0.04

## Key Concepts

- **test_api.py** (35 connections) — `tests/test_api.py`
- **_client_with_mock_agent()** (17 connections) — `tests/test_api.py`
- **UploadSessionManager** (8 connections) — `api/sessions.py`
- **.store()** (6 connections) — `api/sessions.py`
- **test_query_stream_upload_mode_valid_session_calls_agent()** (5 connections) — `tests/test_api.py`
- **test_query_upload_mode_valid_session_calls_agent()** (5 connections) — `tests/test_api.py`
- **_stream_events()** (4 connections) — `tests/test_api.py`
- **test_query_stream_delivers_sse_events()** (4 connections) — `tests/test_api.py`
- **._evict_if_full()** (3 connections) — `api/sessions.py`
- **_answer_result()** (3 connections) — `tests/test_api.py`
- **_greeting_result()** (3 connections) — `tests/test_api.py`
- **test_analytics_counts_recent_entries()** (3 connections) — `tests/test_api.py`
- **test_analytics_empty_returns_zeros()** (3 connections) — `tests/test_api.py`
- **test_analytics_returns_correct_shape()** (3 connections) — `tests/test_api.py`
- **test_analytics_skips_malformed_lines()** (3 connections) — `tests/test_api.py`
- **test_query_answer_returns_full_shape()** (3 connections) — `tests/test_api.py`
- **test_query_greeting_returns_correct_shape()** (3 connections) — `tests/test_api.py`
- **test_query_refusal_returns_refusal_type()** (3 connections) — `tests/test_api.py`
- **test_query_stream_upload_mode_bad_session_id_returns_404()** (3 connections) — `tests/test_api.py`
- **test_query_stream_upload_mode_missing_session_id_returns_400()** (3 connections) — `tests/test_api.py`
- **test_query_upload_mode_bad_session_id_returns_404()** (3 connections) — `tests/test_api.py`
- **test_query_upload_mode_missing_session_id_returns_400()** (3 connections) — `tests/test_api.py`
- **test_rate_limit_triggers_429()** (3 connections) — `tests/test_api.py`
- **test_upload_session_not_found()** (3 connections) — `tests/test_api.py`
- **sessions.py** (2 connections) — `api/sessions.py`
- *... and 45 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `api/sessions.py`
- `tests/test_api.py`

## Audit Trail

- EXTRACTED: 184 (95%)
- INFERRED: 10 (5%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*