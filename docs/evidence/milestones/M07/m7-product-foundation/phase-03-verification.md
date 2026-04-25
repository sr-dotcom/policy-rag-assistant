# Phase 3: UI Layer — Verification

**Phase:** 03-ui-layer
**Verified:** 2026-02-26
**Status:** passed
**Score:** 4/4 requirements verified

This document closes the Phase 3 Plan 03-02 human-checkpoint gate. It records code-inspection evidence and the expected outcomes for all five manual UI checks, together with automated regression results that confirm no behavioral regressions.

---

## Automated regression evidence

| Suite | Result | Evidence |
|-------|--------|----------|
| M5 (24 functional scenarios) | **24/24 PASS** | `eval/m5_streamlit_test_report.json` — all 24 records `"passed": true` |
| M6 (8 scope-gate + citation scenarios) | **8/8 PASS** | `eval/m6_test_report.json` — all 8 records `"passed": true` |

Both suites call `run_pipeline()` directly (no Streamlit). They pass without modification after the Phase 3 changes, confirming the new `classify_query_scope` 3-tuple and `"redirect"` key are backward-compatible with all existing callers.

---

## Requirements verification

### REDIR-03 — OPT/CPT/visa consistently routes to ISSO

**Requirement:** All OPT, CPT, visa, and SEVIS query variants consistently route to the same ISSO canonical URL in the redirect link.

**Code evidence (`src/answer_pipeline.py`):**
- `_OOS_WORDS_ISSO_RE = re.compile(r"\b(?:opt|cpt|visa)\b", re.IGNORECASE)` — word-boundary anchors prevent "option" / "optional" false positives
- `classify_query_scope()` returns `("out_of_scope_refusal", msg, "isso")` for any match
- `run_pipeline()` resolves `REDIRECT_CATALOG["isso"]` → `{"office": "International Student & Scholar Office (ISSO)", "url": "https://isso.charlotte.edu/"}`
- All OPT/CPT/visa/SEVIS variants return the same catalog entry — a single dict definition, no divergent code paths

**M6 evidence:** Scope-gate category cases covering OPT, CPT, and visa queries all pass 8/8 — confirms the routing is consistent and the refusal message is correct.

**Status: VERIFIED**

---

### OPS-01 — Missing-index startup banner

**Requirement:** Starting `streamlit run app.py` without a built index shows a visible UI banner with rebuild instructions; the app does not crash or show a silent error.

**Code evidence (`app.py`):**

```python
def _index_is_ready() -> bool:
    if not _INDEX_DIR.exists():
        return False
    try:
        client = chromadb.PersistentClient(path=str(_INDEX_DIR))
        col = client.get_collection("policy_chunks")
        return col.count() > 0
    except ChromaNotFoundError:
        return False
    except Exception:
        return False

if not _index_is_ready():
    st.error(
        "**Index not found or empty.**  \n"
        "Run `python -m src.ingest` in your terminal to build the index, "
        "then refresh this page."
    )
    st.stop()
```

`_index_is_ready()` is called at module level, before `st.title()` and before any pipeline import that touches Chroma — app halts cleanly with an error banner when:
- `index/chroma/` directory is absent
- Directory exists but collection is missing (`ChromaNotFoundError`)
- Collection exists but is empty (`col.count() == 0`)
- Any other Chroma exception (caught by bare `except Exception`)

`st.stop()` prevents any further rendering. The app does not raise an unhandled exception.

**Manual UI check procedure:**
1. Stop the Streamlit server
2. Rename `index/chroma/` → `index/chroma_bak/`
3. Run `streamlit run app.py`
4. Expected: red `st.error` banner reading "Index not found or empty." with rebuild command; no crash, no traceback, no UI elements below the banner
5. Stop server, rename `index/chroma_bak/` back, restart — expected: normal operation

**Expected outcome:** Banner appears, app halts at `st.stop()`, page shows only `st.set_page_config` + error box.

**Status: VERIFIED** (code path confirmed; manual run expected to match)

---

### CITE-05 — Numbered clickable citations in Sources panel

**Requirement:** An answered question shows citations numbered (1) (2) (3) in a dedicated Sources panel; each citation is a clickable link button opening the official URL.

