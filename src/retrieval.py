"""Retrieval module: embed query -> Chroma search -> return ranked chunks.

Also provides BM25 sparse retrieval and a hybrid dense+sparse function
using Reciprocal Rank Fusion (RRF) for improved recall on vocabulary
mismatch queries.
"""

from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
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

    Optional *collection* accepts a pre-loaded chromadb Collection (e.g. cached
    on ``app.state`` in the FastAPI lifespan); when provided the client-creation
    block is skipped entirely (performance optimization).  Optional *embedding_cache* accepts a dict mapping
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
            except openai.RateLimitError as e:
                if attempt < 2:
                    logger.warning(
                        "Rate limited, retrying in %ds (attempt %d/3)", backoff, attempt + 1
                    )
                    time.sleep(backoff)
                    backoff *= 2
                else:
                    logger.error("Embedding API limit reached: %s", e)
                    raise EmbeddingError("Embedding API limit reached") from e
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
            "applies_to": meta.get("applies_to", ""),                  # audience: undergraduate/graduate/both
            "policy_type": meta.get("policy_type", ""),                # category: grading/enrollment/etc.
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


# ---------------------------------------------------------------------------
# BM25 sparse retrieval
# ---------------------------------------------------------------------------

_TEXT_CACHE_PATH = REPO_ROOT / "data" / "chunks_text_cache.json"
_META_CACHE_PATH = REPO_ROOT / "data" / "chunks_metadata_build.json"


@lru_cache(maxsize=1)
def _load_bm25_index() -> tuple[object, list[str], dict[str, dict]]:
    """Build and cache the BM25 index from the text cache written by ingest.

    Returns (bm25, chunk_ids, metadata_lookup) where:
      - bm25 is a BM25Okapi instance over the corpus
      - chunk_ids[i] maps BM25 document index i to the chunk_id string
      - metadata_lookup maps chunk_id → metadata dict (for building result chunks)

    Raises FileNotFoundError if chunks_text_cache.json is missing.
    Run `python -m src.ingest` to generate it.
    """
    from rank_bm25 import BM25Okapi  # type: ignore[import]

    if not _TEXT_CACHE_PATH.exists():
        raise FileNotFoundError(
            f"BM25 text cache not found: {_TEXT_CACHE_PATH}. "
            "Run: python -m src.ingest"
        )

    text_cache: dict[str, str] = json.loads(_TEXT_CACHE_PATH.read_text(encoding="utf-8"))
    chunk_ids = list(text_cache.keys())
    tokenized = [doc.lower().split() for doc in text_cache.values()]
    bm25 = BM25Okapi(tokenized)

    # Build metadata lookup for result construction
    metadata_lookup: dict[str, dict] = {}
    if _META_CACHE_PATH.exists():
        for meta in json.loads(_META_CACHE_PATH.read_text(encoding="utf-8")):
            cid = meta["chunk_id"]
            metadata_lookup[cid] = {
                "chunk_id": cid,
                "source_id": meta.get("source_id", ""),
                "source_title": meta.get("title", ""),
                "official_url": meta.get("official_url", ""),
                "section": meta.get("section", "(Section not labeled)"),
                "page_or_anchor": meta.get("page_or_anchor", ""),
                "applies_to": meta.get("applies_to", ""),
                "policy_type": meta.get("policy_type", ""),
                "text": text_cache.get(cid, ""),
            }

    logger.info("BM25 index built: %d documents", len(chunk_ids))
    return bm25, chunk_ids, metadata_lookup


def _bm25_search(query: str, top_k: int, audience_where: dict | None = None) -> list[dict]:
    """Return top_k chunks ranked by BM25 score.

    Returns [] if the text cache is missing or BM25 import fails —
    callers fall back to dense-only retrieval in both cases.
    """
    try:
        bm25, chunk_ids, metadata_lookup = _load_bm25_index()
    except (FileNotFoundError, ImportError) as e:
        logger.warning("BM25 search unavailable: %s", e)
        return []
    except Exception as e:  # Intentional broad catch: BM25 failure must not block retrieval
        logger.warning("BM25 index load failed: %s", e)
        return []

    tokenized_query = query.lower().split()
    scores = bm25.get_scores(tokenized_query)

    if audience_where:
        allowed = set(audience_where.get("applies_to", {}).get("$in", []))
        for i, cid in enumerate(chunk_ids):
            chunk_applies_to = metadata_lookup.get(cid, {}).get("applies_to", "")
            if chunk_applies_to not in allowed:
                scores[i] = 0.0

    # Top-k by descending score, skipping zero-score results
    top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]
    results = []
    for idx in top_indices:
        if scores[idx] <= 0:
            break
        cid = chunk_ids[idx]
        meta = metadata_lookup.get(cid)
        if not meta:
            continue
        chunk = dict(meta)
        chunk["bm25_score"] = float(scores[idx])
        results.append(chunk)

    return results


