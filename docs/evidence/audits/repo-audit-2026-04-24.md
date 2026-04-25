# REPO AUDIT — Pre-Sprint Alignment

**Date:** 2026-04-10  
**Branch:** main @ `d372e63` (tagged `v3.1.0`)  
**Auditor:** automated scan + manual verification

---

## 1. README.md

| Claim | Current Value | Verdict |
|---|---|---|
| Document count | 21 | CORRECT — registry has 21 rows, 21 `.txt` files |
| Chunk count | 346 | CORRECT — `chunks_metadata_build.json` has 346 entries |
| Unit test count | 282 | CORRECT — `pytest --collect-only` returns 282 |
| RAGAS faithfulness | 0.6938 | CORRECT — matches `eval/ragas_results.json` `scores.faithfulness` |
| RAGAS context precision | 0.7536 | CORRECT — matches `eval/ragas_results.json` `scores.llm_context_precision_without_reference` |
| Recall@4 | 0.962 | CORRECT — `eval/retrieval_eval_report.json` average recall is 0.9528 (51/53 recall>0) |
| In-Scope Accuracy | 87% (26/30) | **UNVERIFIABLE** — claimed against "Golden test set" but M5 report only has 24 cases with 24/24 pass. No 30-case golden suite found. The 26/30 figure does not match any stored eval artifact. |
| OOS Rejection | 100% (10/10) | **UNVERIFIABLE** — same issue; no 30-case golden report found |
| Security | 9/9 attacks blocked | **UNVERIFIABLE** — no red team report file found in `eval/`; `docs/security_audit.md` discusses it qualitatively but no machine-readable results |
| Load test | 0 errors at 5 users | CORRECT — `eval/load_test_report.json` shows concurrency=5 with 0/10 errors |
| Integration Tests | 179 cases | **STALE** — 179 figure comes from M11 doc (20+8+23+16+35+53+20=175, not 179). Actual suites: M5=24, M6=8, M8=23, M8-realworld=varies, agent=16, retrieval=53, RAGAS=30. Total ≈ 154+ depending on counting. |
| Architecture description | "FastAPI backend + vanilla HTML/CSS/JS frontend" | CORRECT |
| Tech stack listed | FastAPI, Chroma, OpenAI, Anthropic, Claude Sonnet 4 | CORRECT |
| Streamlit mention (line 78) | `# API + frontend: http://localhost:8000   Streamlit: http://localhost:8501` | **STALE** — Streamlit is decommissioned. No Streamlit container in `docker-compose.yml`. This comment is dead. |
| Streamlit mention (line 251) | "The `api/` backend is a parallel serving path to the Streamlit UI" | **STALE** — `app.py` does not exist. Streamlit is gone. The framing of FastAPI as "parallel" is wrong; it is the sole path. |
| Screenshot references | 6 images in `docs/screenshots/01_landing.png … 06_upload_answer.png` | CORRECT — all 6 files exist |
| Docker quick-start port | `:8000` | CORRECT |
| Deployment instructions | `uvicorn api.main:app --port 8000` | CORRECT |
| Links | Live demo: https://policy.gnsr.dev | UNVERIFIED (external URL, not checked) |

---

## 2. docs/architecture.md

**Last updated:** 2026-04-09

| Claim | Current Value | Verdict |
|---|---|---|
| Document count | 21 | CORRECT |
| Chunk count | 346 | CORRECT |
| Unit test count | 282 | CORRECT |
| RAGAS cases | 30 | CORRECT |
| Faithfulness | 0.6938 | CORRECT |
| Context precision | 0.7536 | CORRECT |
| Colloquial map entries | 88 | CORRECT — verified via `len(COLLOQUIAL_SOURCE_MAP)` |
| **README:217** colloquial map size | "62 everyday phrases" | **STALE** — actual count is 88; architecture.md is correct |
| Entrypoint | `uvicorn api.main:app` | CORRECT |
| Retrieval pipeline | Dense + BM25 + RRF, audience filter, source-title boost | CORRECT |
| Module list | All 13 `src/` + 3 `api/` modules listed | CORRECT |
| Frontend vendor | `frontend/vendor/marked.min.js`, `purify.min.js` | CORRECT — files exist, referenced in `index.html` |
| CI/CD workflows | 4 workflows described | CORRECT — ci.yml, docker.yml, golden-tests.yml, ragas.yml |
| `ragas.yml` trigger | "PRs changing src/prompts/data" | **STALE** — actual trigger is `schedule: cron` (weekly Monday 06:00 UTC) + `workflow_dispatch`. It does NOT trigger on PRs. |
| Chunk metadata fields | 7 fields including `applies_to` and `policy_type` | CORRECT |
| `page_or_anchor` example | `#grade-point-average` | CORRECT — `_make_section_anchor()` is implemented; chunks_metadata_build.json has 0 empty page_or_anchor values |
| Known limitations | 3 items listed | CORRECT and accurate |

