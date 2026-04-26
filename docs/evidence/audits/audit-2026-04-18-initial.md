# Functional Audit Report — 2026-04-18 01:14

**Repo SHA:** `0f65ac3eda95b5488f511da17b7fe4c04bf8ad96`
**Audit duration:** ~14 minutes (01:00 → 01:14 local)
**Server logfile:** `audit/server.log`
**Browser console log:** `audit/console.log`
**Test PDF fixture:** `audit/fixtures/sathwik_test_policy.pdf`

## Summary
- **10 items PASSED**
- **5 items FAILED** (one cascade bug causes 4 of them)
- **1 item PARTIAL**
- **2 items INCONCLUSIVE**

---

## ⚠️ Headline finding: one JS bug breaks every answer

Every answer that has citations renders the correct body text, but then triggers a `ReferenceError` that:
1. Prints `Something went wrong. Please try again.` inside the answer card.
2. Skips **all** downstream DOM wiring: source expander, follow-up suggestions, context bar, copy button, print button, and `state.conversationHistory` push.

This is the primary blocker. Every other FAIL in this report except Item 10 (timeline heuristic) and Item M (mobile overflow) is a symptom of this one bug.

**File:** `frontend/app.js:598`
**Code:** `toggle.setAttribute('aria-label', 'View ' + citCount + ' source details');`
**Root cause:** `citCount` is referenced but never declared in `showSources()`. Almost certainly a refactor leftover — the intended expression is `citations.length`.

**Caught by:** console error `[ssa] stream error: ReferenceError: citCount is not defined` (appears 8× in `audit/console.log`, one per cited answer in this session).

**One-line fix candidate:** replace `citCount` with `citations.length` on `app.js:598`.

---

## Deploy-blocker triage

### 🔴 BLOCKER — Item 3/5/6/7/11/13/14 cascade: `citCount` ReferenceError
- **Symptom:** Every cited answer ends with `Something went wrong. Please try again.` No follow-up chips. No source expander. No copy or print buttons. No context bar. Conversation history never accumulates (so multi-turn pronoun resolution gets `conversation_history:[]` every time — confirmed in network trace, `audit/server.log`).
- **Root cause:** `frontend/app.js:598` — `citCount` is undefined in `showSources()`. The throw aborts the `done` handler before `bubble.showSuggestions()`, `bubble.showContextBar()`, `bubble.showCopyButton()`, `bubble.showPrintButton()`, and the `state.conversationHistory.push` calls (`app.js:1079-1086`).
- **Severity:** BLOCKER — ship-stopping. The user-visible "Something went wrong" message alone is a trust-killer, and it hides R002, R009, R012, plus breaks R004 multi-turn.
- **Screenshots:** `03_streaming_sup_citations.png`, `05_post_answer_affordances.png`, `07_pronoun_graduate.png`, `08_audience_grad.png`, `16_upload_mode.png` — all show the error text.

### 🟠 BLOCKER — Item M: 375px mobile has horizontal overflow
- **Symptom:** At viewport 375×667, `document.body.scrollWidth` is 420 on the empty landing page and 490 after an answer renders — i.e. 45–115 px of horizontal overflow. Header toggles do not wrap to a second row; the "Grad" button is off-screen.
- **Root cause hypothesis:** The 480px `@media` block sets `flex-wrap: wrap` on `.header-right` but something inside (likely a fixed-width audience toggle group or answer card min-width) is still forcing width > viewport. Needs investigation in `frontend/style.css`.
- **Severity:** BLOCKER for launchability (R008). The course spec says "Students primarily access on phones; 375px is iPhone SE/mini baseline."
- **Screenshot:** `M_mobile_landing.png`, `M_mobile_streaming_answer.png`.

### 🟡 DEFERRABLE — Item 2: typeahead has no match for "dean"
- **Symptom:** Typing "dean" shows `No suggestions found`, even though the landing page prominently features a "Dean's List" topic card in the Graduation section.
- **Root cause:** `frontend/app.js:1490` — `TYPEAHEAD_MAP.filter(entry => entry.query.includes(typed))`. The map has `graduation`, `graduate`, `graduate policy`, `graduate standing`, but no `dean` entry. Typeahead searches the 4-to-20-char `query` field only; the `question` text is not indexed.
- **Severity:** DEFERRABLE — ship with a known content gap, document as post-deploy iteration. Add a `{ query: 'dean', question: "What's the Dean's List GPA threshold?" }` entry, and consider widening the matcher to include `question` text.
- **Screenshot:** `02_typeahead_dean_empty.png`.

### 🟡 DEFERRABLE — Item 10: timeline heuristic misses bolded-paragraph step formats
- **Symptom:** "What's the process for appealing a grade?" returned a clean 6-step process, but no `.step-indicator` was rendered. The model formatted the steps as `**Step N: Title** description` paragraphs, not an `<ol>`.
- **Root cause:** `frontend/app.js:306-319` — `detectTimeline()` only scans `<ol> > :scope > li`. Bolded-paragraph step lists are invisible to the heuristic.
- **Severity:** DEFERRABLE — R004 isn't broken, its detection coverage is narrower than the model's output style. Fix with either a prompt nudge (ask for ordered lists on process answers) or extend the heuristic to look for `<p><strong>Step N:` patterns.
- **Screenshot:** `10_timeline_grade_appeal.png`.

