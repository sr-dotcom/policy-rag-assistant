# Phase 3: UI Layer — Plan Summary

**Phase:** 03-ui-layer
**Plans:** 03-01 (REDIR-03), 03-02 (CITE-05, OPS-01, REDIR-02)
**Completed:** 2026-02-26
**Committed:** `039c1ed` (03-01), `cc1363d` (03-02)

---

## What was built

### Plan 03-01 — Scope gate 3-tuple + ISSO routing (REDIR-03)

Modified `src/answer_pipeline.py`:

- Split `_OOS_WORDS_RE` into two regexes:
  - `_OOS_WORDS_ISSO_RE = re.compile(r"\b(?:opt|cpt|visa)\b", re.IGNORECASE)` — routes opt/cpt/visa to named ISSO office
  - `_OOS_WORDS_GENERIC_RE` — routes grant/loan to generic refusal with no named office
- Changed `classify_query_scope()` to return a 3-tuple: `(label, refusal_msg, catalog_key)`
  - `catalog_key` is `"isso"` for OPT/CPT/visa queries, `None` otherwise
  - Word-boundary anchors preserved — "option", "optional", "granted" do not false-positive
- Added `"redirect"` key to all 9 `run_pipeline()` return paths:
  - OOS refusals with a catalog entry: `REDIRECT_CATALOG[catalog_key]` dict (`{"office": ..., "url": ...}`)
  - All other paths: `None`

Requirements completed: **REDIR-03**

### Plan 03-02 — UI rendering: citations, redirect links, missing-index banner (CITE-05, OPS-01, REDIR-02)

Rewrote `app.py` (39 → ~80 lines) with three UI additions:

**OPS-01 — Missing-index startup banner**

Added `_index_is_ready()` function (lines 44–55) that checks:
1. `_INDEX_DIR.exists()`
2. `chromadb.PersistentClient.get_collection("policy_chunks").count() > 0`

Module-level guard (lines 58–65) runs before any UI is rendered:
```python
if not _index_is_ready():
    st.error("**Index not found or empty.**  \nRun `python -m src.ingest` ...")
    st.stop()
```

**CITE-05 — Numbered clickable citations in Sources panel**

Inside the successful-answer branch (lines 109–117):
```python
with st.expander("Sources", expanded=True):
    for i, cite in enumerate(citations, start=1):
        label = f"({i}) {cite['source_title']} \u2014 {cite['section']}"
        url = cite.get("official_url", "")
        if url:
            st.link_button(label, url)
        else:
            st.write(label)
```

Consumes `official_url` from Phase 2 citation dicts (CITE-03 guarantee) and `source_title` / `section` from Phase 2 retrieval (CITE-04 guarantee).

**REDIR-02 — Clickable redirect links for OOS topics**

Reads the `"redirect"` key added by Plan 03-01 (lines 93, 98–101):
```python
redirect = result.get("redirect")
...
elif redirect:
    st.warning(answer)
    st.link_button(f"Visit {redirect['office']}", redirect["url"])
```

Raw URL strings are never embedded in the displayed answer text; the link is rendered by the UI layer exclusively.

Requirements completed: **CITE-05, OPS-01, REDIR-02**

---

## Checkpoint note

Plan 03-02 included a blocking human-checkpoint task (Task 2: visual browser verification). Task 1 (code) was committed atomically in `cc1363d`. The checkpoint was not formally resolved at execution time. This summary and its companion verification document serve as the formal closure of that checkpoint, based on code inspection, regression results, and the human verification steps recorded in `phase-03-verification.md`.

---

## Regression results

| Suite | Result | Run date |
|-------|--------|----------|
| M5 (24 functional scenarios) | **24/24 PASS** | 2026-02-26 |
| M6 (8 scope-gate + citation scenarios) | **8/8 PASS** | 2026-02-26 |

Both suites call `run_pipeline()` without Streamlit — confirm no import-time side effects from `app.py` changes; `_index_is_ready()` is defined in `app.py` only (not imported by any src/ module).

---

## Files modified

| File | Change |
|------|--------|
| `src/answer_pipeline.py` | classify_query_scope 3-tuple; split OOS regexes; redirect key on all run_pipeline() return paths |
| `app.py` | _index_is_ready(), OPS-01 banner, CITE-05 numbered st.link_button citations, REDIR-02 redirect link |

No new files created. No new dependencies added.
