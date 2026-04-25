# M10 — Agent Architecture & Unification

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10
**Instructor:** Dr. Archit Parnami
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo
**Submitted:** March 24, 2026
**Status:** DRAFT — content authoring pending

## Problem
<!-- DRAFT: answer_pipeline.py was 877 lines; streaming path skipped the Assess-Decide-Act loop; two divergent code paths for sync vs streaming responses -->

## Approach
<!-- DRAFT: refactor into src/pipeline/ package (answer, scope, retrieve, assess, refine, generate, emit); typed SSE event dataclasses; M002 unification sprint Apr 19-23 -->

## Outcome
<!-- DRAFT: pipeline refactored to src/pipeline/; faithfulness improved to 0.7223 (+0.0285); 355 tests passing -->

## Evidence
<!-- DRAFT: docs/evidence/milestones/M002/verification-report.md; eval/results/ragas_v4_post_m002_unification.json -->

## Limitations
<!-- DRAFT: PolicyAgent.stream() still skips assess-decide-act loop (known divergence); see api/main.py comments -->

## References

Source: docs/evidence/milestones/M002/verification-report.md; M002 unification commits Apr 19–23
Related: M09-mvp.md, M11-performance.md, src/pipeline/, src/agent.py
