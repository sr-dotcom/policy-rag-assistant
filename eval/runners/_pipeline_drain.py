"""Shared drain helper: consume an answer() generator → run_pipeline-compatible dict.

Eval runners import this instead of run_pipeline so the pipeline deletion in T06
does not break any runner.
"""

from __future__ import annotations

from src.exceptions import APIServiceError
from src.pipeline.emit import CompleteEvent, DoneEvent, ErrorEvent, MetaEvent, TokenEvent


def drain(gen) -> dict:
    """Walk the answer() event stream and assemble a result dict.

    Returned keys match the shape previously produced by run_pipeline():
        answer, citations, tool_calls, response_type, retrieval_meta,
        suggestions, redirect.

    An error event raises APIServiceError: an outage is not a "Not Found" answer.
    """
    result: dict = {
        "answer": "",
        "citations": [],
        "tool_calls": [],
        "response_type": "not_found",
        "retrieval_meta": None,
        "suggestions": [],
        "redirect": None,
    }
    tokens: list[str] = []

    for event in gen:
        if isinstance(event, CompleteEvent):
            result["answer"] = event.answer
            result["citations"] = event.citations
            result["tool_calls"] = event.tool_calls
            result["response_type"] = event.response_type
            result["retrieval_meta"] = event.retrieval_meta
            result["suggestions"] = event.suggestions or []
            result["redirect"] = event.redirect
            return result
        elif isinstance(event, MetaEvent):
            result["citations"] = event.citations
            result["retrieval_meta"] = event.retrieval_meta
            result["tool_calls"] = event.tool_calls
            result["response_type"] = event.response_type
            result["redirect"] = event.redirect
        elif isinstance(event, TokenEvent):
            tokens.append(event.text)
        elif isinstance(event, DoneEvent):
            result["answer"] = event.full_answer
            result["response_type"] = event.response_type
            result["citations"] = event.citations
            result["suggestions"] = event.suggestions or []
        elif isinstance(event, ErrorEvent):
            raise APIServiceError(event.error)

    if not result["answer"] and tokens:
        result["answer"] = "".join(tokens)

    return result
