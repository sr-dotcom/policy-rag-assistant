# M07 — RAG Pipeline Implementation

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10
**Instructor:** Dr. Archit Parnami
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo
**Submitted:** March 3, 2026
**Status:** DRAFT — content authoring pending

## Problem
<!-- DRAFT: dense-only retrieval missing exact-match vocabulary; need for hybrid search; chunk quality issues at corpus scale -->

## Approach
<!-- DRAFT: BM25 + dense (text-embedding-3-small) + RRF (k=60); colloquial synonym map; source-title boost; audience filtering -->

## Outcome
<!-- DRAFT: Recall@4 = 0.962 (51/53); hybrid outperforms dense-only by ~12% recall; 346 chunks ingested from 21 sources -->

## Evidence
<!-- DRAFT: docs/evidence/milestones/M07/ (m7-product-foundation archive); eval/results/retrieval_latest.json -->

## Limitations
<!-- DRAFT: BM25 sensitive to vocabulary; chunk boundaries can split context; no cross-chunk reference resolution -->

## References

Source: docs/evidence/milestones/M07/ (m7-product-foundation archive)
Related: M05-tool-calling.md, M08-multimodal.md, src/retrieval.py, src/ingest.py
