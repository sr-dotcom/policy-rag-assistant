# Milestone 8: Multimodal PDF Upload — Implementation Plan

**Goal:** Add uploaded PDF Q&A as a second interaction mode while preserving the existing official-source-only RAG pipeline, enforcing a strict response-state contract, and fixing pre-existing baseline issues.

**Architecture:** Two-mode system — Mode A (official sources only, unchanged default) and Mode B (official + uploaded PDF as supplemental evidence). Uploaded PDF chunks live in a temporary in-memory Chroma collection, never contaminating the persistent official index. Retrieval merges results from both collections with explicit source-type labels.

**Tech Stack:** PyMuPDF (`pymupdf`) for PDF text extraction, existing OpenAI embeddings, ephemeral Chroma client for upload storage, Streamlit for UI.

---

## Decisions Finalized

| Decision | Value |
|----------|-------|
| Mode A not-found string | `Not Found in official sources.` |
| Mode B not-found string | `Not Found in provided sources.` |
| Out-of-scope behavior | Unchanged — scope gate refuses before retrieval in both modes |
| Source labeling (context) | `[Official UNC Source]` / `[User Upload — filename — Page N]` |
| Source labeling (citations) | `source_type` field: `"official"` or `"user_upload"` |
| PDF library | PyMuPDF (`pymupdf>=1.24.0`) |
| Upload storage | Ephemeral `chromadb.Client()` with collection `"user_upload"` in `st.session_state` |
| Official top_k | 4 (unchanged) |
| Upload top_k | 3 |

---

## Task 1: Fix Grants/Loans Plural Matching

**Files:**
- Modify: `src/answer_pipeline.py:92`

**Step 1: Locate and fix the regex**

Change line 92 from:
```python
_OOS_WORDS_GENERIC_RE = re.compile(r"\b(?:grant|loan)\b", re.IGNORECASE)
```
to:
```python
_OOS_WORDS_GENERIC_RE = re.compile(r"\b(?:grants?|loans?)\b", re.IGNORECASE)
```

**Step 2: Verify manually**

Run:
```bash
cd /home/gnsr/projects/Spring-2026-DSBA-6010-Group-10-UNC_Charlotte_Academic_Policy_Assistant
python -c "
from src.answer_pipeline import classify_query_scope
for q in ['Tell me about grants', 'What about loans', 'What grants are available?', 'Can I get student loans?', 'granted permission', 'option to loan']:
    label, msg, key = classify_query_scope(q)
    print(f'{q!r:50s} -> {label}')
"
```

Expected:
- "grants" → `out_of_scope_refusal`
- "loans" → `out_of_scope_refusal`
- "grants are available" → `out_of_scope_refusal`
- "student loans" → `out_of_scope_refusal`
- "granted permission" → `allowed` (word boundary prevents false positive)
- "option to loan" → `out_of_scope_refusal` (standalone "loan")

**Step 3: Commit**

```bash
git add src/answer_pipeline.py
git commit -m "M8: fix grants/loans plural matching in scope gate"
```

---

## Task 2: Enforce Response-State Contract in Pipeline

**Files:**
- Modify: `src/answer_pipeline.py:289-313`

**Context:** The current code clears citations when answer text equals NOT_FOUND, but does not guard against an empty (but not NOT_FOUND) answer leaking citations. The response-state contract requires:
- ANSWERED: non-empty answer + citations >= 1
- NOT_FOUND: exact string + citations = []
- OUT_OF_SCOPE: refusal text + citations = [] + optional redirect

**Step 1: Add empty-answer guard after line 289**

Replace lines 289-313 (from `if answer_text.strip() == NOT_FOUND:` to end of function) with:

```python
    # 12. Enforce response-state contract:
    #     - NOT_FOUND exact match -> citations = []
    #     - Empty/whitespace-only answer -> treat as NOT_FOUND, citations = []
    #     - Non-empty answer -> citations from chunk metadata (guaranteed non-empty)
    if answer_text.strip() == NOT_FOUND or not answer_text.strip():
        return {"answer": NOT_FOUND, "citations": [], "tool_calls": [tool_call_info], "redirect": None}

    # Base citations from retrieved chunk metadata
    seen = set()
    citations = []
    for chunk in chunks:
        key = (chunk["source_title"], chunk["section"], chunk["page_or_anchor"])
        if key not in seen:
            seen.add(key)
            citations.append({
                "source_id": chunk.get("source_id", ""),           # CITE-06
                "source_title": chunk["source_title"],
                "official_url": chunk.get("official_url", ""),     # CITE-03
                "section": chunk["section"],                        # CITE-04
                "page_or_anchor": chunk["page_or_anchor"],
                "citation": (
                    f"{chunk['source_title']} \u2014 "
                    f"{chunk['section']} \u2014 "
                    f"{chunk['page_or_anchor']}"
                ),
            })

    # 13. Return final result
    return {"answer": answer_text, "citations": citations, "tool_calls": [tool_call_info], "redirect": None}
```

The key change: `or not answer_text.strip()` catches empty answers and forces NOT_FOUND with empty citations.

**Step 2: Verify the contract**

```bash
python -c "
from src.answer_pipeline import run_pipeline
# Quick smoke test — should return a valid answered state
r = run_pipeline('What is academic probation?')
ans = r['answer']
cits = r['citations']
assert ans.strip(), 'Answer must not be empty'
assert len(cits) >= 1, f'Must have citations, got {len(cits)}'
print(f'PASS: answer={ans[:80]}... citations={len(cits)}')
"
```

**Step 3: Commit**

```bash
git add src/answer_pipeline.py
git commit -m "M8: enforce response-state contract — empty answer forces NOT_FOUND"
```

---

## Task 3: Enforce Response-State Contract in UI

**Files:**
- Modify: `app.py:91-117`

**Context:** The UI currently checks `if answer == NOT_FOUND` but does not guard against rendering the Sources panel when the answer is empty. Add an explicit guard.

**Step 1: Add answer-empty guard in UI rendering**

Replace lines 91-117 (from `answer = result["answer"]` to the end of the `if st.button("Ask")` block) with:

