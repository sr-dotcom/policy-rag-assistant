"""Production screenshot capture utility for README and journey docs.

Run via: python -m tests.e2e.capture_screenshots
Or: make screenshots

Captures six demonstration screenshots from policy.gnsr.dev showing
the system as it actually behaves now.
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = "https://policy.gnsr.dev"
OUTPUT_DIR = Path("docs/evidence/screenshots/current")
VIEWPORT = {"width": 1280, "height": 2400}

SCENARIOS = [
    {
        "name": "01-empty-state.png",
        "purpose": "Landing page with banner, audience toggle, empty input",
        "actions": "load_only",
    },
    {
        "name": "02-in-scope-answer.png",
        "purpose": "Successful in-scope answer with citations and confidence",
        "query": "What happens on academic probation at UNC Charlotte?",
        "audience": "undergraduate",
        "scroll": "top",
    },
    {
        "name": "03-not-found.png",
        "purpose": "Not-found card for a topic absent from the policy corpus",
        # Dress code is a known not_found_topic in scope.py — returns
        # .not-found-card without consuming retrieval or generation.
        "query": "What is the dress code policy at UNC Charlotte?",
        "audience": "undergraduate",
        "scroll": "top",
    },
    {
        "name": "04-graduate-toggle.png",
        "purpose": "Grad audience toggle with grad-specific GPA requirement answer",
        # Academic Standing (Graduate) chunk covers 3.0 GPA requirement.
        # Simpler phrasing matches chunk text better than "requirements".
        "query": "What is the minimum GPA for graduate students to maintain good standing?",
        "audience": "graduate",
        "scroll": "top",
    },
    {
        "name": "05-citation-detail.png",
        "purpose": "Source chips after a policy answer — citation attribution visible",
        "query": "What is academic probation and what GPA triggers it?",
        "audience": "undergraduate",
        "scroll": "source-chips",
        "hover_citation": True,
    },
    {
        "name": "06-suggestions.png",
        "purpose": "Follow-up suggestion chips after answer completes",
        "query": "What is academic probation?",
        "audience": "undergraduate",
        "scroll": "suggestion-chips",
    },
]


def wait_for_response(page, timeout_ms=45000):
    """Wait for streaming to complete across all terminal card types."""
    page.wait_for_function(
        """() => {
            const card = document.querySelector('.msg-assistant-card:last-child');
            if (!card) return false;
            // Answer: streaming-cursor removed when done
            const finalAnswer = card.querySelector('.answer-body:not(.streaming-cursor)');
            // Not-found card (dress code, library fees, etc.)
            const notFound = card.querySelector('.not-found-card');
            // OOS refusal redirect card
            const redirect = card.querySelector('.redirect-card');
            return finalAnswer || notFound || redirect;
        }""",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(800)  # let render fully settle


def dismiss_banner(page):
    banner_close = page.locator(".legal-banner-dismiss").first
    if banner_close.count() > 0 and banner_close.is_visible():
        banner_close.click()
        page.wait_for_timeout(300)


def scroll_for_scenario(page, scroll_hint):
    """Position the #main scroll container to show the most relevant content."""
    if scroll_hint == "top":
        # Scroll the chat container (#main) to top so user question is visible
        page.evaluate("document.getElementById('main').scrollTop = 0")
        page.wait_for_timeout(300)
    elif scroll_hint == "source-chips":
        # Scroll #main so source chips are centered in view
        page.evaluate("""
            const el = document.querySelector('.source-chips');
            const main = document.getElementById('main');
            if (el && main) {
                main.scrollTop = el.offsetTop - main.clientHeight / 2;
            }
        """)
        page.wait_for_timeout(300)
    elif scroll_hint == "suggestion-chips":
        # Scroll #main so suggestion chips are visible
        page.evaluate("""
            const el = document.querySelector('.suggestion-chips');
            const main = document.getElementById('main');
            if (el && main) {
                main.scrollTop = el.offsetTop - main.clientHeight / 2;
            }
        """)
        page.wait_for_timeout(300)


def capture():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for scenario in SCENARIOS:
            context = browser.new_context(viewport=VIEWPORT)
            page = context.new_page()
            page.goto(BASE_URL, wait_until="networkidle")
            page.wait_for_timeout(500)

            # Scenario 01 keeps the banner visible (it's part of the empty state)
            # All others dismiss it for cleaner captures
            if scenario["name"] != "01-empty-state.png":
                dismiss_banner(page)

            if scenario.get("audience") == "graduate":
                page.click("[data-audience='graduate']")
                page.wait_for_timeout(200)
            elif scenario.get("audience") == "undergraduate":
                page.click("[data-audience='undergraduate']")
                page.wait_for_timeout(200)

            if "query" in scenario:
                input_box = page.locator("textarea, input[type='text']").first
                input_box.fill(scenario["query"])
                input_box.press("Enter")
                wait_for_response(page)

            if scenario.get("scroll"):
                scroll_for_scenario(page, scenario["scroll"])

            if scenario.get("hover_citation"):
                # Citation refs in the answer body are sup.cit-ref[data-idx].
                # The popover is a single shared #cit-popover div (hidden attr removed on show).
                citation = page.locator("sup.cit-ref").first
                if citation.count() > 0 and citation.is_visible():
                    citation.scroll_into_view_if_needed()
                    page.wait_for_timeout(200)
                    citation.hover()
                    page.wait_for_timeout(1500)
                    popover_visible = page.locator("#cit-popover:not([hidden])").count() > 0
                    if popover_visible:
                        print(f"  → popover visible for {scenario['name']}")
                    else:
                        print(f"WARN: hover popover not detected for {scenario['name']}")
                else:
                    print(f"WARN: no sup.cit-ref found for {scenario['name']}")

            output_path = OUTPUT_DIR / scenario["name"]
            page.screenshot(path=str(output_path), full_page=True)
            size_kb = output_path.stat().st_size / 1024
            print(
                f"Captured: {scenario['name']} ({size_kb:.1f} KB)"
                f" — {scenario['purpose']}"
            )
            context.close()

        browser.close()

    print(f"\nAll screenshots saved to: {OUTPUT_DIR.absolute()}")


if __name__ == "__main__":
    capture()
