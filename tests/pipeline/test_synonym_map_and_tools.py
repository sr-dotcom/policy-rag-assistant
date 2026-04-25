"""Tests for the colloquial synonym map and clarify_question tool removal.

Verifies that:
1. COLLOQUIAL_SOURCE_MAP keys trigger targeted retrieval via _detect_boosted_titles
2. clarify_question is absent from the active TOOLS list
3. The system prompt contains the new rules (grad/undergrad distinction, hedging,
   partial relevance)
"""

import pytest

from src.constants import COLLOQUIAL_SOURCE_MAP
from src.pipeline_helpers import _detect_boosted_titles
from src.tool_schema import CLARIFY_TOOL_SCHEMA, TOOLS

# ---------------------------------------------------------------------------
# Synonym map: constants shape
# ---------------------------------------------------------------------------

class TestColloquialSourceMap:
    def test_is_dict(self):
        assert isinstance(COLLOQUIAL_SOURCE_MAP, dict)

    def test_all_keys_are_lowercase(self):
        for key in COLLOQUIAL_SOURCE_MAP:
            assert key == key.lower(), f"Key not lowercase: {key!r}"

    def test_all_values_are_strings(self):
        for k, v in COLLOQUIAL_SOURCE_MAP.items():
            assert isinstance(v, str) and v, f"Bad value for key {k!r}: {v!r}"

    @pytest.mark.parametrize("phrase,expected_substr", [
        ("dean's list", "Academic Distinctions"),
        ("cheating", "Academic Integrity"),
        ("plagiarism", "Academic Integrity"),
        ("kicked out", "Academic Standing"),
        ("suspended", "Academic Standing"),
        ("drop a class", "Withdrawal"),
        ("grade replacement", "Grade Replacement"),
        ("appeal a grade", "Grade Appeals"),
    ])
    def test_key_coverage(self, phrase, expected_substr):
        assert phrase in COLLOQUIAL_SOURCE_MAP
        assert COLLOQUIAL_SOURCE_MAP[phrase] == expected_substr


# ---------------------------------------------------------------------------
# Synonym map: _detect_boosted_titles integration
# ---------------------------------------------------------------------------

def _make_chunks(*titles: str) -> list[dict]:
    return [
        {
            "text": f"Policy text for {t}.",
            "source_title": t,
            "source_id": t.lower().replace(" ", "_"),
            "source_type": "official",
            "official_url": "",
            "section": "S1",
            "page_or_anchor": "1",
            "distance": 0.80,
        }
        for t in titles
    ]


