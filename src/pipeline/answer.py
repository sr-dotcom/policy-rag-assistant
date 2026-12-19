"""src/pipeline/answer.py — canonical pipeline orchestrator (M002 S03/T04).

Composes: scope → tool-selection → retrieve → assess →
          [refine → re-retrieve → re-assess if LOW] → generate.

S04 route handlers drain this generator for both /api/query and /api/query/stream.
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Any

from src.constants import DEFAULT_TOP_K, NOT_FOUND_RESPONSE, NOT_FOUND_UPLOAD_RESPONSE
from src.exceptions import EmbeddingError
from src.logging_utils import new_request_id
from src.pipeline.assess import Confidence, assess
from src.pipeline.emit import CompleteEvent, ErrorEvent, Event, MetaEvent
from src.pipeline.generate import generate
from src.pipeline.refine import refine
from src.pipeline.retrieve import RetrieveResult, retrieve
from src.pipeline.scope import ScopeResult, scope
from src.pipeline_helpers import (
    derive_suggested_topics,
    make_tool_selection_call,
    parse_tool_response,
)

logger = logging.getLogger(__name__)

_CONFIDENCE_REASONING: dict[str, str] = {
    "HIGH": "Top result is a strong semantic match.",
    "GOOD": "Top result is a reasonable match; answer may be partial.",
    "LOW": "Low confidence — answer may be incomplete or not fully covered by the indexed sources.",
}

# BM25 sentinel distance value (chunks from BM25-only arm have no L2 distance)
_BM25_SENTINEL_THRESHOLD: float = 50.0


def _build_retrieval_explanation(
    chunks: list[dict], retrieval_query: str, confidence: Confidence,
) -> dict:
    """Build the retrieval_explanation payload attached to MetaEvent."""
    tier = confidence.name  # "HIGH", "GOOD", or "LOW"
    chunk_rows = [
        {
            "source_title": c.get("source_title", ""),
            "section": c.get("section", ""),
            "distance": (
                round(c["distance"], 4)
                if c.get("distance") is not None and c["distance"] < _BM25_SENTINEL_THRESHOLD
                else None
            ),
            "method": c.get("_retrieval_method", "dense"),
            "in_context": True,
        }
        for c in chunks
    ]
    return {
        "retrieval_query": retrieval_query,
        "confidence_tier": tier.lower(),
        "confidence_reasoning": _CONFIDENCE_REASONING.get(tier, ""),
        "chunks": chunk_rows,
    }


# Map internal scope labels to wire response_type values (matches legacy check_scope_gate).
_SCOPE_RESPONSE_TYPES: dict[str, str] = {
    "greeting": "greeting",
    "not_found_topic": "not_found",
    "out_of_scope_refusal": "refusal",
    "input_invalid": "input_invalid",
}


def answer(
    question: str,
    mode: str = "official",
    conversation_history: list[dict] | None = None,
    collection: Any = None,
    embedding_cache: dict | None = None,
    upload_collection: Any = None,
    upload_filename: str = "",
    audience_where: dict | None = None,
    top_k_override: int | None = None,
) -> Generator[Event, None, None]:
    """Canonical streaming entry point for policy Q&A.

    Yields:
        MetaEvent → TokenEvent(s) → DoneEvent  — happy path
        CompleteEvent                           — scope gate / tool error /
                                                  empty retrieve / pre-meta fallback
    """
    new_request_id()
    not_found_str = NOT_FOUND_UPLOAD_RESPONSE if mode == "upload" else NOT_FOUND_RESPONSE
    top_k: int = top_k_override if top_k_override is not None else DEFAULT_TOP_K

    # 1. Scope gate — deterministic early exit before any API call
    scope_result: ScopeResult | None = scope(question, conversation_history)
    if scope_result is not None:
        response_type = _SCOPE_RESPONSE_TYPES.get(scope_result.label, scope_result.label)
        yield CompleteEvent(
            answer=scope_result.response,
            citations=[],
            tool_calls=[],
            redirect=scope_result.redirect,
            response_type=response_type,
            retrieval_meta=None,
            suggested_topics=derive_suggested_topics(question) if response_type == "not_found" else [],
        )
        return

    # 2. Tool selection — forced retrieve_policy_chunks call
    from src.pipeline.generate import _load_system_prompt

    system_prompt = _load_system_prompt()
    try:
        response = make_tool_selection_call(question, system_prompt, conversation_history)
    except Exception:
        yield CompleteEvent(
            answer=not_found_str,
            citations=[],
            tool_calls=[],
            redirect=None,
            response_type="not_found",
            retrieval_meta=None,
            suggested_topics=derive_suggested_topics(question),
        )
        return

    tool_use_block, tool_call_info = parse_tool_response(response)
    if tool_use_block is None or tool_use_block.name != "retrieve_policy_chunks":
        yield CompleteEvent(
            answer=not_found_str,
            citations=[],
            tool_calls=[tool_call_info] if tool_call_info else [],
            redirect=None,
            response_type="not_found",
            retrieval_meta=None,
            suggested_topics=derive_suggested_topics(question),
        )
        return

    retrieval_query: str = tool_use_block.input["query"]

    # 3. First retrieval pass — drain generator, capture MetaEvent via StopIteration.value
    _meta: MetaEvent | None = None
    _retrieve_gen = retrieve(
        question, retrieval_query, mode, top_k, audience_where,
        collection, embedding_cache, upload_collection, upload_filename, tool_call_info,
    )
    try:
        while True:
            _event = next(_retrieve_gen)
            if isinstance(_event, MetaEvent):
                _meta = _event
    except StopIteration as _stop:
        _result: RetrieveResult = _stop.value if _stop.value is not None else RetrieveResult(
            chunks=[],
            retrieval_meta={"retrieval_query": retrieval_query, "chunk_count": 0,
                            "chunk_distances": [], "sources_used": []},
            prompt_addendum="",
            tool_call_info=tool_call_info,
        )
    except EmbeddingError as e:
        logger.error("Embedding service unavailable (answer/first-retrieve): %s", e)
        yield ErrorEvent(error=str(e))
        return

    if not _result.chunks:
        yield CompleteEvent(
            answer=not_found_str,
            citations=[],
            tool_calls=[tool_call_info],
            redirect=None,
            response_type="not_found",
            retrieval_meta=_result.retrieval_meta,
            suggested_topics=derive_suggested_topics(question),
        )
        return

    # 4. Confidence assessment (before MetaEvent so we can attach explanation)
    confidence: Confidence = assess(_result.chunks, retrieval_query)

    # 5. Optional refinement loop (LOW confidence only)
    if confidence == Confidence.LOW:
        refined_query = refine(retrieval_query, _result.chunks, confidence)
        if refined_query is not None:
            _retrieve_gen2 = retrieve(
                question, refined_query, mode, top_k, audience_where,
                collection, embedding_cache, upload_collection, upload_filename, tool_call_info,
            )
            _meta2: MetaEvent | None = None
            _result2: RetrieveResult | None = None
            try:
                while True:
                    _event2 = next(_retrieve_gen2)
                    if isinstance(_event2, MetaEvent):
                        _meta2 = _event2
            except StopIteration as _stop2:
                _result2 = _stop2.value if _stop2.value is not None else None
            except EmbeddingError as e:
                logger.error("Embedding service unavailable (answer/refine-retrieve): %s", e)
                yield ErrorEvent(error=str(e))
                return
            if _result2 is not None and _result2.chunks:
                # Switch all three together: the one MetaEvent must describe the chunks Claude gets.
                _result, _meta, retrieval_query = _result2, _meta2, refined_query
                confidence = assess(_result.chunks, retrieval_query)

    # Emit the ONE MetaEvent for this request before any tokens
    if _meta is not None:
        _meta.retrieval_explanation = _build_retrieval_explanation(
            _result.chunks, retrieval_query, confidence
        )
        yield _meta

    # 6. Streaming generation — yields TokenEvent(s) + DoneEvent, or single CompleteEvent
    yield from generate(
        question,
        _result.chunks,
        confidence,
        conversation_history,
        retrieval_meta=_result.retrieval_meta,
        tool_response=response,
        tool_use_block=tool_use_block,
        tool_call_info=tool_call_info,
        mode=mode,
        prompt_addendum=_result.prompt_addendum,
        collection=collection,
        embedding_cache=embedding_cache,
        upload_collection=upload_collection,
        upload_filename=upload_filename,
        top_k_override=top_k_override,
    )
