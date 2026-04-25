# Milestone 15: Final Submission

**Course:** DSBA 6010 / ITIS 6010 — Large Language Models and Generative AI, Spring 2026
**Group:** 10 — UNC Charlotte Academic Policy Assistant
**Team:** Naga Sathwik Reddy Gona, Esha Mattoo
**Instructor:** Dr. Archit Parnami
**Date:** March 30, 2026

---

## 1. Project Summary

### 1.1 What We Built

A citation-first Retrieval-Augmented Generation (RAG) Q&A system that answers student questions about UNC Charlotte academic policies. Every answer is grounded in retrieved evidence from 21 official university policy documents, with structured citations that are guaranteed accurate — built from chunk metadata, never parsed from model output. The system operates in two modes: **Official Policies** searches the approved corpus, and **Uploaded PDF** lets users query an uploaded UNC Charlotte document.

### 1.2 The Problem

Students navigating academic policies (probation, grade replacement, graduation requirements, grade appeals) must currently search through multiple PDF documents across different university websites. Information is scattered, terminology varies between documents, and students often misinterpret policies without guidance.

### 1.3 Our Solution

A conversational interface at **https://policy.gnsr.dev** where students type natural-language questions and receive cited, evidence-grounded answers. The system handles follow-up questions with pronoun resolution, rejects out-of-scope queries safely with redirect links, and supports uploading additional university PDFs for ad-hoc analysis.

### 1.4 Key Metrics

> **Updated April 2026:** Metrics below updated to reflect v3.1.0 baseline (21 docs, 346 chunks, 30 RAGAS cases). Original submission values preserved in git history.

| Metric | Value | Source |
|--------|-------|--------|
| Source documents | 21 | `data/source_registry.csv` |
| Paragraph-level chunks | 346 | ChromaDB index |
| RAGAS faithfulness | 0.6938 | `eval/ragas_results.json` (30 queries) |
| RAGAS context precision | 0.7536 | `eval/ragas_results.json` |
| Retrieval recall@4 | 0.962 | `eval/retrieval_eval_report.json` (53 queries) |
| In-scope accuracy | 100% (24/24) | `eval/runners/golden_run.py` |
| Out-of-scope rejection | 100% (10/10) | M5 (5) + M8 upload-scope (5) |
| Security (red team) | 9/9 attacks blocked | `docs/security_audit.md` |
| Unit tests | 309 (all mocked, <2s) | `tests/` |
| Integration tests | 154 across 6 runners | `eval/` (6 runners) |
| Codebase | ~4,665 lines across 20 Python files | `src/` + `api/` |
| Test code | ~4,400 lines across 24 test files | `tests/` |
| Eval code | 2,468 lines | `eval/` |
| Commits | 172 | `git log` |

---

## 2. Technical Architecture

### 2.1 System Overview

```mermaid
flowchart TD
    User([User Query]) --> App[FastAPI POST /api/query/stream]
    App --> Agent[PolicyAgent — src/agent.py]
    Agent --> SG{Scope Gate}

    subgraph ScopeGate["Scope Gate — classify_query_scope()"]
        SG -->|Layer 1| KW[Deterministic Keyword / Regex]
        KW -->|Match: OOS topic| Refusal[Refusal + Redirect Link]
        KW -->|Match: Not-found topic| NF1[Exact Not Found String]
        KW -->|Match: Greeting| Greeting[Static Greeting Response]
        KW -->|No match| L2{Layer 2: Context-Aware LLM Check}
        L2 -->|"Ambiguous + history"| ScopeAPI[Anthropic API — 10-token yes/no]
        ScopeAPI -->|Out of scope| Refusal
        L2 -->|In scope| Pass[Pass Through]
        KW -->|No match, no ambiguity| Pass
    end

    Pass --> TS[Tool Selection — Anthropic API]
    TS -->|"forced tool_choice: any"| ToolParse{Parse Tool Response}
    ToolParse -->|clarify_question| Clarify[Return Clarification]
    ToolParse -->|retrieve_policy_chunks| Mode{Mode?}

    Mode -->|Official| R1[Chroma Query — index/chroma/]
    Mode -->|Upload| R2[Chroma Query — ephemeral collection]

    R1 --> Weak{"Best L2 > 1.05?"}
    Weak -->|Yes| Refine[Reformulate Query — Anthropic API]
    Refine --> R1b[Retry Chroma Query]
    R1b --> Merge[Merge Chunks]
    Weak -->|No| Merge
    R2 --> Merge

    Merge --> Answer[Answer Generation — Anthropic API]
    Answer --> Cite[Build Citations from Chunk Metadata]
    Cite --> Suggest[Follow-Up Suggestions — Anthropic API]
    Suggest --> Stream[Stream Response to UI]

    Refusal --> App
    NF1 --> App
    Greeting --> App
    Clarify --> App
    Stream --> App

    App --> Frontend[Vanilla JS SPA — frontend/]
```

