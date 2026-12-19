"""Unit tests for src/pipeline/refine.py — single-site LLM query refinement."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.pipeline.assess import Confidence
from src.pipeline.refine import refine

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _chunk(distance: float, source_title: str = "Doc", section: str = "Sec") -> dict:
    return {"distance": distance, "source_title": source_title, "section": section}


def _mock_client(text: str = "refined q") -> MagicMock:
    """Return a mock Anthropic client whose messages.create returns a valid response."""
    content_block = SimpleNamespace(text=text)
    response = SimpleNamespace(content=[content_block])
    client = MagicMock()
    client.messages.create.return_value = response
    return client


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_high_confidence_returns_none_without_calling_client(monkeypatch):
    """HIGH confidence → immediate None; LLM client must not be called."""
    mock_client = MagicMock()
    monkeypatch.setattr("src.pipeline.refine.get_anthropic_client", lambda: mock_client)

    result = refine("what is GPA?", [_chunk(0.4)], Confidence.HIGH)

    assert result is None
    mock_client.messages.create.assert_not_called()


def test_good_confidence_returns_none_without_calling_client(monkeypatch):
    """GOOD confidence → immediate None; LLM client must not be called."""
    mock_client = MagicMock()
    monkeypatch.setattr("src.pipeline.refine.get_anthropic_client", lambda: mock_client)

    result = refine("transfer credits", [_chunk(0.9)], Confidence.GOOD)

    assert result is None
    mock_client.messages.create.assert_not_called()


def test_low_confidence_successful_refinement(monkeypatch):
    """LOW confidence + successful LLM call → stripped refined query string."""
    client = _mock_client(text="  refined query  ")
    monkeypatch.setattr("src.pipeline.refine.get_anthropic_client", lambda: client)

    chunks = [_chunk(1.2, source_title="Academic Standing Policy")]
    result = refine("gpa rules", chunks, Confidence.LOW)

    assert result == "refined query"
    client.messages.create.assert_called_once()
    _, call_kwargs = client.messages.create.call_args
    assert call_kwargs.get("temperature") == 0


def test_low_confidence_llm_raises_returns_none_with_warning(monkeypatch, caplog):
    """LOW confidence + LLM raises RuntimeError → returns None, logs WARNING mentioning 'refine'."""
    failing_client = MagicMock()
    failing_client.messages.create.side_effect = RuntimeError("boom")
    monkeypatch.setattr("src.pipeline.refine.get_anthropic_client", lambda: failing_client)

    with caplog.at_level(logging.WARNING, logger="src.pipeline.refine"):
        result = refine("academic standing", [_chunk(1.5)], Confidence.LOW)

    assert result is None
    assert any(r.levelno == logging.WARNING for r in caplog.records), (
        "Expected at least one WARNING log record"
    )
    assert "refine" in caplog.text, (
        f"Expected 'refine' in WARNING log output, got: {caplog.text!r}"
    )


def test_refinement_call_writes_a_cost_line(monkeypatch, caplog):
    client = _mock_client()
    client.messages.create.return_value.usage = SimpleNamespace(input_tokens=100, output_tokens=30)
    monkeypatch.setattr("src.pipeline.refine.get_anthropic_client", lambda: client)

    with caplog.at_level(logging.INFO):
        refine("gpa rules", [_chunk(1.2)], Confidence.LOW)

    assert "call=query_refinement in_tok=100 out_tok=30" in caplog.text
