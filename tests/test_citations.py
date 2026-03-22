"""Tests for _build_citations and _format_context — pure data functions, no API."""

from src.answer_pipeline import _build_citations, _format_context


class TestBuildCitations:

    def test_deduplicates_same_source_section(self, sample_chunks):
        citations = _build_citations(sample_chunks)
        # 3 chunks but 2 distinct source+section combinations from academic_standing,
        # plus 1 from academic_distinctions = 3 unique citations
        assert len(citations) == 3

    def test_duplicate_chunks_deduplicated(self, sample_chunks):
        doubled = sample_chunks + sample_chunks
        citations = _build_citations(doubled)
        # Should still be 3, not 6
        assert len(citations) == 3

    def test_empty_input(self):
        assert _build_citations([]) == []

    def test_citation_has_required_keys(self, sample_chunks):
        citations = _build_citations(sample_chunks)
        required_keys = {"source_id", "source_title", "official_url", "section",
                         "page_or_anchor", "source_type", "citation"}
        for c in citations:
            assert required_keys.issubset(c.keys()), f"Missing keys: {required_keys - c.keys()}"

    def test_official_citation_format(self, sample_chunks):
        citations = _build_citations(sample_chunks)
        for c in citations:
            assert c["source_type"] == "official"
            assert "\u2014" in c["citation"]  # em-dash separator

    def test_upload_citation_format(self, sample_upload_chunks):
        citations = _build_citations(sample_upload_chunks)
        assert len(citations) == 1
        c = citations[0]
        assert c["source_type"] == "user_upload"
        assert "User Upload" in c["citation"]
        assert c["filename"] == "grad_policy.pdf"


class TestFormatContext:

    def test_contains_chunk_text(self, sample_chunks):
        result = _format_context(sample_chunks)
        for chunk in sample_chunks:
            assert chunk["text"] in result

    def test_contains_source_headers(self, sample_chunks):
        result = _format_context(sample_chunks)
        assert "Official UNC Source" in result
        assert "Academic Standing Policy" in result

    def test_empty_input(self):
        assert _format_context([]) == ""

    def test_upload_chunk_header(self, sample_upload_chunks):
        result = _format_context(sample_upload_chunks)
        assert "User Upload" in result
        assert "grad_policy.pdf" in result

    def test_chunk_separator(self, sample_chunks):
        result = _format_context(sample_chunks)
        # Chunks are separated by double newlines
        assert "\n\n" in result
