---
title: Project Brief
updated: 2026-04-11
---

# PolicyBot — Project Brief

## Purpose
RAG-based policy Q&A chatbot. Users ask questions about organizational policies, system retrieves relevant chunks via hybrid search, Claude generates cited answers with streaming.

## Target Users
- Employees needing quick policy answers
- Administrators managing policy documents

## Core Requirements
- Answer policy questions accurately with citations to source documents
- Reject off-topic queries via scope gate (before wasting retrieval tokens)
- Support PDF upload for additional policy documents
- Stream responses in real-time via SSE
- Maintain 24/24 golden test pass rate, faithfulness >= 0.65 on RAGAS

## Current Metrics
- 21 policy sources, 346 chunks
- Golden tests: 24/24 passing
- Agent tests: 16/16 passing
- RAGAS faithfulness: 0.6938
- RAGAS context precision: 0.7536
