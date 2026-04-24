"""SSE event type dataclasses for the canonical pipeline (M002).

Each class mirrors the event shapes yielded by answer().
Key ordering in to_dict() is byte-identical to those shapes so that
canned-fixture diffs catch regressions in field layout.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Union


@dataclass
class MetaEvent:
    """Emitted once before streaming tokens; carries citations and retrieval metadata.

    Matches answer_pipeline.py:392-399 dict literal.
    Key order: type → citations → retrieval_meta → tool_calls → response_type → redirect
    retrieval_explanation is appended only when non-None (R2 feature; absent in legacy fixtures).
    """

    citations: list[dict]
    retrieval_meta: dict
    tool_calls: list[dict]
    response_type: str
    redirect: Any | None = None
    retrieval_explanation: dict | None = None
    type: str = field(default="meta", init=False)

    def to_dict(self) -> dict:
        d: dict = {
            "type": self.type,
            "citations": self.citations,
            "retrieval_meta": self.retrieval_meta,
            "tool_calls": self.tool_calls,
            "response_type": self.response_type,
            "redirect": self.redirect,
        }
        if self.retrieval_explanation is not None:
            d["retrieval_explanation"] = self.retrieval_explanation
        return d


@dataclass
class TokenEvent:
    """One streaming text delta.

    Matches answer_pipeline.py:403 dict literal.
    Key order: type → text
    """

    text: str
    type: str = field(default="token", init=False)

    def to_dict(self) -> dict:
        return {"type": self.type, "text": self.text}


@dataclass
class DoneEvent:
    """Emitted after all tokens; carries final answer, citations, and optional suggestions.

    Matches answer_pipeline.py:412 (not_found) and :420 (answer) dict literals.
    Key order: type → full_answer → response_type → citations → [suggestions if answer]

    `suggestions` is included in to_dict() only when response_type == 'answer'.
    """

    full_answer: str
    response_type: str
    citations: list[dict]
    suggestions: list[str] | None = None
    suggested_topics: list[str] = field(default_factory=list)
    type: str = field(default="done", init=False)

    def to_dict(self) -> dict:
        d: dict = {
            "type": self.type,
            "full_answer": self.full_answer,
            "response_type": self.response_type,
            "citations": self.citations,
        }
        if self.response_type == "answer":
            d["suggestions"] = self.suggestions if self.suggestions is not None else []
        if self.response_type == "not_found":
            d["suggested_topics"] = self.suggested_topics
        return d


@dataclass
class CompleteEvent:
    """Single-event early-exit (scope gate, clarification, error, pre-meta fallback).

    Matches answer_pipeline.py:323, 333, 339, 345, 365, 369 dict literals.
    Key order: type → answer → citations → tool_calls → redirect → [retrieval_meta if set]
               → response_type → [suggestions if answer]

    `retrieval_meta` is inserted between redirect and response_type only when not None
    (matches the pre-meta fallback path vs. the scope-gate path).
    `suggestions` is appended only when response_type == 'answer', mirroring DoneEvent.
    """

    answer: str
    citations: list[dict]
    tool_calls: list[dict]
    redirect: Any | None
    response_type: str
    retrieval_meta: dict | None = None
    suggestions: list[str] | None = None
    suggested_topics: list[str] = field(default_factory=list)
    type: str = field(default="complete", init=False)

    def to_dict(self) -> dict:
        d: dict = {
            "type": self.type,
            "answer": self.answer,
            "citations": self.citations,
            "tool_calls": self.tool_calls,
            "redirect": self.redirect,
        }
        if self.retrieval_meta is not None:
            d["retrieval_meta"] = self.retrieval_meta
        d["response_type"] = self.response_type
        if self.response_type == "answer":
            d["suggestions"] = self.suggestions if self.suggestions is not None else []
        if self.response_type == "not_found":
            d["suggested_topics"] = self.suggested_topics
        return d


@dataclass
class HeartbeatEvent:
    """Periodic keepalive emitted by the SSE bridge (not by the answer() generator).

    Defined here for typed round-trip; not tested against a generator in S01.
    """

    type: str = field(default="heartbeat", init=False)

    def to_dict(self) -> dict:
        return {"type": self.type}


@dataclass
class ErrorEvent:
    """Canonical error event for S02+ pipeline paths (not currently emitted by legacy code).

    Defined here so downstream pipeline code has a typed form to emit.
    """

    error: str
    type: str = field(default="error", init=False)

    def to_dict(self) -> dict:
        return {"type": self.type, "error": self.error}


# Union type covering all six SSE event shapes.
Event = Union[MetaEvent, TokenEvent, DoneEvent, CompleteEvent, HeartbeatEvent, ErrorEvent]


def emit_event(event: Event) -> dict:
    """Convert a typed SSE event dataclass to its canonical wire dict."""
    return event.to_dict()
