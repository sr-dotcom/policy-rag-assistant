---
title: Architecture
updated: 2026-04-11
---

# Architecture

## Overview
FastAPI backend serves a vanilla JS SPA. Backend handles query processing via a hybrid retrieval pipeline (dense + BM25 + RRF), scope gating, and Claude-powered answer generation with citation tracking. ChromaDB provides vector storage.

## Key Components
- **api/main.py** — FastAPI routes, lifespan, upload handling. OVERSIZED at 793L — refactor candidate.
- **src/answer_pipeline.py** — Core RAG pipeline. OVERSIZED at 877L — god module, refactor candidate.
- **src/agent.py** — PolicyAgent with assess-decide-act loop. NOTE: streaming path (.stream()) bypasses agent reasoning.
- **src/retrieval.py** — Hybrid dense + BM25 + Reciprocal Rank Fusion.
- **src/constants.py** — All configuration centralized here. 88-entry colloquial query map.

## Data Flow
1. User query → scope gate (reject off-topic) → hybrid retrieval → rerank → Claude generation → SSE stream → frontend render

## Architecture Decisions
- **WHY hybrid retrieval:** Dense-only missed keyword-specific policy terms. BM25 catches exact matches. RRF fuses rankings.
- **WHY vanilla JS frontend:** Single-page chat doesn't justify React/Vue build complexity.
- **WHY SSE over WebSocket:** Unidirectional streaming is simpler. No bidirectional needs.
- **WHY ChromaDB:** Local-first, SQLite-backed, no external service dependency.

## Known Debt
- answer_pipeline.py + pipeline_helpers.py boundary is unclear (877L + 552L)
- PolicyAgent.stream() diverges from PolicyAgent.run() — agent reasoning is dead code for real users
- Chunking constants duplicated in ingest.py and pdf_utils.py
- Eval runners (9) share copy-pasted patterns instead of shared utilities
