# UNC Charlotte Academic Policy Assistant

A citation-first RAG question-answering system for UNC Charlotte academic policies. The assistant operates in two modes: **Official Policies** answers questions from 15 approved university sources with clickable source links, while **Uploaded PDF** lets users upload a UNC Charlotte PDF and ask questions grounded in that document. Both modes enforce a deterministic scope gate, stream answers token-by-token, and return an exact not-found string when evidence is insufficient — no hallucinated citations, no silent failures.

## Architecture

User questions pass through a deterministic **scope gate** before any API call. Excluded topics (immigration, financial aid, housing, billing) receive immediate refusals with redirect links; known not-found topics return a fixed string — both without touching the LLM or vector store. Allowed questions trigger a **forced tool call** to Claude Sonnet 4, which formulates a retrieval query; that query is embedded via OpenAI and searched against a Chroma vector store of 177 paragraph-level chunks from 15 official policy documents. Retrieved chunks are re-ranked by source grouping and passed back to Claude as tool results, which generates a cited answer streamed token-by-token. Citations are built from chunk metadata (not parsed from model output), guaranteeing non-empty citation lists for every answered question. After the answer, a lightweight follow-up call generates 2 clickable suggested questions.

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

## Project Structure

```
.
├── app.py                          # Streamlit UI — mode selector, streaming, citations
├── requirements.txt                # Python dependencies
├── README.md
│
├── src/
│   ├── ingest.py                   # Registry → chunks → embeddings → Chroma
│   ├── retrieval.py                # Query embedding → Chroma search → ranked chunks
│   ├── tool_schema.py              # Anthropic tool definition (retrieve_policy_chunks)
│   ├── answer_pipeline.py          # Scope gate, tool-calling RAG, streaming, suggestions
│   └── pdf_utils.py                # PDF extraction, chunking, UNC Charlotte validation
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
├── eval/
│   ├── run_m5_streamlit_tests.py   # 24 regression tests (answerable, not-found, OOS, adversarial)
│   ├── run_m6_tests.py             # 8 tests for M6 new sources
│   ├── run_retrieval_eval.py       # 53-query retrieval precision/recall evaluation
│   ├── run_m8_tests.py             # 23 dual-mode tests
│   ├── run_m8_realworld_tests.py   # 37 real-world reliability tests
│   └── m4_llm_eval_runner.py       # M4 prompt experiment runner (3 variants, 40 cases)
│
└── docs/
    ├── milestone8_multimodal.md    # M8 multimodal capability documentation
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

**Current results:** M5 24/24 · M6 8/8 · M8 23/23 · Retrieval recall@4 0.953

```bash
python eval/run_m5_streamlit_tests.py       # full suite; --limit N for a subset
python eval/run_m8_tests.py
python eval/run_retrieval_eval.py
```

## Course Milestones

| Milestone | Deliverable |
|-----------|-------------|
| M1 | Project proposal — problem statement, dataset plan, team roles |
| M2 | Literature review and dataset collection plan |
| M3 | LLM selection — 20-case comparison of GPT-4o, Claude 3.5, Gemini 1.5 |
| M4 | Prompt engineering — 3-variant experiment (direct, few-shot, chain-of-thought) |
| M5 | Tool-calling RAG pipeline — scope gate, retrieval, citation enforcement, eval suite |
| M6 | Corpus expansion — 8 additional sources, 24/24 regression tests |
| M7 | Retrieval quality — 53-query precision/recall eval, faithfulness spot-check |
| M8 | Dual-mode assistant — uploaded PDF support, validation, ephemeral collections |
| M9 | Stabilization — streaming, observability panel, follow-up suggestions, demo hardening |
