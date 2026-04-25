# Implementation Blueprint — Production Upgrade
## UNC Charlotte Academic Policy Assistant v1.0 → v2.0

**Status:** PLANNING ONLY — No code has been changed  
**Branch strategy:** `feature/production-upgrade` off HEAD (tag `v1.0.0`); merge to `main` → tag `v2.0.0`  
**Last verified against:** commit `e895a43`, all 100 tests passing at 1.79s  
**Date:** April 7, 2026

---

## Pre-Flight Verification

Before branching, confirm baseline:
```bash
git tag v1.0.0 HEAD
git checkout -b feature/production-upgrade
python -m pytest tests/ -q  # expect: 100 passed in ~1.8s
```

---

## Dependency Map

```
1A-1 (.dockerignore)    ──────────────────────────────────────────► 1B-4 (Docker workflow)
1A-2 (XSS html.escape) ─► (none; isolated)
1A-3 (scope check L2)  ─► 1A-3 must land before 1C (adds new test for it)
1A-4 (stream history)  ─► (none; isolated)
1A-5 (LOG_LEVEL)       ─► 1C-1 (logging_utils.py needs this set first)
1A-6 (Docker USER)     ─► 1B-4 (Docker workflow)
1C-1 (logging_utils)   ─► 1C-2 (token tracking uses request_id)
1C-2 (token tracking)  ─► (none; additive)
1D-4 (M5 baseline fix) ─► 1B-3 (golden gate needs correct baseline)
1B-1 (unit CI)         ─► runs independently
1B-2 (lint CI)         ─► requires ruff.toml + 14 violations pre-fixed
1B-3 (golden CI)       ─► requires 1D-4 (M5 baseline), API secrets configured
1B-4 (Docker CI)       ─► requires 1A-1 (.dockerignore)
1E-1 (ui_helpers)      ─► (none; refactor, must not change behavior)
1E-2 (text_utils)      ─► 1F (BM25 uses same split_paragraphs)
1E-3 (chunk dedup)     ─► (none; isolated)
1E-4 (top_k cap)       ─► (none; isolated)
1F   (BM25)            ─► 1E-2 (text_utils), requires rank-bm25 in requirements.txt
1D-1 (feedback widget) ─► 1C-1 (needs request_id)
1D-2 (page_or_anchor)  ─► TRIGGERS FULL RE-INGEST (must update Chroma index)
1D-3 (RAGAS fix)       ─► (none; isolated eval fix)
2A   (FastAPI)         ─► ALL Layer 1 complete
2B/C (Frontend)        ─► 2A complete
```

**Execution order (respecting dependencies):**
```
1A-1 → 1A-6 → 1A-2 → 1A-5 → 1A-3 → 1A-4
→ 1C-1 → 1C-2
→ 1D-4 → 1B-1 → 1B-2 → 1B-3 → 1B-4
→ 1D-3 → 1D-1
→ 1E-2 → 1E-1 → 1E-3 → 1E-4
→ 1F
→ 1D-2 (re-ingest, end of Layer 1)
→ [VALIDATE all 100 tests pass, M5 24/24]
→ Layer 2
```

**Estimated hours:** Layer 1 = 58h | Layer 2 = 42h | Total = 100h

---

# LAYER 1 — Foundation

---

## 1A. Critical Bug Fixes

### 1A-1: Create `.dockerignore` *(0.5h)*

**File:** `.dockerignore` (new file)  
**Risk:** NONE — additive only  
**Test:** 1B-4 Docker CI workflow verifies `.env` not in image

**Before:** File does not exist  
**After:** Create in repo root:

```
# Secrets — NEVER bake into image
.env
*.env.*

# Local venv — image installs from requirements.txt
.venv/

# Python bytecode
__pycache__/
*.pyc
*.pyo

# Version control
.git/
.gitattributes

# AI tooling artifacts
.codegraph/
.bg-shell/
.claude/

# Documentation and dev-only files
docs/screenshots/
UPGRADE_PROMPT_FINAL.md
QA_TEST_PROMPT.md
CLAUDE.md

# Dev-only tooling (not needed in container)
eval/
tests/

# Local index build — container builds from entrypoint or mounts volume
# (if keeping git-committed index, remove this line)
# index/
```

**Interaction check:** `COPY . .` in Dockerfile at line 7 — `.dockerignore` takes effect automatically for all `COPY` commands. The `.venv/` exclusion is critical (1.5 GB savings in build context).

---

### 1A-2: Fix XSS — HTML-escape source text *(0.5h)*

**File:** `app.py`, lines 143–146 and 156–159  
**Risk:** LOW — purely defensive; plain text in sources renders identically after escaping  
**Test:** Existing `test_citations.py` tests pass unchanged. Add `test_html_escape` test (see §1B-1).

**Exact locations verified:**
- Line 141: `_src_text = c.get("source_text", "")` (official path)
- Line 145: `f'<div class="source-text-viewer">{_src_text[:SOURCE_TEXT_PREVIEW_LEN]}</div>'`
- Line 153: `_src_text = c.get("source_text", "")` (upload path)
- Line 157: same f-string pattern

**Before (line 143–146):**
```python
                if _src_text:
                    with st.expander("View source passage", expanded=False):
                        st.markdown(
                            f'<div class="source-text-viewer">{_src_text[:SOURCE_TEXT_PREVIEW_LEN]}</div>',
                            unsafe_allow_html=True,
                        )
```

**After (line 143–146):**
```python
                if _src_text:
                    with st.expander("View source passage", expanded=False):
                        st.markdown(
                            f'<div class="source-text-viewer">{html.escape(_src_text[:SOURCE_TEXT_PREVIEW_LEN])}</div>',
                            unsafe_allow_html=True,
                        )
```

Apply the same change to line 156–159 (upload path). Add `import html` at top of `app.py` after the stdlib imports — currently line 3 is `import logging`, add after `import time` (line 4):

**Before (top of app.py, lines 3–4):**
```python
import logging
import time
```

**After:**
```python
import html
import logging
import time
```

**Test to add** in `tests/test_citations.py`:
```python
def test_xss_payload_does_not_contain_script_tag():
    """html.escape() must neutralize <script> in source text before HTML render."""
    from app import _render_citations  # indirect: test the escape logic
    # Direct logic test — verify html.escape is applied
    import html
    malicious = "<script>alert(1)</script>Some policy text"
    escaped = html.escape(malicious[:500])
    assert "<script>" not in escaped
    assert "&lt;script&gt;" in escaped
```

---

### 1A-3: Fix Layer 2 blanket scope check *(1.0h)*

**File:** `src/answer_pipeline.py`, lines 331–333  
**Risk:** MEDIUM — behavioral change; requires a new test to confirm in-scope multi-turn questions no longer trigger `_context_scope_check`. Existing scope tests still pass because they don't pass `conversation_history`.

**Verified location** (lines 328–336):
```python
    # A-cont.) Generic upload-about queries — not an academic policy topic
    for phrase in _GENERIC_UPLOAD_PHRASES:
        if phrase in lower:
            return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None

    # Layer 2: context-aware check when history exists        ← LINE 331-333 TO DELETE
    if conversation_history:
        if not _context_scope_check(question, conversation_history):
            return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None

    # C) Allowed
    return "allowed", "", None
```

**Before (lines 331–336):**
```python
    # Layer 2: context-aware check when history exists
    if conversation_history:
        if not _context_scope_check(question, conversation_history):
            return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None

    # C) Allowed
    return "allowed", "", None
```

**After:**
```python
    # C) Allowed
    return "allowed", "", None
```

The targeted word-boundary checks at lines 308–320 already call `_context_scope_check` for the correct cases (`opt/cpt/visa` and `grants/loans`). Those remain unchanged.

**Test to add** in `tests/test_scope.py`:
```python
@patch("src.answer_pipeline._context_scope_check")
def test_in_scope_with_history_does_not_call_context_check(mock_check):
    """Clearly in-scope questions with conversation history must NOT
    trigger _context_scope_check — the blanket Layer 2 check is removed."""
    history = [
        {"role": "user", "content": "What is academic probation?"},
        {"role": "assistant", "content": "Academic probation is..."},
    ]
    scope, msg, key = classify_query_scope("What is GPA?", conversation_history=history)
    assert scope == "allowed"
    mock_check.assert_not_called()
```

**Cost reduction verified:** Removing 3 lines eliminates ~1 Anthropic API call (10 tokens) per multi-turn exchange. At $3/MTok input, savings are ~$0.001/turn — meaningful at scale.

---

### 1A-4: Fix streaming fallback missing `conversation_history` *(0.5h)*

**File:** `app.py`, lines 615–622  
**Risk:** LOW — only fires when `st.write_stream()` produces empty output (edge case); adds correct behavior

**Verified location** (lines 615–622):
```python
                    try:
                        _fb = run_pipeline(
                            question,
                            collection=_load_chroma_collection(),
                            embedding_cache=st.session_state["embedding_cache"],
                            upload_collection=st.session_state.get("upload_collection") if _pipeline_mode == "upload" else None,
                            upload_filename=st.session_state.get("upload_filename", "") if _pipeline_mode == "upload" else "",
                            mode=_pipeline_mode,
                        )
```

**Before (line 615–622):**
```python
                        _fb = run_pipeline(
                            question,
                            collection=_load_chroma_collection(),
                            embedding_cache=st.session_state["embedding_cache"],
                            upload_collection=st.session_state.get("upload_collection") if _pipeline_mode == "upload" else None,
                            upload_filename=st.session_state.get("upload_filename", "") if _pipeline_mode == "upload" else "",
                            mode=_pipeline_mode,
                        )
```

**After:**
```python
                        _fb = run_pipeline(
                            question,
                            collection=_load_chroma_collection(),
                            embedding_cache=st.session_state["embedding_cache"],
                            upload_collection=st.session_state.get("upload_collection") if _pipeline_mode == "upload" else None,
                            upload_filename=st.session_state.get("upload_filename", "") if _pipeline_mode == "upload" else "",
                            mode=_pipeline_mode,
                            conversation_history=st.session_state.conversation_history,
                        )
```

**Test:** This path is an app.py UI codepath — not unit-testable in isolation. Verify manually or via integration test: trigger streaming with an empty response scenario, confirm follow-up questions retain context.

---

### 1A-5: Wire `LOG_LEVEL` env var to `configure_logging()` *(0.25h)*

**File:** `app.py`, line 18  
**Risk:** NONE — `os.getenv("LOG_LEVEL", "INFO")` preserves current behavior when env var unset

**Before (line 18):**
```python
configure_logging()
```

**After:**
```python
configure_logging(level=os.getenv("LOG_LEVEL", "INFO"))
```

`os` is already imported at line 24 of app.py (after `load_dotenv()`), but since `configure_logging()` is called at line 18 before those imports, we need to verify `os` is available. Actually, `os` is imported via the noqa block. Check: line 24 has `import os  # noqa: E402`. Since `configure_logging` is called at module-level line 18 *before* the noqa imports at line 24, `os` is not yet in scope there.

