"""Unit tests for src/pipeline/answer.py — canonical pipeline orchestrator."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.exceptions import APIServiceError, EmbeddingError
from src.pipeline.assess import Confidence
from src.pipeline.emit import CompleteEvent, DoneEvent, ErrorEvent, MetaEvent, TokenEvent
from src.pipeline.retrieve import RetrieveResult
from src.pipeline.scope import ScopeResult

# Patch targets (names as imported in answer.py)
_MOD = "src.pipeline.answer"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_CHUNK = {
    "distance": 0.5,
    "source_title": "Undergraduate Academic Catalog",
    "source_id": "ugac",
    "section": "Graduation Requirements",
    "page_or_anchor": "#graduation",
    "text": "120 credit hours required.",
    "source_type": "official",
    "official_url": "https://catalog.uncc.edu",
    "policy_type": "undergraduate",
}
_RETRIEVAL_META = {
    "retrieval_query": "graduation requirements",
    "chunk_count": 1,
    "chunk_distances": [0.5],
    "sources_used": ["Undergraduate Academic Catalog"],
    "model": "claude-sonnet-4-6",
    "embedding_model": "text-embedding-3-small",
}
_TOOL_CALL_INFO = {
    "name": "retrieve_policy_chunks",
    "input": {"query": "graduation requirements", "top_k": 6},
    "id": "toolu_TEST01",
}


def _make_meta_event() -> MetaEvent:
    return MetaEvent(
        citations=[],
        retrieval_meta=_RETRIEVAL_META,
        tool_calls=[_TOOL_CALL_INFO],
        response_type="answer",
        redirect=None,
    )


def _make_retrieve_result(chunks: list[dict] | None = None) -> RetrieveResult:
    return RetrieveResult(
        chunks=chunks if chunks is not None else [_CHUNK],
        retrieval_meta=_RETRIEVAL_META,
        prompt_addendum="",
        tool_call_info=_TOOL_CALL_INFO,
    )


def _gen_retrieve(meta_event: MetaEvent | None, result: RetrieveResult):
    """Generator factory matching retrieve()'s contract: yield MetaEvent, return RetrieveResult."""
    def _gen(*args, **kwargs):
        if meta_event is not None:
            yield meta_event
        return result
    return MagicMock(side_effect=_gen)


def _make_tool_use_block(query: str = "graduation requirements") -> MagicMock:
    block = MagicMock()
    block.type = "tool_use"
    block.name = "retrieve_policy_chunks"
    block.id = "toolu_TEST01"
    block.input = {"query": query, "top_k": 6}
    return block


def _make_api_response(tool_use_block: MagicMock) -> MagicMock:
    response = MagicMock()
    response.content = [tool_use_block]
    return response


# ---------------------------------------------------------------------------
# 1. Scope early-exit
# ---------------------------------------------------------------------------

def test_scope_early_exit_yields_single_complete_event():
    """scope() → ScopeResult(label='greeting') → single CompleteEvent(response_type='greeting')."""
    scope_result = ScopeResult(label="greeting", response="Hello!", redirect=None)

    with patch(f"{_MOD}.scope", return_value=scope_result):
        from src.pipeline.answer import answer
        events = list(answer("hi"))

    assert len(events) == 1
    assert isinstance(events[0], CompleteEvent)
    assert events[0].type == "complete"
    assert events[0].response_type == "greeting"
    assert events[0].answer == "Hello!"


# ---------------------------------------------------------------------------
# 2. Tool selection returns no retrieve_policy_chunks block
# ---------------------------------------------------------------------------

def test_tool_selection_no_tool_yields_not_found():
    """parse_tool_response returns (None, None) → single CompleteEvent(response_type='not_found')."""
    api_response = MagicMock()

    with (
        patch(f"{_MOD}.scope", return_value=None),
        patch("src.pipeline.generate._load_system_prompt", return_value="system"),
        patch(f"{_MOD}.make_tool_selection_call", return_value=api_response),
        patch(f"{_MOD}.parse_tool_response", return_value=(None, None)),
    ):
        from src.pipeline.answer import answer
        events = list(answer("What is the GPA requirement?"))

    assert len(events) == 1
    assert isinstance(events[0], CompleteEvent)
    assert events[0].response_type == "not_found"


