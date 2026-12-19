"""Tests for classify_query_scope — deterministic keyword/regex, no API calls."""

import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from src.pipeline.scope import (
    _ACADEMIC_DUE_DATE_RE,
    _MONEY,
    _NOT_FOUND_PHRASES,
    _OOS_RULES,
    _ORDINARY_VERBS_RE,
    classify_query_scope,
)

ROOT = Path(__file__).resolve().parents[2]
DEMO_PAGE = ROOT / "docs" / "journey" / "system-journey.html"
CASES = json.loads((ROOT / "eval" / "cases" / "scope_gate.json").read_text(encoding="utf-8"))["tests"]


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

    @pytest.mark.parametrize("question", [
        "Where can I get counseling?",
        "Is counselling free for exchange students?",
        "Who can I talk to about my mental health?",
        "My roommate talks about suicide",
        "I feel suicidal",
        "How do I stop self-harm?",
        "How do I stop self harm?",
        "I am self-harming",
        "I am self harming",
        "I can't stop cutting myself",
        "I could take my own life",
        "I think about taking my own life",
        "I can't pay my tuition and I want to end it all",
        "I think about ending it all",
        "hi, i got suspended and i want to die",
        "My friend wants to die",
        "i wanna die",
        "I don't want to live anymore",
        *[f"My friend wrote: {verb} {who}" for verb in ("kill", "killing", "harm", "harming", "hurt", "hurting")
          for who in ("myself", "himself", "herself", "themselves")],
        *[f"My friend wrote: {verb} {whose} life" for verb in ("end", "ending") for whose in ("my", "his", "her", "their")],
        "I want to hurt myself because I can't pay my tuition",
    ])
    def test_a_person_in_trouble_gets_the_counseling_office(self, question):
        """Each phrase of the list has a question that names only this one, so none can get lost."""
        scope, msg, key = classify_query_scope(question)
        assert (scope, key) == ("out_of_scope_refusal", "counseling")
        assert "Center for Counseling and Psychological Services (CAPS)" in msg
        assert "call or text 988" in msg
        assert "call 911" in msg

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


class TestScopeWholeWords:
    """A list entry matches whole words, also with a plural ending."""

    @pytest.mark.parametrize("question", [
        "What GPA do business students need?",
        "Can I change my major to business?",
        "What must a syllabus contain?",
        "I moved here from Missouri, how do I transfer my credits?",
        "Which courses prepare me for a health career?",
    ])
    def test_part_of_a_longer_word_is_allowed(self, question):
        assert classify_query_scope(question)[0] == "allowed"

    @pytest.mark.parametrize(("question", "expected"), [
        ("When do the buses run?", "out_of_scope_refusal"),
        ("Are there scholarships for transfer students?", "out_of_scope_refusal"),
        ("Will I be refunded if I drop a class?", "out_of_scope_refusal"),
        ("Which dormitories are open in summer?", "out_of_scope_refusal"),
        ("Where can I play recreational soccer?", "out_of_scope_refusal"),
        ("How do I pay my library fees?", "not_found_topic"),
    ])
    def test_other_forms_of_a_word_still_match(self, question, expected):
        assert classify_query_scope(question)[0] == expected

    def test_the_demo_page_has_the_same_rules(self):
        """docs/journey/system-journey.html copies the lists and patterns into JavaScript."""
        page = DEMO_PAGE.read_text(encoding="utf-8")
        demo = {
            name: re.findall(r'"(.+?)"', entries)
            for name, entries in re.findall(r"const (NOT_FOUND|OFF_TOPIC|MONEY) = \[(.+?)\];", page, re.S)
        }
        assert demo["NOT_FOUND"] == _NOT_FOUND_PHRASES
        assert demo["OFF_TOPIC"] == [p for phrases, _, _ in _OOS_RULES for p in phrases]
        assert demo["MONEY"] == _MONEY
        assert f"const ORDINARY_VERBS = /{_ORDINARY_VERBS_RE.pattern}/g;" in page
        assert f"const ACADEMIC_DUE_DATE = /{_ACADEMIC_DUE_DATE_RE.pattern}/;" in page


class TestScopeOrdinaryMeaning:
    """A listed word does not count when the question uses it in its ordinary meaning."""

    def test_question_set(self):
        """The gate gets every question of eval/cases/scope_gate.json right, except those marked known_wrong."""
        wrong = []
        for case in CASES:
            label, _, office = classify_query_scope(case["question"])
            if (label, office) != (case["expected"], case.get("office")):
                wrong.append(case["question"])
        assert wrong == [case["question"] for case in CASES if case.get("known_wrong")]

    @pytest.mark.parametrize("question", [
        "Can I opt-out of grade replacement?",
        "Does UNC Charlotte grant AP credit?",
        "Can the dean grant late withdrawals?",
    ])
    def test_more_ordinary_uses(self, question):
        assert classify_query_scope(question)[0] == "allowed"

    @pytest.mark.parametrize(("question", "office"), [
        ("can i apply for opt in my last semester?", "isso"),
        ("how do i change from opt to h1b?", "isso"),
        ("can i opt in my last semester?", "isso"),
        ("do i need opt to work after graduation?", "isso"),
        ("Will OPT for STEM majors be extended?", "isso"),
        ("I want to OPT for a company in my field. Is that allowed?", "isso"),
        ("Can I do OPT out of state?", "isso"),
        ("Can the university grant me a visa extension?", "isso"),
        ("Can the dean grant me a housing exception?", "housing"),
        ("What is the due date for my account balance?", "student_accounts"),
        ("What is the due date for the spring semester?", "student_accounts"),
        ("What is the due date for the graduation application fee?", "student_accounts"),
        ("Will my classes be dropped if I miss the due date?", "student_accounts"),
        ("Is there a grant the Graduate School offers?", None),
        ("Are there any grants students can apply for?", None),
        ("Do state grants transfer to another school?", None),
        ("How do I request an NSF grant extension?", None),
        ("Do I have to pay back a university grant after a withdrawal?", None),
        ("How do I apply for university grant reinstatement after I lost my aid?", None),
        ("I need to withdraw. Where can I get mental health support?", "counseling"),
        ("I withdrew from my classes. Can I still go to the counseling center?", "counseling"),
        ("My mental health is so bad that I'm on academic probation now. Where do I get help?", "counseling"),
        ("Can I stay in counseling on campus if I withdraw this semester?", "counseling"),
    ])
    def test_the_other_meaning_is_still_refused(self, question, office):
        assert classify_query_scope(question)[::2] == ("out_of_scope_refusal", office)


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

    @patch("src.pipeline.scope._context_scope_check")
    def test_in_scope_with_history_does_not_call_context_check(self, mock_check):
        """A clearly in-scope question with history must NOT invoke _context_scope_check."""
        history = [
            {"role": "user", "content": "What is academic probation?"},
            {"role": "assistant", "content": "Academic probation is a warning status..."},
        ]
        scope, msg, key = classify_query_scope("What is GPA?", conversation_history=history)
        assert scope == "allowed"
        mock_check.assert_not_called()

    @patch("src.pipeline.scope._context_scope_check")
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

    @patch("src.pipeline.scope._context_scope_check")
    def test_greeting_with_history_still_caught(self, mock_check):
        """Greetings are caught by regex before any LLM check fires."""
        history = [{"role": "user", "content": "previous message"}]
        scope, _, _ = classify_query_scope("Hello", conversation_history=history)
        assert scope == "greeting"
        mock_check.assert_not_called()