### 2.2 Technology Stack

| Component | Technology | Rationale |
|-----------|-----------|-----------|
| LLM | Claude Sonnet 4 (`claude-sonnet-4-20250514`) | Best citation accuracy at temperature=0; forced tool calling eliminates hallucinated answers |
| Embeddings | OpenAI `text-embedding-3-small` (1536-dim) | Cost-effective ($0.02/1M tokens), strong semantic quality |
| Vector store | ChromaDB (in-process, `PersistentClient`) | Lightweight, no server overhead, ships inside Docker image |
| Backend API | FastAPI + uvicorn | Async, SSE streaming, OpenAPI auto-docs, lifespan resource management |
| Frontend UI | Vanilla JS SPA (`frontend/`) | No build tooling, instant load, dark mode, SSE streaming, mobile-responsive |
| Deployment | Docker + Cloudflare Tunnel | Reproducible environment, HTTPS, custom domain, zero port forwarding |
| PDF extraction | PyMuPDF (`pymupdf`) | Fast, reliable text extraction with page-level segmentation |

### 2.3 Module Responsibilities

| Module | Lines | Purpose |
|--------|:-----:|---------|
| `api/main.py` | ~800 | FastAPI entrypoint, routes, SSE streaming, lifespan, upload handling |
| `frontend/` | — | Vanilla JS SPA: chat UI, SSE streaming, dark mode, typeahead, print/export |
| `src/answer_pipeline.py` | ~444 | Scope gate, pipeline orchestration, answer generation, streaming |
| `src/pipeline_helpers.py` | 366 | Shared helpers: scope gate, tool parsing, retrieval, message building |
| `src/retrieval.py` | 147 | ChromaDB vector search + OpenAI embeddings with retry |
| `src/ingest.py` | 387 | Source text → paragraph chunks → embeddings → ChromaDB index |
| `src/pdf_utils.py` | 199 | Upload PDF validation, text extraction, ephemeral collection |
| `src/constants.py` | 171 | All named constants and thresholds |
| `src/agent.py` | 84 | PolicyAgent — centralized logging and error boundary |
| Other src modules | 346 | clients.py, bounded_cache.py, exceptions.py, logging_config.py, tool_schema.py |

### 2.4 Shipped UI Features (M001 Sprint)

The Vanilla JS SPA (`frontend/`) shipped the following user-facing features during the M001 sprint: **audience toggle** (undergraduate / graduate / auto-detect mode that filters retrieval by the `applies_to` field); **smart context bar** showing policy-area chips derived from retrieved chunk metadata; **cross-policy alert banner** that surfaces when a query spans multiple conflicting policy areas; **visual step indicator** showing retrieval → generation → citations pipeline progress; **interactive sessionStorage-backed checklists** that render Markdown checklist syntax as toggleable checkboxes persisted for the session; **copy-to-clipboard** button on every answer; **print/export** via `window.print()` with `@media print` styles; **skeleton shimmer loader** replacing the typing-dots indicator during streaming; and a **375px mobile breakpoint** ensuring usability on phones.

---

## 3. Key Engineering Decisions

### 3.1 Citations from Metadata, Not Model Output

