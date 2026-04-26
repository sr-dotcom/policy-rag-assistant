"""Unit tests for src/pipeline/retrieve.py — retrieve() generator contract.

Covers:
  - Happy path: 2 chunks → exactly one MetaEvent yielded, RetrieveResult populated
  - Empty path: 0 chunks → no MetaEvent yielded, RetrieveResult.chunks == []
  - Error path: EmbeddingError propagates unwrapped before any yield
  - Upload mode: retrieve_upload_fn injected; prompt_addendum set correctly
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from src.exceptions import EmbeddingError
from src.pipeline.emit import MetaEvent
from src.pipeline.retrieve import RetrieveResult, retrieve
from src.pipeline_helpers import _UPLOAD_ONLY_PROMPT_ADDENDUM

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_chunk(source_id: str = "ugac", n: int = 1) -> dict:
    return {
        "source_id": source_id,
        "source_title": "Undergraduate Academic Catalog",
        "official_url": "https://catalog.uncc.edu",
        "section": f"Section {n}",
        "page_or_anchor": f"#section-{n}",
        "text": f"Policy text {n}.",
        "distance": 0.5 + n * 0.1,
        "applies_to": "undergraduate",
        "policy_type": "undergraduate",
    }


def _make_upload_chunk(n: int = 1) -> dict:
    return {
        "source_id": "user_upload",
        "source_title": "User Upload",
        "section": f"Page {n}",
        "page_or_anchor": f"Page {n}",
        "text": f"Upload text {n}.",
        "distance": 0.4,
        "source_type": "user_upload",
        "filename": "test.pdf",
        "official_url": "",
    }


_TOOL_CALL_INFO = {
    "name": "retrieve_policy_chunks",
    "input": {"query": "test query", "top_k": 6},
    "id": "toolu_test_01",
}

_BASE_KWARGS = dict(
    question="What is the GPA policy?",
    retrieval_query="GPA policy",
    mode="official",
    top_k=6,
    audience_where=None,
    collection=None,
    embedding_cache=None,
    upload_collection=None,
    upload_filename="",
    tool_call_info=_TOOL_CALL_INFO,
)


def _run_generator(gen):
    """Drive a retrieve() generator; return (events, result)."""
    events: list[MetaEvent] = []
    result: RetrieveResult | None = None
    try:
        while True:
            events.append(next(gen))
    except StopIteration as exc:
        result = exc.value
    return events, result


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_retrieve_yields_meta_then_returns_result():
    """Happy path: 2 chunks → one MetaEvent, RetrieveResult with both chunks."""
    chunks = [_make_chunk(n=1), _make_chunk(n=2)]
    mock_result = {"chunks": chunks}

    with patch(
        "src.pipeline.retrieve.retrieve_policy_chunks_hybrid",
        return_value=mock_result,
    ):
        gen = retrieve(**_BASE_KWARGS)
        events, result = _run_generator(gen)

    assert len(events) == 1, "Expected exactly one MetaEvent"
    assert isinstance(events[0], MetaEvent)
    assert events[0].response_type == "answer"
    assert events[0].redirect is None
    assert events[0].tool_calls == [_TOOL_CALL_INFO]

    assert isinstance(result, RetrieveResult)
    assert len(result.chunks) == 2
    assert result.retrieval_meta["chunk_count"] == 2
    assert result.retrieval_meta["retrieval_query"] == "GPA policy"
    assert result.prompt_addendum == ""


def test_retrieve_no_chunks_returns_empty_without_meta():
    """Empty retrieval: no MetaEvent yielded; RetrieveResult.chunks is empty."""
    with patch(
        "src.pipeline.retrieve.retrieve_policy_chunks_hybrid",
        return_value={"chunks": []},
    ):
        gen = retrieve(**_BASE_KWARGS)
        events, result = _run_generator(gen)

    assert events == [], "No MetaEvent should be yielded for empty chunks"
    assert isinstance(result, RetrieveResult)
    assert result.chunks == []
    assert result.retrieval_meta["chunk_count"] == 0


def test_retrieve_propagates_embedding_error():
    """EmbeddingError from hybrid retrieval must propagate before any yield."""
    with patch(
        "src.pipeline.retrieve.retrieve_policy_chunks_hybrid",
        side_effect=EmbeddingError("Embedding service down"),
    ):
        gen = retrieve(**_BASE_KWARGS)
        with pytest.raises(EmbeddingError, match="Embedding service down"):
            list(gen)


def test_retrieve_upload_mode_uses_addendum():
    """Upload mode: inject retrieve_upload_fn returning 1 chunk; prompt_addendum set."""
    upload_chunk = _make_upload_chunk(n=1)

    def mock_upload_fn(query, upload_collection, upload_filename, embedding_cache):
        return [upload_chunk]

    kwargs = dict(
        question="What does the uploaded document say?",
        retrieval_query="uploaded document policy",
        mode="upload",
        top_k=5,
        audience_where=None,
        collection=None,
        embedding_cache=None,
        upload_collection=object(),  # non-None sentinel
        upload_filename="test.pdf",
        tool_call_info=_TOOL_CALL_INFO,
        retrieve_upload_fn=mock_upload_fn,
    )

    gen = retrieve(**kwargs)
    events, result = _run_generator(gen)

    assert len(events) == 1, "Expected exactly one MetaEvent in upload mode"
    assert isinstance(events[0], MetaEvent)
    assert isinstance(result, RetrieveResult)
    assert result.prompt_addendum == _UPLOAD_ONLY_PROMPT_ADDENDUM
    assert result.chunks == [upload_chunk]
