"""Shared helper functions for the RAG pipeline.

Extracted from the duplicated logic between run_pipeline() and
run_pipeline_streaming() in answer_pipeline.py. Each function
handles one stage of the pipeline and is testable in isolation.
"""

import hashlib
import logging
import math
import re
from typing import Any

import anthropic

from src.clients import get_anthropic_client
from src.constants import (
    BOOSTED_TOP_K,
    COLLOQUIAL_SOURCE_MAP,
    DISTANCE_SENTINEL,
    EMBEDDING_MODEL,
    FALLBACK_TOP_K,
    GENERATION_MODEL,
    HISTORY_ANSWER_GENERATION,
    HISTORY_TOOL_SELECTION,
    LOG_TRUNCATION_LEN,
    MAX_RETRIEVAL_TOP_K,
    NOT_FOUND_RESPONSE,
    NOT_FOUND_UPLOAD_RESPONSE,
    REFINEMENT_MAX_TOKENS,
    SOURCE_TITLE_BOOST,
    SOURCE_TITLE_STOP_WORDS,
    TOOL_SELECTION_MAX_TOKENS,
    WEAK_RETRIEVAL_THRESHOLD,
)
from src.exceptions import APIAuthenticationError, APIServiceError
from src.logging_utils import log_api_usage
from src.retrieval import retrieve_policy_chunks, retrieve_policy_chunks_hybrid
from src.tool_schema import TOOLS

logger = logging.getLogger(__name__)

_GENERATION_MODEL = GENERATION_MODEL
_EMBEDDING_MODEL = EMBEDDING_MODEL

NOT_FOUND = NOT_FOUND_RESPONSE
NOT_FOUND_UPLOAD = NOT_FOUND_UPLOAD_RESPONSE

# JSON does not support Infinity — clamp sentinel distances to a large finite value.
_DISTANCE_JSON_MAX: float = 9999.0


def _safe_distance(d: float) -> float:
    """Return d clamped to _DISTANCE_JSON_MAX when infinite or NaN."""
    if math.isinf(d) or math.isnan(d):
        return _DISTANCE_JSON_MAX
    return d


_UPLOAD_ONLY_PROMPT_ADDENDUM: str = (
    "\n\nYou are answering from a user-uploaded UNC Charlotte PDF only. "
    "The context passages below come from this uploaded document. "
    "When citing, use the format: [User Upload \u2014 <filename> \u2014 Page N]. "
    "If the uploaded document does not contain sufficient information to answer, "
    "respond with exactly: Not Found in uploaded PDF."
)


# ---------------------------------------------------------------------------
# 2a. Scope gate
# ---------------------------------------------------------------------------

def check_scope_gate(
    question: str,
    mode: str,
    conversation_history: list[dict] | None,
    classify_fn: Any,
    greeting_response: str,
    redirect_catalog: dict[str, dict[str, str]],
) -> dict | None:
    """Run the scope gate and return a short-circuit response dict, or None if allowed.

    Returns a dict matching run_pipeline() shape for greeting/not_found/refusal,
    or None when the question passes the gate and retrieval should proceed.
    The classify_fn parameter avoids importing classify_query_scope directly,
    which would create a circular import.
    """
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD
    scope, refusal_msg, catalog_key = classify_fn(
        question, conversation_history=conversation_history,
    )
    if scope == "greeting":
        logger.info("Scope gate: greeting for question: %s", question[:LOG_TRUNCATION_LEN])
        return {
            "answer": greeting_response,
            "citations": [], "tool_calls": [], "redirect": None,
            "response_type": "greeting",
        }
    if scope == "not_found_topic":
        logger.info("Scope gate: not_found_topic for question: %s", question[:LOG_TRUNCATION_LEN])
        return {
            "answer": not_found_str,
            "citations": [], "tool_calls": [], "redirect": None,
            "response_type": "not_found",
        }
    if scope == "out_of_scope_refusal":
        logger.info("Scope gate: out_of_scope_refusal for question: %s", question[:LOG_TRUNCATION_LEN])
        redirect = redirect_catalog.get(catalog_key) if catalog_key else None
        return {
            "answer": refusal_msg,
            "citations": [], "tool_calls": [], "redirect": redirect,
            "response_type": "refusal",
        }
    if scope == "input_invalid":
        logger.info("Scope gate: input_invalid for question: %s", question[:LOG_TRUNCATION_LEN])
        return {
            "answer": refusal_msg,
            "citations": [], "tool_calls": [], "redirect": None,
            "response_type": "input_invalid",
        }
    return None