# ---------------------------------------------------------------------------
# 3. Happy path — HIGH confidence, no refinement
# ---------------------------------------------------------------------------

def test_happy_path_high_confidence():
    """scope→None, retrieve→chunks, assess→HIGH, generate→Token+Done, refine not called."""
    block = _make_tool_use_block()
    api_response = _make_api_response(block)
    meta = _make_meta_event()
    result = _make_retrieve_result()

    mock_retrieve = _gen_retrieve(meta, result)
    mock_refine = MagicMock()
    mock_generate = MagicMock(return_value=iter([
        TokenEvent(text="Answer text."),
        DoneEvent(full_answer="Answer text.", response_type="answer", citations=[]),
    ]))

    with (
        patch(f"{_MOD}.scope", return_value=None),
        patch("src.pipeline.generate._load_system_prompt", return_value="system"),
        patch(f"{_MOD}.make_tool_selection_call", return_value=api_response),
        patch(f"{_MOD}.parse_tool_response", return_value=(block, _TOOL_CALL_INFO)),
        patch(f"{_MOD}.retrieve", mock_retrieve),
        patch(f"{_MOD}.assess", return_value=Confidence.HIGH),
        patch(f"{_MOD}.refine", mock_refine),
        patch(f"{_MOD}.generate", mock_generate),
    ):
        from src.pipeline.answer import answer
        events = list(answer("What are graduation requirements?"))

    types = [type(e).__name__ for e in events]
    assert types == ["MetaEvent", "TokenEvent", "DoneEvent"], f"Got event types: {types}"
    assert mock_refine.call_count == 0, "refine must not be called when confidence is HIGH"
    assert mock_retrieve.call_count == 1


# ---------------------------------------------------------------------------
# 4. Refinement trigger — LOW → refine → re-retrieve → GOOD
# ---------------------------------------------------------------------------

def test_refinement_trigger_exactly_one_meta_event():
    """assess→LOW, refine→'refined q', 2nd retrieve→non-empty, assess→GOOD; one MetaEvent out."""
    block = _make_tool_use_block()
    api_response = _make_api_response(block)
    meta = _make_meta_event()
    result1 = _make_retrieve_result()
    result2 = _make_retrieve_result(chunks=[{**_CHUNK, "distance": 0.3}])

    # First retrieve yields MetaEvent (discarded) + returns result1; second yields meta2 + returns result2
    meta2 = _make_meta_event()
    retrieve_calls = [
        _gen_retrieve(meta, result1),
        _gen_retrieve(meta2, result2),
    ]
    call_idx = {"i": 0}

    def _retrieve_side_effect(*args, **kwargs):
        gen_factory = retrieve_calls[call_idx["i"]]
        call_idx["i"] += 1
        return gen_factory(*args, **kwargs)

    mock_retrieve = MagicMock(side_effect=_retrieve_side_effect)
    final_confidence_captured: list[Confidence] = []

    def _mock_generate(*args, **kwargs):
        final_confidence_captured.append(args[2])  # positional: question, chunks, confidence
        return iter([
            TokenEvent(text="refined answer"),
            DoneEvent(full_answer="refined answer", response_type="answer", citations=[]),
        ])

    with (
        patch(f"{_MOD}.scope", return_value=None),
        patch("src.pipeline.generate._load_system_prompt", return_value="system"),
        patch(f"{_MOD}.make_tool_selection_call", return_value=api_response),
        patch(f"{_MOD}.parse_tool_response", return_value=(block, _TOOL_CALL_INFO)),
        patch(f"{_MOD}.retrieve", mock_retrieve),
        patch(f"{_MOD}.assess", side_effect=[Confidence.LOW, Confidence.GOOD]),
        patch(f"{_MOD}.refine", return_value="refined query"),
        patch(f"{_MOD}.generate", side_effect=_mock_generate),
    ):
        from src.pipeline.answer import answer
        events = list(answer("graduation requirements?"))

    meta_events = [e for e in events if isinstance(e, MetaEvent)]
    assert len(meta_events) == 1, f"Expected exactly 1 MetaEvent, got {len(meta_events)}"
    assert mock_retrieve.call_count == 2, f"Expected retrieve called twice, got {mock_retrieve.call_count}"
    assert final_confidence_captured == [Confidence.GOOD], (
        f"Expected generate called with GOOD, got {final_confidence_captured}"
    )


