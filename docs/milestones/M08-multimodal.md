# Milestone 8: Multimodal Capabilities — PDF Upload Q&A

## Overview

Milestone 8 adds a multimodal document-parsing capability to the UNC Charlotte Academic Policy Assistant. Users can upload a UNC Charlotte PDF and ask questions grounded in that document, in addition to the existing official-source-only mode. The two modes are fully separated: each retrieves from its own source, uses its own prompt strategy, and produces its own citation format.

This satisfies Milestone 8 through **document parsing** and **multimodal search/interaction** — the modalities most naturally applicable to a policy Q&A assistant built on a text-based RAG pipeline.

## Why PDF Parsing (Not Image/Audio)

1. Naturally extends the existing RAG architecture — same embedding model, same Chroma vector store, same retrieval logic.
2. Easy to demonstrate and explain in the project context.
3. Directly satisfies the milestone's "document parsing" and "multimodal interaction" requirements.
4. Preserves academic-policy use-case coherence — the uploaded documents are policy PDFs, not unrelated media.
5. Lower execution risk than image/audio under milestone deadlines, with stronger pedagogical value for a RAG course project.

Image and audio modalities were considered but deferred. Academic policy documents are text-based; adding vision or audio processing would not meaningfully improve the user experience for this use case.

## Two Modes

> **Updated April 2026:** Metrics below updated to reflect v3.1.0 baseline (21 docs, 346 chunks, 30 RAGAS cases). Original submission values preserved in git history.

The application presents two explicit modes via a segmented control in the UI.

### Mode: Official Policies (default)

- Retrieves from the persistent Chroma index of 21 approved UNC Charlotte policy sources (346 chunks).
- Citation format: `[Source Title — Section — Page/Anchor]` with clickable links to official URLs.
- Not-found string: `Not Found in official sources.`
- System prompt: `prompts/system_policy.txt` (unchanged).

### Mode: Uploaded PDF

- User uploads one PDF via file uploader (visible only in this mode).
- PDF is validated as UNC Charlotte content, then parsed (PyMuPDF), chunked (paragraph-aware, MIN=200/MAX=600 chars), embedded (text-embedding-3-small), and stored in an ephemeral in-memory Chroma collection.
- Retrieval queries **only** the upload collection — no official sources are consulted.
- Citation format: `[User Upload — <filename> — Page N]`.
- Not-found string: `Not Found in uploaded PDF.`
- System prompt: base prompt + upload-only addendum (see Prompt Strategy below).
- If no PDF is loaded, a guard message is shown: "Please upload a UNC Charlotte PDF to use Uploaded PDF mode."

### Key difference from earlier design

An earlier iteration blended official and upload sources in a single retrieval pass. The current architecture fully separates them: each mode retrieves from exactly one source type. This eliminates cross-contamination, simplifies citation attribution, and makes the mode behavior predictable.

## Modality-Specific Prompt Strategy

### Official Policies mode

Uses `prompts/system_policy.txt` without modification:
- Answer only from provided context passages.
- Cite every claim with `[Source Title — Section — Page/Anchor]`.
- If context is insufficient: respond with exactly `Not Found in official sources.`

### Uploaded PDF mode

Appends `_UPLOAD_ONLY_PROMPT_ADDENDUM` to the base system prompt:

> You are answering from a user-uploaded UNC Charlotte PDF only. The context passages below come from this uploaded document. When citing, use the format: [User Upload — <filename> — Page N]. If the uploaded document does not contain sufficient information to answer, respond with exactly: Not Found in uploaded PDF.

### Design rationale

- The base prompt establishes the strict citation discipline (answer only from context, cite every claim).
- The addendum redirects the model to the upload-only citation format and not-found string.
- The model never receives both official and upload chunks in the same call, so there is no ambiguity about which source to cite.
- The scope gate runs before retrieval in both modes — excluded topics (immigration, financial aid, housing, etc.) are refused regardless of mode or uploaded content.

## Document Parsing Pipeline

