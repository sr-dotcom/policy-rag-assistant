# Ingest & API Clients

> 45 nodes · cohesion 0.07

## Key Concepts

- **ingest.py** (14 connections) — `src/ingest.py`
- **_make_section_anchor()** (13 connections) — `src/ingest.py`
- **TestMakeSectionAnchor** (11 connections) — `tests/test_ingest_anchor.py`
- **chunk_documents()** (9 connections) — `src/ingest.py`
- **main()** (7 connections) — `src/ingest.py`
- **get_openai_client()** (5 connections) — `src/clients.py`
- **build_chroma_index()** (5 connections) — `src/ingest.py`
- **load_documents()** (5 connections) — `src/ingest.py`
- **resolve_official_url()** (5 connections) — `src/ingest.py`
- **split_into_paragraphs()** (5 connections) — `src/ingest.py`
- **generate_embeddings()** (4 connections) — `src/ingest.py`
- **load_registry()** (4 connections) — `src/ingest.py`
- **assign_section()** (3 connections) — `src/ingest.py`
- **extract_body()** (3 connections) — `src/ingest.py`
- **extract_headings()** (3 connections) — `src/ingest.py`
- **parse_source_url()** (3 connections) — `src/ingest.py`
- **clients.py** (3 connections) — `src/clients.py`
- **.test_allcaps_heading()** (2 connections) — `tests/test_ingest_anchor.py`
- **.test_anchor_is_lowercase()** (2 connections) — `tests/test_ingest_anchor.py`
- **.test_anchor_starts_with_hash()** (2 connections) — `tests/test_ingest_anchor.py`
- **.test_chapter_heading()** (2 connections) — `tests/test_ingest_anchor.py`
- **.test_empty_string()** (2 connections) — `tests/test_ingest_anchor.py`
- **.test_heading_with_apostrophe()** (2 connections) — `tests/test_ingest_anchor.py`
- **.test_leading_trailing_spaces()** (2 connections) — `tests/test_ingest_anchor.py`
- **.test_normal_heading()** (2 connections) — `tests/test_ingest_anchor.py`
- *... and 20 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `src/clients.py`
- `src/ingest.py`
- `tests/test_ingest_anchor.py`

## Audit Trail

- EXTRACTED: 109 (77%)
- INFERRED: 32 (23%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*