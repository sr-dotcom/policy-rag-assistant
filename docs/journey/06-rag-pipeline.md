# Chapter 06 — The RAG Pipeline

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## What this chapter covers (and what it doesn't)

This chapter is about the data: the corpus, the chunking strategy,
the embedding choices, and what lives in the vector store. The
pipeline that consumes this data at request time — scope gate,
retrieve, assess, refine, generate, emit — is Chapter 08 — System
Architecture. Where the two chapters overlap, this one cites Chapter
08 rather than repeating.

---

## The corpus

21 policy documents. Verified: `ls data/sources/*.txt | wc -l` → 21.

The manifest is `data/source_registry.csv` (22 lines including
header). Each row maps a `source_id` to a human-readable title,
the local `.txt` file path, the official source URL, an audience
tag (`undergraduate`, `graduate`, or `both`), and a policy category.
Four representative rows:

```
grading-ug, Grading (Undergraduate),
    data/sources/provost_grading_undergraduate.txt,
    undergraduate, grading

grading-grad, Grading (Graduate),
    data/sources/provost_grading_graduate.txt,
    graduate, grading

withdrawal, Withdrawal and Cancellation of Enrollment,
    data/sources/provost_withdrawal_and_cancellation_policy.txt,
    both, enrollment

standing-ug, Academic Standing (Undergraduate),
    data/sources/provost_academic_standing_undergraduate.txt,
    undergraduate, standing
```

The 21 documents span: grading (undergraduate and graduate), GPA
calculation, academic standing, withdrawal, grade replacement, grade
appeals, academic integrity, graduation requirements, degree
requirements (bachelor's / master's / PhD), course registration (UG
and graduate), transfer credit (UG and graduate), academic calendar,
and declaring majors and minors.

Total source text: ~149,000 characters (~37,000 tokens at the
standard 4-chars-per-token approximation). All 21 documents would fit
in Claude's context window, but sending all 37K tokens with every
question would add about $0.11 per question at the price in Chapter 12
($3 per million input tokens). Six chunks are about 850 tokens, or less
than $0.003.

---

## Why this corpus, this size

**Curated, not scraped.** Each document was selected for relevance
to the most-asked policy questions. The catalog site has dozens of
pages; these 21 were chosen to cover common questions of undergraduate
and graduate students. The first version had 15 documents. Six more were
added on 9 April 2026.

**Static, not live.** Policies are updated by the Provost's office
periodically. Re-ingest is manual — see the workflow at the end of
this chapter.

**Small enough to rebuild in one go.** One command embeds all 346 chunks,
in four batches of up to 100.

---

## Chunking

346 chunks produced from 21 documents.
Verified: `python3 -c "import json; d=json.load(open('data/chunks_metadata_build.json')); print(len(d))"` → 346.

### Strategy

Chunking is paragraph-aware, not token-count-aware. The logic lives
in `src/text_utils.split_paragraphs()`, called from `src/ingest.py`
and re-used in `src/pdf_utils.py` for uploaded PDFs.

**Size bounds** (`src/constants.py`):
- `MIN_PARA_CHARS = 200` — short paragraphs below this are merged
  with their neighbor
- `MAX_PARA_CHARS = 600` — overlong paragraphs are split at sentence
  boundaries

**Overlap** (`src/constants.py`):
- `CHUNK_OVERLAP_CHARS = 120` — the final 120 characters of each
  chunk are prepended to the next chunk in the same document

The overlap is conditional: if prepending 120 characters would
produce a chunk longer than `MAX_PARA_CHARS * 1.2 = 720` characters,
the overlap is dropped. Overlap is never applied across document
boundaries.

### Section labels

Three heading-detection patterns run over each document body before
chunking (`src/ingest.py:52–66`):

- **Roman numeral / Chapter / Section headings** — `"I. Executive
  Summary"`, `"Chapter 3: Requirements"`, `"Section IV: Appeals"`
- **Underline headings** — a line of text followed by three or more
  dashes on the next line
- **All-caps labels** — `"DEAN'S LIST"`, `"CHANCELLOR'S LIST"`