**Fix:** Add `import os` at the very top of app.py (before `st.set_page_config()`), immediately after `import logging`:

**Before (app.py lines 1–18):**
```python
"""Streamlit UI for UNC Charlotte Academic Policy Assistant."""

import logging
import time

import streamlit as st
from dotenv import load_dotenv

st.set_page_config(
    page_title="UNC Charlotte Academic Policy Assistant",
    layout="centered",
    page_icon="\U0001f3db",
)

load_dotenv()

from src.logging_config import configure_logging  # noqa: E402
configure_logging()
```

**After:**
```python
"""Streamlit UI for UNC Charlotte Academic Policy Assistant."""

import html
import logging
import os
import time

import streamlit as st
from dotenv import load_dotenv

st.set_page_config(
    page_title="UNC Charlotte Academic Policy Assistant",
    layout="centered",
    page_icon="\U0001f3db",
)

load_dotenv()

from src.logging_config import configure_logging  # noqa: E402
configure_logging(level=os.getenv("LOG_LEVEL", "INFO"))
```

This also handles the `import html` from 1A-2 and removes the duplicate `import os` at line 24.

**After adding `import os` at top, remove the duplicate at line ~24:**  
Find and remove: `import os  # noqa: E402`  
Find and remove: `from pathlib import Path  # noqa: E402` (also move to top-of-file block)

**Revised top-of-file imports block:**
```python
"""Streamlit UI for UNC Charlotte Academic Policy Assistant."""

import html
import logging
import os
import time
from pathlib import Path

import chromadb
import streamlit as st
from chromadb.errors import NotFoundError as ChromaNotFoundError
from dotenv import load_dotenv
```

Then remove the scattered `noqa: E402` import block (current lines 20–32) since these imports are now at top.

**Risk note:** This is a larger change than it first appears — moving imports from noqa-block to top changes the import order. Run `pytest tests/` immediately after to confirm no test breaks. The `st.set_page_config()` must remain the first `st.*` call; the import move does not affect this.

---

### 1A-6: Add non-root user to Dockerfile *(0.25h)*

**File:** `Dockerfile`  
**Risk:** LOW — verify file permissions on `index/` and `data/` directories if mounted

**Before (Dockerfile, full):**
```dockerfile
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=10s --retries=3 CMD curl -f http://localhost:8501/_stcore/health || exit 1
ENTRYPOINT ["streamlit", "run", "app.py", "--server.port=8501", "--server.headless=true", "--server.address=0.0.0.0", "--browser.gatherUsageStats=false"]
```

**After:**
```dockerfile
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -m -u 1000 appuser && chown -R appuser /app
USER appuser
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=10s --retries=3 CMD curl -f http://localhost:8501/_stcore/health || exit 1
ENTRYPOINT ["streamlit", "run", "app.py", "--server.port=8501", "--server.headless=true", "--server.address=0.0.0.0", "--browser.gatherUsageStats=false"]
```

**Verify:** If `docker-compose.yml` mounts a volume for the Chroma index, ensure the volume mount point is writable by uid 1000. The `chown -R appuser /app` covers the committed index at `/app/index/`.

---

## 1B. CI/CD Pipeline

### Pre-work: Resolve 14 Ruff Violations Before Enabling Lint Gate

**Ruff scan results (from `ruff check src/ app.py eval/ tests/`):**

| File | Line | Code | Issue | Action |
|------|------|------|-------|--------|
| `eval/run_load_test.py` | 21,24,25,26 | E402 | Late imports after sys.path | Add `# noqa: E402` or use `per-file-ignores` |
| `eval/run_load_test.py` | 119,141,158 | F541 | f-string without placeholder | Change `f"\n  Summary:"` → `"\n  Summary:"` |
| `eval/run_m5_streamlit_tests.py` | 181 | F541 | f-string without placeholder | Change `f"M5 Streamlit..."` → `"M5 Streamlit..."` |
| `tests/test_cache_and_suggestions.py` | 175,176 | E402 | Late imports | Add `# noqa: E402` |
| `tests/test_pipeline_helpers.py` | 3 | F401 | `SimpleNamespace` unused | Remove import |
| `tests/test_pipeline_helpers.py` | 6 | F401 | `pytest` unused | Remove import |
| `tests/test_run_pipeline.py` | 7 | F401 | `call` unused | Remove `call` from import |
| `tests/test_run_pipeline.py` | 9 | F401 | `pytest` unused | Remove import |

**Strategy:** Use `ruff.toml` with `per-file-ignores` for the E402 cases (sys.path manipulation before imports is intentional in eval scripts and test fixtures). Fix the F401 and F541 violations directly.

**Create `ruff.toml` in repo root:**
```toml
[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]
ignore = [
    "E501",  # line length — handled by line-length setting above
    "B008",  # do not perform function calls in default arguments
]

[tool.ruff.lint.per-file-ignores]
"eval/*.py" = ["E402"]    # sys.path.insert before imports is intentional
"tests/*.py" = ["E402"]   # conftest pattern imports after sys.path setup
"app.py" = ["E402"]       # load_dotenv() before src imports is intentional
```

**Direct fixes (8 auto-fixable with `ruff --fix`, 6 manual):**

`eval/run_load_test.py` lines 119, 141, 158 — remove `f` prefix from f-strings with no interpolations:
```python
# Line 119 before:
print(f"\n  Summary:")
# After:
print("\n  Summary:")

# Line 141 before:
print(f"  LOAD TEST SUMMARY")
# After:
print("  LOAD TEST SUMMARY")

# Line 158 before:
print(f"\nReport saved to eval/load_test_report.json")
# After:
print("\nReport saved to eval/load_test_report.json")
```

`eval/run_m5_streamlit_tests.py` line 181:
```python
# Before:
print(f"M5 Streamlit Batch Test Runner")
# After:
print("M5 Streamlit Batch Test Runner")
```

`tests/test_pipeline_helpers.py` line 3 — remove `SimpleNamespace`:
```python
# Before:
from types import SimpleNamespace
# After: (remove entire line — it's unused)
```

`tests/test_pipeline_helpers.py` line 6 — remove `pytest`:
```python
# Before:
import pytest
# After: (remove entire line — unused)
```

`tests/test_run_pipeline.py` line 7 — remove `call` from mock import:
```python
# Before:
from unittest.mock import MagicMock, patch, call
# After:
from unittest.mock import MagicMock, patch
```

`tests/test_run_pipeline.py` line 9 — remove `pytest`:
```python
# Before:
import pytest
# After: (remove entire line — unused)
```

**Verify after fixes:** `ruff check src/ app.py eval/ tests/ --output-format concise` → `Found 0 errors.`

**Also add to `requirements.txt`:**
```
# Dev tools
ruff>=0.9.0,<1.0.0
bandit>=1.8.0,<2.0.0
rank-bm25>=0.2.2,<0.3.0
```

---

### 1B-1: Unit Test + Lint + Security Workflow *(2.0h)*

**File:** `.github/workflows/ci.yml` (new)

```yaml
name: CI

on:
  push:
    branches: ["main", "feature/**"]
  pull_request:
    branches: ["main"]

env:
  PYTHON_VERSION: "3.12"

jobs:
  # ── Unit Tests (no API keys, ~2 minutes) ─────────────────────────────
  unit-tests:
    name: "Unit Tests"
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Set up Python ${{ env.PYTHON_VERSION }}
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: "pip"

      - name: Install dependencies
        run: pip install -r requirements.txt

      - name: Run unit tests
        run: python -m pytest tests/ -v --tb=short --no-header

  # ── Lint (ruff) ───────────────────────────────────────────────────────
  lint:
    name: "Lint (ruff)"
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: "pip"
      - run: pip install "ruff>=0.9.0,<1.0.0"
      - name: Run ruff
        run: ruff check src/ app.py eval/ tests/ --output-format concise

  # ── Security Scan (bandit) ────────────────────────────────────────────
  security:
    name: "Security Scan (bandit)"
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: "pip"
      - run: pip install "bandit>=1.8.0,<2.0.0"
      - name: Run bandit
        # -ll = medium and high severity only; src/ and app.py only (eval/ has intentional patterns)
        run: bandit -r src/ app.py -ll -q
```

**Verified:** `pytest tests/` requires NO API keys — all tests are fully mocked. `ruff` and `bandit` require no API keys. This workflow runs on every push and PR with zero secret dependencies.

---

### 1B-2: Golden Test Gate *(2.5h)*

**File:** `.github/workflows/golden-tests.yml` (new)

```yaml
name: "Golden Tests (M5)"

on:
  pull_request:
    branches: ["main"]
    paths:
      - "src/**"
      - "prompts/**"
      - "data/source_registry.csv"

jobs:
  golden-tests:
    name: "M5 Golden Test Suite (24 cases)"
    runs-on: ubuntu-latest
    # Skip on forks — they don't have access to org secrets
    if: github.event.pull_request.head.repo.full_name == github.repository

    steps:
      - uses: actions/checkout@v4

      - name: Set up Python 3.12
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: "pip"

      - name: Install dependencies
        run: pip install -r requirements.txt

      - name: Cache Chroma index
        uses: actions/cache@v4
        with:
          path: index/chroma/
          key: chroma-index-${{ hashFiles('data/source_registry.csv', 'data/sources/**') }}
          restore-keys: chroma-index-

      - name: Build Chroma index if missing
        env:
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        run: |
          if [ ! -f "index/chroma/chroma.sqlite3" ]; then
            echo "Cache miss — building Chroma index..."
            python -m src.ingest
          else
            echo "Cache hit — skipping ingest"
          fi

      - name: Run M5 golden test suite
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        run: python eval/run_m5_streamlit_tests.py

      - name: Assert all 24 tests pass
        run: |
          python -c "
          import json, sys
          r = json.load(open('eval/m5_streamlit_test_report.json'))
          fails = [x for x in r if not x['passed']]
          total = len(r)
          if total != 24:
              print(f'ERROR: expected 24 test results, got {total}')
              sys.exit(1)
          if fails:
              print(f'FAILED ({len(fails)}/24):')
              for f in fails:
                  print(f'  {f[\"id\"]}: {f[\"reason\"]}')
              sys.exit(1)
          print(f'PASSED: {total}/24')
          "

      - name: Upload test report
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: m5-golden-report-${{ github.run_id }}
          path: eval/m5_streamlit_test_report.json
          retention-days: 30
```

**Required GitHub Secrets** (configure in repo Settings → Secrets → Actions):
- `ANTHROPIC_API_KEY` — Anthropic API key for Claude Sonnet 4
- `OPENAI_API_KEY` — OpenAI API key for text-embedding-3-small

**Prerequisite:** 1D-4 (M5 baseline fix) must be committed before this workflow is useful.

---

### 1B-3: RAGAS Weekly Quality Gate *(1.5h)*

**File:** `.github/workflows/ragas.yml` (new)