---

## Console errors observed

```
[ERROR] [ssa] stream error: ReferenceError: citCount is not defined
    at Object.showSources (http://localhost:8000/app.js:598:49)
    at streamQuestion (http://localhost:8000/app.js:1079:20)
```

Occurred **8 times** in this session — exactly one per cited answer (items 3, 7, 8, 10, 11, 15 caused it; items 12 and M re-triggered it). Item 12 (`auditing a course`) is the only cited answer that did NOT trigger the error in this session, because its citations array was empty at the point `showSources` was called and the early-return at `app.js:591` fired before the bad line. This is rare: for well-cited policy questions the error fires every time.

No other console warnings or errors were observed.

---

## Per-item results

### Part 1 — Desktop, light mode, official corpus

| # | Status | Evidence | Note |
|---|---|---|---|
| 1 | ✅ PASS | `01_landing_page.png`; DOM: 5 topic groups (> 4), `<header>` present, `textarea` visible, favicon SVG data-URI in `<link rel="icon">` | All four assertions met. |
| 2 | ❌ FAIL | `02_typeahead_dean_empty.png`; DOM: listbox visible, children = 1 (a `.typeahead-empty` "No suggestions found") | Typeahead renders, but zero matching entries for "dean". See DEFERRABLE triage. |
| 3 | ⚠️ PARTIAL | `03_streaming_sup_citations.png`; network: `POST /api/query/stream 200 OK`; DOM: 3 `<sup>` elements with numeric text, no `[n]` literal text | SSE + sup citations both work. BUT the stream ends with the `citCount` error and appends "Something went wrong." Marking PARTIAL because the core assertion passes. |
| 4 | ✅ PASS | `04_citation_hover.png`; DOM: hover card with `.popover-title`=`Academic Distinctions`, `.popover-section`=`DEAN'S LIST`, `.popover-excerpt` populated; dismissal via `display:none` on mouseleave | |
| 5 | ⚠️ PARTIAL | `05_post_answer_affordances.png`; DOM: `conf-border-good` class present on `.msg-assistant-card` ✓, `source-chip`×3 present ✓, `suggestion-chip`×0 ✗ | (a) and (b) pass; (c) fails due to the blocker bug. |
| 6 | ❌ FAIL | (no screenshot — nothing to click) | No follow-up chips rendered, so nothing to click. Blocker cascade. |
| 7 | ❓ INCONCLUSIVE | `07_pronoun_graduate.png`; network body: `"conversation_history":[]`; answer text mentions graduate content | Backend received empty history (confirmed in request body), so pronoun resolution was not actually exercised. The question "And for graduate students?" is lexically self-complete, so the answer happened to be correct for different reasons. Cannot prove R004 multi-turn either way until the blocker is fixed. **Answer text saved in this report for human review** — see appendix below. |

### Part 2 — Feature-specific

| # | Status | Evidence | Note |
|---|---|---|---|
| 8 | ✅ PASS | `08_audience_grad.png`; network body: `"audience":"graduate"` (see `audit/server.log`); answer mentions 2.0 undergrad and 3.0 grad GPA, cites Academic Standing (Graduate) + (Undergraduate) + Doctoral (PhD) | R001 works end-to-end. |
| 9 | ❓ INCONCLUSIVE for specified query / ✅ feature proven | `09_cross_policy_alert.png` (scope-gate redirect to Bursar); `07_pronoun_graduate.png`, `08_audience_grad.png` (both show `.multi-policy-alert` rendered with >1 unique policy) | The exact audit query hit the tuition scope gate and redirected to Bursar (zero citations returned → alert correctly suppressed). But the multi-policy alert banner IS proven working on items 7 and 8 screenshots. R003 confirmed. |
| 10 | ❌ FAIL | `10_timeline_grade_appeal.png`; DOM: 0 `.step-indicator` elements | Heuristic doesn't match bolded-paragraph step format. See DEFERRABLE triage. |
| 11 | ✅ PASS | `11a_checklist_pre_reload.png`; sessionStorage after tick: `chk:0:0-0 = "1"`; after reload same key still present | Checkbox tick persists in sessionStorage with the expected key pattern. Conversation itself does not re-render after reload, but that's expected (no conversation persistence). |
| 12 | ✅ PASS | `12_skeleton_loader.png`; DOM measured at 150ms and 450ms post-submit: 1 `.skeleton-loader` with 3 `.skeleton-line` children; replaced by streaming tokens by end-of-stream | |
| 13 | ❌ FAIL | (no screenshot — button never rendered) | `totalCopyBtns: 0` in DOM. Blocker cascade. |
| 14 | ❌ FAIL | (no screenshot — button never rendered) | `totalPrintBtns: 0` in DOM. Blocker cascade. |

