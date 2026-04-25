"""Tests for the canonical answer() streaming pipeline.

PolicyAgent tests removed in M002 S05 — canonical single-path via answer().
Every Anthropic and OpenAI call is mocked — no live API traffic.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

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


def _make_retrieve_gen(chunks, meta, tool_call_info):
    """Return a callable producing a generator that yields MetaEvent then RetrieveResult."""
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


# ---------------------------------------------------------------------------
# 1. Streaming happy path — meta → tokens → done
# ---------------------------------------------------------------------------

@patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
@patch("src.pipeline.generate.get_anthropic_client")
@patch("src.pipeline.answer.retrieve")
@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_streaming_happy_path(_scope, _tool_sel, _parse, _retrieve, _get_client, _suggestions):
    """Full streaming path: MetaEvent → TokenEvents → DoneEvent."""
    from src.pipeline import answer
    from src.pipeline.emit import DoneEvent, MetaEvent, TokenEvent

    block = _make_tool_use_block()
    info = _make_tool_call_info(block)
    chunks = _make_chunks()
    meta = _make_retrieval_meta(chunks)

    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, info)
    _retrieve.side_effect = _make_retrieve_gen(chunks, meta, info)

    mock_stream = _make_stream_mock(["Answer ", "text ", "here."])
    mock_client = MagicMock()
    mock_client.messages.stream.return_value = mock_stream
    _get_client.return_value = mock_client

    events = list(answer("What is GPA?"))

    # First event must be MetaEvent
    assert isinstance(events[0], MetaEvent)
    assert "citations" in events[0].to_dict()
    assert events[0].response_type == "answer"

    # Middle events are TokenEvents
    token_events = [e for e in events if isinstance(e, TokenEvent)]
    assert len(token_events) == 3
    assert token_events[0].text == "Answer "
    assert token_events[1].text == "text "
    assert token_events[2].text == "here."

    # Last event is DoneEvent
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].full_answer == "Answer text here."
    assert events[-1].response_type == "answer"


# ---------------------------------------------------------------------------
# 2. Streaming greeting (early exit — scope gate returns CompleteEvent)
# ---------------------------------------------------------------------------

def test_streaming_greeting():
    """Greeting input yields a single CompleteEvent with response_type='greeting'."""
    from src.pipeline import answer
    from src.pipeline.emit import CompleteEvent

    events = list(answer("Hello"))

    assert len(events) == 1
    assert isinstance(events[0], CompleteEvent)
    assert events[0].response_type == "greeting"
    assert events[0].answer
    assert events[0].citations == []


# ---------------------------------------------------------------------------
# 3. Streaming error fallback — pre-meta stream exception → CompleteEvent
# ---------------------------------------------------------------------------

@patch("src.pipeline.generate._sync_fallback_generate",
       return_value=("GPA is calculated by dividing quality points by credit hours.", "answer"))
@patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
@patch("src.pipeline.generate.get_anthropic_client")
@patch("src.pipeline.answer.retrieve")
@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_streaming_error_fallback(
    _scope, _tool_sel, _parse, _retrieve, _get_client, _suggestions, _fallback,
):
    """When streaming raises pre-meta, answer() yields MetaEvent then CompleteEvent fallback."""
    from src.pipeline import answer
    from src.pipeline.emit import CompleteEvent, MetaEvent

    block = _make_tool_use_block()
    info = _make_tool_call_info(block)
    chunks = _make_chunks()
    meta = _make_retrieval_meta(chunks)

    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, info)
    _retrieve.side_effect = _make_retrieve_gen(chunks, meta, info)

    # Make client.messages.stream raise before _stream_started flips
    mock_client = MagicMock()
    mock_client.messages.stream.side_effect = Exception("API connection lost")
    _get_client.return_value = mock_client

    events = list(answer("What is GPA?"))

    # answer() yields: MetaEvent (from retrieve) → CompleteEvent (sync fallback)
    assert any(isinstance(e, MetaEvent) for e in events)
    complete_events = [e for e in events if isinstance(e, CompleteEvent)]
    assert len(complete_events) == 1
    assert complete_events[0].response_type == "answer"
    assert "GPA" in complete_events[0].answer


# ---------------------------------------------------------------------------
# 4. Streaming — EmbeddingError during retrieval → single ErrorEvent
# ---------------------------------------------------------------------------

@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_streaming_embedding_error(_scope, _tool_sel, _parse):
    """EmbeddingError during retrieval yields a single ErrorEvent."""
    from src.pipeline import answer
    from src.pipeline.emit import ErrorEvent

    block = _make_tool_use_block()
    info = _make_tool_call_info(block)

    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, info)

    def _embedding_error_gen(*args, **kwargs):
        raise EmbeddingError("Embedding API connection failed")
        yield  # makes this a generator function

    with patch("src.pipeline.answer.retrieve", side_effect=_embedding_error_gen):
        events = list(answer("What is GPA?"))

    assert len(events) == 1
    assert isinstance(events[0], ErrorEvent)
    assert "embedding" in events[0].error.lower()


# ---------------------------------------------------------------------------
# 5. Streaming — scope gate refusal (financial aid, deterministic)
# ---------------------------------------------------------------------------

def test_streaming_scope_gate_refusal():
    """Financial aid question triggers scope gate refusal — no mocking needed."""
    from src.pipeline import answer
    from src.pipeline.emit import CompleteEvent

    events = list(answer("How do I apply for financial aid?"))

    assert len(events) == 1
    assert isinstance(events[0], CompleteEvent)
    assert events[0].response_type == "refusal"


# ---------------------------------------------------------------------------
# 6. Streaming — scope gate input_invalid (over 500 chars)
# ---------------------------------------------------------------------------

def test_streaming_scope_gate_input_invalid():
    """Question exceeding MAX_QUESTION_CHARS triggers input_invalid CompleteEvent."""
    from src.pipeline import answer
    from src.pipeline.emit import CompleteEvent

    events = list(answer("x" * 600))

    assert len(events) == 1
    assert isinstance(events[0], CompleteEvent)
    assert events[0].response_type == "input_invalid"
