# UNC Charlotte Academic Policy Assistant

> A citation-first RAG (Retrieval-Augmented Generation) system that answers student questions about UNC Charlotte academic policies. Every answer is grounded in retrieved evidence from 15 official university policy documents with structured citations.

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
| Faithfulness | **0.874** | RAGAS (20 queries, LLM-judged) |
| Context Precision | **0.730** | RAGAS |
| Recall@4 | **0.962** | Retrieval eval (53 queries) |
| In-Scope Accuracy | **87%** (26/30) | Golden test set |
| OOS Rejection | **100%** (10/10) | Golden test set |
| Security | **9/9** attacks blocked | Red team exercise |
| Unit Tests | **100** passed | pytest (all mocked, <2s) |
| Integration Tests | **179** cases | 7 eval suites |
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

# Build vector index (first time only)
python -m src.ingest

# Run
streamlit run app.py

# Tests (no API keys needed)
python -m pytest tests/ -v
```

**Docker deployment:**
```bash
docker-compose up -d
```

---

## Architecture

### System Diagram

```mermaid
flowchart TD
    User([User Query]) --> App[app.py — Streamlit UI]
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

    subgraph Upload["Upload Path — app.py"]
        PDF[User Uploads PDF] --> Val[Validate UNC Charlotte Branding]
        Val -->|Accepted| Extract[Extract Text — PyMuPDF]
        Extract --> Chunk[Chunk Pages]
        Chunk --> Embed[Embed Chunks — OpenAI]
        Embed --> Ephemeral[Ephemeral Chroma Collection]
        Val -->|Rejected| Reject[Show Rejection Message]
    end
