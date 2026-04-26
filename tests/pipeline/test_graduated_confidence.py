"""Tests for graduated confidence assignment and partial answer wrapping.

Verifies that the canonical answer() pipeline assigns the correct confidence band
based on retrieval metrics, injects HEDGING_ADDENDUM for GOOD confidence, and
wraps LOW-confidence answers with PARTIAL_ANSWER_PREAMBLE / PARTIAL_ANSWER_SUFFIX.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.constants import HEDGING_ADDENDUM, PARTIAL_ANSWER_PREAMBLE, PARTIAL_ANSWER_SUFFIX
from src.pipeline.assess import Confidence, _assess_retrieval


def _chunk(dist: float, source_id: str = "src_a") -> dict:
    return {
        "text": "Policy text.",
        "source_title": f"Policy {source_id}",
        "source_id": source_id,
        "source_type": "official",
        "official_url": "https://provost.charlotte.edu/test",
        "section": "S1",
        "page_or_anchor": "1",
        "distance": dist,
    }


def _tool_block() -> SimpleNamespace:
    return SimpleNamespace(
        type="tool_use", name="retrieve_policy_chunks",
        id="t1", input={"query": "test", "top_k": 4},
    )


def _meta(chunks: list[dict]) -> dict:
    return {
        "retrieval_query": "test", "chunk_count": len(chunks),
        "chunk_distances": [round(c["distance"], 4) for c in chunks],
        "sources_used": list({c["source_id"] for c in chunks}),
        "model": "claude-sonnet-4-20250514", "embedding_model": "text-embedding-3-small",
    }


def _make_retrieve_gen(chunks, meta, tool_call_info):
    from src.context_builder import _build_citations
    from src.pipeline.emit import MetaEvent
    from src.pipeline.retrieve import RetrieveResult

    def _gen(*args, **kwargs):
        if chunks:
            yield MetaEvent(
                citations=_build_citations(chunks),
                retrieval_meta=meta,
                tool_calls=[tool_call_info] if tool_call_info else [],
                response_type="answer",
            )
        return RetrieveResult(
            chunks=chunks, retrieval_meta=meta,
            prompt_addendum="", tool_call_info=tool_call_info or {},
        )
    return _gen


def _make_stream_mock(tokens):
    m = MagicMock()
    m.__enter__ = MagicMock(return_value=m)
    m.__exit__ = MagicMock(return_value=False)
    m.text_stream = iter(tokens)
    return m


# ---------------------------------------------------------------------------
# TestConfidenceLabels — _assess_retrieval boundary values
# ---------------------------------------------------------------------------


class TestConfidenceLabels:
    """_assess_retrieval label boundaries (updated to Confidence enum comparisons)."""

    @pytest.mark.parametrize("dist,expected", [
        (0.30, Confidence.HIGH),
        (0.50, Confidence.HIGH),
        (0.84, Confidence.HIGH),   # just under 0.85 boundary
        (0.85, Confidence.GOOD),   # at boundary → good
        (0.90, Confidence.GOOD),
        (1.04, Confidence.GOOD),   # just under 1.05
        (1.05, Confidence.LOW),    # at boundary → low
        (1.20, Confidence.LOW),
        (2.00, Confidence.LOW),
    ])
    def test_boundaries(self, dist, expected):
        chunks = [_chunk(dist)]
        assert _assess_retrieval(chunks, rid="t") == expected


# ---------------------------------------------------------------------------
# TestConfidenceInPipelineResult — HEDGING_ADDENDUM injection in system prompt
# ---------------------------------------------------------------------------


class TestConfidenceInPipelineResult:
    """Confidence band controls HEDGING_ADDENDUM injection into the generate system prompt."""

    @patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
    @patch("src.pipeline.generate.get_anthropic_client")
    @patch("src.pipeline.answer.retrieve")
    @patch("src.pipeline.answer.parse_tool_response")
    @patch("src.pipeline.answer.make_tool_selection_call")
    @patch("src.pipeline.answer.scope", return_value=None)
    def test_high_confidence_no_hedging(self, _sc, _t, _p, _ret, _cl, _s):
        """HIGH confidence: HEDGING_ADDENDUM absent from system prompt."""
        from src.pipeline import answer
        from src.pipeline.emit import DoneEvent

        chunks = [_chunk(0.45), _chunk(0.52, "src_b")]
        block = _tool_block()
        info = {"name": block.name, "input": block.input, "id": block.id}
        _t.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
        _p.return_value = (block, info)
        _ret.side_effect = _make_retrieve_gen(chunks, _meta(chunks), info)
        mock_client = MagicMock()
        mock_client.messages.stream.return_value = _make_stream_mock(["Answer."])
        _cl.return_value = mock_client

        events = list(answer("What is probation?"))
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
        """GOOD confidence: HEDGING_ADDENDUM injected into system prompt."""
        from src.pipeline import answer
        from src.pipeline.emit import DoneEvent

        chunks = [_chunk(0.92)]
        block = _tool_block()
        info = {"name": block.name, "input": block.input, "id": block.id}
        _t.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
        _p.return_value = (block, info)
        _ret.side_effect = _make_retrieve_gen(chunks, _meta(chunks), info)
        mock_client = MagicMock()
        mock_client.messages.stream.return_value = _make_stream_mock(["Borderline answer."])
        _cl.return_value = mock_client

        events = list(answer("borderline question"))
        done = next((e for e in events if isinstance(e, DoneEvent)), None)
        assert done is not None and done.response_type == "answer"
        assert HEDGING_ADDENDUM in mock_client.messages.stream.call_args.kwargs["system"]


# ---------------------------------------------------------------------------
# TestPartialAnswerStructure — LOW confidence preamble/suffix wrapping
# ---------------------------------------------------------------------------


class TestPartialAnswerStructure:
    """When confidence stays LOW after refinement, DoneEvent.full_answer has preamble + suffix."""

    @patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
    @patch("src.pipeline.generate.get_anthropic_client")
    @patch("src.pipeline.answer.refine", return_value="still obscure query")
    @patch("src.pipeline.answer.retrieve")
    @patch("src.pipeline.answer.parse_tool_response")
    @patch("src.pipeline.answer.make_tool_selection_call")
    @patch("src.pipeline.answer.scope", return_value=None)
    def test_partial_answer_has_preamble(self, _sc, _t, _p, _ret, _refine, _cl, _s):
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
        block = _tool_block()
        info = {"name": block.name, "input": block.input, "id": block.id}
        _t.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
        _p.return_value = (block, info)
        mock_client = MagicMock()
        mock_client.messages.stream.return_value = _make_stream_mock(["Some policy detail found."])
        _cl.return_value = mock_client

        events = list(answer("very obscure niche question"))
        done = next((e for e in events if isinstance(e, DoneEvent)), None)
        assert done is not None and done.response_type == "answer"
        assert PARTIAL_ANSWER_PREAMBLE in done.full_answer
        assert "Some policy detail found." in done.full_answer
        assert PARTIAL_ANSWER_SUFFIX in done.full_answer

    @patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[])
    @patch("src.pipeline.generate.get_anthropic_client")
    @patch("src.pipeline.answer.refine", return_value="still obscure query")
    @patch("src.pipeline.answer.retrieve")
    @patch("src.pipeline.answer.parse_tool_response")
    @patch("src.pipeline.answer.make_tool_selection_call")
    @patch("src.pipeline.answer.scope", return_value=None)
    def test_not_found_from_stream_skips_preamble(self, _sc, _t, _p, _ret, _refine, _cl, _s):
        """If stream returns NOT_FOUND string at LOW confidence, preamble is NOT added."""
        from src.constants import NOT_FOUND_RESPONSE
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
        block = _tool_block()
        info = {"name": block.name, "input": block.input, "id": block.id}
        _t.return_value = SimpleNamespace(content=[block], stop_reason="tool_use")
        _p.return_value = (block, info)
        mock_client = MagicMock()
        mock_client.messages.stream.return_value = _make_stream_mock([NOT_FOUND_RESPONSE])
        _cl.return_value = mock_client

        events = list(answer("truly unknown topic"))
        done = next((e for e in events if isinstance(e, DoneEvent)), None)
        assert done is not None and done.response_type == "not_found"
        assert PARTIAL_ANSWER_PREAMBLE not in done.full_answer


# ---------------------------------------------------------------------------
# TestQueryResponseConfidenceField — Pydantic model (unchanged)
# ---------------------------------------------------------------------------


class TestQueryResponseConfidenceField:
    """FastAPI QueryResponse model accepts and returns the confidence field."""

    def test_confidence_high(self):
        from api.models import QueryResponse
        r = QueryResponse(
            answer="ans", citations=[], response_type="answer",
            redirect=None, confidence="high",
        )
        assert r.confidence == "high"

    def test_confidence_good(self):
        from api.models import QueryResponse
        r = QueryResponse(
            answer="ans", citations=[], response_type="answer",
            redirect=None, confidence="good",
        )
        assert r.confidence == "good"

    def test_confidence_low(self):
        from api.models import QueryResponse
        r = QueryResponse(
            answer="ans", citations=[], response_type="answer",
            redirect=None, confidence="low",
        )
        assert r.confidence == "low"

    def test_confidence_none_default(self):
        from api.models import QueryResponse
        r = QueryResponse(answer="ans", citations=[], response_type="greeting", redirect=None)
        assert r.confidence is None

    def test_invalid_confidence_rejected(self):
        from pydantic import ValidationError

        from api.models import QueryResponse
        with pytest.raises(ValidationError):
            QueryResponse(
                answer="ans", citations=[], response_type="answer",
                redirect=None, confidence="medium",
            )