`_build_citations()` in `src/answer_pipeline.py` constructs citations from chunk metadata fields (`source_title`, `section`, `page_or_anchor`) set at ingestion time. The model's text output is never parsed for citations.

**Why:** Eliminates hallucinated citations entirely — structurally impossible to cite a source that wasn't retrieved.

**Trade-off:** Model-generated citations could reference specific sentences; ours reference section-level granularity.

### 3.2 temperature=0 on All API Calls

Every Anthropic API call (`src/answer_pipeline.py:375,609,691,802` and `src/pipeline_helpers.py:133,355`) uses `temperature=0`.

**Why:** Determinism is critical for policy advice — the same question should produce the same answer.

**Trade-off:** Occasionally misses edge-case phrasings; contributes to 4/30 in-scope failures.

### 3.3 Conservative Scope Gate (26/30 + 10/10)

We accepted a scope gate configuration that misses 4 in-scope questions to maintain perfect out-of-scope rejection.

**Why:** A leaked OOS answer (e.g., answering immigration questions with hallucinated policy content) is far more harmful than a safe "Not Found" response.

**Trade-off:** 4 in-scope questions return "Not Found" instead of answers. The aggressive variant achieved 28/30 in-scope but leaked 4 OOS answers.

### 3.4 Forced Tool Calling

`tool_choice={"type": "any"}` in `src/pipeline_helpers.py:131` forces the model to invoke `retrieve_policy_chunks` or `clarify_question` on every request.

**Why:** The model cannot answer from training data — every answerable question goes through vector retrieval first. This is the single most important anti-hallucination safeguard.

### 3.5 Self-Hosted Docker Deployment

Docker + Cloudflare Tunnel on a homelab server instead of managed cloud hosting.

**Why:** UNC Charlotte's campus network blocks `*.streamlit.app` domains via SSL inspection proxy with HSTS enforcement. Self-hosting a FastAPI+Vanilla JS SPA with a custom domain (`policy.gnsr.dev`) bypasses this restriction entirely.

**Trade-off:** Requires server maintenance; no auto-scaling.

---

## 4. Milestone Journey

| Milestone | What Was Accomplished | Key Deliverable |
|-----------|----------------------|----------------|
| M2 | Project proposal and research | [Proposal PDF](Milestone_2_Project_Proposal_UNCC_Academic_Policy_Assistant.pdf) |
| M3 | LLM comparison: GPT-4o vs Claude 3.5 vs Gemini 1.5 | [Experiment report](m3_llm_experiments.md) |
| M4 | Prompt engineering: 3 variants (direct, few-shot, CoT) | [Prompt report](m4_prompt_experiments.md) |
| M5 | Core RAG pipeline with scope gate | 24 automated pipeline tests |
| M6 | Corpus expansion 7→15 sources | [Source expansion report](m6_report.md), 8 validation tests |
| M7 | Product foundation and first code audit | Architecture doc, audit closure |
| M8 | PDF upload mode and real-world testing | [Multimodal report](milestone8_multimodal.md), 58 tests |
| M9 | Streaming, suggestions, demo hardening | Live demo for class |
| M10 | Agent architecture, code quality audit | PolicyAgent, 100 unit tests |
| M11 | Performance measurement with RAGAS | [Performance report](m11_performance_measurement.md) (673 lines) |
| M12 | Security audit and red teaming | [Security report](m12_security_audit.md) (667 lines) |
| M13 | Deployment, load testing, observability | [Deploy report](m13_deploy_and_test.md) (542 lines), load test suite |
| M14 | Cost analysis and scaling strategy | [Cost report](m14_scale_and_costs.md) (414 lines) |
| M15 | Final submission | This document |

---

## 5. Evaluation Summary

### 5.1 Automated Metrics

> **Updated April 2026:** Metrics below updated to reflect v3.1.0 baseline (21 docs, 346 chunks, 30 RAGAS cases). Original submission values preserved in git history.

