#!/bin/bash
set -e
cd /home/gnsr/projects/Spring-2026-DSBA-6010-Group-10-UNC_Charlotte_Academic_Policy_Assistant
PY=.venv/bin/python

echo "=== TC-01 ==="
$PY -m pytest tests/test_bm25_audience_filter.py::test_graduate_filter_excludes_undergrad_chunks -v 2>&1
echo "TC01_EXIT:$?"

echo "=== TC-02 ==="
$PY -m pytest tests/test_bm25_audience_filter.py::test_undergrad_filter_excludes_grad_chunks -v 2>&1
echo "TC02_EXIT:$?"

echo "=== TC-03 ==="
$PY -m pytest tests/test_bm25_audience_filter.py::test_no_filter_returns_all_matching_chunks -v 2>&1
echo "TC03_EXIT:$?"

echo "=== TC-04 ==="
$PY -m pytest tests/test_bm25_audience_filter.py::test_hybrid_passes_where_to_bm25 -v 2>&1
echo "TC04_EXIT:$?"

echo "=== TC-05 ==="
$PY -m pytest tests/test_bm25_audience_filter.py::test_empty_in_list_zeros_all_scores -v 2>&1
echo "TC05_EXIT:$?"

echo "=== TC-06 ==="
$PY -c "from src.pipeline import scope; r = scope('What is the GPA requirement for graduation?', []); print(r)" 2>&1
echo "TC06_EXIT:$?"

echo "=== TC-07 ==="
$PY -c "from src.pipeline import scope; r = scope('Hello!', []); print(r.label)" 2>&1
echo "TC07_EXIT:$?"

echo "=== TC-08 ==="
$PY -c "from src.pipeline import scope; r = scope('What is the weather today?', []); print(r.label if r else None)" 2>&1
echo "TC08_EXIT:$?"

echo "=== TC-09 ==="
$PY -m pytest tests/test_pipeline_scope.py -v 2>&1
echo "TC09_EXIT:$?"

echo "=== TC-10 ==="
$PY -m pytest tests/test_pipeline_retrieve.py::test_retrieve_yields_meta_then_returns_result -v 2>&1
echo "TC10_EXIT:$?"

echo "=== TC-11 ==="
$PY -m pytest tests/test_pipeline_retrieve.py::test_retrieve_no_chunks_returns_empty_without_meta -v 2>&1
echo "TC11_EXIT:$?"

echo "=== TC-12 ==="
$PY -m pytest tests/test_pipeline_retrieve.py::test_retrieve_propagates_embedding_error -v 2>&1
echo "TC12_EXIT:$?"

echo "=== TC-13 ==="
$PY -m pytest tests/test_pipeline_retrieve.py::test_retrieve_upload_mode_uses_addendum -v 2>&1
echo "TC13_EXIT:$?"

echo "=== TC-14 ==="
$PY -c "from src.pipeline import ScopeResult, scope, RetrieveResult, retrieve; print('ok')" 2>&1
echo "TC14_EXIT:$?"

echo "=== TC-15 ==="
$PY -c "from src.scope import classify_query_scope, GREETING_RESPONSE, REDIRECT_CATALOG, _context_scope_check; print('ok')" 2>&1
echo "TC15_EXIT:$?"

echo "=== TC-16 ==="
grep -n '_build_refinement_prompt\|two_round\|refine' src/pipeline/retrieve.py 2>&1; echo "grep_exit:$?"

echo "=== TC-17 ==="
$PY -m pytest tests/ -v 2>&1 | tail -5
echo "TC17_EXIT:$?"
