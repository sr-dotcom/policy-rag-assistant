# PolicyAssistantError

> God node · 26 connections · `src/exceptions.py`

## Connections by Relation

### contains
- [[exceptions.py]] `EXTRACTED`

### inherits
- [[EmbeddingError]] `EXTRACTED`
- [[APIAuthenticationError]] `EXTRACTED`
- [[APIServiceError]] `EXTRACTED`
- [[RetrievalError]] `EXTRACTED`
- [[Exception]] `EXTRACTED`

### rationale_for
- [[Base exception for all pipeline errors.]] `EXTRACTED`

### uses
- [[TestEmbeddingErrorInRetrieval]] `INFERRED`
- [[TestFollowUpSuggestions]] `INFERRED`
- [[TestRetrieveUploadChunks]] `INFERRED`
- [[TestExceptionHierarchy]] `INFERRED`
- [[TestRetrieveUploadChunksDistanceFilter]] `INFERRED`
- [[TestChromaPersistDir]] `INFERRED`
- [[Tests for generate_follow_up_suggestions and _retrieve_upload_chunks.]] `INFERRED`
- [[Normal response returns parsed suggestions list.]] `INFERRED`
- [[API errors are swallowed; returns [] per never-raise contract.]] `INFERRED`
- [[Suggestions exceeding MAX_SUGGESTION_CHARS are filtered out.]] `INFERRED`
- [[Chunks beyond UPLOAD_DISTANCE_THRESHOLD are filtered; kept chunks are tagged.]] `INFERRED`
- [[Passing None as upload_collection returns [] immediately.]] `INFERRED`
- [[EmbeddingError must be a subclass of PolicyAssistantError.]] `INFERRED`
- [[Return a MagicMock collection whose count() returns 5.]] `INFERRED`
- [[AuthenticationError from OpenAI is wrapped in EmbeddingError.]] `INFERRED`
- [[APIConnectionError from OpenAI is wrapped in EmbeddingError.]] `INFERRED`
- [[APIStatusError from OpenAI is wrapped in EmbeddingError.]] `INFERRED`
- [[All returned chunks have distance <= UPLOAD_DISTANCE_THRESHOLD and source_type s]] `INFERRED`
- [[CHROMA_PERSIST_DIR defaults to 'index/chroma/' when env var is not set.]] `INFERRED`

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*