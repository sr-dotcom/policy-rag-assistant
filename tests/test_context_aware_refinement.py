"""Tests for context-aware query refinement prompt construction.

Verifies that _build_refinement_prompt produces prompts that include
the original query, top chunk's section/source, and actual distance —
enabling informed vocabulary correction rather than blind paraphrasing.
"""

import pytest
from src.pipeline_helpers import _build_refinement_prompt


def _chunk(dist: float, section: str = "Section A", source: str = "Academic Policy") -> dict:
    return {
        "text": "Policy text.",
        "source_title": source,
        "source_id": "src",
        "source_type": "official",
        "official_url": "https://provost.charlotte.edu/test",
        "section": section,
        "page_or_anchor": "1",
        "distance": dist,
    }


def _bm25_chunk() -> dict:
    return {
        "text": "BM25 text.",
        "source_title": "BM25 Source",
        "source_id": "bm25_src",
        "source_type": "official",
        "official_url": "",
        "section": "BM25 Section",
        "page_or_anchor": "2",
        "distance": float("inf"),
    }


class TestBuildRefinementPrompt:
    def test_includes_original_query(self):
        chunks = [_chunk(1.15, "Academic Probation")]
        prompt = _build_refinement_prompt("probation rules", chunks, 1.15)
        assert "probation rules" in prompt

    def test_includes_section_name(self):
        chunks = [_chunk(1.20, "Dean's List Requirements")]
        prompt = _build_refinement_prompt("honors list", chunks, 1.20)
        assert "Dean's List Requirements" in prompt

    def test_includes_source_title(self):
        chunks = [_chunk(1.10, source="Academic Distinctions")]
        prompt = _build_refinement_prompt("honors", chunks, 1.10)
        assert "Academic Distinctions" in prompt

    def test_includes_distance(self):
        chunks = [_chunk(1.18)]
        prompt = _build_refinement_prompt("test", chunks, 1.18)
        assert "1.18" in prompt

    def test_picks_best_chunk_by_distance(self):
        """Prompt should reference the CLOSEST chunk, not the first."""
        chunks = [_chunk(1.3, section="Far Section"), _chunk(1.1, section="Near Section")]
        prompt = _build_refinement_prompt("query", chunks, 1.1)
        assert "Near Section" in prompt
        assert "Far Section" not in prompt

    def test_excludes_bm25_sentinels_when_real_chunk_available(self):
        """BM25 sentinel chunks (distance=inf) should not be picked as best chunk."""
        chunks = [_bm25_chunk(), _chunk(1.15, section="Real Section")]
        prompt = _build_refinement_prompt("query", chunks, 1.15)
        assert "Real Section" in prompt
        assert "BM25 Section" not in prompt

    def test_falls_back_to_first_chunk_when_all_bm25(self):
        """When all chunks are BM25 sentinels, falls back to first chunk."""
        chunks = [_bm25_chunk()]
        # Should not raise
        prompt = _build_refinement_prompt("query", chunks, float("inf"))
        assert "query" in prompt

    def test_contains_terminology_instruction(self):
        """Prompt must instruct model to use policy document terminology."""
        chunks = [_chunk(1.12)]
        prompt = _build_refinement_prompt("casual phrase", chunks, 1.12)
        assert "terminology" in prompt.lower() or "policy" in prompt.lower()

    def test_returns_only_query_instruction(self):
        """Prompt must ask for rewritten query only, no explanation."""
        chunks = [_chunk(1.10)]
        prompt = _build_refinement_prompt("test query", chunks, 1.10)
        assert "only the rewritten query" in prompt or "no explanation" in prompt

    def test_handles_empty_section(self):
        """Missing section metadata uses a safe fallback string."""
        chunk = _chunk(1.10)
        chunk["section"] = ""
        prompt = _build_refinement_prompt("test", [chunk], 1.10)
        # Should not raise and should contain the original query
        assert "test" in prompt

    def test_handles_missing_source_title(self):
        """Missing source_title uses fallback string."""
        chunk = _chunk(1.10)
        del chunk["source_title"]
        prompt = _build_refinement_prompt("test", [chunk], 1.10)
        assert "test" in prompt

    def test_prompt_is_different_from_blind_prompt(self):
        """Context-aware prompt must be substantively different from blind rewrite."""
        blind = (
            "Rewrite this search query to better find "
            "UNC Charlotte academic policy information. "
            "Return only the rewritten query.\n\nOriginal: dean's list"
        )
        chunks = [_chunk(1.10, section="Academic Distinctions")]
        aware = _build_refinement_prompt("dean's list", chunks, 1.10)
        # Context-aware prompt includes distance and section — blind does not
        assert "1.10" in aware or "1.1" in aware
        assert "Academic Distinctions" in aware
        assert aware != blind