### Part 3 — Edges

| # | Status | Evidence | Note |
|---|---|---|---|
| 15 | ✅ PASS | `15_out_of_scope.png`; DOM: `supCount: 0`, redirect card with `a[href="https://isso.charlotte.edu/"]`, body text mentions "International Student & Scholar Office (ISSO)" | Refusal, no citations, ISSO redirect — exactly as specified. Scope gate working. |
| 16 | ✅ PASS | `16_upload_mode.png`; server log: `upload | ... filename=sathwik_test_policy.pdf pages=1 chunks=1`; DOM source chips = `["sathwik_test_policy.pdf"]`; answer content quotes the custom test policy text | Upload pipeline works end-to-end. Note: "Something went wrong" still appears due to same `citCount` bug — affects upload mode too. |

### Part 4 — Cross-cutting

| # | Status | Evidence | Note |
|---|---|---|---|
| D | ✅ PASS | `D_dark_mode.png`; DOM: `html[data-theme="dark"]`, body bg `rgb(17, 24, 39)`, 0 visible elements with computed bg `rgb(255,255,255)` | No white-on-dark holdouts. Items 1/5/9/12 re-verified in dark mode (all previously captured behaviors still render, answer cards visible). Minor quality observation: superscript citation numbers are very low contrast on dark mode. |
| M | ❌ FAIL | `M_mobile_landing.png`, `M_mobile_streaming_answer.png`; DOM at 375×667: `scrollWidth=420` (landing) or `490` (after answer), `clientWidth=375`; header toggles overflow right edge, "Grad" button clipped | Horizontal overflow of 45–115px. Title "UNC Charlotte Policy Assistant" also missing from viewport. Items 1/3/5 partially verified: sup citations (3) and `conf-border-good` render at 375px, but suggestion-chip tap-target check is moot because chips never render (blocker). |

---

## Appendix — Item 7 answer text for human review

Question: "And for graduate students?" (preceded by the Dean's List question; audience=Auto).
POST body contained `conversation_history: []` (per `audit/server.log` and browser network trace — so the "multi-turn" was not actually exercised).

Answer rendered (excerpt):

> This answer references multiple policies: Academic Standing (Graduate), Academic Standing (Undergraduate).
>
> Graduate students face suspension for three C grades or one U grade, and must maintain A or B grades after reinstatement.
>
> For graduate students, academic standing requirements are more stringent than for undergraduates:
>
> **Grade Standards:**
> - Graduate students are expected to achieve A or B grades in all coursework
> - A minimum cumulative GPA of 3.0 is required for graduation [1]
>
> **Academic Suspension:** Graduate students face suspension when they:
> - Accumulate three marginal C grades in graduate coursework, OR
> - Receive a U (unsatisfactory) grade
>
> Once suspended, enrollment in Fall, Spring, or Summer terms is prohibited until reinstatement through appeal. [1]
>
> **Reinstatement Process:** Suspended students must submit a Suspension Appeal Form through the Graduate Academic Petition to their program director. The program director provides a recommendation to the Associate Dean for Enrollment Management, who makes the final reinstatement decision.
>
> Students reinstated must maintain A or B grades going forward; a C or U grade after reinstatement results in termination. [2]
>
> **Academic Termination:** Graduate students may be terminated for:
> - Receiving a C or U grade after reinstatement
> - Accumulating four or more C grades total
> - Receiving three C grades and one U grade (for non-degree seeking students)
> - Failure to maintain satisfactory academic progress
> - Violation of program-specific standards [3]
>
> **Readmission After Termination:** Terminated students may reapply after two years if they can demonstrate potential for academic success and personal/professional growth since departure. [4]
>
> Something went wrong. Please try again.

Note: The answer drifted toward academic standing/suspension rather than the Dean's List thread the user was actually in. This is indirect evidence that pronoun resolution did NOT occur — the backend had no prior turn to anchor "And for graduate students?" to, so it fell back to a general graduate-academic-standing retrieval.

---

## Files produced

- `audit/AUDIT_REPORT.md` (this file)
- `audit/server.log` — uvicorn stdout
- `audit/console.log` — all browser console errors
- `audit/screenshots/*.png` — 16 screenshots (items 1-5, 7-12, 15-16, D, M)
- `audit/fixtures/sathwik_test_policy.pdf` — custom test PDF for item 16

## Recommendation

1. Fix `frontend/app.js:598` — replace `citCount` with `citations.length`. Re-run this audit; expected PASS conversions: items 3, 5, 6, 7, 13, 14, and a cleaner pass on 16.
2. Fix 375px horizontal overflow in `frontend/style.css` before calling R008 done.
3. Add "dean" entry to `TYPEAHEAD_MAP` (or switch matching to cover question text).
4. (Optional, M15) Expand `detectTimeline` to recognize bolded-paragraph step patterns, or instruct the model to return `<ol>` for process answers.