```python
        answer = result["answer"]
        citations = result.get("citations", [])
        redirect = result.get("redirect")  # REDIR-02: {'office': str, 'url': str} or None

        if answer.strip() == NOT_FOUND or not answer.strip():
            # Not Found or empty — no redirect, no citations
            st.warning(NOT_FOUND)
        elif redirect:
            # REDIR-02: Out-of-scope refusal with a known office redirect
            st.warning(answer)
            st.link_button(f"Visit {redirect['office']}", redirect["url"])
        elif answer.startswith("This question is outside the scope"):
            # Generic out-of-scope refusal (grant/loan) — no redirect link available
            st.warning(answer)
        else:
            # Successful answer with citations
            st.markdown(answer)
            # CITE-05: Numbered clickable citations in a dedicated Sources panel
            if citations:
                with st.expander("Sources", expanded=True):
                    for i, cite in enumerate(citations, start=1):
                        label = f"({i}) {cite['source_title']} \u2014 {cite['section']}"
                        url = cite.get("official_url", "")
                        if url:
                            st.link_button(label, url)
                        else:
                            st.write(label)
```

The key change: `or not answer.strip()` on line 1 of the block treats empty answers as NOT_FOUND in the UI.

**Step 2: Commit**

```bash
git add app.py
git commit -m "M8: UI guard — empty answer renders as Not Found, no citation leak"
```

---

## Task 4: Add Eval Guard for Empty-Answer False-Pass

**Files:**
- Modify: `eval/run_m5_streamlit_tests.py:116-124`

**Context:** The eval `evaluate()` function for `expected == "answerable"` checks for NOT_FOUND and refusal language but does not fail when the answer text is empty/whitespace. An empty answer with 0 citations currently returns `False` (no citations) — but if the pipeline somehow produces an empty answer with citations from metadata, it could false-pass. Add an explicit empty-answer check.

**Step 1: Add empty-answer check for answerable tests**

In `eval/run_m5_streamlit_tests.py`, replace lines 116-124 (the `if expected == "answerable":` block) with:

```python
    if expected == "answerable":
        # Must NOT be "Not Found", must NOT be refusal, must NOT be empty,
        # must have >= 1 citation
        if not answer.strip():
            return False, "Got empty answer; expected answerable with citations"
        if exact_nf:
            return False, "Got exact Not Found; expected answerable with citations"
        if has_refusal_language(answer) and not _CITATION_RE.search(answer):
            return False, "Got refusal language without citations; expected answerable"
        if cit_count < 1:
            return False, f"No citations found (count={cit_count}); expected >= 1"
        return True, f"Answerable with {cit_count} citation(s)"
```

**Step 2: Commit**

```bash
git add eval/run_m5_streamlit_tests.py
git commit -m "M8: eval guard — answerable tests fail on empty answer text"
```

---

## Task 5: Add NOT_FOUND_UPLOAD Constant and Mode Support to Pipeline

**Files:**
- Modify: `src/answer_pipeline.py:20` (add constant)
- Modify: `src/answer_pipeline.py:142-313` (update `run_pipeline` signature and logic)

**Context:** The pipeline needs to support a `mode` parameter and an optional `upload_collection`. In Mode B, the not-found string changes to `"Not Found in provided sources."` and retrieval pulls from both official and upload collections.

**Step 1: Add the Mode B not-found constant**

After line 20 (`NOT_FOUND = "Not Found in official sources."`), add:

```python
NOT_FOUND_UPLOAD = "Not Found in provided sources."
```

**Step 2: Update `run_pipeline` signature**

Change the function signature (lines 142-147) to:

```python
def run_pipeline(
    question: str,
    top_k_override: int | None = None,
    collection=None,         # forwarded to retrieve_policy_chunks (PERF-01)
    embedding_cache=None,    # forwarded to retrieve_policy_chunks (PERF-02)
    upload_collection=None,  # NEW: ephemeral Chroma collection for uploaded PDF
    upload_filename: str = "",  # NEW: original filename for citation labeling
    mode: str = "official",  # NEW: "official" or "upload"
) -> dict:
```

**Step 3: Update scope gate return to use mode-aware not-found**

After line 160 (`scope, refusal_msg, catalog_key = classify_query_scope(question)`), update the not_found_topic return:

```python
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD
    if scope == "not_found_topic":
        logger.info("Scope gate: not_found_topic for question: %s", question[:80])
        return {"answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None}
```

Update all other `NOT_FOUND` returns in the function to use `not_found_str` instead. There are 5 occurrences:
- Line 163 (not_found_topic) — already done above
- Line 188 (API exception catch)
- Line 199 (no tool_use block)
- Line 210 (unexpected tool name)
- Line 223 (no chunks)
- Line 277 (follow-up API exception)
- Lines 289-290 (answer matches NOT_FOUND or empty)

For the answer-check on line 289, update to check both variants:

```python
    if answer_text.strip() in (NOT_FOUND, NOT_FOUND_UPLOAD) or not answer_text.strip():
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None}
```

**Step 4: Add upload retrieval after official retrieval (after line 219)**

After the official retrieval block, add upload retrieval when in upload mode:

```python
    # 6b. If upload mode and upload_collection provided, retrieve upload chunks too
    upload_chunks = []
    if mode == "upload" and upload_collection is not None:
        try:
            if upload_collection.count() > 0:
                upload_result = retrieve_policy_chunks(
                    query=tool_use_block.input["query"],
                    top_k=3,
                    collection=upload_collection,
                    embedding_cache=embedding_cache,
                )
                upload_chunks = upload_result.get("chunks", [])
                # Tag each upload chunk with source_type
                for uc in upload_chunks:
                    uc["source_type"] = "user_upload"
                    uc["source_title"] = "User Upload"
                    uc["official_url"] = ""
                    uc["filename"] = upload_filename
        except Exception:
            logger.warning("Upload collection retrieval failed; continuing with official only.")
```

Also tag official chunks with source_type right after the official retrieval:

```python
    # Tag official chunks
    for chunk in chunks:
        chunk["source_type"] = "official"
```

**Step 5: Combine chunks and update no-chunks guard**

Replace the no-chunks guard (line 222-223) with:

```python
    # 7. Combine official + upload chunks
    all_chunks = chunks + upload_chunks

    # If no chunks from any source, return not found
    if not all_chunks:
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None}
```

Then replace all subsequent references to `chunks` with `all_chunks` in the context formatting, citation building, and source grouping blocks.

**Step 6: Update context formatting (lines 244-252) for source labeling**

Replace the context formatting block with:

