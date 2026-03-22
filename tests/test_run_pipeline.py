"""Tests for run_pipeline() and related functions in answer_pipeline.py.

Every Anthropic and OpenAI API call is mocked — no live network calls.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch, call

import pytest

from src.answer_pipeline import (
    run_pipeline,
    _context_scope_check,
    _load_system_prompt,
)
from src.constants import HISTORY_ANSWER_GENERATION


# ---------------------------------------------------------------------------
# Helpers — reusable mock factories
# ---------------------------------------------------------------------------

def _make_tool_use_response(query="academic probation GPA", top_k=4):
    """Build a fake Anthropic response with a retrieve_policy_chunks tool_use block."""
    tool_block = SimpleNamespace(
        type="tool_use",
        name="retrieve_policy_chunks",
        id="tool_abc123",
        input={"query": query, "top_k": top_k},
    )
    return SimpleNamespace(content=[tool_block], stop_reason="tool_use")


def _make_answer_response(text="Students on academic probation must maintain a 2.0 GPA."):
    """Build a fake Anthropic response containing a text answer block."""
    text_block = SimpleNamespace(type="text", text=text)
    return SimpleNamespace(content=[text_block], stop_reason="end_turn")


def _make_retrieval_meta(chunks):
    """Build a plausible retrieval_meta dict from a list of chunks."""
    return {
        "retrieval_query": "academic probation GPA",
        "chunk_count": len(chunks),
        "chunk_distances": [round(c.get("distance", 0.0), 4) for c in chunks],
        "sources_used": list(dict.fromkeys(c.get("source_title", "") for c in chunks)),
        "model": "claude-sonnet-4-20250514",
        "embedding_model": "text-embedding-3-small",
    }


# ---------------------------------------------------------------------------
# 1. test_run_pipeline_happy_path
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.generate_follow_up_suggestions", return_value=["Q1?", "Q2?"])
@patch("src.answer_pipeline.get_anthropic_client")
@patch("src.answer_pipeline.retrieve_chunks_for_query")
@patch("src.answer_pipeline.parse_tool_response")
@patch("src.answer_pipeline.make_tool_selection_call")
@patch("src.answer_pipeline.check_scope_gate", return_value=None)
def test_run_pipeline_happy_path(
    mock_scope_gate,
    mock_tool_sel,
    mock_parse,
    mock_retrieve,
    mock_get_client,
    mock_suggestions,
    sample_chunks,
):
    # Tool selection returns a response object (unused directly — parse_tool_response handles it)
    tool_response = _make_tool_use_response()
    mock_tool_sel.return_value = tool_response

    # parse_tool_response returns the tool block + serialisable info dict
    tool_block = tool_response.content[0]
    tool_call_info = {"name": tool_block.name, "input": tool_block.input, "id": tool_block.id}
    mock_parse.return_value = (tool_block, tool_call_info)

    # retrieve_chunks_for_query returns (chunks, meta, prompt_addendum)
    retrieval_meta = _make_retrieval_meta(sample_chunks)
    mock_retrieve.return_value = (sample_chunks, retrieval_meta, "")

    # Answer generation client — client.messages.create returns text answer
    answer_resp = _make_answer_response()
    mock_client = MagicMock()
    mock_client.messages.create.return_value = answer_resp
    mock_get_client.return_value = mock_client

    result = run_pipeline("What is academic probation?")

    assert result["response_type"] == "answer"
    assert "citations" in result
    assert len(result["citations"]) > 0
    assert "retrieval_meta" in result
    assert result["retrieval_meta"]["chunk_count"] > 0
    assert result["answer"]  # non-empty text
    assert result["suggestions"] == ["Q1?", "Q2?"]


# ---------------------------------------------------------------------------
# 2. test_run_pipeline_greeting
# ---------------------------------------------------------------------------

def test_run_pipeline_greeting():
    """Greeting is fully deterministic (regex match) — no API mocking needed."""
    result = run_pipeline("Hello")

    assert result["response_type"] == "greeting"
    assert result["citations"] == []
    assert result["tool_calls"] == []
    assert result["answer"]  # non-empty greeting text


# ---------------------------------------------------------------------------
# 3. test_run_pipeline_refusal
# ---------------------------------------------------------------------------

def test_run_pipeline_refusal():
    """Financial aid questions are out-of-scope — deterministic refusal."""
    result = run_pipeline("How do I apply for financial aid?")

    assert result["response_type"] == "refusal"
    assert "financial aid" in result["answer"].lower() or "Financial Aid" in result["answer"]
    assert result["citations"] == []
    assert result["redirect"] is not None
    assert result["redirect"]["office"] == "Office of Financial Aid"


# ---------------------------------------------------------------------------
# 4. test_run_pipeline_input_too_long
# ---------------------------------------------------------------------------

def test_run_pipeline_input_too_long():
    """Questions exceeding MAX_QUESTION_CHARS (500) are rejected by the scope gate."""
    result = run_pipeline("x" * 501)

    assert result["response_type"] != "answer"
    assert result["response_type"] == "input_invalid"
    assert "too long" in result["answer"].lower()
    assert result["citations"] == []


# ---------------------------------------------------------------------------
# 5. test_context_scope_check_yes
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.get_anthropic_client")
def test_context_scope_check_yes(mock_get_client):
    """When the model responds 'yes', the question is in scope."""
    yes_response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="yes")]
    )
    mock_client = MagicMock()
    mock_client.messages.create.return_value = yes_response
    mock_get_client.return_value = mock_client

    history = [
        {"role": "user", "content": "What is academic probation?"},
        {"role": "assistant", "content": "Academic probation is a warning status..."},
    ]
    result = _context_scope_check("follow up?", history)

    assert result is True
    mock_client.messages.create.assert_called_once()


# ---------------------------------------------------------------------------
# 6. test_context_scope_check_no
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.get_anthropic_client")
def test_context_scope_check_no(mock_get_client):
    """When the model responds 'no', the question is out of scope."""
    no_response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="no")]
    )
    mock_client = MagicMock()
    mock_client.messages.create.return_value = no_response
    mock_get_client.return_value = mock_client

    history = [
        {"role": "user", "content": "What is academic probation?"},
        {"role": "assistant", "content": "Academic probation is a warning status..."},
    ]
    result = _context_scope_check("How is the weather today?", history)

    assert result is False
    mock_client.messages.create.assert_called_once()


# ---------------------------------------------------------------------------
# 7. test_load_system_prompt
# ---------------------------------------------------------------------------

def test_load_system_prompt():
    """System prompt loads from disk and contains expected content."""
    _load_system_prompt.cache_clear()
    prompt = _load_system_prompt()

    assert isinstance(prompt, str)
    assert len(prompt) > 0
    # The prompt may wrap "UNC Charlotte" across lines; normalise whitespace for the check
    normalised = " ".join(prompt.split())
    assert "UNC Charlotte" in normalised


# ---------------------------------------------------------------------------
# 8. test_conversation_history_truncation
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.generate_follow_up_suggestions", return_value=[])
@patch("src.answer_pipeline.get_anthropic_client")
@patch("src.answer_pipeline.retrieve_chunks_for_query")
@patch("src.answer_pipeline.parse_tool_response")
@patch("src.answer_pipeline.make_tool_selection_call")
@patch("src.answer_pipeline.check_scope_gate", return_value=None)
def test_conversation_history_truncation(
    mock_scope_gate,
    mock_tool_sel,
    mock_parse,
    mock_retrieve,
    mock_get_client,
    mock_suggestions,
    sample_chunks,
):
    # Build a long conversation history (20 messages = 10 turn pairs)
    long_history = []
    for i in range(10):
        long_history.append({"role": "user", "content": f"Question {i}"})
        long_history.append({"role": "assistant", "content": f"Answer {i}"})
    assert len(long_history) == 20

    # Tool selection returns a retrieve_policy_chunks call
    tool_response = _make_tool_use_response()
    mock_tool_sel.return_value = tool_response

    tool_block = tool_response.content[0]
    tool_call_info = {"name": tool_block.name, "input": tool_block.input, "id": tool_block.id}
    mock_parse.return_value = (tool_block, tool_call_info)

    retrieval_meta = _make_retrieval_meta(sample_chunks)
    mock_retrieve.return_value = (sample_chunks, retrieval_meta, "")

    # Answer generation — capture the messages arg
    answer_resp = _make_answer_response()
    mock_client = MagicMock()
    mock_client.messages.create.return_value = answer_resp
    mock_get_client.return_value = mock_client

    result = run_pipeline(
        "What is the GPA requirement?",
        conversation_history=long_history,
    )

    assert result["response_type"] == "answer"

    # Inspect the messages passed to client.messages.create (answer generation call)
    create_call = mock_client.messages.create.call_args
    messages = create_call.kwargs.get("messages") or create_call[1].get("messages")

    # build_answer_messages prepends history[-HISTORY_ANSWER_GENERATION:],
    # then adds: user question, assistant tool call, user tool_result = 3 more
    # So total messages = HISTORY_ANSWER_GENERATION + 3
    history_portion = messages[:-3]  # everything before the 3 pipeline-added messages
    assert len(history_portion) <= HISTORY_ANSWER_GENERATION
    # The 20-message history should have been truncated
    assert len(history_portion) < 20


# ---------------------------------------------------------------------------
# 9. test_embedding_error_returns_friendly_message
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.retrieve_chunks_for_query")
@patch("src.answer_pipeline.parse_tool_response")
@patch("src.answer_pipeline.make_tool_selection_call")
@patch("src.answer_pipeline.check_scope_gate", return_value=None)
def test_embedding_error_returns_friendly_message(
    mock_scope_gate,
    mock_tool_sel,
    mock_parse,
    mock_retrieve,
):
    """When retrieve_chunks_for_query raises EmbeddingError, pipeline returns
    a user-friendly not_found response mentioning the embedding service."""
    from src.exceptions import EmbeddingError

    tool_response = _make_tool_use_response()
    mock_tool_sel.return_value = tool_response

    tool_block = tool_response.content[0]
    tool_call_info = {"name": tool_block.name, "input": tool_block.input, "id": tool_block.id}
    mock_parse.return_value = (tool_block, tool_call_info)

    mock_retrieve.side_effect = EmbeddingError("Embedding API connection failed")

    result = run_pipeline("What is academic probation?")

    assert result["response_type"] == "not_found"
    assert "embedding service" in result["answer"].lower()


# ---------------------------------------------------------------------------
# 10. test_context_scope_check_returns_true_on_yes
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.get_anthropic_client")
def test_context_scope_check_returns_true_on_yes(mock_get_client):
    """_context_scope_check returns True when the model answers 'yes'."""
    yes_response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="yes")]
    )
    mock_client = MagicMock()
    mock_client.messages.create.return_value = yes_response
    mock_get_client.return_value = mock_client

    result = _context_scope_check(
        "Is this about grades?",
        [{"role": "user", "content": "prev"}],
    )

    assert result is True


# ---------------------------------------------------------------------------
# 11. test_context_scope_check_returns_false_on_no
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.get_anthropic_client")
def test_context_scope_check_returns_false_on_no(mock_get_client):
    """_context_scope_check returns False when the model answers 'no'."""
    no_response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="no")]
    )
    mock_client = MagicMock()
    mock_client.messages.create.return_value = no_response
    mock_get_client.return_value = mock_client

    result = _context_scope_check(
        "What is the weather?",
        [{"role": "user", "content": "prev"}],
    )

    assert result is False


# ---------------------------------------------------------------------------
# 12. test_context_scope_check_api_failure_returns_true
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.get_anthropic_client")
def test_context_scope_check_api_failure_returns_true(mock_get_client):
    """When the scope-check API call fails, _context_scope_check fails open (True)."""
    import httpx
    import anthropic

    mock_client = MagicMock()
    mock_client.messages.create.side_effect = anthropic.APIError(
        message="server error",
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"),
        body=None,
    )
    mock_get_client.return_value = mock_client

    result = _context_scope_check(
        "follow up question",
        [{"role": "user", "content": "prev"}],
    )

    assert result is True


# ---------------------------------------------------------------------------
# 13. test_unicode_sanitization_in_scope_check
# ---------------------------------------------------------------------------

@patch("src.answer_pipeline.get_anthropic_client")
def test_unicode_sanitization_in_scope_check(mock_get_client):
    """_context_scope_check strips dangerous Unicode (line/para separators, null)."""
    yes_response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="yes")]
    )
    mock_client = MagicMock()
    mock_client.messages.create.return_value = yes_response
    mock_get_client.return_value = mock_client

    _context_scope_check(
        "test\u2028question\u2029here\x00end",
        [{"role": "user", "content": "prev"}],
    )

    # Inspect the prompt passed to the API
    create_call = mock_client.messages.create.call_args
    messages = create_call.kwargs.get("messages") or create_call[1].get("messages")
    prompt_content = messages[0]["content"]

    assert "\u2028" not in prompt_content
    assert "\u2029" not in prompt_content
    assert "\x00" not in prompt_content