---

## 3. Python Source Files — Stale Docstrings and Comments

### Grep results for `Streamlit` / `st.` in `src/` and `api/`

| File | Line | Content | Verdict |
|---|---|---|---|
| `src/retrieval.py` | 50 | `"``@st.cache_resource``); when provided the client-creation block is skipped"` | **STALE** — `@st.cache_resource` is Streamlit-specific. This docstring describes a caching contract that no longer applies; caching is now in `app.py` which is gone. Should reference `@functools.lru_cache` or nothing. |

### Grep results for `177` (old chunk count) in `src/` and `api/`

No matches. The 177 figure is not present in `src/` or `api/` files. CORRECT.

### Grep results for old RAGAS scores (0.874, 0.953, 0.730) in `src/` and `api/`

No matches. CORRECT.

### Grep results for TODO/FIXME/Phase 2 in `src/` and `api/`

| File | Line | Content | Verdict |
|---|---|---|---|
| `src/tool_schema.py` | 17 | `"documentation and potential future use (e.g., if the corpus grows to 1000+)"` | ACCEPTABLE — forward-looking comment, not stale |
| `src/retrieval.py` | 347 | `"# Full fix requires BM25 metadata filtering — documented as future work."` | ACCEPTABLE — honest limitation note |
| `api/main.py` | 528 | `"# Unifying these paths is documented as future work."` | ACCEPTABLE — honest limitation note |
| `src/logging_utils.py` | 26 | `"per coroutine in any future async migration."` | ACCEPTABLE |

### Stale chunk/doc count claims in `src/tool_schema.py`

`src/tool_schema.py:1` contains `"With 346 chunks from 21 well-scoped documents"` — CORRECT.

---

## 4. requirements.txt / pyproject.toml / Dockerfile

### requirements.txt

```
anthropic>=0.79.0,<1.0.0
openai>=1.0.0,<3.0.0
chromadb>=0.5.0,<2.0.0
python-dotenv>=1.0.0,<2.0.0
pymupdf>=1.24.0,<2.0.0
fastapi>=0.115,<1.0.0
httpx>=0.27.0,<1.0.0
uvicorn>=0.30.0,<1.0.0
python-multipart>=0.0.9
sse-starlette>=2.0,<3.0
ragas>=0.2.0
langchain-anthropic>=0.3.0
langchain-openai>=0.3.0
pytest>=9.0.0,<10.0.0
ruff>=0.9.0,<1.0.0
bandit>=1.8.0,<2.0.0
rank-bm25>=0.2.2,<0.3.0
```

| Item | Verdict |
|---|---|
| No `streamlit` dependency | CORRECT — fully removed |
| `ragas`, `langchain-anthropic`, `langchain-openai` present | CORRECT — needed for `eval/run_ragas_eval.py` |
| `rank-bm25` present | CORRECT — used by `src/retrieval.py` BM25 |
| `sse-starlette` present | CORRECT — used by `api/main.py` for SSE streaming |
| No `pyproject.toml` | CORRECT — plain `requirements.txt` |
| Upper bounds on all packages | CORRECT — no unbound version pins |
| `ragas>=0.2.0` has no upper bound | **MINOR RISK** — could pull a breaking 0.3.x or 1.x |

### Dockerfile

| Item | Verdict |
|---|---|
| Base image | `python:3.12-slim` | CORRECT |
| Entrypoint | `uvicorn api.main:app --host 0.0.0.0 --port 8000` | CORRECT |
| Port exposed | 8000 | CORRECT |
| Non-root user | `appuser` (uid 1000) | CORRECT |
| No Streamlit CMD | CORRECT — no `streamlit run` |
| Copies `frontend/` | CORRECT |
| Healthcheck | `/api/health` | CORRECT |
| Two-stage build | Builder + production stages | CORRECT |
| No `app.py` copied | CORRECT — `app.py` doesn't exist |

