# The Journey

This document set narrates how the UNC Charlotte Academic Policy Assistant
was built — the decisions, the tradeoffs, the build sequence — described
in their final form. Each chapter describes the current state of the
system, and says so where it describes an earlier one.

For the original course milestone submissions as graded, see
`docs/evidence/milestones/`.

---

## Foundation
*Why this exists, who it serves, and what shape the answer must take.*

| Chapter | Topic | What it covers |
|---|---|---|
| [01](./01-problem-and-users.md) | Problem & Users | User friction, three user types (UG/grad/advisors), three answer properties (cited, bounded, audience-aware). |
| [02](./02-model-selection.md) | Choosing the Generation Model | M03 scores: gpt-4o-mini 23/30 (failed OOS refusal), Claude 30/30 selected; four selection constraints. |
| [03](./03-prompt-design.md) | Prompt Design | 9-rule, 2,980-char direct-instruction prompt; M04 V1/V2/V3 all tied — V1 selected for simplicity. |
| [04](./04-tool-calling.md) | Tool Calling | One tool (retrieve_policy_chunks); two-call pattern (tool_choice=any, then a call without tools); why clarify_question was removed. |
| [05](./05-fine-tuning-decision.md) | The Fine-tuning Decision | Three reasons not to fine-tune: metrics saturated, RAG vs fine-tuning solve different problems, API unavailable. |

## Engineering
*How the system is built. Architecture, data, evaluation.*

| Chapter | Topic | What it covers |
|---|---|---|
| [06](./06-rag-pipeline.md) | The RAG Pipeline | 21 sources, 346 chunks; paragraph-aware chunking (200–600 chars, 120-char overlap); dense + BM25 + RRF retrieval. |
| [07](./07-multimodal-scope.md) | Multimodal Scope | PDF upload mode (PyMuPDF → paragraph chunks → vectors in memory); image/audio excluded — citation contract requires retrievable text. |
| [08](./08-architecture.md) | System Architecture | Six-phase pipeline (scope → retrieve → assess → refine → generate → emit); source list from chunk metadata, never from model output. |
| [09](./09-evaluation.md) | Evaluation | Five layers: more than 370 unit tests, 24/24 golden, recall@4 = 0.896, RAGAS faithfulness 0.7788 (gpt-4o-mini judge), 12 Playwright e2e. |

## Operation
*How the system runs. Security, deployment, cost, what we learned.*

| Chapter | Topic | What it covers |
|---|---|---|
| [10](./10-security.md) | Security | Three threats (API-key exfiltration, LLM-cost DoS, prompt injection); rate limit, daily limit, scope gate, bandit scan, non-root container. |
| [11](./11-deployment.md) | Deployment | First on a homelab Ubuntu 24.04 server behind Cloudflare Tunnel, now on an Oracle ARM server; single Docker container; Chroma index baked into the image. |
| [12](./12-cost.md) | Cost Analysis | Per-request cost estimate (~$0.019 typical, $0 for word-list refusals); projections at 100 / 1k / 10k queries/month; cost defenses in code. |
| [13](./13-lessons.md) | Lessons Learned | The RAGAS judge, silent cost regression, three-pipeline debt — and what held: M002 canonical path, assess phase, test discipline. |

---

## Reading order

The chapters are ordered for sequential reading. A reviewer with 20 minutes
should start with **08 — System Architecture** and **09 — Evaluation**. A
reviewer evaluating engineering judgment should add **12 — Cost Analysis**
and **13 — Lessons Learned**.

An interactive single-file version covering every phase of the system is available at [system-journey.html](./system-journey.html).

## Evidence archive

Supporting artifacts (raw data, test reports, screenshots, original course
milestone submissions) live in [`docs/evidence/`](../evidence/). The journey
chapters cite into this archive where helpful.
