"""Tests for run_pipeline_streaming() and PolicyAgent.

Every Anthropic and OpenAI call is mocked — no live API traffic.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.exceptions import EmbeddingError

# ---------------------------------------------------------------------------
# Helpers — reusable mock factories
# ---------------------------------------------------------------------------

def _make_tool_use_block(query="GPA calculation", top_k=4):
    """Return a mock tool_use block for retrieve_policy_chunks."""
    return SimpleNamespace(
        type="tool_use",
        name="retrieve_policy_chunks",
        id="tool_abc123",
        input={"query": query, "top_k": top_k},
    )


def _make_tool_call_info(block=None):
    """Return the serialisable dict that parse_tool_response produces."""
    if block is None:
        block = _make_tool_use_block()
    return {"name": block.name, "input": block.input, "id": block.id}


def _make_chunks():
    """Minimal chunk list sufficient for citations and context formatting."""
    return [
        {
            "text": "Undergraduate GPA is computed by dividing quality points by credit hours.",
            "source_title": "Grading Policy",
            "source_id": "grading",
            "source_type": "official",
            "official_url": "https://provost.charlotte.edu/grading",
            "section": "GPA Calculation",
            "page_or_anchor": "2",
            "distance": 0.55,
        },
    ]


def _make_retrieval_meta(chunks=None):
    """Retrieval metadata dict matching pipeline shape."""
    if chunks is None:
        chunks = _make_chunks()
    return {
        "retrieval_query": "GPA calculation",
        "chunk_count": len(chunks),
        "chunk_distances": [round(c["distance"], 4) for c in chunks],
        "sources_used": ["Grading Policy"],
        "model": "claude-sonnet-4-20250514",
        "embedding_model": "text-embedding-3-small",
    }


# ---------------------------------------------------------------------------
# 1. Streaming happy path
# ---------------------------------------------------------------------------

_STREAM_PATCHES = "src.answer_pipeline"


@patch(f"{_STREAM_PATCHES}.generate_follow_up_suggestions", return_value=[])
@patch(f"{_STREAM_PATCHES}.get_anthropic_client")
@patch(f"{_STREAM_PATCHES}.retrieve_chunks_for_query")
@patch(f"{_STREAM_PATCHES}.parse_tool_response")
@patch(f"{_STREAM_PATCHES}.make_tool_selection_call")
@patch(f"{_STREAM_PATCHES}.check_scope_gate", return_value=None)
def test_streaming_happy_path(
    _scope, _tool_sel, _parse, _retrieve, _get_client, _suggestions
):
    """Full streaming path: meta -> tokens -> done."""
    from src.answer_pipeline import run_pipeline_streaming

    block = _make_tool_use_block()
    info = _make_tool_call_info(block)
    chunks = _make_chunks()

    _tool_sel.return_value = MagicMock()  # raw API response (unused after parse)
    _parse.return_value = (block, info)
    _retrieve.return_value = (chunks, _make_retrieval_meta(chunks), "")

    # Build a streaming context-manager mock
    mock_stream = MagicMock()
    mock_stream.__enter__ = MagicMock(return_value=mock_stream)
    mock_stream.__exit__ = MagicMock(return_value=False)
    mock_stream.text_stream = iter(["Answer ", "text ", "here."])

    client = MagicMock()
    client.messages.stream.return_value = mock_stream
    _get_client.return_value = client

    results = list(run_pipeline_streaming("What is GPA?"))

    # First yield must be meta
    assert results[0]["type"] == "meta"
    assert "citations" in results[0]
    assert results[0]["response_type"] == "answer"

    # Middle yields are tokens
    token_results = [r for r in results if r["type"] == "token"]
    assert len(token_results) == 3
    assert token_results[0]["text"] == "Answer "
    assert token_results[1]["text"] == "text "
    assert token_results[2]["text"] == "here."

    # Last yield is done
    assert results[-1]["type"] == "done"
    assert results[-1]["full_answer"] == "Answer text here."
    assert results[-1]["response_type"] == "answer"


# ---------------------------------------------------------------------------
# 2. Streaming greeting (early exit, no mocking needed for scope gate)
# ---------------------------------------------------------------------------

def test_streaming_greeting():
    """Greeting input yields a single 'complete' dict with response_type='greeting'."""
    from src.answer_pipeline import run_pipeline_streaming

    results = list(run_pipeline_streaming("Hello"))

    assert len(results) == 1
    assert results[0]["type"] == "complete"
    assert results[0]["response_type"] == "greeting"
    assert "answer" in results[0]
    assert results[0]["citations"] == []


# ---------------------------------------------------------------------------
# 3. Streaming error fallback
# ---------------------------------------------------------------------------

@patch(f"{_STREAM_PATCHES}.run_pipeline")
@patch(f"{_STREAM_PATCHES}.get_anthropic_client")
@patch(f"{_STREAM_PATCHES}.retrieve_chunks_for_query")
@patch(f"{_STREAM_PATCHES}.parse_tool_response")
@patch(f"{_STREAM_PATCHES}.make_tool_selection_call")
@patch(f"{_STREAM_PATCHES}.check_scope_gate", return_value=None)
def test_streaming_error_fallback(
    _scope, _tool_sel, _parse, _retrieve, _get_client, _run_pipeline
):
    """When streaming raises, the generator falls back to run_pipeline()."""
    from src.answer_pipeline import run_pipeline_streaming

    block = _make_tool_use_block()
    info = _make_tool_call_info(block)
    chunks = _make_chunks()

    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, info)
    _retrieve.return_value = (chunks, _make_retrieval_meta(chunks), "")

    # Make client.messages.stream raise an Exception
    client = MagicMock()
    client.messages.stream.side_effect = Exception("API connection lost")
    _get_client.return_value = client

    # Fallback run_pipeline returns a valid dict
    fallback_response = {
        "answer": "GPA is calculated by dividing quality points by credit hours.",
        "citations": [{"source_title": "Grading Policy", "section": "GPA", "page_or_anchor": "2", "citation": "Grading Policy - GPA - 2"}],
        "tool_calls": [info],
        "redirect": None,
        "response_type": "answer",
        "retrieval_meta": _make_retrieval_meta(chunks),
        "suggestions": [],
    }
    _run_pipeline.return_value = fallback_response

    # Generator must NOT raise — it should yield a "complete" dict
    results = list(run_pipeline_streaming("What is GPA?"))

    assert len(results) == 1
    assert results[0]["type"] == "complete"
    assert results[0]["response_type"] == "answer"
    assert "answer" in results[0]
    _run_pipeline.assert_called_once()


# ---------------------------------------------------------------------------
# 4. PolicyAgent.run() — Assess-Decide-Act loop
# ---------------------------------------------------------------------------

@patch("src.agent.check_scope_gate", return_value=None)
@patch("src.agent.make_tool_selection_call")
@patch("src.agent.parse_tool_response")
@patch("src.agent.retrieve_chunks_for_query")
@patch("src.agent._generate_answer", return_value="Test answer from policy.")
@patch("src.agent.generate_follow_up_suggestions", return_value=[])
def test_policy_agent_run(
    _sugg, _gen, _retrieve, _parse, _tool_sel, _scope
):
    """PolicyAgent.run() runs the Assess-Decide-Act loop and returns a valid dict."""
    from types import SimpleNamespace

    from src.agent import PolicyAgent

    # High-confidence chunks (best distance < 0.85)
    chunks = [
        {
            "text": "Test policy text.",
            "source_title": "Academic Policy",
            "source_id": "ap",
            "source_type": "official",
            "official_url": "https://provost.charlotte.edu/test",
            "section": "Section 1",
            "page_or_anchor": "1",
            "distance": 0.45,
        }
    ]
    meta = {
        "retrieval_query": "test", "chunk_count": 1,
        "chunk_distances": [0.45], "sources_used": ["Academic Policy"],
        "model": "claude-sonnet-4-20250514", "embedding_model": "text-embedding-3-small",
    }
    block = SimpleNamespace(
        type="tool_use", name="retrieve_policy_chunks",
        id="t1", input={"query": "test question", "top_k": 4},
    )
    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
    _retrieve.return_value = (chunks, meta, "")

    agent = PolicyAgent()
    result = agent.run("test question")

    assert result["response_type"] == "answer"
    assert result["answer"] == "Test answer from policy."
    assert result["confidence"] == "high"


# ---------------------------------------------------------------------------
# 5. PolicyAgent.stream()
# ---------------------------------------------------------------------------

@patch("src.agent.run_pipeline_streaming")
def test_policy_agent_stream(_run_streaming):
    """PolicyAgent.stream() delegates to run_pipeline_streaming and yields its output."""
    from src.agent import PolicyAgent

    mock_output = [
        {
            "type": "complete",
            "answer": "test",
            "response_type": "greeting",
            "citations": [],
            "tool_calls": [],
            "redirect": None,
        },
    ]
    _run_streaming.return_value = iter(mock_output)

    agent = PolicyAgent()
    results = list(agent.stream("Hello"))

    _run_streaming.assert_called_once_with(
        "Hello",
        collection=None,
        embedding_cache=None,
        upload_collection=None,
        upload_filename="",
        mode="official",
        conversation_history=None,
        audience_where=None,
    )
    assert len(results) == 1
    assert results[0]["type"] == "complete"
    assert results[0]["response_type"] == "greeting"


# ---------------------------------------------------------------------------
# 6. Streaming — EmbeddingError during retrieval
# ---------------------------------------------------------------------------

@patch(f"{_STREAM_PATCHES}.retrieve_chunks_for_query", side_effect=EmbeddingError("fail"))
@patch(f"{_STREAM_PATCHES}.parse_tool_response")
@patch(f"{_STREAM_PATCHES}.make_tool_selection_call")
@patch(f"{_STREAM_PATCHES}.check_scope_gate", return_value=None)
def test_streaming_embedding_error(_scope, _tool_sel, _parse, _retrieve):
    """EmbeddingError during retrieval yields a single 'complete' not_found with embedding message."""
    from src.answer_pipeline import run_pipeline_streaming

    block = _make_tool_use_block()
    info = _make_tool_call_info(block)

    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, info)

    results = list(run_pipeline_streaming("What is GPA?"))

    assert len(results) == 1
    assert results[0]["type"] == "complete"
    assert results[0]["response_type"] == "not_found"
    assert "embedding service" in results[0]["answer"].lower()


# ---------------------------------------------------------------------------
# 7. Streaming — scope gate refusal (financial aid, deterministic)
# ---------------------------------------------------------------------------

def test_streaming_scope_gate_refusal():
    """Financial aid question triggers scope gate refusal — no mocking needed."""
    from src.answer_pipeline import run_pipeline_streaming

    results = list(run_pipeline_streaming("How do I apply for financial aid?"))

    assert len(results) == 1
    assert results[0]["type"] == "complete"
    assert results[0]["response_type"] == "refusal"


# ---------------------------------------------------------------------------
# 8. Streaming — scope gate input_invalid (over 500 chars)
# ---------------------------------------------------------------------------

def test_streaming_scope_gate_input_invalid():
    """Question exceeding MAX_QUESTION_CHARS triggers input_invalid."""
    from src.answer_pipeline import run_pipeline_streaming

    results = list(run_pipeline_streaming("x" * 600))

    assert len(results) == 1
    assert results[0]["type"] == "complete"
    assert results[0]["response_type"] == "input_invalid"


# ---------------------------------------------------------------------------
# PolicyAgent logging and error boundary tests
# ---------------------------------------------------------------------------

@patch("src.agent.check_scope_gate")
def test_policy_agent_run_logs(mock_scope):
    """Verify PolicyAgent.run() logs the question (scope gate short-circuit path)."""
    from src.agent import PolicyAgent
    mock_scope.return_value = {
        "answer": "Hello!", "citations": [], "tool_calls": [],
        "redirect": None, "response_type": "greeting",
    }
    agent = PolicyAgent()
    with patch("src.agent.logger") as mock_logger:
        agent.run("What is GPA?")
        mock_logger.info.assert_called()
        log_msg = mock_logger.info.call_args_list[0][0][0]
        assert "PolicyAgent.run" in log_msg


@patch("src.agent.check_scope_gate")
def test_policy_agent_run_reraises(mock_scope):
    """Verify PolicyAgent.run() re-raises exceptions after logging them."""
    from src.agent import PolicyAgent
    mock_scope.side_effect = ValueError("boom")
    agent = PolicyAgent()
    with patch("src.agent.logger") as mock_logger:
        with pytest.raises(ValueError, match="boom"):
            agent.run("test")
        mock_logger.exception.assert_called_once()
        assert "PolicyAgent.run failed" in mock_logger.exception.call_args[0][0]


@patch("src.agent.run_pipeline_streaming")
def test_policy_agent_stream_logs(mock_rps):
    """Verify PolicyAgent.stream() logs the question before streaming."""
    from src.agent import PolicyAgent
    mock_rps.return_value = iter([{"type": "complete", "answer": "hi", "response_type": "greeting", "citations": [], "tool_calls": [], "redirect": None}])
    agent = PolicyAgent()
    with patch("src.agent.logger") as mock_logger:
        list(agent.stream("Hello"))
        mock_logger.info.assert_called()
        log_msg = mock_logger.info.call_args[0][0]
        assert "PolicyAgent.stream" in log_msg
