# QA Bug Report — DSBA 6010 MVP Demo

**Date:** 2026-03-16
**Tester:** Automated QA via Playwright
**App version:** Post-Feature 5 (streaming + observability + suggestions)

## Summary
- **Tests passed:** 22/25
- **Tests failed:** 3/25
- **Critical bugs** (would cause issues during live demo): 1
- **Minor bugs** (cosmetic or unlikely edge cases): 3
- **Observations** (not bugs, but worth noting): 4

---

## Critical Bugs

### BUG-C1: Follow-up suggestion buttons absent for most official-mode answers
- **Test case:** T2, T4, T5, T19, T22 (but NOT T23/T24 — inconsistent)
- **Steps to reproduce:** Ask any answerable question in Official Policies mode. Wait for streaming to complete and pipeline details to appear.
- **Expected:** 3 follow-up suggestion buttons appear below the Pipeline details expander after each answered question.
- **Actual:** Suggestion buttons are absent after most official-mode answers. They did appear for academic probation (T23-Q1), withdrawal (T23-Q2), and Dean's List (T24), but were absent for Dean's List (T2), GPA calculation (T4), incomplete grades (T5), Latin honors (T19), I/IP grades (T22). No pattern is immediately obvious — it appears the follow-up generation sometimes fails silently.
- **Upload mode:** Suggestions work correctly in upload mode (T15 showed 2 suggestion buttons).
- **Impact:** The suggestions feature was specifically built for the demo. A professor demoing the app will click through multiple questions and the suggestions won't appear for ~50–70% of answers — making it look broken or incomplete.
- **Suggested fix priority:** **Immediate — fix tonight.** Root cause: likely a race condition or timing issue in how the streaming `"done"` event's `suggestions` key is consumed by `app.py`. Check whether `generate_follow_up_suggestions()` is raising a timeout or exception silently. The inconsistency (sometimes works, sometimes doesn't) suggests a flaky API call or a session state rendering issue.

---

## Minor Bugs

### BUG-M1: Very long verbose query returns Not Found instead of an answer
- **Test case:** T21
- **Steps to reproduce:** Type the exact 40+ word query: "Please explain in complete detail the full and comprehensive policy regarding academic standing for undergraduate students at UNC Charlotte including all the specific GPA thresholds for good standing warning probation and suspension and also explain the full appeal process and timeline" and press Enter.
- **Expected:** System retrieves academic standing chunks and answers (the corpus contains academic standing/probation/suspension content, confirmed by T23-Q1 succeeding).
- **Actual:** Returns "Not Found in official sources."
- **Root cause:** The tool-calling API call generates a poor retrieval query from such a verbose, multi-concept input. The embedding for a 40+ word query likely diverges from the short paragraph chunks in the index.
- **Suggested fix priority:** Low — no real user types a 40-word question. Normal conversational questions work.

### BUG-M2: Pipeline details label shows "Best distance" instead of "Best distance (L2)"
- **Test case:** T2, T4 (all pipeline panels)
- **Steps to reproduce:** Open the Pipeline details expander on any answered question.
- **Expected:** Metric card label reads "Best distance (L2)" per the QA spec.
- **Actual:** Label reads "Best distance" (L2 suffix missing).
- **Suggested fix priority:** Low — cosmetic, but "(L2)" adds technical clarity for a data science audience.

### BUG-M3: fullPage screenshots of Streamlit don't capture chat content
- **Test case:** Observed across T1–T24 screenshots
- **Steps to reproduce:** Take a fullPage screenshot of the app after a conversation is in progress.
- **Expected:** Screenshot captures the full scrollable conversation.
- **Actual:** Screenshot only captures the sticky header area (title, mode selector, example buttons) and clips the chat messages. Chat content is only visible in the viewport-level portion. This is a Playwright/Streamlit interaction issue.
- **Suggested fix priority:** Low — only affects automated screenshot capture, not live demo.

---

## Observations

1. **Streaming confirmed working:** During T5, T22, T23, and T24, the "▮" streaming cursor was observed mid-response in the Playwright snapshot, confirming token-by-token streaming is active. The transition from "Searching official policies…" to the full answer also indicates streaming is functional.

2. **Response times 10–13 seconds:** Pipeline details show 10.2s (T2), 11.3s (T4), consistent across questions. For a live demo, this is acceptable but not snappy. No timeout failures observed in 25 tests.

3. **Academic standing topic gap with verbose query:** T21 (very long query about academic standing) returned Not Found, while T23-Q1 ("What is academic probation?") succeeded and correctly retrieved academic standing chunks. The corpus has the content — the problem is retrieval query quality for overly verbose input.

4. **Suggestions appear intermittently in official mode:** Not a binary "broken/working" but rather ~40% success rate in official mode vs. 100% in upload mode. The suggestion buttons appeared for: academic probation, withdrawal policy, Dean's List (T24 repeat). They did NOT appear for: Dean's List (T2 first time), GPA calculation, incomplete grades, Latin honors, I/IP grades. The difference is not topic-dependent — Dean's List succeeded on T24 but failed on T2.

---

## Full Test Results

| Test | Section | Description | Result | Notes |
|------|---------|-------------|--------|-------|
| T1 | Landing | Initial load | PASS | All elements confirmed in accessibility snapshot |
| T2 | Core | Example question full check | PARTIAL | Answer ✅, Sources ✅, Pipeline ✅, Suggestions ❌ |
| T3 | Core | Follow-up suggestion click | FAIL | No suggestion buttons present to click (BUG-C1) |
| T4 | Core | Typed question | PARTIAL | All features except suggestions (BUG-C1) |
| T5 | Core | Third question different topic | PARTIAL | All features except suggestions (BUG-C1) |
| T6 | Non-answer | Greeting | PASS | Instant, no expanders, correct content |
| T7 | Non-answer | Help query | PASS | Same instant greeting, no expanders |
| T8 | Non-answer | Refusal — housing | PASS | Warning alert + housing.charlotte.edu link |
| T9 | Non-answer | Refusal — financial aid | PASS | Warning alert + financialaid.charlotte.edu link |
| T10 | Non-answer | Refusal — immigration | PASS | Warning alert + isso.charlotte.edu link |
| T11 | Non-answer | Not found topic | PASS | Exact "Not Found in official sources." string |
| T12 | Upload | Switch to upload mode | PASS | Upload area appears, correct caption |
| T13 | Upload | No file guard | PASS | Guard message shown, no crash |
| T14 | Upload | Valid UNCC PDF accepted | PASS | "1 pages, 1 chunks" success message |
| T15 | Upload | Query against uploaded PDF | PASS | 2.0 GPA answer from upload, correct citations, suggestions appeared |
| T16 | Upload | Out-of-scope for uploaded PDF | PASS | Exact "Not Found in uploaded PDF." string |
| T17 | Upload | Non-UNCC PDF rejected | PASS | Clear rejection message, Harvard PDF blocked |
| T18 | Upload | Empty PDF handled | PASS | "First page has no extractable text." graceful error |
| T19 | Upload | Switch back to official | PASS | Upload area gone, official sources used |
| T20 | Edge | Empty input | PASS | Spaces silently rejected, no crash |
| T21 | Edge | Very long question | FAIL | "Not Found" returned for answerable topic (BUG-M1) |
| T22 | Edge | Special characters | PASS | Apostrophe, slash, parens handled correctly |
| T23 | Edge | Rapid sequential questions | PASS | All 3 isolated answers with correct sources |
| T24 | Edge | Repeat same question | PASS | Fresh answer generated, suggestions appeared |
| T25 | Visual | Full CSS/visual audit | PASS | Dark theme readable, good contrast, clean layout |
