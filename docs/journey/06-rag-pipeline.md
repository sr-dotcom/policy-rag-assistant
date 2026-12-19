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
standard 4-chars-per-token approximation). All 21 documents fit
within a single GPT-4 context window — which is precisely the
argument for retrieval: sending all 37K tokens on every query would
cost 10× more than retrieving 4-6 relevant chunks.

---

## Why this corpus, this size

**Curated, not scraped.** Each document was selected for relevance
to the most-asked policy questions. The catalog site has dozens of
pages; these 21 cover the questions undergraduate and graduate
students actually ask. The evidence planning for M07 confirmed all
20 product-foundation requirements were satisfied with this corpus.

**Static, not live.** Policies are updated by the Provost's office
periodically. Re-ingest is manual — see the workflow at the end of
this chapter. Chapter 13 — Lessons Learned flags automatic
re-ingest as deferred work.

**Small enough to batch, large enough to require retrieval.** At
~149K characters, a full-corpus ingest runs in one batch. At 346
chunks, fitting all of them into a single API call context is
possible but expensive. Retrieval is the right choice above a
few thousand tokens of corpus, and ~37K tokens is well past that
threshold.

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
`_make_section_anchor()` in `src/ingest.py:36–50`. Citations in the
final answer link directly to `official_url + page_or_anchor` — for
example, `https://provost.charlotte.edu/policies/grading-undergraduate/#i-executive-summary`.

---

## Audience tags

Source-level audience tags from `data/source_registry.csv` propagate
to every chunk produced from that source. A document tagged
`undergraduate` produces only undergraduate-tagged chunks; `both`
produces chunks tagged `both`.

At retrieval time, the `applies_to` field drives a `where` filter
passed to both Chroma and the BM25 search (`src/retrieval.py:328–330`):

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
- Performance: Strong on short-passage retrieval. The median chunk
  in this corpus is ~450 characters — well within the model's
  effective range.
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

Two artifacts on disk after a successful ingest:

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

Two retrievers run in parallel during every query. The runtime
composition — how they combine, when they run, what happens to their
output — is Chapter 08's territory. This chapter describes the data
each retriever consumes.

**Dense retriever:** Embeds the query (same model, `text-embedding-3-small`)
and queries Chroma by L2 distance. Chroma stores embedding vectors;
L2 distance is the metric. The retriever fetches `2 × top_k` chunks
for the RRF pool (`src/retrieval.py:358`), giving the fusion step a
wider candidate set.

**BM25 retriever:** Tokenizes query and corpus by whitespace lowercase.
Scores chunks with `BM25Okapi` (rank-bm25 library). Also fetches
`2 × top_k` candidates (`src/retrieval.py:369`). Audience filtering
for BM25 is applied by zeroing out scores for non-matching audience
tags (`src/retrieval.py:233–238`).

**Reciprocal Rank Fusion:** Combines the two ranked lists. RRF score
= Σ 1/(k + rank_i) across both lists, with `k=60` (the standard
value from Cormack et al., 2009). Each output chunk is tagged with
`_retrieval_method`: `"dense"`, `"bm25"`, or `"both"`. The top
`top_k` fused results are returned.

The BM25 and dense retrievers are complementary: dense handles
semantic similarity and paraphrase; BM25 handles exact terminology
and vocabulary overlap. That is the reason for running both. It did
not raise the overall score: the published Recall@4 of 0.896 on 48
queries (Chapter 09 — Evaluation) was measured on dense retrieval
alone, and on the same queries the wins and losses of hybrid
retrieval cancelled out.

---

## Re-ingest workflow

When a policy is updated:

1. Replace the file in `data/sources/` with the updated text.
2. Update the audience tag in `data/source_registry.csv` if it changed.
3. Run `python -m src.ingest`.
4. Commit the regenerated `index/chroma/`, `data/chunks_metadata_build.json` and
   `data/chunks_text_cache.json`. The keyword search reads the two JSON files.

Step 3 is one command. It takes less than a minute for 21 documents.
The committed index reflects the new corpus immediately after the
container is rebuilt.

This produces a deterministic state: same code + same sources + same
registry = same index. Chapter 11 — Deployment covers why the index
is committed to the repository and baked into the Docker image rather
than generated at container startup.

---

## What this design buys

**Reproducibility.** Any reviewer who clones the repository gets the
same 346 chunks and the same retrieval results as the production
deployment. RAGAS scores are reproducible against the same query set.

**Traceability.** The full pipeline from source document to embedded
chunk is a single command. Git history shows which ingest produced
which version of the index. A corpus update that changes retrieval
results requires an intentional commit.

**Audience separation at the data layer.** Audience filtering is set
at ingest time and never recomputed. Runtime filtering passes a
`where` clause — it does not re-classify chunks.

**Section-level citations.** The `page_or_anchor` field is populated
for every chunk by the ingest-time heading extraction. Every chunk
links to a specific section in the official source, not just the
document root.

---

## What it doesn't buy

**No incremental ingest.** Every run rebuilds the full index.
For 21 documents this takes seconds. For 1,000 it would matter.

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
