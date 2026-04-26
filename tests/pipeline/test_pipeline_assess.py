"""Unit and integration tests for src/pipeline/assess.py and the confidence pipeline path.

Moved from test_agent_decision_loop.py (deleted in M002 S05) and extended with
canonical answer() integration tests.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.pipeline.assess import (
    Confidence,
    _assess_retrieval,
    _best_real_distance,
    _count_unique_sources,
    assess,
)

# ---------------------------------------------------------------------------
# Shared chunk helpers
# ---------------------------------------------------------------------------


def _chunk(distance: float, source_title: str = "Doc", source_id: str = "src_a",
           section: str = "S1") -> dict:
    return {
        "distance": distance,
        "source_title": source_title,
        "source_id": source_id,
        "section": section,
        "text": f"Policy text for {section}.",
        "source_type": "official",
        "official_url": "https://provost.charlotte.edu/test",
        "page_or_anchor": "1",
    }


def _bm25_chunk(source_id: str = "src_b") -> dict:
    return {
        "text": "BM25 result text.",
        "source_title": f"Policy {source_id}",
        "source_id": source_id,
        "source_type": "official",
        "official_url": "",
        "section": "BM25 Section",
        "page_or_anchor": "2",
        "distance": float("inf"),
    }


def _tool_block(query: str = "test") -> SimpleNamespace:
    return SimpleNamespace(
        type="tool_use", name="retrieve_policy_chunks",
        id="t1", input={"query": query, "top_k": 4},
    )


def _meta(chunks: list[dict], query: str = "test") -> dict:
    return {
        "retrieval_query": query,
        "chunk_count": len(chunks),
        "chunk_distances": [round(c["distance"], 4) for c in chunks],
        "sources_used": list({c.get("source_id", "") for c in chunks}),
        "model": "claude-sonnet-4-20250514",
        "embedding_model": "text-embedding-3-small",
    }


def _make_retrieve_gen(chunks: list[dict], meta: dict, tool_call_info: dict | None = None):
    """Return a generator function that yields MetaEvent then returns RetrieveResult."""
    from src.context_builder import _build_citations
    from src.pipeline.emit import MetaEvent
    from src.pipeline.retrieve import RetrieveResult
    tci = tool_call_info or {}

    def _gen(*args, **kwargs):
        if chunks:
            yield MetaEvent(
                citations=_build_citations(chunks),
                retrieval_meta=meta,
                tool_calls=[tci] if tci else [],
                response_type="answer",
            )
        return RetrieveResult(chunks=chunks, retrieval_meta=meta, prompt_addendum="", tool_call_info=tci)
    return _gen


def _make_stream_mock(tokens: list[str]) -> MagicMock:
    m = MagicMock()
    m.__enter__ = MagicMock(return_value=m)
    m.__exit__ = MagicMock(return_value=False)
    m.text_stream = iter(tokens)
    return m


# ---------------------------------------------------------------------------
# Existing unit tests for assess() boundaries
# ---------------------------------------------------------------------------


def test_high_confidence():
    chunks = [_chunk(0.5)]
    assert assess(chunks, "q") is Confidence.HIGH


def test_good_confidence():
    chunks = [_chunk(0.90)]
    assert assess(chunks, "q") is Confidence.GOOD


def test_low_confidence():
    chunks = [_chunk(1.10)]
    assert assess(chunks, "q") is Confidence.LOW


def test_bm25_sentinel_excluded_from_best_distance():
    chunks = [_chunk(999.0, "Sentinel"), _chunk(0.5, "Real")]
    assert assess(chunks, "q") is Confidence.HIGH


def test_only_bm25_sentinels_returns_low():
    chunks = [_chunk(999.0)]
    assert assess(chunks, "q") is Confidence.LOW


def test_empty_chunks_returns_low():
    assert assess([], "q") is Confidence.LOW


def test_multiple_source_titles_deduped():
    chunks = [_chunk(0.4, "A"), _chunk(0.4, "A"), _chunk(0.4, "B")]
    assert assess(chunks, "q") is Confidence.HIGH


def test_high_requires_at_least_one_source_title():
    chunks = [{"distance": 0.4}]
    assert assess(chunks, "q") is Confidence.GOOD


def test_boundary_high_threshold_is_exclusive():
    chunks = [_chunk(0.85)]
    assert assess(chunks, "q") is Confidence.GOOD


def test_boundary_good_threshold_is_exclusive():
    chunks = [_chunk(1.05)]
    assert assess(chunks, "q") is Confidence.LOW


def test_query_argument_is_unused():
    chunks = [_chunk(0.5)]
    assert assess(chunks, "anything") is assess(chunks, "something else")


# ---------------------------------------------------------------------------
# _assess_retrieval alias
# ---------------------------------------------------------------------------


class TestAssessRetrieval:
    def test_high_confidence(self):
        chunks = [_chunk(0.42), _chunk(0.55)]
        assert _assess_retrieval(chunks, rid="test") == Confidence.HIGH

    def test_high_confidence_at_boundary(self):
        chunks = [_chunk(0.84)]
        assert _assess_retrieval(chunks, rid="test") == Confidence.HIGH

    def test_good_confidence(self):
        chunks = [_chunk(0.90)]
        assert _assess_retrieval(chunks, rid="test") == Confidence.GOOD

    def test_good_confidence_at_boundary(self):
        chunks = [_chunk(1.04)]
        assert _assess_retrieval(chunks, rid="test") == Confidence.GOOD

    def test_low_confidence(self):
        chunks = [_chunk(1.10)]
        assert _assess_retrieval(chunks, rid="test") == Confidence.LOW

    def test_bm25_sentinels_ignored(self):
        chunks = [_chunk(0.50), _bm25_chunk()]
        assert _assess_retrieval(chunks, rid="test") == Confidence.HIGH

    def test_all_bm25_is_low(self):
        chunks = [_bm25_chunk(), _bm25_chunk()]
        assert _assess_retrieval(chunks, rid="test") == Confidence.LOW


# ---------------------------------------------------------------------------
# _best_real_distance unit tests
# ---------------------------------------------------------------------------


class TestBestRealDistance:
    def test_excludes_sentinels(self):
        chunks = [_chunk(0.5), _bm25_chunk()]
        assert _best_real_distance(chunks) == 0.5

    def test_all_sentinels_returns_inf(self):
        chunks = [_bm25_chunk(), _bm25_chunk()]
        assert _best_real_distance(chunks) == float("inf")

    def test_empty_returns_inf(self):
        assert _best_real_distance([]) == float("inf")

    def test_picks_minimum(self):
        chunks = [_chunk(0.9), _chunk(0.4), _chunk(0.7)]
        assert _best_real_distance(chunks) == pytest.approx(0.4)


# ---------------------------------------------------------------------------
# _count_unique_sources unit tests
# ---------------------------------------------------------------------------


class TestCountUniqueSources:
    def test_two_sources(self):
        chunks = [_chunk(0.5, source_id="src_a"), _chunk(0.6, source_id="src_b")]
        assert _count_unique_sources(chunks) == 2

    def test_same_source(self):
        chunks = [_chunk(0.5, source_id="src_a"), _chunk(0.6, source_id="src_a")]
        assert _count_unique_sources(chunks) == 1

    def test_empty(self):
        assert _count_unique_sources([]) == 0


# ---------------------------------------------------------------------------
# _build_refinement_prompt unit tests
# ---------------------------------------------------------------------------


class TestBuildContextAwareRefinementPrompt:
    def test_includes_original_query(self):
        from src.pipeline_helpers import _build_refinement_prompt
        chunks = [_chunk(1.2, section="Academic Probation")]
        prompt = _build_refinement_prompt("probation rules", chunks, 1.2)
        assert "probation rules" in prompt

    def test_includes_section_name(self):
        from src.pipeline_helpers import _build_refinement_prompt
        chunks = [_chunk(1.15, section="Dean's List Requirements")]
        prompt = _build_refinement_prompt("honors list", chunks, 1.15)
        assert "Dean's List Requirements" in prompt

    def test_includes_distance(self):
        from src.pipeline_helpers import _build_refinement_prompt
        chunks = [_chunk(1.18)]
        prompt = _build_refinement_prompt("test", chunks, 1.18)
        assert "1.1" in prompt

    def test_picks_best_chunk_by_distance(self):
        from src.pipeline_helpers import _build_refinement_prompt
        chunks = [_chunk(1.3, section="Far Section"), _chunk(1.1, section="Near Section")]
        prompt = _build_refinement_prompt("query", chunks, 1.1)
        assert "Near Section" in prompt

    def test_includes_terminology_instruction(self):
        from src.pipeline_helpers import _build_refinement_prompt
        chunks = [_chunk(1.2)]
        prompt = _build_refinement_prompt("q", chunks, 1.2)
        assert "terminology" in prompt.lower() or "UNC Charlotte" in prompt


# ---------------------------------------------------------------------------
# Integration: canonical pipeline confidence paths via answer()
# ---------------------------------------------------------------------------


class TestPipelineConfidenceIntegration:
    """Verify confidence-dependent behaviour through the canonical answer() generator."""

    @patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
    @patch("src.pipeline.generate.get_anthropic_client")
    @patch("src.pipeline.answer.retrieve")
    @patch("src.pipeline.answer.parse_tool_response")
    @patch("src.pipeline.answer.make_tool_selection_call")
    @patch("src.pipeline.answer.scope", return_value=None)
    def test_high_confidence_no_hedging(self, _sc, _t, _p, _ret, _cl, _s):
        """HIGH confidence: HEDGING_ADDENDUM absent from system prompt."""
        from src.constants import HEDGING_ADDENDUM
        from src.pipeline import answer
        from src.pipeline.emit import DoneEvent

        chunks = [_chunk(0.45, source_id="src_a"), _chunk(0.55, source_id="src_b")]
        block = _tool_block()
        info = {"name": block.name, "input": block.input, "id": block.id}
        _t.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
        _p.return_value = (block, info)
        _ret.side_effect = _make_retrieve_gen(chunks, _meta(chunks), info)
        mock_client = MagicMock()
        mock_client.messages.stream.return_value = _make_stream_mock(["High-conf answer."])
        _cl.return_value = mock_client

        events = list(answer("What is academic probation?"))
        done = next((e for e in events if isinstance(e, DoneEvent)), None)
        assert done is not None and done.response_type == "answer"
        assert HEDGING_ADDENDUM not in mock_client.messages.stream.call_args.kwargs["system"]

    @patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
    @patch("src.pipeline.generate.get_anthropic_client")
    @patch("src.pipeline.answer.retrieve")
    @patch("src.pipeline.answer.parse_tool_response")
    @patch("src.pipeline.answer.make_tool_selection_call")
    @patch("src.pipeline.answer.scope", return_value=None)
    def test_good_confidence_adds_hedging(self, _sc, _t, _p, _ret, _cl, _s):
        """GOOD confidence (0.85≤dist<1.05): HEDGING_ADDENDUM injected into system prompt."""
        from src.constants import HEDGING_ADDENDUM
        from src.pipeline import answer
        from src.pipeline.emit import DoneEvent

        chunks = [_chunk(0.92)]  # GOOD confidence band
        block = _tool_block()
        info = {"name": block.name, "input": block.input, "id": block.id}
        _t.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
        _p.return_value = (block, info)
        _ret.side_effect = _make_retrieve_gen(chunks, _meta(chunks), info)
        mock_client = MagicMock()
        mock_client.messages.stream.return_value = _make_stream_mock(["Good-conf answer."])
        _cl.return_value = mock_client

        events = list(answer("What is good academic standing?"))
        done = next((e for e in events if isinstance(e, DoneEvent)), None)
        assert done is not None and done.response_type == "answer"
        assert HEDGING_ADDENDUM in mock_client.messages.stream.call_args.kwargs["system"]

    @patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
    @patch("src.pipeline.generate.get_anthropic_client")
    @patch("src.pipeline.answer.refine", return_value="improved query")
    @patch("src.pipeline.answer.retrieve")
    @patch("src.pipeline.answer.parse_tool_response")
    @patch("src.pipeline.answer.make_tool_selection_call")
    @patch("src.pipeline.answer.scope", return_value=None)
    def test_low_confidence_refines_and_improves(self, _sc, _t, _p, _ret, _refine, _cl, _s):
        """LOW initial then HIGH after refinement: no partial-answer preamble."""
        from src.constants import PARTIAL_ANSWER_PREAMBLE
        from src.pipeline import answer
        from src.pipeline.emit import DoneEvent

        weak = [_chunk(1.15)]
        good = [_chunk(0.60)]
        call_count = [0]

        def _side(*args, **kwargs):
            call_count[0] += 1
            chunks = weak if call_count[0] == 1 else good
            return _make_retrieve_gen(chunks, _meta(chunks), {})(*args, **kwargs)

        _ret.side_effect = _side
        block = _tool_block("low quality query")
        info = {"name": block.name, "input": block.input, "id": block.id}
        _t.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
        _p.return_value = (block, info)
        mock_client = MagicMock()
        mock_client.messages.stream.return_value = _make_stream_mock(["Improved answer."])
        _cl.return_value = mock_client

        events = list(answer("vague question"))
        done = next((e for e in events if isinstance(e, DoneEvent)), None)
        assert done is not None and done.response_type == "answer"
        assert PARTIAL_ANSWER_PREAMBLE not in done.full_answer

    @patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
    @patch("src.pipeline.generate.get_anthropic_client")
    @patch("src.pipeline.answer.refine", return_value="still obscure query")
    @patch("src.pipeline.answer.retrieve")
    @patch("src.pipeline.answer.parse_tool_response")
    @patch("src.pipeline.answer.make_tool_selection_call")
    @patch("src.pipeline.answer.scope", return_value=None)
    def test_low_no_improvement_partial_answer(self, _sc, _t, _p, _ret, _refine, _cl, _s):
        """LOW stays LOW after refinement: DoneEvent.full_answer has preamble+suffix."""
        from src.constants import PARTIAL_ANSWER_PREAMBLE, PARTIAL_ANSWER_SUFFIX
        from src.pipeline import answer
        from src.pipeline.emit import DoneEvent

        weak = [_chunk(1.20)]
        still_weak = [_chunk(1.25)]
        call_count = [0]

        def _side(*args, **kwargs):
            call_count[0] += 1
            chunks = weak if call_count[0] == 1 else still_weak
            return _make_retrieve_gen(chunks, _meta(chunks), {})(*args, **kwargs)

        _ret.side_effect = _side
        block = _tool_block("obscure query")
        info = {"name": block.name, "input": block.input, "id": block.id}
        _t.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
        _p.return_value = (block, info)
        mock_client = MagicMock()
        mock_client.messages.stream.return_value = _make_stream_mock(["Partial content found."])
        _cl.return_value = mock_client

        events = list(answer("obscure niche question"))
        done = next((e for e in events if isinstance(e, DoneEvent)), None)
        assert done is not None and done.response_type == "answer"
        assert PARTIAL_ANSWER_PREAMBLE in done.full_answer
        assert "Partial content found." in done.full_answer
        assert PARTIAL_ANSWER_SUFFIX in done.full_answer

    def test_scope_gate_greeting_short_circuits(self):
        """Greeting yields single CompleteEvent — no retrieval."""
        from src.pipeline import answer
        from src.pipeline.emit import CompleteEvent

        events = list(answer("Hello!"))
        assert len(events) == 1
        assert isinstance(events[0], CompleteEvent)
        assert events[0].response_type == "greeting"
        assert events[0].citations == []

    def test_scope_gate_refusal_short_circuits(self):
        """Financial aid refusal yields single CompleteEvent — no retrieval."""
        from src.pipeline import answer
        from src.pipeline.emit import CompleteEvent

        events = list(answer("How do I apply for financial aid?"))
        assert len(events) == 1
        assert isinstance(events[0], CompleteEvent)
        assert events[0].response_type == "refusal"
        assert events[0].redirect is not None