| Metric | Value | Method | Source File |
|--------|-------|--------|------------|
| Faithfulness | 0.6938 | RAGAS (30 queries, LLM-judged) | `eval/ragas_results.json` |
| Context precision | 0.7536 | RAGAS | `eval/ragas_results.json` |
| Recall@4 | 0.962 | Retrieval eval (53 queries) | `eval/retrieval_eval_report.json` |
| In-scope accuracy | 100% (24/24) | Golden pipeline tests | `eval/runners/golden_run.py` |
| OOS rejection | 100% (10/10) | M5 (5) + M8 upload-scope (5) | `eval/runners/golden_run.py` |
| M5 pipeline tests | 24/24 | Automated regression | `eval/runners/golden_run.py` |
| M6 source tests | 8/8 | New source validation | `eval/run_m6_tests.py` |
| M8 upload tests | 23/23 | Upload mode correctness | `eval/run_m8_tests.py` |
| Agent multi-turn tests | 16/16 | Pronoun resolution, OOS injection | `eval/runners/agent_run.py` |
| Security red team | 9/9 | Attack vectors blocked | `docs/security_audit.md` |
| Unit tests | 309/309 | All mocked, <2s runtime | `tests/` |

### 5.2 Load Test Results

From `eval/load_test_report.json` (2026-03-30):

| Concurrency | Wall Time | Mean Latency | P95 Latency | Throughput | Errors |
|:-----------:|:---------:|:------------:|:-----------:|:----------:|:------:|
| 1 user | 96.5s | 9.6s | 27.5s | 0.104 qps | 0 |
| 3 users | 78.5s | 13.5s | 65.0s | 0.127 qps | 0 |
| 5 users | 23.2s | 8.2s | 13.6s | 0.432 qps | 0 |

Greeting and OOS queries complete in 0.000s (zero API calls). Answerable queries range from 7–28s depending on two-round retrieval trigger.

### 5.3 Cost Profile

| Request Type | API Calls | Est. Cost per Query |
|-------------|:---------:|:-------------------:|
| Greeting / OOS | 0 | $0.000 |
| Answerable (typical) | 3 Anthropic + 1 OpenAI | $0.017 |
| Answerable (two-round) | 5 Anthropic + 2 OpenAI | $0.018 |

| Scenario | Queries/Day | Monthly Cost |
|----------|:-----------:|:------------:|
| Course demo | 20 | $9.66 |
| Department pilot (50 students) | 100 | $36.82 |
| University-wide (500 students) | 1,000 | $306.80 |

---

## 6. Lessons Learned

### 6.1 Technical

1. **Diagnose before acting.** When RAGAS scores were low, the root cause was test reference vocabulary mismatches, not pipeline failures. One diagnostic run saved hours of wasted code changes.

2. **OOS safety is harder than accuracy.** Every prompt tweak to improve in-scope recall leaked OOS answers. The discipline to accept 26/30 and protect 10/10 was the critical engineering decision.

3. **Caching > model optimization.** `BoundedEmbeddingCache`, `lru_cache` on API clients, and the FastAPI lifespan handler for Chroma collection caching saved more latency than any prompt change.

4. **Structural guarantees beat probabilistic ones.** Building citations from metadata rather than parsing model output made citation accuracy a guarantee, not a hope.

### 6.2 Process

1. **Test-driven development catches regressions.** 100 unit tests caught multiple regressions during prompt experiments and architecture refactors.

