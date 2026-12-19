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
    API[FastAPI app<br/>Docker on an ARM server]:::core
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

For a condensed interactive walkthrough of the system design, open [docs/journey/system-journey.html](docs/journey/system-journey.html) in a browser. It covers the full pipeline and the engineering decisions behind it in a single self-contained file, no server required.

---

## What it does

Students ask natural-language questions about UNC Charlotte academic policies — probation thresholds, withdrawal deadlines, grade replacement rules, graduation requirements — and receive answers based on the retrieved text of 21 official policy documents. Each answer lists the sources that the search found, with title, section and a link to the official page. Common off-topic questions (immigration, housing, financial aid) are refused with a redirect to the appropriate office. When the documents do not hold the answer, the model is told to reply "Not Found" instead of guessing.

---

## Live demo

| | |
|---|---|
| Production | https://policy.gnsr.dev |
| Limit | 100 questions and uploads a day, for all visitors together |
| Repository | (this repo) |
| Course | DSBA 6010 / ITIS 6010, Spring 2026 |
| Instructor | Dr. Archit Parnami |

---


## Headline numbers

| Metric | Value | Source |
|---|---|---|
| Corpus | 21 documents, 346 chunks | `data/chunks_metadata_build.json` |
| Unit tests | More than 370 passing | `pytest tests/` |
| Golden suite | 24 of 24 passed, 23 April 2026 | `eval/results/golden_latest.json` |
| RAGAS faithfulness | 0.7788 | `eval/results/ragas_v4_judge_gpt4o_mini.json` |
| RAGAS context precision | 0.8976 | `eval/results/ragas_v4_judge_gpt4o_mini.json` |
| Retrieval Recall@4 | 0.896 on 48 questions | `eval/results/retrieval_latest.json` |
| Typical request cost | ~$0.019 (estimate) | `docs/journey/12-cost.md` |
| Off-topic request cost | $0.000 | no API call when the question matches the scope gate's word lists |

How to read these numbers:

- **Recall@4** is the share of the right documents that show up in the top 4 results, averaged over the questions. It counts documents, not passages. It was measured on embedding search alone; the live app uses hybrid search, and no saved run measures that ([Chapter 9](docs/journey/09-evaluation.md)). Five of the 53 questions in the evaluation file have no right document, so they are left out. Counted as hits, they would give 0.906.
- **Golden suite:** 24 questions were run on 23 April 2026. Four off-topic questions were added in December 2026 and have not been run yet. The suite checks that an answer has citations or that the app declined to answer. It does not check that an answer is right.
- **RAGAS** was run on 26 April 2026. The judge read chunks from embedding search, although the app had answered from hybrid search. `ragas_run.py` now gives the judge the chunks the app used, but the scores have not been measured again.
- **Model:** both of those runs used Claude Sonnet 4. The app moved to `claude-sonnet-4-6` later on 26 April 2026.
- **Checks on GitHub:** the golden suite (on pull requests) and the RAGAS check (every Monday) are set up as workflows, but neither has run its questions on GitHub yet. GitHub skips both until the API keys are stored there and `RUN_PAID_EVALS` is `true`.

---

## How it works

Every query passes through a six-phase pipeline (`scope → retrieve → assess → refine → generate → emit`) orchestrated by `src/pipeline/answer.py`. The scope gate turns away questions that match its off-topic word lists before any API call. Forced tool use (`tool_choice={"type": "any"}`) makes the model write a search query first, so every answer is written with the search results in front of it. The source list is built from chunk metadata, not from the model's text, so every listed source is a real document. Chapter 08 — System Architecture covers the full design.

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
| `tests/` | More than 370 unit + integration tests (no API keys required); 12 Playwright e2e in `tests/e2e/` |
| `eval/` | RAGAS, golden, retrieval, load runners + cases + results |
| `docs/journey/` | 13-chapter narrative of every major decision |
| `docs/evidence/` | Audit reports, original course milestone submissions |
| `docs/operations/` | Post-deploy runbook: health checks, e2e smoke suite, rollback |
| `data/` | 21 source policy documents + chunk metadata |
| `index/chroma/` | Committed Chroma index, the same for every copy |
| `prompts/` | System prompt (`system_policy.txt`) |

