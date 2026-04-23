"""src/pipeline — canonical SSE event types and answer pipeline (M002).

S01: emit.py only.
S02: scope.py added (classification + ScopeResult adapter).
S03: assess.py, refine.py, generate.py, answer.py added; CompleteEvent.suggestions added.
"""

from src.pipeline.answer import answer
from src.pipeline.assess import Confidence, assess
from src.pipeline.emit import (
    CompleteEvent,
    DoneEvent,
    ErrorEvent,
    Event,
    HeartbeatEvent,
    MetaEvent,
    TokenEvent,
    emit_event,
)
from src.pipeline.generate import generate
from src.pipeline.retrieve import RetrieveResult, retrieve
from src.pipeline.scope import ScopeResult, scope

__all__ = [
    "CompleteEvent",
    "Confidence",
    "DoneEvent",
    "ErrorEvent",
    "Event",
    "HeartbeatEvent",
    "MetaEvent",
    "RetrieveResult",
    "ScopeResult",
    "TokenEvent",
    "answer",
    "assess",
    "emit_event",
    "generate",
    "retrieve",
    "scope",
]