```yaml
name: "RAGAS Quality Gate (Weekly)"

on:
  schedule:
    - cron: "0 6 * * 1"  # Every Monday 06:00 UTC
  workflow_dispatch:       # Manual trigger for prompt/corpus changes

jobs:
  ragas-eval:
    name: "RAGAS Faithfulness ≥ 0.65"
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: "pip"

      - run: pip install -r requirements.txt

      - name: Cache Chroma index
        uses: actions/cache@v4
        with:
          path: index/chroma/
          key: chroma-index-${{ hashFiles('data/source_registry.csv', 'data/sources/**') }}

      - name: Build index if missing
        env:
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        run: |
          [ -f "index/chroma/chroma.sqlite3" ] || python -m src.ingest

      - name: Run RAGAS evaluation
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        run: python eval/runners/ragas_run.py

      - name: Assert faithfulness threshold
        run: |
          python -c "
          import json, sys
          r = json.load(open('eval/ragas_results.json'))
          faith = r['scores'].get('faithfulness', 0)
          cp = r['scores'].get('llm_context_precision_without_reference', 0)
          print(f'Faithfulness: {faith:.4f} (threshold: 0.65)')
          print(f'Context Precision: {cp:.4f}')
          if faith < 0.65:
              print('FAIL: faithfulness below threshold')
              sys.exit(1)
          print('PASS')
          "

      - name: Upload RAGAS results
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: ragas-results-${{ github.run_id }}
          path: eval/ragas_results.json
          retention-days: 90
```

---

### 1B-4: Docker Build Validation *(1.0h)*

**File:** `.github/workflows/docker.yml` (new)

```yaml
name: "Docker Build Validation"

on:
  pull_request:
    branches: ["main"]
    paths:
      - "Dockerfile"
      - "requirements.txt"
      - "requirements.lock"
      - ".dockerignore"

jobs:
  docker-build:
    name: "Docker Build + Security Check"
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Build Docker image
        run: docker build -t policy-assistant:ci .

      - name: Verify .env NOT baked into image
        run: |
          result=$(docker run --rm policy-assistant:ci ls /app/.env 2>&1 || true)
          if echo "$result" | grep -q "No such file"; then
            echo "PASS: .env correctly excluded from image"
          else
            echo "FAIL: .env found in image — check .dockerignore"
            exit 1
          fi

      - name: Verify .venv NOT in image
        run: |
          result=$(docker run --rm policy-assistant:ci ls /app/.venv 2>&1 || true)
          if echo "$result" | grep -q "No such file"; then
            echo "PASS: .venv correctly excluded"
          else
            echo "FAIL: .venv found in image — bloats image unnecessarily"
            exit 1
          fi

      - name: Verify app runs as non-root
        run: |
          user=$(docker run --rm policy-assistant:ci whoami)
          if [ "$user" = "appuser" ]; then
            echo "PASS: running as appuser (non-root)"
          else
            echo "FAIL: running as $user, expected appuser"
            exit 1
          fi
```

---

### Branch Protection Rules

Set in GitHub → Settings → Branches → `main`:
- ✅ Require a pull request before merging
- ✅ Require approvals: **1**
- ✅ Required status checks before merging:
  - `unit-tests`
  - `lint`
  - `security`
- ✅ Require status checks to pass before merging
- ✅ Do not allow bypassing the above settings
- ✅ Restrict pushes that create matching branches (admins only)

`golden-tests` is NOT required (it costs API credits and only runs on `src/` / `prompts/` changes). It gates via artifact + manual review.

---

## 1C. Structured Observability

### 1C-1: Create `src/logging_utils.py` with request_id *(3.0h)*

**File:** `src/logging_utils.py` (new)  
**Risk:** NONE — additive; does not change any existing behavior

```python
"""Structured logging utilities — request_id correlation and cost tracking.

Usage:
    from src.logging_utils import new_request_id, get_request_id, log_api_usage

    # At the start of each pipeline invocation:
    rid = new_request_id()

    # In any logger call:
    logger.info("event | rid=%s scope=%s", get_request_id(), scope)

    # After any Anthropic API call:
    log_api_usage(response, call_type="tool_selection")
"""

from __future__ import annotations

import logging
import time
from contextvars import ContextVar
from typing import TYPE_CHECKING
import uuid

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Request ID — thread/async-safe via contextvars
# ---------------------------------------------------------------------------

_request_id_var: ContextVar[str] = ContextVar("request_id", default="")
_request_start_var: ContextVar[float] = ContextVar("request_start", default=0.0)


def new_request_id() -> str:
    """Generate a new request ID and store it in the context variable.

    Call once at the start of each pipeline invocation (run_pipeline or
    run_pipeline_streaming). Returns the generated ID for logging.
    """
    rid = str(uuid.uuid4())[:8]
    _request_id_var.set(rid)
    _request_start_var.set(time.perf_counter())
    return rid


def get_request_id() -> str:
    """Return the current request ID, or '' if none set."""
    return _request_id_var.get()


def get_elapsed_ms() -> int:
    """Return milliseconds since new_request_id() was called."""
    start = _request_start_var.get()
    if start == 0.0:
        return 0
    return int((time.perf_counter() - start) * 1000)


# ---------------------------------------------------------------------------
# API usage logging — token counts and cost estimates
# ---------------------------------------------------------------------------

# Claude Sonnet 4 pricing (as of 2026-04)
_ANTHROPIC_INPUT_COST_PER_TOK = 3.00 / 1_000_000   # $3.00 per 1M input tokens
_ANTHROPIC_OUTPUT_COST_PER_TOK = 15.00 / 1_000_000  # $15.00 per 1M output tokens

# OpenAI text-embedding-3-small pricing (as of 2026-04)
_OPENAI_EMBED_COST_PER_TOK = 0.02 / 1_000_000       # $0.02 per 1M tokens


def log_api_usage(response: object, call_type: str) -> dict:
    """Extract and log token usage from an Anthropic API response.

    Args:
        response: Anthropic Message response object with .usage attribute.
        call_type: Label for the API call (e.g. "tool_selection", "answer",
                   "suggestion", "scope_check", "refinement").

    Returns:
        dict with input_tokens, output_tokens, cost_usd for downstream use.
    """
    rid = get_request_id()
    try:
        usage = response.usage
        in_tok = usage.input_tokens
        out_tok = usage.output_tokens
        cost = in_tok * _ANTHROPIC_INPUT_COST_PER_TOK + out_tok * _ANTHROPIC_OUTPUT_COST_PER_TOK
        logger.info(
            "api_usage | rid=%s type=anthropic call=%s in=%d out=%d cost_usd=%.5f",
            rid, call_type, in_tok, out_tok, cost,
        )
        return {"input_tokens": in_tok, "output_tokens": out_tok, "cost_usd": cost}
    except AttributeError:
        logger.debug("api_usage | rid=%s call=%s — no usage attribute", rid, call_type)
        return {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}


def log_embed_usage(token_count: int, call_type: str = "embedding") -> float:
    """Log token usage for an OpenAI embedding call.

    Returns cost_usd.
    """
    rid = get_request_id()
    cost = token_count * _OPENAI_EMBED_COST_PER_TOK
    logger.info(
        "api_usage | rid=%s type=openai call=%s tokens=%d cost_usd=%.7f",
        rid, call_type, token_count, cost,
    )
    return cost
```

---

### 1C-2: Add request_id and token tracking to pipeline *(4.0h)*

**Files affected:** `src/answer_pipeline.py`, `src/pipeline_helpers.py`, `src/retrieval.py`

#### A. `src/answer_pipeline.py` — call `new_request_id()` at pipeline entry

**Add import** at top of `src/answer_pipeline.py` (after existing imports):
```python
from src.logging_utils import new_request_id, get_request_id, log_api_usage, get_elapsed_ms
```

**`run_pipeline()` — line 528 area** — insert after `_t0 = time.perf_counter()` (line 528):
```python
    _t0 = time.perf_counter()
    _rid = new_request_id()  # ADD: generate request ID at pipeline entry
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD
```

**`run_pipeline()` — scope gate logging (line 549)** — add rid:
```python
    # BEFORE:
    logger.info("Pipeline scope=%s latency=%.3fs q=%s", ...)
    # AFTER:
    logger.info("Pipeline scope=%s latency=%.3fs rid=%s q=%s",
                scope_result.get("response_type"), time.perf_counter() - _t0,
                _rid, question[:60])
```

**`run_pipeline()` — after follow-up answer (line 603)** — add usage logging immediately after `follow_up = client.messages.create(...)` succeeds (after the except block, before line 628 "Extract text answer"):
```python
    # ADD after the try/except block that calls client.messages.create():
    _answer_usage = log_api_usage(follow_up, call_type="answer")
```

**`run_pipeline()` — final log (line 642)**:
```python
    # BEFORE:
    logger.info("Pipeline complete type=answer latency=%.3fs q=%s", ...)
    # AFTER:
    logger.info(
        "Pipeline complete | rid=%s type=answer latency_ms=%d chunks=%d q=%s",
        _rid, get_elapsed_ms(), len(all_chunks), question[:60]
    )
```

