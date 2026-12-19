"""Unit tests for src/pipeline/generate.py — streaming answer generator."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.pipeline.assess import Confidence
from src.pipeline.emit import CompleteEvent, DoneEvent, ErrorEvent, TokenEvent
from src.pipeline.generate import generate

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = "You are a policy assistant."
_TOOL_USE_BLOCK = SimpleNamespace(
    type="tool_use",
    name="retrieve_policy_chunks",
    id="tool_test_001",
    input={"query": "gpa rules", "top_k": 6},
)
_TOOL_RESPONSE = SimpleNamespace(content=[_TOOL_USE_BLOCK])
_TOOL_CALL_INFO = {
    "name": _TOOL_USE_BLOCK.name,
    "input": _TOOL_USE_BLOCK.input,
    "id": _TOOL_USE_BLOCK.id,
}
_CHUNK = {
    "distance": 0.4,
    "source_title": "Academic Standing Policy",
    "source_id": "academic_standing",
    "section": "GPA Requirements",
    "page_or_anchor": "3",
    "text": "Students must maintain a 2.0 GPA.",
    "source_type": "official",
    "official_url": "https://provost.charlotte.edu/standing",
    "policy_type": "undergraduate",
}
_RETRIEVAL_META = {
    "retrieval_query": "gpa rules",
    "chunk_count": 1,
    "chunk_distances": [0.4],
    "sources_used": ["Academic Standing Policy"],
    "model": "claude-sonnet-4-6",
    "embedding_model": "text-embedding-3-small",
}


def _make_stream_mock(tokens: list[str]) -> MagicMock:
    """Return a context-manager mock that yields tokens via text_stream."""
    stream = MagicMock()
    stream.__enter__ = MagicMock(return_value=stream)
    stream.__exit__ = MagicMock(return_value=False)
    stream.text_stream = iter(tokens)
    return stream


def _run_generate(
    chunks: list[dict] | None = None,
    confidence: Confidence = Confidence.HIGH,
    mode: str = "official",
    prompt_addendum: str = "",
    history: list[dict] | None = None,
    *,
    mock_client: MagicMock,
    suggestions: list[str] | None = None,
) -> list:
    """Drive generate() under full mock and return the event list."""
    with (
        patch("src.pipeline.generate.get_anthropic_client", return_value=mock_client),
        patch(
            "src.pipeline.generate.generate_follow_up_suggestions",
            return_value=suggestions or ["Follow-up A", "Follow-up B"],
        ),
        patch("src.pipeline.generate._load_system_prompt", return_value=_SYSTEM_PROMPT),
    ):
        return list(
            generate(
                "What is the GPA requirement?",
                chunks if chunks is not None else [_CHUNK],
                confidence,
                history,
                retrieval_meta=_RETRIEVAL_META,
                tool_response=_TOOL_RESPONSE,
                tool_use_block=_TOOL_USE_BLOCK,
                tool_call_info=_TOOL_CALL_INFO,
                mode=mode,
                prompt_addendum=prompt_addendum,
            )
        )


# ---------------------------------------------------------------------------
# Happy path: TokenEvents then DoneEvent with suggestions
# ---------------------------------------------------------------------------

def test_happy_path_yields_token_events_then_done():
    """Stream yielding tokens → TokenEvents and final DoneEvent(response_type=answer)."""
    mock_client = MagicMock()
    mock_client.messages.stream.return_value = _make_stream_mock(["Hello ", "world"])

    events = _run_generate(mock_client=mock_client)

    token_events = [e for e in events if isinstance(e, TokenEvent)]
    done_events = [e for e in events if isinstance(e, DoneEvent)]

    assert len(token_events) == 2
    assert token_events[0].text == "Hello "
    assert token_events[1].text == "world"
    assert len(done_events) == 1
    done = done_events[0]
    assert done.full_answer == "Hello world"
    assert done.response_type == "answer"
    assert done.suggestions is not None
    d = done.to_dict()
    assert "suggestions" in d


# ---------------------------------------------------------------------------
# Not-found path: stream yields NOT_FOUND_RESPONSE → DoneEvent with not_found
# ---------------------------------------------------------------------------

def test_not_found_path_yields_done_without_suggestions():
    """Stream yields NOT_FOUND_RESPONSE → DoneEvent(response_type=not_found, no suggestions)."""
    from src.constants import NOT_FOUND_RESPONSE

    mock_client = MagicMock()
    mock_client.messages.stream.return_value = _make_stream_mock([NOT_FOUND_RESPONSE])

    events = _run_generate(mock_client=mock_client)

    done_events = [e for e in events if isinstance(e, DoneEvent)]
    assert len(done_events) == 1
    done = done_events[0]
    assert done.response_type == "not_found"
    d = done.to_dict()
    assert "suggestions" not in d, "not_found done must not carry suggestions"


def test_not_found_startswith_classified_as_not_found():
    """Stream yields NOT_FOUND_RESPONSE + extra text → still DoneEvent(not_found, no citations)."""
    from src.constants import NOT_FOUND_RESPONSE

    extra = NOT_FOUND_RESPONSE + " Please contact your advisor for more information."
    mock_client = MagicMock()
    mock_client.messages.stream.return_value = _make_stream_mock([extra])

    events = _run_generate(mock_client=mock_client)

    done = next(e for e in events if isinstance(e, DoneEvent))
    assert done.response_type == "not_found"
    assert done.citations == []
    d = done.to_dict()
    assert "suggestions" not in d
    assert done.full_answer == NOT_FOUND_RESPONSE


def test_not_found_embedded_mid_text_classified_as_not_found():
    """Hybrid response: prose + sentinel mid-text + redirect → DoneEvent(not_found, no citations).

    Regression guard for Rule 3 / Rule 8 prompt conflict: LLM writes partial answer
    paragraph, appends NOT_FOUND sentinel, then adds a redirect. The sentinel is
    not at position 0, so startswith() would miss it. (sentinel in stripped) catches it.
    """
    from src.constants import NOT_FOUND_RESPONSE

    hybrid = (
        "The retrieved context mentions parking permits but doesn't contain "
        "specific information about parking locations.\n\n"
        + NOT_FOUND_RESPONSE + "\n\n"
        "For parking information, contact Parking Services."
    )
    mock_client = MagicMock()
    mock_client.messages.stream.return_value = _make_stream_mock([hybrid])

    events = _run_generate(mock_client=mock_client)

    done = next(e for e in events if isinstance(e, DoneEvent))
    assert done.response_type == "not_found"
    assert done.citations == []
    assert done.full_answer == NOT_FOUND_RESPONSE
    d = done.to_dict()
    assert "suggestions" not in d


# ---------------------------------------------------------------------------
# Pre-meta fallback: stream raises before _stream_started → single CompleteEvent
# ---------------------------------------------------------------------------

def test_pre_meta_fallback_yields_single_complete_event(caplog):
    """stream.__enter__ not reached → single CompleteEvent + WARNING log."""
    fallback_answer = "The GPA requirement is 2.0."
    content_block = SimpleNamespace(type="text", text=fallback_answer)
    sync_response = SimpleNamespace(content=[content_block])

    mock_client = MagicMock()
    mock_client.messages.stream.side_effect = RuntimeError("connection refused")
    mock_client.messages.create.return_value = sync_response

    with caplog.at_level(logging.WARNING, logger="src.pipeline.generate"):
        events = _run_generate(mock_client=mock_client)

    assert len(events) == 1, f"Expected exactly 1 CompleteEvent, got {len(events)}"
    assert isinstance(events[0], CompleteEvent)
    assert events[0].type == "complete"
    event_dict = events[0].to_dict()
    assert "retrieval_meta" in event_dict, "CompleteEvent must carry retrieval_meta"
    assert "suggestions" in event_dict, "CompleteEvent must carry suggestions for answer type"

    # WARNING log must reference "generate" and include the exception class
    assert any("generate" in r.message for r in caplog.records if r.levelno == logging.WARNING), (
        "Expected WARNING log mentioning 'generate'"
    )


def test_stream_that_breaks_before_the_first_word_is_tried_again():
    stream = _make_stream_mock([])
    stream.text_stream = MagicMock()
    stream.text_stream.__iter__.side_effect = RuntimeError("overloaded")
    client = MagicMock()
    client.messages.stream.return_value = stream
    client.messages.create.return_value = SimpleNamespace(content=[SimpleNamespace(type="text", text="An answer.")])

    events = _run_generate(mock_client=client)

    assert [(type(e), e.answer) for e in events] == [(CompleteEvent, "An answer.")]


def test_second_failed_try_yields_error_event(caplog):
    """Claude did not read the documents, so the reply must not be "Not Found". The details stay in the log."""
    client = MagicMock()
    client.messages.stream.side_effect = RuntimeError("no stream")
    client.messages.create.side_effect = RuntimeError("limit of org-123 reached")

    events = _run_generate(mock_client=client)

    assert events == [ErrorEvent(error="Service temporarily unavailable.")]
    assert "org-123" in caplog.text


# ---------------------------------------------------------------------------
# Post-meta exception propagates: one token then raise → exception escapes
# ---------------------------------------------------------------------------

def test_post_meta_exception_propagates():
    """Exception after first token is yielded propagates out — no CompleteEvent wrapping."""
    def _token_then_raise():
        yield "partial answer"
        raise RuntimeError("mid-stream failure")

    stream = MagicMock()
    stream.__enter__ = MagicMock(return_value=stream)
    stream.__exit__ = MagicMock(return_value=False)
    stream.text_stream = _token_then_raise()

    mock_client = MagicMock()
    mock_client.messages.stream.return_value = stream

    with (
        patch("src.pipeline.generate.get_anthropic_client", return_value=mock_client),
        patch(
            "src.pipeline.generate.generate_follow_up_suggestions",
            return_value=[],
        ),
        patch("src.pipeline.generate._load_system_prompt", return_value=_SYSTEM_PROMPT),
    ):
        gen = generate(
            "What is the GPA requirement?",
            [_CHUNK],
            Confidence.HIGH,
            None,
            retrieval_meta=_RETRIEVAL_META,
            tool_response=_TOOL_RESPONSE,
            tool_use_block=_TOOL_USE_BLOCK,
            tool_call_info=_TOOL_CALL_INFO,
            mode="official",
            prompt_addendum="",
        )
        # First event: the token that came through before the exception
        first = next(gen)
        assert isinstance(first, TokenEvent)
        assert first.text == "partial answer"
        # Next iteration should re-raise the RuntimeError
        with pytest.raises(RuntimeError, match="mid-stream failure"):
            next(gen)


# ---------------------------------------------------------------------------
# Hedging addendum: GOOD confidence → active_prompt contains HEDGING_ADDENDUM
# ---------------------------------------------------------------------------

def test_hedging_addendum_applied_for_good_confidence():
    """confidence == GOOD → HEDGING_ADDENDUM is appended to the system prompt."""
    from src.constants import HEDGING_ADDENDUM

    captured_call_kwargs: list[dict] = []

    def _capturing_stream(**kwargs):
        captured_call_kwargs.append(kwargs)
        return _make_stream_mock(["Answer text."])

    mock_client = MagicMock()
    mock_client.messages.stream.side_effect = _capturing_stream

    with (
        patch("src.pipeline.generate.get_anthropic_client", return_value=mock_client),
        patch(
            "src.pipeline.generate.generate_follow_up_suggestions",
            return_value=["A", "B"],
        ),
        patch("src.pipeline.generate._load_system_prompt", return_value=_SYSTEM_PROMPT),
    ):
        list(
            generate(
                "What is the GPA requirement?",
                [_CHUNK],
                Confidence.GOOD,
                None,
                retrieval_meta=_RETRIEVAL_META,
                tool_response=_TOOL_RESPONSE,
                tool_use_block=_TOOL_USE_BLOCK,
                tool_call_info=_TOOL_CALL_INFO,
                mode="official",
                prompt_addendum="",
            )
        )

    assert captured_call_kwargs, "stream was never called"
    assert HEDGING_ADDENDUM in captured_call_kwargs[0].get("system", ""), (
        "Expected HEDGING_ADDENDUM in system prompt, "
        f"got: {captured_call_kwargs[0].get('system', '')!r}"
    )


# ---------------------------------------------------------------------------
# Cost line: the answer call costs the most, so the log must show it
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("stream_works", "call"), [(True, "answer_stream"), (False, "answer")])
def test_answer_call_writes_a_cost_line(stream_works, call, caplog):
    message = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="An answer.")],
        usage=SimpleNamespace(input_tokens=1700, output_tokens=500),
    )
    stream = _make_stream_mock(["An answer."])
    stream.get_final_message.return_value = message
    client = MagicMock()
    client.messages.stream.side_effect = [stream if stream_works else RuntimeError("no stream")]
    client.messages.create.return_value = message

    with caplog.at_level(logging.INFO):
        _run_generate(mock_client=client)

    assert f"call={call} in_tok=1700 out_tok=500" in caplog.text