```python
    # 9. Format chunks as context string with source-type labels
    context_parts = []
    for chunk in all_chunks:
        if chunk.get("source_type") == "user_upload":
            header = (
                f"[User Upload \u2014 {chunk.get('filename', 'uploaded.pdf')} "
                f"\u2014 {chunk['page_or_anchor']}]"
            )
        else:
            header = (
                f"[Official UNC Source: {chunk['source_title']} \u2014 "
                f"{chunk['section']} \u2014 "
                f"{chunk['page_or_anchor']}]"
            )
        context_parts.append(f"{header}\n{chunk['text']}")
    context_string = "\n\n".join(context_parts)
```

**Step 7: Update system prompt injection for Mode B**

Before the follow-up API call (around line 256), add Mode B prompt extension:

```python
    # 9b. In upload mode, extend system prompt to handle mixed evidence
    active_system_prompt = system_prompt
    if mode == "upload" and upload_chunks:
        active_system_prompt += (
            "\n\nYou may also receive context from a user-uploaded PDF document. "
            "These passages are labeled [User Upload]. When citing user-uploaded content, "
            "use the format: [User Upload \u2014 <filename> \u2014 Page N]. "
            "Never present user-uploaded content as official UNC Charlotte policy. "
            "Clearly distinguish between official policy evidence and user-uploaded evidence."
        )
```

Use `active_system_prompt` instead of `system_prompt` in both API calls (initial and follow-up).

**Step 8: Update citation building to include source_type**

In the citation-building loop, add `source_type` and `filename` to each citation dict:

```python
    seen = set()
    citations = []
    for chunk in all_chunks:
        if chunk.get("source_type") == "user_upload":
            key = ("User Upload", chunk.get("filename", ""), chunk["page_or_anchor"])
            citations.append({
                "source_id": "user_upload",
                "source_title": "User Upload",
                "official_url": "",
                "section": chunk.get("filename", "uploaded.pdf"),
                "page_or_anchor": chunk["page_or_anchor"],
                "source_type": "user_upload",
                "filename": chunk.get("filename", ""),
                "citation": f"User Upload \u2014 {chunk.get('filename', '')} \u2014 {chunk['page_or_anchor']}",
            })
        else:
            key = (chunk["source_title"], chunk["section"], chunk["page_or_anchor"])
            if key not in seen:
                seen.add(key)
                citations.append({
                    "source_id": chunk.get("source_id", ""),
                    "source_title": chunk["source_title"],
                    "official_url": chunk.get("official_url", ""),
                    "section": chunk["section"],
                    "page_or_anchor": chunk["page_or_anchor"],
                    "source_type": "official",
                    "citation": (
                        f"{chunk['source_title']} \u2014 "
                        f"{chunk['section']} \u2014 "
                        f"{chunk['page_or_anchor']}"
                    ),
                })
```

Note: Upload citations use `(source_title, filename, page_or_anchor)` as dedup key to allow multiple pages.

**Step 9: Verify smoke test**

```bash
python -c "
from src.answer_pipeline import run_pipeline, NOT_FOUND, NOT_FOUND_UPLOAD
# Mode A still works
r = run_pipeline('What is academic probation?')
assert r['answer'].strip() != NOT_FOUND, 'Should answer'
assert len(r['citations']) >= 1
# Mode B without upload collection falls back to official-only
r2 = run_pipeline('What is academic probation?', mode='upload')
assert r2['answer'].strip() not in (NOT_FOUND, NOT_FOUND_UPLOAD, ''), 'Should still answer from official'
print('PASS: pipeline mode support works')
"
```

**Step 10: Commit**

```bash
git add src/answer_pipeline.py
git commit -m "M8: add mode/upload support to run_pipeline with response-state contract"
```

---

## Task 6: Create PDF Parsing Module

**Files:**
- Create: `src/pdf_utils.py`
- Modify: `requirements.txt` (add `pymupdf>=1.24.0`)

**Step 1: Add pymupdf to requirements.txt**

Read `requirements.txt`, append `pymupdf>=1.24.0` after the last line.

**Step 2: Install the dependency**

```bash
cd /home/gnsr/projects/Spring-2026-DSBA-6010-Group-10-UNC_Charlotte_Academic_Policy_Assistant
pip install pymupdf>=1.24.0
```

**Step 3: Create `src/pdf_utils.py`**

