# Chapter 07 — Multimodal Scope

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## What "multimodal" means here

The M08 milestone required multimodal capabilities. The broad
interpretation — accept images, audio, and video alongside text — is
not what was built. This chapter describes what was implemented, what
was deliberately excluded, and why the scope decision is the correct
one for this system.

---

## What was implemented: PDF upload mode

Users can upload a UNC Charlotte PDF and ask questions grounded in
that document, separate from the official policy index. The upload
mode is a full second instantiation of the RAG pipeline: the same
pipeline phases (Chapter 08 — System Architecture), a different
data source, a different collection, a different not-found string.

The implementation is in `src/pdf_utils.py`. The flow:

**1. Validate.** `validate_uncc_upload()` reads the first page with PyMuPDF
and checks its text for at least one of four UNC Charlotte markers:

```python
_UNCC_MARKERS = [
    "unc charlotte",
    "university of north carolina at charlotte",
    "charlotte.edu",
    "uncc",
]
```

A PDF whose first page contains none of these markers is rejected with
the message: *"This upload was not loaded. Only official UNC Charlotte
policy PDFs are supported in this mode."* A PDF with no extractable
first-page text is also rejected.

PyMuPDF runs in a process of its own (`src/pdf_reader.py`). The app stops
it after 15 seconds, and on Linux it gets 1 GB of memory at most. A PDF
that needs more is rejected too.

**2. Extract.** `extract_text_by_page()` reads all pages the same way, with
`page.get_text("text")`. Pages are 1-indexed. Pages with no
extractable text are skipped. The result is a list of
`{page: int, text: str}` dicts.

**3. Chunk.** `chunk_pdf_pages()` calls `src/text_utils.split_paragraphs()`
— the same function used by `src/ingest.py` — with the same size
bounds (`MIN_PARA_CHARS=200`, `MAX_PARA_CHARS=600`). Each paragraph
chunk carries:

```python
{
    "source_id": "user_upload",
    "source_title": "User Upload",
    "section": "Page N",
    "page_or_anchor": "Page N",
    "source_type": "user_upload",
    "filename": filename,
}
```

Upload chunks use page numbers as their section label — there is no
heading-extraction step for arbitrary user PDFs. The `official_url`
field is empty; citations read `[User Upload — <filename> — Page N]`
rather than linking to an external URL.

**4. Embed.** `build_upload_collection()` calls the same OpenAI
`text-embedding-3-small` model in batches of `EMBED_BATCH_SIZE=100`,
identical to the main corpus ingest path.

**5. Store (in memory).** The chunks and their vectors stay in the server's
memory, separately for each upload (`UploadIndex` in `src/pdf_utils.py`). No
data is written to disk. An upload can be used for one hour. The server holds
at most 20 uploads. Before it stores a new one, it deletes the expired
uploads, and the oldest one if there is still no room (`api/sessions.py`).
Closing the browser ends access to an upload, but does not delete it from the
server's memory.

**6. Query.** Queries in upload mode pass `upload_collection` to the
retrieval step instead of the main Chroma collection. The question is compared
with every chunk of the PDF, by the same L2 distance as in Chroma. The not-found
string changes from `NOT_FOUND_RESPONSE` (`"Not Found in official sources."`)
to `NOT_FOUND_UPLOAD_RESPONSE` (`"Not Found in uploaded PDF."`). The
scope gate still applies: an immigration question is refused with an
ISSO redirect regardless of mode.

---

## Why PDF and not images

Three reasons, each grounded in the system's architecture:

**1. The corpus is text.** UNC Charlotte policy documents are published
as text PDFs or as web pages convertible to clean text. There is no
policy use case that requires reading an image. A student asking
"what are the Dean's List requirements?" does not benefit from the
system being able to read a photograph.

**2. Image queries fail differently, and the failures are harder to
check.** The citation contract (Chapter 01 — Problem &
Users) requires every factual claim to trace to a retrieved text
passage. A vision model that reads an image — a screenshot of a
policy table, a scan of an old catalog — can hallucinate text it
"sees." A reader would have no retrieved passage to compare it with.
The citation would point to an image region, not a text anchor.