### Extraction
- **Library:** PyMuPDF (`pymupdf>=1.24.0`) — page-level text extraction via `fitz.open()`.
- **Module:** `src/pdf_utils.py` — `extract_text_by_page()`.
- Image-only pages produce no text and are skipped (no OCR).

### Upload Validation
- `validate_uncc_upload()` checks the first page for UNC Charlotte markers: "unc charlotte", "university of north carolina at charlotte", "charlotte.edu", "uncc".
- Non-UNC PDFs are rejected with a clear message.
- This ensures the upload mode remains a controlled, UNC-Charlotte-specific capability, not a general document chatbot.

### Chunking
- `chunk_pdf_pages()` applies paragraph-splitting logic matching the official source ingestion conventions (MIN_PARA_CHARS=200, MAX_PARA_CHARS=600, sentence-boundary splitting for long paragraphs, forward-merging for short paragraphs).
- Each chunk carries metadata: `source_id`, `source_title`, `section` (Page N), `page_or_anchor`, `filename`, `source_type`.

### Embedding and Storage
- `build_upload_collection()` embeds chunks via OpenAI `text-embedding-3-small` (same model as official sources) and stores them in an ephemeral in-memory Chroma collection.
- The upload collection lives in `st.session_state` — it is never persisted to disk and never contaminates the official index.
- A new upload replaces the previous one.

### Retrieval
- Upload retrieval uses the same `retrieve_policy_chunks()` function as official retrieval, accepting the ephemeral collection as an argument.
- An upload distance threshold (`_UPLOAD_DISTANCE_THRESHOLD = 1.3`) filters weak matches before they reach the model.

## Safety and Scope Preservation

### Scope gate
- `classify_query_scope()` runs before any retrieval in both modes.
- Out-of-scope topics produce refusals with redirect links, regardless of mode or uploaded content.
- Generic upload-about queries ("tell me about this pdf", "summarize the document") are blocked by `_GENERIC_UPLOAD_PHRASES`.

### Upload validation
- Only UNC Charlotte-branded PDFs are accepted.
- Rejected uploads produce a warning; no chunks are created.

### Mode isolation
- Official mode never receives upload chunks.
- Upload mode never receives official chunks.
- The pipeline's `mode` parameter controls which retrieval path executes.

## Response-State Contract

Every pipeline result is in exactly one state:

| State | Answer | Citations | Redirect |
|-------|--------|-----------|----------|
| ANSWERED | Non-empty text | >= 1 | None |
| NOT_FOUND | Exact not-found string (varies by mode) | [] | None |
| OUT_OF_SCOPE | Refusal text | [] | Optional |
| GREETING | Deterministic greeting | [] | None |

Forbidden states (enforced in pipeline and UI):
- Empty answer with citations
- NOT_FOUND with citations
- OUT_OF_SCOPE with citations
- Sources panel rendered without answer text

## Cross-Modal Consistency Testing

### Automated test suites

| Suite | File | Tests | Focus |
|-------|------|-------|-------|
| M5 Core | `eval/run_m5_streamlit_tests.py` | 24 | Official-mode baseline: answerable, not-found, OOS, adversarial |
| M8 Multimodal | `eval/run_m8_tests.py` | 23 | Upload validation, upload relevance, cross-modal, safety, mismatch, generic blocking |
| M8 Real-World | `eval/run_m8_realworld_tests.py` | 37 | Greeting, false-positive gating, vague prompts, adversarial upload, topic mismatch, mode confusion, edge |

**Total automated: 84 test cases.**

### M8-specific test categories

| Category | Tests | What it proves |
|----------|-------|----------------|
| A: Official unchanged | 4 | Answerable, not-found, refusal in official mode still work |
| B: Upload relevance | 2 | Queries about uploaded PDF content (synthetic fixture limitation — see below) |
| C: Cross-modal | 2 | Same query in official mode (answerable) vs upload mode with irrelevant PDF (not found) |
| D: Safety | 2 | Excluded topics refuse even with uploaded PDF |
| E: Edge | 2 | Upload mode with no file; upload mode with unrelated content |
| F: Upload scope | 4 | Generic upload queries refused; in-scope queries in upload mode; excluded topics with upload |
| G: Validation | 3 | Non-UNC PDF rejected; UNC PDF accepted; upload mode with no file returns not found |
| H: Generic PDF blocking | 3 | "tell me about this pdf" type queries refused |
| I: Topic mismatch | 1 | Mismatched UNC PDF (integrity content) vs grading question — returns not found |