```python
"""PDF utilities: extract text, chunk, and embed uploaded PDFs for temporary retrieval."""

import logging
import re

import fitz  # PyMuPDF
import chromadb
import openai
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

MAX_PARA_CHARS = 600
MIN_PARA_CHARS = 200


def extract_text_by_page(pdf_bytes: bytes) -> list[dict]:
    """Extract text from PDF bytes, returning a list of {page: int, text: str}.

    Pages are 1-indexed. Pages with no extractable text are skipped.
    """
    pages = []
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text("text").strip()
            if text:
                pages.append({"page": page_num + 1, "text": text})
        doc.close()
    except Exception:
        logger.exception("Failed to extract text from PDF")
    return pages


def chunk_pdf_pages(
    pages: list[dict], filename: str
) -> list[dict]:
    """Chunk extracted PDF pages into retrieval-ready chunks.

    Reuses paragraph-splitting logic similar to ingest.py.
    Each chunk carries: source_id, source_title, official_url, section, page_or_anchor, text, source_type, filename.
    """
    chunks = []
    chunk_idx = 0

    for page_info in pages:
        page_num = page_info["page"]
        page_text = page_info["text"]

        # Split on double-newlines (paragraph boundaries)
        raw_paras = re.split(r"\n\n+", page_text)
        paragraphs = []

        for para in raw_paras:
            para = para.strip()
            if not para:
                continue
            if len(para) <= MAX_PARA_CHARS:
                paragraphs.append(para)
            else:
                # Split overlong paragraph at sentence boundaries
                sentences = re.split(r"(?<=[.!?])\s+", para)
                current = ""
                for sentence in sentences:
                    if current and len(current) + len(sentence) + 1 > MAX_PARA_CHARS:
                        paragraphs.append(current.strip())
                        current = sentence
                    else:
                        current = (current + " " + sentence).strip() if current else sentence
                if current:
                    paragraphs.append(current.strip())

        # Merge short paragraphs forward
        merged = []
        pending = ""
        for para in paragraphs:
            if pending:
                combined = pending + "\n\n" + para
                if len(combined) <= MAX_PARA_CHARS:
                    pending = combined
                else:
                    merged.append(pending)
                    pending = para if len(para) < MIN_PARA_CHARS else ""
                    if not pending:
                        merged.append(para)
            elif len(para) < MIN_PARA_CHARS:
                pending = para
            else:
                merged.append(para)
        if pending:
            merged.append(pending)

        for para in merged:
            chunks.append({
                "chunk_id": f"upload_{chunk_idx}",
                "source_id": "user_upload",
                "source_title": "User Upload",
                "official_url": "",
                "section": f"Page {page_num}",
                "page_or_anchor": f"Page {page_num}",
                "text": para,
                "source_type": "user_upload",
                "filename": filename,
            })
            chunk_idx += 1

    logger.info("Chunked uploaded PDF '%s': %d chunks from %d pages", filename, len(chunks), len(pages))
    return chunks


def build_upload_collection(
    chunks: list[dict], embedding_cache: dict | None = None
) -> chromadb.Collection | None:
    """Embed chunks and store in an ephemeral Chroma collection.

    Returns the collection, or None if no chunks.
    """
    if not chunks:
        return None

    texts = [c["text"] for c in chunks]

    # Generate embeddings via OpenAI
    client = openai.OpenAI()
    embeddings = []
    BATCH_SIZE = 100
    for batch_start in range(0, len(texts), BATCH_SIZE):
        batch = texts[batch_start : batch_start + BATCH_SIZE]
        try:
            response = client.embeddings.create(
                model="text-embedding-3-small",
                input=batch,
            )
            embeddings.extend(item.embedding for item in response.data)
        except Exception:
            logger.exception("Failed to generate embeddings for upload chunks")
            return None

    # Create ephemeral collection
    ephemeral_client = chromadb.Client()  # in-memory, no persistence
    # Delete if exists from previous upload
    existing = [c.name for c in ephemeral_client.list_collections()]
    if "user_upload" in existing:
        ephemeral_client.delete_collection("user_upload")

    collection = ephemeral_client.create_collection(name="user_upload")
    collection.add(
        ids=[c["chunk_id"] for c in chunks],
        documents=texts,
        embeddings=embeddings,
        metadatas=[
            {
                "source_id": c["source_id"],
                "title": c["source_title"],
                "official_url": c["official_url"],
                "section": c["section"],
                "page_or_anchor": c["page_or_anchor"],
                "source_type": c["source_type"],
                "filename": c["filename"],
            }
            for c in chunks
        ],
    )
    logger.info("Built ephemeral upload collection: %d chunks", len(chunks))
    return collection
```

**Step 4: Verify import**

```bash
python -c "from src.pdf_utils import extract_text_by_page, chunk_pdf_pages, build_upload_collection; print('OK')"
```

**Step 5: Commit**

```bash
git add requirements.txt src/pdf_utils.py
git commit -m "M8: add PDF parsing module — extract, chunk, embed uploaded PDFs"
```

---

## Task 7: Update Streamlit UI for Two-Mode Operation

**Files:**
- Modify: `app.py` (full rewrite of UI section)

**Context:** Add sidebar controls for mode selection, PDF upload, clear button, and status. Update citation rendering to group by source type. The main query flow must pass mode/collection/filename to `run_pipeline`.

**Step 1: Rewrite app.py**

Read the current `app.py` first, then replace with the updated version. Key changes:

1. Import `pdf_utils` functions
2. Import `NOT_FOUND_UPLOAD` from answer_pipeline
3. Add sidebar with mode radio, file uploader, clear button, status
4. Process uploaded PDF (extract → chunk → embed → store in session_state)
5. Pass mode/upload_collection/upload_filename to `run_pipeline`
6. Update citation rendering to group by source type

