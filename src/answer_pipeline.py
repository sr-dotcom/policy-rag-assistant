"""Answer pipeline: tool-calling RAG with citation enforcement.

API calls per answerable question (worst case):
1. Tool selection          — Anthropic (choose retrieve tool + formulate query)
2. Context scope check     — Anthropic (10-token yes/no, only if ambiguous + history)
3. Query refinement        — Anthropic (60-token rewrite, only if weak retrieval distance)
4. Answer generation       — Anthropic (main response with citations)
5. Follow-up suggestions   — Anthropic (120-token suggestion list)
6. Embedding               — OpenAI (query embedding for retrieval)
7. Embedding (round 2)     — OpenAI (only if query refinement triggered)

Worst case: 5 Anthropic + 2 OpenAI = 7 API calls per question.
Typical case: 3 Anthropic + 1 OpenAI = 4 API calls.
"""

from __future__ import annotations

import functools
import json
import logging
import time
from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING

import anthropic

from dotenv import load_dotenv

if TYPE_CHECKING:
    import chromadb

from src.clients import get_anthropic_client
from src.constants import (
    ANSWER_GENERATION_MAX_TOKENS,
    DEFAULT_TOP_K,
    EMBEDDING_MODEL,
    GENERATION_MODEL,
    MAX_SUGGESTION_CHARS,
    NOT_FOUND_RESPONSE,
    NOT_FOUND_UPLOAD_RESPONSE,
    SUGGESTION_MAX_TOKENS,
    SUGGESTION_TIMEOUT,
)
from src.context_builder import (
    _build_citations,
    _format_context,
    _retrieve_upload_chunks,
)
from src.exceptions import APIAuthenticationError, APIServiceError, EmbeddingError
from src.logging_utils import get_elapsed_ms, log_api_usage, new_request_id
from src.pipeline_helpers import (
    build_answer_messages,
    check_scope_gate,
    handle_clarification_tool,
    make_tool_selection_call,
    parse_tool_response,
    retrieve_chunks_for_query,
)
from src.scope import (
    GREETING_RESPONSE,
    REDIRECT_CATALOG,
    _context_scope_check,
    classify_query_scope,
)

load_dotenv()

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent

# Public aliases — eval scripts import these names
NOT_FOUND = NOT_FOUND_RESPONSE
NOT_FOUND_UPLOAD = NOT_FOUND_UPLOAD_RESPONSE

_GENERATION_MODEL = GENERATION_MODEL
_EMBEDDING_MODEL = EMBEDDING_MODEL


@functools.lru_cache(maxsize=1)
def _load_system_prompt() -> str:
    """Load and cache the system policy prompt from disk (read once per process)."""
    path = REPO_ROOT / "prompts" / "system_policy.txt"
    return path.read_text(encoding="utf-8").strip()


