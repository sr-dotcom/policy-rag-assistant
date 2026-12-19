"""Context formatting and citation building for the RAG pipeline."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import openai

from src.constants import (
    DISTANCE_SENTINEL,
    UPLOAD_DISTANCE_THRESHOLD,
    UPLOAD_TOP_K,
)
from src.exceptions import EmbeddingError
from src.retrieval import retrieve_policy_chunks

if TYPE_CHECKING:
    from src.pdf_utils import UploadIndex

logger = logging.getLogger(__name__)


def _format_context(chunks: list[dict]) -> str:
    """Format chunks into a labeled context string for the model."""
    parts = []
    for chunk in chunks:
        if chunk.get("source_type") == "user_upload":
            header = (
                f"[User Upload \u2014 {chunk.get('filename', 'uploaded.pdf')} "
                f"\u2014 {chunk['page_or_anchor']}]"
            )
        else:
            _page = chunk["page_or_anchor"]
            if _page:
                header = (
                    f"[Official UNC Source: {chunk['source_title']} \u2014 "
                    f"{chunk['section']} \u2014 "
                    f"{_page}]"
                )
            else:
                header = (
                    f"[Official UNC Source: {chunk['source_title']} \u2014 "
                    f"{chunk['section']}]"
                )
        parts.append(f"{header}\n{chunk['text']}")
    return "\n\n".join(parts)


def _build_citations(chunks: list[dict]) -> list[dict]:
    """Build deduplicated citation list from chunks, respecting source_type."""
    seen: set[tuple] = set()
    citations: list[dict] = []
    for chunk in chunks:
        if chunk.get("source_type") == "user_upload":
            key = ("user_upload", chunk.get("filename", ""), chunk["page_or_anchor"])
        else:
            key = (chunk["source_title"], chunk["section"], chunk["page_or_anchor"])
        if key in seen:
            continue
        seen.add(key)
        if chunk.get("source_type") == "user_upload":
            citations.append({
                "source_id": "user_upload",
                "source_title": "User Upload",
                "official_url": "",
                "section": chunk.get("filename", "uploaded.pdf"),
                "page_or_anchor": chunk["page_or_anchor"],
                "source_type": "user_upload",
                "filename": chunk.get("filename", ""),
                "source_text": chunk.get("text", ""),
                "policy_type": "",
                "citation": (
                    f"User Upload \u2014 "
                    f"{chunk.get('filename', '')} \u2014 "
                    f"{chunk['page_or_anchor']}"
                ),
            })
        else:
            citations.append({
                "source_id": chunk.get("source_id", ""),
                "source_title": chunk["source_title"],
                "official_url": chunk.get("official_url", ""),
                "section": chunk["section"],
                "page_or_anchor": chunk["page_or_anchor"],
                "source_type": "official",
                "policy_type": chunk.get("policy_type", ""),
                "source_text": chunk.get("text", ""),
                "citation": (
                    f"{chunk['source_title']} \u2014 "
                    f"{chunk['section']} \u2014 "
                    f"{chunk['page_or_anchor']}"
                ),
            })
    return citations


def _retrieve_upload_chunks(
    query: str,
    upload_collection: UploadIndex | None,
    upload_filename: str,
    embedding_cache: dict[str, list[float]] | None = None,
) -> list[dict]:
    """Retrieve chunks from an uploaded PDF, tag them, and filter by relevance."""
    if upload_collection is None:
        return []
    try:
        if upload_collection.count() == 0:
            return []
    except Exception as e:
        logger.debug("Upload collection count check failed: %s", e)
        return []
    try:
        result = retrieve_policy_chunks(
            query=query, top_k=UPLOAD_TOP_K,
            collection=upload_collection,
            embedding_cache=embedding_cache,
        )
        upload_chunks = result.get("chunks", [])
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Upload retrieval | query=%r top_k=5 raw_chunks=%d threshold=%.2f",
                query, len(upload_chunks), UPLOAD_DISTANCE_THRESHOLD,
            )
            for _i, _uc in enumerate(upload_chunks):
                logger.debug(
                    "  upload_chunk[%d] dist=%.4f | %s / %s",
                    _i,
                    _uc.get("distance", float("nan")),
                    _uc.get("section", ""),
                    _uc.get("page_or_anchor", ""),
                )
        pre_filter_count = len(upload_chunks)
        upload_chunks = [
            uc for uc in upload_chunks
            if uc.get("distance", DISTANCE_SENTINEL) <= UPLOAD_DISTANCE_THRESHOLD
        ]
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Upload threshold filter | before=%d after=%d (dropped %d)",
                pre_filter_count, len(upload_chunks), pre_filter_count - len(upload_chunks),
            )
        for uc in upload_chunks:
            uc["source_type"] = "user_upload"
            uc["source_title"] = "User Upload"
            uc["official_url"] = ""
            uc["filename"] = upload_filename
        if not upload_chunks:
            logger.info("Upload chunks dropped: all below relevance threshold.")
        return upload_chunks
    except EmbeddingError:
        raise  # a failed service is not an empty search
    except (openai.OpenAIError, Exception) as e:
        logger.warning("Upload chunk retrieval failed: %s", e)
        return []
