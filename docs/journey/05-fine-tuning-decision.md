# Chapter 05 — The Fine-tuning Decision

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## The question

Course milestone M06 required a formal decision: fine-tune the
generation model on UNC Charlotte policy text, or rely on prompting
against retrieved context. The default assumption from outside the
project is often that fine-tuning improves domain-specific
performance. We chose not to fine-tune.

The original evidence and analysis are at
`docs/evidence/milestones/M06/M06-fine-tuning-decision.md`.

---

## Why not

Three reasons drove the decision. Each is specific to this project
and its constraints.

### 1. Performance was already saturating — fine-tuning had nothing to improve

By the time M06 was written, the pipeline passed all its tests: 24/24
golden test cases (M05), 8/8 new-source test cases (M06), 100% citation
rate, 100% not-found rate, 100% OOS refusal rate across all tested
categories. The 8/8 is from 11 March 2026. The M06 report in this
repository is from a second run, on 22 March, and shows 7/8: one answer
did not use an expected phrase.

Fine-tuning is a tool for closing a performance gap. There was no
gap to close. The M06 evidence states directly: *"Task performance:
M5: PASS 24/24 (100%); M6: PASS 8/8 (100%) — prompting already
saturates all measurable metrics."*

Adding fine-tuning to a system that already passes all tests is
adding complexity without a measurable benefit.

### 2. Fine-tuning and RAG solve different problems

Fine-tuning shifts the model's parametric prior — what the model
"knows" from training. RAG augments the model's context — what the
model is shown at inference time.

For a system where every factual claim must be traceable to a
retrieved source document, the parametric prior is the wrong place
to encode policy facts. A fine-tuned model is more likely to answer
from memory and harder to constrain to retrieved evidence. The
citation contract — every fact traceable to a specific chunk — is
easier to enforce when the model is explicitly told "use ONLY the
provided context" than when the model has internalized policy facts
that compete with that instruction.

Part of the critical behavior is in code, not in the model: the scope
gate refuses the topics on its word lists, and the source list is built
from chunk metadata. Fine-tuning cannot replace code.
The M06 evidence notes: *"Output constraints: Scope gate, Not Found
string, and citation building are enforced in code — fine-tuning
cannot replicate code-level guarantees."* In the current pipeline the
model can also decide on "Not Found" (Chapter 03).

### 3. The maintenance cost of fine-tuning is real

Fine-tuning produces a model artifact that decouples from the source
documents. The corpus is not static: UNC Charlotte updates academic
policies annually, sometimes mid-year. When the catalog changes, a
fine-tuned model's training is stale.

Closing that gap requires retraining, validation, and redeployment
for every policy update. The RAG approach updates by re-ingesting
the changed document: edit `data/source_registry.csv`, replace the
source file in `data/sources/`, run `python -m src.ingest`. One
command, minutes, one commit. The committed Chroma index reflects
the new corpus immediately.

---

## A fourth constraint: the API does not expose it

`claude-sonnet-4-6` does not expose a fine-tuning API in this
project's workflow. This is a practical floor beneath the theoretical
debate — even if fine-tuning were the right choice, it was not
available for the model under evaluation. The M06 evidence lists this
explicitly: *"Model API availability: claude-sonnet-4-6 does
not expose a fine-tuning API in this project's workflow."*

---

## Prompt selection (related decision from M04)

The related decision from M04 — which prompting strategy to use —
was resolved by testing three variants on 40 cases:

| Variant | Strategy | Citation rate | Not Found rate | Refusal rate | Score |
|---------|----------|:-------------:|:--------------:|:------------:|-------|
| V1 (selected) | Direct instruction | 100% | 100% | 100% | Tied |
| V2 | Few-shot examples | 100% | 100% | 100% | Tied |
| V3 | Hidden chain-of-thought | 100% | 100% | 100% | Tied |

All three variants tied on every measured criterion. V1 — direct
instruction — was selected because it is the shortest, uses the
fewest tokens, and adds the least complexity. The system prompt at
`prompts/system_policy.txt` (2,980 chars as of April 2026) is the
direct-instruction variant grown through iterative refinement.

---

## What we'd reconsider it for

Fine-tuning would be the right choice under different conditions:

- The domain required specialized terminology or reasoning patterns
  genuinely absent from the base model's training (legal citations,
  medical dosing, rare engineering standards).
- The corpus were an order of magnitude larger and stable over years.
- The use case required offline operation with no retrieval round-trip.
- Latency budget required eliminating the retrieval call entirely and
  the model needed to answer from memory.

None of these apply to UNC Charlotte academic policy. The vocabulary
is standard English. The corpus is 21 documents. The deployment is
API-connected. Latency is measured in seconds, not milliseconds.

---

## What this decision shows

For most projects at this scale in 2026, RAG with prompting is the
correct architecture for "the model doesn't know about my domain."
The choice is rarely close once corpus size and maintenance horizon
are stated honestly.

The temptation to fine-tune often comes from confusing two different
problems: "make the model more knowledgeable about my domain" and
"make the model more constrained to my corpus." RAG helps with the
second problem, because it puts the right text in front of the model.
Fine-tuning may help with the first,
but only when the base model genuinely lacks the vocabulary or
reasoning patterns needed — which Claude Sonnet 4 does not lack for
UNC Charlotte policy text.
