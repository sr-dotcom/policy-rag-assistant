# PolicyBot — RAG-Based Policy Q&A System

## What This Project Is
A production RAG (Retrieval-Augmented Generation) chatbot for policy documents. Users ask natural-language questions, the system retrieves relevant policy chunks via hybrid search, and Claude generates cited answers.

## Tech Stack
- **Backend:** Python 3.12, FastAPI, uvicorn, sse-starlette (streaming)
- **Frontend:** Vanilla HTML/CSS/JS SPA (no framework, no build tools)
- **LLM:** Anthropic Claude Sonnet 4 (claude-sonnet-4-20250514)
- **Embeddings:** OpenAI text-embedding-3-small
- **Vector store:** ChromaDB (PersistentClient, SQLite-backed at index/chroma/)
- **Retrieval:** Hybrid — dense (Chroma L2) + BM25 (rank-bm25) + Reciprocal Rank Fusion
- **PDF extraction:** PyMuPDF
- **Tests:** pytest 9.x (unit), 9 standalone eval runners (integration)
- **Lint/Security:** ruff 0.9+, bandit 1.8+
- **Container:** Docker multi-stage + docker-compose with Cloudflare Tunnel

## Project Structure
```
api/main.py          — FastAPI entrypoint (routes, lifespan, upload handling)
api/models.py        — Pydantic request/response models
api/sessions.py      — In-memory session manager
src/answer_pipeline.py — Scope gate + RAG pipeline + citations + streaming
src/pipeline_helpers.py — Retrieval orchestration, confidence scoring
src/agent.py         — PolicyAgent (assess-decide-act loop)
src/retrieval.py     — Hybrid retrieval (dense + BM25 + RRF)
src/constants.py     — All config constants, 88-entry colloquial map
src/ingest.py        — Source registry → chunks → Chroma
src/pdf_utils.py     — PDF upload validation/extraction/chunking
frontend/index.html  — SPA shell
frontend/app.js      — SSE streaming, chat UI, dark mode, typeahead
frontend/style.css   — CSS variable theme system
data/source_registry.csv — 21 policy sources catalog
data/sources/        — 21 cleaned policy .txt files
prompts/system_policy.txt — Shared system prompt
eval/                — 9 standalone eval runners + test cases
tests/               — 17 pytest test files (~4,133 lines)
```

## How To Run
```bash
# Development
uvicorn api.main:app --port 8000 --reload

# Build corpus (after source changes)
python -m src.ingest

# Tests
python -m pytest tests/ -v

# Lint + security
ruff check . && bandit -r api/ src/ -c pyproject.toml

# Docker
docker compose up --build
```

## Key Architecture Decisions
- Hybrid retrieval (dense + BM25 + RRF) for better recall than dense-only
- Scope gate rejects off-topic queries BEFORE retrieval (saves tokens)
- PolicyAgent uses assess-decide-act loop (NOTE: streaming path skips this — known divergence)
- SSE streaming for real-time response delivery
- 21 sources, 346 chunks in the current corpus
- Frontend is intentionally vanilla JS — no React/Vue overhead for a single-page chat

## Conventions
- Commit messages: `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`
- Constants centralized in `src/constants.py` — never hardcode values elsewhere
- All API routes prefixed with `/api/`
- Tests must not call live APIs — mock everything via pytest fixtures
- Eval runners in `eval/` ARE allowed to call live APIs (they test the real pipeline)

## Known Issues
- api/main.py (793L) is oversized — refactor candidate (answer_pipeline.py refactor landed 2026-04-11)
- PolicyAgent.stream() skips the assess-decide-act loop (diverges from .run())
- Chunking constants duplicated between ingest.py and pdf_utils.py
- Eval runners share copy-pasted patterns (citation regex, report formatting)

## ShipWright
This project uses ShipWright for workflow orchestration.
- Wiki: `.shipwright/wiki/` — persistent project knowledge, read at session start
- State: `.shipwright/state/` — event logs and checkpoints
- Skills: `.shipwright/skills/` — workflow automation
- Always read `active-context.md` and `progress.md` from the wiki before starting work
- Update `active-context.md` when finishing a task
