"""Tests for _make_section_anchor() in src/ingest.py."""

from src.ingest import _make_section_anchor


class TestMakeSectionAnchor:
    def test_normal_heading(self):
        assert _make_section_anchor("Grade Point Average") == "#grade-point-average"

    def test_roman_numeral_heading(self):
        assert _make_section_anchor("II. Academic Probation") == "#ii-academic-probation"

    def test_heading_with_apostrophe(self):
        assert _make_section_anchor("Dean's List") == "#dean-s-list"

    def test_unlabeled_section(self):
        assert _make_section_anchor("(Section not labeled)") == ""

    def test_empty_string(self):
        assert _make_section_anchor("") == ""

    def test_allcaps_heading(self):
        assert _make_section_anchor("CHANCELLOR'S LIST") == "#chancellor-s-list"

    def test_leading_trailing_spaces(self):
        # Slugs should not have leading/trailing dashes
        result = _make_section_anchor("  Grade Appeals  ")
        assert not result.startswith("#-")
        assert not result.endswith("-")
        assert result == "#grade-appeals"

    def test_chapter_heading(self):
        assert _make_section_anchor("Chapter 6: Academic Integrity") == "#chapter-6-academic-integrity"

    def test_anchor_starts_with_hash(self):
        result = _make_section_anchor("Some Section")
        assert result.startswith("#")

    def test_anchor_is_lowercase(self):
        result = _make_section_anchor("Grade Replacement Policy")
        assert result == result.lower()