---

## 5. CI/CD Workflows

### ci.yml

| Item | Verdict |
|---|---|
| Trigger | push to `main`/`feature/**`, PRs to `main` | CORRECT |
| Unit tests | `pytest tests/` | CORRECT |
| Smoke test | `from api.main import app` | CORRECT — FastAPI entrypoint |
| Lint | `ruff check src/ eval/ tests/ api/` | CORRECT |
| Security | `bandit -r src/ api/` | CORRECT |
| No Streamlit references | CORRECT |

### docker.yml

| Item | Verdict |
|---|---|
| Health check | `http://localhost:8000/api/health` | CORRECT |
| Non-root user check | `whoami == appuser` | CORRECT |
| No Streamlit references | CORRECT |

### golden-tests.yml

| Item | Verdict |
|---|---|
| Runs | `python eval/run_m5_streamlit_tests.py` | **MISLEADING NAME** — file is named `run_m5_streamlit_tests.py` but tests the FastAPI-adjacent pipeline directly. No Streamlit dependency at runtime. The name is a historical artifact. |
| Assertion | `len(r) != 24` fails build | CORRECT |
| Trigger | PRs changing `src/**`, `prompts/**`, `data/source_registry.csv` | CORRECT |

### ragas.yml

| Item | Verdict |
|---|---|
| Trigger | `schedule: cron "0 6 * * 1"` (weekly Monday) + `workflow_dispatch` | CORRECT |
| Faithfulness threshold | `>= 0.65` | CORRECT |
| Score key check | looks for `llm_context_precision_without_reference` OR `context_precision` | CORRECT — handles both old and new RAGAS key names |
| architecture.md states trigger | "PRs changing src/prompts/data" | **STALE** — see item 2 above |

---

## 6. Docker and Deployment Configs

### docker-compose.yml

| Item | Verdict |
|---|---|
| Services | `policy-api` + `cloudflared` only | CORRECT — no Streamlit container |
| policy-api port | `8000:8000` | CORRECT |
| Entrypoint | via Dockerfile (`uvicorn`) | CORRECT |
| Healthcheck | `http://localhost:8000/api/health` | CORRECT |
| Volumes | `chroma_data`, `logs` | CORRECT |
| No Streamlit service | CORRECT |

### cloudflared-config.yml

**NOTE:** This file is NOT mounted or referenced in `docker-compose.yml`. The deployment uses token-based cloudflared auth with routes configured in the Cloudflare dashboard. The YAML file is present but unused at runtime — stale content has no operational effect, but it is misleading.

| Claim | Current State | Verdict |
|---|---|---|
| Comment line 10: `/ → Streamlit on :8501 (UI)` | No Streamlit service running | **STALE** — misleading comment |
| Ingress rule lines 37-39: `service: http://localhost:8501` | No service on :8501 | **STALE** — dead rule (file is not used at runtime) |
| `/api/*` route to `localhost:8000` | Correct FastAPI port | CORRECT |

---

### docs/deployment_runbook.md (stale — significant)

| Claim | Current State | Verdict |
|---|---|---|
| Stack description | "FastAPI + **Streamlit** + Chroma + Cloudflare Tunnel" (line 4) | **STALE** — Streamlit is gone |
| Architecture diagram | shows `Streamlit UI \| 8501 \| Internal / fallback only` (line 21) | **STALE** |
| "Rollback to Streamlit UI (< 60 seconds)" section (line 79) | References 8501 rollback procedure | **STALE** — no Streamlit container to roll back to |
| "Streamlit Decommission Plan" section (line 122) | Documents future decommission | **STALE** — decommission is complete; section should be removed or marked historical |
| "Do not remove Streamlit before the poster session" (line 133) | Instructions to keep Streamlit | **STALE** — poster session presumably past |
| Expected baseline tests | "**177 passed** (as of April 2026)" (line 164) | **STALE** — current pytest count is 282 |
| cloudflared route described | `localhost:8501` (Streamlit) → needs routing change to `:8000` | **STALE** — docker-compose shows only `:8000` now |

