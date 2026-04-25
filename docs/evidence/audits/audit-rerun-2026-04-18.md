# Functional Audit Report (Re-run) — 2026-04-18 02:08

**Repo SHA:** `4f1f6c38a14d8cc076c7edfefbd11122c941c02b` (fix commit applied to main)
**Fix under test:** `frontend/app.js:598` — `citCount` → `citations.length`
**Audit duration:** ~36 minutes (01:32 → 02:08 local) — bulk of time was disagnosing a browser cache issue at the start (see Operational note below).
**Server logfile:** `audit-rerun/server.log`
**Browser console log:** `audit-rerun/console.log`
**Test PDF fixture:** `audit-rerun/fixtures/sathwik_test_policy.pdf`

---

## Headline finding: the fix works as predicted — with one new bug surfaced

**6 of 6 predicted PASS conversions happened.** Items 3, 5, 6, 7, 13, 14 all flip from FAIL/PARTIAL to PASS, and item 16 is now a clean PASS. R002 context bar (previously not evaluated directly) is also now rendering on answers.

**One new bug was surfaced** that the citCount cascade had been masking: `TypeError: Cannot read properties of null (reading 'insertBefore')` at `showFeedback()` `app.js:774`. It appears to be a race between clicking Clear mid-stream and the feedback row being inserted after the bubble's row has been detached. Reproducibility is intermittent. Severity NEW-DEV (not blocker, does not affect answer body).

**Two previously-identified issues remain unchanged** (both outside the scope of the fix): item 2 (typeahead has no "dean" entry) and item M (mobile 375px horizontal overflow).

---

## Per-item delta table

| # | Previous | New | Predicted? | Evidence |
|---|---|---|---|---|
| 1 | PASS | PASS | — | `audit-rerun/screenshots/01_landing_page.png` |
| 2 | FAIL | FAIL | no change predicted | `audit-rerun/screenshots/02_typeahead_dean_empty.png` — TYPEAHEAD_MAP still lacks "dean" (not touched by fix) |
| **3** | **PARTIAL** | **PASS** | ✅ | `audit-rerun/screenshots/03_streaming_sup_citations.png` — no "Something went wrong", sources expander visible, 2 suggestion chips, Copy/Print buttons, feedback row, sup×3, `conf-border-good` |
| 4 | PASS | PASS | — | hover card `.popover-title`=`Academic Distinctions` with section + excerpt (visible in `07_pronoun_graduate.png`) |
| **5** | **PARTIAL** | **PASS** | ✅ | Same bubble shows `conf-border-good`, 2 suggestion chips, ≤3 source chip — all three assertions pass |
| **6** | **FAIL** | **PASS** | ✅ | Clicked first chip → POST body contains populated `conversation_history` with prior user+assistant turn. See "S3 evidence" below. `audit-rerun/screenshots/06_followup_click.png` |
| **7** | **INCONCLUSIVE** | **PASS** | ✅ | Follow-up with `"And for graduate students?"` — POST body `conversation_history` now contains 4 entries (2 user + 2 assistant), and the answer correctly binds to Chancellor's List context ("Graduate students are not eligible for Dean's List or Chancellor's List recognition"). `audit-rerun/screenshots/07_pronoun_graduate.png` |
| 8 | PASS | PASS | — | POST body `"audience":"graduate"` (from last request in `audit-rerun/server.log`); answer cites undergrad+grad+PhD, has checklist + context bar. `audit-rerun/screenshots/08_audience_grad.png` |
| 9 | INCONCLUSIVE | ✅ feature proven | — | Multi-policy alert rendered on items 7 & 8 with 2+ unique sources (`.multi-policy-alert` visible in those screenshots) |
| 10 | FAIL | FAIL | no change predicted | `audit-rerun/screenshots/10_timeline_grade_appeal.png` — bolded-paragraph step format still doesn't match `<ol>` heuristic. DEFERRABLE. |
| 11 | PASS | PASS | — | `chk:0:0-0="1"` set on click, survives reload. `audit-rerun/screenshots/11a_checklist_pre_reload.png` |
| 12 | PASS | PASS | — | `.skeleton-loader` + 3 `.skeleton-line` children at 200ms post-submit. `audit-rerun/screenshots/12_skeleton_loader.png` |
| **13** | **FAIL** | **PASS** | ✅ | Clicked Copy button. Clipboard contained 2,294 chars including the answer body AND a sources list (`Registration (Graduate) > VI. Related Policies...` + full chunk breadcrumbs). `audit-rerun/screenshots/13_copy_button.png` |
| **14** | **FAIL** | **PASS** | ✅ | Clicked Print button → `window.print()` fired once (captured via stub). Under `page.emulateMedia({media:'print'})`: `.print-btn`, `.copy-btn`, `header`, `[role="banner"]`, `[role="region"]` all `display:none`. Answer body + View Source Details remain visible. `audit-rerun/screenshots/14_print_media.png` |
| 15 | PASS | PASS | — | `audit-rerun/screenshots/15_out_of_scope.png` — 0 sups, ISSO link, refusal card |
| **16** | **PARTIAL** | **PASS** | ✅ | Upload pipeline + answer + no "Something went wrong" + Copy/Print buttons visible + chip reads `sathwik_test_policy.pdf`. `audit-rerun/screenshots/16_upload_mode.png` |
| D | PASS | PASS | — | Dark mode: 0 white-bg holdouts, items 5+12 features render correctly. `audit-rerun/screenshots/D_dark_mode.png` |
| M | FAIL | FAIL | no change predicted | Mobile 375px still `scrollWidth=420` (landing) / `490` (after answer). Unchanged — CSS not touched. BUT: mobile-5 tap targets now verifiable: suggestion chips render at 52px height (> 40px requirement) ✓. `audit-rerun/screenshots/M_mobile_landing.png`, `M_mobile_streaming_answer.png` |

