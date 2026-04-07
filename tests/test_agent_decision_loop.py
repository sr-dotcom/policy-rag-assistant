"""Tests for the PolicyAgent Assess-Decide-Act loop.

Covers confidence assessment, refinement branching, and graduated partial
answers. All API calls are mocked — no live network traffic.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.agent import (
    _assess_retrieval,
    _best_real_distance,
    _count_unique_sources,
)

# _build_refinement_prompt lives in pipeline_helpers (consolidated); see
# test_context_aware_refinement.py for its full test suite.
from src.pipeline_helpers import _build_refinement_prompt as _build_context_aware_refinement_prompt

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _chunk(dist: float, source_id: str = "src_a", section: str = "S1") -> dict:
    return {
        "text": f"Policy text for {section}.",
        "source_title": f"Policy {source_id}",
        "source_id": source_id,
        "source_type": "official",
        "official_url": "https://provost.charlotte.edu/test",
        "section": section,
        "page_or_anchor": "1",
        "distance": dist,
    }


def _bm25_chunk(source_id: str = "src_b") -> dict:
    """BM25-only chunk — no real L2 distance (gets DISTANCE_SENTINEL = inf)."""
    return {
        "text": "BM25 result text.",
        "source_title": f"Policy {source_id}",
        "source_id": source_id,
        "source_type": "official",
        "official_url": "",
        "section": "BM25 Section",
        "page_or_anchor": "2",
        "distance": float("inf"),  # sentinel
    }


def _tool_block(query: str = "test") -> SimpleNamespace:
    return SimpleNamespace(
        type="tool_use",
        name="retrieve_policy_chunks",
        id="t1",
        input={"query": query, "top_k": 4},
    )


def _meta(chunks: list[dict], query: str = "test") -> dict:
    return {
        "retrieval_query": query,
        "chunk_count": len(chunks),
        "chunk_distances": [round(c["distance"], 4) for c in chunks],
        "sources_used": list({c["source_id"] for c in chunks}),
        "model": "claude-sonnet-4-20250514",
        "embedding_model": "text-embedding-3-small",
    }


# ---------------------------------------------------------------------------
# Unit: _best_real_distance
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
# Unit: _count_unique_sources
# ---------------------------------------------------------------------------

class TestCountUniqueSources:
    def test_two_sources(self):
        chunks = [_chunk(0.5, "src_a"), _chunk(0.6, "src_b")]
        assert _count_unique_sources(chunks) == 2

    def test_same_source(self):
        chunks = [_chunk(0.5, "src_a"), _chunk(0.6, "src_a")]
        assert _count_unique_sources(chunks) == 1

    def test_empty(self):
        assert _count_unique_sources([]) == 0


# ---------------------------------------------------------------------------
# Unit: _assess_retrieval
# ---------------------------------------------------------------------------

class TestAssessRetrieval:
    def test_high_confidence(self):
        chunks = [_chunk(0.42), _chunk(0.55)]
        assert _assess_retrieval(chunks, rid="test") == "high"

    def test_high_confidence_at_boundary(self):
        # Exactly 0.84 → high (< 0.85)
        chunks = [_chunk(0.84)]
        assert _assess_retrieval(chunks, rid="test") == "high"

    def test_good_confidence(self):
        # 0.85 ≤ dist < 1.05
        chunks = [_chunk(0.90)]
        assert _assess_retrieval(chunks, rid="test") == "good"

    def test_good_confidence_at_boundary(self):
        # Exactly 1.04 → good (< 1.05)
        chunks = [_chunk(1.04)]
        assert _assess_retrieval(chunks, rid="test") == "good"

    def test_low_confidence(self):
        # ≥ 1.05
        chunks = [_chunk(1.10)]
        assert _assess_retrieval(chunks, rid="test") == "low"

    def test_bm25_sentinels_ignored(self):
        # BM25 sentinel at inf; only real chunk at 0.50 → high
        chunks = [_chunk(0.50), _bm25_chunk()]
        assert _assess_retrieval(chunks, rid="test") == "high"

    def test_all_bm25_is_low(self):
        # All sentinels → best_real = inf → low
        chunks = [_bm25_chunk(), _bm25_chunk()]
        assert _assess_retrieval(chunks, rid="test") == "low"


# ---------------------------------------------------------------------------
# Unit: _build_context_aware_refinement_prompt
# ---------------------------------------------------------------------------

class TestBuildContextAwareRefinementPrompt:
    def test_includes_original_query(self):
        chunks = [_chunk(1.2, section="Academic Probation")]
        prompt = _build_context_aware_refinement_prompt("probation rules", chunks, 1.2)
        assert "probation rules" in prompt

    def test_includes_section_name(self):
        chunks = [_chunk(1.15, section="Dean's List Requirements")]
        prompt = _build_context_aware_refinement_prompt("honors list", chunks, 1.15)
        assert "Dean's List Requirements" in prompt

    def test_includes_distance(self):
        chunks = [_chunk(1.18)]
        prompt = _build_context_aware_refinement_prompt("test", chunks, 1.18)
        assert "1.1" in prompt  # distance rounded to 3 decimal places

    def test_picks_best_chunk_by_distance(self):
        chunks = [_chunk(1.3, section="Far Section"), _chunk(1.1, section="Near Section")]
        prompt = _build_context_aware_refinement_prompt("query", chunks, 1.1)
        assert "Near Section" in prompt

    def test_includes_terminology_instruction(self):
        chunks = [_chunk(1.2)]
        prompt = _build_context_aware_refinement_prompt("q", chunks, 1.2)
        assert "terminology" in prompt.lower() or "UNC Charlotte" in prompt


# ---------------------------------------------------------------------------
# Integration: PolicyAgent decision loop paths
# ---------------------------------------------------------------------------

class TestPolicyAgentDecisionLoop:
    """Test the full Assess-Decide-Act loop through PolicyAgent.run()."""

    def _make_agent_with_mocks(
        self,
        chunks: list[dict],
        answer_text: str = "Policy answer.",
        scope_result=None,
    ):
        """Return (agent, patches_ctx) — patches must be entered as context manager."""
        from src.agent import PolicyAgent
        return PolicyAgent()

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    @patch("src.agent._generate_answer", return_value="High confidence answer.")
    @patch("src.agent.generate_follow_up_suggestions", return_value=["Q?"])
    def test_high_confidence_path(self, _sugg, _gen, _retrieve, _parse, _tool, _scope):
        """Best distance < 0.85 → confidence=high, no hedging, answer returned."""
        from src.agent import PolicyAgent
        chunks = [_chunk(0.45), _chunk(0.55, "src_b")]
        block = _tool_block()
        _tool.return_value = MagicMock()
        _parse.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _retrieve.return_value = (chunks, _meta(chunks), "")

        result = PolicyAgent().run("What is academic probation?")

        assert result["response_type"] == "answer"
        assert result["confidence"] == "high"
        assert result["answer"] == "High confidence answer."
        # _generate_answer must NOT have received hedging addendum
        call_kwargs = _gen.call_args
        system_prompt_used = call_kwargs[0][2]  # positional arg index 2 = system_prompt
        assert "hedging" not in system_prompt_used.lower() or "NOTE" not in system_prompt_used

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    @patch("src.agent._generate_answer", return_value="Good confidence answer.")
    @patch("src.agent.generate_follow_up_suggestions", return_value=[])
    def test_good_confidence_path(self, _sugg, _gen, _retrieve, _parse, _tool, _scope):
        """Best distance 0.85–1.05 → confidence=good, hedging addendum added."""
        from src.agent import PolicyAgent
        chunks = [_chunk(0.92)]
        block = _tool_block()
        _tool.return_value = MagicMock()
        _parse.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _retrieve.return_value = (chunks, _meta(chunks), "")

        result = PolicyAgent().run("What is good academic standing?")

        assert result["response_type"] == "answer"
        assert result["confidence"] == "good"
        # Hedging addendum injected into system_prompt passed to _generate_answer
        call_args = _gen.call_args[0]  # positional args
        system_prompt_used = call_args[2]
        assert "NOTE" in system_prompt_used  # _HEDGING_ADDENDUM starts with "\n\nNOTE:"

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    @patch("src.agent.get_anthropic_client")
    @patch("src.agent.retrieve_policy_chunks")
    @patch("src.agent._generate_answer", return_value="Improved answer.")
    @patch("src.agent.generate_follow_up_suggestions", return_value=[])
    def test_low_confidence_refines_and_improves(
        self, _sugg, _gen, _refined_ret, _get_client, _retrieve, _parse, _tool, _scope
    ):
        """Distance >= 1.05 → triggers refinement; improved chunks → answer."""
        from src.agent import PolicyAgent
        # Initial retrieval is weak
        weak_chunks = [_chunk(1.15)]
        # Refined retrieval is better
        good_chunks = [_chunk(0.60)]
        for c in good_chunks:
            c["source_type"] = "official"

        block = _tool_block("low quality query")
        _tool.return_value = MagicMock()
        _parse.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _retrieve.return_value = (weak_chunks, _meta(weak_chunks), "")

        # Mock refinement API call
        refine_resp = SimpleNamespace(
            content=[SimpleNamespace(type="text", text="improved policy query")],
            usage=SimpleNamespace(input_tokens=50, output_tokens=10),
        )
        mock_client = MagicMock()
        mock_client.messages.create.return_value = refine_resp
        _get_client.return_value = mock_client

        # Refined retrieval returns better chunks
        _refined_ret.return_value = {"chunks": good_chunks}

        result = PolicyAgent().run("vague question")

        assert result["response_type"] == "answer"
        assert result["answer"] == "Improved answer."

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    @patch("src.agent.get_anthropic_client")
    @patch("src.agent.retrieve_policy_chunks")
    @patch("src.agent._generate_answer", return_value="Partial content found.")
    def test_low_confidence_no_improvement_returns_partial(
        self, _gen, _refined_ret, _get_client, _retrieve, _parse, _tool, _scope
    ):
        """Refinement does not improve → graduated partial answer returned."""
        from src.agent import _PARTIAL_ANSWER_PREAMBLE, PolicyAgent
        # Both initial and refined retrieval are weak
        weak_chunks = [_chunk(1.20)]

        block = _tool_block("obscure query")
        _tool.return_value = MagicMock()
        _parse.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _retrieve.return_value = (weak_chunks, _meta(weak_chunks), "")

        refine_resp = SimpleNamespace(
            content=[SimpleNamespace(type="text", text="still obscure query")],
            usage=SimpleNamespace(input_tokens=50, output_tokens=10),
        )
        mock_client = MagicMock()
        mock_client.messages.create.return_value = refine_resp
        _get_client.return_value = mock_client

        # Refined retrieval is equally weak (dist still > 1.05)
        equally_weak = [_chunk(1.25)]
        for c in equally_weak:
            c["source_type"] = "official"
        _refined_ret.return_value = {"chunks": equally_weak}

        result = PolicyAgent().run("obscure niche question")

        assert result["response_type"] == "answer"
        assert result["confidence"] == "low"
        assert _PARTIAL_ANSWER_PREAMBLE in result["answer"]
        assert "Partial content found." in result["answer"]

    @patch("src.agent.check_scope_gate", return_value=None)
    @patch("src.agent.make_tool_selection_call")
    @patch("src.agent.parse_tool_response")
    @patch("src.agent.retrieve_chunks_for_query")
    def test_empty_retrieval_returns_not_found(self, _retrieve, _parse, _tool, _scope):
        """Empty chunk list → not_found, no generation call."""
        from src.agent import PolicyAgent
        block = _tool_block()
        _tool.return_value = MagicMock()
        _parse.return_value = (block, {"name": block.name, "input": block.input, "id": block.id})
        _retrieve.return_value = ([], {"retrieval_query": "q", "chunk_count": 0,
                                       "chunk_distances": [], "sources_used": [],
                                       "model": "x", "embedding_model": "y"}, "")

        result = PolicyAgent().run("What is the parking fine?")

        assert result["response_type"] == "not_found"

    def test_scope_gate_greeting_short_circuits(self):
        """Greeting bypasses retrieval entirely — no API calls needed."""
        from src.agent import PolicyAgent
        result = PolicyAgent().run("Hello!")
        assert result["response_type"] == "greeting"
        assert result["citations"] == []

    def test_scope_gate_refusal_short_circuits(self):
        """Financial aid refusal bypasses retrieval."""
        from src.agent import PolicyAgent
        result = PolicyAgent().run("How do I apply for financial aid?")
        assert result["response_type"] == "refusal"
        assert result["redirect"] is not None
