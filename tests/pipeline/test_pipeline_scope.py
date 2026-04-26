"""Tests for src/pipeline/scope.py — ScopeResult adapter and classify_query_scope branches."""

from __future__ import annotations

from unittest.mock import patch

from src.pipeline.scope import (
    GREETING_RESPONSE,
    REDIRECT_CATALOG,
    ScopeResult,
    _context_scope_check,
    classify_query_scope,
    scope,
)


class TestScopeAdapterGreeting:
    def test_greeting_returns_scope_result(self):
        result = scope("hello")
        assert isinstance(result, ScopeResult)
        assert result.label == "greeting"
        assert result.response == GREETING_RESPONSE
        assert result.redirect is None
        assert result.catalog_key is None

    def test_help_returns_greeting_scope_result(self):
        result = scope("what can you do")
        assert isinstance(result, ScopeResult)
        assert result.label == "greeting"


class TestScopeAdapterAllowed:
    def test_allowed_returns_none(self):
        result = scope("What is the withdrawal policy?")
        assert result is None

    def test_gpa_question_returns_none(self):
        result = scope("How is GPA calculated for undergraduates?")
        assert result is None


class TestScopeAdapterRefusal:
    def test_refusal_with_catalog_key(self):
        result = scope("I need help with financial aid and FAFSA")
        assert isinstance(result, ScopeResult)
        assert result.label == "out_of_scope_refusal"
        assert result.catalog_key == "financial_aid"
        assert result.redirect == REDIRECT_CATALOG["financial_aid"]["url"]
        assert len(result.response) > 0

    def test_refusal_housing(self):
        result = scope("Where can I find housing on campus?")
        assert isinstance(result, ScopeResult)
        assert result.label == "out_of_scope_refusal"
        assert result.catalog_key == "housing"

    def test_refusal_no_catalog_key(self):
        result = scope("I need mental health counseling")
        assert isinstance(result, ScopeResult)
        assert result.label == "out_of_scope_refusal"
        assert result.catalog_key is None
        assert result.redirect is None


class TestScopeAdapterNotFoundTopic:
    def test_not_found_topic(self):
        result = scope("What is the dress code?")
        assert isinstance(result, ScopeResult)
        assert result.label == "not_found_topic"


class TestScopeAdapterInputInvalid:
    def test_input_invalid_long_question(self):
        result = scope("x" * 501)
        assert isinstance(result, ScopeResult)
        assert result.label == "input_invalid"
        assert "500 characters" in result.response

    def test_input_invalid_empty_after_strip(self):
        # Empty question after strip is allowed by scope gate (falls through to retrieval)
        result = scope("   ")
        # It neither matches greeting nor OOS rules → allowed → None
        assert result is None


class TestScopeAdapterLLMFallback:
    def test_llm_fallback_allows(self):
        """When _context_scope_check returns True, a visa question with history is allowed."""
        history = [{"role": "user", "content": "What are graduation requirements?"}]
        with patch("src.pipeline.scope._context_scope_check", return_value=True):
            result = scope("What about my visa status?", history)
        assert result is None

    def test_llm_fallback_rejects(self):
        """When _context_scope_check returns False, a visa question with history is refused."""
        history = [{"role": "user", "content": "What are graduation requirements?"}]
        with patch("src.pipeline.scope._context_scope_check", return_value=False):
            result = scope("What about my visa status?", history)
        assert isinstance(result, ScopeResult)
        assert result.label == "out_of_scope_refusal"
        assert result.catalog_key == "isso"

    def test_context_scope_check_raises_allows_by_default(self):
        """LLM error in _context_scope_check causes it to allow (return True)."""
        import anthropic
        with patch("src.pipeline.scope.get_anthropic_client") as mock_client:
            mock_client.return_value.messages.create.side_effect = anthropic.APIConnectionError(
                request=None  # type: ignore[arg-type]
            )
            # _context_scope_check should return True (allow) on API error
            result = _context_scope_check(
                "visa question",
                [{"role": "user", "content": "GPA question"}],
            )
        assert result is True


class TestClassifyQueryScopeDirect:
    """Thin tests verifying the raw tuple API still works through the module."""

    def test_classify_allowed(self):
        label, msg, key = classify_query_scope("What is academic probation?")
        assert label == "allowed"
        assert key is None

    def test_classify_greeting(self):
        label, msg, key = classify_query_scope("hello")
        assert label == "greeting"

    def test_classify_oos_isso(self):
        label, msg, key = classify_query_scope("I need help with immigration sevis")
        assert label == "out_of_scope_refusal"
        assert key == "isso"
