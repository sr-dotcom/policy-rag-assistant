# UNC Charlotte Academic Policy Assistant

> A citation-first RAG system that answers student questions about UNC Charlotte academic policies. Every answer is grounded in retrieved evidence from 15 official university policy documents with structured citations, a confidence assessment, and an autonomous decision loop that handles weak retrieval gracefully.

> **Live Demo:** [https://policy.gnsr.dev](https://policy.gnsr.dev)

### Team
- **Naga Sathwik Reddy Gona** · [GitHub](https://github.com/gnsathwikreddy)
- **Esha Mattoo**

**Course:** DSBA 6010 / ITIS 6010 — Large Language Models and Generative AI, Spring 2026
**Instructor:** Dr. Archit Parnami

> **Disclaimer:** This is a student course project and is not an official UNC Charlotte service. All source policy documents are publicly available at [catalog.charlotte.edu](https://catalog.charlotte.edu) and [provost.charlotte.edu](https://provost.charlotte.edu). Responses may be inaccurate or incomplete. Always verify with official university sources before making academic decisions.

---

## Evaluation at a Glance

| Metric | Score | Method |
|--------|:-----:|--------|
| Faithfulness | **0.7136** | RAGAS (20 queries, LLM-judged) |
| Context Precision | **0.6994** | RAGAS |
| Recall@4 | **0.962** | Retrieval eval (53 queries) |
| In-Scope Accuracy | **87%** (26/30) | Golden test set |
| OOS Rejection | **100%** (10/10) | Golden test set |
| Security | **9/9** attacks blocked | Red team exercise |
| Unit Tests | **285 passed** | pytest (all mocked, no API keys) |
| Integration Tests | **179 cases** | 7 eval suites |
| Load Test | **0 errors** at 5 users | Custom load test |

---

## Screenshots

| | |
|:---:|:---:|
| ![Landing](docs/screenshots/01_landing.png) | ![Answer](docs/screenshots/02_official_answer.png) |
| *Welcome screen with example questions* | *Cited answer with confidence badge and follow-ups* |
| ![Not Found](docs/screenshots/03_not_found.png) | ![Refusal](docs/screenshots/04_refusal_redirect.png) |
| *"Not Found" for topics outside the corpus* | *Out-of-scope refusal with office redirect* |
| ![Upload](docs/screenshots/05_upload_mode.png) | ![Upload Answer](docs/screenshots/06_upload_answer.png) |
| *Upload mode with PDF drag-and-drop* | *Cited answer from uploaded PDF* |

---

## Quick Start

```bash
# Clone and set up
git clone https://github.com/uncc-llm/Spring-2026-DSBA-6010-Group-10-UNC_Charlotte_Academic_Policy_Assistant.git
cd Spring-2026-DSBA-6010-Group-10-UNC_Charlotte_Academic_Policy_Assistant

# Virtual environment
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# API keys
cp .env.example .env
# Edit .env → add ANTHROPIC_API_KEY and OPENAI_API_KEY

# Build vector index (first time only, ~2 min)
python -m src.ingest

# Run Streamlit UI
streamlit run app.py

# OR run FastAPI backend + custom frontend
uvicorn api.main:app --port 8000
# then open http://localhost:8000

# Tests (no API keys needed)
python -m pytest tests/ -v
```

**Docker deployment (first time):**
```bash
docker compose up -d
# First run only: build the vector index (takes ~2 min, persisted in Docker volume)
docker compose exec policy-api python -m src.ingest
# API + frontend: http://localhost:8000   Streamlit: http://localhost:8501
# Subsequent restarts skip ingest — the chroma_data volume persists the index
```

---

## Architecture

### System Diagram

```mermaid
graph TD
    subgraph INPUT["Input Layer"]
        A[/"User Question"/] --> B["PolicyAgent<br/>Assess-Decide-Act Loop"]
    end

    subgraph SCOPE["Scope Gate · Zero API Cost"]
        B --> C{"Layer 1<br/>Keyword + Regex"}
        C -->|greeting| D["Static Greeting"]
        C -->|invalid| E["Validation Error"]
        C -->|out of scope| F["Refusal + Redirect"]
        C -->|not found topic| G["Not Found"]
        C -->|allowed| H{"Layer 2<br/>LLM Context Check<br/>max_tokens=10"}
        H -->|OOS confirmed| F
        H -->|allowed| I["Proceed to Retrieval"]
    end

    subgraph TOOLS["Tool Selection · API Call 1"]
        I --> J["Claude API<br/>tool_choice = any<br/>retrieve_policy_chunks only"]
    end

    subgraph RETRIEVAL["Hybrid Retrieval Engine"]
        J --> K[("Official Index<br/>177 chunks")]
        K --> L["Dense Embed<br/>text-embedding-3-small"]
        K --> M["BM25 Sparse<br/>rank-bm25"]
        L & M --> N["RRF Merge<br/>k=60"]
        N --> O["Source-Title Boost<br/>+Colloquial Synonym Map"]
    end

    subgraph AGENT["Agent Assessment Loop"]
        O --> P{"Assess Quality"}
        P -->|best_dist < 0.85| Q["HIGH → Standard Generate"]
        P -->|0.85–1.05| R["GOOD → Generate + Hedging"]
        P -->|>= 1.05| S["LOW → Context-Aware Refinement"]
        S --> T{"Improved?"}
        T -->|yes| Q
        T -->|no| U["Graduated Partial Answer"]
    end

    subgraph GENERATION["Answer Generation · API Call 2–3"]
        Q & R --> V["Claude API<br/>max_tokens=2048<br/>temperature=0"]
        V --> W["Citations from Metadata<br/>not LLM output"]
        W --> X["Follow-up Suggestions<br/>API Call N"]
    end

    subgraph OUTPUT["Output"]
        X --> Y[/"Cited Answer<br/>+ Confidence Badge<br/>+ Suggestions"/]
        U --> Y
    end
```

### Key Design Decisions

| Decision | Implementation | Why |
|---|---|---|
| Citations from metadata | `_build_citations()` in `answer_pipeline.py` | Eliminates hallucinated citations entirely |
| Hybrid BM25 + dense retrieval | `retrieve_policy_chunks_hybrid()` in `retrieval.py` | Recovers exact-match vocabulary misses |
| Forced tool use | `tool_choice={"type": "any"}` | Every question goes through retrieval — no training-data answers |
| Assess-Decide-Act loop | `PolicyAgent.run()` in `agent.py` | Handles weak retrieval gracefully with context-aware refinement |
| Graduated confidence | `confidence: "high"/"good"/"low"` in API response | Self-aware limitations vs binary answer/not-found |
| Temperature = 0 | All generation calls | Deterministic, reproducible answers |
| Single source of truth for thresholds | `src/constants.py` | All confidence boundaries in one file |

---

## Project Structure

```
.
├── src/                          # Core pipeline (16 files)
│   ├── agent.py                  # PolicyAgent: Assess-Decide-Act loop (443 lines)
│   ├── answer_pipeline.py        # run_pipeline() + run_pipeline_streaming() (875 lines)
│   ├── pipeline_helpers.py       # Shared helpers: retrieval, refinement, boosting (552 lines)
│   ├── retrieval.py              # Hybrid BM25+dense retrieval with RRF (330 lines)
│   ├── constants.py              # Single source of truth for all thresholds (247 lines)
│   ├── tool_schema.py            # Anthropic tool definition: retrieve_policy_chunks
│   ├── ingest.py                 # Registry → documents → chunks → embeddings → Chroma
│   ├── pdf_utils.py              # PDF extraction, chunking, UNCC validation
│   ├── clients.py                # Singleton Anthropic + OpenAI clients
│   ├── exceptions.py             # PolicyAssistantError hierarchy
│   ├── logging_utils.py          # Structured logging: request IDs, cost tracking
│   ├── logging_config.py         # Root logger configuration
│   ├── ui_helpers.py             # Streamlit rendering helpers
│   ├── bounded_cache.py          # LRU-bounded embedding cache
│   └── text_utils.py             # Paragraph splitting (shared by ingest + pdf_utils)
├── api/                          # FastAPI backend (4 files)
│   ├── main.py                   # FastAPI app: health, query, stream, upload, feedback (783 lines)
│   ├── models.py                 # Pydantic request/response models (201 lines)
│   └── sessions.py               # Thread-safe LRU upload session manager
├── frontend/                     # Custom SPA frontend (served by FastAPI)
│   ├── index.html                # HTML structure with ARIA, mode toggle, example chips
│   ├── style.css                 # Custom design system: UNC Charlotte green/gold (1,004 lines)
│   ├── app.js                    # State machine, SSE streaming, DOMPurify sanitization (874 lines)
│   └── vendor/                   # Local JS dependencies (marked.min.js, purify.min.js)
├── app.py                        # Streamlit UI entry point
├── prompts/
│   └── system_policy.txt         # System prompt with 8 grounding rules
├── data/
│   ├── source_registry.csv       # 15 official source definitions
│   └── sources/                  # Cleaned policy text files (15 .txt files)
├── eval/                         # Evaluation runners (9 files)
│   ├── failure_analysis.py       # RAGAS failure categorization + recommendations
│   ├── run_ragas_eval.py         # RAGAS faithfulness + context precision
│   ├── run_m5_streamlit_tests.py # 24 golden test cases (pipeline regression)
│   └── run_retrieval_eval.py     # Retrieval recall@k evaluation
├── tests/                        # Unit tests (17 files, 285 tests, all mocked)
├── docs/
│   ├── api.md                    # FastAPI endpoint reference
│   ├── deployment_runbook.md     # Operational guide: start, health, rollback, re-ingest
│   └── architecture.md           # Architecture deep-dive
├── Dockerfile                    # Streamlit container (multi-stage)
├── Dockerfile.api                # FastAPI container (multi-stage)
├── docker-compose.yml            # Three-service orchestration
└── cloudflared-config.yml        # Cloudflare Tunnel routing config
```

---

## Retrieval Pipeline

### Hybrid BM25 + Dense Retrieval

Every query runs both:
1. **Dense** — `text-embedding-3-small` → Chroma L2 vector search (top 2×k)
2. **BM25** — `rank-bm25` sparse keyword search (top 2×k)

Results merged via **Reciprocal Rank Fusion** (RRF, k=60). BM25-only chunks receive a distance sentinel of `9999.0` (clamped from `float('inf')`) for downstream distance gating; any client computing confidence averages must filter out values ≥ 100 first.

### Source-Title Boosting

A two-pass boost applies additional targeted retrieval when the query matches a known source:

1. **Colloquial map** — 62 everyday phrases mapped to canonical source titles (`"cheating"` → `"Academic Integrity"`, `"drop a class"` → `"Withdrawal"`, `"dean's list"` → `"Academic Distinctions"`, etc.)
2. **Keyword overlap** — distinctive words from source titles (minus stop words) checked against query words

Matched sources receive a 0.30 L2 distance bonus and targeted secondary retrieval at 2× top_k.

### PolicyAgent Assess-Decide-Act Loop

After retrieval, `PolicyAgent.run()` evaluates quality before generating:

```
best_distance (real L2 only, BM25 sentinels excluded)
    < 0.85  → HIGH confidence   → standard generation
    < 1.05  → GOOD confidence   → generation + hedging addendum
    ≥ 1.05  → LOW confidence    → context-aware query refinement
                                   → if improved: re-assess and generate
                                   → if not improved: graduated partial answer
```

The context-aware refinement prompt tells the model which section was retrieved, from which source, and the actual distance — enabling vocabulary correction rather than blind paraphrasing.

---

## Scope Gate

Two-layer filtering before any LLM call:

**Layer 1 (free, regex):** Keyword rules for out-of-scope topics (immigration/ISSO, financial aid, housing, parking, etc.) and known-not-found topics (dress code, library fees, parking tickets). Greeting/help patterns get a static response.

**Layer 2 (cheap LLM, max_tokens=10):** Only fires when short ambiguous tokens (`opt`, `cpt`, `grant`, `loan`) appear in a message with conversation history. Asks Claude "yes/no: is this about UNC Charlotte academic policies?" Fails open (allows through) if the API call errors.

---

## FastAPI Backend

The `api/` backend is a parallel serving path to the Streamlit UI — same pipeline, REST API + SSE streaming interface.

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | GET | Service status, chunk count, uptime |
| `/api/query` | POST | Synchronous RAG answer |
| `/api/query/stream` | POST | SSE streaming answer |
| `/api/upload` | POST | Upload + embed a UNC Charlotte PDF |
| `/api/feedback` | POST | Record thumbs up/down |
| `/api/analytics` | GET | 7-day feedback aggregate |

See `docs/api.md` for full request/response schemas.

**Rate limiting:** 30 req/min per IP, sliding window, `X-Forwarded-For` aware for proxy deployments.

---

## Citation System

Citations are built from **chunk metadata**, not parsed from LLM output. This eliminates hallucinated citations by construction.

```python
# _build_citations() in answer_pipeline.py
citations = [
    {
        "source_title": chunk["source_title"],
        "section": chunk["section"],
        "page_or_anchor": chunk["page_or_anchor"],
        "official_url": chunk["official_url"],
        "source_text": chunk["text"][:300],
        "source_type": "official" | "user_upload",
        "citation": f"{title} — {section} — {anchor}",
    }
    for chunk in retrieved_chunks  # deduplicated by (title, section, anchor)
]
```

Both the sync `/api/query` and streaming `/api/query/stream` endpoints return identical citation shapes.

---

## Evaluation

### RAGAS Quality Gate

Automated weekly via GitHub Actions (`.github/workflows/ragas.yml`):
- Faithfulness threshold: **≥ 0.65** (current: **0.7136**)
- Context precision: **0.6994** (informational, no hard gate)

### Failure Analysis

`eval/failure_analysis.py` categorises RAGAS failures into 7 buckets:

| Category | Meaning |
|---|---|
| `vocabulary_mismatch` | Query language differs from policy document vocabulary |
| `partial_relevance` | Retrieved context covers topic partially |
| `grad_undergrad_confusion` | Answer blends policies for different populations |
| `enumeration_failure` | Policy lists items but answer omits some |
| `wrong_source` | Wrong source dominated retrieval |
| `not_enough_context` | Policy detail missing from corpus |
| `faithfulness_gap` | Answer makes claims beyond retrieved context |

Run: `python eval/failure_analysis.py` → produces `eval/failure_analysis_report.json`

---

## Running Tests

```bash
# No API keys needed — all mocked
python -m pytest tests/ -v

# Lint
ruff check src/ app.py eval/ tests/ api/

# Security scan
bandit -r src/ api/ app.py -ll -q
```

**285 tests across 17 test files, all pass without any env vars set.**

Key test files:
- `tests/test_agent_decision_loop.py` — PolicyAgent Assess-Decide-Act loop (26 tests)
- `tests/test_api.py` — FastAPI endpoints (27 tests)
- `tests/test_synonym_map_and_tools.py` — Colloquial map + single-tool schema (21 tests)
- `tests/test_scope.py` — Scope gate keyword rules (21 tests)
- `tests/test_failure_analysis.py` — RAGAS failure categorization (24 tests)

---

## Deployment

### Docker Compose (Recommended)

```bash
cp .env.example .env
# Edit .env: set ANTHROPIC_API_KEY, OPENAI_API_KEY, CLOUDFLARE_TUNNEL_TOKEN
# For production, also set: CORS_ORIGINS=https://policy.gnsr.dev

docker compose up -d

# ── FIRST RUN ONLY ─────────────────────────────────────────────────────────
# Build the vector index (embeds 15 policy documents into ChromaDB, ~2 min).
# The index is stored in the chroma_data Docker volume and persists across restarts.
# Skip this step on subsequent docker compose up — the volume already contains the index.
docker compose exec policy-api python -m src.ingest

# Verify the API is healthy (should show status=ok, index_chunks=177)
curl http://localhost:8000/api/health
```

Services:
- `policy-api` — FastAPI backend on :8000 (primary)
- `policy-assistant` — Streamlit UI on :8501 (fallback / demo)
- `cloudflared` — Cloudflare Tunnel (routes `/api/*` → :8000, `/` → :8501)

Both services share named Docker volumes (`chroma_data`, `logs`).

### Emergency Rollback

If the FastAPI backend is down, switch the Cloudflare routing to point `/` at `:8501` directly — no container restart required, takes <60 seconds. See `docs/deployment_runbook.md`.

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | ✅ | Claude API key |
| `OPENAI_API_KEY` | ✅ | OpenAI embeddings key |
| `CLOUDFLARE_TUNNEL_TOKEN` | Production | Cloudflare Zero Trust tunnel token |
| `CORS_ORIGINS` | Production | Comma-separated allowed origins (default: localhost) |
| `CHROMA_PERSIST_DIR` | — | Chroma index path (default: `index/chroma/`) |
| `LOG_LEVEL` | — | Logging level (default: `INFO`) |

---

## License

Course project — not for production use outside of academic evaluation. Source policy documents copyright UNC Charlotte.
