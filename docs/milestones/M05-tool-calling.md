# M05 — Tool Calling Integration

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10
**Instructor:** Dr. Archit Parnami
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo
**Submitted:** February 17, 2026
**Status:** DRAFT — content authoring pending

## Problem
<!-- DRAFT: why forced tool calling was necessary (vs free-form generation); risk of training-data answers without retrieval -->

## Approach
<!-- DRAFT: Anthropic tool_choice={"type":"any"}, retrieve_policy_chunks tool schema, integration with hybrid retrieval -->

## Outcome
<!-- DRAFT: 100% retrieval coverage; golden test suite passing; no hallucinated citations -->

## Evidence
<!-- DRAFT: eval/cases/golden_24.json; eval/results/golden_latest.json; src/tool_schema.py -->

## Limitations
<!-- DRAFT: forced tool use adds one API call per query; latency vs coverage tradeoff -->

## References

Source: docs/evidence/planning/2026-02-16-milestone-5-tool-calling-retrieval-runtime.md; commits Feb 10–17
Related: M04-prompt-engineering.md, M07-rag-pipeline.md
