# Upload Retrieval & Exceptions

> 72 nodes · cohesion 0.06

## Key Concepts

- **EmbeddingError** (78 connections) — `src/exceptions.py`
- **PolicyAssistantError** (26 connections) — `src/exceptions.py`
- **retrieve_policy_chunks()** (17 connections) — `src/retrieval.py`
- **RetrievalError** (12 connections) — `src/exceptions.py`
- **generate_follow_up_suggestions()** (10 connections) — `src/answer_pipeline.py`
- **retrieve_policy_chunks_hybrid()** (10 connections) — `src/retrieval.py`
- **_bm25_search()** (8 connections) — `src/retrieval.py`
- **retrieval.py** (8 connections) — `src/retrieval.py`
- **_retrieve_upload_chunks()** (7 connections) — `src/context_builder.py`
- **TestEmbeddingErrorInRetrieval** (7 connections) — `tests/test_cache_and_suggestions.py`
- **test_cache_and_suggestions.py** (7 connections) — `tests/test_cache_and_suggestions.py`
- **exceptions.py** (6 connections) — `src/exceptions.py`
- **TestFollowUpSuggestions** (6 connections) — `tests/test_cache_and_suggestions.py`
- **_load_bm25_index()** (5 connections) — `src/retrieval.py`
- **._make_collection_mock()** (5 connections) — `tests/test_cache_and_suggestions.py`
- **TestRetrieveUploadChunks** (5 connections) — `tests/test_cache_and_suggestions.py`
- **TestBM25Search** (5 connections) — `tests/test_retrieval_bm25.py`
- **Generate follow-up question suggestions for a given Q&A pair.      Returns up to** (4 connections) — `src/answer_pipeline.py`
- **_reciprocal_rank_fusion()** (4 connections) — `src/retrieval.py`
- **TestChromaPersistDir** (4 connections) — `tests/test_cache_and_suggestions.py`
- **.test_embedding_error_in_retrieval_auth()** (4 connections) — `tests/test_cache_and_suggestions.py`
- **.test_embedding_error_in_retrieval_connection()** (4 connections) — `tests/test_cache_and_suggestions.py`
- **.test_embedding_error_in_retrieval_status()** (4 connections) — `tests/test_cache_and_suggestions.py`
- **TestExceptionHierarchy** (4 connections) — `tests/test_cache_and_suggestions.py`
- **.test_suggestions_api_error_returns_empty()** (4 connections) — `tests/test_cache_and_suggestions.py`
- *... and 47 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `src/answer_pipeline.py`
- `src/context_builder.py`
- `src/exceptions.py`
- `src/retrieval.py`
- `tests/test_cache_and_suggestions.py`
- `tests/test_retrieval_bm25.py`

## Audit Trail

- EXTRACTED: 162 (43%)
- INFERRED: 211 (57%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*