# Mock Fixtures & Test Doubles

> 16 nodes · cohesion 0.12

## Key Concepts

- **conftest.py** (8 connections) — `tests/conftest.py`
- **mock_chroma_collection()** (3 connections) — `tests/conftest.py`
- **mock_anthropic_answer()** (2 connections) — `tests/conftest.py`
- **mock_anthropic_response_clarify()** (2 connections) — `tests/conftest.py`
- **mock_anthropic_response_text()** (2 connections) — `tests/conftest.py`
- **mock_anthropic_response_tool_use()** (2 connections) — `tests/conftest.py`
- **sample_chunks()** (2 connections) — `tests/conftest.py`
- **sample_upload_chunks()** (2 connections) — `tests/conftest.py`
- **Shared test fixtures — all API clients are mocked, no live calls.** (1 connections) — `tests/conftest.py`
- **Anthropic API response containing a tool_use block for retrieve_policy_chunks.** (1 connections) — `tests/conftest.py`
- **Chroma collection mock that returns sample_chunks on query.** (1 connections) — `tests/conftest.py`
- **Anthropic response with clarify_question tool.** (1 connections) — `tests/conftest.py`
- **Anthropic response with plain text (no tool use).** (1 connections) — `tests/conftest.py`
- **Anthropic follow-up response with an answer.** (1 connections) — `tests/conftest.py`
- **Representative chunk dicts from the policy corpus.** (1 connections) — `tests/conftest.py`
- **Representative chunk dicts from an uploaded PDF.** (1 connections) — `tests/conftest.py`

## Relationships

- No strong cross-community connections detected

## Source Files

- `tests/conftest.py`

## Audit Trail

- EXTRACTED: 30 (97%)
- INFERRED: 1 (3%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*