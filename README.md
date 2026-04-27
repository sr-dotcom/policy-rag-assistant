# UNC Charlotte Academic Policy Assistant

> **Unofficial student project — not affiliated with or endorsed by UNC Charlotte.**
> Responses may be inaccurate or incomplete. Always verify with official university sources
> ([catalog.charlotte.edu](https://catalog.charlotte.edu),
> [provost.charlotte.edu](https://provost.charlotte.edu)) before making academic decisions.
> See [DISCLAIMER.md](DISCLAIMER.md) for full legal language.

> Citation-grounded RAG over UNC Charlotte academic policy documents.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {
  'primaryColor':'#1e293b',
  'primaryTextColor':'#f1f5f9',
  'primaryBorderColor':'#475569',
  'lineColor':'#94a3b8',
  'secondaryColor':'#0f172a',
  'tertiaryColor':'#334155',
  'fontFamily':'ui-monospace, SFMono-Regular, Menlo, monospace',
  'fontSize':'14px'
}, 'flowchart': {'nodeSpacing': 50, 'rankSpacing': 60, 'padding': 15}}}%%
flowchart LR
    User[User browser]:::user
    Tunnel[Cloudflare Tunnel<br/>policy.gnsr.dev]:::edge
    API[FastAPI app<br/>Docker on Ubuntu 24.04]:::core
    Chroma[(ChromaDB<br/>346 chunks)]:::data
    Claude[Claude Sonnet<br/>generation]:::external
    OpenAI[OpenAI<br/>text-embedding-3-small]:::external
    Memory[Conversation memory<br/>5-turn buffer]:::data

    User -->|HTTPS| Tunnel
    Tunnel --> API
    API --> Chroma
    API --> Claude
    API --> OpenAI
    API --> Memory

    classDef user fill:#0ea5e9,stroke:#0284c7,color:#f0f9ff,stroke-width:2px
    classDef edge fill:#334155,stroke:#64748b,color:#f1f5f9
    classDef core fill:#0f172a,stroke:#0ea5e9,stroke-width:3px,color:#f0f9ff
    classDef data fill:#1e293b,stroke:#475569,color:#f1f5f9
    classDef external fill:#1e293b,stroke:#f59e0b,color:#fef3c7
```

---

## What it does

Students ask natural-language questions about UNC Charlotte academic policies — probation thresholds, withdrawal deadlines, grade replacement rules, graduation requirements — and receive cited answers grounded in the retrieved text of 21 official policy documents. Every factual claim in the response traces to a specific source, section, and page anchor; out-of-scope queries (immigration, housing, financial aid) are refused with a redirect to the appropriate office; questions the corpus cannot answer return a structured "Not Found" rather than a generated guess.

---

## Live demo

| | |
|---|---|
| Production | https://policy.gnsr.dev |
| Repository | (this repo) |
| Course | DSBA 6010 / ITIS 6010, Spring 2026 |
| Instructor | Dr. Archit Parnami |

---

## What it looks like

![Landing page showing disclaimer banner, audience toggle, scope toggle, and example question chips](docs/evidence/screenshots/current/01-empty-state.png)
*The entry surface — disclaimer banner, undergraduate / graduate / auto audience toggle, official-policies / uploaded-PDF scope toggle, and pre-populated example question chips.*

![In-scope answer about academic probation with source chips and citation superscripts](docs/evidence/screenshots/current/02-in-scope-answer.png)
*A typical policy question. Source chips identify every retrieved document. Citation superscripts in the answer body trace each claim to a specific source. Confidence tier shown.*

![Not-found card for a topic absent from the policy corpus](docs/evidence/screenshots/current/03-not-found.png)
*When the topic is not in the 21-document corpus, the system returns a structured not-found card with related area chips. No fabrication.*

![Graduate audience toggle active, returning a grad-specific GPA requirement answer](docs/evidence/screenshots/current/04-graduate-toggle.png)
*The Grad audience toggle filters retrieval to graduate-applicable chunks. Answer cites Academic Standing (Graduate), Doctoral, and Master's degree requirements.*

![Source attribution chips showing multiple retrieved policy documents](docs/evidence/screenshots/current/05-citation-detail.png)
*Source chips below the answer summary identify every retrieved document. Each chip links to the official policy URL.*

![Follow-up suggestion chips after a completed answer](docs/evidence/screenshots/current/06-suggestions.png)
*Two contextually generated follow-up questions appear after every answer. Confidence indicator and copy/print controls also shown.*

---

## Headline numbers

| Metric | Value | Source |
|---|---|---|
| Corpus | 21 documents, 346 chunks | `data/chunks_metadata_build.json` |
| Unit tests | 359 passing | `pytest tests/` |
| Golden suite | 24 / 24 passing | `eval/results/golden_latest.json` |
| RAGAS faithfulness | 0.7788 | `eval/results/ragas_v4_judge_gpt4o_mini.json` |
| RAGAS context precision | 0.8976 | `eval/results/ragas_v4_judge_gpt4o_mini.json` |
| Retrieval Recall@4 | 0.906 | `eval/results/retrieval_latest.json` |
| Typical request cost | ~$0.019 | `docs/journey/12-cost.md` |
| OOS request cost | $0.000 | scope gate short-circuits before any API call |

---

## How it works

Every query passes through a six-phase pipeline (`scope → retrieve → assess → refine → generate → emit`) orchestrated by `src/pipeline/answer.py`. The scope gate rejects off-topic queries before any API call; forced tool use (`tool_choice={"type": "any"}`) ensures the model retrieves before it generates; citations are built from chunk metadata rather than from model output, making fabrication structurally detectable. Chapter 08 — System Architecture covers the full design.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {
  'primaryColor':'#1e293b',
  'primaryTextColor':'#f1f5f9',
  'primaryBorderColor':'#475569',
  'lineColor':'#94a3b8',
  'secondaryColor':'#0f172a',
  'tertiaryColor':'#334155',
  'fontFamily':'ui-monospace, SFMono-Regular, Menlo, monospace',
  'fontSize':'14px'
}, 'flowchart': {'nodeSpacing': 60, 'rankSpacing': 70, 'padding': 20, 'htmlLabels': true}}}%%
flowchart LR
    Q[Query]:::input
    Scope[scope]:::phase
    Retrieve[retrieve]:::phase
    Assess[assess]:::phase
    Refine[refine]:::phase
    Generate[generate]:::phase
    Emit[emit]:::phase
    Out[Streamed answer]:::output

    Q --> Scope
    Scope --> Retrieve
    Retrieve --> Assess
    Assess -->|weak| Refine
    Assess -->|good| Generate
    Refine --> Generate
    Generate --> Emit
    Emit --> Out

    classDef input fill:#0ea5e9,stroke:#0284c7,color:#f0f9ff,stroke-width:2px,padding:12px
    classDef phase fill:#0f172a,stroke:#0ea5e9,stroke-width:2px,color:#f0f9ff,padding:12px
    classDef output fill:#1e293b,stroke:#f59e0b,color:#fef3c7,stroke-width:2px,padding:12px
```

---

## Reading the codebase

| Path | What's there |
|---|---|
| `src/pipeline/` | Six-phase pipeline modules + canonical orchestrator (`answer.py`) |
| `src/` | Constants, clients, retrieval (dense + BM25 + RRF), ingest, PDF utilities |
| `api/` | FastAPI routes, Pydantic models, session manager |
| `frontend/` | Vanilla HTML/CSS/JS SPA — no build step |
| `tests/` | 359 unit + integration tests (no API keys required); 12 Playwright e2e in `tests/e2e/` |
| `eval/` | RAGAS, golden, retrieval, load runners + cases + results |
| `docs/journey/` | 13-chapter narrative of every major decision |
| `docs/evidence/` | Audit reports, original course milestone submissions |
| `docs/operations/` | Post-deploy runbook: health checks, e2e smoke suite, rollback |
| `data/` | 21 source policy documents + chunk metadata |
| `index/chroma/` | Committed Chroma index (deterministic deploys) |
| `prompts/` | System prompt (`system_policy.txt`) |

---

## The journey

Thirteen chapters describing what was built and why, from problem framing to deployment to lessons learned. Full index at [`docs/journey/README.md`](docs/journey/README.md).

**Foundation** — why this exists, who it serves, what the answer must look like:

1. [Problem & Users](docs/journey/01-problem-and-users.md) — user friction, three user types, three answer properties (cited, bounded, audience-aware)
2. [Choosing the Generation Model](docs/journey/02-model-selection.md) — M03 evaluation: gpt-4o-mini 23/30, Claude 30/30; the disqualifying OOS refusal failure
3. [Prompt Design](docs/journey/03-prompt-design.md) — 9-rule, 2,710-char direct-instruction prompt; M04 V1/V2/V3 all tied, V1 selected for simplicity
4. [Tool Calling](docs/journey/04-tool-calling.md) — one tool, two-call pattern, why `clarify_question` was removed
5. [The Fine-tuning Decision](docs/journey/05-fine-tuning-decision.md) — three reasons not to fine-tune; why RAG solves the right problem

**Engineering** — how the system is built:

6. [The RAG Pipeline](docs/journey/06-rag-pipeline.md) — 21 sources, 346 chunks, paragraph-aware chunking, dense + BM25 + RRF hybrid retrieval
7. [Multimodal Scope](docs/journey/07-multimodal-scope.md) — PDF upload mode; why image and audio were deliberately excluded
8. [System Architecture](docs/journey/08-architecture.md) — six-phase pipeline; citations from chunk metadata, never from model output
9. [Evaluation](docs/journey/09-evaluation.md) — five layers: 359 unit tests, 24/24 golden, Recall@4 = 0.906, RAGAS faithfulness 0.7788, 12 e2e smoke tests

**Operation** — how it runs:

10. [Security](docs/journey/10-security.md) — three threat vectors; rate limit, scope gate, bandit scan, non-root container
11. [Deployment](docs/journey/11-deployment.md) — homelab Ubuntu 24.04, Cloudflare Tunnel, deterministic Chroma index baked into image
12. [Cost Analysis](docs/journey/12-cost.md) — $0.019 typical, $0 OOS; projections at 100/1k/10k queries/month
13. [Lessons Learned](docs/journey/13-lessons.md) — judge bias, silent cost regression, three-pipeline debt; what held up

---

## Run it locally

```bash
cp .env.example .env
# Edit .env: add ANTHROPIC_API_KEY and OPENAI_API_KEY
docker compose up
# open http://localhost:8000
```

The Chroma index is committed to the repository — retrievals are deterministic and no corpus rebuild is required on first run. For full deployment architecture (Cloudflare Tunnel, CI workflows, production hardening) see [docs/journey/11-deployment.md](docs/journey/11-deployment.md).

---

## Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, SSE streaming |
| Generation | Claude Sonnet (`claude-sonnet-4-6`, Anthropic API) |
| Embedding | `text-embedding-3-small` (OpenAI API) |
| Vector store | ChromaDB, persisted to `index/chroma/`, committed to repo |
| Retrieval | Hybrid dense + BM25 (rank-bm25) + Reciprocal Rank Fusion |
| Frontend | Vanilla HTML, CSS, JS — no framework, no build step |
| Deployment | Docker Compose, Cloudflare Tunnel, self-hosted Ubuntu 24.04 |
| CI | 5 GitHub Actions workflows (tests, lint, golden suite, RAGAS, Docker build) |

---

## What this project shows

At Recall@4 = 0.906, the measurable gap between model families on answer grounding is smaller than the gap between a well-bounded pipeline and an unbounded one — scope gating, assess-phase confidence classification, and one-round refinement are worth more than a model upgrade on a well-retrieved corpus. Citations are not a polish feature: a system that must cite specific source documents and page anchors cannot fabricate without exposing itself, which is what makes the faithfulness score meaningful rather than gameable. Refusal is harder to build than fluent answering, and more useful — a RAG system that answers every query confidently is broken.

---

## Authors & acknowledgments

- **Naga Sathwik Reddy Gona** — primary developer
- **Esha Mattoo** — partner contributor
- **Dr. Archit Parnami** — instructor, DSBA 6010 / ITIS 6010, Spring 2026

---

## Disclaimer

This is an unofficial educational project. See [DISCLAIMER.md](DISCLAIMER.md) for full legal language on unofficial status, data provenance, and liability.