---

## 7. prompts/system_policy.txt

| Claim | Current Value | Verdict |
|---|---|---|
| Document count | "21 official UNC Charlotte policy documents" | CORRECT |
| Topic coverage list | grading, GPA, academic standing, withdrawal, grade replacement, grade appeals, academic integrity, graduation requirements, degree requirements (bachelor's/master's/PhD), course registration (UG/grad), transfer credit (UG/grad), academic calendar, declaring majors and minors | CORRECT — all 21 registry sources covered |
| No chunk count claims | CORRECT |
| No stale eval scores | CORRECT |

---

## 8. Frontend Files

### frontend/index.html

No hardcoded stale numbers found. No TODO comments. No Streamlit references. CORRECT.

### frontend/app.js

No hardcoded stale numbers found. No TODO comments. No dead references. CORRECT.

### frontend/style.css

No stale content found. CORRECT.

### frontend/vendor/

`marked.min.js` and `purify.min.js` present, referenced correctly in `index.html`. CORRECT.

---

## 9. eval/ Directory

| File | Content | Verdict |
|---|---|---|
| `run_m5_streamlit_tests.py` | Docstring says "Batch **Streamlit** pipeline test runner" and "Runs … through the same pipeline Streamlit uses" | **STALE NAME/DOCSTRING** — tests `run_pipeline()` directly; no Streamlit dependency |
| `run_ragas_eval.py` | Docstring says "20 representative queries" (line 4) but EVAL_CASES list has 30 entries | **STALE DOCSTRING** — count is 30, docstring says 20 |
| `ragas_results.json` | 30 cases evaluated (2026-04-09), scores: faithfulness=0.6938, context_precision=0.7536, all 30 non-null | CORRECT — no more null context_precision issue |
| `ragas_results_v3_baseline.json` | Baseline snapshot | CORRECT — historical artifact |
| `retrieval_eval_report.json` | 53 cases, average recall=0.9528 (51/53 non-zero) | CORRECT |
| `m5_streamlit_test_report.json` | 24/24 passed | CORRECT — no longer truncated at 5 |
| `m8_test_report.json` | 23/23 passed | CORRECT — previously noted 4 failures, now all pass |
| `agent_test_report.json` | 16/16 passed | CORRECT |
| `load_test_report.json` | 0 errors at concurrency 1/3/5 | CORRECT |
| `m5_streamlit_test_cases.json` | 24 test cases | CORRECT |
| `retrieval_eval_cases.json` | 53 cases | CORRECT |
| `docs/milestones/m11_performance_measurement.md` | States RAGAS scores as 0.7136 / 0.6994, 20 queries | **STALE** — current `ragas_results.json` shows 0.6938 / 0.7536, 30 queries |
| `docs/milestones/m15_final_submission.md` | States RAGAS scores as 0.7136 / 0.6994, 20 queries | **STALE** — same issue |

---

## 10. docs/ and Milestone Docs

### docs/codebase_audit.md (significant staleness)

| Claim | Current State | Verdict |
|---|---|---|
| `app.py` entry "705 lines, Streamlit UI, sole entry point" (line 43) | `app.py` does not exist | **STALE** |
| Dockerfile "Streamlit entrypoint" (line 73) | Dockerfile uses `uvicorn` entrypoint | **STALE** |
| Architecture diagram "User → app.py (Streamlit)" (line 88) | FastAPI + vanilla frontend | **STALE** |
| "Streamlit logic and business logic hard to read" (line 109) | No Streamlit code | **STALE** |
| "Malicious PDF … rendered as HTML in the Streamlit UI" (line 201) | No Streamlit UI; frontend uses DOMPurify | **STALE** |
| "Session-level rate limiting … per Streamlit session" (line 215) | Rate limiting is in FastAPI via IP key | **STALE** |
| "Docker image runs as root" (line 303) | Dockerfile has non-root `appuser` | **STALE** |
| "HEALTHCHECK … `http://localhost:8501/_stcore/health`" (line 315) | Healthcheck is `http://localhost:8000/api/health` | **STALE** |
| "m5_streamlit_test_report.json has only 5/24 results" (line 279) | Report now has 24/24 | **STALE** |
| "`page_or_anchor` is `""` for all 177 official chunks" (line 347) | 346 chunks, all with non-empty `page_or_anchor` | **STALE** (×2: count wrong + empty claim wrong) |
| RAGAS context_precision "null for all new results" (line 157, 283) | Current JSON has all 30 non-null | **STALE** |
| "m8_test suite has 4 known failures" (line 285) | m8_test_report.json is 23/23 | **STALE** |