def _reciprocal_rank_fusion(
    dense_chunks: list[dict],
    sparse_chunks: list[dict],
    top_k: int,
    k: int = 60,
) -> list[dict]:
    """Merge dense and sparse result lists via Reciprocal Rank Fusion.

    RRF score = Σ 1/(k + rank_i) across all lists.
    k=60 is the standard value from Cormack et al. (2009).

    Chunks are identified by chunk_id when available, otherwise by first
    80 chars of text (dense results from upload collections lack chunk_id).
    Each output chunk is tagged with ``_retrieval_method``: "dense", "bm25", or "both".
    """
    all_chunks: dict[str, dict] = {}
    rrf_scores: dict[str, float] = {}
    dense_keys: set[str] = set()
    sparse_keys: set[str] = set()

    def _key(chunk: dict) -> str:
        return chunk.get("chunk_id") or chunk.get("text", "")[:80]

    for rank, chunk in enumerate(dense_chunks, start=1):
        ck = _key(chunk)
        dense_keys.add(ck)
        all_chunks[ck] = chunk
        rrf_scores[ck] = rrf_scores.get(ck, 0.0) + 1.0 / (k + rank)

    for rank, chunk in enumerate(sparse_chunks, start=1):
        ck = _key(chunk)
        sparse_keys.add(ck)
        if ck not in all_chunks:
            all_chunks[ck] = chunk
        rrf_scores[ck] = rrf_scores.get(ck, 0.0) + 1.0 / (k + rank)

    ranked_keys = sorted(rrf_scores, key=lambda c: rrf_scores[c], reverse=True)[:top_k]
    result = []
    for ck in ranked_keys:
        if ck not in all_chunks:
            continue
        chunk = all_chunks[ck]
        in_dense = ck in dense_keys
        in_sparse = ck in sparse_keys
        if in_dense and in_sparse:
            chunk["_retrieval_method"] = "both"
        elif in_dense:
            chunk["_retrieval_method"] = "dense"
        else:
            chunk["_retrieval_method"] = "bm25"
        result.append(chunk)
    return result


def detect_audience(query: str) -> dict | None:
    """Detect grad/undergrad audience from query text. Returns a Chroma where-filter or None."""
    query_lower = query.lower()

    grad_signals = [
        "graduate", "grad student", "master's", "masters", "phd",
        "doctoral", "dissertation", "thesis committee", "graduate school",
    ]
    undergrad_signals = [
        "undergraduate", "undergrad", "freshman", "sophomore", "junior",
        "senior", "bachelor", "baccalaureate", "first-year",
    ]

    # Strip undergrad tokens before checking grad-only signals to avoid
    # "undergraduate" matching the "graduate" substring.
    query_for_grad = query_lower
    for s in undergrad_signals:
        query_for_grad = query_for_grad.replace(s, " ")
    has_grad = any(s in query_for_grad for s in grad_signals)
    has_undergrad = any(s in query_lower for s in undergrad_signals)

    if has_grad and not has_undergrad:
        return {"applies_to": {"$in": ["graduate", "both"]}}
    elif has_undergrad and not has_grad:
        return {"applies_to": {"$in": ["undergraduate", "both"]}}
    return None  # ambiguous or no signal — no filter


def retrieve_policy_chunks_hybrid(
    query: str,
    top_k: int = 4,
    persist_directory: str = CHROMA_PERSIST_DIR,
    collection: _chromadb.Collection | None = None,
    embedding_cache: dict[str, list[float]] | None = None,
    where: dict | None = None,
) -> dict:
    """Hybrid dense + BM25 sparse retrieval with Reciprocal Rank Fusion.

    Runs dense (Chroma) and sparse (BM25) retrieval independently, then
    merges via RRF. Falls back to dense-only if BM25 is unavailable.

    Returns the same shape as retrieve_policy_chunks(): {"chunks": [...]}.
    Chunks from dense retrieval carry the original ``distance`` field;
    BM25-only chunks carry ``bm25_score`` instead and get
    DISTANCE_SENTINEL for any downstream distance gating.
    """
    from src.constants import DISTANCE_SENTINEL  # avoid circular at module level

    # Auto-detect audience filter when caller didn't supply one
    if where is None:
        where = detect_audience(query)

    # Dense retrieval — fetch 2× top_k for RRF pool
    dense_result = retrieve_policy_chunks(
        query=query,
        top_k=top_k * 2,
        persist_directory=persist_directory,
        collection=collection,
        embedding_cache=embedding_cache,
        where=where,
    )
    dense_chunks = dense_result.get("chunks", [])

    bm25_chunks = _bm25_search(query, top_k=top_k * 2, audience_where=where)

    if not bm25_chunks:
        # BM25 unavailable — return dense results trimmed to top_k
        return {"chunks": dense_chunks[:top_k]}

    # Assign DISTANCE_SENTINEL to BM25-only results (no L2 distance from Chroma)
    for chunk in bm25_chunks:
        if "distance" not in chunk:
            chunk["distance"] = DISTANCE_SENTINEL

    merged = _reciprocal_rank_fusion(dense_chunks, bm25_chunks, top_k=top_k)

    logger.info(
        "Hybrid retrieval | query=%r dense=%d bm25=%d merged=%d",
        query[:50], len(dense_chunks), len(bm25_chunks), len(merged),
    )
    return {"chunks": merged}
