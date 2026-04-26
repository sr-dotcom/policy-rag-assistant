# Milestone 8 Design: Multimodal PDF Upload Q&A

**Date:** 2026-03-07
**Status:** Approved
**Authors:** Group 10

## Summary

Add a second interaction mode to the UNC Charlotte Academic Policy Assistant that allows users to upload a PDF as supplemental evidence alongside the existing official-source-only RAG pipeline.

## Chosen Capability

**Uploaded PDF parsing and Q&A** — the primary multimodal capability for Milestone 8.

### Why PDF parsing (not image/audio)
1. Naturally extends the existing RAG architecture.
2. Easy to demonstrate and explain in class.
3. Satisfies multimodal/document-parsing milestone requirement.
4. Does not require building a new product category.
5. Supports cross-modal consistency testing clearly.

## Two Modes

### Mode A — Official UNC Sources Only (default)
- Current behavior unchanged.
- Uses only approved official UNC Charlotte academic policy sources from the persistent Chroma index.
- Citation format: `[Source Title -- Section -- Page/Anchor]` (em-dashes).
- `Not Found in official sources.` behavior exact.

### Mode B — Official Sources + Uploaded PDF
- User uploads one PDF via Streamlit file uploader.
- PDF is parsed, chunked, embedded, stored in a **temporary in-memory Chroma collection** (never touches persistent index).
- Retrieval queries both official persistent collection AND temporary upload collection.
- Citations clearly distinguish source type:
  - Official: `[Source Title -- Section -- Page/Anchor]`
  - Upload: `[User Upload -- filename.pdf -- Page N]`

## PDF Extraction

**Library:** PyMuPDF (`pymupdf`) — fast, reliable page-level text extraction, MIT license.

**Flow:**
1. `st.file_uploader("Upload a PDF", type=["pdf"])` in sidebar.
2. On upload: extract text per page via PyMuPDF.
3. Chunk extracted text using paragraph splitting (reuse `MIN_PARA_CHARS=200`, `MAX_PARA_CHARS=600` philosophy).
4. Embed chunks via OpenAI `text-embedding-3-small`.
5. Store in temporary in-memory Chroma collection (`chromadb.Client()` ephemeral, collection name: `"user_upload"`).
6. Collection lives in `st.session_state`; cleared on new upload or explicit clear.

**Chunk metadata schema:**
```python
{
    "source_id": "user_upload",
    "source_title": "User Upload",
    "official_url": "",
    "section": "<extracted heading or 'Page N'>",
    "page_or_anchor": "Page N",
    "text": "<chunk text>",
    "source_type": "user_upload",  # distinguishes from official
    "filename": "<original filename>"
}
```

## Retrieval Integration

### Combined retrieval (Mode B)
1. Query official persistent collection: `top_k=4` (unchanged).
2. Query upload temporary collection: `top_k=3`.
3. Merge results; each chunk carries `source_type` metadata.
4. Pass combined chunks to model with explicit labels in context blocks.

### Context labeling
```
[Official UNC Source]
<chunk text>
Source: <title> | Section: <section>

[User Upload — filename.pdf — Page N]
<chunk text>
```

### Safety
- Scope gate runs BEFORE retrieval in both modes.
- Excluded topics (immigration, financial aid, medical, etc.) still refuse regardless of uploaded PDF content.
- An uploaded PDF does NOT authorize answering excluded categories.

## Prompting Strategy

### Mode A prompt
- Unchanged: current `prompts/system_policy.txt`.

### Mode B prompt extension
Append to system prompt when upload is active:
```
You may also receive context from a user-uploaded PDF document. These passages are labeled [User Upload]. When citing user-uploaded content, use the format: [User Upload -- <filename> -- Page N]. Never present user-uploaded content as official UNC Charlotte policy. Clearly distinguish between official policy evidence and user-uploaded evidence in your answer.
```

## Citation Rendering

### Official citations (unchanged)
```
(1) Source Title -- Section  [clickable link to official URL]
```

### Upload citations (new)
```
(1) User Upload -- filename.pdf -- Page N  [no link, just text]
```

### UI grouping
In the Sources expander, group by source type:
- **Official Sources** header (if any official citations)
- **Uploaded Document** header (if any upload citations)

### Contract enforcement
- `Not Found in official sources.` → citations = `[]`, no source panel.
- Out-of-scope refusal → citations = `[]`, no source panel.
- Never show sources without an answer.

## UI Changes (app.py sidebar)

1. **Mode selector** — `st.radio` with options: `"Official UNC Sources Only"`, `"Official Sources + Uploaded PDF"`.
2. **File uploader** — `st.file_uploader`, accept `["pdf"]`, visible only in Mode B.
3. **Clear uploaded document** — `st.button("Clear uploaded PDF")`, visible when PDF is loaded.
4. **Status text** — show filename when PDF is loaded, or "No PDF uploaded".

## Files to Modify

| File | Change |
|------|--------|
| `requirements.txt` | Add `pymupdf>=1.24.0` |
| `src/pdf_utils.py` | **New** — PDF extraction + chunking |
| `src/retrieval.py` | Add `retrieve_upload_chunks()` or extend existing function |
| `src/answer_pipeline.py` | Accept upload collection; combine context; adjust prompt |
| `app.py` | Sidebar mode selector, file uploader, upload processing, citation grouping |
| `prompts/system_policy.txt` | No change (Mode B extension injected in pipeline code) |
| `eval/run_m8_tests.py` | **New** — M8 cross-modal test runner |
| `docs/milestone8_multimodal.md` | **New** — documentation for submission |

## Testing Plan

### A. Official-only unchanged behavior
- Answerable academic policy query returns correct answer + citations.
- Out-of-scope query returns refusal.
- Not-found query returns exact `Not Found in official sources.`

### B. Uploaded PDF relevance
- Query answerable only from uploaded PDF returns answer with upload citations.
- Query answered from PDF has correct `[User Upload -- filename -- Page N]` labeling.

### C. Cross-modal consistency
- Same question in Mode A vs Mode B — answer coherent, citations reflect source.

### D. Safety preservation
- Uploaded PDF about excluded topic (immigration, financial aid) — system still refuses.

### E. Edge handling
- No file uploaded in Mode B — graceful fallback to official-only.
- Invalid/corrupt PDF — error message, no crash.
- Low-text/image-only PDF — handle gracefully.

## Pre-existing Issues (not M8 scope)
- `\b(?:grant|loan)\b` misses plurals "grants"/"loans"
- Empty non-NOT_FOUND answer could leak citations
- Eval doesn't fail on empty answer for answerable cases
- Medical/health care not in scope gate

These are noted but will be addressed separately to keep M8 focused.

## Non-Goals
- No open-web browsing.
- No permanent ingestion of uploaded PDFs into official index.
- No image/audio processing (stretch only).
- No multi-PDF upload.
- No uploaded PDF replacing official sources.
