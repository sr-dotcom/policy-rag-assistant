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
graph TD
    subgraph INPUT["🔵 Input Layer"]
        A[/"💬 User Question"/] --> B["PolicyAgent<br/><small>src/agent.py — logging + error boundary</small>"]
        B --> C["run_pipeline()<br/><small>src/answer_pipeline.py</small>"]
    end

    subgraph SCOPE["🟢 Scope Gate — Zero API Cost"]
        C --> D{"Layer 1: Deterministic<br/><small>Keyword + Regex Matching</small>"}
        D -->|"greeting"| E["🟢 Static Greeting Response"]
        D -->|"input_invalid"| F["🔴 Validation Error<br/><small>Too long / empty / unicode</small>"]
        D -->|"out_of_scope"| G["🟡 Refusal + Redirect Link<br/><small>ISSO · Financial Aid · Housing</small>"]
        D -->|"not_found_topic"| H["🟠 Not Found<br/><small>Known absent topic</small>"]
        D -->|"allowed"| I{"Layer 2: LLM Context Check<br/><small>10 tokens · only if ambiguous + history</small>"}
        I -->|"confirmed OOS"| G
        I -->|"allowed / no history"| J["✅ Proceed to Retrieval"]
    end

    subgraph TOOLS["🔵 Tool Selection — API Call #1"]
        J --> K["Claude API<br/><small>tool_choice = any<br/>max_tokens = 256</small>"]
        K -->|"retrieve_policy_chunks"| L{"Mode?"}
        K -->|"clarify_question"| M["🔵 Clarification Response"]
    end

    subgraph RETRIEVAL["🟤 Retrieval Engine"]
        L -->|"Official"| N[("ChromaDB<br/>Official Index<br/><small>177 chunks · 15 sources</small>")]
        L -->|"Upload"| O[("ChromaDB<br/>Upload Index<br/><small>Ephemeral · user PDF</small>")]
        N --> P["OpenAI Embedding<br/><small>text-embedding-3-small</small>"]
        O --> P
        P --> Q["Vector Search<br/><small>top_k = 6</small>"]
        Q --> R["Source-Title Keyword Boost<br/><small>−0.30 L2 bonus</small>"]
        R --> S{"Best Distance > 1.05?"}
        S -->|"Yes: Weak"| T["Two-Round Refinement<br/><small>API Call #2: reformulate query<br/>max_tokens = 60</small>"]
        T --> U["Re-embed + Re-search"]
        U --> V["Select Better Result Set"]
        S -->|"No: Strong"| V
    end

    subgraph GENERATION["🔵 Answer Generation — API Call #3"]
        V --> W["Claude Sonnet 4<br/><small>temperature = 0<br/>max_tokens = 2048</small>"]
        W --> X["Build Citations<br/><small>From chunk metadata<br/>source_title · section · page</small>"]
    end

    subgraph OUTPUT["🟣 Output Layer"]
        X --> Y["Generate Follow-up Suggestions<br/><small>API Call #4 · max_tokens = 120</small>"]
        Y --> Z[/"📤 Stream Response to User<br/><small>Answer + Citations + Confidence Badge + Suggestions</small>"/]
    end

    E --> DONE["✅ Done"]
    F --> DONE
    G --> DONE
    H --> DONE
    M --> DONE
    Z --> DONE

    classDef inputNode fill:#1a3a5c,stroke:#2e75b6,color:#fff,stroke-width:2px
    classDef scopePass fill:#2d5016,stroke:#4a8c2a,color:#fff,stroke-width:2px
    classDef scopeFail fill:#5c1a1a,stroke:#b62e2e,color:#fff,stroke-width:1px
    classDef apiCall fill:#1a3a5c,stroke:#4a9eff,color:#fff,stroke-width:2px
    classDef retrieval fill:#4a3728,stroke:#8b6914,color:#fff,stroke-width:1px
    classDef output fill:#3a1a5c,stroke:#8b2eb6,color:#fff,stroke-width:2px
    classDef done fill:#333,stroke:#666,color:#aaa

    class A,B,C inputNode
    class D,I scopePass
    class E,F,G,H scopeFail
    class K,W apiCall
    class N,O,P,Q,R,S,T,U,V retrieval
    class Y,Z output
    class DONE done
```

### Pipeline Design

**PolicyAgent** (`src/agent.py`) is the single entry point — a thin logging and error-boundary wrapper that delegates to `run_pipeline()`.

**Scope Gate** (`classify_query_scope()` in `src/answer_pipeline.py`) — Two-layer filter that runs before any API call:
- **Layer 1** (deterministic): Keyword substring matching and word-boundary regex. Catches greetings, known OOS topics (immigration, financial aid, housing, dining, parking), known absent topics, and invalid input. Zero API cost. Handles ~80% of non-answerable queries.
- **Layer 2** (LLM-assisted): Fires only when Layer 1 produces an ambiguous match AND conversation history exists. Uses a 10-token yes/no API call. Fails open — if the check errors, the question proceeds to retrieval.

**Tool Selection** (API Call #1) — Claude API with `tool_choice={"type": "any"}` and `max_tokens=256`. Forces the model to select a tool rather than answering from training data. Two tools available: `retrieve_policy_chunks` (search the corpus) and `clarify_question` (ask for clarification). In upload mode, the same `retrieve_policy_chunks` tool queries the user's uploaded PDF index instead of the official corpus.

**Retrieval** (`retrieve_chunks_for_query()` in `src/pipeline_helpers.py`) — OpenAI `text-embedding-3-small` embeds the query, ChromaDB returns the top 6 chunks. Source-title keyword boosting subtracts 0.30 from L2 distances when chunk source titles match query keywords. If the best chunk distance exceeds 1.05 (`WEAK_RETRIEVAL_THRESHOLD`), a two-round refinement triggers: a lightweight API call (60 max_tokens) reformulates the search query, which is re-embedded and re-searched. The result set with the better best-chunk distance is used.

**Answer Generation** (API Call #3) — Claude Sonnet 4 at `temperature=0` with `max_tokens=2048`. The retrieved chunks are provided as context. Citations are built from chunk metadata fields (`source_title`, `section`, `page_or_anchor`) by `_build_citations()` — structurally guaranteed accurate, never parsed from model output.

**Follow-up Suggestions** (API Call #4) — A lightweight call (`max_tokens=120`) generates 2-3 context-aware follow-up question chips displayed below the answer.

### Tech Stack

| Component | Technology | Rationale |
|-----------|-----------|-----------|
| LLM | Claude Sonnet 4 (`claude-sonnet-4-20250514`) | Best citation accuracy at temperature=0 |
| Embeddings | OpenAI `text-embedding-3-small` (1536-dim) | Cost-effective, strong semantic quality |
| Vector Store | ChromaDB (in-process) | Lightweight, no server needed, ships with Docker |
| UI | Streamlit | Rapid prototyping, built-in streaming |
| Deployment | Docker + Cloudflare Tunnel | Reproducible, HTTPS, custom domain |
| Domain | [policy.gnsr.dev](https://policy.gnsr.dev) | Cloudflare Registrar (~$12/year) |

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

## License

This project was developed for DSBA 6010 / ITIS 6010 (Spring 2026) at UNC Charlotte. Not licensed for redistribution.