---

## S-series spot-check results

### S1 — Raw bracket citation leak on the auditing answer
**Status:** PASS (no leak in final DOM).

Final DOM of the auditing-courses answer contains zero `[Source — Section — #anchor]` style markers and zero `#auditing-courses`–style anchor fragments. Count from DOM scan: `rawBracketCount: 0, hashAnchorCount: 0, supCount: 9`.

**However — transient leak DURING streaming is visible to users.** The 200ms skeleton screenshot captured mid-stream (`audit-rerun/screenshots/12_skeleton_loader.png`) shows the bracket text in the viewport before the throttled marked.js + `buildCitationHtml()` pass replaces them with sups. This is a cosmetic perceived-jank issue — NEW-DEV severity. Root cause: the `finalizeAnswer()` transform runs once at `done`, but intermediate `token` events paint raw text into the DOM while the model streams. Fix direction: apply the `[src — section — #anchor] → sup` replacement inside `appendToken()` on each chunk, OR render streaming tokens into an off-screen buffer and swap them in at `finalizeAnswer`.

### S2 — OOS redirect button visibility in dark mode
**Status:** FAIL (new finding — low contrast).

Measured computed styles on `.Ask about academic policies instead →` button in dark mode:
- color: `rgb(0, 112, 60)` (UNC green)
- background: `rgba(0, 0, 0, 0)` (transparent)
- border: `rgb(0, 112, 60)` (same UNC green)
- Containing card background is the dark-blue "refusal" panel

UNC green text + transparent bg on dark-blue panel ≈ WCAG contrast ratio below AA. See `audit-rerun/screenshots/S2_dark_oos_button.png` — button is barely legible. Severity: DEFERRABLE. Fix direction: in the `[data-theme="dark"]` block, remap the redirect-button text/border colors to a lighter green (e.g. `#4ade80`) or add `background-color: rgba(255,255,255,0.08)` for contrast.

### S3 — Conversation-history payload on follow-up click
**Status:** PASS (populated correctly).

POST body on the Item 6 follow-up click (full verbatim from browser network trace):

```json
{
  "question": "What GPA is required for Chancellor's List recognition?",
  "mode": "official",
  "conversation_history": [
    { "role": "user", "content": "What GPA do I need for the Dean's List?" },
    { "role": "assistant", "content": "**You need a GPA between 3.4 and 3.79 to make the Dean's List.**\n\nFor full-time students, …  [Academic Distinctions — DEAN'S LIST — #dean-s-list]." }
  ]
}
```

And on the subsequent Item 7 follow-up ("And for graduate students?"), the history grew to 4 entries (both prior user messages + both assistant replies). This is what the previous audit could never confirm because the history push was skipped by the citCount throw.

---

## New bug surfaced by the fix

### `TypeError: null.insertBefore` at `showFeedback()` (`app.js:774`)

**Observed twice during this audit session.** Both occurrences happened on answers where the sequence went *Clear → immediately submit → new bubble rendered*. It never triggered on follow-up or plain submits.