---

## The journey

Thirteen chapters describing what was built and why, from problem framing to deployment to lessons learned. Full index at [`docs/journey/README.md`](docs/journey/README.md).

**Foundation** — why this exists, who it serves, what the answer must look like:

1. [Problem & Users](docs/journey/01-problem-and-users.md) — user friction, three user types, three answer properties (cited, bounded, audience-aware)
2. [Choosing the Generation Model](docs/journey/02-model-selection.md) — M03 evaluation: gpt-4o-mini 23/30, Claude 30/30; the disqualifying OOS refusal failure
3. [Prompt Design](docs/journey/03-prompt-design.md) — 9-rule, 2,980-char direct-instruction prompt; M04 V1/V2/V3 all tied, V1 selected for simplicity
4. [Tool Calling](docs/journey/04-tool-calling.md) — one tool, two-call pattern, why `clarify_question` was removed
5. [The Fine-tuning Decision](docs/journey/05-fine-tuning-decision.md) — three reasons not to fine-tune; why RAG solves the right problem

**Engineering** — how the system is built:

6. [The RAG Pipeline](docs/journey/06-rag-pipeline.md) — 21 sources, 346 chunks, paragraph-aware chunking, dense + BM25 + RRF hybrid retrieval
7. [Multimodal Scope](docs/journey/07-multimodal-scope.md) — PDF upload mode; why image and audio were deliberately excluded
8. [System Architecture](docs/journey/08-architecture.md) — six-phase pipeline; source list from chunk metadata, never from model output
9. [Evaluation](docs/journey/09-evaluation.md) — five layers: more than 370 unit tests, 24/24 golden, Recall@4 = 0.896, RAGAS faithfulness 0.7788, 12 e2e smoke tests

**Operation** — how it runs:

10. [Security](docs/journey/10-security.md) — three threat vectors; rate limit, daily limit, scope gate, bandit scan, non-root container
11. [Deployment](docs/journey/11-deployment.md) — first on a home server, now on an Oracle ARM server; Cloudflare Tunnel, Chroma index baked into the image
12. [Cost Analysis](docs/journey/12-cost.md) — estimates: ~$0.019 typical, $0 for word-list refusals; projections at 100/1k/10k queries/month
13. [Lessons Learned](docs/journey/13-lessons.md) — the RAGAS judge, silent cost regression, three-pipeline debt; what held up

---

## Run it locally

```bash
cp .env.example .env
# Edit .env: add ANTHROPIC_API_KEY and OPENAI_API_KEY
docker compose up
# open http://localhost:8000
```

The Chroma index is committed to the repository, so every copy searches the same index and the first run needs no rebuild. For full deployment architecture (Cloudflare Tunnel, CI workflows, production hardening) see [docs/journey/11-deployment.md](docs/journey/11-deployment.md).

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
| Deployment | Docker, Cloudflare Tunnel, Oracle Ampere A1 server (arm64) |
| CI | 5 GitHub Actions workflows (tests and lint, Docker build check, image build for amd64 and arm64, golden suite, RAGAS) |

---

## What this project shows

The scope gate, the confidence check and the single retry decide when the app refuses, adds a warning or searches again. How much they are worth next to a better model has not been measured: no saved run turns one off, and none compares two models in this pipeline. The one saved model comparison ([Chapter 2](docs/journey/02-model-selection.md)) gave three models the same three questions outside the pipeline. It ruled out `gpt-4o-mini` for missing a refusal, not for poor grounding. Citations are not a polish feature: the source list comes from the search, not from the model, so a reader can open the real policy and check the answer. Refusal is harder to build than fluent answering, and more useful — a RAG system that answers every query confidently is broken.

---

## Authors & acknowledgments

- **Naga Sathwik Reddy Gona** — primary developer
- **Esha Mattoo** — partner contributor
- **Dr. Archit Parnami** — instructor, DSBA 6010 / ITIS 6010, Spring 2026

---

## Disclaimer

This is an unofficial educational project. See [DISCLAIMER.md](DISCLAIMER.md) for full legal language on unofficial status, data provenance, and liability.
