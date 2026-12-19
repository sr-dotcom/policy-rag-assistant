"""src/pipeline/generate.py — streaming answer generator (M002 S03).

Happy path: yields TokenEvent(s) → DoneEvent.
Exception before the first token: one more try without streaming. It yields exactly ONE
  CompleteEvent carrying retrieval_meta + suggestions, or one ErrorEvent if it fails too.
Exception after the first token: one ErrorEvent. The words that were sent are not a full answer.
"""

from __future__ import annotations

import functools
import json
import logging
import re
from collections.abc import Generator
from pathlib import Path
from typing import Any

from src.clients import get_anthropic_client
from src.constants import (
    ANSWER_GENERATION_MAX_TOKENS,
    GENERATION_MODEL,
    HEDGING_ADDENDUM,
    MAX_SUGGESTION_CHARS,
    NOT_FOUND_RESPONSE,
    NOT_FOUND_UPLOAD_RESPONSE,
    PARTIAL_ANSWER_PREAMBLE,
    PARTIAL_ANSWER_SUFFIX,
    SUGGESTION_MAX_TOKENS,
    SUGGESTION_TIMEOUT,
)
from src.context_builder import _build_citations, _format_context
from src.logging_utils import log_api_usage
from src.pipeline.assess import Confidence
from src.pipeline.emit import CompleteEvent, DoneEvent, ErrorEvent, TokenEvent
from src.pipeline_helpers import build_answer_messages, derive_suggested_topics

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# The system prompt tells the model to call retrieve_policy_chunks on every policy
# question. On the generation turn tool_choice=none blocks that, causing content=[].
# Strip the tool-calling directive and replace it with a generation-phase instruction.
_TOOL_SECTION_RE = re.compile(
    r"You have one tool:.*?refers to a policy, requirement, process, or rule\.",
    re.DOTALL,
)
_GENERATION_TOOL_REPLACEMENT = (
    "The context passages for this question have already been retrieved "
    "and appear in the tool result in this conversation. "
    "You MUST NOT call any tools. Answer directly from those passages."
)


def _strip_tool_instruction(prompt: str) -> str:
    """Replace the tool-calling directive with a generation-phase instruction."""
    return _TOOL_SECTION_RE.sub(_GENERATION_TOOL_REPLACEMENT, prompt)


@functools.lru_cache(maxsize=1)
def _load_system_prompt() -> str:
    """Load and cache the system policy prompt from disk (read once per process)."""
    path = _REPO_ROOT / "prompts" / "system_policy.txt"
    return path.read_text(encoding="utf-8").strip()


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
            model=GENERATION_MODEL,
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
        # Strip markdown code fences (model sometimes returns ```json ... ```)
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        suggestions = json.loads(raw)
        if not isinstance(suggestions, list):
            return []
        return [s for s in suggestions if isinstance(s, str) and s.strip() and len(s.strip()) <= MAX_SUGGESTION_CHARS][:2]
    except Exception as e:
        logger.debug("Failed to generate follow-up suggestions: %s", e)
        return []


def _sync_fallback_generate(
    question: str,
    chunks: list[dict],
    active_prompt: str,
    tool_response: Any,
    tool_use_block: Any,
    history: list[dict] | None,
    mode: str,
) -> tuple[str, str]:
    """Non-streaming generation used when the stream fails before the first token.

    Returns:
        (answer_text, response_type)  — response_type is "answer" or "not_found".
    """
    not_found_str = NOT_FOUND_UPLOAD_RESPONSE if mode == "upload" else NOT_FOUND_RESPONSE
    context_string = _format_context(chunks)
    answer_messages = build_answer_messages(
        question, tool_response, tool_use_block, context_string, history,
    )
    client = get_anthropic_client()
    # Generation turn: tool schema intentionally omitted.
    # On claude-sonnet-4-6, passing tools= + tool_choice=none
    # causes content=[] when retrieved context is irrelevant
    # to the query — the model attempts a tool re-call which
    # tool_choice=none silently blocks. Verified via controlled
    # API test (see commit message). Reverts D016/D017 for
    # this model version. The conversation history retains the
    # prior tool_use block; the API accepts this without the
    # schema present in the request.
    response = client.messages.create(
        model=GENERATION_MODEL,
        system=active_prompt,
        messages=answer_messages,
        max_tokens=ANSWER_GENERATION_MAX_TOKENS,
        temperature=0,
    )
    log_api_usage(response, call_type="answer")
    answer_text = ""
    for block in response.content:
        if block.type == "text":
            answer_text = block.text
            break
    stripped = answer_text.strip()
    if (not stripped
            or NOT_FOUND_RESPONSE in stripped
            or NOT_FOUND_UPLOAD_RESPONSE in stripped):
        return not_found_str, "not_found"
    return answer_text, "answer"


