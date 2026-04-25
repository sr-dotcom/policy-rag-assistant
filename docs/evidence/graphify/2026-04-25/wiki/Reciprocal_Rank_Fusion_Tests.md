# Reciprocal Rank Fusion Tests

> 11 nodes · cohesion 0.18

## Key Concepts

- **TestRecipRankFusion** (9 connections) — `tests/test_retrieval_bm25.py`
- **.test_deduplicates_same_chunk_id()** (2 connections) — `tests/test_retrieval_bm25.py`
- **.test_fallback_key_for_chunks_without_chunk_id()** (2 connections) — `tests/test_retrieval_bm25.py`
- **.test_higher_ranked_items_score_better()** (2 connections) — `tests/test_retrieval_bm25.py`
- **Items appearing at rank 1 in both lists should outscore items only in one.** (1 connections) — `tests/test_retrieval_bm25.py`
- **Chunks without chunk_id use text[:80] as dedup key.** (1 connections) — `tests/test_retrieval_bm25.py`
- **_reciprocal_rank_fusion merges two lists correctly.** (1 connections) — `tests/test_retrieval_bm25.py`
- **.setup_method()** (1 connections) — `tests/test_retrieval_bm25.py`
- **.test_dense_only_when_sparse_empty()** (1 connections) — `tests/test_retrieval_bm25.py`
- **.test_empty_inputs_return_empty()** (1 connections) — `tests/test_retrieval_bm25.py`
- **.test_respects_top_k()** (1 connections) — `tests/test_retrieval_bm25.py`

## Relationships

- No strong cross-community connections detected

## Source Files

- `tests/test_retrieval_bm25.py`

## Audit Trail

- EXTRACTED: 21 (95%)
- INFERRED: 1 (5%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*