2. **Sequential verification.** Every change was tested before commit. 172 commits with category prefixes (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`) make the engineering journey visible.

3. **Defense in depth.** Five independent security layers (input validation → scope gate → forced tool calling → retrieval thresholds → citation from metadata) mean no single failure compromises the system.

---

## 7. Known Limitations and Future Work

### 7.1 Current Limitations

1. **4/30 in-scope failures** — vocabulary mismatches between user queries and corpus terminology (e.g., "examinations" vs "qualifying exam")
2. **Single-container architecture** — limits practical concurrency to ~5 users (API rate limits are the ceiling)
3. **Session-level rate limiting only** — no per-IP limiting; determined attackers could open multiple sessions
4. **Upload mode: single PDF** — no cross-reference between uploaded PDF and official corpus
5. **PDF validation checks page 1 only** — adversarial content on subsequent pages could pass validation

### 7.2 Future Work

1. **Model routing** — Haiku for simple factual queries, Sonnet for complex; estimated ~25% cost reduction
2. **Response caching** — cache answers for common questions with TTL; invalidate on corpus update
3. **Horizontal scaling** — shared ChromaDB, load balancer, multiple FastAPI containers
4. **Anthropic prompt caching** — cache system prompt prefix across requests; ~30% input token savings
5. **OpenTelemetry integration** — distributed tracing across pipeline stages for production observability

---

## 8. Links and Deliverables

| Deliverable | Link |
|-------------|------|
| **Live demo** | [https://policy.gnsr.dev](https://policy.gnsr.dev) |
| M11 — Performance Measurement | [docs/milestones/m11_performance_measurement.md](m11_performance_measurement.md) |
| M12 — Security Audit | [docs/milestones/m12_security_audit.md](m12_security_audit.md) |
| M13 — Deploy & Test | [docs/milestones/m13_deploy_and_test.md](m13_deploy_and_test.md) |
| M14 — Scale & Costs | [docs/milestones/m14_scale_and_costs.md](m14_scale_and_costs.md) |
| M15 — Final Submission | This document |
| Security Audit (Technical) | [docs/security_audit.md](../security_audit.md) |
| Architecture | [docs/architecture.md](../architecture.md) |

---

## Appendix: Repository Structure

```
├── api/                            # FastAPI entrypoint (~800 lines)
│   ├── main.py                     # Routes, SSE streaming, lifespan, upload handling
│   ├── models.py                   # Pydantic request/response models
│   └── sessions.py                 # In-memory session manager
├── frontend/                       # Vanilla JS SPA (no build tooling)
│   ├── index.html                  # SPA shell with OG/Twitter Card meta tags
│   ├── app.js                      # SSE streaming, chat UI, dark mode, typeahead
│   └── style.css                   # CSS variable theme system, @media print, mobile
├── src/                            # Core pipeline (~20 modules, ~4,665 lines)
│   ├── agent.py                    # PolicyAgent — logging + error boundary
│   ├── answer_pipeline.py          # Scope gate, RAG pipeline, streaming
│   ├── pipeline_helpers.py         # Shared helpers: scope, tool parsing, retrieval
│   ├── retrieval.py                # ChromaDB search + OpenAI embeddings
│   ├── ingest.py                   # Source text → chunks → embeddings → ChromaDB
│   ├── pdf_utils.py                # PDF extraction + UNC Charlotte validation
│   ├── constants.py                # All configuration constants
│   ├── clients.py                  # Cached API client constructors (lru_cache)
│   ├── bounded_cache.py            # LRU-bounded embedding cache (500 entries)
│   ├── logging_config.py           # Plain text + JSON log formatters
│   ├── exceptions.py               # Custom exception hierarchy
│   └── tool_schema.py              # Anthropic tool definitions
├── prompts/system_policy.txt       # System prompt with citation rules
├── tests/                          # 24 files, 309 tests, all mocked, <2s
├── eval/                           # 9 runners, 154 integration tests
│   ├── runners/golden_run.py         # 24 regression tests
│   ├── run_m6_tests.py             # 8 new-source validation tests
│   ├── run_m8_tests.py             # 23 upload tests
│   ├── run_agent_tests.py          # 16 multi-turn conversation tests
│   ├── runners/retrieval_run.py       # 53-query retrieval precision/recall
│   ├── runners/ragas_run.py           # 30-query faithfulness + context precision
│   ├── run_load_test.py            # Concurrent load test (ThreadPoolExecutor)
│   └── m4_llm_eval_runner.py       # M4 prompt experiment runner
├── docs/                           # Architecture, security, milestone reports
├── data/sources/                   # 21 cleaned policy text files
├── index/chroma/                   # Pre-built vector index (346 chunks)
├── Dockerfile                      # Multi-stage python:3.12-slim with HEALTHCHECK
├── docker-compose.yml              # Two services: policy-api + cloudflared
└── requirements.txt                # Pinned dependencies with upper bounds
```
