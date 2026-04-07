"""Tests for classify_query_scope — deterministic keyword/regex, no API calls."""

from unittest.mock import patch

import pytest

from src.answer_pipeline import classify_query_scope


class TestScopeAllowed:
    """Questions that should pass the scope gate."""

    def test_academic_probation(self):
        scope, msg, key = classify_query_scope("What is academic probation?")
        assert scope == "allowed"
        assert key is None

    def test_grade_appeal(self):
        scope, msg, key = classify_query_scope("How do I appeal a grade?")
        assert scope == "allowed"

    def test_gpa_calculation(self):
        scope, msg, key = classify_query_scope("How is GPA calculated?")
        assert scope == "allowed"

    def test_withdrawal_policy(self):
        scope, msg, key = classify_query_scope("What is the withdrawal policy?")
        assert scope == "allowed"


class TestScopeGreeting:
    """Greetings should be caught before any retrieval."""

    def test_hello(self):
        scope, msg, key = classify_query_scope("Hello")
        assert scope == "greeting"

    def test_hi_there(self):
        scope, msg, key = classify_query_scope("Hi there")
        assert scope == "greeting"

    def test_good_morning(self):
        scope, msg, key = classify_query_scope("Good morning")
        assert scope == "greeting"

    def test_help_intent(self):
        scope, msg, key = classify_query_scope("What can you do?")
        assert scope == "greeting"


class TestScopeRefusal:
    """Out-of-scope topics should return refusal with correct redirect."""

    def test_financial_aid(self):
        scope, msg, key = classify_query_scope("How do I apply for financial aid?")
        assert scope == "out_of_scope_refusal"
        assert key == "financial_aid"
        assert "Office of Financial Aid" in msg

    def test_housing(self):
        scope, msg, key = classify_query_scope("How do I apply for campus housing?")
        assert scope == "out_of_scope_refusal"
        assert key == "housing"

    def test_immigration_isso(self):
        scope, msg, key = classify_query_scope("How do I get my ISSO documents?")
        assert scope == "out_of_scope_refusal"
        assert key == "isso"

    def test_tuition_billing(self):
        scope, msg, key = classify_query_scope("When is the tuition payment deadline?")
        assert scope == "out_of_scope_refusal"
        assert key == "student_accounts"

    def test_generic_upload_query(self):
        scope, msg, key = classify_query_scope("Summarize this document")
        assert scope == "out_of_scope_refusal"


class TestScopeNotFound:
    """Topics known to have no corpus coverage."""

    def test_dress_code(self):
        scope, msg, key = classify_query_scope("What is the dress code?")
        assert scope == "not_found_topic"

    def test_parking_fine(self):
        scope, msg, key = classify_query_scope("How do I pay a parking fine?")
        assert scope == "not_found_topic"


class TestScopeInputValidation:
    """Input validation catches before any classification."""

    def test_too_long_question(self):
        long_q = "x" * 501
        scope, msg, key = classify_query_scope(long_q)
        assert scope == "input_invalid"
        assert "500 characters" in msg

    def test_exactly_500_chars_allowed(self):
        q = "What is academic probation?" + " " * 473
        assert len(q) == 500
        scope, msg, key = classify_query_scope(q)
        assert scope != "input_invalid"


class TestScopeReturnFormat:
    """Every return is a 3-tuple of (str, str, str|None)."""

    @pytest.mark.parametrize("question", [
        "Hello",
        "What is GPA?",
        "How do I apply for financial aid?",
        "What is the dress code?",
        "x" * 501,
    ])
    def test_returns_3_tuple(self, question):
        result = classify_query_scope(question)
        assert isinstance(result, tuple)
        assert len(result) == 3
        scope, msg, key = result
        assert isinstance(scope, str)
        assert isinstance(msg, str)
        assert key is None or isinstance(key, str)


class TestScopeLayer2Removed:
    """Verify the blanket Layer 2 LLM scope check was removed.

    After fix 1A-3, clearly in-scope questions with conversation history
    must NOT trigger _context_scope_check — that extra API call was
    an unintended regression costing ~$0.01/turn with no benefit.
    The only remaining calls to _context_scope_check are the targeted
    word-boundary OOS checks (opt/cpt/visa and grants/loans).
    """

    @patch("src.answer_pipeline._context_scope_check")
    def test_in_scope_with_history_does_not_call_context_check(self, mock_check):
        """A clearly in-scope question with history must NOT invoke _context_scope_check."""
        history = [
            {"role": "user", "content": "What is academic probation?"},
            {"role": "assistant", "content": "Academic probation is a warning status..."},
        ]
        scope, msg, key = classify_query_scope("What is GPA?", conversation_history=history)
        assert scope == "allowed"
        mock_check.assert_not_called()

    @patch("src.answer_pipeline._context_scope_check")
    def test_oos_question_with_history_still_caught_by_keyword(self, mock_check):
        """OOS questions are caught by keyword rules before any LLM check fires."""
        history = [
            {"role": "user", "content": "What is grading policy?"},
            {"role": "assistant", "content": "Grades are assigned as follows..."},
        ]
        scope, msg, key = classify_query_scope(
            "How do I apply for financial aid?", conversation_history=history
        )
        assert scope == "out_of_scope_refusal"
        mock_check.assert_not_called()  # keyword rule fires first, LLM check never reached

    @patch("src.answer_pipeline._context_scope_check")
    def test_greeting_with_history_still_caught(self, mock_check):
        """Greetings are caught by regex before any LLM check fires."""
        history = [{"role": "user", "content": "previous message"}]
        scope, _, _ = classify_query_scope("Hello", conversation_history=history)
        assert scope == "greeting"
        mock_check.assert_not_called()