def generate(
    question: str,
    chunks: list[dict],
    confidence: Confidence,
    history: list[dict] | None,
    *,
    retrieval_meta: dict,
    tool_response: Any,
    tool_use_block: Any,
    tool_call_info: dict,
    mode: str,
    prompt_addendum: str,
    collection: Any = None,
    embedding_cache: dict | None = None,
    upload_collection: Any = None,
    upload_filename: str = "",
    top_k_override: int | None = None,
) -> Generator[TokenEvent | DoneEvent | CompleteEvent | ErrorEvent, None, None]:
    """Streaming answer generator: yields TokenEvents then DoneEvent on the happy path.

    On an exception before the first token, yields exactly ONE event: a CompleteEvent
    built from the sync fallback, or an ErrorEvent if that fails too.  A later exception
    ends the stream with an ErrorEvent: the tokens are already sent, so there is no second try.
    """
    system_prompt = _load_system_prompt()
    # Strip the tool-calling directive for the generation turn — see _strip_tool_instruction.
    active_prompt = _strip_tool_instruction(system_prompt) + prompt_addendum
    if confidence == Confidence.GOOD:
        active_prompt = active_prompt + HEDGING_ADDENDUM

    citations = _build_citations(chunks)
    context_string = _format_context(chunks)
    answer_messages = build_answer_messages(
        question, tool_response, tool_use_block, context_string, history,
    )
    not_found_str = NOT_FOUND_UPLOAD_RESPONSE if mode == "upload" else NOT_FOUND_RESPONSE

    client = get_anthropic_client()
    _full_answer = ""

    try:
        # Generation turn: tool schema intentionally omitted.
        # On claude-sonnet-4-6, passing tools= + tool_choice=none
        # causes content=[] when retrieved context is irrelevant
        # to the query — the model attempts a tool re-call which
        # tool_choice=none silently blocks. Verified via controlled
        # API test (see commit message). Reverts D016/D017 for
        # this model version. The conversation history retains the
        # prior tool_use block; the API accepts this without the
        # schema present in the request.
        with client.messages.stream(
            model=GENERATION_MODEL,
            system=active_prompt,
            messages=answer_messages,
            max_tokens=ANSWER_GENERATION_MAX_TOKENS,
            temperature=0,
        ) as stream:
            for delta in stream.text_stream:
                _full_answer += delta
                yield TokenEvent(text=delta)

    except Exception as exc:
        if not _full_answer:
            logger.warning("generate: stream failed before the first token, invoking sync fallback: %s", exc)
            try:
                _fallback_text, _response_type = _sync_fallback_generate(
                    question, chunks, active_prompt,
                    tool_response, tool_use_block, history, mode,
                )
            except Exception as second_exc:
                logger.error("Claude unavailable (generate/sync fallback): %s", second_exc)
                yield ErrorEvent(error="Service temporarily unavailable.")
                return
            _suggestions: list[str] | None = None
            if _response_type == "answer":
                if confidence == Confidence.LOW:
                    _fallback_text = PARTIAL_ANSWER_PREAMBLE + _fallback_text + PARTIAL_ANSWER_SUFFIX
                _source_titles = list(dict.fromkeys(
                    c["source_title"] for c in citations if c.get("source_title")
                ))
                _suggestions = generate_follow_up_suggestions(
                    question, _fallback_text, source_titles=_source_titles,
                )
            yield CompleteEvent(
                answer=_fallback_text,
                citations=citations,
                tool_calls=[tool_call_info],
                redirect=None,
                retrieval_meta=retrieval_meta,
                response_type=_response_type,
                suggestions=_suggestions,
            )
            return
        logger.error("Claude unavailable (generate/in the middle of the answer): %s", exc)
        yield ErrorEvent(error="Service temporarily unavailable.")
        return

    # Happy path: stream completed normally
    final_msg = stream.get_final_message()
    log_api_usage(final_msg, call_type="answer_stream")
    stripped = _full_answer.strip()
    if not stripped or not_found_str in stripped:
        logger.warning(
            "generate: not-found sentinel or empty stream | q=%r stripped=%r stop_reason=%s",
            question[:80],
            stripped[:120],
            final_msg.stop_reason,
        )
        yield DoneEvent(
            full_answer=not_found_str,
            response_type="not_found",
            citations=[],
            suggestions=None,
            suggested_topics=derive_suggested_topics(question),
        )
    else:
        if confidence == Confidence.LOW:
            _full_answer = PARTIAL_ANSWER_PREAMBLE + _full_answer + PARTIAL_ANSWER_SUFFIX
        _source_titles = list(dict.fromkeys(
            c["source_title"] for c in citations if c.get("source_title")
        ))
        _suggestions = generate_follow_up_suggestions(
            question, _full_answer, source_titles=_source_titles,
        )
        yield DoneEvent(
            full_answer=_full_answer,
            response_type="answer",
            citations=citations,
            suggestions=_suggestions,
        )
