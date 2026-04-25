<!-- DRAFT: tests/README.md content authoring pending Phase 5B -->

# Test Suite

Unit and integration tests for the UNC Charlotte Academic Policy Assistant.

## Structure

<!-- DRAFT: describe each subdirectory -->

| Directory | Purpose | Files |
|---|---|---|
| `tests/api/` | API endpoint and model tests | test_api.py, test_audience_toggle.py, test_constants.py, test_logging_utils.py |
| `tests/pipeline/` | Pipeline phase tests (scope, retrieve, assess, generate, refine) | 18 files |
| `tests/retrieval/` | Hybrid retrieval and BM25 tests | test_retrieval_bm25.py, test_bm25_audience_filter.py, test_ingest_anchor.py, test_text_utils.py |
| `tests/integration/` | Cross-layer SSE, streaming, and error path tests | 5 files |
| `tests/e2e/` | Playwright end-to-end browser tests | pre-existing |

## Running

```bash
# All tests (no API keys needed)
python -m pytest tests/ -v

# By subdirectory
python -m pytest tests/api/ -v
python -m pytest tests/pipeline/ -v
python -m pytest tests/retrieval/ -v
python -m pytest tests/integration/ -v
```

## Fixtures

Shared fixtures are in `tests/conftest.py`. pytest discovers this file upward
from any subdirectory — no path configuration needed when adding new tests.