The pattern with the closest preceding position to a paragraph is
its section label. Unlabeled paragraphs receive `"(Section not
labeled)"`.

Each chunk that does not already start with its section heading has
the heading prepended (`src/ingest.py:214–216`). This ensures that
deep paragraphs in a numbered list — which on their own may lack any
policy-identifying terms — carry enough context for the BM25 and
dense retrievers to rank them correctly.

### Chunk metadata

Every chunk carries 8 fields. One real chunk from
`data/chunks_metadata_build.json`:

```json
{
  "chunk_id": "grading-ug_0",
  "source_id": "grading-ug",
  "title": "Grading (Undergraduate)",
  "official_url": "https://provost.charlotte.edu/policies/grading-undergraduate/",
  "section": "I. Executive Summary",
  "page_or_anchor": "#i-executive-summary",
  "applies_to": "undergraduate",
  "policy_type": "grading"
}
```

`page_or_anchor` is a URL-safe anchor slug generated by
`_make_section_anchor()` in `src/ingest.py:36–50`. The source chips under
an answer link to `official_url + page_or_anchor` — for example,
`https://provost.charlotte.edu/policies/grading-undergraduate/#i-executive-summary`.
The slug is made from our section name. A check on 18 December 2026 found
none of these anchors on the official pages, so a link opens the right
page, but at the top.

---

## Audience tags

Source-level audience tags from `data/source_registry.csv` propagate
to every chunk produced from that source. A document tagged
`undergraduate` produces only undergraduate-tagged chunks; `both`
produces chunks tagged `both`.

At retrieval time, the `applies_to` field drives a `where` filter
passed to both Chroma and the BM25 search (`src/retrieval.py:333` and `335`):

- Graduate queries: `{"applies_to": {"$in": ["graduate", "both"]}}`
- Undergraduate queries: `{"applies_to": {"$in": ["undergraduate", "both"]}}`

A `both`-tagged chunk matches either filter. No audience tag on
a query returns all chunks (the `where` parameter is `None`).

Chapter 08 — System Architecture covers how the audience is detected
from the query at runtime. The mechanism here is at the data level:
the tag is set once at ingest and never recomputed.

---

## Embedding

**Model:** `text-embedding-3-small` (OpenAI). Verified:
`grep EMBEDDING_MODEL src/constants.py` → `EMBEDDING_MODEL: str = "text-embedding-3-small"`.

**Why this model:**

- Cost: OpenAI prices `text-embedding-3-small` at the low end of the
  embedding tier. Chapter 12 — Cost Analysis covers the per-query
  embedding cost as a small fraction of the total request budget.
- Input size: The median chunk in this corpus is ~555 characters, far
  below the model's input limit. No saved run compares this model with
  another one.
- Consistency: The query embedding and document embeddings use the
  same model, so similarity scores are comparable across corpus
  and query space.

**When embeddings are generated:** Once, during `python -m src.ingest`.
`src/ingest.py` calls `generate_embeddings()`, which batches texts in
groups of `EMBED_BATCH_SIZE = 100` (`src/constants.py`) and calls the
OpenAI embeddings API. Results are stored directly into Chroma and are
not persisted separately — the Chroma index at `index/chroma/` is the
single source of truth for both the embeddings and the chunk text.

---

## What lives in the vector store

Three artifacts on disk after a successful ingest:

**`index/chroma/`** — ChromaDB PersistentClient directory. Holds the
346 embedding vectors, the chunk text, and all chunk metadata. The
Chroma query interface (`retrieve_policy_chunks()` in
`src/retrieval.py`) loads this at startup and caches the collection
on `app.state` in the FastAPI lifespan.

**`data/chunks_text_cache.json`** — a `{chunk_id: text}` mapping for
the BM25 index. BM25 does not use embeddings; it operates over raw
token sequences built from this file. The BM25 index is loaded and
cached at first call via `@lru_cache(maxsize=1)` in
`_load_bm25_index()` (`src/retrieval.py:169`).

