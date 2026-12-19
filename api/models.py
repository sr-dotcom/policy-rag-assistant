"""Pydantic request/response models for the FastAPI backend.

All models use strict Field validators. Constants are imported from
src.constants to keep validation thresholds in a single place.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from src.constants import HISTORY_TOOL_SELECTION, MAX_HISTORY_MESSAGE_BYTES, MAX_QUESTION_CHARS

# ---------------------------------------------------------------------------
# Enumerations (expressed as Literal / pattern-constrained str)
# ---------------------------------------------------------------------------

QueryMode = Literal["official", "upload"]
# "official" — search the permanent policy corpus
# "upload"   — search an uploaded PDF collection

FeedbackSignal = Literal["positive", "negative"]
# positive / negative signal from the user


# ---------------------------------------------------------------------------
# Conversation history entry (mirrors the shape used by Anthropic messages)
# ---------------------------------------------------------------------------


class ConversationTurn(BaseModel):
    """A single user/assistant exchange stored in the frontend session."""

    role: Literal["user", "assistant"] = Field(
        ...,
        description="Speaker role — 'user' or 'assistant'.",
    )
    content: str = Field(
        ...,
        min_length=1,
        description="Message content.",
    )


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class QueryRequest(BaseModel):
    """Body for POST /api/query and POST /api/query/stream."""

    question: str = Field(
        ...,
        min_length=1,
        max_length=MAX_QUESTION_CHARS,
        description=(
            "The user's policy question. "
            f"Must be between 1 and {MAX_QUESTION_CHARS} characters."
        ),
    )
    mode: QueryMode = Field(
        default="official",
        description="Retrieval mode: 'official' (corpus) or 'upload' (PDF session).",
    )
    conversation_history: list[ConversationTurn] = Field(
        default_factory=list,
        description=(
            "Earlier messages of the chat. "
            f"Only the last {HISTORY_TOOL_SELECTION} are used, "
            f"and the first {MAX_HISTORY_MESSAGE_BYTES} bytes of each."
        ),
    )
    upload_session_id: str | None = Field(
        default=None,
        max_length=64,
        description=(
            "Upload session identifier returned by POST /api/upload. "
            "Required when mode='upload'; ignored otherwise."
        ),
    )
    audience: Literal["undergraduate", "graduate"] | None = Field(
        default=None,
        description=(
            "Explicit audience filter. When set, overrides auto-detection. "
            "Null (default) preserves existing auto-detect behavior."
        ),
    )

    @field_validator("conversation_history")
    @classmethod
    def _keep_what_the_pipeline_uses(cls, turns: list[ConversationTurn]) -> list[ConversationTurn]:
        """Shorten instead of reject: the page always sends the whole chat."""
        turns = turns[-HISTORY_TOOL_SELECTION:]
        for turn in turns:
            turn.content = turn.content.encode()[:MAX_HISTORY_MESSAGE_BYTES].decode(errors="ignore")
        return turns


class FeedbackRequest(BaseModel):
    """Body for POST /api/feedback."""

    session_id: str | None = Field(
        default=None,
        max_length=64,
        description="Client session identifier (optional).",
    )
    request_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="Unique identifier of the query turn being rated.",
    )
    signal: FeedbackSignal = Field(
        ...,
        description="Feedback signal: 'positive' or 'negative'.",
    )


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class CitationItem(BaseModel):
    """A single citation produced by the answer pipeline.

    All fields are present for both the sync /api/query endpoint and the SSE
    streaming /api/query/stream endpoint so both surfaces return identical
    citation shapes.
    """

    source_title: str = Field(..., description="Policy document title.")
    section: str = Field(..., description="Section or heading within the document.")
    page_or_anchor: str = Field(..., description="Page number or anchor reference.")
    official_url: str = Field(
        default="",
        description="URL to the official policy page (empty for user-upload citations).",
    )
    source_text: str = Field(
        default="",
        description="Short excerpt from the retrieved chunk (up to ~300 chars).",
    )
    source_type: str = Field(
        default="official",
        description="Source classification: 'official' or 'user_upload'.",
    )
    citation: str = Field(
        default="",
        description="Formatted citation string: 'Source Title — Section — Anchor'.",
    )


class RetrievalMeta(BaseModel):
    """Retrieval diagnostics — present only when retrieval ran."""

    retrieval_query: str = Field(..., description="Query string sent to the vector store.")
    chunk_count: int = Field(..., description="Number of chunks retrieved.")
    chunk_distances: list[float] = Field(..., description="L2 distances for each chunk.")
    sources_used: list[str] = Field(..., description="Distinct source titles retrieved.")
    model: str = Field(..., description="Generation model used.")
    embedding_model: str = Field(..., description="Embedding model used.")


class QueryResponse(BaseModel):
    """Response body for POST /api/query (non-streaming)."""

    answer: str = Field(..., description="Full answer text.")
    citations: list[CitationItem] = Field(
        default_factory=list,
        description="Citations backing the answer (empty for non-answer responses).",
    )
    response_type: Literal["greeting", "not_found", "refusal", "answer"] = Field(
        ...,
        description="Classification of the pipeline's response.",
    )
    redirect: dict[str, Any] | None = Field(
        default=None,
        description="Redirect catalog entry when the topic has an official resource.",
    )
    retrieval_meta: RetrievalMeta | None = Field(
        default=None,
        description="Retrieval diagnostics; present only when retrieval ran.",
    )
    suggestions: list[str] = Field(
        default_factory=list,
        description="Follow-up question suggestions (present only for 'answer' type).",
    )
    confidence: Literal["high", "good", "low"] | None = Field(
        default=None,
        description=(
            "How well the search matched the question. Null when the search did not run or returned no passages. "
            "The stream carries it in meta.retrieval_explanation.confidence_tier. "
            "high: best_distance < 0.85; good: < 1.05; low: >= 1.05 (partial answer)."
        ),
    )


class UploadResponse(BaseModel):
    """Response body for POST /api/upload."""

    upload_session_id: str = Field(
        ...,
        description="Unique identifier for the upload session; pass back in QueryRequest.",
    )
    page_count: int = Field(..., description="Number of pages extracted from the PDF.")
    chunk_count: int = Field(..., description="Number of chunks indexed from the PDF.")
    filename: str = Field(..., description="Original filename of the uploaded PDF.")


class HealthResponse(BaseModel):
    """Response body for GET /api/health."""

    status: Literal["ok", "degraded"] = Field(
        ...,
        description="Service health: 'ok' when all dependencies are reachable.",
    )
    index_chunks: int = Field(
        ...,
        description="Total number of chunks in the official policy index.",
    )
    model: str = Field(..., description="Active generation model identifier.")
    uptime_s: float = Field(..., description="Server uptime in seconds.")
