"""Tests for the canonical answer() pipeline — replaces legacy run_pipeline() tests.

Every Anthropic and OpenAI API call is mocked — no live network calls.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.constants import HISTORY_ANSWER_GENERATION
from src.pipeline.emit import CompleteEvent, DoneEvent, ErrorEvent, MetaEvent
from src.pipeline.generate import _load_system_prompt
from src.pipeline.scope import _context_scope_check

# ---------------------------------------------------------------------------
# Helpers — reusable mock factories
# ---------------------------------------------------------------------------


def _make_tool_use_block(query="academic probation GPA", top_k=4):
    return SimpleNamespace(
        type="tool_use", name="retrieve_policy_chunks",
        id="tool_abc123", input={"query": query, "top_k": top_k},
    )


def _make_retrieval_meta(chunks, query="academic probation GPA"):
    return {
        "retrieval_query": query,
        "chunk_count": len(chunks),
        "chunk_distances": [round(c.get("distance", 0.0), 4) for c in chunks],
        "sources_used": list(dict.fromkeys(c.get("source_title", "") for c in chunks)),
        "model": "claude-sonnet-4-20250514",
        "embedding_model": "text-embedding-3-small",
    }


def _make_retrieve_gen(chunks, meta, tool_call_info):
    """Return a callable that produces a generator yielding MetaEvent then RetrieveResult."""
    from src.context_builder import _build_citations
    from src.pipeline.emit import MetaEvent
    from src.pipeline.retrieve import RetrieveResult

    def _gen(*args, **kwargs):
        if chunks:
            yield MetaEvent(
                citations=_build_citations(chunks),
                retrieval_meta=meta,
                tool_calls=[tool_call_info],
                response_type="answer",
            )
        return RetrieveResult(
            chunks=chunks, retrieval_meta=meta,
            prompt_addendum="", tool_call_info=tool_call_info,
        )
    return _gen


def _make_stream_mock(tokens):
    """Return a context-manager mock with .text_stream = iter(tokens)."""
    m = MagicMock()
    m.__enter__ = MagicMock(return_value=m)
    m.__exit__ = MagicMock(return_value=False)
    m.text_stream = iter(tokens)
    return m


def _drain(gen) -> dict:
    """Drain an answer() generator into a run_pipeline()-compatible result dict."""
    events = list(gen)
    if not events:
        return {}
    first = events[0]
    if isinstance(first, CompleteEvent):
        return {
            "response_type": first.response_type,
            "answer": first.answer,
            "citations": first.citations,
            "tool_calls": first.tool_calls,
            "redirect": first.redirect,
            "retrieval_meta": first.retrieval_meta,
            "suggestions": first.suggestions or [],
        }
    if isinstance(first, ErrorEvent):
        return {
            "response_type": "not_found",
            "answer": first.error,
            "citations": [], "tool_calls": [], "redirect": None, "retrieval_meta": None,
        }
    # Streaming path: MetaEvent + TokenEvents + DoneEvent
    meta = next((e for e in events if isinstance(e, MetaEvent)), None)
    done = next((e for e in events if isinstance(e, DoneEvent)), None)
    return {
        "response_type": done.response_type if done else "not_found",
        "answer": done.full_answer if done else "",
        "citations": done.citations if done else (meta.citations if meta else []),
        "tool_calls": meta.tool_calls if meta else [],
        "redirect": meta.redirect if meta else None,
        "retrieval_meta": meta.retrieval_meta if meta else None,
        "suggestions": done.suggestions if done else [],
    }


# ---------------------------------------------------------------------------
# 1. test_run_pipeline_happy_path (rewritten against answer())
# ---------------------------------------------------------------------------

@patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=["Q1?", "Q2?"])
@patch("src.pipeline.generate.get_anthropic_client")
@patch("src.pipeline.answer.retrieve")
@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_run_pipeline_happy_path(
    _scope, _tool_sel, _parse, _retrieve, _get_client, _suggestions, sample_chunks,
):
    from src.pipeline import answer

    block = _make_tool_use_block()
    info = {"name": block.name, "input": block.input, "id": block.id}
    _tool_sel.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
    _parse.return_value = (block, info)

    meta = _make_retrieval_meta(sample_chunks)
    _retrieve.side_effect = _make_retrieve_gen(sample_chunks, meta, info)

    mock_stream = _make_stream_mock(["Students on academic probation must maintain a 2.0 GPA."])
    mock_client = MagicMock()
    mock_client.messages.stream.return_value = mock_stream
    _get_client.return_value = mock_client

    result = _drain(answer("What is academic probation?"))

    assert result["response_type"] == "answer"
    assert "citations" in result
    assert len(result["citations"]) > 0
    assert "retrieval_meta" in result
    assert result["retrieval_meta"]["chunk_count"] > 0
    assert result["answer"]
    assert result["suggestions"] == ["Q1?", "Q2?"]


# ---------------------------------------------------------------------------
# 2. test_run_pipeline_greeting
# ---------------------------------------------------------------------------

def test_run_pipeline_greeting():
    """Greeting is fully deterministic (regex match) — no API mocking needed."""
    from src.pipeline import answer

    result = _drain(answer("Hello"))

    assert result["response_type"] == "greeting"
    assert result["citations"] == []
    assert result["tool_calls"] == []
    assert result["answer"]


# ---------------------------------------------------------------------------
# 3. test_run_pipeline_refusal
# ---------------------------------------------------------------------------

def test_run_pipeline_refusal():
    """Financial aid questions are out-of-scope — deterministic refusal."""
    from src.pipeline import answer

    result = _drain(answer("How do I apply for financial aid?"))

    assert result["response_type"] == "refusal"
    assert "financial aid" in result["answer"].lower() or "Financial Aid" in result["answer"]
    assert result["citations"] == []
    assert result["redirect"] is not None


# ---------------------------------------------------------------------------
# 4. test_run_pipeline_input_too_long
# ---------------------------------------------------------------------------

def test_run_pipeline_input_too_long():
    """Questions exceeding MAX_QUESTION_CHARS (500) are rejected by the scope gate."""
    from src.pipeline import answer

    result = _drain(answer("x" * 501))

    assert result["response_type"] == "input_invalid"
    assert "too long" in result["answer"].lower()
    assert result["citations"] == []


# ---------------------------------------------------------------------------
# 5. test_context_scope_check_yes
# ---------------------------------------------------------------------------

@patch("src.pipeline.scope.get_anthropic_client")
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

@patch("src.pipeline.scope.get_anthropic_client")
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
# 7. test_load_system_prompt (retargeted to src.pipeline.generate)
# ---------------------------------------------------------------------------

def test_load_system_prompt():
    """System prompt loads from disk and contains expected content."""
    _load_system_prompt.cache_clear()
    prompt = _load_system_prompt()

    assert isinstance(prompt, str)
    assert len(prompt) > 0
    normalised = " ".join(prompt.split())
    assert "UNC Charlotte" in normalised


# ---------------------------------------------------------------------------
# 8. test_conversation_history_truncation (rewritten against answer())
# ---------------------------------------------------------------------------

@patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
@patch("src.pipeline.generate.get_anthropic_client")
@patch("src.pipeline.answer.retrieve")
@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_conversation_history_truncation(
    _scope, _tool_sel, _parse, _retrieve, _get_client, _suggestions, sample_chunks,
):
    from src.pipeline import answer

    long_history = []
    for i in range(10):
        long_history.append({"role": "user", "content": f"Question {i}"})
        long_history.append({"role": "assistant", "content": f"Answer {i}"})
    assert len(long_history) == 20

    block = _make_tool_use_block(query="What is the GPA requirement?")
    info = {"name": block.name, "input": block.input, "id": block.id}
    _tool_sel.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
    _parse.return_value = (block, info)

    meta = _make_retrieval_meta(sample_chunks, "What is the GPA requirement?")
    _retrieve.side_effect = _make_retrieve_gen(sample_chunks, meta, info)

    mock_stream = _make_stream_mock(["GPA answer text."])
    mock_client = MagicMock()
    mock_client.messages.stream.return_value = mock_stream
    _get_client.return_value = mock_client

    result = _drain(answer("What is the GPA requirement?", conversation_history=long_history))

    assert result["response_type"] == "answer"

    # Inspect the messages passed to client.messages.stream (generate call)
    stream_call_args = mock_client.messages.stream.call_args
    messages = stream_call_args.kwargs.get("messages") or stream_call_args[1].get("messages", [])

    # build_answer_messages prepends history[-HISTORY_ANSWER_GENERATION:],
    # then adds: user question, assistant tool call, user tool_result = 3 more
    history_portion = messages[:-3]
    assert len(history_portion) <= HISTORY_ANSWER_GENERATION
    assert len(history_portion) < 20


# ---------------------------------------------------------------------------
# 9. test_embedding_error_returns_error_event (rewritten against answer())
# ---------------------------------------------------------------------------

@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_embedding_error_returns_error_event(_scope, _tool_sel, _parse):
    """When retrieve raises EmbeddingError, answer() yields a single ErrorEvent."""
    from src.exceptions import EmbeddingError
    from src.pipeline import answer

    block = _make_tool_use_block()
    info = {"name": block.name, "input": block.input, "id": block.id}
    _tool_sel.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
    _parse.return_value = (block, info)

    def _embedding_error_gen(*args, **kwargs):
        raise EmbeddingError("Embedding API connection failed")
        yield  # makes this a generator function

    with patch("src.pipeline.answer.retrieve", side_effect=_embedding_error_gen):
        events = list(answer("What is academic probation?"))

    assert len(events) == 1
    assert isinstance(events[0], ErrorEvent)
    assert "embedding" in events[0].error.lower()


# ---------------------------------------------------------------------------
# 10. test_context_scope_check_returns_true_on_yes
# ---------------------------------------------------------------------------

@patch("src.pipeline.scope.get_anthropic_client")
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

@patch("src.pipeline.scope.get_anthropic_client")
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

@patch("src.pipeline.scope.get_anthropic_client")
def test_context_scope_check_api_failure_returns_true(mock_get_client):
    """When the scope-check API call fails, _context_scope_check fails open (True)."""
    import anthropic
    import httpx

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

@patch("src.pipeline.scope.get_anthropic_client")
def test_unicode_sanitization_in_scope_check(mock_get_client):
    """_context_scope_check strips dangerous Unicode (line/para separators, null)."""
    yes_response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="yes")]
    )
    mock_client = MagicMock()
    mock_client.messages.create.return_value = yes_response
    mock_get_client.return_value = mock_client

    _context_scope_check(
        "test question here\x00end",
        [{"role": "user", "content": "prev"}],
    )

    create_call = mock_client.messages.create.call_args
    messages = create_call.kwargs.get("messages") or create_call[1].get("messages")
    prompt_content = messages[0]["content"]

    assert " " not in prompt_content
    assert " " not in prompt_content
    assert "\x00" not in prompt_content
