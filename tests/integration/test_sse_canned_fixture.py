"""Byte-identity diff harness for SSE canned fixtures.

CI regression gate for M002: any change to SSE event shape produces a
specific fixture diff pointing to the exact field that changed.

Patches canonical src.pipeline.* modules and drains answer() — the single
execution path for all routes as of M002 S05.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.exceptions import EmbeddingError

# ---------------------------------------------------------------------------
# Fixture loader
# ---------------------------------------------------------------------------

def load_canned_fixture(name: str) -> dict:
    path = (
        Path(__file__).parent.parent.parent
        / "eval"
        / "fixtures"
        / "sse_baseline"
        / "canned"
        / f"{name}.json"
    )
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------


def _make_block(query: str, top_k: int, tool_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        type="tool_use",
        name="retrieve_policy_chunks",
        id=tool_id,
        input={"query": query, "top_k": top_k},
    )


def _make_info(block: SimpleNamespace) -> dict:
    return {"name": block.name, "input": block.input, "id": block.id}


def _make_stream_mock(tokens: list[str]) -> MagicMock:
    mock_stream = MagicMock()
    mock_stream.__enter__ = MagicMock(return_value=mock_stream)
    mock_stream.__exit__ = MagicMock(return_value=False)
    mock_stream.text_stream = iter(tokens)
    return mock_stream


def _chunks_from_fixture_citations(
    citations: list[dict], distances: list[float]
) -> list[dict]:
    """Build chunk dicts that _build_citations() will transform into the fixture citations."""
    return [
        {
            "source_id": c["source_id"],
            "source_title": c["source_title"],
            "official_url": c["official_url"],
            "section": c["section"],
            "page_or_anchor": c["page_or_anchor"],
            "policy_type": c["policy_type"],
            "text": c["source_text"],
            "source_type": "official",
            "distance": distances[i],
        }
        for i, c in enumerate(citations)
    ]


def _drain_answer(query: str) -> list[dict]:
    """Drain the canonical answer() generator into a list of wire dicts."""
    from src.pipeline import answer
    return [event.to_dict() for event in answer(query)]


# ---------------------------------------------------------------------------
# canned_01: greeting
# ---------------------------------------------------------------------------


@patch("src.pipeline.answer.scope")
def test_canned_01_greeting(mock_scope):
    """Single complete event with response_type=greeting matches fixture byte-identically."""
    from src.pipeline.scope import ScopeResult

    fixture = load_canned_fixture("canned_01_greeting")
    expected_events = fixture["events"]

    ev = expected_events[0]
    mock_scope.return_value = ScopeResult(
        label="greeting",
        response=ev["answer"],
        redirect=ev["redirect"],
    )

    actual = _drain_answer(fixture["query"])

    assert len(actual) == len(expected_events)
    assert json.dumps(actual[0]) == json.dumps(expected_events[0])


# ---------------------------------------------------------------------------
# canned_02: refusal
# ---------------------------------------------------------------------------


@patch("src.pipeline.answer.scope")
def test_canned_02_refusal(mock_scope):
    """Single complete event with response_type=refusal matches fixture byte-identically."""
    from src.pipeline.scope import ScopeResult

    fixture = load_canned_fixture("canned_02_refusal")
    expected_events = fixture["events"]

    ev = expected_events[0]
    mock_scope.return_value = ScopeResult(
        label="out_of_scope_refusal",
        response=ev["answer"],
        redirect=ev["redirect"],
    )

    actual = _drain_answer(fixture["query"])

    assert len(actual) == len(expected_events)
    assert json.dumps(actual[0]) == json.dumps(expected_events[0])


# ---------------------------------------------------------------------------
# canned_03: happy path (meta → tokens → done)
# ---------------------------------------------------------------------------


@patch("src.pipeline.generate.generate_follow_up_suggestions")
@patch("src.pipeline.generate.get_anthropic_client")
@patch("src.pipeline.answer.retrieve")
@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_canned_03_happy_path(
    _scope, _tool_sel, _parse, _retrieve, _get_client, _suggestions
):
    """Full streaming path — meta, tokens, done — matches fixture byte-identically."""
    from src.pipeline.emit import MetaEvent
    from src.pipeline.retrieve import RetrieveResult

    fixture = load_canned_fixture("canned_03_happy_path")
    expected_events = fixture["events"]

    meta_ev = expected_events[0]
    token_evs = [e for e in expected_events if e["type"] == "token"]
    done_ev = expected_events[-1]

    block = _make_block(
        query=meta_ev["tool_calls"][0]["input"]["query"],
        top_k=meta_ev["tool_calls"][0]["input"]["top_k"],
        tool_id=meta_ev["tool_calls"][0]["id"],
    )
    info = _make_info(block)
    chunks = _chunks_from_fixture_citations(
        meta_ev["citations"], meta_ev["retrieval_meta"]["chunk_distances"]
    )
    tokens = [e["text"] for e in token_evs]

    retrieve_meta_event = MetaEvent(
        citations=meta_ev["citations"],
        retrieval_meta=meta_ev["retrieval_meta"],
        tool_calls=[info],
        response_type=meta_ev["response_type"],
        redirect=meta_ev["redirect"],
    )
    retrieve_result = RetrieveResult(
        chunks=chunks,
        retrieval_meta=meta_ev["retrieval_meta"],
        prompt_addendum="",
        tool_call_info=info,
    )

    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, info)

    def _retrieve_gen():
        yield retrieve_meta_event
        return retrieve_result

    _retrieve.side_effect = lambda *a, **kw: _retrieve_gen()
    _suggestions.return_value = done_ev["suggestions"]

    client = MagicMock()
    client.messages.stream.return_value = _make_stream_mock(tokens)
    _get_client.return_value = client

    actual = _drain_answer(fixture["query"])

    assert len(actual) == len(expected_events), (
        f"Event count mismatch: got {len(actual)}, want {len(expected_events)}"
    )
    for i, (got, want) in enumerate(zip(actual, expected_events, strict=True)):
        assert json.dumps(got) == json.dumps(want), (
            f"Event {i} ({got.get('type')}) mismatch:\n"
            f"  got:  {json.dumps(got)}\n"
            f"  want: {json.dumps(want)}"
        )


# ---------------------------------------------------------------------------
# canned_04: not_found done (meta → done, no tokens, no suggestions)
# ---------------------------------------------------------------------------


@patch("src.pipeline.generate.get_anthropic_client")
@patch("src.pipeline.answer.retrieve")
@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_canned_04_not_found_done(_scope, _tool_sel, _parse, _retrieve, _get_client):
    """Empty token stream yields not_found done with no suggestions key."""
    from src.pipeline.emit import MetaEvent
    from src.pipeline.retrieve import RetrieveResult

    fixture = load_canned_fixture("canned_04_not_found_done")
    expected_events = fixture["events"]

    meta_ev = expected_events[0]

    block = _make_block(
        query=meta_ev["tool_calls"][0]["input"]["query"],
        top_k=meta_ev["tool_calls"][0]["input"]["top_k"],
        tool_id=meta_ev["tool_calls"][0]["id"],
    )
    info = _make_info(block)
    chunks = _chunks_from_fixture_citations(
        meta_ev["citations"], meta_ev["retrieval_meta"]["chunk_distances"]
    )

    retrieve_meta_event = MetaEvent(
        citations=meta_ev["citations"],
        retrieval_meta=meta_ev["retrieval_meta"],
        tool_calls=[info],
        response_type=meta_ev["response_type"],
        redirect=meta_ev["redirect"],
    )
    retrieve_result = RetrieveResult(
        chunks=chunks,
        retrieval_meta=meta_ev["retrieval_meta"],
        prompt_addendum="",
        tool_call_info=info,
    )

    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, info)

    def _retrieve_gen():
        yield retrieve_meta_event
        return retrieve_result

    _retrieve.side_effect = lambda *a, **kw: _retrieve_gen()

    # Empty token stream → _full_answer="" → not_stripped → not_found done path
    client = MagicMock()
    client.messages.stream.return_value = _make_stream_mock([])
    _get_client.return_value = client

    actual = _drain_answer(fixture["query"])

    assert len(actual) == len(expected_events), (
        f"Event count: got {len(actual)}, want {len(expected_events)}"
    )
    for i, (got, want) in enumerate(zip(actual, expected_events, strict=True)):
        assert json.dumps(got) == json.dumps(want), (
            f"Event {i} ({got.get('type')}) mismatch:\n"
            f"  got:  {json.dumps(got)}\n"
            f"  want: {json.dumps(want)}"
        )
    assert "suggestions" not in actual[-1], "not_found done must not carry suggestions"


# ---------------------------------------------------------------------------
# canned_05: pre_meta_fallback — real generator test against generate()
# ---------------------------------------------------------------------------


def test_canned_05_pre_meta_fallback():
    """Pre-meta stream failure yields exactly ONE CompleteEvent with retrieval_meta + suggestions."""
    from types import SimpleNamespace
    from unittest.mock import patch

    from src.pipeline.assess import Confidence
    from src.pipeline.generate import generate

    # Minimal synthetic inputs
    tool_use_block = SimpleNamespace(
        type="tool_use",
        name="retrieve_policy_chunks",
        id="toolu_05GHI789fixture",
        input={"query": "graduation requirements undergraduate", "top_k": 6},
    )
    tool_response = SimpleNamespace(content=[tool_use_block])
    tool_call_info = {
        "name": tool_use_block.name,
        "input": tool_use_block.input,
        "id": tool_use_block.id,
    }
    chunk = {
        "distance": 0.5,
        "source_title": "Undergraduate Academic Catalog",
        "source_id": "ugac",
        "section": "Graduation Requirements",
        "page_or_anchor": "#graduation-requirements",
        "text": "A minimum of 120 credit hours is required.",
        "source_type": "official",
        "official_url": "https://catalog.uncc.edu",
        "policy_type": "undergraduate",
    }
    retrieval_meta = {
        "retrieval_query": "graduation requirements undergraduate",
        "chunk_count": 1,
        "chunk_distances": [0.5],
        "sources_used": ["Undergraduate Academic Catalog"],
        "model": "claude-sonnet-4-20250514",
        "embedding_model": "text-embedding-3-small",
    }

    fallback_answer = (
        "Undergraduate students must complete a minimum of 120 credit hours to graduate."
    )
    content_block = SimpleNamespace(type="text", text=fallback_answer)
    sync_response = SimpleNamespace(content=[content_block])

    mock_client = MagicMock()
    mock_client.messages.stream.side_effect = RuntimeError("simulated stream failure")
    mock_client.messages.create.return_value = sync_response

    with (
        patch("src.pipeline.generate.get_anthropic_client", return_value=mock_client),
        patch(
            "src.pipeline.generate.generate_follow_up_suggestions",
            return_value=["Tell me more", "What about X"],
        ),
        patch("src.pipeline.generate._load_system_prompt", return_value="system"),
    ):
        events = list(
            generate(
                "What are the graduation requirements for undergraduate students?",
                [chunk],
                Confidence.HIGH,
                None,
                retrieval_meta=retrieval_meta,
                tool_response=tool_response,
                tool_use_block=tool_use_block,
                tool_call_info=tool_call_info,
                mode="official",
                prompt_addendum="",
            )
        )

    assert len(events) == 1, f"Expected 1 event, got {len(events)}"
    assert events[0].type == "complete"
    event_dict = events[0].to_dict()
    assert "retrieval_meta" in event_dict, "CompleteEvent must carry retrieval_meta"
    assert "suggestions" in event_dict, "CompleteEvent must carry suggestions for answer response_type"


# ---------------------------------------------------------------------------
# canned_06: heartbeat (structural shape check — bridge-level, not generator output)
# ---------------------------------------------------------------------------


def test_canned_06_heartbeat():
    """Heartbeat fixture documents bridge keepalive shape: {type: heartbeat}."""
    fixture = load_canned_fixture("canned_06_heartbeat")
    assert fixture["events"][0] == {"type": "heartbeat"}


# ---------------------------------------------------------------------------
# canned_07: embedding error
# ---------------------------------------------------------------------------


@patch("src.pipeline.answer.retrieve")
@patch("src.pipeline.answer.parse_tool_response")
@patch("src.pipeline.answer.make_tool_selection_call")
@patch("src.pipeline.answer.scope", return_value=None)
def test_canned_07_embedding_error(_scope, _tool_sel, _parse, _retrieve):
    """EmbeddingError during retrieval yields an error event byte-identically."""
    fixture = load_canned_fixture("canned_07_embedding_error")
    expected_events = fixture["events"]

    block = _make_block(
        query="add drop deadlines academic calendar",
        top_k=6,
        tool_id="toolu_07JKL012fixture",
    )
    info = _make_info(block)

    _tool_sel.return_value = MagicMock()
    _parse.return_value = (block, info)

    def _raising_gen():
        raise EmbeddingError("mock embedding service failure")
        yield  # pragma: no cover

    _retrieve.side_effect = lambda *a, **kw: _raising_gen()

    actual = _drain_answer(fixture["query"])

    assert len(actual) == len(expected_events)
    assert json.dumps(actual[0]) == json.dumps(expected_events[0])