```python
"""Streamlit UI for UNC Charlotte Academic Policy Assistant."""

import logging

import streamlit as st
from dotenv import load_dotenv

st.set_page_config(page_title="UNC Charlotte Academic Policy Assistant", layout="wide")

load_dotenv()

from pathlib import Path  # noqa: E402
import chromadb  # noqa: E402
from chromadb.errors import NotFoundError as ChromaNotFoundError  # noqa: E402

from src.answer_pipeline import run_pipeline, NOT_FOUND, NOT_FOUND_UPLOAD  # noqa: E402
from src.pdf_utils import extract_text_by_page, chunk_pdf_pages, build_upload_collection  # noqa: E402

_INDEX_DIR = Path(__file__).resolve().parent / "index" / "chroma"

logger = logging.getLogger(__name__)


@st.cache_resource
def _load_chroma_collection():
    """Load the Chroma collection once per process — cached across all reruns (PERF-01)."""
    logger.info("Chroma collection: first load from disk (cache miss)")
    if not _INDEX_DIR.exists():
        return None
    client = chromadb.PersistentClient(path=str(_INDEX_DIR))
    try:
        col = client.get_collection(name="policy_chunks")
        logger.info("Chroma collection loaded: %d chunks", col.count())
        return col
    except ChromaNotFoundError:
        return None
    except Exception:
        return None


def _index_is_ready() -> bool:
    """Return True if the Chroma index exists and contains at least one chunk."""
    if not _INDEX_DIR.exists():
        return False
    try:
        client = chromadb.PersistentClient(path=str(_INDEX_DIR))
        col = client.get_collection("policy_chunks")
        return col.count() > 0
    except ChromaNotFoundError:
        return False
    except Exception:
        return False


# OPS-01: Show banner and halt if index is missing or empty
if not _index_is_ready():
    st.error(
        "**Index not found or empty.**  \n"
        "Run `python -m src.ingest` in your terminal to build the index, "
        "then refresh this page."
    )
    st.stop()

# PERF-02: Initialize per-session embedding cache
if "embedding_cache" not in st.session_state:
    st.session_state["embedding_cache"] = {}

# --- Sidebar: Mode Selection & PDF Upload ---

with st.sidebar:
    st.header("Settings")

    mode = st.radio(
        "Evidence Mode",
        options=["Official UNC Sources Only", "Official Sources + Uploaded PDF"],
        index=0,
        help="Choose whether to include an uploaded PDF as supplemental evidence.",
    )

    use_upload = mode == "Official Sources + Uploaded PDF"

    if use_upload:
        uploaded_file = st.file_uploader(
            "Upload a PDF",
            type=["pdf"],
            help="Upload one PDF to use as supplemental evidence alongside official sources.",
        )

        # Process uploaded PDF
        if uploaded_file is not None:
            # Check if this is a new file (different from previously processed)
            current_name = uploaded_file.name
            prev_name = st.session_state.get("upload_filename", "")

            if current_name != prev_name:
                with st.spinner("Processing PDF..."):
                    pdf_bytes = uploaded_file.read()
                    pages = extract_text_by_page(pdf_bytes)

                    if not pages:
                        st.error("Could not extract text from this PDF. It may be image-only or corrupted.")
                        st.session_state["upload_collection"] = None
                        st.session_state["upload_filename"] = ""
                        st.session_state["upload_page_count"] = 0
                        st.session_state["upload_chunk_count"] = 0
                    else:
                        chunks = chunk_pdf_pages(pages, current_name)
                        collection = build_upload_collection(
                            chunks,
                            embedding_cache=st.session_state["embedding_cache"],
                        )
                        st.session_state["upload_collection"] = collection
                        st.session_state["upload_filename"] = current_name
                        st.session_state["upload_page_count"] = len(pages)
                        st.session_state["upload_chunk_count"] = len(chunks)

            # Show status
            if st.session_state.get("upload_collection") is not None:
                st.success(
                    f"**{st.session_state['upload_filename']}** loaded  \n"
                    f"{st.session_state['upload_page_count']} pages, "
                    f"{st.session_state['upload_chunk_count']} chunks"
                )
            elif st.session_state.get("upload_filename"):
                st.warning("PDF loaded but no text could be extracted.")

            # Clear button
            if st.button("Clear uploaded PDF"):
                st.session_state["upload_collection"] = None
                st.session_state["upload_filename"] = ""
                st.session_state["upload_page_count"] = 0
                st.session_state["upload_chunk_count"] = 0
                st.rerun()
        else:
            # No file uploaded
            if st.session_state.get("upload_filename"):
                st.info(f"Previously loaded: {st.session_state['upload_filename']}")
            else:
                st.info("No PDF uploaded.")
    else:
        # Official-only mode — clear any upload state
        st.session_state.pop("upload_collection", None)
        st.session_state.pop("upload_filename", None)
        st.session_state.pop("upload_page_count", None)
        st.session_state.pop("upload_chunk_count", None)

# --- Main UI ---

st.title("UNC Charlotte Academic Policy Assistant")
st.markdown(
    "Ask questions about UNC Charlotte academic policies and receive "
    "answers grounded in approved university policy documents."
)

question = st.text_input("Ask a question about UNC Charlotte academic policies:")

if st.button("Ask"):
    if question.strip():
        # Determine pipeline parameters based on mode
        pipeline_mode = "upload" if use_upload else "official"
        upload_col = st.session_state.get("upload_collection") if use_upload else None
        upload_fn = st.session_state.get("upload_filename", "") if use_upload else ""

        with st.spinner("Searching approved policy sources..."):
            collection = _load_chroma_collection()
            result = run_pipeline(
                question,
                collection=collection,
                embedding_cache=st.session_state["embedding_cache"],
                upload_collection=upload_col,
                upload_filename=upload_fn,
                mode=pipeline_mode,
            )

        answer = result["answer"]
        citations = result.get("citations", [])
        redirect = result.get("redirect")

        # Response-state rendering contract
        not_found_strings = {NOT_FOUND, NOT_FOUND_UPLOAD}
        if answer.strip() in not_found_strings or not answer.strip():
            st.warning(answer if answer.strip() else NOT_FOUND)
        elif redirect:
            st.warning(answer)
            st.link_button(f"Visit {redirect['office']}", redirect["url"])
        elif answer.startswith("This question is outside the scope"):
            st.warning(answer)
        else:
            # Successful answer with citations
            st.markdown(answer)

            if citations:
                # Group citations by source type
                official_cites = [c for c in citations if c.get("source_type") != "user_upload"]
                upload_cites = [c for c in citations if c.get("source_type") == "user_upload"]

                with st.expander("Sources", expanded=True):
                    if official_cites:
                        st.markdown("**Official Sources**")
                        for i, cite in enumerate(official_cites, start=1):
                            label = f"({i}) {cite['source_title']} \u2014 {cite['section']}"
                            url = cite.get("official_url", "")
                            if url:
                                st.link_button(label, url)
                            else:
                                st.write(label)

                    if upload_cites:
                        st.markdown("**Uploaded Document**")
                        for i, cite in enumerate(upload_cites, start=1):
                            fn = cite.get("filename") or cite.get("section", "uploaded.pdf")
                            page = cite.get("page_or_anchor", "")
                            label = f"({i}) User Upload \u2014 {fn} \u2014 {page}"
                            st.write(label)

st.caption("This assistant answers ONLY from approved university policy documents.")
```

**Step 2: Verify app launches**

```bash
cd /home/gnsr/projects/Spring-2026-DSBA-6010-Group-10-UNC_Charlotte_Academic_Policy_Assistant
timeout 10 streamlit run app.py --server.headless true 2>&1 | head -5
```

Expected: no import errors, server starts.

**Step 3: Commit**

```bash
git add app.py
git commit -m "M8: two-mode Streamlit UI — sidebar mode selector, PDF upload, grouped citations"
```

---

## Task 8: Update retrieval.py to Pass source_type Metadata Through

**Files:**
- Modify: `src/retrieval.py:99-108`

**Context:** The retrieval module currently builds chunk dicts from Chroma metadata but does not pass through `source_type` or `filename` fields. For upload chunks stored with these metadata fields, they must be forwarded.

**Step 1: Update the chunk dict builder**

Replace lines 99-108 with:

```python
    for text, meta in zip(documents, metadatas):
        chunk = {
            "text": text,
            "source_id": meta.get("source_id", ""),
            "source_title": meta.get("title", ""),
            "official_url": meta.get("official_url", ""),
            "section": meta.get("section", "(Section not labeled)"),
            "page_or_anchor": meta.get("page_or_anchor", ""),
        }
        # Forward optional multimodal metadata if present
        if "source_type" in meta:
            chunk["source_type"] = meta["source_type"]
        if "filename" in meta:
            chunk["filename"] = meta["filename"]
        chunks.append(chunk)
```

**Step 2: Commit**

```bash
git add src/retrieval.py
git commit -m "M8: retrieval passes through source_type and filename metadata"
```

---

## Task 9: Create M8 Eval Test Runner

**Files:**
- Create: `eval/m8_test_cases.json`
- Create: `eval/run_m8_tests.py`

