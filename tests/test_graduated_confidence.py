"""Tests for graduated confidence assignment and partial answer wrapping.

Verifies that PolicyAgent assigns the correct confidence label based on
retrieval metrics, and that LOW confidence triggers the partial answer
preamble/suffix when refinement does not improve results.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.agent import (
    _PARTIAL_ANSWER_PREAMBLE,
    _PARTIAL_ANSWER_SUFFIX,
    _assess_retrieval,
)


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


class TestConfidenceLabels:
    """_assess_retrieval label boundaries."""

    @pytest.mark.parametrize("dist,expected", [
        (0.30, "high"),
        (0.50, "high"),
        (0.84, "high"),   # just under 0.85 boundary
        (0.85, "good"),   # at boundary → good
        (0.90, "good"),
        (1.04, "good"),   # just under 1.05
        (1.05, "low"),    # at boundary → low
        (1.20, "low"),
        (2.00, "low"),
    ])
    def test_boundaries(self, dist, expected):
        chunks = [_chunk(dist)]
        assert _assess_retrieval(chunks, rid="t") == expected


class TestConfidenceInPipelineResult:
    """PolicyAgent.run() includes 'confidence' key in answer results."""

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    @patch("src.agent._generate_answer", return_value="Answer text.")
    @patch("src.agent.generate_follow_up_suggestions", return_value=[])
    def test_high_confidence_in_result(self, _s, _g, _ret, _p, _t, _sc):
        from src.agent import PolicyAgent
        block = _tool_block()
        chunks = [_chunk(0.45), _chunk(0.52, "src_b")]
        _t.return_value = MagicMock()
        _p.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _ret.return_value = (chunks, _meta(chunks), "")

        result = PolicyAgent().run("What is probation?")

        assert result.get("confidence") == "high"

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    @patch("src.agent._generate_answer", return_value="Borderline answer.")
    @patch("src.agent.generate_follow_up_suggestions", return_value=[])
    def test_good_confidence_in_result(self, _s, _g, _ret, _p, _t, _sc):
        from src.agent import PolicyAgent
        block = _tool_block()
        chunks = [_chunk(0.92)]
        _t.return_value = MagicMock()
        _p.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _ret.return_value = (chunks, _meta(chunks), "")

        result = PolicyAgent().run("borderline question")

        assert result.get("confidence") == "good"


class TestPartialAnswerStructure:
    """When confidence stays LOW after refinement, answer has preamble + suffix."""

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    @patch("src.agent.get_anthropic_client")
    @patch("src.agent.retrieve_policy_chunks")
    @patch("src.agent._generate_answer", return_value="Some policy detail found.")
    def test_partial_answer_has_preamble(self, _g, _rp, _cl, _ret, _p, _t, _sc):
        from src.agent import PolicyAgent
        block = _tool_block()
        weak = [_chunk(1.20)]
        still_weak = [_chunk(1.25)]
        for c in still_weak:
            c["source_type"] = "official"
        _t.return_value = MagicMock()
        _p.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _ret.return_value = (weak, _meta(weak), "")

        refine_resp = SimpleNamespace(
            content=[SimpleNamespace(type="text", text="still obscure")],
            usage=SimpleNamespace(input_tokens=30, output_tokens=8),
        )
        mock_client = MagicMock()
        mock_client.messages.create.return_value = refine_resp
        _cl.return_value = mock_client
        _rp.return_value = {"chunks": still_weak}

        result = PolicyAgent().run("very obscure niche question")

        assert result["response_type"] == "answer"
        assert result["confidence"] == "low"
        assert _PARTIAL_ANSWER_PREAMBLE in result["answer"]
        assert "Some policy detail found." in result["answer"]
        assert _PARTIAL_ANSWER_SUFFIX in result["answer"]

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    @patch("src.agent.get_anthropic_client")
    @patch("src.agent.retrieve_policy_chunks")
    @patch("src.agent._generate_answer", return_value="Not Found in official sources.")
    def test_not_found_answer_from_partial_returns_not_found(self, _g, _rp, _cl, _ret, _p, _t, _sc):
        """If the generated partial text is NOT_FOUND, return not_found not partial."""
        from src.agent import PolicyAgent
        block = _tool_block()
        weak = [_chunk(1.20)]
        still_weak = [_chunk(1.25)]
        for c in still_weak:
            c["source_type"] = "official"
        _t.return_value = MagicMock()
        _p.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _ret.return_value = (weak, _meta(weak), "")

        refine_resp = SimpleNamespace(
            content=[SimpleNamespace(type="text", text="still obscure")],
            usage=SimpleNamespace(input_tokens=30, output_tokens=8),
        )
        mock_client = MagicMock()
        mock_client.messages.create.return_value = refine_resp
        _cl.return_value = mock_client
        _rp.return_value = {"chunks": still_weak}

        result = PolicyAgent().run("truly unknown topic")

        assert result["response_type"] == "not_found"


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
                redirect=None, confidence="medium",  # not in Literal
            )