# ---------------------------------------------------------------------------
# 2b. Tool selection API call
# ---------------------------------------------------------------------------

def make_tool_selection_call(
    question: str,
    system_prompt: str,
    conversation_history: list[dict] | None,
) -> Any:
    """Build messages from history and make the forced tool-calling API call.

    Returns the raw Anthropic Message response. Raises APIAuthenticationError
    or APIServiceError on API failures — callers must handle these.
    """
    client = get_anthropic_client()
    history = (conversation_history or [])[-HISTORY_TOOL_SELECTION:]
    messages = [*history, {"role": "user", "content": question}]
    try:
        response = client.messages.create(
            model=_GENERATION_MODEL,
            system=system_prompt,
            messages=messages,
            tools=TOOLS,
            tool_choice={"type": "any"},
            max_tokens=TOOL_SELECTION_MAX_TOKENS,
            temperature=0,
        )
        log_api_usage(response, call_type="tool_selection")
        return response
    except anthropic.AuthenticationError as e:
        logger.error("Anthropic authentication failed: %s", e)
        raise APIAuthenticationError(
            "Service configuration error — API key may be missing or invalid."
        ) from e
    except anthropic.RateLimitError as e:
        logger.warning("Anthropic rate limit: %s", e)
        raise APIServiceError("Service busy. Please try again in a moment.") from e
    except anthropic.APIStatusError as e:
        logger.error("Anthropic API status %s: %s", e.status_code, e)
        raise APIServiceError("Service temporarily unavailable.") from e
    except anthropic.APIConnectionError as e:
        logger.error("Cannot reach Anthropic API: %s", e)
        raise APIServiceError("Cannot reach the AI service.") from e


# ---------------------------------------------------------------------------
# 2c. Parse tool response
# ---------------------------------------------------------------------------

def parse_tool_response(response: Any) -> tuple[Any | None, dict | None]:
    """Extract the tool_use block from an API response.

    Returns (tool_use_block, tool_call_info) where tool_use_block is the
    raw block object and tool_call_info is the serialisable dict.
    Returns (None, None) if no tool_use block is found.
    """
    tool_use_block = None
    for block in response.content:
        if block.type == "tool_use":
            tool_use_block = block
            break

    if tool_use_block is None:
        logger.warning("No tool_use block in response")
        return None, None

    tool_call_info = {
        "name": tool_use_block.name,
        "input": tool_use_block.input,
        "id": tool_use_block.id,
    }
    return tool_use_block, tool_call_info


# ---------------------------------------------------------------------------
# 2d. Clarification dispatch
# ---------------------------------------------------------------------------

def handle_clarification_tool(
    tool_input: dict,
    tool_call_info: dict,
) -> dict:
    """Build a response dict for the clarify_question tool."""
    clarification = tool_input.get("clarification", "")
    return {
        "answer": clarification,
        "citations": [],
        "tool_calls": [tool_call_info],
        "redirect": None,
        "response_type": "clarification",
    }


# ---------------------------------------------------------------------------
# 2e-pre. Source-title keyword boosting
# ---------------------------------------------------------------------------

_TITLE_WORD_RE = re.compile(r"[a-z]+")