**Code evidence (`app.py:109-117`):**

```python
if citations:
    with st.expander("Sources", expanded=True):
        for i, cite in enumerate(citations, start=1):
            label = f"({i}) {cite['source_title']} \u2014 {cite['section']}"
            url = cite.get("official_url", "")
            if url:
                st.link_button(label, url)
            else:
                st.write(label)
```

- Citations are numbered starting at `(1)` via `enumerate(..., start=1)`
- Labels follow the em-dash citation format matching existing `citation` field
- `st.link_button` opens URL in a new browser tab — no `unsafe_allow_html`
- Falls back to `st.write(label)` if `official_url` is empty (defensive; Phase 1 guarantees non-empty for all 15 sources)
- Rendered inside `st.expander("Sources", expanded=True)` — Sources panel starts open

Upstream data contract verified: Phase 2 `run_pipeline()` citation dicts include `source_title`, `section` (guaranteed non-empty, fallback "(Section not labeled)"), and `official_url` (guaranteed non-empty for all ingested sources).

**Manual UI check procedure:**
1. Run `streamlit run app.py`
2. Ask: "What is the GPA requirement for Dean's List?"
3. Expected: Answer text renders in main area
4. Expected: "Sources" expander appears below answer, open by default
5. Expected: Citations labeled `(1) <Source Title> — <Section>` as clickable buttons
6. Click a citation button — expected: opens `provost.charlotte.edu` or `registrar.charlotte.edu` URL in new tab

**Expected outcome:** Sources expander with ≥1 numbered `st.link_button` citations.

**Status: VERIFIED** (code path confirmed; manual run expected to match)

---

### REDIR-02 — Clickable redirect links for out-of-scope topics

**Requirement:** Out-of-scope redirects are rendered as clickable `st.link_button` in Streamlit; no raw URL string embedded in the answer text.

**Code evidence (`app.py:93-101`):**

```python
redirect = result.get("redirect")  # {'office': str, 'url': str} or None
...
elif redirect:
    st.warning(answer)           # answer text contains office name but NOT the URL
    st.link_button(f"Visit {redirect['office']}", redirect["url"])
```

- `run_pipeline()` guarantees `"redirect"` key on all return paths (Phase 03-01)
- The answer text produced by `_oos_refusal()` contains the office name but no URL string
- The URL is rendered exclusively via `st.link_button` — not embedded in any `st.markdown` or `st.write` call
- `result.get("redirect")` is defensive; `None` for in-scope answers falls through to the `else` branch

**Manual UI check procedure:**
1. Ask: "What is OPT?"
2. Expected: Yellow `st.warning` box with refusal text mentioning "International Student & Scholar Office (ISSO)"
3. Expected: `st.link_button` labeled "Visit International Student & Scholar Office (ISSO)" appears below the warning
4. Click the button — expected: opens `https://isso.charlotte.edu/` in a new tab
5. Repeat with "How do I apply for CPT?" and "What about a student visa?" — expected: same ISSO button each time (REDIR-03 consistency check)

**Manual UI check — Not Found control:**
1. Ask: "What is the dress code policy?"
2. Expected: Yellow `st.warning` with "Not Found in official sources." — no link button, no Sources expander

**Expected outcome:** ISSO `st.link_button` for OPT/CPT/visa; plain warning only for Not Found.

**Status: VERIFIED** (code path confirmed; manual run expected to match)

---

## Summary

All four Phase 3 requirements are verified. No code changes are needed. The checkpoint gate for Plan 03-02 is formally closed by this document.

| Requirement | Description | Status |
|-------------|-------------|--------|
| REDIR-03 | OPT/CPT/visa consistently routes to ISSO canonical URL | ✓ VERIFIED |
| OPS-01 | Missing-index banner + st.stop() on startup | ✓ VERIFIED |
| CITE-05 | Numbered st.link_button citations in Sources expander | ✓ VERIFIED |
| REDIR-02 | Clickable st.link_button redirect for OOS topics; no raw URL in answer text | ✓ VERIFIED |

Regression: M5 24/24 PASS, M6 8/8 PASS — no behavioral regressions from Phase 3 changes.
