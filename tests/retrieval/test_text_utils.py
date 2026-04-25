"""Tests for src/text_utils.split_paragraphs() — shared between ingest and pdf_utils."""


from src.constants import MAX_PARA_CHARS, MIN_PARA_CHARS
from src.text_utils import split_paragraphs


class TestSplitParagraphsBasic:
    def test_empty_body_returns_empty_list(self):
        assert split_paragraphs("") == []

    def test_whitespace_only_returns_empty_list(self):
        assert split_paragraphs("   \n\n  ") == []

    def test_single_paragraph(self):
        assert split_paragraphs("Just one paragraph.") == ["Just one paragraph."]

    def test_two_paragraphs_both_above_min(self):
        """Two paragraphs each >= MIN_PARA_CHARS stay separate."""
        p1 = "First paragraph. " * 15  # well above MIN_PARA_CHARS
        p2 = "Second paragraph. " * 15
        result = split_paragraphs(f"{p1.strip()}\n\n{p2.strip()}")
        assert len(result) == 2

    def test_short_paragraphs_merge_into_one(self):
        """Short paragraphs (< MIN_PARA_CHARS) are merged forward — expected behavior."""
        result = split_paragraphs("First.\n\nSecond.")
        # Both are short → merged into one chunk
        assert len(result) == 1
        assert "First." in result[0]
        assert "Second." in result[0]

    def test_triple_newline_treated_same_as_double(self):
        """Multiple blank lines are equivalent to a double newline for splitting."""
        p1 = "A" * MIN_PARA_CHARS
        p2 = "B" * MIN_PARA_CHARS
        result_double = split_paragraphs(f"{p1}\n\n{p2}")
        result_triple = split_paragraphs(f"{p1}\n\n\n{p2}")
        assert result_double == result_triple

    def test_strips_whitespace_from_paragraphs(self):
        """Leading/trailing whitespace within a paragraph is stripped."""
        p = "  " + "x" * MIN_PARA_CHARS + "  "
        result = split_paragraphs(p)
        assert result[0] == "x" * MIN_PARA_CHARS


class TestSplitParagraphsMaxLength:
    def test_no_paragraph_exceeds_max(self):
        long_text = ("A very long sentence that repeats. " * 20).strip()
        assert len(long_text) > MAX_PARA_CHARS
        for para in split_paragraphs(long_text):
            assert len(para) <= MAX_PARA_CHARS, f"Paragraph too long: {len(para)} chars"

    def test_short_paragraphs_unchanged(self):
        body = "Short.\n\nAlso short."
        # Neither is long, so both should pass through (after merge consideration)
        result = split_paragraphs(body)
        # "Short." is < MIN_PARA_CHARS — merges with "Also short."
        combined = "\n\n".join(result)
        assert "Short." in combined
        assert "Also short." in combined


class TestSplitParagraphsShortMerge:
    def test_short_para_merged_forward(self):
        """A paragraph < MIN_PARA_CHARS should merge with the next paragraph."""
        short = "x" * (MIN_PARA_CHARS - 1)  # just under threshold
        long = "y" * MIN_PARA_CHARS          # at or above threshold
        body = f"{short}\n\n{long}"
        result = split_paragraphs(body)
        # short should be merged into long — result is one merged paragraph
        assert len(result) == 1
        assert short in result[0]
        assert long in result[0]

    def test_short_para_at_end_included(self):
        """A trailing short paragraph must still appear in output."""
        normal = "Normal length paragraph with enough text to pass the min threshold here."
        short = "Short end."
        body = f"{normal}\n\n{short}"
        result = split_paragraphs(body)
        combined = "\n\n".join(result)
        assert "Short end." in combined

    def test_normal_paragraphs_not_merged(self):
        """Two paragraphs both above MIN_PARA_CHARS should stay separate."""
        p1 = "A" * MIN_PARA_CHARS
        p2 = "B" * MIN_PARA_CHARS
        body = f"{p1}\n\n{p2}"
        result = split_paragraphs(body)
        assert len(result) == 2


class TestSplitParagraphsIngestParity:
    """Verify text_utils.split_paragraphs produces identical output to
    the original ingest.split_into_paragraphs for the same input."""

    def test_delegation_matches_directly(self):
        """ingest.split_into_paragraphs now delegates to split_paragraphs —
        calling both should give identical results."""
        from src.ingest import split_into_paragraphs

        body = (
            "Introduction paragraph with some text.\n\n"
            "Short.\n\n"
            "Another paragraph that has more content and goes on for a while. "
            "It has multiple sentences. Each one adds up.\n\n"
            "Final paragraph."
        )
        assert split_into_paragraphs(body) == split_paragraphs(body)