```

### Pipeline Design

**PolicyAgent** is the single entry point, delegating to pipeline functions through forced tool calling (`tool_choice=any`):

**Scope Gate** — Two-layer filter. Layer 1: deterministic keyword/regex matching (zero API cost). Layer 2: 10-token LLM context check for ambiguous cases.

**Tool Selection** — Claude selects `retrieve_policy_chunks`, `retrieve_upload_chunks`, or `clarify_question`.

**Retrieval** — ChromaDB vector search with two-round L2 distance fallback (threshold: 1.05). Source-title keyword boosting (0.30 L2 bonus).

**Answer Generation** — Claude Sonnet 4 at `temperature=0`. Citations built from chunk metadata — structurally guaranteed accurate.

### Tech Stack

| Component | Technology | Rationale |
|-----------|-----------|-----------|
| LLM | Claude Sonnet 4 | Best citation accuracy at temperature=0 |
| Embeddings | OpenAI text-embedding-3-small | Cost-effective 1536-dim vectors |
| Vector Store | ChromaDB | Lightweight, in-process, ships with Docker |
| UI | Streamlit | Rapid prototyping, built-in streaming |
| Deployment | Docker + Cloudflare Tunnel | Reproducible, HTTPS, custom domain |

---

## Key Design Decisions

| Decision | Why | Trade-off |
|----------|-----|-----------|
| **Citations from metadata** | Impossible to hallucinate citations | References sections, not sentences |
| **temperature=0 everywhere** | Determinism for policy advice | Misses some edge-case phrasings |
| **26/30 + 10/10 over 28/30 + 6/10** | OOS leak far worse than "Not Found" | 4 in-scope questions fail |
| **Two-layer scope gate** | 80% of rejections at zero API cost | Layer 2 adds ~0.5s for ambiguous |
| **Self-hosted Docker** | Campus blocks *.streamlit.app | Requires server maintenance |

---

## Features

- **Citation-grounded answers** from 15 policy documents (177 chunks)
- **Two-mode search** — official policies + uploaded PDF analysis
- **Conversation memory** — pronoun resolution across 5 turn pairs
- **Confidence badges** — visual indicator from retrieval distance
- **Follow-up suggestion chips** — context-aware next questions
- **Source text viewer** — expandable retrieved chunk text
- **OOS redirection** — links to ISSO, Financial Aid, Housing, Bursar
- **Streaming responses** — token-by-token with status animation
- **Security hardened** — 9/9 red team attacks blocked, input validation, rate limiting

---

## Deployment

| Component | Detail |
|-----------|--------|
| **URL** | [policy.gnsr.dev](https://policy.gnsr.dev) |
| **Platform** | Self-hosted Ubuntu 24.04 + Docker Compose |
| **Containers** | policy-assistant + cloudflared |
| **HTTPS** | Cloudflare-managed certificates |
| **Health Check** | Docker HEALTHCHECK every 30s |
| **Restart** | unless-stopped |

---

## Project Structure

```
├── app.py                    # Streamlit UI entry point
├── src/
│   ├── agent.py              # PolicyAgent orchestrator
│   ├── answer_pipeline.py    # Core RAG pipeline + streaming
│   ├── retrieval.py          # ChromaDB retrieval + embedding
│   ├── pipeline_helpers.py   # Scope gate, tool parsing, retrieval
│   ├── ingest.py             # PDF → paragraph-level chunks
│   ├── constants.py          # All configuration constants
│   ├── clients.py            # Cached API client constructors
│   ├── logging_config.py     # Structured logging (text + JSON)
│   ├── pdf_utils.py          # PDF text extraction
│   ├── bounded_cache.py      # LRU-bounded embedding cache
│   ├── exceptions.py         # Custom exception hierarchy
│   └── tool_schema.py        # Claude tool definitions
├── prompts/                  # System prompt + M3/M4 experiment prompts
├── tests/ (8 files)          # 100 unit tests, all mocked
├── eval/ (8 runners)         # RAGAS, retrieval, agent, load test
├── docs/                     # Architecture, security, milestones (M2–M15)
├── data/sources/             # 15 source policy documents
├── index/chroma/             # Pre-built vector index
├── Dockerfile                # Docker build with HEALTHCHECK
├── docker-compose.yml        # Two-service deployment
└── requirements.txt          # Dependencies
```

---

## Known Limitations

1. 4/30 in-scope failures — vocabulary mismatch and corpus gaps
2. Single-container — ~5 concurrent users (API rate limits are ceiling)
3. Session-level rate limiting only — no per-IP throttling
4. One uploaded PDF at a time — no cross-reference with official corpus
5. Campus network blocks `.dev` domains via SSL inspection proxy

---

## Milestone Reports

| Milestone | Document |
|-----------|----------|
| M2 — Project Proposal | [docs/milestones/Milestone_2_Project_Proposal_UNCC_Academic_Policy_Assistant.pdf](docs/milestones/Milestone_2_Project_Proposal_UNCC_Academic_Policy_Assistant.pdf) |
| M3 — LLM Experiments | [docs/milestones/m3_llm_experiments.md](docs/milestones/m3_llm_experiments.md) |
| M4 — Prompt Engineering | [docs/milestones/m4_prompt_experiments.md](docs/milestones/m4_prompt_experiments.md) |
| M5 — Tool-Calling RAG | *Documented in eval suite (24/24 tests)* |
| M6 — Source Expansion | [docs/milestones/m6_report.md](docs/milestones/m6_report.md) |
| M7 — Product Foundation | [docs/milestones/m7-product-foundation/](docs/milestones/m7-product-foundation/) |
| M8 — Multimodal | [docs/milestones/m8_multimodal.md](docs/milestones/m8_multimodal.md) |
| M9 — Stabilization | *6 accepted fixes, M5 24/24, M8 23/23* |
| M10 — Agent Architecture | *PolicyAgent redesign, 100 unit tests* |
| M11 — Performance | [docs/milestones/m11_performance_measurement.md](docs/milestones/m11_performance_measurement.md) |
| M12 — Security Audit | [docs/milestones/m12_security_audit.md](docs/milestones/m12_security_audit.md) |
| M13 — Deploy & Test | [docs/milestones/m13_deploy_and_test.md](docs/milestones/m13_deploy_and_test.md) |
| M14 — Scale & Costs | [docs/milestones/m14_scale_and_costs.md](docs/milestones/m14_scale_and_costs.md) |
| M15 — Final Submission | [docs/milestones/m15_final_submission.md](docs/milestones/m15_final_submission.md) |

---

## License

This project was developed for DSBA 6010 / ITIS 6010 (Spring 2026) at UNC Charlotte. Not licensed for redistribution.
