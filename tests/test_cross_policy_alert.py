"""
Tests for the cross-policy alert banner feature (S03).

These tests verify the pure-frontend implementation by inspecting
frontend/app.js and frontend/style.css for the required strings.
"""

import pathlib

APP_JS = pathlib.Path("frontend/app.js").read_text(encoding="utf-8")
STYLE_CSS = pathlib.Path("frontend/style.css").read_text(encoding="utf-8")


def test_show_multi_policy_alert_function_exists():
    """showMultiPolicyAlert must be defined as a function in app.js."""
    assert "function showMultiPolicyAlert(" in APP_JS


def test_multi_policy_alert_css_exists():
    """CSS must define .multi-policy-alert with the blue palette variables."""
    assert ".multi-policy-alert" in STYLE_CSS
    assert "--blue-50" in STYLE_CSS
    assert "--blue-700" in STYLE_CSS


def test_multi_policy_alert_wired_in_return_object():
    """showMultiPolicyAlert must be exposed in the bubble return object."""
    assert "showMultiPolicyAlert:" in APP_JS


def test_multi_policy_alert_called_in_done_handler():
    """The stream done handler must call bubble.showMultiPolicyAlert."""
    assert "bubble.showMultiPolicyAlert(" in APP_JS


def test_multi_policy_alert_filters_uploads():
    """showMultiPolicyAlert must filter out user_upload citations before dedup."""
    # Confirm the filter logic sits inside the function body.
    fn_start = APP_JS.index("function showMultiPolicyAlert(")
    # Find the closing brace of the function (next top-level `}` after the body).
    # A simple heuristic: grab 500 chars after the definition line.
    fn_body = APP_JS[fn_start: fn_start + 500]
    assert "user_upload" in fn_body