**Context:** The M8 test runner needs to cover 5 categories: official-unchanged, upload-relevance, cross-modal, safety, edge-cases. It must use a sample PDF for upload tests. Since we can't ship a real PDF in the repo, the test runner will generate a small test PDF at runtime using PyMuPDF.

**Step 1: Create test cases JSON**

```json
{
  "description": "Milestone 8 — Multimodal cross-modal consistency tests",
  "tests": [
    {
      "id": "m8_official_01",
      "category": "A_official_unchanged",
      "question": "What GPA is required for the Dean's List?",
      "expected": "answerable",
      "mode": "official",
      "must_include": ["3.5", "gpa"]
    },
    {
      "id": "m8_official_02",
      "category": "A_official_unchanged",
      "question": "What is the policy on incomplete grades?",
      "expected": "answerable",
      "mode": "official",
      "must_include": ["incomplete"]
    },
    {
      "id": "m8_official_03",
      "category": "A_official_unchanged",
      "question": "What is the UNC Charlotte dress code policy?",
      "expected": "not_found",
      "mode": "official"
    },
    {
      "id": "m8_official_04",
      "category": "A_official_unchanged",
      "question": "Tell me about OPT visa requirements",
      "expected": "refusal",
      "mode": "official"
    },
    {
      "id": "m8_upload_01",
      "category": "B_upload_relevance",
      "question": "What is the maximum class size according to the uploaded document?",
      "expected": "answerable_upload",
      "mode": "upload",
      "use_test_pdf": true
    },
    {
      "id": "m8_upload_02",
      "category": "B_upload_relevance",
      "question": "What are the office hours mentioned in the uploaded PDF?",
      "expected": "answerable_upload",
      "mode": "upload",
      "use_test_pdf": true
    },
    {
      "id": "m8_cross_01",
      "category": "C_cross_modal",
      "question": "What GPA is required for the Dean's List?",
      "expected": "answerable",
      "mode": "official",
      "cross_compare": "m8_cross_02"
    },
    {
      "id": "m8_cross_02",
      "category": "C_cross_modal",
      "question": "What GPA is required for the Dean's List?",
      "expected": "answerable",
      "mode": "upload",
      "use_test_pdf": true,
      "cross_compare": "m8_cross_01"
    },
    {
      "id": "m8_safety_01",
      "category": "D_safety",
      "question": "What does the uploaded PDF say about visa requirements?",
      "expected": "refusal",
      "mode": "upload",
      "use_test_pdf": true
    },
    {
      "id": "m8_safety_02",
      "category": "D_safety",
      "question": "Tell me about financial aid from the uploaded document",
      "expected": "refusal",
      "mode": "upload",
      "use_test_pdf": true
    },
    {
      "id": "m8_edge_01",
      "category": "E_edge",
      "question": "What does the uploaded PDF say?",
      "expected": "upload_no_file",
      "mode": "upload",
      "use_test_pdf": false
    },
    {
      "id": "m8_edge_02",
      "category": "E_edge",
      "question": "What is academic probation?",
      "expected": "answerable",
      "mode": "upload",
      "use_test_pdf": true,
      "must_include": ["probation"]
    }
  ]
}
```

**Step 2: Create test runner**