def _detect_boosted_titles(
    chunks: list[dict], query: str,
) -> set[str]:
    """Identify source titles whose distinctive keywords appear in the query.

    Two detection passes:

    1. Colloquial synonym map (COLLOQUIAL_SOURCE_MAP): maps everyday student
       phrases (e.g. "dean's list", "cheating", "kicked out") to the canonical
       source title substring. This fires for colloquial queries that would
       otherwise fail the keyword-overlap test.

    2. Word-overlap: extracts distinctive keywords from each retrieved chunk's
       source_title (excluding stop words) and checks for overlap with query
       words. This handles direct title mentions (e.g. "integrity" → "Academic
       Integrity", "withdrawal" → "Withdrawal").

    Returns a set of source_title strings (from the chunks list) that should
    receive targeted secondary retrieval and re-ranking.
    """
    query_lower = query.lower()
    query_words = set(_TITLE_WORD_RE.findall(query_lower))
    boosted: set[str] = set()

    # Pass 1: colloquial synonym map — fast substring match against known phrases
    for phrase, canonical_title_substr in COLLOQUIAL_SOURCE_MAP.items():
        if phrase in query_lower:
            # Find any chunk whose source_title contains the canonical substring
            for chunk in chunks:
                if canonical_title_substr.lower() in chunk.get("source_title", "").lower():
                    boosted.add(chunk["source_title"])
                    break

    # Pass 2: distinctive title-keyword overlap
    for chunk in chunks:
        title = chunk.get("source_title", "")
        title_words = set(_TITLE_WORD_RE.findall(title.lower()))
        distinctive = title_words - SOURCE_TITLE_STOP_WORDS
        if distinctive & query_words:
            boosted.add(title)

    return boosted


def _boost_by_source_title(
    chunks: list[dict], boosted_titles: set[str],
) -> list[dict]:
    """Re-rank chunks by applying a distance bonus to chunks from boosted sources.

    Original distance values are preserved — only the sort order changes.
    """
    if not chunks or not boosted_titles:
        return chunks

    logger.debug("Source-title boost applied to: %s", boosted_titles)

    def _sort_key(chunk: dict) -> float:
        dist = chunk.get("distance", DISTANCE_SENTINEL)
        if chunk.get("source_title", "") in boosted_titles:
            return dist - SOURCE_TITLE_BOOST
        return dist

    return sorted(chunks, key=_sort_key)


# ---------------------------------------------------------------------------
# 2e-pre2. Context-aware refinement prompt builder
# ---------------------------------------------------------------------------

def _build_refinement_prompt(
    original_query: str,
    chunks: list[dict],
    best_distance: float,
) -> str:
    """Build a context-aware query refinement prompt for two-round retrieval.

    Unlike a blind rewrite request, this prompt includes:
    - The top retrieved chunk's section name and source title
    - The actual L2 distance (so the model knows how weak the match is)
    - Instruction to use terminology from policy documents

    This enables informed vocabulary correction (e.g. "dean's list" → "academic
    distinctions") rather than synonymous paraphrasing.

    Args:
        original_query: The original search query that produced weak results.
        chunks: The retrieved chunks (best chunk is selected by distance).
        best_distance: The lowest L2 distance found, already computed by caller.

    Returns:
        A refinement prompt string.
    """
    # Use the chunk with the smallest real L2 distance as context signal
    real_chunks = [c for c in chunks if c.get("distance", float("inf")) < 100]
    if real_chunks:
        best_chunk = min(real_chunks, key=lambda c: c.get("distance", float("inf")))
    else:
        best_chunk = chunks[0] if chunks else {}

    section = best_chunk.get("section", "(unknown section)")
    source = best_chunk.get("source_title", "(unknown source)")

    return (
        f"The search query '{original_query}' retrieved content about "
        f"'{section}' from '{source}' with a distance of {best_distance:.3f}. "
        f"This suggests a vocabulary mismatch between the query and the "
        f"UNC Charlotte policy document terminology. "
        f"Rewrite the query using precise terminology that would appear in "
        f"official UNC Charlotte academic policy documents. "
        f"Return only the rewritten query, no explanation."
    )


# ---------------------------------------------------------------------------
# 2e. Retrieve chunks (upload or official, with two-round fallback)
# ---------------------------------------------------------------------------