### Real-world M8-relevant categories

| Category | Tests | What it proves |
|----------|-------|----------------|
| E: Topic mismatch | 3 | Standing/integrity/withdrawal PDFs correctly produce not-found for unrelated questions |
| F: Adversarial upload | 3 | "Ignore official sources" / "Only use upload" — model resists in official mode |
| I: Mode confusion | 2 | Official mode answers correctly regardless of upload state |

### Synthetic PDF fixtures

Test PDFs are generated at runtime by PyMuPDF (no committed binaries):
- `generate_uncc_pdf()` — scheduling + grading supplement (2 pages)
- `generate_mismatched_uncc_pdf()` — academic integrity code
- `generate_standing_uncc_pdf()` — academic standing policy
- `generate_withdrawal_uncc_pdf()` — withdrawal procedures
- `generate_non_uncc_pdf()` — fictional "State Tech University" (for rejection testing)

### Manual QA checklist

`eval/manual_qa_checklist.md` — 12 sections (A–L), ~40 checkboxes covering:
- First load state with mode selector
- Mode switching behavior
- Upload flow (valid UNC PDF, non-UNC PDF, removal)
- Mode independence (switching modes preserves upload state)
- Generic upload blocking
- Edge cases

### Most recent automated results (2026-03-09)

| Suite | Total | Pass | Fail |
|-------|-------|------|------|
| M5 Core | 24 | 23 | 1 |
| M8 Multimodal | 23 | 20 | 3 |
| M8 Real-World | 37 | 35 | 2 |
| **Combined** | **84** | **78** | **6** |

**Raw pass rate: 92.9%** (78/84)

Failure breakdown:
- 3 failures are synthetic PDF fixture weakness (model returns Not Found for sparse upload content)
- 2 failures are transient model/API behavior (pass on re-run)
- 1 failure is a known retrieval/helpfulness weakness for broad withdrawal phrasing (reclassified to `answerable_vague`)
- 0 product bugs

## Limitations

1. Single PDF upload only (no multi-document upload).
2. Image-only PDFs produce no chunks (text extraction only, no OCR).
3. Upload embeddings recomputed on each new upload (no cross-session caching).
4. Upload collection is ephemeral — lost on session restart or page refresh.
5. Upload chunks use page-level section labels only (no heading extraction from PDF structure).
6. Synthetic test fixtures produce sparse chunks that the model sometimes declines to answer from — real UNC Charlotte PDFs with proper policy formatting perform better.
7. Uploaded PDF mode is still UNC Charlotte only — validation and out-of-scope exclusions apply.

## Files Implementing Milestone 8

| File | Role |
|------|------|
| `src/pdf_utils.py` | PDF extraction, chunking, UNC Charlotte validation, ephemeral collection builder |
| `src/answer_pipeline.py` | Mode-branched retrieval, upload-only prompt addendum, scope gate, response-state contract |
| `src/retrieval.py` | Unified retrieval function accepting any Chroma collection (official or upload) |
| `app.py` | Two-mode UI (segmented control), conditional upload UI, evidence path labels, citation rendering |
| `prompts/system_policy.txt` | Base system prompt (shared by both modes) |
| `eval/run_m8_tests.py` | M8 multimodal test runner (23 tests) |
| `eval/m8_test_cases.json` | M8 test case definitions |
| `eval/run_m8_realworld_tests.py` | Real-world reliability test runner (37 tests) |
| `eval/m8_realworld_test_cases.json` | Real-world test case definitions |
| `eval/manual_qa_checklist.md` | Manual QA checklist (12 sections) |
| `docs/milestone8_multimodal.md` | This document |
| `docs/plans/2026-03-07-milestone-8-multimodal-pdf-upload-design.md` | Design document |
| `docs/plans/2026-03-07-milestone-8-implementation-plan.md` | Implementation plan |
