# Query Refinement Tests

> 26 nodes · cohesion 0.15

## Key Concepts

- **_build_refinement_prompt()** (17 connections) — `src/pipeline_helpers.py`
- **TestBuildRefinementPrompt** (13 connections) — `tests/test_context_aware_refinement.py`
- **_chunk()** (12 connections) — `tests/test_context_aware_refinement.py`
- **.test_excludes_bm25_sentinels_when_real_chunk_available()** (5 connections) — `tests/test_context_aware_refinement.py`
- **.test_contains_terminology_instruction()** (4 connections) — `tests/test_context_aware_refinement.py`
- **.test_falls_back_to_first_chunk_when_all_bm25()** (4 connections) — `tests/test_context_aware_refinement.py`
- **.test_handles_empty_section()** (4 connections) — `tests/test_context_aware_refinement.py`
- **.test_handles_missing_source_title()** (4 connections) — `tests/test_context_aware_refinement.py`
- **.test_picks_best_chunk_by_distance()** (4 connections) — `tests/test_context_aware_refinement.py`
- **.test_prompt_is_different_from_blind_prompt()** (4 connections) — `tests/test_context_aware_refinement.py`
- **.test_returns_only_query_instruction()** (4 connections) — `tests/test_context_aware_refinement.py`
- **test_context_aware_refinement.py** (4 connections) — `tests/test_context_aware_refinement.py`
- **_bm25_chunk()** (3 connections) — `tests/test_context_aware_refinement.py`
- **.test_includes_distance()** (3 connections) — `tests/test_context_aware_refinement.py`
- **.test_includes_original_query()** (3 connections) — `tests/test_context_aware_refinement.py`
- **.test_includes_section_name()** (3 connections) — `tests/test_context_aware_refinement.py`
- **.test_includes_source_title()** (3 connections) — `tests/test_context_aware_refinement.py`
- **Tests for context-aware query refinement prompt construction.  Verifies that _bu** (1 connections) — `tests/test_context_aware_refinement.py`
- **Missing source_title uses fallback string.** (1 connections) — `tests/test_context_aware_refinement.py`
- **Context-aware prompt must be substantively different from blind rewrite.** (1 connections) — `tests/test_context_aware_refinement.py`
- **Prompt should reference the CLOSEST chunk, not the first.** (1 connections) — `tests/test_context_aware_refinement.py`
- **BM25 sentinel chunks (distance=inf) should not be picked as best chunk.** (1 connections) — `tests/test_context_aware_refinement.py`
- **When all chunks are BM25 sentinels, falls back to first chunk.** (1 connections) — `tests/test_context_aware_refinement.py`
- **Prompt must instruct model to use policy document terminology.** (1 connections) — `tests/test_context_aware_refinement.py`
- **Prompt must ask for rewritten query only, no explanation.** (1 connections) — `tests/test_context_aware_refinement.py`
- *... and 1 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `src/pipeline_helpers.py`
- `tests/test_context_aware_refinement.py`

## Audit Trail

- EXTRACTED: 77 (75%)
- INFERRED: 26 (25%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*