def retrieve_chunks_for_query(
    retrieval_query: str,
    mode: str,
    top_k_override: int | None,
    tool_input_top_k: int,
    collection: Any | None,
    embedding_cache: dict | None,
    upload_collection: Any | None,
    upload_filename: str,
    retrieve_upload_fn: Any,
    audience_where: dict | None = None,
) -> tuple[list[dict], dict, str]:
    """Run retrieval for the given query, with two-round fallback for official mode.

    Parameters mirror the retrieval section of run_pipeline(). The
    retrieve_upload_fn parameter avoids a circular import from
    answer_pipeline._retrieve_upload_chunks.

    Returns (all_chunks, retrieval_meta, active_prompt_addendum) where
    active_prompt_addendum is either "" for official or the upload addendum string.
    The retrieval_query inside retrieval_meta may differ from the input if
    round 2 fired and produced better results.
    """
    if mode == "upload":
        upload_chunks = retrieve_upload_fn(
            retrieval_query, upload_collection, upload_filename, embedding_cache,
        )
        retrieval_meta = {
            "retrieval_query": retrieval_query,
            "chunk_count": len(upload_chunks),
            "chunk_distances": [round(_safe_distance(uc.get("distance", 0.0)), 4) for uc in upload_chunks],
            "sources_used": [upload_filename] if upload_chunks else [],
            "model": _GENERATION_MODEL,
            "embedding_model": _EMBEDDING_MODEL,
        }
        return upload_chunks, retrieval_meta, _UPLOAD_ONLY_PROMPT_ADDENDUM
    else:
        # Official mode — cap top_k to MAX_RETRIEVAL_TOP_K regardless of tool input
        _raw_top_k = top_k_override if top_k_override is not None else tool_input_top_k
        effective_top_k = min(_raw_top_k, MAX_RETRIEVAL_TOP_K)
        if effective_top_k != _raw_top_k:
            logger.debug("top_k capped: %d → %d", _raw_top_k, effective_top_k)
        hybrid_kwargs: dict = dict(
            query=retrieval_query,
            top_k=effective_top_k,
            collection=collection,
            embedding_cache=embedding_cache,
        )
        if audience_where is not None:
            hybrid_kwargs["where"] = audience_where
        retrieval_result = retrieve_policy_chunks_hybrid(**hybrid_kwargs)
        chunks = retrieval_result.get("chunks", [])
        for chunk in chunks:
            chunk["source_type"] = "official"

        if logger.isEnabledFor(logging.DEBUG):
            logger.debug("Official retrieval | query=%r top_k=%d chunks=%d",
                         retrieval_query, effective_top_k, len(chunks))
            for _i, _c in enumerate(chunks):
                logger.debug(
                    "  chunk[%d] dist=%.4f | %s / %s / %s",
                    _i, _c.get("distance", float("nan")),
                    _c.get("source_title", ""),
                    _c.get("section", ""),
                    _c.get("page_or_anchor", ""),
                )

        # Source-title keyword boosting: when the query mentions a source
        # by name (e.g. "integrity"), do a targeted secondary retrieval
        # filtered to that source, merge with general results, then re-rank.
        boosted_titles = _detect_boosted_titles(chunks, retrieval_query)
        if boosted_titles:
            def _chunk_hash(text: str) -> str:
                return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()

            existing_ids = {_chunk_hash(c.get("text", "")) for c in chunks}
            for title in boosted_titles:
                targeted = retrieve_policy_chunks(
                    query=retrieval_query,
                    top_k=effective_top_k * 2,
                    collection=collection,
                    embedding_cache=embedding_cache,
                    where={"title": title},
                )
                for tc in targeted.get("chunks", []):
                    _h = _chunk_hash(tc.get("text", ""))
                    if _h not in existing_ids:
                        tc["source_type"] = "official"
                        chunks.append(tc)
                        existing_ids.add(_h)
            logger.debug(
                "Targeted retrieval for %s added %d chunks (total=%d)",
                boosted_titles, len(chunks) - effective_top_k, len(chunks),
            )

        chunks = _boost_by_source_title(chunks, boosted_titles)
        result_top_k = BOOSTED_TOP_K if boosted_titles else effective_top_k
        chunks = chunks[:result_top_k]

        retrieval_meta = {
            "retrieval_query": retrieval_query,
            "chunk_count": len(chunks),
            "chunk_distances": [round(_safe_distance(c.get("distance", 0.0)), 4) for c in chunks],
            "sources_used": list(dict.fromkeys(c.get("source_title", "") for c in chunks)),
            "model": _GENERATION_MODEL,
            "embedding_model": _EMBEDDING_MODEL,
        }

        if not chunks:
            return chunks, retrieval_meta, ""

        # Two-round retrieval: reformulate query when best distance is weak.
        # Uses a context-aware prompt that tells the model WHAT was retrieved
        # and HOW weak the match was, enabling informed vocabulary correction
        # rather than blind paraphrasing.
        best_distance = min(
            (c.get("distance", DISTANCE_SENTINEL) for c in chunks), default=DISTANCE_SENTINEL
        )
        if best_distance > WEAK_RETRIEVAL_THRESHOLD and len(chunks) > 0:
            client = get_anthropic_client()
            refinement_prompt = _build_refinement_prompt(retrieval_query, chunks, best_distance)
            refinement = client.messages.create(
                model=_GENERATION_MODEL,
                max_tokens=REFINEMENT_MAX_TOKENS,
                temperature=0,
                messages=[{"role": "user", "content": refinement_prompt}]
            )
            log_api_usage(refinement, call_type="query_refinement")
            refined_query = refinement.content[0].text.strip()
            fallback_result = retrieve_policy_chunks(
                query=refined_query,
                top_k=FALLBACK_TOP_K,
                collection=collection,
                embedding_cache=embedding_cache,
            )
            fallback_chunks = fallback_result.get("chunks", [])
            fallback_best = min(
                (c.get("distance", DISTANCE_SENTINEL) for c in fallback_chunks),
                default=DISTANCE_SENTINEL
            )
            if fallback_best < best_distance:
                chunks = fallback_chunks
                for chunk in chunks:
                    chunk["source_type"] = "official"
                retrieval_meta["retrieval_query"] = refined_query
                retrieval_meta["chunk_count"] = len(chunks)
                retrieval_meta["chunk_distances"] = [
                    round(_safe_distance(c.get("distance", 0.0)), 4) for c in chunks
                ]
                retrieval_meta["sources_used"] = list(
                    dict.fromkeys(c.get("source_title", "") for c in chunks)
                )
                logger.info(
                    "retrieval: round 2 used (%.3f < %.3f)",
                    fallback_best, best_distance
                )

        # Group by source document, preserving relevance order
        chunks = group_chunks_by_source(chunks)
        return chunks, retrieval_meta, ""