**Full console line:**
```
[ERROR] [ssa] stream error: TypeError: Cannot read properties of null (reading 'insertBefore')
    at Object.showFeedback (http://localhost:8000/app.js:774:20)
    at streamQuestion (http://localhost:8000/app.js:1083:18)
```

**Line 774:** `row.parentNode.insertBefore(fbRow, row.nextSibling);`
**`row`** is closed-over from `createAssistantBubble()` (`app.js:450`). If the bubble has been detached from `$messages` (e.g. by Clear's DOM wipe) before `showFeedback` runs, `row.parentNode` is `null` and this line throws — which propagates to the same `catch` at `app.js:1106` that previously caught the citCount error, appending "Something went wrong. Please try again." to the (already-detached) row.

**User-visible impact:** intermittent. In my session it affected one in-flight answer after a Clear; subsequent answers worked. Since Clear mid-stream is a plausible real user gesture, this should be fixed before ship.

**Severity:** NEW-DEV (file a ticket).
**Fix direction:** Guard line 774 with `if (row.parentNode)` or (better) abort the stream entirely when Clear is pressed instead of letting a detached-DOM render continue.

---

## Updated triage — after the fix

### 🔴 BLOCKER (must fix before ship)
- **Item M: 375px mobile horizontal overflow** — unchanged from original audit. `scrollWidth` 420–490 px in a 375 px viewport. CSS-only fix. R008 launchability requirement.

### 🟡 DEFERRABLE (ship with, document in M15 or post-deploy iteration)
- **Item 2: typeahead has no "dean" entry.** Two-word fix — add map entry + optionally widen match to `question` text.
- **Item 10: timeline heuristic misses bolded-paragraph step format.** R004 feature not broken, just narrower than the model's output style.
- **S2: OOS redirect button low contrast in dark mode.** Small CSS tweak.

### 🟢 NEW-DEV (post-deploy backlog)
- **`showFeedback` null insertBefore** — intermittent DOM race. Add guard.
- **S1: transient bracket-citation leak during streaming** — perceived-jank item. Move citation replacement into `appendToken()`.

### ✅ Previously BLOCKER, now resolved by commit `4f1f6c3`
- `citCount` ReferenceError in `showSources()` — cascade that broke items 3/5/6/7/13/14/16 affordances and blocked multi-turn conversation history. Now fully repaired.

---

## Operational note — browser cache required manual invalidation

The first 4 queries of this re-audit still showed the `citCount` error despite the file having the fix on disk. Root cause: the previous audit session's browser context had cached the buggy `app.js` (confirmed: server served `304 Not Modified` on `/app.js` even after `page.reload()`). Fix required sending CDP `Network.clearBrowserCache` + `Network.setCacheDisabled: true`, then reload. Once done, the fresh bytes loaded and the error vanished.

**Implication for production deploy:** Cloudflare edge caching + any long-lived browser sessions of `policy.gnsr.dev` will serve the buggy `app.js` until the cache naturally expires or users hard-refresh. Consider (a) bumping the `<script src="/app.js?v=N">` query string on deploy, or (b) adding a `Cache-Control: no-cache` or short `max-age` on `/app.js` in FastAPI's StaticFiles handler. File this under M13 deploy runbook.

---

## Files produced

- `audit-rerun/AUDIT_REPORT.md` (this file)
- `audit-rerun/server.log` — uvicorn stdout
- `audit-rerun/console.log` — all browser console errors (2 total: 1 historical citCount from pre-cache-bust, 1 new showFeedback)
- `audit-rerun/screenshots/*.png` — 17 screenshots (items 1-3, 6-16, D, M, S2)
- `audit-rerun/fixtures/sathwik_test_policy.pdf` — test upload PDF

## Summary counts

- **14 PASS** — items 1, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, D (note: 15 items listed; item 9 proven via 7+8 evidence)
- **3 FAIL** — item 2 (typeahead dean, DEFERRABLE, unchanged), item 10 (timeline heuristic, DEFERRABLE, unchanged), item M (mobile overflow, BLOCKER, unchanged)
- **0 PARTIAL / INCONCLUSIVE**
- **1 new bug surfaced** (showFeedback null insertBefore)
- **1 spot-check FAIL** (S2 dark-mode OOS button contrast)
- **1 spot-check finding** (S1 mid-stream bracket leak, cosmetic)

**Ship readiness:** 1 BLOCKER remaining (mobile overflow). Everything else is either deferrable or post-deploy backlog.