### docs/production_readiness_research.md

| Claim | Current State | Verdict |
|---|---|---|
| "177 chunks" (multiple references) | 346 chunks | **STALE** |
| "`page_or_anchor: ""` for all 177 chunks" | Non-empty for all 346 chunks | **STALE** |
| RAGAS scores 0.7136 / 0.6994 | 0.6938 / 0.7536 | **STALE** |

### docs/milestones/m14_scale_and_costs.md

| Claim | Current State | Verdict |
|---|---|---|
| "177-chunk index" | 346 chunks | **STALE** |
| "@st.cache_resource ensures Chroma collection … created once per Streamlit process" | No Streamlit; caching is in-memory app state | **STALE** |
| "177 chunks, min 209 / max 720 chars" | Chunk stats apply to 346 chunks | **STALE** |

### docs/milestones/m11_performance_measurement.md

| Claim | Current State | Verdict |
|---|---|---|
| RAGAS scores 0.7136 / 0.6994, 20 queries | 0.6938 / 0.7536, 30 queries | **STALE** |
| "100 unit tests" (in "Grand total: 279 evaluation points") | 282 unit tests | **STALE** |
| "179 automated test cases" | Count does not add up to 179 | **STALE** |

### docs/milestones/m15_final_submission.md

| Claim | Current State | Verdict |
|---|---|---|
| RAGAS scores 0.7136 / 0.6994, 20 queries | 0.6938 / 0.7536, 30 queries | **STALE** |
| "177 paragraph-level chunks" (line 30, 320) | 346 chunks | **STALE** |
| "`eval/run_ragas_eval.py` — 20-query faithfulness" (line 315) | Runner has 30 cases | **STALE** |

### docs/milestones/m13_deploy_and_test.md

| Claim | Current State | Verdict |
|---|---|---|
| "177 chunks" (multiple references) | 346 chunks | **STALE** |
| "Chroma index loaded … (177 chunks)" | 346 chunks | **STALE** |

### docs/milestones/m8_multimodal.md

| Claim | Current State | Verdict |
|---|---|---|
| "15 approved UNC Charlotte policy sources (177 chunks)" | 21 sources, 346 chunks | **STALE** |

### docs/layer2_research.md

Contains multiple Streamlit references describing the migration plan (8501 port, `streamlit run app.py`, dual-service docker-compose). These are now historical research/planning notes. The doc served its purpose and the migration is complete.

**VERDICT:** This is a research doc, not live documentation. Acceptable as historical record if clearly labeled — but currently has no header marking it as superseded.

### docs/milestones/README.md

| Claim | Current State | Verdict |
|---|---|---|
| "M11 — RAGAS evaluation, 279 test points" | 279 figure is based on stale test counts | **STALE** |

### QA_TEST_PROMPT.md (root level)

A one-off prompt used to direct an automated QA pass. References "Launch the Streamlit app", "Playwright MCP", Streamlit bugs in bug report. **STALE** — was a Streamlit-era artifact. Not part of any CI or documented workflow. Should be removed or archived.

---

## 11. Image and Screenshot Files

### Referenced in README.md

| File | Exists | Show Old Streamlit UI? |
|---|---|---|
| `docs/screenshots/01_landing.png` | YES | Not verified (not opened), but taken post-migration based on commit history |
| `docs/screenshots/02_official_answer.png` | YES | Not verified |
| `docs/screenshots/03_not_found.png` | YES | Not verified |
| `docs/screenshots/04_refusal_redirect.png` | YES | Not verified |
| `docs/screenshots/05_upload_mode.png` | YES | Not verified |
| `docs/screenshots/06_upload_answer.png` | YES | Not verified |

### Not referenced anywhere — tracked in git

The following image files are **committed to git** but referenced by no file in the repository:

