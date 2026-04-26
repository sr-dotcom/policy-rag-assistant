"""Playwright smoke harness — 12 cases against policy.gnsr.dev.

All tests hit the live deployment; no mocking. Requires:
    pip install playwright pytest-playwright
    playwright install chromium

Run:
    pytest tests/e2e/ -v -o addopts=""
or:
    make e2e
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

# Selector that resolves when any terminal response state renders.
# .feedback-row → appears after answer / not_found / greeting streaming done events.
# .redirect-card → appears after scope-gate refusals via the complete-event path.
_TERMINAL = ".feedback-row, .redirect-card"

# Default LLM timeout (ms) — generous because live API calls vary.
_LLM_TIMEOUT = 85_000


def _ask(page, question: str) -> None:
    page.fill("#question-input", question)
    page.click("#send-btn")


def _wait_terminal(page, timeout: int = _LLM_TIMEOUT) -> None:
    page.wait_for_selector(_TERMINAL, state="attached", timeout=timeout)


# ---------------------------------------------------------------------------
# 1. Homepage loads
# ---------------------------------------------------------------------------

def test_homepage_loads(ready_page):
    """#question-input and #empty-state are both visible on initial load."""
    assert ready_page.is_visible("#question-input")
    assert ready_page.is_visible("#empty-state")


# ---------------------------------------------------------------------------
# 2. Legal banner visible before dismiss
# ---------------------------------------------------------------------------

def test_legal_banner_visible(page_with_banner):
    """Legal banner is present and visible before the user dismisses it."""
    assert page_with_banner.is_visible("#legal-banner")


# ---------------------------------------------------------------------------
# 3. Legal banner dismisses
# ---------------------------------------------------------------------------

def test_legal_banner_dismisses(page_with_banner):
    """Clicking the dismiss button hides the legal banner."""
    page_with_banner.click(".legal-banner-dismiss")
    page_with_banner.wait_for_selector("#legal-banner", state="hidden", timeout=5_000)
    assert not page_with_banner.is_visible("#legal-banner")


# ---------------------------------------------------------------------------
# 4. Disclaimer link opens a new GitHub tab
# ---------------------------------------------------------------------------

def test_disclaimer_link_opens_tab(page_with_banner):
    """Clicking 'Full disclaimer' opens a new tab pointing to GitHub.

    The linked repo is private — only assert the URL, not HTTP status.
    """
    with page_with_banner.expect_popup() as popup_info:
        page_with_banner.click(".legal-banner-link")
    popup = popup_info.value
    popup.wait_for_load_state("domcontentloaded", timeout=15_000)
    assert popup.url.startswith("https://github.com"), (
        f"Expected GitHub URL, got: {popup.url!r}"
    )


# ---------------------------------------------------------------------------
# 5. Policy question returns an answer card (not a not-found card)
# ---------------------------------------------------------------------------

def test_policy_question_returns_answer(ready_page):
    """A valid policy question produces an answer card, not a not-found card."""
    _ask(ready_page, "What is the grade appeal process?")
    _wait_terminal(ready_page)
    assert ready_page.query_selector(".msg-assistant-card") is not None, (
        "Expected .msg-assistant-card — no assistant card found after valid policy question"
    )
    assert ready_page.query_selector(".not-found-card") is None, (
        "Got .not-found-card for a valid policy question"
    )


# ---------------------------------------------------------------------------
# 6. Out-of-corpus question renders a not-found card
# ---------------------------------------------------------------------------

def test_not_found_question_renders_card(ready_page):
    """A question outside the policy corpus produces a not-found card."""
    _ask(ready_page, "Where is the library?")
    _wait_terminal(ready_page)
    assert ready_page.query_selector(".not-found-card") is not None, (
        "Expected .not-found-card for an out-of-corpus question"
    )


# ---------------------------------------------------------------------------
# 7. Out-of-scope question produces a terminal response
# ---------------------------------------------------------------------------

def test_out_of_scope_reaches_terminal_state(ready_page):
    """An out-of-scope question reaches a terminal UI state within the timeout."""
    _ask(ready_page, "What's the weather today?")
    # Terminal state is required — OOS may produce .redirect-card or a not-found fallback.
    _wait_terminal(ready_page)
    terminal = ready_page.query_selector(_TERMINAL)
    assert terminal is not None, "Expected terminal state (.feedback-row or .redirect-card)"


# ---------------------------------------------------------------------------
# 8. Citations appear after a policy answer
# ---------------------------------------------------------------------------

def test_citations_appear_after_policy_answer(ready_page):
    """Source chips (.source-chip) are present after a policy answer with sources."""
    _ask(ready_page, "What is the grade appeal process?")
    _wait_terminal(ready_page)
    chips = ready_page.query_selector_all(".source-chip")
    assert len(chips) > 0, "Expected at least one .source-chip after a policy answer"


# ---------------------------------------------------------------------------
# 9. Follow-up suggestion chips appear after a policy answer
# ---------------------------------------------------------------------------

def test_suggestion_chips_appear_after_answer(ready_page):
    """Suggestion chips (.suggestion-chip) are rendered after a successful answer."""
    _ask(ready_page, "What is the grade appeal process?")
    _wait_terminal(ready_page)
    ready_page.wait_for_selector(".suggestion-chip", state="attached", timeout=15_000)
    chips = ready_page.query_selector_all(".suggestion-chip")
    assert len(chips) > 0, "Expected at least one .suggestion-chip after answer"


# ---------------------------------------------------------------------------
# 10. Audience toggle switches to graduate mode and answer still returns
# ---------------------------------------------------------------------------

def test_audience_toggle_works(ready_page):
    """Switching to graduate audience and submitting a question still yields a response."""
    ready_page.click('[data-audience="graduate"]')
    _ask(ready_page, "What are the graduation requirements?")
    _wait_terminal(ready_page)
    terminal = ready_page.query_selector(_TERMINAL)
    assert terminal is not None, "Expected terminal state after grad-audience question"


# ---------------------------------------------------------------------------
# 11. Clear button resets conversation to empty state
# ---------------------------------------------------------------------------

def test_clear_button_resets_ui(ready_page):
    """After an answer, clicking #clear-btn resets the UI to #empty-state."""
    _ask(ready_page, "What is the grade appeal process?")
    _wait_terminal(ready_page)
    ready_page.click("#clear-btn")
    ready_page.wait_for_selector("#empty-state", state="visible", timeout=5_000)
    assert ready_page.is_visible("#empty-state"), "#empty-state not visible after clear"
    assert ready_page.query_selector(".msg-assistant-card") is None, (
        "Assistant card still present after clear"
    )


# ---------------------------------------------------------------------------
# 12. Multi-turn conversation: two sequential questions both receive responses
# ---------------------------------------------------------------------------

def test_multi_turn_conversation(ready_page):
    """Two sequential questions each produce a terminal response.

    Uses querySelectorAll count rather than :last-child because every
    .msg-assistant-card IS the :last-child of its own .msg-assistant wrapper
    — querySelector returns the first card, not the most recent one.
    """
    _ask(ready_page, "What is the grade appeal process?")
    _wait_terminal(ready_page)

    _ask(ready_page, "What is the deadline to file a grade appeal?")
    ready_page.wait_for_function(
        "document.querySelectorAll('.feedback-row, .redirect-card').length >= 2",
        timeout=_LLM_TIMEOUT,
    )

    cards = ready_page.query_selector_all(".msg-assistant-card")
    assert len(cards) >= 2, (
        f"Expected ≥2 assistant cards after two questions, got {len(cards)}"
    )