# ---------------------------------------------------------------------------
# 5. Refine returns None — retrieve stays at 1 call, confidence stays LOW
# ---------------------------------------------------------------------------

def test_refine_returns_none_keeps_original_chunks():
    """assess→LOW, refine→None: retrieve called once, generate invoked with LOW confidence."""
    block = _make_tool_use_block()
    api_response = _make_api_response(block)
    meta = _make_meta_event()
    result = _make_retrieve_result()

    mock_retrieve = _gen_retrieve(meta, result)
    confidence_passed: list[Confidence] = []

    def _mock_generate(*args, **kwargs):
        confidence_passed.append(args[2])
        return iter([DoneEvent(full_answer="answer", response_type="answer", citations=[])])

    with (
        patch(f"{_MOD}.scope", return_value=None),
        patch("src.pipeline.generate._load_system_prompt", return_value="system"),
        patch(f"{_MOD}.make_tool_selection_call", return_value=api_response),
        patch(f"{_MOD}.parse_tool_response", return_value=(block, _TOOL_CALL_INFO)),
        patch(f"{_MOD}.retrieve", mock_retrieve),
        patch(f"{_MOD}.assess", return_value=Confidence.LOW),
        patch(f"{_MOD}.refine", return_value=None),
        patch(f"{_MOD}.generate", side_effect=_mock_generate),
    ):
        from src.pipeline.answer import answer
        list(answer("what is gpa policy?"))

    assert mock_retrieve.call_count == 1, "retrieve must be called once when refine returns None"
    assert confidence_passed == [Confidence.LOW], "generate must receive LOW when refine returns None"


# ---------------------------------------------------------------------------
# 6. Empty retrieve — single not_found CompleteEvent; refine/generate not called
# ---------------------------------------------------------------------------

def test_empty_retrieve_yields_not_found_complete():
    """retrieve returns empty chunks → single CompleteEvent(not_found); no refine/generate."""
    block = _make_tool_use_block()
    api_response = _make_api_response(block)
    empty_result = _make_retrieve_result(chunks=[])

    mock_retrieve = _gen_retrieve(None, empty_result)  # no MetaEvent, empty chunks
    mock_refine = MagicMock()
    mock_generate = MagicMock()

    with (
        patch(f"{_MOD}.scope", return_value=None),
        patch("src.pipeline.generate._load_system_prompt", return_value="system"),
        patch(f"{_MOD}.make_tool_selection_call", return_value=api_response),
        patch(f"{_MOD}.parse_tool_response", return_value=(block, _TOOL_CALL_INFO)),
        patch(f"{_MOD}.retrieve", mock_retrieve),
        patch(f"{_MOD}.assess", return_value=Confidence.LOW),
        patch(f"{_MOD}.refine", mock_refine),
        patch(f"{_MOD}.generate", mock_generate),
    ):
        from src.pipeline.answer import answer
        events = list(answer("what is the gpa requirement?"))

    assert len(events) == 1, f"Expected 1 event, got {len(events)}"
    assert isinstance(events[0], CompleteEvent)
    assert events[0].response_type == "not_found"
    assert mock_refine.call_count == 0
    assert mock_generate.call_count == 0