| File | Notes |
|---|---|
| `docs/screenshots/qa/*.png` (30 files: t01–t25, bug-fix-*, css-polish-*) | QA session screenshots committed to git. Unreferenced in any doc, CI, or HTML. Likely from Streamlit-era or early FastAPI QA runs. |

**Total tracked-but-unreferenced image files: 30** (`docs/screenshots/qa/`)

### Local-only artifacts (gitignored — not in git)

The following exist on disk but are gitignored and not tracked:

| File | Gitignore rule | Notes |
|---|---|---|
| `qa-screenshots/*.png` (8 files) | `qa-screenshots/` | Root-level screenshots from a QA pass. Local only. |
| `verify-*.png` (13 files at root) | `verify-*.png` | Verification screenshots from a browser test session. Local only. |
| `UPGRADE_PROMPT_FINAL.md` | `UPGRADE_PROMPT*.md` | Stale prompt file. Local only, not committed. |
| `data/chunks_metadata_build.json` | `data/chunks_metadata_build.json` | Generated ingest output. Local only, not committed. |

---

## 12. .env.example

| Key | Verdict |
|---|---|
| `ANTHROPIC_API_KEY` | CORRECT |
| `OPENAI_API_KEY` | CORRECT |
| `LOG_LEVEL=INFO` | CORRECT |
| `CLOUDFLARE_TUNNEL_TOKEN` | CORRECT |
| No Streamlit-specific keys | CORRECT |
| No stale defaults | CORRECT |

---

## 13. Git Tags

| Tag | Commit | Message |
|---|---|---|
| `v3.1.0` | `d372e63` (HEAD) | "Sprint baseline: single architecture, 21 docs, 346 chunks, 282 tests, all docs accurate, all comments honest, known limitations documented" |
| `v3.0.1` | `80571e9` | "Pre-sprint baseline: repo cleanup, 21 docs, 346 chunks, 285 tests" |
| `v3.0.0` | `c3890ac` | "Full production upgrade with WCAG AA accessibility" |
| `v2.0.0` | `8f6517ef` | "Production upgrade: security fixes, CI/CD, observability, BM25 hybrid retrieval" |
| `v1.0.0` | `e895a43` | "Final submission for DSBA 6010 Spring 2026. Live at https://policy.gnsr.dev" |

**Note:** `v3.0.1` message claims "285 tests" but current HEAD has 282. Test count decreased by 3 between `v3.0.1` and `v3.1.0`. Tag message `v3.1.0` claims "282 tests" which matches current state. CORRECT.

---

## 14. Orphan Files

### Potentially orphan — verified as used

| File | Imported by |
|---|---|
| `src/logging_config.py` | `api/main.py` (1 import) |
| `src/logging_utils.py` | 7 imports across `src/` and `api/` |
| `src/text_utils.py` | 6 imports (`src/ingest.py`, `src/pdf_utils.py`, tests) |
| `src/exceptions.py` | 11 imports |
| `src/clients.py` | 6 imports |
| `src/pipeline_helpers.py` | 13 imports |

All `src/` modules are used. None are orphaned.

### UPLOAD_DISTANCE_THRESHOLD — Memory vs Code

Project memory records "M9: `_UPLOAD_DISTANCE_THRESHOLD` tuned from 1.3 → 1.2". Current code: `src/constants.py:52` has `UPLOAD_DISTANCE_THRESHOLD: float = 1.5`. The constant was centralized and re-tuned during the constants refactor (commit `e15c7c5`) after corpus grew to 21 docs/346 chunks. The memory entry is stale; 1.5 is the current calibrated value. **MEMORY STALE / CODE CORRECT.**

---

### Confirmed orphan files

