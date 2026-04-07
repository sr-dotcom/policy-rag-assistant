"""Retrieval module: embed query -> Chroma search -> return ranked chunks."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING

import chromadb
import openai
from dotenv import load_dotenv

from src.clients import get_openai_client
from src.constants import CHROMA_PERSIST_DIR, COLLECTION_NAME, EMBEDDING_MODEL
from src.exceptions import EmbeddingError, RetrievalError
from src.logging_utils import log_embed_usage

if TYPE_CHECKING:
    import chromadb as _chromadb

load_dotenv()

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent


def retrieve_policy_chunks(
    query: str,
    top_k: int = 4,
    persist_directory: str = CHROMA_PERSIST_DIR,
    collection: _chromadb.Collection | None = None,
    embedding_cache: dict[str, list[float]] | None = None,
    where: dict | None = None,
) -> dict:
    """Embed *query* and retrieve the closest chunks from the Chroma index.

    Returns a dict with key ``"chunks"`` containing a list of chunk dicts,
    each having ``text``, ``source_id``, ``source_title``, ``official_url``, ``section``, and ``page_or_anchor``.

    Optional *collection* accepts a pre-loaded chromadb Collection (e.g. from
    ``@st.cache_resource``); when provided the client-creation block is skipped
    entirely (performance optimization).  Optional *embedding_cache* accepts a dict mapping
    ``query.strip().lower()`` to a pre-computed embedding vector; cache HIT
    skips the OpenAI API call (performance: skips the OpenAI call on cache hit).
    """
    logger.info("Retrieval query: %s", query)

    # --- 1. Short-circuit: check index exists before calling OpenAI ---
    if collection is None:
        full_path = REPO_ROOT / persist_directory
        if not full_path.exists():
            logger.info("Index directory '%s' does not exist; returning empty chunks.", full_path)
            return {"chunks": []}

        chroma_client = chromadb.PersistentClient(path=str(full_path))

        try:
            collection = chroma_client.get_collection(name=COLLECTION_NAME)
        except Exception as e:  # Intentional broad catch: Chroma query exceptions are not typed
            if "does not exist" in str(e).lower() or "not found" in str(e).lower():
                logger.warning("Collection '%s' not found: %s", COLLECTION_NAME, e)
                return {"chunks": []}
            logger.error("Unexpected Chroma error: %s", e)
            raise RetrievalError(f"Vector store error: {e}") from e

        if collection.count() == 0:
            logger.info("Collection '%s' is empty; returning empty chunks.", COLLECTION_NAME)
            return {"chunks": []}

    # --- 2. Embed the query with retry on rate-limit ---
    cache_key = query.strip().lower()
    if embedding_cache is not None and cache_key in embedding_cache:
        logger.info("Embedding cache HIT — skipping OpenAI call.")
        query_embedding = embedding_cache[cache_key]
    else:
        logger.info("Embedding cache MISS — calling OpenAI embeddings API.")
        client = get_openai_client()
        backoff = 1
        query_embedding = None
        for attempt in range(3):
            try:
                response = client.embeddings.create(
                    model=EMBEDDING_MODEL,
                    input=[query],
                )
                query_embedding = response.data[0].embedding
                if hasattr(response, "usage") and response.usage:
                    log_embed_usage(response.usage.total_tokens, call_type="query_embed")
                break
            except openai.RateLimitError:
                if attempt < 2:
                    logger.warning(
                        "Rate limited, retrying in %ds (attempt %d/3)", backoff, attempt + 1
                    )
                    time.sleep(backoff)
                    backoff *= 2
                else:
                    raise
            except openai.AuthenticationError as e:
                logger.error("Embedding API authentication failed: %s", e)
                raise EmbeddingError("Embedding API authentication failed") from e
            except openai.APIConnectionError as e:
                logger.error("Embedding API connection failed: %s", e)
                raise EmbeddingError("Embedding API connection failed") from e
            except openai.APIStatusError as e:
                logger.error("Embedding API error %s: %s", e.status_code, e)
                raise EmbeddingError(f"Embedding API error: {e.status_code}") from e
        if embedding_cache is not None:
            embedding_cache[cache_key] = query_embedding

    # --- 3. Query ---
    query_kwargs: dict = {
        "query_embeddings": [query_embedding],
        "n_results": top_k,
        "include": ["documents", "metadatas", "distances"],
    }
    if where is not None:
        query_kwargs["where"] = where
    results = collection.query(**query_kwargs)

    # --- 4. Build response ---
    chunks = []
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    for idx, (text, meta) in enumerate(zip(documents, metadatas, strict=False)):
        chunk = {
            "text": text,
            "source_id": meta.get("source_id", ""),                    # used for citation source tracking
            "source_title": meta.get("title", ""),
            "official_url": meta.get("official_url", ""),              # used for citation link
            "section": meta.get("section", "(Section not labeled)"),   # fallback when section heading is absent
            "page_or_anchor": meta.get("page_or_anchor", ""),
        }
        # Forward distance for relevance gating
        if idx < len(distances):
            chunk["distance"] = distances[idx]
        # Forward optional multimodal metadata
        if "source_type" in meta:
            chunk["source_type"] = meta["source_type"]
        if "filename" in meta:
            chunk["filename"] = meta["filename"]
        chunks.append(chunk)

    logger.info("Retrieved %d chunks for query.", len(chunks))
    return {"chunks": chunks}