# ---------------------------------------------------------------------------
# 7. EmbeddingError in first-retrieval loop → single ErrorEvent
# ---------------------------------------------------------------------------

def test_answer_embedding_error_yields_error_event():
    """retrieve raises EmbeddingError → exactly one ErrorEvent with matching .error string."""
    block = _make_tool_use_block()
    api_response = _make_api_response(block)
    err_msg = "embedding API unavailable"

    def _raising_retrieve(*args, **kwargs):
        raise EmbeddingError(err_msg)
        yield  # make it a generator

    with (
        patch(f"{_MOD}.scope", return_value=None),
        patch("src.pipeline.generate._load_system_prompt", return_value="system"),
        patch(f"{_MOD}.make_tool_selection_call", return_value=api_response),
        patch(f"{_MOD}.parse_tool_response", return_value=(block, _TOOL_CALL_INFO)),
        patch(f"{_MOD}.retrieve", side_effect=_raising_retrieve),
    ):
        from src.pipeline.answer import answer
        events = list(answer("What are graduation requirements?"))

    assert len(events) == 1, f"Expected exactly 1 event, got {len(events)}: {events}"
    assert isinstance(events[0], ErrorEvent), f"Expected ErrorEvent, got {type(events[0])}"
    assert events[0].error == err_msg


def test_failed_first_call_to_claude_yields_error_event(caplog):
    """The documents were not searched, so the reply must not be "Not Found"."""
    with (
        patch(f"{_MOD}.scope", return_value=None),
        patch(f"{_MOD}.make_tool_selection_call", side_effect=APIServiceError("Service busy.")),
    ):
        from src.pipeline.answer import answer
        events = list(answer("What are graduation requirements?"))

    assert events == [ErrorEvent(error="Service busy.")]
    assert "Service busy." in caplog.text


# ---------------------------------------------------------------------------
# 8. Sources after a second search
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("second_search_finds", "source", "query"), [
    (["Withdrawal"], "Withdrawal", "second query"),
    ([], "Academic Calendar", "first query"),
    (None, "Academic Calendar", "first query"),
], ids=["second_search_is_used", "it_finds_nothing", "it_fails"])
def test_meta_event_describes_the_search_claude_answers_from(second_search_finds, source, query):
    """Weak first search → second search. Only the search and the API clients are fake."""
    def _found(title: str, distance: float) -> dict:
        return {**_CHUNK, "source_title": title, "source_id": title, "text": f"Text of {title}", "distance": distance}

    searches = [
        {"chunks": [_found("Academic Calendar", 1.3)]},
        EmbeddingError("Embedding API limit reached") if second_search_finds is None
        else {"chunks": [_found(title, 0.6) for title in second_search_finds]},
    ]
    client = MagicMock()
    client.messages.stream.return_value.__enter__.return_value.text_stream = ["Answer."]

    with (
        patch(f"{_MOD}.make_tool_selection_call", return_value=_make_api_response(_make_tool_use_block("first query"))),
        patch(f"{_MOD}.refine", return_value="second query"),
        patch("src.pipeline.retrieve.retrieve_policy_chunks_hybrid", side_effect=searches),
        patch("src.pipeline.generate.get_anthropic_client", return_value=client),
        patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[]),
    ):
        from src.pipeline.answer import answer
        events = list(answer("Can I walk away from a class?"))

    assert [type(e) for e in events] == [MetaEvent, TokenEvent, DoneEvent]
    meta, _, done = events
    assert f"Text of {source}" in str(client.messages.stream.call_args.kwargs["messages"])
    assert [c["source_title"] for c in done.citations] == [source]
    assert meta.citations == done.citations
    assert meta.retrieval_meta["sources_used"] == [source]
    assert meta.retrieval_meta["retrieval_query"] == query
    assert meta.retrieval_explanation["retrieval_query"] == query
    assert [c["source_title"] for c in meta.retrieval_explanation["chunks"]] == [source]