**3. The pipeline is built for text.** `claude-sonnet-4-6`
accepts image inputs via the Anthropic API, but the pipeline was
designed around tool-forced text retrieval (Chapter 04 — Tool
Calling). Wiring image inputs into that pipeline requires a separate
handling path, a different evaluation suite, and a different
not-found criterion. The development cost was not justified by the
use case.

The M08 multimodal evidence states this rationale directly:
*"Academic policy documents are text-based; adding vision or audio
processing would not meaningfully improve the user experience for
this use case."*
(`docs/evidence/milestones/M08/M08-multimodal.md`)

---

## Why not audio

Audio input — a student speaking their question — would add a
transcription step between input and retrieval. The failure surface
is non-trivial: a mistranscription of "withdrawal W grade" as
"withdrawal W grade" is transparent, but "CPT" transcribed as
"sea-pee-tee" or "September" creates a query that hits the wrong
policy passages or bypasses the scope gate entirely.

The use case is real: students on a phone would benefit from
voice input. But the transcription problem is solved at the OS layer.
Mobile keyboards offer voice input natively. Adding a transcription
integration in the pipeline for a demo system that students could
use on a phone keyboard is deferred work with low marginal value.

---

## Why not video

Not mentioned in the M08 requirements and not applicable to any
plausible policy question. Included here for completeness.

---

## Mode separation

An earlier iteration of the system blended official policy sources
and upload sources in a single retrieval pass. The current
architecture fully separates them: each mode queries exactly one
collection. The M08 evidence describes the change:

*"An earlier iteration blended official and upload sources in a
single retrieval pass. The current architecture fully separates
them: each mode retrieves from exactly one source type. This
eliminates cross-contamination, simplifies citation attribution,
and makes the mode behavior predictable."*

In practice: a student in upload mode asks about their own transcript
PDF. The system queries only the upload collection. No official policy
chunks are injected into the context. The citation reads
`[User Upload — filename.pdf — Page 2]`, not a policy anchor. The
mode a user is in determines exactly what they are querying.

---

## What upload mode buys

**Pipeline generality.** The same six-phase flow (scope → retrieve →
assess → refine → generate → emit) handles user PDFs and policy PDFs
identically. Only the collection and the not-found string differ.
This demonstrates the pipeline is content-agnostic.

**M08 requirement satisfaction.** PDF upload satisfies the "document
parsing" and "multimodal interaction" requirements with a feature that
has actual user value — students can ask questions about any official
UNC Charlotte PDF they already have, not just the 21 in the corpus.

**Validated separation.** The M08 test suite
(`docs/evidence/milestones/M08/m8_test_cases.json`, 23 test cases)
checked that upload mode does not leak into policy mode and vice versa,
and that the changed citation format and not-found string are correct.
All 23 passed on 16 March 2026.

---

## What it doesn't buy

**No image queries.** Deliberate. The architecture depends on text
retrieval. Image inputs would require a handling path the pipeline
does not have and the evaluation suite does not cover.

**No session persistence.** Closing the browser ends access to the upload.
Acceptable for a demo; not a feature for repeated use. A returning
user who wants to ask questions about the same PDF must re-upload.

**No format beyond PDF.** No DOCX, no HTML, no plaintext upload. PDF
is the format students actually have for official university
documents. Adding additional formats would require parsing logic for
each without a compelling use case.

**No full sandbox for PDF parsing.** PyMuPDF runs in a process of its own
with limits for time and memory, but as the same user as the app. A fault
in the library could still reach the files that the app can read.

---

## What this scope decision shows

Multimodal is often read as "support every input type." The more
useful framing is: support the input types your users actually have,
for problems your architecture can solve correctly. PDF upload
satisfies both criteria. Image queries satisfy neither: UNC Charlotte
policy documents are not image-only, and a wrong reading of an image
leaves no text to check. Audio satisfies the first but not
the second: students do speak questions, but transcription errors
corrupt the retrieval query in ways the pipeline cannot detect.

The scope decision was made once (M08) and has not changed.

---

Original M08 multimodal evidence at
`docs/evidence/milestones/M08/M08-multimodal.md`.
