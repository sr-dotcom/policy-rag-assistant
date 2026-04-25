# Production Readiness Research — UNC Charlotte Academic Policy Assistant

**Authors:** Senior Software Engineer + Senior AI/ML Engineer review  
**Date:** April 6, 2026  
**Codebase commit:** `e895a43`  
**Live deployment:** `policy.gnsr.dev` (Cloudflare Tunnel → Docker → Streamlit)  
**Context:** 2-person team, 3-week migration window, 100 tests passing

---

## Table of Contents

1. [What Production-Grade RAG Looks Like in 2025–2026](#1-what-production-grade-rag-looks-like-in-2025-2026)
2. [Gap Analysis: Current Codebase vs Production Standard](#2-gap-analysis-current-codebase-vs-production-standard)
3. [Optimal 3-Week Migration Path](#3-optimal-3-week-migration-path)
4. [Streamlit vs React/Next.js + FastAPI: Cost-Benefit](#4-streamlit-vs-reactnextjs--fastapi-cost-benefit)
5. [Minimal Viable CI/CD Pipeline Design](#5-minimal-viable-cicd-pipeline-design)
6. [What to Deliberately Skip](#6-what-to-deliberately-skip)

---

## 1. What Production-Grade RAG Looks Like in 2025–2026

### 1.1 Architecture Layers

Production RAG systems in 2025 are defined by disciplined layering, not clever prompts. The canonical stack has five non-negotiable layers:

**Layer 1 — Ingestion Pipeline**  
Structured ingestion with schema validation, duplicate detection, re-indexing triggers on source changes, metadata-forward design (source, date, authority level, version). The index is never committed to git; it is built at deploy time from a versioned source manifest or fetched from an artifact store.

**Layer 2 — Hybrid Retrieval**  
<cite index="1-2">Production systems combine dense vector (semantic), sparse (BM25/TF-IDF), and sometimes graph-based traversal for high recall and relevance.</cite> The dense-only approach used here (text-embedding-3-small → Chroma HNSW) is adequate for 346 chunks but leaves significant recall on the table for vocabulary-mismatched queries. A lightweight BM25 fallback (one library, ~20 lines) would directly address the two recall=0 failures in the retrieval eval (R08, R25).

**Layer 3 — Generation Layer**  
<cite index="6-4,6-5,6-6">The generation layer includes prompt assembly, answer instructions and formatting rules, citation requirements, and refusal behavior for low-confidence queries. A strong generation layer emphasizes grounded output. In enterprise environments, "I don't know" is usually better than fluent hallucination.</cite> This project already has this right — forced tool-calling, citation enforcement from metadata, and `Not Found` as the explicit fallback string are textbook production patterns.

**Layer 4 — Operations / Observability**  
<cite index="6-8,6-9,6-10">This is the layer most demos ignore and enterprises cannot. Production operations require query logs, retrieval diagnostics, latency monitoring, token usage tracking, prompt/version tracking, user feedback capture, and fallback and rollback support. Without observability, teams cannot debug whether a failure came from ingestion, chunking, retrieval, ranking, or generation.</cite>

**Layer 5 — CI/CD Quality Gates**  
<cite index="2-12,2-13">CI/CD integration with quality gates prevents regressions before they reach users. Leading tools run evaluation suites on every pull request, showing exactly how prompt changes, model swaps, or chunking adjustments affect RAG quality.</cite> <cite index="3-13">Research indicates that 60% of new RAG deployments now include systematic evaluation from day one, up from less than 30% in early 2025.</cite>

### 1.2 Observability Standard (What "Logged per Request" Means)

<cite index="1-17">Per-query observability means every retrieval, every LLM token, every user feedback event is logged.</cite> The minimal per-request log record in a production RAG system includes:

| Field | Why |
|-------|-----|
| `request_id` (UUID) | Correlate across services, replay failures |
| `session_id` | Group multi-turn conversations |
| `question_hash` | Detect repeat queries without storing PII |
| `scope_label` | Track gate hit rates (greeting/refusal/not_found/answer) |
| `retrieval_query` | Debug vocabulary mismatch vs original question |
| `chunk_count` | Track retrieval depth |
| `best_l2_distance` | Alert when avg drops below 0.75 → index drift |
| `round2_triggered` | Track fallback rate |
| `input_tokens` + `output_tokens` | Cost tracking |
| `latency_total_ms` | SLA monitoring |
| `latency_embed_ms` | Identify embedding bottlenecks |
| `latency_retrieve_ms` | Identify Chroma bottlenecks |
| `latency_generate_ms` | Identify LLM bottlenecks |
| `response_type` | Track not_found rate → corpus gap detection |
| `user_feedback` | Thumbs up/down → quality ground truth |

### 1.3 CI/CD Quality Gates for RAG

The industry pattern (<cite index="7-2">integrating continuous evaluations and red-teaming into CI/CD, rolling out changes behind feature flags</cite>) maps to three gate types for this codebase:

1. **Unit gate:** `pytest tests/` must pass (already exists, 100 tests, 1.8s)
2. **Regression gate:** Golden test suite (`m5_streamlit_test_cases.json`, 24 cases) scored on every PR — fail-fast if any case degrades
3. **Quality gate:** RAGAS faithfulness ≥ 0.70 on 20-case eval (weekly, triggered by prompt/corpus changes, not every commit)

### 1.4 ChromaDB Assessment at This Scale

<cite index="17-1,17-2">Single-node Chroma supports use cases approaching tens of millions of embeddings on the right hardware, with average and upper-bound latency making it a good platform for all but the largest AI-based applications, potentially supporting thousands of simultaneous human users.</cite>

At 346 chunks, Chroma is not the bottleneck and will not be for this corpus size. <cite index="18-1">Chroma's 2025 Rust-core rewrite delivers 4x faster write and query operations while enabling true multithreading.</cite> The index currently committed is `chromadb==1.5.0` — the Rust rewrite version. **There is no case to migrate away from ChromaDB for this workload.** The only gap is operational: the index is committed as a binary blob to git rather than built at deploy time.

### 1.5 Streamlit in Production: 2025 Status

Streamlit is increasingly used in production for internal-facing tools, data dashboards, and ML demos at companies including Snowflake, Databricks, and various startups. The constraints are well-understood:

- **Concurrency:** Streamlit runs one Python thread per browser tab. Multiple tabs = multiple Python processes. Not suitable for high-concurrency APIs (>10 RPS).
- **State management:** `st.session_state` is ephemeral per session; no persistence across refreshes without external storage.
- **Frontend customization:** Limited — custom HTML via `unsafe_allow_html` is the ceiling.
- **Backend separation:** Impossible inside Streamlit — the Python rendering loop *is* the backend.

For this deployment (university policy assistant, ~10–50 concurrent users expected), Streamlit is appropriate. The load test confirms 0.432 QPS at concurrency=5 with 0% errors — that's 26 RPM, well within Streamlit's capability for this workload.

---

## 2. Gap Analysis: Current Codebase vs Production Standard

> **Updated April 2026:** Metrics below updated to reflect v3.1.0 baseline (21 docs, 346 chunks, 30 RAGAS cases). Original submission values preserved in git history.

### Scoring rubric: ✅ Production-ready | 🟡 Needs improvement | 🔴 Missing

| Dimension | Score | Details |
|-----------|-------|---------|
| Retrieval architecture | 🟡 | Dense-only; no BM25 fallback; two-round refinement is a workaround |
| Generation grounding | ✅ | Forced tool-call; metadata citations; Not Found contract |
| Scope / safety gates | ✅ | Two-layer; keyword + LLM; 100% OOS precision |
| Error handling | ✅ | Custom exception hierarchy; all broad catches annotated |
| Structured logging | 🟡 | 41 log calls across src/ but no structured fields, no request_id |
| Token usage tracking | 🔴 | Zero cost instrumentation anywhere in the codebase |
| User feedback | 🔴 | No thumbs up/down or any feedback mechanism |
| Request correlation | 🔴 | No request_id, no session_id, no trace ID |
| CI/CD | 🔴 | No `.github/` directory; zero automation on push |
| Unit testing | ✅ | 100 tests, mocked, 1.8s, all pass |
| Integration testing | ✅ | 6 eval suites, 154 automated test cases |
| RAGAS / eval in CI | 🔴 | Run manually; not gated on PRs |
| Security: .dockerignore | 🔴 | Missing — .env baked into image |
| Security: HTML escaping | 🔴 | Source text in unsafe_allow_html unescaped |
| Security: rate limiting | 🟡 | Session-only; multi-tab bypass is unmitigated |
| Docker: non-root user | 🟡 | Runs as root; no USER directive |
| Index deployment | 🟡 | Binary blob in git; should build at container start |
| Prompt versioning | 🟡 | 4 files in `prompts/`; no git-tag-to-prompt mapping |
| Dependency pinning | ✅ | `requirements.lock` with exact versions |
| Concurrency | 🟡 | 0.104 QPS serial; no async pipeline |
| P95 latency | 🟡 | 27.5s at concurrency=1; 65s at concurrency=3 |
| Corpus freshness | 🟡 | Manual re-ingest + git commit required per update |
| Page anchors | ✅ | `page_or_anchor` fully implemented — all 346 chunks have non-empty section anchors |

### 2.1 Critical Bugs (Reference: `docs/codebase_audit.md`)

**Bug 1 — Streaming fallback loses conversation history**  
File: `app.py`, lines 615–622

```python
# CURRENT (BUG):
_fb = run_pipeline(
    question,
    collection=_load_chroma_collection(),
    embedding_cache=st.session_state["embedding_cache"],
    upload_collection=...,
    upload_filename=...,
    mode=_pipeline_mode,
    # conversation_history MISSING ← follow-up questions lose context
)
```

Impact: When Streamlit's streaming path produces empty output (network timeout, occasional `st.write_stream` edge case), the fallback answer treats the question as turn 1. "What about for graduate students?" returns a generic answer about both populations instead of the expected narrowed response.

**Bug 2 — Layer 2 scope check fires on every multi-turn turn**  
File: `src/answer_pipeline.py`, lines 331–333

```python
# CURRENT (BUG — fires for EVERY question with history):
if conversation_history:
    if not _context_scope_check(question, conversation_history):
        return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None
```

This makes an extra Anthropic API call (`max_tokens=10`) for every question after turn 1 — including clearly in-scope questions like "what is GPA?". The targeted calls at lines 309–320 already cover the only intended use case (word-boundary OOS matches for `opt/cpt/visa/grants/loans`). The blanket check at line 331 is a regression that adds ~$0.01 and ~0.5–2s per multi-turn exchange.

**Bug 3 — XSS via unsanitized source text**  
File: `app.py`, lines 143–146 and 156–159

```python
# CURRENT (BUG — _src_text from PDF chunks not escaped):
st.markdown(
    f'<div class="source-text-viewer">{_src_text[:SOURCE_TEXT_PREVIEW_LEN]}</div>',
    unsafe_allow_html=True,
)
```

`_src_text` from `chunk["text"]` in uploaded PDF paths is never HTML-escaped before interpolation. A PDF with `<script>alert(1)</script>` in its text layer renders as live HTML.

### 2.2 The Observability Gap (Most Impactful Missing Layer)

The codebase has 41 `logger.*` calls spread across `src/` (23 in `answer_pipeline.py`, 14 in `pipeline_helpers.py`, 4 in `app.py`). These are plain-text messages with no structured fields. In production, this means:

- **Cannot answer:** "How many questions return Not Found per day?" → no `response_type` in structured log
- **Cannot answer:** "Is API spend increasing?" → no `input_tokens`/`output_tokens` tracking
- **Cannot answer:** "Which retrieval queries have the worst distances?" → distances are logged in DEBUG level, not aggregated
- **Cannot answer:** "Did the prompt change at commit X affect answer quality?" → no prompt hash in log
- **Cannot answer:** "Is there a pattern to streaming failures?" → no `request_id` to correlate logs across a single request lifecycle

The `logging_config.py` already supports `json_format=True` (lines 20–38) — a structured JSON formatter exists but `app.py` calls `configure_logging()` with no arguments (plain text, ignoring `LOG_LEVEL` env var). This is a 3-line fix that unlocks machine-parseable logs.

### 2.3 The CI/CD Gap (Highest Risk)

There is no `.github/` directory. The 100-test suite and 7 eval suites are run manually. The consequences:

- A commit that breaks `classify_query_scope()` passes review undetected until a user reports wrong behavior
- A prompt edit that drops RAGAS faithfulness from 0.71 to 0.45 is invisible until someone manually re-runs `eval/run_ragas_eval.py`
- The M5 regression baseline committed to git (`eval/m5_streamlit_test_report.json`) was run with `--limit 5`, covering only 5 of 24 cases — the baseline itself is unreliable

### 2.4 The Cost Tracking Gap

Zero cost instrumentation is a significant gap for a deployed system. The Anthropic API logs `usage` in every response:

```python
# Every client.messages.create() response has:
response.usage.input_tokens   # tokens in prompt
response.usage.output_tokens  # tokens generated
```

Neither `run_pipeline()` nor `run_pipeline_streaming()` extract or log these values. At `claude-sonnet-4-20250514` pricing (~$3/MTok input, $15/MTok output), a typical answerable question costs:
- Tool selection: ~500 input, ~50 output → ~$0.002
- Answer generation: ~5000 input, ~400 output → ~$0.021
- Suggestions: ~1000 input, ~100 output → ~$0.005
- Total: ~$0.028 per answerable question

Without tracking, there is no alert if usage spikes 10x, no budget enforcement, and no cost-per-query trend analysis.

### 2.5 The Page Anchor Gap

> **Updated April 2026:** This gap has been resolved in v3.1.0. All 346 chunks now have non-empty `page_or_anchor` values via `_make_section_anchor()` in `src/ingest.py`. The original finding below is retained for historical context.

Every single one of the 177 official chunks has `page_or_anchor: ""` (`data/chunks_metadata_build.json` confirms 177/177 empty). This means every citation renders as:

```
[Grading Policy — Grade Point Average — ]
```

The trailing em-dash and blank are visible to users in the source expander. Fixing this requires populating anchors during ingest — either section-slug anchors (`#grade-point-average`) derived from the section heading, or `Page N` anchors for multi-page documents. The `ingest.py` comment at line 249 reads `"page_or_anchor": "",  # Phase 2 concern` — this is Phase 2 overdue.

### 2.6 RAGAS Regression

> **Updated April 2026:** Resolved in v3.1.0. RAGAS now runs 30 cases with scores faithfulness=0.6938, context_precision=0.7536 stored in `eval/ragas_results.json`. The original finding below is retained for historical context.

`eval/ragas_results.json` (timestamp `2026-03-31`) has `"context_precision": null` for all 20 per-case entries. The aggregate scores (faithfulness=0.7136, context_precision=0.6994) in the M11 report come from a different run at an earlier date. The stored JSON represents a broken evaluation run. Any future prompt or corpus change cannot be compared to a reliable baseline.

Root cause: The RAGAS library version in `requirements.lock` is `ragas==0.4.3`. The `run_ragas_eval.py` uses `llm_context_precision_without_reference` metric. The field name or API for this metric changed between RAGAS 0.2.x and 0.4.x. Needs investigation.

---

## 3. Optimal 3-Week Migration Path

### Constraints

- 2 engineers, ~20 hours/week each = ~40 engineering-hours/week, 120 hours total over 3 weeks
- System is live at `policy.gnsr.dev` — zero-downtime deploys required
- 100 tests already pass — do not break them
- 3-week hard deadline

### Prioritization Framework

Apply **Impact × Effort⁻¹** scoring. Rank tasks by: (risk eliminated or capability added) ÷ (hours to implement).

| Task | Impact | Effort (hrs) | Score | Week |
|------|--------|:------------:|:-----:|:----:|
| Fix `.dockerignore` | 🔴 Critical security | 0.5 | 40.0 | W1 Day 1 |
| Fix HTML escaping (XSS) | 🔴 Security | 0.5 | 40.0 | W1 Day 1 |
| Fix streaming fallback `conversation_history` | 🟠 Logic bug | 1 | 20.0 | W1 Day 1 |
| Fix Layer 2 scope check (blanket API call) | 🟠 Cost/perf | 1 | 15.0 | W1 Day 1 |
| Wire `LOG_LEVEL` to `configure_logging()` | 🟡 Ops | 0.25 | 12.0 | W1 Day 1 |
| Docker non-root user | 🟡 Security | 0.5 | 8.0 | W1 Day 1 |
| GitHub Actions: unit test gate | 🟠 CI/CD | 2 | 7.5 | W1 |
| Structured logging with request_id | 🟠 Observability | 4 | 5.0 | W1 |
| Token usage logging | 🟠 Cost visibility | 2 | 5.0 | W1 |
| Fix M5 baseline (re-run without --limit 5) | 🟠 Testing | 0.5 | 4.0 | W1 |
| GitHub Actions: M5 golden test gate | 🟠 CI/CD | 3 | 4.0 | W1–W2 |
| User feedback widget (thumbs up/down) | 🟡 Quality signal | 4 | 3.0 | W2 |
| `page_or_anchor` section anchors | 🟡 UX | 3 | 2.5 | W2 |
| Fix RAGAS runner (context_precision null) | 🟡 Eval | 2 | 2.0 | W2 |
| Extract `src/ui_helpers.py` from `app.py` | 🟡 Maintainability | 4 | 1.5 | W3 |
| Shared `split_paragraphs()` utility | 🟡 Quality | 2 | 1.5 | W3 |
| BM25 hybrid retrieval | 🟡 Recall | 8 | 1.0 | W3 |
| Chroma index build-at-deploy | 🟡 Ops | 6 | 0.8 | W3 |

### Week 1: Security Fixes + CI/CD Foundation (Hours budget: ~40h)

**Day 1 — 4 critical fixes (4 hours total, deploy same day)**

1. **Create `.dockerignore`** (0.5h)
```
.env
*.env.*
.venv/
__pycache__/
*.pyc
.git/
.codegraph/
.bg-shell/
eval/
tests/
docs/screenshots/
UPGRADE_PROMPT_FINAL.md
QA_TEST_PROMPT.md
CLAUDE.md
```

2. **Fix XSS in `app.py`** (0.5h) — lines 143–146 and 156–159:
```python
import html as _html
# Replace both instances of:
f'<div class="source-text-viewer">{_src_text[:SOURCE_TEXT_PREVIEW_LEN]}</div>'
# With:
f'<div class="source-text-viewer">{_html.escape(_src_text[:SOURCE_TEXT_PREVIEW_LEN])}</div>'
```

3. **Fix streaming fallback history** (1h) — `app.py` line 621:
```python
_fb = run_pipeline(
    question,
    collection=_load_chroma_collection(),
    embedding_cache=st.session_state["embedding_cache"],
    upload_collection=st.session_state.get("upload_collection") if _pipeline_mode == "upload" else None,
    upload_filename=st.session_state.get("upload_filename", "") if _pipeline_mode == "upload" else "",
    mode=_pipeline_mode,
    conversation_history=st.session_state.conversation_history,  # ADD THIS LINE
)
```

4. **Fix Layer 2 blanket scope check** (1h) — `src/answer_pipeline.py`, delete lines 331–333:
```python
# DELETE THESE 3 LINES (the targeted calls at 309-320 already cover the intent):
if conversation_history:
    if not _context_scope_check(question, conversation_history):
        return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None
```
Add a test that verifies an in-scope question with history does NOT trigger `_context_scope_check`.

5. **Wire LOG_LEVEL + Docker non-root** (0.75h) — `app.py`:
```python
configure_logging(level=os.getenv("LOG_LEVEL", "INFO"))
```
`Dockerfile` — add before `ENTRYPOINT`:
```dockerfile
RUN useradd -m -u 1000 appuser && chown -R appuser /app
USER appuser
```

**Days 2–3 — Structured logging with request_id (6h)**

Create `src/logging_utils.py`:
```python
import uuid, logging, time, os
from contextvars import ContextVar

_request_id_var: ContextVar[str] = ContextVar("request_id", default="")

def new_request_id() -> str:
    rid = str(uuid.uuid4())[:8]
    _request_id_var.set(rid)
    return rid

def get_request_id() -> str:
    return _request_id_var.get()

class RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.request_id = get_request_id()
        return True
```

Update `configure_logging()` to add `RequestIdFilter` to the handler. Update all `logger.info()` calls in `run_pipeline()` and `run_pipeline_streaming()` to include `request_id=get_request_id()` in structured fields (or embed in the message string if using plain format).

**Days 4–5 — Token usage logging + CI scaffold (6h)**

Add token extraction to `run_pipeline()`. After each `client.messages.create()` call:
```python
# In run_pipeline(), after each API call:
_usage = follow_up.usage
logger.info(
    "API call | rid=%s type=answer input_tokens=%d output_tokens=%d",
    get_request_id(),
    _usage.input_tokens,
    _usage.output_tokens,
)
```

Apply the same pattern to the tool-selection call in `pipeline_helpers.make_tool_selection_call()` and the refinement call in `retrieve_chunks_for_query()`. This adds cost visibility with zero architectural change.

Create `.github/workflows/test.yml` (see §5 for full spec).

Re-run M5 baseline without `--limit`:
```bash
python eval/run_m5_streamlit_tests.py
git add eval/m5_streamlit_test_report.{csv,json}
git commit -m "eval: regenerate full M5 baseline (24/24)"
```

**End of Week 1 deliverables:**
- All 4 security/bug fixes deployed to `policy.gnsr.dev`
- GitHub Actions running `pytest tests/` on every push (no API keys needed)
- Structured JSON logs with request_id flowing to stdout
- Token usage logged per request
- M5 baseline is 24/24 (not 5/24)

### Week 2: Quality Signal + Observability Depth (Hours budget: ~40h)

**Days 1–2 — User feedback widget (4h)**

Add thumbs up/down buttons below each answer in `app.py`. Store feedback in a JSONL file on the container filesystem (simple, no DB required):

```python
# After rendering the answer:
if rtype == "answer":
    col1, col2, col3 = st.columns([1, 1, 8])
    with col1:
        if st.button("👍", key=f"up_{rid}"):
            _log_feedback(rid, question, "positive")
    with col2:
        if st.button("👎", key=f"down_{rid}"):
            _log_feedback(rid, question, "negative")
```

```python
def _log_feedback(request_id: str, question: str, signal: str):
    import json, time
    record = {"ts": time.time(), "rid": request_id, "signal": signal, "q_len": len(question)}
    with open("/app/logs/feedback.jsonl", "a") as f:
        f.write(json.dumps(record) + "\n")
    logger.info("user_feedback | rid=%s signal=%s", request_id, signal)
```

This gives the first real quality ground truth signal — a positive thumbs-down rate spike immediately surfaces if a prompt change degraded answer quality.

**Days 3–4 — Page anchor population (3h)**

In `src/ingest.py`, replace line 249:
```python
# BEFORE:
"page_or_anchor": "",  # Phase 2 concern

# AFTER:
"page_or_anchor": _make_anchor(section),
```

Add helper:
```python
import re as _re
def _make_anchor(section: str) -> str:
    """Convert section heading to URL-safe anchor slug."""
    if not section or section == "(Section not labeled)":
        return ""
    slug = _re.sub(r"[^a-z0-9]+", "-", section.lower()).strip("-")
    return f"#{slug}"
```

Re-run ingest, update Chroma index, commit. Citations now render as:
```
[Grading Policy — Grade Point Average — #grade-point-average]
```

**Days 5 — Fix RAGAS runner + GitHub Actions quality gate (3h)**

Investigate `run_ragas_eval.py` — the `llm_context_precision_without_reference` metric name changed in RAGAS 0.4.x. Update to the current API:
```python
# ragas >= 0.4.x
from ragas.metrics import ContextPrecision, Faithfulness
```

Add a weekly GitHub Actions workflow that runs RAGAS on schedule (see §5). This turns the quality gate from manual to automatic.

**Days 6–7 — GitHub Actions M5 golden test gate (3h)**

Add a second workflow that runs `eval/run_m5_streamlit_tests.py` on PRs that touch `src/` or `prompts/`. Requires API keys as GitHub Actions secrets. Gate: if any of the 24 M5 tests fail, PR cannot merge.

**End of Week 2 deliverables:**
- User feedback data flowing to `feedback.jsonl`
- Citations show `#anchor` links instead of trailing blank
- RAGAS eval fixed and running on schedule
- M5 golden test gate on every PR touching `src/` or `prompts/`
- All unit tests still pass

### Week 3: Architecture Polish + BM25 Hybrid (Hours budget: ~40h)

**Days 1–2 — Extract `src/ui_helpers.py` (4h)**

Move rendering functions out of `app.py`:
- `_render_citations()` (lines 130–168) → `src/ui_helpers.py`
- `_render_citation_bar()` (lines 170–187) → `src/ui_helpers.py`
- `_render_confidence_badge()` (lines 189–203) → `src/ui_helpers.py`
- `_render_assistant_msg()` (lines 205–250) → `src/ui_helpers.py`

`app.py` becomes ~300 lines of pure orchestration. Add unit tests for the rendering helpers using Streamlit's `AppTest` harness or by testing the data-transformation logic in isolation.

**Days 3–4 — Shared paragraph split utility (2h)**

Create `src/text_utils.py`:
```python
def split_paragraphs(body: str, max_chars: int = MAX_PARA_CHARS, min_chars: int = MIN_PARA_CHARS) -> list[str]:
    """Shared paragraph splitting for ingest.py and pdf_utils.py."""
    ...
```

Replace the duplicated logic in `src/ingest.py` (lines 166–215) and `src/pdf_utils.py` (lines 64–106). Add unit tests for the shared function.

**Days 5–6 — BM25 hybrid retrieval (8h)**

Add `rank-bm25` to `requirements.txt`. Extend `src/retrieval.py`:

```python
from rank_bm25 import BM25Okapi

def retrieve_policy_chunks_hybrid(
    query: str,
    top_k: int = 4,
    bm25_weight: float = 0.3,
    ...
) -> dict:
    """Hybrid dense + BM25 retrieval with reciprocal rank fusion."""
    dense_results = retrieve_policy_chunks(query, top_k=top_k * 2, ...)
    
    # BM25 over the same corpus (loaded from chunks_metadata_build.json)
    bm25_results = _bm25_search(query, top_k=top_k * 2)
    
    # Reciprocal rank fusion
    return _rrf_merge(dense_results, bm25_results, top_k=top_k)
```

This directly addresses R08 and R25 (the two recall=0 failures in the retrieval eval) — both were vocabulary mismatches that BM25's exact-term matching would catch. Target: recall@4 from 0.962 → 0.985.

**Day 7 — Build-at-deploy pattern for Chroma index (4h)**

Remove `index/chroma/` binary blobs from git tracking:
```bash
git rm -r --cached index/chroma/
echo "index/chroma/" >> .gitignore
git commit -m "infra: remove Chroma index from git tracking"
```

Add to `Dockerfile`:
```dockerfile
# Build index at container start if not already present
COPY scripts/entrypoint.sh /app/scripts/
RUN chmod +x /app/scripts/entrypoint.sh
ENTRYPOINT ["/app/scripts/entrypoint.sh"]
```

`scripts/entrypoint.sh`:
```bash
#!/bin/sh
if [ ! -f "/app/index/chroma/chroma.sqlite3" ]; then
    echo "Building Chroma index..."
    python -m src.ingest
fi
exec streamlit run app.py --server.port=8501 --server.headless=true --server.address=0.0.0.0 --browser.gatherUsageStats=false
```

Mount a Docker volume for the index so it persists across container restarts:
```yaml
# docker-compose.yml
services:
  policy-assistant:
    volumes:
      - chroma_data:/app/index
volumes:
  chroma_data:
```

**End of Week 3 deliverables:**
- `app.py` is ~300 lines (down from 705)
- `src/ui_helpers.py` with tested rendering helpers
- `src/text_utils.py` eliminating code duplication
- Hybrid BM25 retrieval — target recall@4 ≥ 0.985
- Chroma index built at deploy time from source files, not committed to git
- Zero binary blobs in git history going forward

---

## 4. Streamlit vs React/Next.js + FastAPI: Cost-Benefit

### The Question

Should the team replace Streamlit with a React/Next.js frontend and FastAPI backend?

### Analysis Framework

Evaluate across: (1) user experience gap, (2) engineering cost, (3) operational benefit, (4) timeline fit.

### 4.1 What Streamlit Cannot Do (Real Gaps)

| Gap | Impact |
|-----|--------|
| Real-time collaborative sessions | N/A for this use case — single-user policy Q&A |
| Custom streaming UI (typewriter cursor, animated citations) | Current `st.write_stream()` works; no cursor but functional |
| Mobile-first responsive design | Streamlit has responsive layout but not mobile-optimized |
| Native URL routing (deep links to specific answers) | Not needed for this use case |
| SEO / public indexability | Would matter if answers were publicly discoverable |
| WebSocket-level streaming efficiency | `st.write_stream()` uses SSE internally; adequate |
| Independent horizontal scaling of API vs UI | Not needed at this traffic level |
| Authentication / RBAC | Not currently required |

**Verdict: None of the Streamlit limitations create a gap that matters for this specific use case.** The system is a single-user policy Q&A interface, not a collaborative app or a high-concurrency API.

### 4.2 What FastAPI Would Add

A FastAPI backend would provide:
- An HTTP API that external clients (mobile app, iframe embed, other services) can call
- Independent scaling of the pipeline from the UI
- Standard API documentation (OpenAPI/Swagger auto-generated)
- Proper SSE or WebSocket streaming without Streamlit's rerun model
- Request middleware for auth, rate limiting, CORS

**Cost:** 2–3 weeks to implement correctly (route design, streaming SSE endpoint, session management, auth middleware, deploy config, tests). This consumes the entire 3-week budget.

**Benefit:** Moderate — the current deployment is working. A FastAPI layer is valuable if external integrations are planned (mobile app, LMS integration, API access for other departments). It is not valuable for the current deployment scenario.

### 4.3 What React/Next.js Would Add

- Polished UI with custom animations, brand theming beyond CSS variables
- Proper mobile layout with native touch gestures
- Progressive Web App (offline capability, home screen install)
- Independent deployment (Vercel, CDN edge) decoupled from Python runtime

**Cost:** 4–6 weeks minimum for a team that knows React. For a team whose primary expertise is Python/AI, add 50%.

**Benefit:** High for a consumer-facing product. Low for a university policy assistant where users are students checking policy details, not repeat power users expecting a polished consumer app.

### 4.4 Recommendation: Keep Streamlit, Add FastAPI in 6 Months

**For the 3-week window: Keep Streamlit.** The engineering cost of a frontend/backend separation (~4–8 weeks) consumes the entire budget and produces zero improvement in RAG quality, observability, or correctness. The bugs and gaps identified in §2 are higher value.

**For month 2–3: Add FastAPI as a thin backend layer** if any of these are true:
- A mobile app is planned
- Another department wants to embed the assistant in their systems
- Student traffic exceeds 20 concurrent users consistently

**The migration path if FastAPI is added later:**

The codebase is already structured for this. `src/agent.py` (`PolicyAgent`) is the clean public interface:
```python
agent = PolicyAgent()
result = agent.run(question, collection=..., ...)          # sync
chunks  = agent.stream(question, collection=..., ...)      # generator
```

A FastAPI layer would wrap these in ~50 lines:
```python
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from src.agent import PolicyAgent

app = FastAPI()
agent = PolicyAgent()

@app.post("/api/query")
async def query(request: QueryRequest):
    return agent.run(request.question, ...)

@app.post("/api/query/stream")
async def query_stream(request: QueryRequest):
    async def _event_stream():
        for chunk in agent.stream(request.question, ...):
            yield f"data: {json.dumps(chunk)}\n\n"
    return StreamingResponse(_event_stream(), media_type="text/event-stream")
```

The separation is architecturally clean and can be done in a week when needed. There is no need to force it into the 3-week window.

### 4.5 Streamlit Limitations That Are Actually Relevant

Two Streamlit limitations do matter for this deployment:

**Limitation 1 — The `_token_stream()` closure in app.py (lines 598–606)**

The generator closure that consumes the streaming pipeline:
```python
def _token_stream():
    for _chunk in _gen:
        if _chunk["type"] == "token":
            yield _chunk["text"]
        elif _chunk["type"] == "done":
            _done_data.update(_chunk)
            break
```

This closure mutates the outer `_done_data` dict as a side effect — a pattern that is fragile in Streamlit's rerun model. It works in practice because `st.write_stream()` exhausts the generator synchronously before the next rerun, but it's not obvious and breaks static analysis.

**Fix:** Move `_token_stream` to be a named function in `src/ui_helpers.py` that returns a `(full_answer, done_data)` tuple instead of using a closure with side effects.

**Limitation 2 — No durable session storage**

`st.session_state` is ephemeral — a page refresh loses the conversation history. For a policy assistant, this is acceptable (users don't expect multi-session memory). If durable multi-session history were needed, it would require Redis or a DB, which is a significant addition.

---

## 5. Minimal Viable CI/CD Pipeline Design

### Design Principles for This Repo

1. **Free tier sufficient:** GitHub Actions free tier gives 2,000 minutes/month — more than enough for this codebase
2. **No API keys on every push:** Unit tests are fully mocked; only the M5 golden test gate needs API keys
3. **Fast feedback for unit tests:** `pytest tests/` runs in 1.8 seconds; the full workflow should complete in <3 minutes
4. **Protect `main` branch:** No direct pushes; PRs required; CI must pass before merge

### File: `.github/workflows/test.yml`

```yaml
name: CI

on:
  push:
    branches: ["main"]
  pull_request:
    branches: ["main"]

env:
  PYTHON_VERSION: "3.12"

jobs:
  # ─── Job 1: Unit Tests (no API keys, ~2 minutes) ─────────────────────
  unit-tests:
    name: Unit Tests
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

  # ─── Job 2: Linting (no API keys, ~1 minute) ─────────────────────────
  lint:
    name: Lint
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: "pip"
      - run: pip install ruff
      - name: Run ruff
        run: ruff check src/ app.py eval/ tests/

  # ─── Job 3: Security scan (no API keys, ~1 minute) ───────────────────
  security:
    name: Security Scan
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: "pip"
      - run: pip install bandit
      - name: Run bandit
        run: bandit -r src/ app.py -ll  # low severity and above
```

### File: `.github/workflows/golden-tests.yml`

```yaml
name: Golden Test Gate

on:
  pull_request:
    branches: ["main"]
    paths:
      - "src/**"
      - "prompts/**"
      - "data/source_registry.csv"

jobs:
  golden-tests:
    name: M5 Golden Tests (24 cases)
    runs-on: ubuntu-latest
    # Only run when API keys are available (not on forks)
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

      - name: Build Chroma index (if not cached)
        env:
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        run: |
          if [ ! -f "index/chroma/chroma.sqlite3" ]; then
            python -m src.ingest
          fi

      - name: Run M5 golden test suite
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        run: |
          python eval/run_m5_streamlit_tests.py
          # Fail if any tests failed
          python -c "
          import json, sys
          r = json.load(open('eval/m5_streamlit_test_report.json'))
          fails = [x for x in r if not x['passed']]
          if fails:
              print(f'FAILED: {[x[\"id\"] for x in fails]}')
              sys.exit(1)
          print(f'PASSED: {len(r)}/24')
          "

      - name: Upload test report
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: m5-test-report
          path: eval/m5_streamlit_test_report.json
```

### File: `.github/workflows/ragas.yml`

```yaml
name: RAGAS Quality Gate (Weekly)

on:
  schedule:
    - cron: "0 6 * * 1"  # Every Monday at 6am UTC
  workflow_dispatch:       # Manual trigger

jobs:
  ragas-eval:
    name: RAGAS Faithfulness Gate
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: "pip"
      - run: pip install -r requirements.txt

      - name: Run RAGAS evaluation
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        run: python eval/run_ragas_eval.py

      - name: Check quality thresholds
        run: |
          python -c "
          import json, sys
          r = json.load(open('eval/ragas_results.json'))
          faith = r['scores']['faithfulness']
          print(f'Faithfulness: {faith:.4f}')
          if faith < 0.65:
              print('FAIL: faithfulness below threshold 0.65')
              sys.exit(1)
          print('PASS')
          "

      - name: Upload RAGAS results
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: ragas-results
          path: eval/ragas_results.json
```

### File: `.github/workflows/docker.yml`

```yaml
name: Docker Build Validation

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
    name: Docker Build
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Build Docker image
        run: docker build -t policy-assistant:ci .
      - name: Verify no .env in image
        run: |
          # Ensure .env is not baked into the image
          docker run --rm policy-assistant:ci ls /app/.env 2>&1 | grep -q "No such file" \
            && echo "PASS: .env not in image" \
            || (echo "FAIL: .env found in image!"; exit 1)
```

### Branch Protection Rules (GitHub UI settings)

Required status checks before merging to `main`:
- `unit-tests` (required)
- `lint` (required)
- `security` (required)
- `golden-tests` (required on `src/` or `prompts/` changes)

Optional:
- `docker-build` (required when Dockerfile changes)
- Require 1 approving review

### Adding Linting (30 minutes)

Add `ruff` to `requirements.txt` and create `ruff.toml`:

```toml
[tool.ruff]
target-version = "py312"
line-length = 100
select = ["E", "F", "I", "UP", "B", "SIM"]
ignore = ["E501"]  # line length handled separately

[tool.ruff.per-file-ignores]
"eval/*.py" = ["E402"]  # sys.path manipulation before imports is intentional
"app.py" = ["E402"]     # load_dotenv() before other imports is intentional
```

This gives import sorting, unused import detection, and basic bug patterns in 30 minutes of setup.

---

## 6. What to Deliberately Skip

Given the 3-week timeline, 2 engineers, and working deployment, explicitly skip:

### Skip: React/Next.js frontend

As argued in §4, the engineering cost (4–8 weeks) eliminates the budget and produces zero RAG quality improvement. The current Streamlit UI is adequate for the use case. Revisit in 6 months if external API access is needed.

### Skip: Chroma → Pinecone/Qdrant migration

<cite index="11-19">Chroma's average and upper-bound latency for reads and writes make it a good platform for all but the largest AI-based applications, supporting potentially thousands of simultaneous human users.</cite> At 346 chunks and <50 concurrent users, ChromaDB is not a bottleneck. Migration is a 2-week project that adds operational complexity for zero user-facing benefit. Revisit only if corpus exceeds 100,000 chunks.

### Skip: Anthropic → OpenAI or local model

The system is architecturally coupled to Anthropic's tool-calling API (`tool_choice={"type":"any"}`). The forced-tool-calling approach is the key reliability mechanism — migrating to another provider means re-validating the entire scope gate, citation enforcement, and not-found contract. Huge risk for zero benefit at current scale.

### Skip: Kubernetes / multi-replica deployment

The system runs on a single container via Cloudflare Tunnel. At 0.104–0.432 QPS and 50 concurrent users, horizontal scaling is not needed. Docker Compose is the right operational layer. Kubernetes adds 2–3 weeks of setup for infrastructure that isn't needed.

### Skip: Full LangChain/LlamaIndex migration

The codebase deliberately avoids orchestration frameworks. This was a conscious decision (evidenced by the structured, well-tested pipeline helpers). Re-introducing framework coupling would break the 100-test suite and the clean exception hierarchy.

### Skip: Embedding model upgrade (text-embedding-3-large)

`text-embedding-3-small` (1536 dimensions) is appropriate for 346 short policy chunks. The recall@4 of 0.962 is already high. Upgrading the embedding model requires re-indexing, re-calibrating distance thresholds (`WEAK_RETRIEVAL_THRESHOLD`, `UPLOAD_DISTANCE_THRESHOLD`), and re-running all eval suites. Cost-benefit is negative at this corpus size.

### Skip: Async pipeline with asyncio

The `PolicyAgent` currently uses synchronous Anthropic/OpenAI clients. An async rewrite would require converting `run_pipeline()`, `run_pipeline_streaming()`, and all helper functions to `async def`. This is a 3-week project on its own. The current synchronous approach is correct for Streamlit's threading model and adequate for the expected concurrent load.

---

## Summary: The 3-Week Plan at a Glance

```
Week 1 — Security + CI Foundation
├── Day 1:  .dockerignore, XSS fix, streaming history fix, scope check fix, LOG_LEVEL, Docker USER
├── Day 2:  src/logging_utils.py (request_id, structured logging)
├── Day 3:  Token usage logging in all API calls
├── Day 4:  .github/workflows/test.yml (unit + lint + security gates)
└── Day 5:  Re-run M5 baseline (24/24), commit

Week 2 — Quality Signal + Observability
├── Day 1:  User feedback widget (👍/👎 to feedback.jsonl)
├── Day 2:  page_or_anchor section anchor population + re-ingest
├── Day 3:  Fix RAGAS context_precision null (library API update)
├── Day 4:  .github/workflows/ragas.yml (weekly quality gate)
└── Day 5:  .github/workflows/golden-tests.yml (M5 gate on src/ PRs)

Week 3 — Architecture Polish + Hybrid Retrieval
├── Day 1:  src/ui_helpers.py extracted from app.py (705 → ~300 lines)
├── Day 2:  src/text_utils.py shared split_paragraphs()
├── Day 3:  BM25 hybrid retrieval in src/retrieval.py
├── Day 4:  BM25 retrieval tests + retrieval eval re-run (target 51→53/53)
└── Day 5:  Chroma build-at-deploy (remove binary blobs from git)
```

**By end of week 3:**
- Zero known security vulnerabilities
- CI/CD running on every push and PR
- Structured logs with request_id and token costs
- User feedback signal
- Citations with proper anchors
- BM25 hybrid retrieval closing the 2 recall failures
- `app.py` maintainable at 300 lines
- Chroma index not in git

**Deliberately preserved:** Streamlit, ChromaDB, Anthropic, synchronous pipeline, single-container deployment — all appropriate for current scale and timeline.