**`data/chunks_metadata_build.json`** — the same metadata fields as
Chroma, written as a flat JSON array. Used by the BM25 path to
reconstruct full chunk dicts from chunk IDs, and available for offline
inspection without connecting to Chroma.

Both cache files are generated by the same ingest run. No external
vector database. No PostgreSQL with pgvector. No Pinecone. At 346
chunks, ChromaDB's local SQLite backend is sufficient.

---

## Retrieval primitives (data side)

Two retrievers run one after the other in every query. The runtime
composition — how they combine, when they run, what happens to their
output — is Chapter 08's territory. This chapter describes the data
each retriever consumes.

**Dense retriever:** Embeds the query (same model, `text-embedding-3-small`)
and queries Chroma by L2 distance. Chroma stores embedding vectors;
L2 distance is the metric. The retriever fetches `2 × top_k` chunks
for the RRF pool (`src/retrieval.py:366`), giving the fusion step a
wider candidate set.

**BM25 retriever:** Tokenizes query and corpus by whitespace lowercase.
Scores chunks with `BM25Okapi` (rank-bm25 library). Also fetches
`2 × top_k` candidates (`src/retrieval.py:374`). Audience filtering
for BM25 is applied by zeroing out scores for non-matching audience
tags (`src/retrieval.py:233–238`).

**Reciprocal Rank Fusion:** Combines the two ranked lists. RRF score
= Σ 1/(k + rank_i) across both lists, with `k=60` (the standard
value from Cormack et al., 2009). Each output chunk is tagged with
`_retrieval_method`: `"dense"`, `"bm25"`, or `"both"`. The top
`top_k` fused results are returned.

The BM25 and dense retrievers are complementary: dense handles
semantic similarity and paraphrase; BM25 handles exact terminology
and vocabulary overlap. That is the reason for running both. Whether it
helps has not been measured: the published Recall@4 of 0.896 on 48
queries (Chapter 09 — Evaluation) is for dense retrieval alone, and no
saved run repeats it with hybrid retrieval.

---

## Re-ingest workflow

When a policy is updated:

1. Replace the file in `data/sources/` with the updated text.
2. Update the audience tag in `data/source_registry.csv` if it changed.
3. Run `python -m src.ingest`.
4. Commit the regenerated `index/chroma/`, `data/chunks_metadata_build.json` and
   `data/chunks_text_cache.json`. The keyword search reads the two JSON files.

Step 3 is one command. The committed index reflects the new corpus immediately after the
container is rebuilt.

The same code, sources and registry give the same chunks. The vectors can
differ a little, because OpenAI does not return exactly the same numbers
every time (Chapter 09 has an example). So measure Recall@4 again after a
re-ingest. Chapter 11 — Deployment covers why the index
is committed to the repository and baked into the Docker image rather
than generated at container startup.

---

## What this design buys

**Reproducibility.** Any reviewer who clones the repository gets the
same 346 chunks and the same vectors that are in the published image.
RAGAS scores can still differ between two runs, because Claude and the
judge write new text each time.

**Traceability.** The full pipeline from source document to embedded
chunk is a single command. Git history shows which ingest produced
which version of the index. A corpus update that changes retrieval
results requires an intentional commit.

**Audience separation at the data layer.** Audience filtering is set
at ingest time and never recomputed. Runtime filtering passes a
`where` clause — it does not re-classify chunks.

**Section names in citations.** The ingest step finds a heading for every
chunk, so a citation names the section and not only the document. The link
opens the official page, not the section itself.

---

## What it doesn't buy

**No incremental ingest.** Every run rebuilds the full index.
That is fine for 21 documents. For 1,000 it would matter.

**No automatic policy update detection.** A policy change at the
source URL is not detected. Re-ingest is human-triggered. A document
could be stale for months without any system signal.

**No multi-tenant isolation.** Every user queries the same index.
Per-user corpora would require a different storage layer.

**No cross-document links.** If Policy A cross-references Policy B,
the reference is only resolved if the referenced passage happens to
be retrieved. The system does not follow references.

---

Original M07 product-foundation evidence at
`docs/evidence/milestones/M07/m7-product-foundation/`.