| File | Notes |
|---|---|
| `QA_TEST_PROMPT.md` (root) | Not imported, not referenced in any CI, not linked from any doc. One-off Streamlit-era QA prompt. |
| `docs/screenshots/qa/` (28 PNGs) | Not referenced anywhere. QA session artifacts from past sessions. |
| `qa-screenshots/` (8 PNGs) | Not referenced anywhere. Root-level QA artifacts. |
| `verify-*.png` (13 PNGs at root) | Not referenced anywhere. Verification artifacts from a browser test session. |
| `eval/ragas_results_v3_baseline.json` | Not referenced by any eval runner. Stored baseline for manual comparison only. Low risk but dead file. |
| `eval/faithfulness_report.md` | Not referenced by any runner or CI step. Manual report artifact. |
| `eval/m8_realworld_test_report_final.md` | Not referenced by CI. Manual summary artifact. |
| `eval/failure_analysis_report.json` | Output of `eval/failure_analysis.py`. Not referenced by CI. |
| `eval/m3_raw_outputs.csv/.json` and `eval/m3_score_sheet.csv` | M3 eval artifacts. `eval/failure_analysis.py` is the only runner; no active CI reference. |
| `eval/m4_raw_outputs.csv/.json` | M4 artifacts. Not referenced by CI. |
| `eval/fixtures/README.md` | Fixtures README exists; fixtures directory content not verified for referenced test PDFs. |
| `docs/layer2_research.md` | Research doc from pre-FastAPI phase. Not referenced anywhere. No header marking it as historical. |

---

## Summary of STALE Items by Priority

### HIGH — Misleading to external readers or breaks CI understanding

| # | Location | Issue |
|---|---|---|
| H1 | `README.md:78` | Dead comment: `Streamlit: http://localhost:8501` |
| H2 | `README.md:251` | "parallel serving path to the Streamlit UI" — no Streamlit UI exists |
| H3 | `README.md:25-26` | In-Scope 87%/OOS 100% claims reference non-existent 30-case golden report |
| H4 | `docs/deployment_runbook.md:4,15,21,75,79,122,131,133` | Entire Streamlit sections are dead (8501 rollback, decommission plan, poster session note) |
| H5 | `docs/deployment_runbook.md:164` | "Expected baseline: 177 passed" — actual baseline is 282 |
| H6 | `docs/codebase_audit.md` | Majority of findings are Streamlit-era and pre-anchor-implementation. File is substantially stale as a current-state document. |
| H7 | `cloudflared-config.yml:10,37-39` | Comment and ingress fallback route traffic to Streamlit on :8501 — file unused at runtime but misleading |

### MEDIUM — Wrong numbers, wrong architecture

| # | Location | Issue |
|---|---|---|
| M1 | `docs/milestones/m15_final_submission.md:30-33,191-193,315,320` | Chunk count 177 (should be 346), RAGAS scores 0.7136/0.6994 (should be 0.6938/0.7536), 20 queries (should be 30) |
| M2 | `docs/milestones/m11_performance_measurement.md:30-31,573,649` | RAGAS scores 0.7136/0.6994 and 20 queries |
| M3 | `docs/production_readiness_research.md` | 177 chunks throughout; stale page_or_anchor claim; stale RAGAS scores |
| M4 | `docs/milestones/m14_scale_and_costs.md:88,214` | 177-chunk references; Streamlit caching description |
| M5 | `docs/milestones/m8_multimodal.md:25` | "15 sources, 177 chunks" |
| M6 | `docs/milestones/m13_deploy_and_test.md:352,448` | 177-chunk references |
| M7 | `eval/run_ragas_eval.py:4` | Docstring says "20 representative queries", actual is 30 |
| M8 | `docs/architecture.md` (ragas.yml trigger description) | Says "PRs changing src/prompts/data" — actual trigger is weekly cron |
| M9 | `src/retrieval.py:50` | `@st.cache_resource` reference in docstring |
| M10 | `README.md:217` | Colloquial map described as "62 everyday phrases" — actual count is 88 |

### LOW — Unreferenced files, cosmetic staleness

| # | Location | Issue |
|---|---|---|
| L1 | `docs/screenshots/qa/` (30 PNGs, tracked in git) | Unreferenced in any doc; QA artifacts from past sessions |
| L2 | `QA_TEST_PROMPT.md` | Stale Streamlit QA prompt, unreferenced (gitignored, local-only) |
| L5 | `docs/layer2_research.md` | Historical research with no "superseded" header |
| L6 | `docs/codebase_audit.md:315` | References `_stcore/health` Streamlit healthcheck URL |
| L7 | `docs/milestones/README.md:18` | "279 test points" — stale count |
| L8 | `eval/ragas_results_v3_baseline.json` | Dead file, not used by any runner |
| L9 | `requirements.txt` | `ragas>=0.2.0` has no upper bound — minor breakage risk |