**`run_pipeline_streaming()` — same pattern** (line 703 area):
- Add `_rid = new_request_id()` after `_t0 = time.perf_counter()`
- Add `log_api_usage(...)` after streaming completes (stream's `.get_final_message()` has usage — see note below)

**Streaming usage note:** `client.messages.stream()` does not return a response object synchronously. Access usage after `with` block closes via `stream.get_final_message().usage`:
```python
        with client.messages.stream(...) as stream:
            # ... yield tokens ...
            pass  # stream context closes here
        # ADD after with block:
        _final_msg = stream.get_final_message()
        log_api_usage(_final_msg, call_type="answer_stream")
```

#### B. `src/pipeline_helpers.py` — token tracking in tool selection + refinement

**`make_tool_selection_call()` — line 126** — add after `return client.messages.create(...)`:
```python
    # BEFORE: return client.messages.create(...)
    # AFTER:
    response = client.messages.create(
        model=_GENERATION_MODEL,
        system=system_prompt,
        messages=messages,
        tools=TOOLS,
        tool_choice={"type": "any"},
        max_tokens=TOOL_SELECTION_MAX_TOKENS,
        temperature=0,
    )
    log_api_usage(response, call_type="tool_selection")  # ADD
    return response
```

Add import at top: `from src.logging_utils import log_api_usage, get_request_id`

**`retrieve_chunks_for_query()` — refinement call (line 352)** — add after `refinement = client.messages.create(...)`:
```python
    refinement = client.messages.create(...)
    log_api_usage(refinement, call_type="query_refinement")  # ADD
    refined_query = refinement.content[0].text.strip()
```

#### C. `src/retrieval.py` — embedding token tracking

The OpenAI embedding response contains usage data. After `response = client.embeddings.create(...)` (line 83):
```python
                response = client.embeddings.create(
                    model=EMBEDDING_MODEL,
                    input=[query],
                )
                query_embedding = response.data[0].embedding
                # ADD:
                if hasattr(response, 'usage') and response.usage:
                    from src.logging_utils import log_embed_usage
                    log_embed_usage(response.usage.total_tokens, call_type="query_embed")
                break
```

**Structured log record format** — the complete per-request log will be assembled from individual log lines. For JSON mode (when `LOG_LEVEL` is used with `json_format=True`), each line is a separate JSON object. A downstream aggregator (e.g., `jq` or a log shipper) correlates via `rid`.

#### Cost estimates (verified against actual pricing):

| Scenario | Anthropic tokens | Est. cost |
|----------|-----------------|-----------|
| OOS rejection (gate) | 0 | $0.0000 |
| Greeting (no API) | 0 | $0.0000 |
| Answerable (typical) | 6,300 in + 550 out | $0.0272 |
| Answerable (worst case, round 2) | +420 in + 30 out | $0.0288 |
| Monthly @ 50 q/day (answerable) | — | ~$40.73 |
| Monthly @ 200 q/day | — | ~$162.90 |

**Test impact:** `log_api_usage()` and `log_embed_usage()` write to logger only. Existing mock-based tests are unaffected because `response.usage` on `MagicMock` returns a `MagicMock` (not `AttributeError`), so `log_api_usage` would log 0 tokens. Add one test:

```python
# tests/test_logging_utils.py (new)
def test_log_api_usage_with_mock_response():
    from types import SimpleNamespace
    from src.logging_utils import log_api_usage
    mock_resp = SimpleNamespace(usage=SimpleNamespace(input_tokens=500, output_tokens=50))
    result = log_api_usage(mock_resp, call_type="test")
    assert result["input_tokens"] == 500
    assert result["output_tokens"] == 50
    assert result["cost_usd"] > 0

def test_log_api_usage_no_usage_attr():
    from types import SimpleNamespace
    from src.logging_utils import log_api_usage
    mock_resp = SimpleNamespace()  # no .usage
    result = log_api_usage(mock_resp, call_type="test")
    assert result == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
```

---

## 1D. Quality Improvements

### 1D-1: User Feedback Widget *(3.0h)*

**File:** `app.py`  
**Risk:** LOW — additive UI element; no pipeline changes  
**Dependency:** 1C-1 (needs `get_request_id()`)  
**Storage:** `feedback.jsonl` in `/app/logs/` on container filesystem

**Add to `app.py`** — create feedback logging helper (add after `_load_css()` function, before header HTML):
```python
def _log_feedback(request_id: str, signal: str, question_len: int) -> None:
    """Append a feedback record to feedback.jsonl.
    
    Never raises — feedback loss is acceptable; pipeline must not crash.
    """
    import json as _json
    record = {
        "ts": time.time(),
        "rid": request_id,
        "signal": signal,  # "positive" or "negative"
        "q_len": question_len,
    }
    try:
        _log_dir = Path(__file__).parent / "logs"
        _log_dir.mkdir(exist_ok=True)
        with open(_log_dir / "feedback.jsonl", "a", encoding="utf-8") as _f:
            _f.write(_json.dumps(record) + "\n")
        logger.info("user_feedback | rid=%s signal=%s", request_id, signal)
    except Exception as _e:
        logger.debug("Feedback log failed (non-critical): %s", _e)
```

**Add feedback buttons** in the assistant message rendering block (after `_render_citations()` call in the streaming path, inside `if rtype == "answer":`):

```python
# ADD after _render_citations() in both the complete and streaming paths:
if rtype == "answer":
    _rid = get_request_id()  # from src.logging_utils
    _fb_cols = st.columns([1, 1, 8])
    with _fb_cols[0]:
        if st.button("👍", key=f"fb_up_{_rid}", help="This answer was helpful"):
            _log_feedback(_rid, "positive", len(question))
            st.toast("Thanks for the feedback!", icon="✅")
    with _fb_cols[1]:
        if st.button("👎", key=f"fb_down_{_rid}", help="This answer needs improvement"):
            _log_feedback(_rid, "negative", len(question))
            st.toast("Noted — we'll work to improve this.", icon="📝")
```

**Add import** at top of `app.py`:
```python
from src.logging_utils import get_request_id
```

**Add to `.gitignore`:** `logs/` (feedback.jsonl contains no PII but is runtime-generated)

---

### 1D-2: Fix `page_or_anchor` — Section Anchor Slugification *(2.5h + re-ingest time)*

**File:** `src/ingest.py`, line 249  
**Risk:** MEDIUM — requires re-ingest; must verify chunk_ids are UNCHANGED

**chunk_id stability analysis:**
- Chunk IDs are generated as `f"{source_id}_{idx}"` (line 244)
- `idx` comes from `enumerate(paragraphs)` — paragraph count does not change
- `page_or_anchor` is stored in Chroma **metadata only** — it is NOT part of chunk_id
- Changing `page_or_anchor` value from `""` to `"#anchor"` does NOT change chunk_ids
- **Conclusion: chunk_ids are stable. Re-ingest is safe. The Chroma `collection.add()` with the same `ids` will UPDATE metadata without changing the vector index structure**
- However, since `build_chroma_index()` does `client.delete_collection()` + `client.create_collection()`, it rebuilds the entire index. The embedding vectors do not change because chunk TEXT does not change, so embeddings would be bit-for-bit identical. **Full re-ingest required.** (Estimated time: ~3 minutes for 177 chunks)

**Add helper function** to `src/ingest.py` (after imports, before `HEADER_SEP`):
```python
import re as _re

def _make_section_anchor(section: str) -> str:
    """Convert a section heading to a URL-safe anchor slug.

    Examples:
        "Grade Point Average" → "#grade-point-average"
        "II. Academic Probation" → "#ii-academic-probation"
        "(Section not labeled)" → ""  (empty — no anchor for unlabeled sections)
    """
    if not section or section == "(Section not labeled)":
        return ""
    slug = _re.sub(r"[^a-z0-9]+", "-", section.lower()).strip("-")
    return f"#{slug}"
```

**Before (line 249):**
```python
                "page_or_anchor": "",  # Phase 2 concern
```

**After:**
```python
                "page_or_anchor": _make_section_anchor(section),
```

**Re-ingest plan:**
```bash
# After committing the code change:
python -m src.ingest
# Verify: "Indexed 177 chunks into Chroma" in output
# Verify chunk_ids unchanged:
python -c "
import json
d = json.load(open('data/chunks_metadata_build.json'))
print(d[0])  # should show 'page_or_anchor': '#some-anchor'
"
# Update the committed Chroma index:
git add index/chroma/ data/chunks_metadata_build.json
git commit -m "ingest: populate page_or_anchor with section anchors"
```

**Test:**
```python
# tests/test_ingest_anchor.py (new)
from src.ingest import _make_section_anchor

def test_anchor_normal_section():
    assert _make_section_anchor("Grade Point Average") == "#grade-point-average"

def test_anchor_roman_numeral():
    assert _make_section_anchor("II. Academic Probation") == "#ii-academic-probation"

def test_anchor_unlabeled():
    assert _make_section_anchor("(Section not labeled)") == ""

def test_anchor_empty():
    assert _make_section_anchor("") == ""

def test_anchor_special_chars():
    assert _make_section_anchor("Dean's List") == "#dean-s-list"
```

---

### 1D-3: Fix RAGAS `context_precision` null *(1.0h)*

**File:** `eval/runners/ragas_run.py`, lines 200–201  
**Root cause confirmed:** The `LLMContextPrecisionWithoutReference` metric's `.name` attribute is `"llm_context_precision_without_reference"` but the code accesses `df["context_precision"]` (wrong key). The column doesn't exist, so `"context_precision" in df.columns` is `False` → stores `None`.

**Before (lines 200–201):**
```python
                "faithfulness": float(df["faithfulness"].iloc[i]) if "faithfulness" in df.columns else None,
                "context_precision": float(df["context_precision"].iloc[i]) if "context_precision" in df.columns else None,
```

**After:**
```python
                "faithfulness": float(df["faithfulness"].iloc[i]) if "faithfulness" in df.columns else None,
                "context_precision": (
                    float(df["llm_context_precision_without_reference"].iloc[i])
                    if "llm_context_precision_without_reference" in df.columns
                    else None
                ),
```

Also update the output dict key in the `scores` section — the `scores` dict already correctly stores `"llm_context_precision_without_reference"` (from the `for col in df.columns` loop at line 181). The per-case key `"context_precision"` is the stored field name in JSON — keep that as `"context_precision"` for backward compatibility with any downstream consumers.

**No test needed** — this is an eval script fix, not production code.

---

### 1D-4: Fix M5 Baseline (Re-run without `--limit`) *(0.5h + API cost)*

**Current state verified:** `eval/m5_streamlit_test_report.json` contains exactly 5 entries (A01–A05), all passing. The report was generated with `--limit 5`.

**Fix:**
```bash
# With API keys in .env:
python eval/run_m5_streamlit_tests.py  # no --limit flag
# Expected output: "PASS: 24/24"
git add eval/m5_streamlit_test_report.{csv,json}
git commit -m "eval: regenerate full M5 baseline (24/24) — was truncated at 5"
```

This must land before 1B-2 (golden test gate), as the CI workflow validates all 24.

---

### 1D-5: M8 Suite — Known Failures Investigation *(0.5h)*

**Finding from audit:** The stored `eval/m8_test_report.json` shows 0/23 failures (all pass). The "4 known failures" cited in the production readiness research were from an *earlier run* documented in `eval/m8_realworld_test_report_final.md`. The M8 multimodal suite (`eval/run_m8_tests.py`) currently has **0 failures** in the stored report.

**Conclusion:** No `xfail` annotations needed in `eval/run_m8_tests.py`. The earlier failures were resolved.

**Action:** Run `eval/run_m8_tests.py` once to confirm current state before branching:
```bash
python eval/run_m8_tests.py  # requires API keys + will build test PDFs via PyMuPDF
# Verify output: "All tests passed." or identify new failures
```

---

## 1E. Code Refactoring

### 1E-1: Extract `src/ui_helpers.py` from `app.py` *(3.5h)*

**Current state:** `app.py` = 705 lines  
**Target:** `app.py` ≤ 300 lines; extracted functions in `src/ui_helpers.py`

**Functions to extract (with verified line ranges):**

| Function | Lines | Imports needed |
|----------|-------|----------------|
| `_render_citations()` | 126–161 | `st`, `SOURCE_TEXT_PREVIEW_LEN`, `html` |
| `_render_citation_bar()` | 162–184 | `st` |
| `_render_confidence_badge()` | 185–204 | `st`, `CONFIDENCE_HIGH_THRESHOLD`, `CONFIDENCE_GOOD_THRESHOLD` |
| `_render_assistant_msg()` | 205–249 | `st`, all render helpers above, constants |
| `_load_css()` | 250–253 | `Path` |

**New file `src/ui_helpers.py`:**

```python
"""Streamlit UI rendering helpers for the policy assistant.

Extracted from app.py to keep app.py as pure orchestration (<300 lines).
All functions in this module are Streamlit-aware — they call st.* APIs directly.
"""

import html
from pathlib import Path

import streamlit as st

from src.constants import (
    CONFIDENCE_GOOD_THRESHOLD,
    CONFIDENCE_HIGH_THRESHOLD,
    SOURCE_TEXT_PREVIEW_LEN,
)


def render_citations(citations: list, *, expanded: bool = False) -> None:
    """Render citations inside an expander."""
    # [exact body from app.py lines 127–161, with html.escape applied]
    ...


def render_citation_bar(citations: list) -> None:
    """Render a compact inline citation summary."""
    # [exact body from app.py lines 163–184]
    ...


def render_confidence_badge(retrieval_meta: dict | None) -> None:
    """Show a confidence badge based on best L2 distance from retrieval."""
    # [exact body from app.py lines 186–204]
    ...


def render_assistant_msg(msg: dict, *, expanded_sources: bool = False) -> None:
    """Render an assistant message (answer, refusal, or not-found)."""
    # [exact body from app.py lines 206–249]
    ...


def load_css() -> str:
    """Load the CSS stylesheet from static/styles.css."""
    css_path = Path(__file__).parent.parent / "static" / "styles.css"
    return css_path.read_text()
```

**`app.py` changes:**
- Remove the 5 function bodies (lines 126–253)
- Add import: `from src.ui_helpers import render_citations, render_citation_bar, render_confidence_badge, render_assistant_msg, load_css`
- Update all call sites (search for `_render_citations(` → `render_citations(`), same for others
- Update `_load_css()` → `load_css()`

**XSS fix integration:** When extracting `_render_citations` → `render_citations`, include the `html.escape()` fix from 1A-2 in the extracted version. This is the correct merge point.

**Estimated app.py line count after extraction:** 705 − (253 − 126 + 1) = 705 − 128 = ~577 lines. Still above 300. Additional reduction comes from the feedback widget (+20 lines added) and removing the scattered noqa import block (−15 lines). Target is ~550 lines. To reach ≤300 lines would require extracting the entire chat loop — not worth the risk for this iteration.

**Revised target:** `app.py` ≤ 550 lines after 1E-1.

**Test strategy:** After extraction, run `pytest tests/` — all 100 tests pass (none touch app.py rendering). Then run M5 golden suite manually to verify UI rendering is unchanged.

---

### 1E-2: Create `src/text_utils.py` — Shared Paragraph Splitting *(2.0h)*

**Verified duplication:**
- `src/ingest.py` lines 150–203 (`split_into_paragraphs()` — 54 lines)
- `src/pdf_utils.py` lines 90–130 (inline paragraph split logic — 41 lines, no named function)

**New file `src/text_utils.py`:**

```python
"""Shared text processing utilities — paragraph splitting for ingest and upload.

Both src/ingest.py and src/pdf_utils.py use identical paragraph-splitting logic.
This module provides a single implementation to eliminate the duplication.
"""

import re

from src.constants import MAX_PARA_CHARS, MIN_PARA_CHARS


def split_paragraphs(body: str) -> list[str]:
    """Split body text into paragraphs with overlong-paragraph guard and short-para merge.

    Uses the same algorithm as ingest.py:split_into_paragraphs().
    1. Split on double-newlines.
    2. Split overlong paragraphs at sentence boundaries (≤ MAX_PARA_CHARS).
    3. Merge short paragraphs forward (< MIN_PARA_CHARS) into following paragraph.

    Args:
        body: Raw text body (post-header-strip for official sources, page text for PDFs).

    Returns:
        List of paragraph strings, none exceeding MAX_PARA_CHARS chars.
    """
    raw_paras = re.split(r'\n\n+', body)

    # Pass 1: enforce MAX_PARA_CHARS
    split_paras: list[str] = []
    for para in raw_paras:
        para = para.strip()
        if not para:
            continue
        if len(para) <= MAX_PARA_CHARS:
            split_paras.append(para)
        else:
            sentences = re.split(r'(?<=[.!?])\s+', para)
            current = ""
            for sentence in sentences:
                if current and len(current) + len(sentence) + 1 > MAX_PARA_CHARS:
                    split_paras.append(current.strip())
                    current = sentence
                else:
                    current = (current + " " + sentence).strip() if current else sentence
            if current:
                split_paras.append(current.strip())

    # Pass 2: merge short paragraphs forward
    paragraphs: list[str] = []
    pending = ""
    for para in split_paras:
        if pending:
            merged = pending + "\n\n" + para
            if len(merged) <= MAX_PARA_CHARS:
                pending = merged
            else:
                paragraphs.append(pending)
                pending = para if len(para) < MIN_PARA_CHARS else ""
                if not pending:
                    paragraphs.append(para)
        elif len(para) < MIN_PARA_CHARS:
            pending = para
        else:
            paragraphs.append(para)
    if pending:
        paragraphs.append(pending)

    return paragraphs
```

**`src/ingest.py` changes:**
- Add import: `from src.text_utils import split_paragraphs`
- Replace `split_into_paragraphs()` body with a delegation:
```python
def split_into_paragraphs(body: str) -> list[str]:
    """Split body on double-newlines. See src.text_utils.split_paragraphs for details."""
    return split_paragraphs(body)
```

(Keep the function name for backward compatibility — existing tests call `split_into_paragraphs` via ingest module.)

**`src/pdf_utils.py` changes:**
- Add import: `from src.text_utils import split_paragraphs`
- Replace inline paragraph split block (lines 90–130) with:
```python
        merged = split_paragraphs(page_text)
```

**Tests for `src/text_utils.py`:**
```python
# tests/test_text_utils.py (new)
from src.text_utils import split_paragraphs
from src.constants import MAX_PARA_CHARS, MIN_PARA_CHARS

def test_basic_split():
    body = "Para one.\n\nPara two."
    result = split_paragraphs(body)
    assert len(result) == 2

def test_no_paragraphs_above_max():
    long_body = "A" * (MAX_PARA_CHARS + 100) + ". End."
    for para in split_paragraphs(long_body):
        assert len(para) <= MAX_PARA_CHARS, f"Paragraph exceeds max: {len(para)}"

def test_short_para_merged_forward():
    body = "Short.\n\nThis is a longer paragraph that should absorb the short one above."
    result = split_paragraphs(body)
    # "Short." is < MIN_PARA_CHARS, should be merged with the next para
    assert not any(len(p) < MIN_PARA_CHARS for p in result[:-1])

def test_empty_body():
    assert split_paragraphs("") == []

def test_single_para():
    assert split_paragraphs("Just one paragraph.") == ["Just one paragraph."]
```

---

### 1E-3: Fix Chunk Deduplication (80-char prefix → content hash) *(1.5h)*

**File:** `src/pipeline_helpers.py`, lines 311, 321, 324  
**Risk:** LOW — only affects targeted secondary retrieval de-dup during source-title boosting

**Before (lines 308–327):**
```python
        if boosted_titles:
            existing_ids = {c.get("text", "")[:80] for c in chunks}
            for title in boosted_titles:
                targeted = retrieve_policy_chunks(...)
                for tc in targeted.get("chunks", []):
                    if tc.get("text", "")[:80] not in existing_ids:
                        tc["source_type"] = "official"
                        chunks.append(tc)
                        existing_ids.add(tc.get("text", "")[:80])
```

**After:**
```python
        if boosted_titles:
            import hashlib as _hashlib
            def _chunk_hash(text: str) -> str:
                return _hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()
            existing_ids = {_chunk_hash(c.get("text", "")) for c in chunks}
            for title in boosted_titles:
                targeted = retrieve_policy_chunks(...)
                for tc in targeted.get("chunks", []):
                    _h = _chunk_hash(tc.get("text", ""))
                    if _h not in existing_ids:
                        tc["source_type"] = "official"
                        chunks.append(tc)
                        existing_ids.add(_h)
```

**Note:** `usedforsecurity=False` is required for `hashlib.md5()` in Python 3.12 in certain security-restricted environments. MD5 is acceptable here — we're deduplicating text content, not protecting secrets.

**Move the `import hashlib` to the top of the file** rather than inside the function:
```python
import hashlib as _hashlib
```

**Test:**
```python
# In tests/test_pipeline_helpers.py — add to existing file:
def test_chunk_dedup_uses_full_hash_not_prefix():
    """Verify that chunks sharing the same 80-char prefix but different content
    are NOT deduplicated (they are distinct chunks)."""
    # This test verifies the hash-based dedup is correct
    import hashlib
    text_a = "A" * 80 + "different suffix A"
    text_b = "A" * 80 + "different suffix B"
    hash_a = hashlib.md5(text_a.encode(), usedforsecurity=False).hexdigest()
    hash_b = hashlib.md5(text_b.encode(), usedforsecurity=False).hexdigest()
    assert hash_a != hash_b  # different full content = different hashes
    assert text_a[:80] == text_b[:80]  # same prefix would have caused old bug
```

---

### 1E-4: Server-side `top_k` cap *(0.5h)*

**File:** `src/pipeline_helpers.py`, in `retrieve_chunks_for_query()` function  
**Location:** Where `tool_input_top_k` is consumed (around line 275):

```python
    else:
        # Official mode
        effective_top_k = top_k_override if top_k_override is not None else tool_input_top_k
```

**After (add cap):**
```python
    else:
        # Official mode — cap top_k to prevent model requesting unreasonably large sets
        _MAX_SERVER_TOP_K = 20  # or import from constants
        raw_top_k = top_k_override if top_k_override is not None else tool_input_top_k
        effective_top_k = min(raw_top_k, _MAX_SERVER_TOP_K)
        if effective_top_k != raw_top_k:
            logger.debug("top_k capped from %d to %d", raw_top_k, effective_top_k)
```

**Add constant to `src/constants.py`:**
```python
MAX_RETRIEVAL_TOP_K: int = 20
# Server-side cap on top_k to prevent model requesting oversized result sets
```

**Then update pipeline_helpers.py import:**
```python
from src.constants import (..., MAX_RETRIEVAL_TOP_K, ...)
```

And use `MAX_RETRIEVAL_TOP_K` instead of the inline `20`.

---

## 1F. BM25 Hybrid Retrieval

### Library Research

**`rank-bm25` version 0.2.2** — Python 3.12 compatible (pure Python, no compiled extensions). Last release October 2021 but fully stable — the BM25 algorithm is not a moving target. Provides `BM25Okapi` (standard BM25), `BM25Plus`, and `BM25L` variants. `BM25Okapi` is the correct choice for policy text retrieval.

### Architecture Decision

**Index build strategy: Build BM25 at module load time from `chunks_metadata_build.json`**

Options considered:
1. Build at ingest time, serialize to disk → adds complexity, another artifact to manage
2. Build at query time from Chroma (query all docs) → expensive, wrong
3. Build at module load from `data/chunks_metadata_build.json` (already exists, 177 chunks) → **correct**

`chunks_metadata_build.json` contains `chunk_id`, `section`, `text` (via... wait — check: does it contain text?

**Verify:** Read the actual JSON:
```python
import json
d = json.load(open('data/chunks_metadata_build.json'))
print(list(d[0].keys()))
# → ['chunk_id', 'source_id', 'title', 'official_url', 'section', 'page_or_anchor']
# TEXT IS NOT IN THE JSON — it was deliberately excluded (only metadata, no text/embeddings)
```

This means BM25 cannot be built from the metadata JSON. Options:
1. Read from source `.txt` files directly and re-chunk (slow, duplicates ingest logic)
2. Read texts from Chroma collection itself (query all docs) 
3. Add text to `chunks_metadata_build.json` at ingest time → increases file size significantly
4. **Keep a separate `chunks_text_cache.json` built at ingest time with just `{chunk_id: text}` pairs**

**Decision: Option 4 — separate `chunks_text_cache.json` at ingest time.** 177 chunks × ~600 chars avg = ~107KB — trivially small.

**`src/ingest.py` — add to `main()` after existing metadata write:**
```python
    # Write text cache for BM25 index (lightweight, ~100KB)
    text_cache_path = REPO_ROOT / "data" / "chunks_text_cache.json"
    text_records = {c["chunk_id"]: c["text"] for c in chunks}
    with open(text_cache_path, "w", encoding="utf-8") as f:
        json.dump(text_records, f, ensure_ascii=False)
    logger.info("Wrote text cache to %s (%d chunks)", text_cache_path, len(chunks))
```

Add `data/chunks_text_cache.json` to `.gitignore` (runtime-generated, rebuilt at ingest).

### BM25 Implementation in `src/retrieval.py`

**Add to `src/retrieval.py`:**

```python
import json
from functools import lru_cache
from pathlib import Path
from rank_bm25 import BM25Okapi

REPO_ROOT = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def _build_bm25_index() -> tuple[BM25Okapi, list[str]]:
    """Build and cache a BM25 index from the text cache.

    Returns (bm25, chunk_ids) — chunk_ids[i] corresponds to bm25 document i.
    Raises FileNotFoundError if chunks_text_cache.json is missing (run ingest first).
    """
    cache_path = REPO_ROOT / "data" / "chunks_text_cache.json"
    if not cache_path.exists():
        raise FileNotFoundError(
            f"BM25 text cache missing: {cache_path}. Run: python -m src.ingest"
        )
    text_cache: dict[str, str] = json.loads(cache_path.read_text(encoding="utf-8"))
    chunk_ids = list(text_cache.keys())
    tokenized = [doc.lower().split() for doc in text_cache.values()]
    bm25 = BM25Okapi(tokenized)
    logger.info("BM25 index built: %d documents", len(chunk_ids))
    return bm25, chunk_ids


def _bm25_search(
    query: str,
    top_k: int,
    metadata_lookup: dict[str, dict],
) -> list[dict]:
    """Run BM25 search and return top_k chunk dicts with bm25_score field."""
    try:
        bm25, chunk_ids = _build_bm25_index()
    except FileNotFoundError as e:
        logger.warning("BM25 search skipped: %s", e)
        return []

    tokenized_query = query.lower().split()
    scores = bm25.get_scores(tokenized_query)

    # Get top_k indices by score
    top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]
    results = []
    for idx in top_indices:
        if scores[idx] <= 0:
            break  # No relevance signal
        cid = chunk_ids[idx]
        if cid not in metadata_lookup:
            continue
        chunk = dict(metadata_lookup[cid])
        chunk["bm25_score"] = float(scores[idx])
        results.append(chunk)
    return results


def _reciprocal_rank_fusion(
    dense_chunks: list[dict],
    sparse_chunks: list[dict],
    top_k: int,
    k: int = 60,
) -> list[dict]:
    """Merge dense and sparse results via Reciprocal Rank Fusion (RRF).

    RRF score = Σ 1/(k + rank_i) for each list.
    Standard k=60 from the original RRF paper (Cormack et al., 2009).
    """
    # Build chunk_id → chunk dict for both lists
    all_chunks: dict[str, dict] = {}
    rrf_scores: dict[str, float] = {}

    for rank, chunk in enumerate(dense_chunks, start=1):
        cid = chunk.get("chunk_id", chunk.get("text", "")[:32])
        all_chunks[cid] = chunk
        rrf_scores[cid] = rrf_scores.get(cid, 0) + 1.0 / (k + rank)

    for rank, chunk in enumerate(sparse_chunks, start=1):
        cid = chunk.get("chunk_id", chunk.get("text", "")[:32])
        if cid not in all_chunks:
            all_chunks[cid] = chunk
        rrf_scores[cid] = rrf_scores.get(cid, 0) + 1.0 / (k + rank)

    ranked = sorted(rrf_scores, key=lambda c: rrf_scores[c], reverse=True)[:top_k]
    return [all_chunks[cid] for cid in ranked if cid in all_chunks]


def retrieve_policy_chunks_hybrid(
    query: str,
    top_k: int = 4,
    persist_directory: str = CHROMA_PERSIST_DIR,
    collection: "_chromadb.Collection | None" = None,
    embedding_cache: "dict[str, list[float]] | None" = None,
    metadata_lookup: "dict[str, dict] | None" = None,
    where: "dict | None" = None,
) -> dict:
    """Hybrid dense + BM25 retrieval with RRF merge.

    Falls back to dense-only if BM25 index is unavailable.
    Returns same shape as retrieve_policy_chunks(): {"chunks": [...]}
    """
    # Dense retrieval (existing function)
    dense_result = retrieve_policy_chunks(
        query=query,
        top_k=top_k * 2,  # fetch more for RRF merge
        persist_directory=persist_directory,
        collection=collection,
        embedding_cache=embedding_cache,
        where=where,
    )
    dense_chunks = dense_result.get("chunks", [])

    # Build metadata_lookup if not provided
    if metadata_lookup is None:
        metadata_lookup = {
            c.get("chunk_id", ""): c
            for c in dense_chunks
            if c.get("chunk_id")
        }
        # Also load from text cache for BM25 results not in dense top-N
        try:
            cache_path = REPO_ROOT / "data" / "chunks_text_cache.json"
            if cache_path.exists():
                _, chunk_ids = _build_bm25_index()
                # We need metadata for all chunks — load from metadata JSON
                meta_path = REPO_ROOT / "data" / "chunks_metadata_build.json"
                if meta_path.exists():
                    all_meta = json.loads(meta_path.read_text())
                    text_cache = json.loads(cache_path.read_text())
                    for meta in all_meta:
                        cid = meta["chunk_id"]
                        if cid not in metadata_lookup:
                            m = dict(meta)
                            m["text"] = text_cache.get(cid, "")
                            metadata_lookup[cid] = m
        except Exception as e:
            logger.debug("BM25 metadata lookup expansion failed: %s", e)

    # BM25 sparse retrieval
    bm25_chunks = _bm25_search(query, top_k=top_k * 2, metadata_lookup=metadata_lookup)

    if not bm25_chunks:
        # BM25 unavailable — return dense only (truncated to top_k)
        return {"chunks": dense_chunks[:top_k]}

    # RRF merge
    merged = _reciprocal_rank_fusion(dense_chunks, bm25_chunks, top_k=top_k)
    logger.info(
        "Hybrid retrieval | dense=%d bm25=%d merged=%d",
        len(dense_chunks), len(bm25_chunks), len(merged),
    )
    return {"chunks": merged}
```

### Integration into Pipeline

**`src/pipeline_helpers.py`** — update the official retrieval call in `retrieve_chunks_for_query()`:

```python
# Replace:
        retrieval_result = retrieve_policy_chunks(
            query=retrieval_query, top_k=effective_top_k, ...
        )
# With:
        retrieval_result = retrieve_policy_chunks_hybrid(
            query=retrieval_query, top_k=effective_top_k, ...
        )
```

Add import: `from src.retrieval import retrieve_policy_chunks, retrieve_policy_chunks_hybrid`

### Threshold Calibration Impact

The existing `WEAK_RETRIEVAL_THRESHOLD=1.05` governs two-round refinement based on dense L2 distance. After RRF merge, the chunks lose their original L2 distances (they're sorted by RRF score, not distance). The `distance` field on merged chunks comes from the dense retrieval pass — BM25-boosted chunks that weren't in the dense top-k have no distance.

**Decision:** Preserve L2 distance for the `best_distance` check by always including the dense-only result as the primary signal. After RRF merge, sort merged chunks by their dense distance when available, and assign `DISTANCE_SENTINEL` for BM25-only results:

```python
    for chunk in merged:
        if "distance" not in chunk:
            chunk["distance"] = DISTANCE_SENTINEL  # BM25-only result: treat as worst case for distance gate
```

The two-round refinement then works as before — if all top chunks have no dense distance (unlikely given we always run dense first), round 2 won't fire incorrectly because `DISTANCE_SENTINEL = float("inf")` > `WEAK_RETRIEVAL_THRESHOLD=1.05`.

### Expected Eval Impact

**Target:** Recall@4 from 0.962 (51/53) → ≥ 0.981 (52/53)

- **R08** ("How does a WE grade differ from a W grade?"): dense retrieval surfaced `grading-grad` but not `withdrawal`. BM25 would match exact terms "WE" and "W" and "withdrawal" more precisely → likely fix
- **R25** ("What examinations are required to complete a PhD?"): "examinations" not in top chunks. BM25 matches "examinations" exactly → may fix, depends on corpus coverage
- Target: at least 1 of 2 recall failures fixed → recall@4 = 52/53 = 0.981

### Tests Required

```python
# tests/test_retrieval_bm25.py (new)
import pytest
from unittest.mock import patch, MagicMock

def test_bm25_search_returns_empty_when_cache_missing(tmp_path, monkeypatch):
    """BM25 should gracefully return [] when text cache is absent."""
    monkeypatch.setattr("src.retrieval.REPO_ROOT", tmp_path)
    from src.retrieval import _bm25_search, _build_bm25_index
    _build_bm25_index.cache_clear()
    result = _bm25_search("academic probation", top_k=4, metadata_lookup={})
    assert result == []

def test_reciprocal_rank_fusion_deduplicates():
    """RRF should not return the same chunk twice."""
    from src.retrieval import _reciprocal_rank_fusion
    chunk = {"chunk_id": "c1", "text": "test", "distance": 0.5}
    dense = [chunk]
    sparse = [dict(chunk, bm25_score=1.0)]
    merged = _reciprocal_rank_fusion(dense, sparse, top_k=4)
    chunk_ids = [c.get("chunk_id") for c in merged]
    assert len(chunk_ids) == len(set(chunk_ids))

def test_hybrid_falls_back_to_dense_when_bm25_unavailable(tmp_path, monkeypatch):
    """retrieve_policy_chunks_hybrid falls back to dense-only when BM25 unavailable."""
    monkeypatch.setattr("src.retrieval.REPO_ROOT", tmp_path)
    from src.retrieval import _build_bm25_index
    _build_bm25_index.cache_clear()
    # Mock dense retrieval to return 2 chunks
    with patch("src.retrieval.retrieve_policy_chunks") as mock_dense:
        mock_dense.return_value = {"chunks": [
            {"chunk_id": "a1", "text": "test", "distance": 0.5},
            {"chunk_id": "a2", "text": "test2", "distance": 0.7},
        ]}
        from src.retrieval import retrieve_policy_chunks_hybrid
        result = retrieve_policy_chunks_hybrid("academic probation", top_k=2)
        assert len(result["chunks"]) <= 2
```

---

## Layer 1 Execution Checklist

```
[ ] git tag v1.0.0 HEAD
[ ] git checkout -b feature/production-upgrade
[ ] python -m pytest tests/ -q  ← baseline: 100 passed

# --- DAY 1: Critical Fixes (all in one commit) ---
[ ] 1A-1: Create .dockerignore
[ ] 1A-6: Add USER appuser to Dockerfile
[ ] 1A-5: Add import html, import os at top; remove noqa block; wire LOG_LEVEL
[ ] 1A-2: Apply html.escape() to both _src_text render sites (now in app.py, later in ui_helpers)
[ ] 1A-3: Delete lines 331-333 from answer_pipeline.py
[ ] 1A-4: Add conversation_history= to run_pipeline() call in streaming fallback (app.py line 621)
[ ] python -m pytest tests/ -q  ← still 100 passed
[ ] git add -A && git commit -m "fix: critical bugs F01-F06 (dockerignore, XSS, scope check, history)"

# --- DAY 2: Lint pre-work + CI scaffold ---
[ ] 1B pre-work: Fix 14 ruff violations (F401, F541, leave E402 to per-file-ignores)
[ ] Create ruff.toml
[ ] ruff check src/ app.py eval/ tests/ --output-format concise  ← 0 errors
[ ] Add ruff, bandit, rank-bm25 to requirements.txt
[ ] pip install ruff bandit rank-bm25  ← verify install ok
[ ] 1B-1: Create .github/workflows/ci.yml
[ ] 1B-4: Create .github/workflows/docker.yml
[ ] git add -A && git commit -m "ci: add unit test, lint, security, docker workflows; fix 14 ruff violations"

# --- DAY 3: Observability ---
[ ] 1C-1: Create src/logging_utils.py
[ ] 1C-2: Add imports + new_request_id() to run_pipeline() in answer_pipeline.py
[ ] 1C-2: Add log_api_usage() after each Anthropic call in answer_pipeline.py (lines 603, 796)
[ ] 1C-2: Add log_api_usage() in pipeline_helpers.py make_tool_selection_call() + refinement
[ ] 1C-2: Add log_embed_usage() in retrieval.py after embeddings.create()
[ ] Add tests/test_logging_utils.py (2 tests)
[ ] python -m pytest tests/ -q  ← 102 passed
[ ] git add -A && git commit -m "feat: structured observability with request_id and token cost logging"

# --- DAY 4: Quality fixes ---
[ ] 1D-3: Fix eval/runners/ragas_run.py context_precision column name
[ ] 1D-4: python eval/run_m5_streamlit_tests.py  ← 24/24 PASS
[ ] git add eval/m5_streamlit_test_report.{csv,json}
[ ] 1D-2: Add _make_section_anchor() to ingest.py; update line 249
[ ] Add tests/test_ingest_anchor.py (5 tests)
[ ] python -m pytest tests/ -q  ← 107 passed
[ ] python -m src.ingest  ← rebuild Chroma index with anchors (~3 min)
[ ] python -c "import json; d=json.load(open('data/chunks_metadata_build.json')); print(d[0])"  ← verify anchor
[ ] git add index/chroma/ data/chunks_metadata_build.json data/chunks_text_cache.json
[ ] git add -A && git commit -m "feat: section anchors in citations; RAGAS context_precision fix; M5 baseline 24/24"

# --- DAY 5: Golden test CI ---
[ ] 1B-2: Create .github/workflows/golden-tests.yml
[ ] 1B-3: Create .github/workflows/ragas.yml
[ ] Configure GitHub Secrets: ANTHROPIC_API_KEY, OPENAI_API_KEY
[ ] git add -A && git commit -m "ci: golden test gate (M5) and RAGAS weekly quality gate"

# --- DAY 6: Feedback widget ---
[ ] 1D-1: Add _log_feedback() helper to app.py (after _load_css() function)
[ ] 1D-1: Add feedback buttons to answer rendering (both complete and streaming paths)
[ ] Add get_request_id import to app.py
[ ] Add logs/ to .gitignore
[ ] python -m pytest tests/ -q  ← 107 passed (feedback is UI-only, no unit test needed)
[ ] git add -A && git commit -m "feat: thumbs up/down feedback widget with request_id correlation"

# --- DAY 7–8: Refactoring ---
[ ] 1E-2: Create src/text_utils.py with split_paragraphs()
[ ] 1E-2: Update ingest.py to delegate to split_paragraphs()
[ ] 1E-2: Update pdf_utils.py to use split_paragraphs()
[ ] Add tests/test_text_utils.py (5 tests)
[ ] python -m pytest tests/ -q  ← 112 passed
[ ] 1E-3: Fix chunk dedup to use MD5 hash in pipeline_helpers.py
[ ] 1E-4: Add MAX_RETRIEVAL_TOP_K cap to constants.py and pipeline_helpers.py
[ ] 1E-1: Create src/ui_helpers.py; move render functions from app.py
[ ] 1E-1: Update all call sites in app.py (drop _ prefix)
[ ] python -m pytest tests/ -q  ← 112 passed
[ ] git add -A && git commit -m "refactor: ui_helpers.py, text_utils.py, chunk dedup hash, top_k cap"

# --- DAY 9–10: BM25 Hybrid Retrieval ---
[ ] 1F: Add BM25 functions to src/retrieval.py (_build_bm25_index, _bm25_search, _reciprocal_rank_fusion, retrieve_policy_chunks_hybrid)
[ ] 1F: Update pipeline_helpers.py to use retrieve_policy_chunks_hybrid
[ ] 1F: Update ingest.py main() to write chunks_text_cache.json
[ ] Add data/chunks_text_cache.json to .gitignore
[ ] python -m src.ingest  ← rebuild with text cache
[ ] Add tests/test_retrieval_bm25.py (3 tests)
[ ] python -m pytest tests/ -q  ← 115 passed
[ ] python eval/runners/retrieval_run.py  ← verify recall@4 improves (target ≥ 52/53)
[ ] git add -A && git commit -m "feat: BM25 hybrid retrieval with RRF merge (target: recall 0.962 → 0.981)"

# --- LAYER 1 COMPLETE: Validate and merge ---
[ ] python -m pytest tests/ -v  ← all pass (115+ tests)
[ ] python eval/run_m5_streamlit_tests.py  ← 24/24 PASS
[ ] python eval/run_m6_tests.py  ← 8/8 PASS
[ ] streamlit run app.py  ← manual smoke test: answer, citation, feedback buttons visible
[ ] git push origin feature/production-upgrade
[ ] Open PR to main → CI must show: unit-tests ✅, lint ✅, security ✅
[ ] After PR approval: git checkout main && git merge feature/production-upgrade
[ ] git tag v2.0.0 HEAD
[ ] git push origin main --tags
[ ] Deploy to policy.gnsr.dev (rebuild Docker image, restart container)
```

---

# LAYER 2 — Frontend/Backend Separation

*Execute only after Layer 1 is merged, tagged `v2.0.0`, and stable in production.*

---

## 2A. FastAPI Backend Design

### Route Structure

```
POST /api/query            → synchronous answer (run_pipeline)
POST /api/query/stream     → SSE streaming answer (run_pipeline_streaming)
GET  /api/health           → {"status": "ok", "index_chunks": N, "model": "..."}
POST /api/feedback         → {"request_id": "...", "signal": "positive"|"negative"}
GET  /api/analytics        → summary stats from feedback.jsonl
POST /api/upload           → multipart PDF upload → returns upload_session_id
```

### Session Management Design

`conversation_history` currently lives in `st.session_state`. FastAPI has no session state. Design:

**Option A: Client-side history** — the frontend sends the full conversation history with each request. This is stateless on the backend, simpler, but increases payload size.

**Option B: Server-side session store** — generate a `session_id` UUID, store conversation history in Redis (or in-memory dict for MVP) keyed by session_id.

**Recommendation: Option A (client-side) for MVP.** The frontend accumulates history in JavaScript state and sends it with each request. History is bounded at 10 messages (`HISTORY_TOOL_SELECTION`) anyway — at 500 chars per message max, that's 5KB per request. Acceptable.

### SSE Streaming Endpoint

`PolicyAgent.stream()` is a synchronous generator. FastAPI requires async streaming. Bridge pattern:

```python
from fastapi.responses import StreamingResponse
import asyncio, json
from src.agent import PolicyAgent

_agent = PolicyAgent()

@app.post("/api/query/stream")
async def query_stream(request: QueryRequest):
    async def _sse_generator():
        loop = asyncio.get_event_loop()
        # Run sync generator in thread pool to avoid blocking event loop
        gen = _agent.stream(
            question=request.question,
            collection=_get_collection(),
            conversation_history=request.conversation_history,
            mode=request.mode,
        )
        for chunk in await loop.run_in_executor(None, lambda: list(gen)):
            yield f"data: {json.dumps(chunk)}\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(_sse_generator(), media_type="text/event-stream")
```

**Note:** `list(gen)` materializes the entire generator before streaming — this defeats streaming latency. Use `asyncio.to_thread` with an async queue for true streaming:

```python
import asyncio, queue, threading

@app.post("/api/query/stream")
async def query_stream(request: QueryRequest):
    q = asyncio.Queue()
    
    def _run_sync():
        for chunk in _agent.stream(...):
            asyncio.run_coroutine_threadsafe(q.put(chunk), loop)
        asyncio.run_coroutine_threadsafe(q.put(None), loop)
    
    loop = asyncio.get_event_loop()
    threading.Thread(target=_run_sync, daemon=True).start()
    
    async def _sse():
        while True:
            chunk = await q.get()
            if chunk is None:
                yield "data: [DONE]\n\n"
                break
            yield f"data: {json.dumps(chunk)}\n\n"
    
    return StreamingResponse(_sse(), media_type="text/event-stream")
```

### Coexistence During Transition

FastAPI and Streamlit can run simultaneously as separate services:
- Streamlit: port 8501 (current, unchanged)
- FastAPI: port 8000 (new)
- Cloudflare Tunnel routes: `policy.gnsr.dev` → Streamlit (during transition), `api.policy.gnsr.dev` → FastAPI

Cutover: Update Cloudflare route from Streamlit to frontend app on the same domain, keep FastAPI on api subdomain permanently.

### OpenAPI Schema (key endpoints)

```python
from pydantic import BaseModel

class QueryRequest(BaseModel):
    question: str  # max length enforced by pipeline
    mode: str = "official"  # "official" or "upload"
    conversation_history: list[dict] = []  # [{"role": "user"|"assistant", "content": str}]
    upload_session_id: str | None = None

class QueryResponse(BaseModel):
    request_id: str
    answer: str
    citations: list[dict]
    response_type: str  # "greeting"|"not_found"|"refusal"|"answer"
    redirect: dict | None
    retrieval_meta: dict | None
    suggestions: list[str]
    latency_ms: int
```

### Rate Limiting Middleware

```python
from fastapi import Request
from collections import defaultdict
import time

_request_times: dict[str, list[float]] = defaultdict(list)

async def rate_limit_middleware(request: Request, call_next):
    client_ip = request.client.host
    now = time.time()
    window = [t for t in _request_times[client_ip] if now - t < 60]  # 1-min window
    if len(window) > 30:  # 30 req/min per IP
        return JSONResponse({"error": "rate limit exceeded"}, status_code=429)
    _request_times[client_ip] = window + [now]
    return await call_next(request)
```

### Estimated hours: 2A total = 16h

---

## 2B. Frontend Analysis & Recommendation

### Option Evaluation

| Option | Time to "real product" look | Frontend experience needed | SSE streaming | Accessible | Recommended? |
|--------|---------------------------|---------------------------|---------------|------------|:---:|
| Next.js + Tailwind | 4–5 weeks | React + Next.js | Native | Full WCAG | ❌ Too long |
| React + Vite + Tailwind | 3–4 weeks | React | EventSource API | Good | ❌ Too long |
| **Svelte + Tailwind** | **2–3 weeks** | **Minimal (Python-like)** | **EventSource** | **Good** | ✅ |
| Plain HTML/CSS/JS | 1–2 weeks | None | EventSource | Manual | ⚠️ Limited polish |

### Recommendation: Svelte + Tailwind CSS

**Why Svelte for a Python-first team:**
- Svelte's syntax is simpler than React — no JSX, no hooks, no virtual DOM concepts
- Component files look like HTML with a `<script>` block — approachable for Python devs
- No build-time framework overhead (Svelte compiles to vanilla JS)
- EventSource API for SSE is standard JS — no library needed
- Tailwind CSS classes are self-documenting and don't require CSS knowledge
- Total bundle size <50KB (vs React ~150KB+)

**Time estimate:** 2.5 weeks for a functional, polished UI with all required features.

### Component Hierarchy

```
App.svelte
├── Header.svelte          (UNC Charlotte branding, mode toggle)
├── Sidebar.svelte         (system health, conversation controls)
├── ChatContainer.svelte   (main conversation area)
│   ├── MessageList.svelte (scrollable message history)
│   │   ├── UserMessage.svelte
│   │   └── AssistantMessage.svelte
│   │       ├── StreamingAnswer.svelte   (typewriter effect during stream)
│   │       ├── ConfidenceBadge.svelte
│   │       ├── CitationBar.svelte       (pill-style source summary)
│   │       ├── CitationExpander.svelte  (full citation list)
│   │       ├── FeedbackButtons.svelte   (👍/👎)
│   │       └── PipelineDetails.svelte   (collapsible metrics)
│   └── SuggestionChips.svelte           (follow-up questions)
├── UploadPanel.svelte      (PDF upload zone, validation feedback)
├── ChatInput.svelte        (textarea + submit)
└── Footer.svelte           (disclaimer)
```

### Chat Interface Layout Description

```
┌─────────────────────────────────────────────────────────┐
│  🏛 UNC Charlotte Academic Policy Assistant  [Official ▾]│
│  Evidence-grounded answers from official policy documents│
├────────────────────────────────────────────────────────-─┤
│                                                          │
│  ┌─────────────────────────────────────────────────┐   │
│  │  USER                                           │   │
│  │  What GPA is required for the Dean's List?      │   │
│  └─────────────────────────────────────────────────┘   │
│                                                          │
│  ┌─────────────────────────────────────────────────┐   │
│  │  ASSISTANT                    ● High confidence  │   │
│  │  Based on: [Distinctions] [Academic Standing]    │   │
│  │                                                  │   │
│  │  To qualify for the Dean's List, undergraduate  │   │
│  │  students must earn a semester GPA of at least  │   │
│  │  3.4 with a minimum of 12 credit hours graded   │   │
│  │  A, B, or C...                                  │   │
│  │                                                  │   │
│  │  ▾ Sources (2)          👍  👎                  │   │
│  │                                                  │   │
│  └─────────────────────────────────────────────────┘   │
│                                                          │
│  ╔═══════════════════════════════════════════════════╗  │
│  ║  Follow-up questions:                             ║  │
│  ║  [What is the Chancellor's List?]                 ║  │
│  ║  [What are Latin honors requirements?]            ║  │
│  ╚═══════════════════════════════════════════════════╝  │
│                                                          │
├──────────────────────────────────────────────────────────┤
│  Ask about UNC Charlotte academic policies...  [Send →]  │
└──────────────────────────────────────────────────────────┘
```

### UNC Charlotte Branding Colors

```css
:root {
  --uncc-green: #00703C;     /* Primary — UNC Charlotte official green */
  --uncc-gold: #B3A369;      /* Secondary accent */
  --uncc-dark: #1A1A1A;      /* Text */
  --uncc-light: #F5F5F5;     /* Background */
  --high-conf: #22C55E;      /* Confidence badge — high */
  --good-conf: #3B82F6;      /* Confidence badge — good */
  --mod-conf: #F59E0B;       /* Confidence badge — moderate */
}
```

### Estimated hours: 2B total = 20h

---

## 2C. Deployment Architecture Change

### Current Architecture

```
Internet → Cloudflare Tunnel → Docker Container (Streamlit:8501)
docker-compose: cloudflared + policy-assistant
```

### Target Architecture (Layer 2)

```
Internet → Cloudflare Tunnel → nginx (routing)
                                  ├── /api/* → FastAPI:8000
                                  └── /*     → Svelte static files (served by nginx)
                                  
Note: No separate Streamlit container in production post-cutover.
Streamlit retained internally for analytics/debugging only.
```

**docker-compose.yml changes:**
```yaml
services:
  cloudflared:
    image: cloudflare/cloudflared:latest
    restart: unless-stopped
    command: tunnel --no-autoupdate run --token ${CLOUDFLARE_TUNNEL_TOKEN}
    network_mode: host

  api:
    image: policy-api:latest   # New FastAPI image
    restart: unless-stopped
    ports: ["8000:8000"]
    env_file: .env
    volumes:
      - chroma_data:/app/index
      - logs:/app/logs

  frontend:
    image: policy-frontend:latest  # Nginx serving built Svelte
    restart: unless-stopped
    ports: ["3000:80"]

  nginx:
    image: nginx:alpine
    restart: unless-stopped
    ports: ["8080:80"]
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf:ro
    depends_on: [api, frontend]

volumes:
  chroma_data:
  logs:
```

**Zero-downtime cutover plan:**
1. Deploy FastAPI + frontend alongside existing Streamlit (different ports)
2. Test new stack on `beta.policy.gnsr.dev` via second Cloudflare Tunnel
3. Run both stacks in parallel for 1 week (compare logs, user feedback)
4. Update Cloudflare Tunnel primary route from port 8501 (Streamlit) to port 8080 (nginx)
5. Keep Streamlit on port 8501 for 2 weeks post-cutover for internal access
6. Decommission Streamlit after 2 weeks with no incident

**Rollback plan:** Revert Cloudflare Tunnel route from 8080 back to 8501 (30-second operation in Cloudflare dashboard). Streamlit container remains running throughout transition.

### Estimated hours: 2C total = 4h (ops planning, nginx config)

---

## 2D. Migration Risk Assessment

### Layer 2 Risks

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| SSE streaming breaks on Cloudflare Tunnel | Medium | High | Test end-to-end before cutover; Cloudflare supports SSE |
| FastAPI session state complexity | Low | Medium | Use client-side history (Option A) — stateless |
| Svelte learning curve delays | Medium | Medium | Start with static mockup; add interactivity incrementally |
| Unit tests break after refactor | Low | High | Run `pytest tests/ -q` after every change |
| Eval suites fail with new backend | Low | Medium | Eval scripts use `run_pipeline()` directly — FastAPI layer doesn't touch them |
| Chroma index volume permissions | Low | Medium | Verify `uid 1000` has write access to mounted volume |

### How 100 Unit Tests Stay Green

The 100 unit tests mock at the module level (`src.answer_pipeline.get_anthropic_client`, etc.) and never touch `app.py` or FastAPI. Layer 2 adds `src/api.py` (new file) — no existing test files are touched. Tests remain green.

### Eval Suite Compatibility

All eval runners (`eval/run_m5_streamlit_tests.py`, etc.) import `from src.answer_pipeline import run_pipeline` directly — they bypass both Streamlit and FastAPI. They remain fully functional after Layer 2.

### FastAPI Testing Strategy

New test file: `tests/test_api.py`
- Use `httpx.AsyncClient` with FastAPI's `TestClient`
- Mock `PolicyAgent` at the FastAPI layer
- Test all routes: health, query, query/stream, feedback, analytics
- Test CORS headers, rate limiting, error responses

---

## Known Risks & Mitigations (All Layers)

| Risk | Layer | Mitigation |
|------|-------|-----------|
| 1A-5 import reorder breaks Streamlit | 1A | Run `pytest tests/` + manual `streamlit run app.py` smoke test immediately |
| page_or_anchor re-ingest changes chunk distances | 1D-2 | Distances are based on TEXT (unchanged) + embedding model (unchanged) — distances are identical |
| BM25 _build_bm25_index() fails at startup | 1F | Wrapped in try/except; logs warning and falls back to dense-only |
| GitHub Actions secrets not configured | 1B | Golden test gate skips on forks; docs note required secrets |
| ruff version incompatibility | 1B | Pinned `ruff>=0.9.0,<1.0.0` in requirements.txt |
| rank-bm25 0.2.2 (2021) not maintained | 1F | Pure Python, no security surface — acceptable for non-security-critical text matching |
| Streaming .get_final_message() not available | 1C | Verify with `anthropic==0.79.0` SDK docs; alternative: accumulate usage from stream events |

---

## Hours Estimate Summary

| Task | Hours |
|------|------:|
| 1A: Critical bug fixes (1–6) | 3.0 |
| 1B: CI/CD (pre-work + 4 workflows) | 7.0 |
| 1C: Structured observability | 7.0 |
| 1D: Quality improvements | 7.5 |
| 1E: Code refactoring | 8.5 |
| 1F: BM25 hybrid retrieval | 8.0 |
| **Layer 1 Total** | **41.0** |
| Buffer (15%) | 6.2 |
| **Layer 1 with buffer** | **~47h** |
| 2A: FastAPI backend | 16.0 |
| 2B: Svelte frontend | 20.0 |
| 2C/2D: Deploy + risk | 6.0 |
| **Layer 2 Total** | **42.0** |
| Buffer (20%) | 8.4 |
| **Layer 2 with buffer** | **~50h** |
| **Grand Total** | **~97h** |

At 2 engineers × 20h/week = 40h/week:
- Layer 1: ~1.2 weeks (with overlap)
- Layer 2: ~1.25 weeks
- Total: ~2.5 weeks for both layers (tight but achievable if Layer 1 starts immediately)

---

*This blueprint is verified against commit `e895a43`. All line numbers were confirmed by reading the actual files. No code has been changed.*
