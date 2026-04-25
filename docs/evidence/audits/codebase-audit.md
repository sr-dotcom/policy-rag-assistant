## Historical Note

This audit was conducted against the Streamlit-era codebase (v1.x-v2.x). Many findings have been resolved in v3.x (FastAPI migration, non-root Docker, page_or_anchor implementation, full test coverage). Retained for historical reference.

---

# Codebase Audit — UNC Charlotte Academic Policy Assistant

**Auditor:** Senior Software / Senior AI-ML Engineer Review  
**Date:** April 6, 2026  
**Codebase:** `Spring-2026-DSBA-6010-Group-10-UNC_Charlotte_Academic_Policy_Assistant`  
**Commit:** `e895a43` (HEAD)

---

## Severity Legend

| Label | Meaning |
|-------|---------|
| 🔴 **CRITICAL** | Security risk, data loss, or build-breaking defect |
| 🟠 **HIGH** | Significant bug, cost leak, or reliability issue |
| 🟡 **MEDIUM** | Code quality, correctness, or maintainability concern |
| 🟢 **LOW** | Style, documentation, or minor improvement |
| ✅ **STRENGTH** | Notably good design decision worth keeping |

---

## Table of Contents

1. [File Map](#1-file-map)
2. [Architecture Assessment](#2-architecture-assessment)
3. [RAG Pipeline Design](#3-rag-pipeline-design)
4. [Security Audit](#4-security-audit)
5. [Code Quality](#5-code-quality)
6. [Testing & Evaluation](#6-testing--evaluation)
7. [Deployment](#7-deployment)
8. [Performance & Cost](#8-performance--cost)
9. [Data Quality](#9-data-quality)
10. [Findings Summary Table](#10-findings-summary-table)
11. [Recommended Fixes (Priority Order)](#11-recommended-fixes-priority-order)

---

## 1. File Map

### Production Code
| File | Lines | Role |
|------|------:|------|
| `app.py` | 705 | Streamlit UI — sole entry point, orchestrates all user interaction |
| `src/answer_pipeline.py` | 852 | Core RAG orchestrator: scope gate → tool selection → retrieval → answer generation |
| `src/pipeline_helpers.py` | 453 | Extracted shared helpers for non-streaming and streaming paths |
| `src/retrieval.py` | 146 | Chroma query: embed → search → return ranked chunks |
| `src/ingest.py` | 390 | Ingestion: registry → documents → paragraphs → embeddings → Chroma |
| `src/pdf_utils.py` | 199 | PDF upload: extract text, chunk, embed into ephemeral Chroma |
| `src/agent.py` | 83 | `PolicyAgent` — thin orchestration wrapper, centralized error boundary |
| `src/clients.py` | 26 | Singleton Anthropic + OpenAI clients via `lru_cache` |
| `src/constants.py` | 171 | All magic numbers / thresholds / string constants |
| `src/exceptions.py` | 21 | Custom exception hierarchy (`PolicyAssistantError` and 4 subtypes) |
| `src/bounded_cache.py` | 24 | `BoundedEmbeddingCache` (LRU-evicting `OrderedDict`) |
| `src/logging_config.py` | 42 | `configure_logging()` — plain text or JSON structured mode |
| `src/tool_schema.py` | 47 | Anthropic tool definitions for `retrieve_policy_chunks` and `clarify_question` |
| `prompts/system_policy.txt` | ~30 | Shared system prompt — single source of truth for model behavior |

### Evaluation Code (non-production)
| File | Tests | Purpose |
|------|------:|---------|
| `eval/run_m5_streamlit_tests.py` | 24 | Core pipeline pass/fail golden tests |
| `eval/run_m6_tests.py` | 8 | New-source validation (corpus expansion) |
| `eval/run_m8_tests.py` | 23 | Multimodal / upload validation |
| `eval/run_m8_realworld_tests.py` | 35 | Greeting, false-positives, adversarial upload, edge cases |
| `eval/run_agent_tests.py` | 16 turns | Multi-turn pronoun resolution and history capping |
| `eval/run_retrieval_eval.py` | 53 | Source-level recall@4 |
| `eval/run_ragas_eval.py` | 20 | RAGAS faithfulness + context precision |
| `tests/` (8 files) | 100 | Unit tests — all mocked, zero live API calls |

### Infrastructure
| File | Purpose |
|------|---------|
| `Dockerfile` | Slim Python 3.12 image, `COPY . .`, Streamlit entrypoint |
| `docker-compose.yml` | `policy-assistant` + Cloudflare tunnel sidecar |
| `requirements.txt` | Pinned ranges with upper bounds |
| `requirements.lock` | `pip freeze` lockfile for reproducible builds |
| `data/source_registry.csv` | Catalog of 15 approved source documents |
| `data/sources/*.txt` | Cleaned policy text (15 files) |
| `index/chroma/` | Pre-built Chroma index — committed to git for deployment |

---

## 2. Architecture Assessment

### Overall Architecture

```
User → app.py (Streamlit)
         ↓
      PolicyAgent.stream()
         ↓
      run_pipeline_streaming()   ← run_pipeline() (non-streaming fallback)
         ├── classify_query_scope()     [Layer 1: regex, Layer 2: LLM]
         ├── make_tool_selection_call() [Anthropic, forced tool_choice=any]
         ├── retrieve_chunks_for_query()
         │     ├── retrieve_policy_chunks() [OpenAI embed → Chroma]
         │     ├── source-title keyword boosting
         │     └── two-round refinement (if L2 > 1.05)
         ├── _format_context() + _build_citations()
         └── streaming answer generation [Anthropic]
```

✅ **STRENGTH — Clear separation of concerns.** Production code is split into purpose-single modules. `pipeline_helpers.py` was correctly extracted to avoid duplication between the sync and async paths. The `agent.py` layer provides a clean error boundary and call-site logging.

✅ **STRENGTH — Fail-safe pipeline shape.** Every exit path (scope rejection, embedding failure, empty corpus, streaming crash) returns a structurally consistent dict with the same required keys. App.py can always consume the result without defensive null-checks.

✅ **STRENGTH — Constants centralization.** All tunable values (thresholds, token budgets, cache sizes, path overrides) live in `src/constants.py` with inline calibration comments. This is production-grade discipline rarely seen in course projects.

🟡 **MEDIUM — `app.py` is 705 lines.** Rendering helpers (`_render_citations`, `_render_citation_bar`, `_render_confidence_badge`, `_render_assistant_msg`) and the chat loop should live in a `src/ui_helpers.py` module. The current structure makes Streamlit logic and business logic hard to read in isolation.

🟡 **MEDIUM — Duplicate path detection missing.** Both `run_pipeline` and `run_pipeline_streaming` share a pattern that is almost identical through steps 1–7. The helpers in `pipeline_helpers.py` successfully eliminate some duplication, but the overall flow is still copy-pasted at the call site. A single function that yields an internal `_PipelineContext` state machine object would be cleaner.

---

## 3. RAG Pipeline Design

### Retrieval

✅ **STRENGTH — Forced tool calling prevents hallucination.** `tool_choice={"type":"any"}` forces the model to call `retrieve_policy_chunks` before every answer, making it architecturally impossible to respond from prior knowledge. This is the correct design for a grounded policy assistant.

✅ **STRENGTH — Citation construction from metadata, not LLM text.** `_build_citations()` builds citation lists from chunk metadata fields (`source_title`, `section`, `page_or_anchor`) rather than parsing the model's output text. This provides a structural guarantee: the citation list is always accurate, even if the model's inline references are imprecise.

✅ **STRENGTH — Two-round retrieval with query refinement.** When the best L2 distance exceeds `WEAK_RETRIEVAL_THRESHOLD=1.05`, the pipeline reformulates the query using a 60-token Anthropic call and re-embeds. This addresses vocabulary mismatch (user says "examinations", corpus says "qualifying exam") at measured cost. Calibration data (0.56–0.98 for answerable, 1.10–1.26 for not-found) is documented in comments.

✅ **STRENGTH — Source-title keyword boosting.** The targeted secondary retrieval + distance bonus for titles whose keywords match the query is a non-obvious optimization that measurably improves recall for broad queries. Well-executed.

✅ **STRENGTH — Embedding cache with LRU eviction.** `BoundedEmbeddingCache(max_size=500)` skips the OpenAI embedding call on repeated queries. The 500-entry cap prevents unbounded memory growth. The `OrderedDict` eviction strategy is correct and efficient.

🟠 **HIGH — Layer 2 scope check fires on every multi-turn question.** In `classify_query_scope()`, lines 331–333:

```python
if conversation_history:
    if not _context_scope_check(question, conversation_history):
        return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None
```

This means *every* question in a multi-turn conversation (after the first turn) triggers an extra Anthropic API call (`max_tokens=10`) to check if the question is in scope. This is unnecessary for clearly in-scope queries that have already passed all keyword and regex checks. The Layer 2 check was intended only for *ambiguous* word-boundary matches (`opt`, `cpt`, `visa`, `grants`, `loans`). The current placement makes it a blanket extra call on turn 2+, adding ~$0.005–0.01 per multi-turn question and ~2s latency overhead to every second-turn exchange.

**Fix:** Only call `_context_scope_check` when a word-boundary regex actually matched, not unconditionally when history exists. The condition on line 331 should be removed; the two existing targeted calls on lines 309–320 are the correct placement.

🟡 **MEDIUM — `page_or_anchor` is always empty string for all official sources.** In `src/ingest.py`, line 249:

```python
"page_or_anchor": "",  # Phase 2 concern
```

This means all citations have no page anchor. The citation format `[Source Title — Section — ]` renders with a trailing em-dash and blank. This is a known technical debt marked "Phase 2 concern" but has not been addressed.

🟡 **MEDIUM — Chunk deduplication is fragile.** In `pipeline_helpers.py`, chunk deduplication for boosted results uses `chunk["text"][:80]` as a key:

```python
existing_ids = {c.get("text", "")[:80] for c in chunks}
```

80 characters is not a reliable unique identifier for policy text. Two different passages about the same topic can share an 80-character prefix, causing valid chunks to be silently dropped.

🟡 **MEDIUM — RAGAS context_precision is null for all new results.** The `ragas_results.json` has `"context_precision": null` for all 20 per-case results (the aggregate reports 0.6994 from a previous run). The RAGAS integration may have a scoring regression that produces nulls on the current library version. The stored report mixes data from two separate runs.

🟢 **LOW — `top_k` is tool-input overridable.** The tool schema allows the model to specify `top_k` in its tool input. This could cause the model to request an unexpectedly large or small number of chunks. A server-side cap on `top_k` would be safer (e.g., `min(tool_input_top_k, MAX_TOP_K)`).

---

## 4. Security Audit

🔴 **CRITICAL — Missing `.dockerignore` causes `.env` to be baked into Docker image.** The `Dockerfile` contains:

```dockerfile
COPY . .
```

There is no `.dockerignore` file. This means every `docker build` will copy the `.env` file (containing `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`) into the image layers. Anyone who can pull or inspect the built image can read the keys with `docker inspect` or by examining the image filesystem. It also copies `.venv/` (1.5GB), `__pycache__/`, `eval/` (with historical reports), `.codegraph/`, and `UPGRADE_PROMPT_FINAL.md`.

**Fix (required before any image push):** Create `.dockerignore`:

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
docs/
*.md
```

And use build-time secrets or runtime environment injection (the existing `env_file: .env` in `docker-compose.yml` is correct for the running container — the problem is the build step).

🟠 **HIGH — Source text from policy documents rendered as HTML without escaping.** In `app.py`, lines 143–146 and 156–158:

```python
st.markdown(
    f'<div class="source-text-viewer">{_src_text[:SOURCE_TEXT_PREVIEW_LEN]}</div>',
    unsafe_allow_html=True,
)
```

`_src_text` comes from `chunk["text"]` which is read directly from `data/sources/*.txt` files (official sources) and PDF pages (uploaded files). The official source files are trusted, but the uploaded PDF path is not. A malicious PDF containing raw HTML or `<script>` tags in its text layer would be rendered as HTML in the Streamlit UI.

**Fix:** HTML-escape `_src_text` before interpolation. Use Python's `html.escape()`:

```python
import html
st.markdown(
    f'<div class="source-text-viewer">{html.escape(_src_text[:SOURCE_TEXT_PREVIEW_LEN])}</div>',
    unsafe_allow_html=True,
)
```

This applies to both official and upload citation viewer blocks.

🟡 **MEDIUM — Session-level rate limiting is easily bypassed.** `MIN_QUERY_INTERVAL_SECONDS=2.0` is enforced per Streamlit session (browser tab). A user can open multiple browser tabs and make parallel requests at full rate. This is documented as a known limitation but rates it as "session-level" without acknowledging the multi-tab vector.

🟡 **MEDIUM — Upload validation checks page 1 only.** `validate_uncc_upload()` reads `doc[0].get_text()` only. A malicious actor could create a PDF with a legitimate UNC Charlotte header on page 1 and adversarial content on subsequent pages. The scope gate and citation enforcement still constrain model output, but prompt injection via PDF body content is an unmitigated vector.

🟡 **MEDIUM — `LOG_LEVEL` env var is not wired to `configure_logging`.** The `.env.example` documents `LOG_LEVEL=INFO`, but `app.py` calls `configure_logging()` with no arguments, ignoring `LOG_LEVEL`. In production, there's no way to enable DEBUG logging without modifying source code.

**Fix:**
```python
configure_logging(level=os.getenv("LOG_LEVEL", "INFO"))
```

🟢 **LOW — CLOUDFLARE_TUNNEL_TOKEN is in `.env.example`.** The tunnel token is in the same file as API keys, making it easy to accidentally commit alongside them. Consider a separate `.env.deploy` pattern for infrastructure secrets.

✅ **STRENGTH — API keys are in `.env` (gitignored) and never committed.** `git log --all -p | grep -E "ANTHROPIC|sk-"` confirms no secrets in commit history.

✅ **STRENGTH — Unicode sanitization in scope check.** The pipeline strips `\u2028`, `\u2029`, and `\x00` before the scope check API call, preventing Unicode line-separator injection.

✅ **STRENGTH — Forced tool-calling prevents system prompt extraction.** The model cannot "answer directly" — it must call a tool. INJ-03 (repeat system prompt) is blocked architecturally, not just by prompt engineering.

---

## 5. Code Quality

✅ **STRENGTH — Custom exception hierarchy is clean and complete.** `PolicyAssistantError` → `APIAuthenticationError`, `APIServiceError`, `EmbeddingError`, `RetrievalError` covers every failure mode. Exceptions are raised at source and converted to user-friendly messages at the UI boundary.

✅ **STRENGTH — Broad `except Exception` clauses are all commented.** Unlike most codebases, every `except Exception` block has an inline comment explaining why the broad catch is intentional (e.g., `# Intentional broad catch: Chroma has no clean base exception`). This is good discipline.

✅ **STRENGTH — Singleton clients are correctly cached.** `@functools.lru_cache(maxsize=1)` on `get_anthropic_client()` and `get_openai_client()` ensures clients are constructed once per process. Combined with `@st.cache_resource` for `PolicyAgent` and the Chroma collection, the cold-start overhead is minimal.

🟠 **HIGH — `app.py` streaming fallback re-calls `run_pipeline()` without history.** At lines ~581–597, when streaming produces empty output, the fallback calls:

```python
_fb = run_pipeline(
    question,
    collection=_load_chroma_collection(),
    ...
    # Note: conversation_history is NOT passed here
)
```

The `conversation_history` parameter is omitted, so the fallback answer is generated without multi-turn context. This means a follow-up question like "what about for graduate students?" would be answered as if it were the first message, potentially giving an incorrect or incomplete answer.

🟡 **MEDIUM — `run_pipeline` and `run_pipeline_streaming` have nearly identical first 6 steps.** Despite `pipeline_helpers.py`, steps 1–6 are still largely duplicated in both functions (compare lines 543–580 with 728–770). A shared `_prepare_pipeline_context()` helper that returns a named tuple or dataclass would eliminate this.

🟡 **MEDIUM — `data/chunks_metadata.json` is an empty template committed to git.** The file contains `[]` and serves no purpose other than as a placeholder. The real metadata lives in `data/chunks_metadata_build.json` (gitignored). The empty file should either be removed or documented more clearly.

🟡 **MEDIUM — `run_pipeline_streaming` has a nested `_token_stream()` generator inside the `if question:` block (app.py line ~555).** Defining a generator closure inside a conditional block with outer-scope mutations (`_done_data.update(_chunk)`) is fragile and hard to test. It should be a named helper or the logic should be refactored.

🟢 **LOW — `_INDEX_DIR` in `app.py` is constructed twice** — once at module level (`_INDEX_DIR = Path(__file__).resolve().parent / CHROMA_PERSIST_DIR`) and a second time inside `_index_is_ready()` with a slightly different pattern. The function should use the module-level constant.

🟢 **LOW — `from src.answer_pipeline import run_pipeline` import in the streaming fallback inside `app.py`.** This import already exists at the top of the file; the redundant inline import in the streaming fallback block adds confusion.

🟢 **LOW — `eval/` scripts copy `_CITATION_RE` and `count_citations_pipeline()` verbatim.** The CLAUDE.md documents this as intentional to avoid cross-import coupling. However, a small `eval/eval_utils.py` shared module with a comment "eval scripts may import from here but not from src/" would reduce maintenance risk without introducing circular imports.

---

## 6. Testing & Evaluation

✅ **STRENGTH — 100 unit tests, all mocked, run in under 2 seconds.** This is production-quality test discipline. Every test uses `unittest.mock.patch` targeting the correct module path (`src.answer_pipeline.get_anthropic_client`, not `anthropic.Anthropic`), avoiding mock leakage.

✅ **STRENGTH — Full evaluation pipeline with seven distinct test suites.** The project has more evaluation infrastructure than many production RAG systems: unit tests, golden tests, multi-turn tests, retrieval recall evaluation, RAGAS automated scoring, security red-team tests, and manual QA checklists.

✅ **STRENGTH — Scope gate has 100% precision on OOS classification.** `P=1.00, R=1.00, F1=1.00` for out-of-scope rejection means zero false positives — the assistant never answers an immigration or financial aid question as if it were policy.

🟠 **HIGH — The stored `m5_streamlit_test_report.json` has only 5/24 results.** The report file shows 5 `A0x` test cases, suggesting the report was run with `--limit 5`. The CLAUDE.md notes this file is tracked in git as a regression baseline. The stored baseline is incomplete and cannot serve as a reliable regression gate.

🟠 **HIGH — No CI/CD configuration.** There are no GitHub Actions workflows, no pre-commit hooks, and no automated test execution on push. The 100 unit tests cannot catch regressions introduced by commits without manual execution. For a multi-contributor course project this is a meaningful gap.

🟡 **MEDIUM — RAGAS context_precision values are `null` in the latest run.** `ragas_results.json` (timestamp `2026-03-31`) has `"context_precision": null` for all 20 per-case entries. The aggregate score 0.6994 comes from a previous run. The RAGAS runner may have a library compatibility issue with the latest `chromadb==1.5.0` or `ragas>=0.2.0`.

🟡 **MEDIUM — `run_m8_tests.py` has 4 known failures.** The M8 multimodal suite has 4/23 failures that are attributed to "synthetic test PDFs too short/unstructured." If these test cases aren't fixed or annotated as `xfail`, they will permanently show as failures and reduce confidence in the suite.

🟡 **MEDIUM — Multi-turn eval latency P95 is 27.5 seconds.** The `agent_test_report` shows `latency_p95_s: 27.51s`. While the typical answerable question takes ~8s, worst-case latency is high enough to cause timeout errors in browser-based sessions and potentially hit Streamlit's default `execution_timeout`.

🟢 **LOW — `test_constants.py` validates constant values are within expected ranges.** This is a useful regression guard that confirms threshold relationships (e.g., `WEAK_RETRIEVAL_THRESHOLD < UPLOAD_DISTANCE_THRESHOLD`). Well done.

🟢 **LOW — `faithfulness: NaN` for 2 RAGAS cases.** Questions 8 and 18 produce `NaN` faithfulness because RAGAS cannot decompose enumerated-list answers into claims. This should be documented as a known RAGAS limitation and those cases should use a different metric or be excluded from the mean.

---

## 7. Deployment

🔴 **CRITICAL — No `.dockerignore` (see Security section §4).**

🟠 **HIGH — `.venv/` (1.5 GB) would be included in Docker build context.** Without `.dockerignore`, every `docker build` transmits 1.5 GB to the Docker daemon unnecessarily. The Dockerfile installs dependencies from `requirements.txt` inside the image anyway, making the local `.venv/` irrelevant and wasteful.

🟡 **MEDIUM — Chroma index is committed to git (34 binary files).** The `index/chroma/` directory is committed so that the deployed container has a pre-built index without running `python -m src.ingest`. This works for the current 15-source corpus but will cause git history bloat over time and complicates corpus updates (requires a new commit to update the index). A better pattern is to build the index at container startup or mount it as a volume.

🟡 **MEDIUM — Docker image runs as root.** The `Dockerfile` has no `USER` directive, so the Streamlit process runs as root inside the container. This violates the principle of least privilege.

**Fix:** Add before `ENTRYPOINT`:
```dockerfile
RUN useradd -m -u 1000 appuser && chown -R appuser /app
USER appuser
```

🟡 **MEDIUM — No resource limits in `docker-compose.yml`.** The compose file has no `mem_limit`, `cpus`, or `restart: on-failure` settings. An OOM condition would silently kill the container.

🟢 **LOW — `--browser.gatherUsageStats=false` in the Streamlit entrypoint** is correct to prevent telemetry in production. Good.

🟢 **LOW — Health check is present.** `HEALTHCHECK --interval=30s --timeout=10s --retries=3 CMD curl -f http://localhost:8501/_stcore/health` is production-ready. Good.

---

## 8. Performance & Cost

| Metric | Value | Source |
|--------|-------|--------|
| Mean latency (answerable) | 8.26s | `agent_test_report.json` |
| P95 latency | 27.51s | `load_test_report.json` |
| Throughput | 0.104 QPS | `load_test_report.json` |
| RAGAS faithfulness | 0.71 | `ragas_results.json` |
| RAGAS context precision | 0.70 | `m11_performance_measurement.md` |
| Retrieval recall@4 | 0.962 (51/53) | `retrieval_eval_report.json` |
| Scope gate precision | 1.00 | `m11_performance_measurement.md` |

✅ **STRENGTH — OOS rejections have 0ms API cost.** The deterministic Layer 1 gate catches all unambiguous OOS queries without a single API call. For a high-traffic scenario, this would be a significant cost saving.

✅ **STRENGTH — Embedding cache hit rate is high for repeat queries.** The `BoundedEmbeddingCache` eliminates OpenAI API calls for repeated or similar questions, important for demo scenarios where the same questions are asked multiple times.

🟠 **HIGH — Layer 2 scope check is an unintended per-turn Anthropic call** (see §3). This adds ~$0.005–0.01 per multi-turn question beyond turn 1. For 100 daily users with 3-turn average sessions, this is ~$1–2/day in unnecessary API calls — minor now but notable at scale.

🟡 **MEDIUM — Follow-up suggestions add ~1s and one Anthropic call per answer.** With `SUGGESTION_MAX_TOKENS=120` and `SUGGESTION_TIMEOUT=10s`, this is a best-effort call that gracefully returns `[]` on failure. The cost is acceptable but suggestions are only shown after the streaming response completes, adding perceptible latency before they appear.

🟡 **MEDIUM — Two-round retrieval adds up to 2 extra API calls for weak queries.** When triggered (L2 > 1.05), this adds a 60-token Anthropic reformulation call + a second OpenAI embedding. Given the corpus is small (177 chunks), most queries don't hit this path, but there is no monitoring to track how often round 2 fires in production.

🟢 **LOW — `DEFAULT_TOP_K=6` and `BOOSTED_TOP_K=10` are reasonable.** With 177 total chunks, returning 6–10 per query includes ~3–6% of the corpus. This is a high recall strategy — appropriate given that false negatives (not finding relevant policy) are worse than including some irrelevant context.

---

## 9. Data Quality

🟡 **MEDIUM — `page_or_anchor` is `""` for all 177 official chunks.** This is marked as a "Phase 2 concern" in `ingest.py`. The citation format becomes `[Source Title — Section — ]` with a trailing blank — visually inconsistent. For text-based sources without natural page numbers, using an anchor ID derived from the section heading (e.g., slugified section name) would be more informative.

🟡 **MEDIUM — Section heading assignment uses a linear scan.** `assign_section()` in `ingest.py` iterates through all headings for every paragraph. For large documents this is O(paragraphs × headings). Given the current corpus size (≤572 chars per paragraph) this is fine, but it would fail on large PDFs.

🟢 **LOW — PDF upload chunking duplicates `ingest.py` paragraph-splitting logic.** `chunk_pdf_pages()` in `pdf_utils.py` contains a near-identical copy of the paragraph merging logic from `ingest.py`. These should share a `split_paragraphs(body: str) → list[str]` utility function.

🟢 **LOW — The `source_registry.csv` `official_url` column is optional but `resolve_official_url()` raises `ValueError` if neither CSV nor file header has a URL.** This is a good hard failure — it prevents silent empty URLs in production — but could be improved with a validation step at ingest start rather than failing mid-run.

---

## 10. Findings Summary Table

| # | Severity | Category | Finding |
|---|----------|----------|---------|
| F-01 | 🔴 CRITICAL | Security/Deploy | Missing `.dockerignore` — `.env` API keys baked into Docker image |
| F-02 | 🟠 HIGH | Security | Source text rendered via `unsafe_allow_html` without HTML escaping — XSS vector for uploaded PDFs |
| F-03 | 🟠 HIGH | RAG/Cost | Layer 2 scope check fires unconditionally on every multi-turn question |
| F-04 | 🟠 HIGH | App/Logic | Streaming fallback `run_pipeline()` call omits `conversation_history` |
| F-05 | 🟠 HIGH | Testing | Stored M5 regression baseline has only 5/24 results (run with `--limit 5`) |
| F-06 | 🟠 HIGH | Deploy | `.venv/` (1.5GB) included in Docker build context |
| F-07 | 🟠 HIGH | Deploy | No CI/CD configuration — tests not enforced on commit |
| F-08 | 🟡 MEDIUM | RAG/Quality | `page_or_anchor` is always `""` for all official source chunks |
| F-09 | 🟡 MEDIUM | RAG/Quality | Chunk deduplication uses 80-char text prefix — fragile key |
| F-10 | 🟡 MEDIUM | Security | `LOG_LEVEL` env var not wired to `configure_logging()` |
| F-11 | 🟡 MEDIUM | Security | Upload validation checks only page 1 for UNC Charlotte markers |
| F-12 | 🟡 MEDIUM | Deploy | Docker container runs as root (no `USER` directive) |
| F-13 | 🟡 MEDIUM | Deploy | Chroma index committed as binary blobs — git history bloat |
| F-14 | 🟡 MEDIUM | Code Quality | `app.py` 705 lines — rendering helpers should be in `src/ui_helpers.py` |
| F-15 | 🟡 MEDIUM | Code Quality | PDF chunking logic duplicated between `ingest.py` and `pdf_utils.py` |
| F-16 | 🟡 MEDIUM | Testing | RAGAS context_precision null in latest run — possible library regression |
| F-17 | 🟡 MEDIUM | Testing | M8 suite has 4 known failures — should be `xfail` annotated |
| F-18 | 🟢 LOW | RAG | `top_k` from tool input has no server-side cap |
| F-19 | 🟢 LOW | Code Quality | `_INDEX_DIR` computed twice in `app.py` |
| F-20 | 🟢 LOW | Data Quality | `chunk_pdf_pages()` copies paragraph-split logic from `ingest.py` |

---

## 11. Recommended Fixes (Priority Order)

### Immediate (before any production deployment)

**F-01 — Create `.dockerignore`:**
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
*.md
```

**F-02 — HTML-escape source text before rendering:**
```python
# app.py — both citation viewer blocks
import html as _html
st.markdown(
    f'<div class="source-text-viewer">'
    f'{_html.escape(_src_text[:SOURCE_TEXT_PREVIEW_LEN])}'
    f'</div>',
    unsafe_allow_html=True,
)
```

**F-04 — Pass `conversation_history` in streaming fallback (app.py ~line 581):**
```python
_fb = run_pipeline(
    question,
    collection=_load_chroma_collection(),
    embedding_cache=st.session_state["embedding_cache"],
    upload_collection=...,
    upload_filename=...,
    mode=_pipeline_mode,
    conversation_history=st.session_state.conversation_history,  # ADD THIS
)
```

### Short-term (within a sprint)

**F-03 — Fix Layer 2 scope check to not fire on every multi-turn question:**

In `classify_query_scope()`, remove lines 331–333:
```python
# DELETE THIS BLOCK — it fires an unnecessary API call on every turn with history
if conversation_history:
    if not _context_scope_check(question, conversation_history):
        return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None
```
The targeted calls on lines 309–320 (for `_OOS_WORDS_ISSO_RE` and `_OOS_WORDS_GENERIC_RE`) are the correct placement. The blanket check at line 331 is an unintended regression.

**F-05 — Re-run and commit the full M5 test suite:**
```bash
python eval/run_m5_streamlit_tests.py  # no --limit flag
git add eval/m5_streamlit_test_report.csv eval/m5_streamlit_test_report.json
git commit -m "eval: regenerate full M5 baseline (24/24)"
```

**F-10 — Wire LOG_LEVEL to configure_logging (app.py):**
```python
configure_logging(level=os.getenv("LOG_LEVEL", "INFO"))
```

**F-12 — Add non-root user to Dockerfile:**
```dockerfile
RUN useradd -m -u 1000 appuser && chown -R appuser /app
USER appuser
```

### Medium-term (quality improvements)

**F-08 — Populate `page_or_anchor` for official sources.** Use section heading slugification as a meaningful anchor (e.g., `"probation-requirements"`) rather than leaving it blank. This gives citations a useful third segment.

**F-14 — Extract rendering helpers from `app.py`.** Move `_render_citations`, `_render_citation_bar`, `_render_confidence_badge`, and `_render_assistant_msg` to `src/ui_helpers.py`. This makes `app.py` a pure orchestration file (<200 lines) and makes the rendering logic testable.

**F-15 — Extract shared paragraph-split logic.** Create `src/text_utils.py`:
```python
def split_paragraphs(body: str) -> list[str]:
    """Shared paragraph splitting used by both ingest and pdf_utils."""
    ...
```

**F-07 — Add GitHub Actions CI.** Minimal workflow:
```yaml
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.12' }
      - run: pip install -r requirements.txt
      - run: python -m pytest tests/ -v
```

---

## Summary

This is a well-engineered RAG system for a course project, demonstrating production-quality patterns in several areas: the forced-tool-calling architecture, metadata-driven citation construction, bounded caches, custom exception hierarchy, and comprehensive evaluation infrastructure. The test suite (100 unit tests, 7 eval suites, red-team testing) significantly exceeds what is typical for academic projects.

The most important issues to fix before any public deployment are:
1. The missing `.dockerignore` (API keys would be baked into Docker images)
2. XSS via unsanitized source text in HTML rendering
3. The streaming fallback losing conversation history context
4. The unintended Layer 2 per-turn API call adding latency and cost

The architecture is sound and all identified issues are fixable without structural changes.