class TestDetectBoostedTitlesWithSynonymMap:
    def test_deans_list_triggers_academic_distinctions(self):
        chunks = _make_chunks("Academic Distinctions", "Academic Standing")
        boosted = _detect_boosted_titles(chunks, "What GPA is needed for the dean's list?")
        assert "Academic Distinctions" in boosted

    def test_cheating_triggers_academic_integrity(self):
        chunks = _make_chunks("Academic Integrity", "Academic Standing")
        boosted = _detect_boosted_titles(chunks, "What happens if I get caught cheating?")
        assert "Academic Integrity" in boosted

    def test_plagiarism_triggers_academic_integrity(self):
        chunks = _make_chunks("Academic Integrity")
        boosted = _detect_boosted_titles(chunks, "Is plagiarism grounds for expulsion?")
        assert "Academic Integrity" in boosted

    def test_kicked_out_triggers_academic_standing(self):
        chunks = _make_chunks("Academic Standing (Undergraduate)", "Graduation")
        # "kicked out" maps to "Academic Standing" — partial match against title
        boosted = _detect_boosted_titles(
            chunks, "Can I get kicked out for a low GPA?"
        )
        assert "Academic Standing (Undergraduate)" in boosted

    def test_drop_a_class_triggers_withdrawal(self):
        chunks = _make_chunks("Withdrawal and Cancellation Policy", "Grading")
        boosted = _detect_boosted_titles(chunks, "How do I drop a class after week 2?")
        assert "Withdrawal and Cancellation Policy" in boosted

    def test_grade_replacement_triggers_grade_replacement(self):
        chunks = _make_chunks("Grade Replacement Policy", "Academic Standing")
        boosted = _detect_boosted_titles(chunks, "Can I use grade replacement to improve my GPA?")
        assert "Grade Replacement Policy" in boosted

    def test_no_false_positive_for_unrelated_query(self):
        chunks = _make_chunks("Academic Integrity", "Grading")
        # "graduation" should not trigger "Academic Integrity"
        boosted = _detect_boosted_titles(chunks, "What are the graduation requirements?")
        assert "Academic Integrity" not in boosted

    def test_word_overlap_pass_still_works(self):
        """Keyword overlap (Pass 2) fires independently of the synonym map."""
        chunks = _make_chunks("Academic Integrity")
        # "integrity" is a distinctive word in "Academic Integrity"
        boosted = _detect_boosted_titles(chunks, "What is the academic integrity policy?")
        assert "Academic Integrity" in boosted

    def test_multiple_boosts_from_single_query(self):
        """A complex query can boost multiple sources."""
        chunks = _make_chunks("Academic Integrity", "Academic Standing (Undergraduate)")
        boosted = _detect_boosted_titles(
            chunks, "If I'm caught cheating, will I get suspended?"
        )
        # "cheating" → Academic Integrity; "suspended" → Academic Standing
        assert "Academic Integrity" in boosted
        assert "Academic Standing (Undergraduate)" in boosted


# ---------------------------------------------------------------------------
# Tool schema: clarify_question removed from active TOOLS
# ---------------------------------------------------------------------------

class TestToolSchema:
    def test_tools_contains_retrieve_policy_chunks(self):
        names = [t["name"] for t in TOOLS]
        assert "retrieve_policy_chunks" in names

    def test_tools_does_not_contain_clarify_question(self):
        """clarify_question must not be in the active TOOLS list."""
        names = [t["name"] for t in TOOLS]
        assert "clarify_question" not in names

    def test_tools_has_exactly_one_tool(self):
        assert len(TOOLS) == 1

    def test_clarify_schema_preserved_for_documentation(self):
        """CLARIFY_TOOL_SCHEMA must still exist for documentation purposes."""
        assert CLARIFY_TOOL_SCHEMA["name"] == "clarify_question"
        assert "clarification" in CLARIFY_TOOL_SCHEMA["input_schema"]["properties"]


# ---------------------------------------------------------------------------
# System prompt: new rules present
# ---------------------------------------------------------------------------

class TestSystemPromptRules:
    def _load_prompt(self) -> str:
        from src.pipeline.generate import _load_system_prompt
        _load_system_prompt.cache_clear()
        return _load_system_prompt()

    def test_prompt_has_grad_undergrad_rule(self):
        prompt = self._load_prompt()
        assert "undergraduate" in prompt.lower() and "graduate" in prompt.lower()
        assert "distinguish" in prompt.lower() or "separately" in prompt.lower()

    def test_prompt_has_definitive_language_rule(self):
        prompt = self._load_prompt()
        assert "definitive" in prompt.lower() or "absolute" in prompt.lower()
        assert "may" in prompt.lower() or "hedg" in prompt.lower()

    def test_prompt_has_partial_relevance_rule(self):
        # Normalise whitespace for multi-line prompt comparison
        prompt_flat = " ".join(self._load_prompt().lower().split())
        assert "partially" in prompt_flat or "partial" in prompt_flat
        assert "not covered" in prompt_flat or "not addressed" in prompt_flat

    def test_prompt_only_references_one_tool(self):
        """After clarify_question removal, prompt should reference only one tool."""
        prompt = self._load_prompt()
        assert "clarify_question" not in prompt
        assert "retrieve_policy_chunks" in prompt
