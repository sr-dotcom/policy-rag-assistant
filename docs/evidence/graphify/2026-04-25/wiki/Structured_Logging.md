# Structured Logging

> 32 nodes · cohesion 0.11

## Key Concepts

- **new_request_id()** (23 connections) — `src/logging_utils.py`
- **log_api_usage()** (16 connections) — `src/logging_utils.py`
- **get_elapsed_ms()** (7 connections) — `src/logging_utils.py`
- **get_request_id()** (7 connections) — `src/logging_utils.py`
- **log_embed_usage()** (7 connections) — `src/logging_utils.py`
- **logging_utils.py** (6 connections) — `src/logging_utils.py`
- **TestLogApiUsage** (6 connections) — `tests/test_logging_utils.py`
- **TestRequestId** (6 connections) — `tests/test_logging_utils.py`
- **.test_cost_calculation_is_correct()** (4 connections) — `tests/test_logging_utils.py`
- **.test_never_raises()** (4 connections) — `tests/test_logging_utils.py`
- **TestLogEmbedUsage** (4 connections) — `tests/test_logging_utils.py`
- **test_logging_utils.py** (4 connections) — `tests/test_logging_utils.py`
- **.test_extracts_tokens_and_cost()** (3 connections) — `tests/test_logging_utils.py`
- **.test_returns_zeros_on_malformed_usage()** (3 connections) — `tests/test_logging_utils.py`
- **.test_returns_zeros_when_no_usage_attr()** (3 connections) — `tests/test_logging_utils.py`
- **.test_default_call_type()** (3 connections) — `tests/test_logging_utils.py`
- **.test_returns_cost()** (3 connections) — `tests/test_logging_utils.py`
- **.test_zero_tokens()** (3 connections) — `tests/test_logging_utils.py`
- **.test_get_elapsed_ms_is_non_negative()** (3 connections) — `tests/test_logging_utils.py`
- **.test_get_request_id_matches_new()** (3 connections) — `tests/test_logging_utils.py`
- **.test_get_request_id_default_is_empty_string()** (2 connections) — `tests/test_logging_utils.py`
- **.test_new_request_id_returns_8_char_hex()** (2 connections) — `tests/test_logging_utils.py`
- **.test_successive_calls_generate_unique_ids()** (2 connections) — `tests/test_logging_utils.py`
- **Structured logging utilities — request correlation and API cost tracking.  Usage** (1 connections) — `src/logging_utils.py`
- **Log token count and estimated cost for an OpenAI embedding call.      Args:** (1 connections) — `src/logging_utils.py`
- *... and 7 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `src/logging_utils.py`
- `tests/test_logging_utils.py`

## Audit Trail

- EXTRACTED: 64 (48%)
- INFERRED: 69 (52%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*