def run_pipeline(
    question: str,
    top_k_override: int | None = None,
    collection: "chromadb.Collection | None" = None,
    embedding_cache: dict[str, list[float]] | None = None,
    upload_collection: "chromadb.Collection | None" = None,
    upload_filename: str = "",
    mode: str = "official",
    conversation_history: list[dict] | None = None,
    audience_where: dict | None = None,
) -> dict:
    """Run the full RAG answer pipeline: scope gate, tool selection,
    retrieval (with optional two-round refinement), and answer generation.

    Returns a dict with keys: answer, citations, tool_calls, redirect,
    response_type, and optionally retrieval_meta and suggestions.
    response_type is one of: greeting, not_found, refusal, clarification,
    input_invalid, or answer.
    """
    _t0 = time.perf_counter()
    _rid = new_request_id()
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD

    # 1. Scope gate
    scope_result = check_scope_gate(
        question, mode, conversation_history,
        classify_fn=classify_query_scope,
        greeting_response=GREETING_RESPONSE,
        redirect_catalog=REDIRECT_CATALOG,
    )
    if scope_result is not None:
        logger.info(
            "pipeline | rid=%s scope=%s latency_ms=%d q=%s",
            _rid, scope_result.get("response_type", "unknown"),
            get_elapsed_ms(), question[:60],
        )
        return scope_result

    # 2. Tool selection
    system_prompt = _load_system_prompt()
    response = make_tool_selection_call(question, system_prompt, conversation_history)

    # 3. Parse tool response
    tool_use_block, tool_call_info = parse_tool_response(response)
    if tool_use_block is None:
        return {"answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}

    # 4. Clarification
    if tool_use_block.name == "clarify_question":
        return handle_clarification_tool(tool_use_block.input, tool_call_info)

    # 5. Unknown tool
    if tool_use_block.name != "retrieve_policy_chunks":
        logger.warning("Unexpected tool name: %s", tool_use_block.name)
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}

    # 6. Retrieve chunks
    retrieval_query = tool_use_block.input["query"]
    try:
        all_chunks, retrieval_meta, prompt_addendum = retrieve_chunks_for_query(
            retrieval_query=retrieval_query,
            mode=mode,
            top_k_override=top_k_override,
            tool_input_top_k=tool_use_block.input.get("top_k", DEFAULT_TOP_K),
            collection=collection,
            embedding_cache=embedding_cache,
            upload_collection=upload_collection,
            upload_filename=upload_filename,
            retrieve_upload_fn=_retrieve_upload_chunks,
            audience_where=audience_where,
        )
    except EmbeddingError as e:
        logger.error("Embedding service unavailable: %s", e)
        return {"answer": "The embedding service is temporarily unavailable. Please try again shortly.", "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}

    logger.info("Pipeline retrieval chunks=%d best_dist=%.3f latency=%.3fs", len(all_chunks), all_chunks[0]["distance"] if all_chunks else -1, time.perf_counter() - _t0)

    if not all_chunks:
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}

    # 7. Build context and answer messages
    active_prompt = system_prompt + prompt_addendum
    context_string = _format_context(all_chunks)
    answer_messages = build_answer_messages(
        question, response, tool_use_block, context_string, conversation_history,
    )

    # 8. Generate answer (non-streaming)
    client = get_anthropic_client()
    try:
        follow_up = client.messages.create(
            model=_GENERATION_MODEL,
            system=active_prompt,
            messages=answer_messages,
            max_tokens=ANSWER_GENERATION_MAX_TOKENS,
            temperature=0,
        )
    except anthropic.AuthenticationError as e:
        logger.error("Anthropic authentication failed (follow-up): %s", e)
        raise APIAuthenticationError(
            "Service configuration error — API key may be missing or invalid."
        ) from e
    except anthropic.RateLimitError as e:
        logger.warning("Anthropic rate limit (follow-up): %s", e)
        raise APIServiceError("Service busy. Please try again in a moment.") from e
    except anthropic.APIStatusError as e:
        logger.error("Anthropic API status %s (follow-up): %s", e.status_code, e)
        raise APIServiceError("Service temporarily unavailable.") from e
    except anthropic.APIConnectionError as e:
        logger.error("Anthropic authentication failed (follow-up): %s", e)
        raise APIServiceError("Cannot reach the AI service.") from e

    log_api_usage(follow_up, call_type="answer")

    # 9. Extract text answer
    answer_text = ""
    for block in follow_up.content:
        if block.type == "text":
            answer_text = block.text
            break

    # 10. Not-found contract
    if answer_text.strip() in (NOT_FOUND, NOT_FOUND_UPLOAD) or not answer_text.strip():
        logger.info(
            "pipeline | rid=%s type=not_found latency_ms=%d q=%s",
            _rid, get_elapsed_ms(), question[:60],
        )
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}

    # 11. Citations and suggestions
    citations = _build_citations(all_chunks)
    _source_titles = list(dict.fromkeys(c["source_title"] for c in citations))
    suggestions = generate_follow_up_suggestions(question, answer_text, source_titles=_source_titles)

    logger.info(
        "pipeline | rid=%s type=answer latency_ms=%d chunks=%d q=%s",
        _rid, get_elapsed_ms(), len(all_chunks), question[:60],
    )
    return {"answer": answer_text, "citations": citations, "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "answer", "suggestions": suggestions}


def answer_question(question: str) -> str:
    """Convenience wrapper: returns only the answer string from *run_pipeline*."""
    return run_pipeline(question)["answer"]


def generate_follow_up_suggestions(
    question: str, answer: str, *, source_titles: list[str] | None = None,
) -> list[str]:
    """Generate follow-up question suggestions for a given Q&A pair.

    Returns up to 2 short suggestion strings (each ≤ 100 characters), or []
    on any failure — never raises.
    """
    try:
        source_ctx = ""
        if source_titles:
            source_ctx = (
                f"\n\nThe answer was sourced from: {', '.join(source_titles)}. "
                "Stay within these topic areas."
            )
        client = get_anthropic_client()
        response = client.messages.create(
            model=_GENERATION_MODEL,
            system=(
                "You are helping a student explore UNC Charlotte academic policies. "
                "Given the question and answer below, suggest exactly 2 follow-up questions. "
                "CRITICAL RULES: "
                "(1) Each suggestion must be directly answerable from the SAME source documents "
                "that were used to answer the original question. "
                "(2) Suggestions must stay within the same policy topic — if the answer was about "
                "grading, suggest grading-related follow-ups. If about academic standing, suggest "
                "academic standing follow-ups. "
                "(3) Do NOT suggest questions about specific courses, specific departments, "
                "prerequisites, financial aid, housing, immigration, or anything outside academic policies. "
                "(4) Keep each suggestion under 100 characters. "
                "Return ONLY a JSON array of 2 strings."
            ),
            messages=[{
                "role": "user",
                "content": f"Question: {question}\n\nAnswer: {answer}{source_ctx}",
            }],
            max_tokens=SUGGESTION_MAX_TOKENS,
            timeout=SUGGESTION_TIMEOUT,
            temperature=0,
        )
        log_api_usage(response, call_type="suggestion")
        raw = response.content[0].text.strip()
        suggestions = json.loads(raw)
        if not isinstance(suggestions, list):
            return []
        return [s for s in suggestions if isinstance(s, str) and s.strip() and len(s.strip()) <= MAX_SUGGESTION_CHARS][:2]
    except Exception as e:
        logger.debug("Failed to generate follow-up suggestions: %s", e)
        return []


def run_pipeline_streaming(
    question: str,
    top_k_override: int | None = None,
    collection: "chromadb.Collection | None" = None,
    embedding_cache: dict[str, list[float]] | None = None,
    upload_collection: "chromadb.Collection | None" = None,
    upload_filename: str = "",
    mode: str = "official",
    conversation_history: list[dict] | None = None,
    audience_where: dict | None = None,
) -> Generator[dict, None, None]:
    """Streaming variant of run_pipeline(). A generator that yields dicts.

    Early-exit paths yield a single ``{"type": "complete", ...}`` with
    the same keys as run_pipeline().

    Retrieval paths yield in order:
        ``{"type": "meta", ...}``  — citations, retrieval_meta, tool_calls
        ``{"type": "token", "text": str}``  — one per streaming delta
        ``{"type": "done", ...}``  — stream complete or failed mid-way
    """
    _t0 = time.perf_counter()
    _rid = new_request_id()
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD

    # 1. Scope gate
    scope_result = check_scope_gate(
        question, mode, conversation_history,
        classify_fn=classify_query_scope,
        greeting_response=GREETING_RESPONSE,
        redirect_catalog=REDIRECT_CATALOG,
    )
    if scope_result is not None:
        logger.info(
            "pipeline | rid=%s scope=%s latency_ms=%d q=%s",
            _rid, scope_result.get("response_type", "unknown"),
            get_elapsed_ms(), question[:60],
        )
        yield {"type": "complete", **scope_result}
        return

    # 2. Tool selection
    system_prompt = _load_system_prompt()
    response = make_tool_selection_call(question, system_prompt, conversation_history)

    # 3. Parse tool response
    tool_use_block, tool_call_info = parse_tool_response(response)
    if tool_use_block is None:
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}
        return

    # 4. Clarification
    if tool_use_block.name == "clarify_question":
        result = handle_clarification_tool(tool_use_block.input, tool_call_info)
        yield {"type": "complete", **result}
        return

    # 5. Unknown tool
    if tool_use_block.name != "retrieve_policy_chunks":
        logger.warning("Unexpected tool name: %s", tool_use_block.name)
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}
        return

    # 6. Retrieve chunks
    retrieval_query = tool_use_block.input["query"]
    try:
        all_chunks, retrieval_meta, prompt_addendum = retrieve_chunks_for_query(
            retrieval_query=retrieval_query,
            mode=mode,
            top_k_override=top_k_override,
            tool_input_top_k=tool_use_block.input.get("top_k", DEFAULT_TOP_K),
            collection=collection,
            embedding_cache=embedding_cache,
            upload_collection=upload_collection,
            upload_filename=upload_filename,
            retrieve_upload_fn=_retrieve_upload_chunks,
            audience_where=audience_where,
        )
    except EmbeddingError as e:
        logger.error("Embedding service unavailable (streaming): %s", e)
        yield {"type": "complete", "answer": "The embedding service is temporarily unavailable. Please try again shortly.", "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}
        return

    if not all_chunks:
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}
        return

    # 7. Build context, citations, and answer messages
    active_prompt = system_prompt + prompt_addendum
    context_string = _format_context(all_chunks)
    citations = _build_citations(all_chunks)
    answer_messages = build_answer_messages(
        question, response, tool_use_block, context_string, conversation_history,
    )

    # 8. Stream the answer generation
    client = get_anthropic_client()
    _meta_yielded = False
    _full_answer = ""
    try:
        with client.messages.stream(
            model=_GENERATION_MODEL,
            system=active_prompt,
            messages=answer_messages,
            max_tokens=ANSWER_GENERATION_MAX_TOKENS,
            temperature=0,
        ) as stream:
            yield {
                "type": "meta",
                "citations": citations,
                "retrieval_meta": retrieval_meta,
                "tool_calls": [tool_call_info],
                "response_type": "answer",
                "redirect": None,
            }
            _meta_yielded = True
            for delta in stream.text_stream:
                _full_answer += delta
                yield {"type": "token", "text": delta}

        log_api_usage(stream.get_final_message(), call_type="answer_stream")
        _stripped = _full_answer.strip()
        if _stripped in (NOT_FOUND, NOT_FOUND_UPLOAD) or not _stripped:
            logger.info(
                "pipeline | rid=%s type=not_found latency_ms=%d q=%s",
                _rid, get_elapsed_ms(), question[:60],
            )
            yield {"type": "done", "full_answer": not_found_str, "response_type": "not_found", "citations": []}
        else:
            _source_titles = list(dict.fromkeys(c["source_title"] for c in citations))
            _suggestions = generate_follow_up_suggestions(question, _full_answer, source_titles=_source_titles)
            logger.info(
                "pipeline | rid=%s type=answer latency_ms=%d chunks=%d q=%s",
                _rid, get_elapsed_ms(), len(all_chunks), question[:60],
            )
            yield {"type": "done", "full_answer": _full_answer, "response_type": "answer", "citations": citations, "suggestions": _suggestions}

    except Exception as e:
        logger.exception("Streaming generation failed: %s", e)
        if not _meta_yielded:
            try:
                _fallback = run_pipeline(
                    question,
                    top_k_override=top_k_override,
                    collection=collection,
                    embedding_cache=embedding_cache,
                    upload_collection=upload_collection,
                    upload_filename=upload_filename,
                    mode=mode,
                    conversation_history=conversation_history,
                )
                yield {"type": "complete", **_fallback}
            except Exception as e2:
                logger.exception("Fallback run_pipeline also failed: %s", e2)
                yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}
        else:
            _stripped = _full_answer.strip()
            _ok = _stripped and _stripped not in (NOT_FOUND, NOT_FOUND_UPLOAD)
            yield {
                "type": "done",
                "full_answer": _full_answer if _ok else not_found_str,
                "response_type": "answer" if _ok else "not_found",
                "citations": citations if _ok else [],
            }
