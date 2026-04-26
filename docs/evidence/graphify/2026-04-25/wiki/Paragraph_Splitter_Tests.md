# Paragraph Splitter Tests

> 32 nodes · cohesion 0.09

## Key Concepts

- **split_paragraphs()** (17 connections) — `src/text_utils.py`
- **TestSplitParagraphsBasic** (8 connections) — `tests/test_text_utils.py`
- **test_text_utils.py** (5 connections) — `tests/test_text_utils.py`
- **.test_delegation_matches_directly()** (4 connections) — `tests/test_text_utils.py`
- **TestSplitParagraphsShortMerge** (4 connections) — `tests/test_text_utils.py`
- **.test_short_paragraphs_merge_into_one()** (3 connections) — `tests/test_text_utils.py`
- **.test_strips_whitespace_from_paragraphs()** (3 connections) — `tests/test_text_utils.py`
- **.test_triple_newline_treated_same_as_double()** (3 connections) — `tests/test_text_utils.py`
- **.test_two_paragraphs_both_above_min()** (3 connections) — `tests/test_text_utils.py`
- **TestSplitParagraphsIngestParity** (3 connections) — `tests/test_text_utils.py`
- **TestSplitParagraphsMaxLength** (3 connections) — `tests/test_text_utils.py`
- **.test_normal_paragraphs_not_merged()** (3 connections) — `tests/test_text_utils.py`
- **.test_short_para_at_end_included()** (3 connections) — `tests/test_text_utils.py`
- **.test_short_para_merged_forward()** (3 connections) — `tests/test_text_utils.py`
- **text_utils.py** (2 connections) — `src/text_utils.py`
- **.test_empty_body_returns_empty_list()** (2 connections) — `tests/test_text_utils.py`
- **.test_single_paragraph()** (2 connections) — `tests/test_text_utils.py`
- **.test_whitespace_only_returns_empty_list()** (2 connections) — `tests/test_text_utils.py`
- **.test_no_paragraph_exceeds_max()** (2 connections) — `tests/test_text_utils.py`
- **.test_short_paragraphs_unchanged()** (2 connections) — `tests/test_text_utils.py`
- **Tests for src/text_utils.split_paragraphs() — shared between ingest and pdf_util** (1 connections) — `tests/test_text_utils.py`
- **ingest.split_into_paragraphs now delegates to split_paragraphs —         calling** (1 connections) — `tests/test_text_utils.py`
- **Two paragraphs each >= MIN_PARA_CHARS stay separate.** (1 connections) — `tests/test_text_utils.py`
- **Short paragraphs (< MIN_PARA_CHARS) are merged forward — expected behavior.** (1 connections) — `tests/test_text_utils.py`
- **Multiple blank lines are equivalent to a double newline for splitting.** (1 connections) — `tests/test_text_utils.py`
- *... and 7 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `src/text_utils.py`
- `tests/test_text_utils.py`

## Audit Trail

- EXTRACTED: 60 (67%)
- INFERRED: 29 (33%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*