# UNC Charlotte Academic Policy Assistant

A citation-first RAG question-answering system for UNC Charlotte academic policies. The assistant operates in two modes: **Official Policies** answers questions from 15 approved university sources with clickable source links, while **Uploaded PDF** lets users upload a UNC Charlotte PDF and ask questions grounded in that document. Both modes enforce a deterministic scope gate, stream answers token-by-token, and return an exact not-found string when evidence is insufficient — no hallucinated citations, no silent failures.

### Team

- **Naga Sathwik Reddy Gona**
- **Esha Mattoo**

Course: DSBA 6010 / ITIS 6010, Spring 2026
Instructor: Dr. Archit Parnami

> **Live demo:** [https://policy.gnsr.dev](https://policy.gnsr.dev)

## Quick Start

```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Configure API keys
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY and OPENAI_API_KEY

# Build the vector index (first time only)
python -m src.ingest

# Run the application
streamlit run app.py
```

## Architecture

User questions pass through a deterministic **scope gate** before any API call. Excluded topics (immigration, financial aid, housing, billing) receive immediate refusals with redirect links; known not-found topics return a fixed string — both without touching the LLM or vector store. Allowed questions trigger a **forced tool call** to Claude Sonnet 4, which formulates a retrieval query; that query is embedded via OpenAI and searched against a Chroma vector store of 177 paragraph-level chunks from 15 official policy documents. Retrieved chunks are re-ranked by source grouping and passed back to Claude as tool results, which generates a cited answer streamed token-by-token. Citations are built from chunk metadata (not parsed from model output), guaranteeing non-empty citation lists for every answered question. After the answer, a lightweight follow-up call generates 2 clickable suggested questions.

### Architecture Diagram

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

## Key Design Decisions

- **Tool-calling RAG over naive RAG** — The model formulates its own retrieval query instead of using the raw user question. This handles paraphrasing, implicit references, and multi-part questions more reliably than direct embedding of user input.
- **Scope gate before retrieval** — Deterministic keyword classification eliminates wasted API calls on off-topic questions and prevents the LLM from hallucinating policy content for excluded domains.
- **OpenAI embeddings + Claude generation** — Decouples embedding quality from generation quality; allows independent model swaps. `text-embedding-3-small` offers strong retrieval performance at low cost.
- **Citations from chunk metadata** — Citation lists are built from structured chunk fields (`source_title`, `section`, `official_url`), not extracted from model text. This eliminates hallucinated or malformed citations.
- **Dual-mode with upload validation** — Upload mode accepts only UNC Charlotte-branded PDFs, blocking irrelevant documents. Generic document-summary queries are intercepted by the scope gate, keeping the assistant policy-focused.
- **Streaming responses** — The final answer generation call uses `client.messages.stream()`, surfacing tokens as they arrive. The non-streaming `run_pipeline()` is preserved as a fallback used by eval scripts.

## Features

- Answers questions across 8 academic policy areas (grading, GPA, withdrawal, incomplete grades, academic standing, grade replacement, appeals, graduation requirements)
- 15 official UNC Charlotte policy sources, 177 indexed chunks
- Dual-mode: Official Policies (persistent Chroma index) and Uploaded PDF (ephemeral in-memory collection)
- Streaming token-by-token answer generation with spinner during retrieval
- Pipeline observability panel: response time, chunks retrieved, best distance, retrieval query, model names
- Follow-up question suggestions (2 clickable buttons) after each answered question
- Scope gate with office-specific redirect links for 4 excluded domains
- Exact not-found strings with empty citation lists when evidence is insufficient
- Upload validation: only UNC Charlotte-branded PDFs accepted
- Per-session embedding cache eliminates redundant OpenAI calls for repeated queries

## Tech Stack

| Component | Technology | Rationale |
|-----------|-----------|-----------|
| Generation | Claude Sonnet 4 (`claude-sonnet-4-20250514`) | Best-in-class instruction following; native tool-calling |
| Embeddings | OpenAI `text-embedding-3-small` | High retrieval quality at low cost; decoupled from generation |
| Vector store | ChromaDB `PersistentClient` | Lightweight, embedded, no infrastructure required |
| UI | Streamlit | Fast iteration; native streaming support via `st.write_stream` |
| PDF extraction | PyMuPDF (`pymupdf`) | Reliable page-level text extraction with metadata |
| Environment | Python 3.12, `python-dotenv` | Standard for API key management |

## Quick Start

```bash
# 1. Clone and create virtual environment
git clone <repo-url>
cd <repo-dir>
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set API keys — copy the example and fill in your keys
cp .env.example .env
# Edit .env with your ANTHROPIC_API_KEY and OPENAI_API_KEY

# 4. Ingest documents (builds index/chroma/ from data/sources/)
python -m src.ingest

# 5. Run the app
streamlit run app.py

# 6. Run unit tests (no API keys needed)
python -m pytest tests/ -v
```

For detailed architecture documentation, see [docs/architecture.md](docs/architecture.md).

## Screenshots

![Welcome Screen](docs/screenshots/01_landing.png)

![Official Policy Answer with Citations](docs/screenshots/02_official_answer.png)

![Not Found Response](docs/screenshots/03_not_found.png)

![Out-of-Scope Refusal with Redirect](docs/screenshots/04_refusal_redirect.png)

![Upload Mode — PDF Selection](docs/screenshots/05_upload_mode.png)

![Upload Mode — Answer from Uploaded PDF](docs/screenshots/06_upload_answer.png)

## Project Structure

```
.
├── app.py                          # Streamlit UI — mode selector, streaming, citations
├── Dockerfile                      # Container image for deployment
├── docker-compose.yml              # Docker Compose with Cloudflare Tunnel
├── requirements.txt                # Python dependencies
├── README.md
│
├── src/
│   ├── agent.py                    # PolicyAgent — logging + error boundary orchestrator
│   ├── answer_pipeline.py          # Scope gate, tool-calling RAG, streaming, suggestions
│   ├── bounded_cache.py            # LRU embedding cache (500 entries max)
│   ├── clients.py                  # Singleton Anthropic + OpenAI API clients
│   ├── constants.py                # All named constants (thresholds, models, limits)
│   ├── exceptions.py               # Custom exception hierarchy
│   ├── ingest.py                   # Registry → chunks → embeddings → Chroma
│   ├── logging_config.py           # Centralized logging setup
│   ├── pdf_utils.py                # PDF extraction, chunking, UNC Charlotte validation
│   ├── pipeline_helpers.py         # Shared helpers for run_pipeline / run_pipeline_streaming
│   ├── retrieval.py                # Query embedding → Chroma search → ranked chunks
│   └── tool_schema.py              # Anthropic tool definition (retrieve_policy_chunks)
│
├── data/
│   ├── source_registry.csv         # 15-entry approved source catalog
│   └── sources/                    # 15 cleaned policy text files
│
├── prompts/
│   ├── system_policy.txt           # Shared system prompt (all pipeline variants)
│   ├── answer_v1_instruction.txt   # M4 experiment: direct instruction
│   ├── answer_v2_fewshot.txt       # M4 experiment: few-shot examples
│   └── answer_v3_cot_hidden.txt    # M4 experiment: chain-of-thought hidden
│
├── tests/                          # 100 unit tests (fully mocked, no API calls)
│
├── eval/
│   ├── run_m5_streamlit_tests.py   # 24 regression tests (answerable, not-found, OOS, adversarial)
│   ├── run_m6_tests.py             # 8 tests for M6 new sources
│   ├── run_retrieval_eval.py       # 53-query retrieval precision/recall evaluation
│   ├── run_m8_tests.py             # 23 dual-mode tests
│   ├── run_m8_realworld_tests.py   # 37 real-world reliability tests
│   └── m4_llm_eval_runner.py       # M4 prompt experiment runner (3 variants, 40 cases)
│
└── docs/
    ├── architecture.md             # Detailed architecture and design decisions
    ├── security_audit.md           # Security audit and red team results
    ├── qa_report.md                # QA bug report and test results
    ├── screenshots/                # Demo screenshots
    ├── milestones/                 # Milestone reports and experiments (M3–M7)
    └── plans/                      # Implementation design documents (M5, M8)
```

## Evaluation

Five automated test suites cover regression, new sources, retrieval quality, and dual-mode behavior:

| Suite | Runner | Cases | Measures |
|-------|--------|-------|----------|
| M5 pipeline | `eval/run_m5_streamlit_tests.py` | 24 | Answerable, not-found, OOS refusal, adversarial |
| M6 new sources | `eval/run_m6_tests.py` | 8 | Coverage of 8 sources added in M6 |
| M7 retrieval | `eval/run_retrieval_eval.py` | 53 | Precision@k and recall@k per query |
| M8 dual-mode | `eval/run_m8_tests.py` | 23 | Official + upload mode correctness |
| M8 real-world | `eval/run_m8_realworld_tests.py` | 37 | Reliability across realistic question patterns |

**Current results:** M5 24/24 · M6 8/8 · M8 23/23 · Retrieval recall@4 0.953 · RAGAS faithfulness 0.874

```bash
python eval/run_m5_streamlit_tests.py       # full suite; --limit N for a subset
python eval/run_m8_tests.py
python eval/run_retrieval_eval.py
```

## Deployment

The application is deployed using Docker with Cloudflare Tunnel for secure public access.

- **Live URL**: https://policy.gnsr.dev
- **Infrastructure**: Self-hosted Ubuntu 24.04 server
- **Containerization**: Docker with auto-restart
- **Networking**: Cloudflare Tunnel (zero inbound ports, automatic HTTPS, DDoS protection)

See `Dockerfile` and `docker-compose.yml` for the full deployment configuration.

## Known Limitations

- 4/30 golden set queries return incomplete answers due to model judgment at temperature=0 (verbose completeness-demanding queries)
- Page/anchor metadata is empty for all 177 chunks (source documents lack consistent page markers)
- Rate limiting is per-session, not per-user
- Upload mode distance threshold may be too aggressive for short documents

## Future Work

- Per-user rate limiting with authentication
- Page-level citation anchors via PDF coordinate extraction
- CI/CD pipeline with automated eval regression
- Additional document formats (HTML catalog pages)
- Fine-tuned embedding model for academic policy domain

## Milestone Reports

| Milestone | Document |
|-----------|----------|
| M2 — Project Proposal | [docs/milestones/Milestone_2_Project_Proposal_UNCC_Academic_Policy_Assistant.pdf](docs/milestones/Milestone_2_Project_Proposal_UNCC_Academic_Policy_Assistant.pdf) |
| M3 — LLM Experiments | [docs/milestones/m3_llm_experiments.md](docs/milestones/m3_llm_experiments.md) |
| M4 — Prompt Engineering | [docs/milestones/m4_prompt_experiments.md](docs/milestones/m4_prompt_experiments.md) |
| M6 — Source Expansion | [docs/milestones/m6_report.md](docs/milestones/m6_report.md) |
| M8 — Multimodal | [docs/milestones/milestone8_multimodal.md](docs/milestones/milestone8_multimodal.md) |
| M11 — Performance Measurement | [docs/milestones/m11_performance_measurement.md](docs/milestones/m11_performance_measurement.md) |
| M12 — Security Audit | [docs/milestones/m12_security_audit.md](docs/milestones/m12_security_audit.md) |
| M13 — Deploy & Test | [docs/milestones/m13_deploy_and_test.md](docs/milestones/m13_deploy_and_test.md) |
| M14 — Scale & Costs | [docs/milestones/m14_scale_and_costs.md](docs/milestones/m14_scale_and_costs.md) |

## License

This project was developed as a course project for DSBA 6010 / ITIS 6010 (Spring 2026) at UNC Charlotte and is not licensed for redistribution.
