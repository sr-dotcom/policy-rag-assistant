"""Playwright fixtures for E2E smoke tests against policy.gnsr.dev.

Fixtures
--------
browser_context_args  — overrides pytest-playwright default: 1280×800, ignore TLS errors
app_page              — function-scoped: page navigated to app, console errors logged
ready_page            — function-scoped: app_page with legal banner dismissed
page_with_banner      — function-scoped: app_page with banner still visible (alias)
"""
from __future__ import annotations

import pytest


_BANNER_DISMISS = ".legal-banner-dismiss"
_BANNER = "#legal-banner"


@pytest.fixture
def browser_context_args(browser_context_args: dict) -> dict:
    return {
        **browser_context_args,
        "viewport": {"width": 1280, "height": 800},
        "ignore_https_errors": True,
    }


@pytest.fixture
def app_page(page, base_url):
    """Page navigated to app with console-error listener wired before goto."""
    errors: list[str] = []
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.goto(base_url, wait_until="domcontentloaded")
    page.wait_for_selector("#question-input", state="visible", timeout=30_000)
    page._e2e_console_errors = errors  # type: ignore[attr-defined]
    return page


@pytest.fixture
def ready_page(app_page):
    """app_page with legal banner dismissed."""
    dismiss = app_page.query_selector(_BANNER_DISMISS)
    if dismiss and dismiss.is_visible():
        dismiss.click()
        app_page.wait_for_selector(_BANNER, state="hidden", timeout=5_000)
    return app_page


@pytest.fixture
def page_with_banner(app_page):
    """app_page with legal banner still visible."""
    return app_page