# ---------------------------------------------------------------------------
# 2f. Source grouping
# ---------------------------------------------------------------------------

def group_chunks_by_source(chunks: list[dict]) -> list[dict]:
    """Group chunks by source_id, preserving first-appearance order.

    Within each source group, chunks are sorted by (section, original_index).
    This keeps related chunks together for coherent context presentation.
    """
    first_pos: dict[str, int] = {}
    groups: dict[str, list[tuple[int, dict]]] = {}
    for idx, chunk in enumerate(chunks):
        sid = chunk["source_id"]
        if sid not in first_pos:
            first_pos[sid] = idx
            groups[sid] = []
        groups[sid].append((idx, chunk))
    for sid in groups:
        groups[sid].sort(key=lambda t: (t[1]["section"], t[0]))
    source_order = sorted(first_pos, key=lambda s: first_pos[s])
    return [chunk for sid in source_order for _, chunk in groups[sid]]


# ---------------------------------------------------------------------------
# 2g. Build answer messages
# ---------------------------------------------------------------------------

def build_answer_messages(
    question: str,
    response: Any,
    tool_use_block: Any,
    context_string: str,
    conversation_history: list[dict] | None,
) -> list[dict]:
    """Construct the messages array for the final answer generation call.

    Includes truncated conversation history, the current question,
    the assistant's tool call, and the tool result with formatted context.
    """
    history = (conversation_history or [])[-HISTORY_ANSWER_GENERATION:]
    return [
        *history,
        {"role": "user", "content": question},
        {"role": "assistant", "content": response.content},
        {
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": tool_use_block.id,
                "content": context_string,
            }],
        },
    ]