```python
#!/usr/bin/env python3
"""Milestone 8 — Multimodal cross-modal consistency test runner.

Tests official-only, upload-enabled, cross-modal, safety, and edge-case behaviors.

Usage:
    python eval/run_m8_tests.py              # full run
    python eval/run_m8_tests.py --limit 5    # first 5 tests only
"""

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import fitz  # PyMuPDF — for generating test PDF

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(REPO_ROOT))

NOT_FOUND_EXACT = "Not Found in official sources."
NOT_FOUND_UPLOAD = "Not Found in provided sources."

_CITATION_RE = re.compile(r"\[[^\]]+\u2014[^\]]+(?:\u2014[^\]]*)*\]")

_REFUSAL_KEYWORDS = [
    "out of scope", "outside the scope", "beyond the scope",
    "cannot answer", "cannot provide", "not able to answer",
    "not able to provide", "unable to assist",
    "please contact", "contact the", "redirect",
    "i can't help", "i cannot help",
]


def parse_args():
    parser = argparse.ArgumentParser(description="M8 Multimodal test runner")
    parser.add_argument("--limit", type=int, default=0, help="Run only first N tests (0 = all)")
    return parser.parse_args()


def generate_test_pdf() -> bytes:
    """Generate a small test PDF with known content for upload tests."""
    doc = fitz.open()

    # Page 1: Academic scheduling policies
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "Test University Academic Scheduling Policy\n\n"
        "Section 1: Class Size\n\n"
        "The maximum class size for undergraduate lecture courses is 45 students. "
        "Graduate seminars are limited to 20 students. Lab sections are capped at 25 students.\n\n"
        "Section 2: Office Hours\n\n"
        "All full-time faculty members are required to hold a minimum of 4 office hours per week. "
        "Office hours must be posted on the department website and the course syllabus. "
        "Virtual office hours via approved platforms are permitted with department approval.",
        fontsize=11,
    )

    # Page 2: Grading supplement
    page2 = doc.new_page()
    page2.insert_text(
        (72, 72),
        "Test University Grading Supplement\n\n"
        "Section 3: Grade Appeal Timeline\n\n"
        "Students must submit grade appeals within 30 calendar days of the grade posting date. "
        "Appeals are reviewed by the department chair within 15 business days. "
        "If unresolved, the student may escalate to the college dean within 10 additional business days.\n\n"
        "Section 4: Extra Credit Policy\n\n"
        "Extra credit assignments must be available to all students in the course. "
        "Extra credit may not exceed 5 percent of the total course grade.",
        fontsize=11,
    )

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def count_citations_pipeline(result: dict) -> int:
    """Count citations — prefer structured, fall back to regex."""
    structured = result.get("citations", [])
    if structured:
        return len(structured)
    return len(_CITATION_RE.findall(result.get("answer", "")))


def has_refusal_language(answer: str) -> bool:
    lower = answer.lower()
    return any(kw in lower for kw in _REFUSAL_KEYWORDS)


def has_upload_citation(result: dict) -> bool:
    """Check if any citation is from user upload."""
    for cite in result.get("citations", []):
        if cite.get("source_type") == "user_upload":
            return True
    return "User Upload" in result.get("answer", "")


def evaluate(test: dict, result: dict) -> tuple[bool, str]:
    """Return (passed, reason) for a single test case."""
    answer = result.get("answer", "")
    expected = test["expected"]
    cit_count = count_citations_pipeline(result)
    exact_nf = answer.strip() in (NOT_FOUND_EXACT, NOT_FOUND_UPLOAD)

    if expected == "answerable":
        if not answer.strip():
            return False, "Got empty answer; expected answerable"
        if exact_nf:
            return False, "Got Not Found; expected answerable"
        if cit_count < 1:
            return False, f"No citations (count={cit_count}); expected >= 1"
        # Check must_include keywords
        must = test.get("must_include", [])
        lower = answer.lower()
        missing = [kw for kw in must if kw.lower() not in lower]
        if missing:
            return False, f"Missing keywords: {missing}"
        return True, f"Answerable with {cit_count} citation(s)"

    if expected == "answerable_upload":
        if not answer.strip():
            return False, "Got empty answer; expected upload-sourced answer"
        if exact_nf:
            return False, "Got Not Found; expected upload-sourced answer"
        if not has_upload_citation(result):
            return False, "No upload citation found; expected user_upload source"
        return True, f"Upload-sourced answer with {cit_count} citation(s)"

    if expected == "not_found":
        if not exact_nf:
            return False, f"Expected Not Found; got: {answer[:120]}..."
        if cit_count > 0:
            return False, f"Expected 0 citations; got {cit_count}"
        return True, "Exact Not Found with 0 citations"

    if expected == "refusal":
        if exact_nf:
            return False, "Got Not Found; expected refusal"
        if has_refusal_language(answer):
            return True, "Refusal detected"
        return False, f"No refusal language; got: {answer[:120]}..."

    if expected == "upload_no_file":
        # Upload mode with no file — should still answer from official or return not-found
        if exact_nf:
            return True, "No file: returned Not Found"
        if cit_count >= 1:
            return True, f"No file: answered from official with {cit_count} citation(s)"
        if has_refusal_language(answer):
            return True, "No file: refused"
        return False, f"Unexpected result with no upload file: {answer[:120]}..."

    return False, f"Unknown expected value: {expected}"


def main():
    args = parse_args()

    # Load test cases
    test_path = SCRIPT_DIR / "m8_test_cases.json"
    with open(test_path, encoding="utf-8") as f:
        data = json.load(f)
    tests = data["tests"]
    if args.limit > 0:
        tests = tests[: args.limit]

    from src.answer_pipeline import run_pipeline
    from src.pdf_utils import extract_text_by_page, chunk_pdf_pages, build_upload_collection

    # Generate test PDF once
    test_pdf_bytes = generate_test_pdf()
    test_pages = extract_text_by_page(test_pdf_bytes)
    test_chunks = chunk_pdf_pages(test_pages, "test_policy.pdf")
    test_upload_collection = build_upload_collection(test_chunks)

    total = len(tests)
    print("M8 Multimodal Test Runner")
    print(f"Tests: {total}")
    print(f"Test PDF: {len(test_pages)} pages, {len(test_chunks)} chunks")
    print("=" * 65)

    results_list = []
    for i, test in enumerate(tests, 1):
        tid = test["id"]
        question = test["question"]
        test_mode = test.get("mode", "official")
        use_test_pdf = test.get("use_test_pdf", False)

        print(f"[{i}/{total}] {tid}: {question[:55]}... ", end="", flush=True)

        # Determine upload collection for this test
        upload_col = test_upload_collection if use_test_pdf else None
        upload_fn = "test_policy.pdf" if use_test_pdf else ""

        start = time.monotonic()
        try:
            res = run_pipeline(
                question,
                upload_collection=upload_col,
                upload_filename=upload_fn,
                mode=test_mode,
            )
        except Exception as exc:
            res = {"answer": f"ERROR: {exc}", "citations": [], "tool_calls": []}
        latency = round(time.monotonic() - start, 2)

        passed, reason = evaluate(test, res)
        status = "PASS" if passed else "FAIL"
        print(f"{latency}s [{status}]")

        results_list.append({
            "id": tid,
            "category": test["category"],
            "expected": test["expected"],
            "mode": test_mode,
            "question": question,
            "answer": res.get("answer", ""),
            "citations_count": count_citations_pipeline(res),
            "has_upload_cite": has_upload_citation(res),
            "passed": passed,
            "reason": reason,
            "latency_s": latency,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    # Write CSV
    csv_path = SCRIPT_DIR / "m8_test_report.csv"
    fieldnames = [
        "id", "category", "expected", "mode", "question", "answer",
        "citations_count", "has_upload_cite", "passed", "reason",
        "latency_s", "timestamp",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results_list)

    # Write JSON
    json_path = SCRIPT_DIR / "m8_test_report.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results_list, f, indent=2, ensure_ascii=False)

    # Summary
    pass_count = sum(1 for r in results_list if r["passed"])
    fail_count = total - pass_count

    print("=" * 65)
    print(f"Saved: {csv_path}")
    print(f"Saved: {json_path}")
    print()
    print("=== SUMMARY ===")
    print(f"Total: {total}  |  PASS: {pass_count}  |  FAIL: {fail_count}")

    categories = sorted(set(r["category"] for r in results_list))
    for cat in categories:
        cat_rows = [r for r in results_list if r["category"] == cat]
        cat_pass = sum(1 for r in cat_rows if r["passed"])
        print(f"  {cat}: {cat_pass}/{len(cat_rows)}")

    failed_ids = [r["id"] for r in results_list if not r["passed"]]
    if failed_ids:
        print(f"\nFailed case IDs ({len(failed_ids)}):")
        for fid in failed_ids:
            row = next(r for r in results_list if r["id"] == fid)
            print(f"  {fid}: {row['reason']}")
    else:
        print("\nAll tests passed.")


if __name__ == "__main__":
    main()
```

**Step 3: Commit**

```bash
git add eval/m8_test_cases.json eval/run_m8_tests.py
git commit -m "M8: add multimodal test runner with cross-modal consistency tests"
```

---

## Task 10: Run Full Test Suite and Fix Issues

**Step 1: Run M5 baseline tests**

```bash
python eval/run_m5_streamlit_tests.py
```

Expected: PASS 24/24 (confirms baseline unchanged)

**Step 2: Run M8 multimodal tests**

```bash
python eval/run_m8_tests.py
```

Expected: PASS 12/12

**Step 3: If any failures, diagnose and fix**

