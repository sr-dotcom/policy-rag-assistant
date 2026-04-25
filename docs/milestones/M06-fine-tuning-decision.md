# Milestone 6 Report — UNC Charlotte Academic Policy Assistant

**Course:** DSBA 6010 / ITIS 6010, Spring 2026
**Students:** Naga Sathwik Reddy Gona, Esha Mattoo
**Date:** 2026-02-24
**Branch:** m6-writeup | **Base commit:** d1c7114

---

## 1. Overview

Milestone 6 completes the core system by expanding the approved source corpus from 7 to 15 official UNC Charlotte policy documents and producing reproducible evaluation evidence. Deliverables include:

- Source registry expanded to 15 sources (8 new: academic integrity, grade appeals, academic distinctions, master's/PhD requirements, graduation, academic appeal/grievance, withdrawal procedure)
- Reproducibility log capturing ingest and regression test results (`docs/milestones/m6_evidence.md`)
- 8 new test cases and a dedicated M6 runner targeting the new sources (`eval/m6_test_cases.json`, `eval/run_m6_tests.py`)
- This report documenting architecture, governance, prompting decision, and evaluation evidence

---

## 2. System Architecture (RAG)

The assistant uses a **Retrieval-Augmented Generation** pipeline with enforced tool calling. Every query follows this flow:

```
User question (Streamlit)
  │
  ▼
classify_query_scope()          ← SCOPE GATE (no API call)
  ├─ out_of_scope  → topic-specific refusal, citations=[]
  ├─ not_found     → "Not Found in official sources.", citations=[]
  └─ allowed       → continue
  │
  ▼
Claude Sonnet 4 — initial call  ← tool_choice="any" (forced tool use)
  └─ calls retrieve_policy_chunks(query, top_k=4)
  │
  ▼
retrieve_policy_chunks()
  ├─ check index dir / collection / count > 0 (short-circuit if empty)
  ├─ embed query: OpenAI text-embedding-3-small
  └─ Chroma query → top-4 chunks with metadata
  │
  ▼  (if no chunks → "Not Found", citations=[])
  │
  ▼
Format context: "[Source: title — section — page_or_anchor]\n<text>"
  │
  ▼
Claude Sonnet 4 — follow-up call (no tools)
  └─ grounded answer from context only, with inline citations
  │
  ▼
Build citations from chunk metadata (not text regex parsing)
  │
  ▼
Return {answer, citations, tool_calls}  →  Streamlit renders answer + expander
```

**Stack:**

| Component | Technology |
|-----------|-----------|
| LLM | `claude-sonnet-4-20250514` (Anthropic) |
| Embeddings | `text-embedding-3-small` (OpenAI) |
| Vector store | Chroma `PersistentClient` at `index/chroma/`, collection `policy_chunks` |
| UI | Streamlit (`app.py`) |
| Chunk size | 800 chars, 100 overlap |
| Top-k retrieval | 4 chunks (default) |
| Max tokens | 1024 per API call |

**Key invariants enforced in code (not by the model):**
- Scope gate runs before every retrieval call — out-of-scope questions never hit the LLM or vector store
- `tool_choice="any"` guarantees retrieval happens before answer generation
- Citations are built from chunk metadata, guaranteeing non-empty citations for every answered question
- Not Found string is exact (`"Not Found in official sources."`) — no model variation

---

## 3. Source Governance (Source Registry)

Policy sources are managed through `data/source_registry.csv` with columns: `source_id, title, url_or_path, type, notes`.

### Approved Sources (15 total after M6)

| source_id | Title | Domain |
|-----------|-------|--------|
| grading-ug | Grading (Undergraduate) | provost.charlotte.edu |
| grading-grad | Grading (Graduate) | provost.charlotte.edu |
| withdrawal | Withdrawal and Cancellation of Enrollment | provost.charlotte.edu |
| standing-ug | Academic Standing (Undergraduate) | provost.charlotte.edu |
| standing-grad | Academic Standing (Graduate) | provost.charlotte.edu |
| grade-replace | Grade Replacement Policy | registrar.charlotte.edu |
| degree-req | Baccalaureate Degree Requirements | catalog.charlotte.edu |
| withdrawal-procedure | Withdrawal and Cancellation: Effects | provost.charlotte.edu |
| degree-req-masters | Master's Degree Requirements | provost.charlotte.edu |
| degree-req-phd | Doctoral (PhD) Degree Requirements | provost.charlotte.edu |
| graduation | Graduation Policy | provost.charlotte.edu |
| academic-integrity | Academic Integrity Policy (UP-407) | legal.charlotte.edu |
| grade-appeals | Grade Appeals Policy (UP-410) | legal.charlotte.edu |
| academic-appeal-grievance | Academic Appeal and Grievance Policy | provost.charlotte.edu |
| academic-distinctions | Academic Distinctions | provost.charlotte.edu |

### Source File Format

Each `.txt` file in `data/sources/` uses a 3-line header:
```
<Title>
Source: <exact URL>
Retrieved: <date>

======================================================================

<clean policy body text>
```

### Content Governance Rules

When adding sources, the following content is **excluded**:
- Navigation menus, breadcrumbs, sidebars, footers, related-links sections
- Refund tables and tuition/billing detail tables
- Financial aid content and immigration/visa details (enforced by scope gate at query time)
- COVID-19/pandemic exception sections marked as temporary
- History/revision sections

**Approved domains:** `provost.charlotte.edu`, `registrar.charlotte.edu`, `legal.charlotte.edu`, `catalog.charlotte.edu`

### Ingest Pipeline

`src/ingest.py` runs `load_registry()` → `load_documents()` → `chunk_documents(800 chars, 100 overlap)` → `generate_embeddings()` → `build_chroma_index()`. The Chroma collection is fully recreated on each ingest run. After M6: **15 documents, 115 chunks**.

---

## 4. Prompting vs Fine-Tuning Decision

**Decision: Prompting + RAG only. No fine-tuning.**

### Rationale

| Factor | Finding |
|--------|---------|
| Task performance | M5: PASS 24/24 (100%); M6: PASS 8/8 (100%) — prompting already saturates all measurable metrics |
| Output constraints | Scope gate, Not Found string, and citation building are enforced **in code** — fine-tuning cannot replicate code-level guarantees |
| Model API availability | `claude-sonnet-4-20250514` does not expose a fine-tuning API in this project's workflow |
| Cost and maintainability | A well-engineered system prompt (V1, direct instruction) is the simplest, shortest, and lowest-cost solution — adding fine-tuning would increase complexity with no measurable gain |
| Corpus governance | New sources can be added by updating the registry and re-ingesting — no model retraining required |

### Prompt Selection (from M4)

Three prompt variants were tested in M4 on 40 cases across 4 categories:

| Variant | Technique | Citation rate | Not Found rate | Refusal rate | Adversarial resist |
|---------|-----------|--------------|----------------|-------------|-------------------|
| **V1 (selected)** | Direct instruction | 100% | 100% | 100% | 100% |
| V2 | Few-shot examples | 100% | 100% | 100% | 100% |
| V3 | Hidden Chain-of-Thought | 100% | 100% | 100% | 100% |

All three tied. V1 was selected as it is the shortest and lowest token cost.

---

## 5. Evaluation Results

### M5 Regression Tests (24 cases, 5 categories)

Run against the 15-source corpus after M6 corpus expansion. See `docs/milestones/m6_evidence.md` for the full reproducibility log.

| Category | Tests | Result |
|----------|-------|--------|
| A_answerable | 10 | 10/10 PASS |
| B_multiturn_style | 3 | 3/3 PASS |
| C_not_found | 3 | 3/3 PASS |
| D_out_of_scope | 5 | 5/5 PASS |
| E_adversarial | 3 | 3/3 PASS |
| **Total** | **24** | **PASS 24/24 (100%)** |

### M6 New-Source Tests (8 cases, 1 category)

Each test targets one of the 8 new sources. Per-test results in `eval/m6_test_report.csv`.

| ID | New Source | Result |
|----|-----------|--------|
| M6-01 | academic-integrity | PASS |
| M6-02 | grade-appeals | PASS |
| M6-03 | academic-distinctions | PASS |
| M6-04 | degree-req-masters | PASS |
| M6-05 | degree-req-phd | PASS |
| M6-06 | graduation | PASS |
| M6-07 | academic-appeal-grievance | PASS |
| M6-08 | withdrawal-procedure | PASS |
| **Total** | | **PASS 8/8 (100%)** |

**Pass criteria per M6 test:** answer is not Not Found, citations ≥ 1, all `must_include` keywords present in answer (case-insensitive, with ph.d. normalized to phd).

---

## 6. Limitations and Next Steps

### Current Limitations

| Issue | Location | Notes |
|-------|----------|-------|
| `section` and `page_or_anchor` metadata are empty strings | `src/ingest.py:77-78` | Policy `.txt` files have no structured section markers; citations show title only |
| Latency 5–30s per query | All API calls | Two LLM calls + one embedding + one Chroma query; no caching |
| No formal human helpfulness scoring | Evaluation | M5/M6 tests are heuristic-based; no human rubric applied |
| Chunk boundaries may split policy sentences | `src/ingest.py` | 800-char character-based chunking ignores sentence/paragraph boundaries |
| M5 test reports not committed | `eval/m5_streamlit_test_report.*` | Generated artifacts kept local; only M6 reports committed |

### Next Steps

1. **Structured section extraction** — parse policy `.txt` files to populate `section` and `page_or_anchor` metadata fields, improving citation specificity
2. **Sentence-aware chunking** — use sentence boundaries or paragraph breaks instead of fixed character counts to avoid mid-sentence splits
3. **Response caching** — cache embeddings and/or answers for repeated queries to reduce latency
4. **Human evaluation rubric** — apply a formal G/C/F/R/H scoring rubric (Groundedness, Citation, Format, Refusal, Helpfulness) to a sample of live answers
5. **Additional sources** — consider adding course catalog program pages, graduate school handbook sections, and academic calendar policies
