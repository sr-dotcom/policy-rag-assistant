"""Shared helper functions for the RAG pipeline.

Each function handles one stage of the pipeline and is testable in isolation.
"""

import logging
import re
from typing import Any

import anthropic

from src.clients import get_anthropic_client
from src.constants import (
    COLLOQUIAL_SOURCE_MAP,
    DISTANCE_SENTINEL,
    GENERATION_MODEL,
    HISTORY_ANSWER_GENERATION,
    HISTORY_TOOL_SELECTION,
    SOURCE_TITLE_BOOST,
    SOURCE_TITLE_STOP_WORDS,
    TOOL_SELECTION_MAX_TOKENS,
)
from src.exceptions import APIAuthenticationError, APIServiceError
from src.logging_utils import log_api_usage
from src.tool_schema import TOOLS

logger = logging.getLogger(__name__)

_GENERATION_MODEL = GENERATION_MODEL

_UPLOAD_ONLY_PROMPT_ADDENDUM: str = (
    "\n\nYou are answering from a user-uploaded UNC Charlotte PDF only. "
    "The context passages below come from this uploaded document. "
    "When citing, use the format: [User Upload \u2014 <filename> \u2014 Page N]. "
    "If the uploaded document does not contain sufficient information to answer, "
    "respond with exactly: Not Found in uploaded PDF."
)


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
# Not-found topic suggestions
# ---------------------------------------------------------------------------

_DEFAULT_SUGGESTED_TOPICS: list[str] = ["Academic Standing", "Grade Appeals", "Withdrawal"]


def derive_suggested_topics(question: str) -> list[str]:
    """Return up to 3 relevant topic names matched from the question via COLLOQUIAL_SOURCE_MAP.

    Falls back to _DEFAULT_SUGGESTED_TOPICS when no phrase matches.
    """
    q_lower = question.lower()
    seen: list[str] = []
    for phrase, source in COLLOQUIAL_SOURCE_MAP.items():
        if phrase in q_lower and source not in seen:
            seen.append(source)
            if len(seen) >= 3:
                break
    return seen or _DEFAULT_SUGGESTED_TOPICS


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
    # Wrap context with completeness boundary markers so the model doesn't
    # attempt a follow-up retrieval call (which tool_choice=none would block,
    # causing content=[]).
    wrapped_context = (
        "RETRIEVED CONTEXT (all results returned):\n\n"
        + context_string
        + "\n\n[End of retrieved context. No additional results available.]"
    )
    return [
        *history,
        {"role": "user", "content": question},
        {"role": "assistant", "content": [
            # Only include the specific tool_use_block we're answering. If the
            # tool-selection response has multiple tool_use blocks (model called
            # the tool twice), including all of them would require a tool_result
            # for each, causing an API 400. We answer only the primary call.
            {"type": "tool_use", "id": tool_use_block.id, "name": tool_use_block.name, "input": tool_use_block.input},
        ]},
        {
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": tool_use_block.id,
                "content": wrapped_context,
            }],
        },
    ]