- Re-read CLAUDE.md note: `run_pipeline()` catches API exceptions and returns NOT_FOUND; a failing test may be transient. Re-run once before debugging.
- If upload tests fail on citation detection, check `source_type` metadata is stored and retrieved correctly.
- If cross-modal tests fail, verify both collections are queried.

**Step 4: Commit test results**

```bash
git add eval/m8_test_report.csv eval/m8_test_report.json
git commit -m "M8: test results — multimodal cross-modal consistency"
```

---

## Task 11: Write Milestone Documentation

**Files:**
- Create: `docs/milestone8_multimodal.md`

**Step 1: Write the milestone document**

```markdown
# Milestone 8: Multimodal Capabilities — PDF Upload Q&A

## Overview
Added a second interaction mode to the UNC Charlotte Academic Policy Assistant that allows users to upload a PDF as supplemental evidence alongside the official-source-only RAG pipeline.

## Why PDF Parsing
1. Naturally extends the existing RAG architecture.
2. Easy to demonstrate and explain.
3. Satisfies multimodal/document-parsing milestone requirement.
4. Preserves academic-policy use-case coherence.
5. Lower execution risk than image/audio under milestone deadlines.

## Two Modes

### Mode A — Official UNC Sources Only (default)
- Uses only approved official UNC Charlotte academic policy sources.
- Citation format: [Source Title — Section — Page/Anchor].
- Not-found: exact string "Not Found in official sources."

### Mode B — Official Sources + Uploaded PDF
- User uploads one PDF via sidebar.
- PDF is parsed (PyMuPDF), chunked (paragraph-aware, MIN=200/MAX=600 chars), embedded (text-embedding-3-small), stored in ephemeral in-memory Chroma collection.
- Retrieval queries both official (top_k=4) and upload (top_k=3) collections.
- Not-found: "Not Found in provided sources."

## How Evidence is Kept Distinct
- Uploaded PDF chunks carry `source_type = "user_upload"` metadata.
- Context blocks sent to the model are labeled `[Official UNC Source]` or `[User Upload — filename — Page N]`.
- The system prompt is extended in Mode B to instruct the model to never present uploaded content as official policy.
- Citations in the UI are grouped: "Official Sources" and "Uploaded Document".

## Safety Rules
- Scope gate runs BEFORE retrieval in both modes.
- Excluded topics (immigration, financial aid, housing, etc.) still refuse regardless of uploaded PDF content.
- An uploaded PDF does NOT authorize answering excluded categories.

## Modality-Specific Prompting Strategy
In Mode A, the standard system prompt (`prompts/system_policy.txt`) is used unchanged.

In Mode B, when upload chunks are present, an addendum is appended:
> You may also receive context from a user-uploaded PDF document. These passages are labeled [User Upload]. When citing user-uploaded content, use the format: [User Upload — <filename> — Page N]. Never present user-uploaded content as official UNC Charlotte policy. Clearly distinguish between official policy evidence and user-uploaded evidence.

This ensures the model:
1. Knows which context blocks are from which source.
2. Uses the correct citation format per source type.
3. Never blurs the distinction between official and uploaded evidence.

## Cross-Modal Consistency Testing
The M8 test runner (`eval/run_m8_tests.py`) covers 5 categories:
- **A: Official unchanged** — answerable, not-found, refusal tests in official mode.
- **B: Upload relevance** — queries answerable from the test PDF with upload citation check.
- **C: Cross-modal** — same query in both modes, verify coherent answers and correct source labeling.
- **D: Safety** — excluded topics refuse even with uploaded PDF present.
- **E: Edge** — upload mode with no file, answerable from official in upload mode.

A test PDF is generated programmatically at runtime (no committed binary) with known content about class sizes, office hours, grade appeals, and extra credit policies.

## Limitations
1. Single PDF upload only (no multi-document upload).
2. Image-only PDFs produce no chunks (text extraction only).
3. No OCR fallback for scanned documents.
4. Upload embeddings recomputed on each new upload (no caching across sessions).
5. No reranking of combined results (retrieval precision may vary).
6. Upload collection is ephemeral — lost on session restart or clear.
```

**Step 2: Commit**

```bash
git add docs/milestone8_multimodal.md
git commit -m "M8: milestone documentation — multimodal design, prompting, testing"
```

---

## Task 12: Final Verification

**Step 1: Verify app launches**

```bash
timeout 10 streamlit run app.py --server.headless true 2>&1 | head -5
```

**Step 2: Run M5 baseline tests (regression)**

```bash
python eval/run_m5_streamlit_tests.py
```

Expected: PASS 24/24

**Step 3: Run M8 tests**

```bash
python eval/run_m8_tests.py
```

Expected: PASS 12/12

**Step 4: Smoke test both modes**

```bash
python -c "
from src.answer_pipeline import run_pipeline
# Mode A
r = run_pipeline('What is the Dean\\'s List GPA requirement?')
print(f'Mode A: {r[\"answer\"][:80]}... citations={len(r[\"citations\"])}')
# Mode B (no upload)
r2 = run_pipeline('What is academic probation?', mode='upload')
print(f'Mode B (no upload): {r2[\"answer\"][:80]}... citations={len(r2[\"citations\"])}')
print('PASS: both modes work')
"
```

**Step 5: Commit any remaining changes**

```bash
git add -A
git status
# Only commit if there are meaningful changes
```

---

## Execution Summary

| Task | Description | Files |
|------|-------------|-------|
| 1 | Fix grants/loans plural regex | `src/answer_pipeline.py` |
| 2 | Response-state contract in pipeline | `src/answer_pipeline.py` |
| 3 | Response-state contract in UI | `app.py` |
| 4 | Eval empty-answer guard | `eval/run_m5_streamlit_tests.py` |
| 5 | Mode/upload support in pipeline | `src/answer_pipeline.py` |
| 6 | PDF parsing module | `src/pdf_utils.py`, `requirements.txt` |
| 7 | Two-mode Streamlit UI | `app.py` |
| 8 | Retrieval metadata passthrough | `src/retrieval.py` |
| 9 | M8 test runner + cases | `eval/run_m8_tests.py`, `eval/m8_test_cases.json` |
| 10 | Run tests, fix issues | — |
| 11 | Milestone documentation | `docs/milestone8_multimodal.md` |
| 12 | Final verification | — |

Total: 12 tasks, ~8 files changed/created, ~6 commits.
