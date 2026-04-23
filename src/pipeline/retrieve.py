"""Retrieve phase module for the canonical pipeline (M002 S02).

retrieve() is a generator that orchestrates hybrid retrieval, source-title
boost, and citation building.  It yields exactly one MetaEvent ONLY after
chunks are confirmed non-empty.  The empty-chunk path returns a
RetrieveResult(chunks=[]) without yielding — this is the contract the S03
orchestrator's pre-meta fallback depends on.

EmbeddingError propagates unwrapped before any yield.

Two-round LLM query refinement is intentionally NOT implemented here; that
belongs in src/pipeline/refine.py (S03).
"""

from __future__ import annotations

import math
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

from src.constants import (
    BOOSTED_TOP_K,
    EMBEDDING_MODEL,
    GENERATION_MODEL,
    MAX_RETRIEVAL_TOP_K,
)
from src.context_builder import _build_citations, _retrieve_upload_chunks
from src.pipeline.emit import MetaEvent
from src.pipeline_helpers import (
    _UPLOAD_ONLY_PROMPT_ADDENDUM,
    _boost_by_source_title,
    _detect_boosted_titles,
    group_chunks_by_source,
)
from src.retrieval import retrieve_policy_chunks_hybrid

_DISTANCE_JSON_MAX: float = 9999.0


def _safe_distance(d: float) -> float:
    if math.isinf(d) or math.isnan(d):
        return _DISTANCE_JSON_MAX
    return d


@dataclass
class RetrieveResult:
    chunks: list[dict]
    retrieval_meta: dict
    prompt_addendum: str
    tool_call_info: dict


def retrieve(
    question: str,
    retrieval_query: str,
    mode: str,
    top_k: int,
    audience_where: dict | None,
    collection: Any | None,
    embedding_cache: dict | None,
    upload_collection: Any | None,
    upload_filename: str,
    tool_call_info: dict,
    retrieve_upload_fn: Any = _retrieve_upload_chunks,
) -> Generator[MetaEvent, None, RetrieveResult]:
    """Hybrid retrieval generator; yields one MetaEvent only when chunks are found.

    Yields:
        MetaEvent — emitted once, only when chunks is non-empty.

    Returns (via StopIteration.value):
        RetrieveResult — always returned; chunks=[] when nothing was found.

    Raises:
        EmbeddingError — propagates unwrapped from retrieve_policy_chunks_hybrid,
            before any yield.
    """
    if mode == "upload":
        upload_chunks = retrieve_upload_fn(
            retrieval_query, upload_collection, upload_filename, embedding_cache,
        )
        retrieval_meta: dict = {
            "retrieval_query": retrieval_query,
            "chunk_count": len(upload_chunks),
            "chunk_distances": [
                round(_safe_distance(uc.get("distance", 0.0)), 4) for uc in upload_chunks
            ],
            "sources_used": [upload_filename] if upload_chunks else [],
            "model": GENERATION_MODEL,
            "embedding_model": EMBEDDING_MODEL,
        }
        if not upload_chunks:
            return RetrieveResult(
                chunks=[],
                retrieval_meta=retrieval_meta,
                prompt_addendum=_UPLOAD_ONLY_PROMPT_ADDENDUM,
                tool_call_info=tool_call_info,
            )
        citations = _build_citations(upload_chunks)
        yield MetaEvent(
            citations=citations,
            retrieval_meta=retrieval_meta,
            tool_calls=[tool_call_info],
            response_type="answer",
            redirect=None,
        )
        return RetrieveResult(
            chunks=upload_chunks,
            retrieval_meta=retrieval_meta,
            prompt_addendum=_UPLOAD_ONLY_PROMPT_ADDENDUM,
            tool_call_info=tool_call_info,
        )

    # Official mode — EmbeddingError propagates unwrapped from here
    effective_top_k = min(top_k, MAX_RETRIEVAL_TOP_K)
    hybrid_kwargs: dict = dict(
        query=retrieval_query,
        top_k=effective_top_k,
        collection=collection,
        embedding_cache=embedding_cache,
    )
    if audience_where is not None:
        hybrid_kwargs["where"] = audience_where

    retrieval_result = retrieve_policy_chunks_hybrid(**hybrid_kwargs)
    chunks: list[dict] = retrieval_result.get("chunks", [])
    for chunk in chunks:
        chunk["source_type"] = "official"

    boosted_titles = _detect_boosted_titles(chunks, retrieval_query)
    chunks = _boost_by_source_title(chunks, boosted_titles)
    result_top_k = BOOSTED_TOP_K if boosted_titles else effective_top_k
    chunks = chunks[:result_top_k]
    chunks = group_chunks_by_source(chunks)

    retrieval_meta = {
        "retrieval_query": retrieval_query,
        "chunk_count": len(chunks),
        "chunk_distances": [
            round(_safe_distance(c.get("distance", 0.0)), 4) for c in chunks
        ],
        "sources_used": list(dict.fromkeys(c.get("source_title", "") for c in chunks)),
        "model": GENERATION_MODEL,
        "embedding_model": EMBEDDING_MODEL,
    }

    if not chunks:
        return RetrieveResult(
            chunks=[],
            retrieval_meta=retrieval_meta,
            prompt_addendum="",
            tool_call_info=tool_call_info,
        )

    citations = _build_citations(chunks)
    yield MetaEvent(
        citations=citations,
        retrieval_meta=retrieval_meta,
        tool_calls=[tool_call_info],
        response_type="answer",
        redirect=None,
    )
    return RetrieveResult(
        chunks=chunks,
        retrieval_meta=retrieval_meta,
        prompt_addendum="",
        tool_call_info=tool_call_info,
    )
