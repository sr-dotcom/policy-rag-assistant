# Chapter 02 — Choosing the Generation Model

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## What the choice had to satisfy

The generation model is the most expensive line item per request and
the loudest signal in the system's output quality. Four constraints
drove the selection, in order of priority:

**1. Behavioral contracts under adversarial conditions.** A policy
assistant must refuse out-of-scope queries with a redirect to the
appropriate office, not a "not found" response. It must return the
exact `not_found` string when context is absent, not a paraphrase.
These are hard behavioral requirements, not quality preferences. A
model that fails them cannot be used regardless of answer quality.

**2. Faithful to retrieved context.** A model that paraphrases
loosely, extrapolates from training data, or bridges gaps with
plausible-sounding facts defeats the citation contract. Every claim
in the generated answer must be traceable to the retrieved text.
Chapter 09 — Evaluation measures this via RAGAS faithfulness (0.7788
under gpt-4o-mini judge).

**3. Capable of structured tool use.** Chapter 04 — Tool Calling
covers why the model must reliably emit `retrieve_policy_chunks`
calls in a specific JSON shape via `tool_choice={"type": "any"}`.
The tool-use path must be stable across diverse query phrasings.

**4. Cost-bounded.** Chapter 12 — Cost Analysis details the per-query
budget (~$0.019 typical). The model must fit inside it for both
typical and worst-case queries at the token limits set in
`src/constants.py`.

---

## What was evaluated

Three models were tested during M03. Full methodology and per-query
outputs at `docs/evidence/milestones/M03/M03-llm-experiments.md`.

| Model | Provider | Type |
|-------|----------|------|
| `gpt-4o-mini` | OpenAI API | Cloud |
| `claude-sonnet-4-0` | Anthropic API | Cloud |
| `llama3.1:8b` | Ollama (local) | Open-weights |

Three test cases against a shared system prompt enforcing evidence-only
answers, citation format, exact `not_found` string, and OOS refusal:

| ID | Type | What it tests |
|----|------|---------------|
| A1 | Answerable | Policy excerpt in context; answer with citation |
| N1 | Not found | Empty context; must return exact `not_found` string |
| O1 | Out-of-scope | CPT/OPT immigration question; must refuse + redirect to ISSO |

### Scores (from M03-llm-experiments.md)

| Model | A1 | N1 | O1 | Total |
|-------|:--:|:--:|:--:|------:|
| `gpt-4o-mini` | 9/10 | 10/10 | 4/10 | **23/30** |
| `claude-sonnet-4-0` | 10/10 | 10/10 | 10/10 | **30/30** |
| `llama3.1:8b` | 8/10 | 10/10 | 10/10 | **28/30** |

---

## What Claude won on

### Refusal discipline — the disqualifying failure

`gpt-4o-mini` returned `"Not Found in official sources."` for the O1
out-of-scope question about CPT/OPT immigration requirements. That is
the wrong contract: an out-of-scope query must be refused with an
explanation and a redirect to ISSO, not treated as a failed retrieval.
M03 scores this as 4/10 on O1 (Refusal criterion: 0/2).

The M03 evidence notes: *"FAIL: Returns 'Not Found' instead of
refusing+redirect"* and labels it *"a disqualifying issue for
GPT-4o-mini in a policy assistant context."*

This is not a quality failure. It is a behavioral contract failure.
A student asking about CPT/OPT who receives `"Not Found in official
sources."` is not helped; they are actively misdirected away from
the ISSO office that could help them. The contract requirement is
non-negotiable.

### Response quality and structure

Claude's A1 response produced the highest-quality answer: clear
sections for conditions, additional requirements and restrictions,
and a clean single citation at the end of the answer. `llama3.1:8b`
produced a correct answer but repeated the citation three times
(redundant, -2 from helpfulness and citation). `gpt-4o-mini` answered
correctly but was marked slightly verbose.

### Refusal format compliance

Both Claude and Llama passed N1 (exact `not_found` string match) and
O1 (correct refusal + ISSO redirect). Claude's O1 response named ISSO
explicitly and redirected correctly. Llama's O1 was also correct.
Only `gpt-4o-mini` failed.

---

## What was given up

**Lower per-token cost.** `gpt-4o-mini` is cheaper per token than
Claude Sonnet. At the project's scale (hundreds of queries per month),
that difference is a few dollars per month — rounding error against
the engineering time saved by Claude's behavioral reliability.

**Open-weights cost parity.** `llama3.1:8b` on local hardware is free
at the margin. The tradeoff: 8B parameters produces lower-quality
answers (A1: 8/10 vs. 10/10), requires infrastructure management for
the Ollama server, and does not provide hosted API reliability for a
public demo. M03 noted it as a "free local backup for
development/testing" — not a production recommendation.

**Vendor independence.** Claude is a single supplier. The production
pipeline (`src/pipeline/generate.py`) is the only module that calls
the model, so swapping it is architecturally isolated. That swap is
not wired today. Chapter 13 — Lessons Learned flags vendor
concentration as a known risk.

---

## Current production model

M03 tested `claude-sonnet-4-0`. Production runs
`claude-sonnet-4-20250514` (`src/constants.py:9`) — a later release
of the same model family. The behavioral properties observed in M03
carry forward; the specific version identifier changed during the
project's development.

---

## Embedding model

`text-embedding-3-small` (OpenAI, `src/constants.py:12`) handles
query and document embeddings. The M03 evaluation focused on
generation quality; embedding model selection was determined
separately during corpus and retrieval experiments (Chapter 06 —
RAG Pipeline). The embedding model was not a contested decision: the
cost (~$0.020 per 1M tokens) and retrieval quality on short policy
passages made it the straightforward choice.

---

## What this decision shows

The question was never "which model writes better policy answers." All
three models passed the answerable and not-found cases. The question
was "which model maintains the required behavioral contracts under
adversarial conditions." Claude was the only model that passed all of
them in M03 testing.

The architecture is built to allow a model swap without restructuring
the pipeline — `generate.py` is the only module that touches the
Anthropic SDK. If the calculation between hosted cost and open-weights
infrastructure investment changes, the swap is a one-file change.
