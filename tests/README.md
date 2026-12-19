# tests/

Unit and integration tests for the Academic Policy Assistant.
More than 370 tests pass and 2 are skipped (3 on Windows and Mac) on a fresh clone (default suite; `tests/e2e/` excluded). No API keys required — all external calls are mocked.

## Layout

| Directory | What it tests |
|---|---|
| `api/` | FastAPI route handlers, request validation, session management, logging |
| `pipeline/` | Each phase module (scope, retrieve, assess, refine, generate, emit) and the `answer()` orchestrator |
| `retrieval/` | BM25 retrieval, dense retrieval, RRF fusion, audience filtering, ingest anchor generation |
| `integration/` | SSE streaming contract against canned fixtures, error paths, failure analysis, eval runners |
| `e2e/` | 12 Playwright smoke tests (`test_smoke.py`) against the live deployment; run via `make e2e` (excluded from default `pytest -q`) |

## Files per directory

**top level** — `test_client_ip.py`, `test_model_currency.py`

**`api/`** — `test_api.py`, `test_audience_toggle.py`, `test_constants.py`, `test_logging_utils.py`

**`pipeline/`** — 17 files: `test_pipeline_scope.py`, `test_scope.py`, `test_scope_module.py`,
`test_pipeline_retrieve.py`, `test_pipeline_assess.py`, `test_graduated_confidence.py`,
`test_context_aware_refinement.py`, `test_pipeline_refine.py`, `test_pipeline_generate.py`,
`test_pipeline_helpers.py`, `test_pipeline_answer.py`, `test_run_pipeline.py`,
`test_citations.py`, `test_context_builder.py`, `test_cross_policy_alert.py`,
`test_cache_and_suggestions.py`, `test_synonym_map_and_tools.py`

**`retrieval/`** — `test_retrieval_bm25.py`, `test_bm25_audience_filter.py`, `test_ingest_anchor.py`, `test_text_utils.py`

**`integration/`** — `test_sse_canned_fixture.py`, `test_sse_live_baseline.py`, `test_streaming_and_agent.py`, `test_error_paths.py`, `test_failure_analysis.py`, `test_eval_runners.py`

## Run

```bash
# All tests (no env vars needed)
python -m pytest tests/ -q

# Single subdirectory
python -m pytest tests/pipeline/ -v
python -m pytest tests/retrieval/ -v
python -m pytest tests/integration/ -v
```

## Shared fixtures

`tests/conftest.py` holds shared mocks and stubs. pytest discovers it
automatically from any subdirectory — no path configuration required.

## Coverage scope

**Covered:** every pipeline phase independently, SSE streaming contract,
retrieval correctness, API contracts, error paths.

**Not covered by this suite:** live API calls (mocked throughout), browser
behavior (Playwright `e2e/`), production load (see `eval/runners/load_run.py`).

See `docs/journey/09-evaluation.md` for the full evaluation methodology.
