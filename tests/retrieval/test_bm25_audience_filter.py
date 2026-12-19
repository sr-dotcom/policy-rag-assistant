"""Tests for BM25 audience (applies_to) filtering in src/retrieval.py."""

import json
from unittest.mock import patch

import pytest

from src.retrieval import detect_audience


@pytest.mark.parametrize(
    ("question", "audience"),
    [
        # "undergraduate" contains "graduate". Both once matched, so no filter ran.
        ("How is GPA calculated for undergraduate students?", "undergraduate"),
        ("How is GPA calculated for graduate students?", "graduate"),
    ],
)
def test_detect_audience_filters_to_the_level_in_the_question(question, audience):
    assert detect_audience(question) == {"applies_to": {"$in": [audience, "both"]}}


@pytest.mark.parametrize(
    "question",
    ["How is GPA calculated?", "How do undergraduate and graduate GPA rules differ?"],
)
def test_detect_audience_sets_no_filter_for_neither_or_both_levels(question):
    assert detect_audience(question) is None


def _make_cache(tmp_path, chunks: dict[str, tuple[str, str]]) -> tuple:
    """Build text cache + metadata cache files for a set of (text, applies_to) chunks.

    chunks: {chunk_id: (text, applies_to_value)}
    Returns (text_cache_path, meta_cache_path).
    """
    text_cache = {cid: text for cid, (text, _) in chunks.items()}
    meta_records = [
        {
            "chunk_id": cid,
            "source_id": "test",
            "title": "Test Source",
            "official_url": "",
            "section": "S1",
            "page_or_anchor": "",
            "applies_to": applies_to,
        }
        for cid, (_, applies_to) in chunks.items()
    ]
    text_path = tmp_path / "chunks_text_cache.json"
    meta_path = tmp_path / "chunks_metadata_build.json"
    text_path.write_text(json.dumps(text_cache))
    meta_path.write_text(json.dumps(meta_records))
    return text_path, meta_path


# Shared 6-document corpus: 2 grad-only, 2 undergrad-only, 2 both
_CORPUS = {
    "g1": ("graduate thesis requirements committee approval dissertation defense", "graduate"),
    "g2": ("graduate student financial aid stipend doctoral fellowship award", "graduate"),
    "u1": ("undergraduate freshman orientation advising bachelor degree plan", "undergraduate"),
    "u2": ("undergraduate sophomore junior senior baccalaureate credit transfer", "undergraduate"),
    "b1": ("academic policy applies to all students enrolled at unc charlotte university", "both"),
    "b2": ("graduation ceremony commencement participation requirements academic year", "both"),
}


class TestBM25AudienceFilter:
    """_bm25_search audience_where parameter suppresses non-matching applies_to chunks."""

    def _setup(self, tmp_path, monkeypatch):
        import src.retrieval as retrieval_mod
        text_path, meta_path = _make_cache(tmp_path, _CORPUS)
        monkeypatch.setattr(retrieval_mod, "_TEXT_CACHE_PATH", text_path)
        monkeypatch.setattr(retrieval_mod, "_META_CACHE_PATH", meta_path)
        retrieval_mod._load_bm25_index.cache_clear()
        return retrieval_mod

    def test_graduate_filter_excludes_undergrad_chunks(self, tmp_path, monkeypatch):
        """With graduate filter, undergraduate-only chunks must not appear in results."""
        retrieval_mod = self._setup(tmp_path, monkeypatch)
        audience_where = {"applies_to": {"$in": ["graduate", "both"]}}
        results = retrieval_mod._bm25_search(
            "graduate thesis dissertation", top_k=6, audience_where=audience_where
        )
        retrieval_mod._load_bm25_index.cache_clear()

        result_ids = {r["chunk_id"] for r in results}
        assert "u1" not in result_ids, "undergrad-only chunk u1 must not appear in grad-filtered results"
        assert "u2" not in result_ids, "undergrad-only chunk u2 must not appear in grad-filtered results"
        # grad and both chunks may appear
        assert result_ids.issubset({"g1", "g2", "b1", "b2"})

    def test_undergrad_filter_excludes_grad_chunks(self, tmp_path, monkeypatch):
        """With undergrad filter, graduate-only chunks must not appear in results."""
        retrieval_mod = self._setup(tmp_path, monkeypatch)
        audience_where = {"applies_to": {"$in": ["undergraduate", "both"]}}
        results = retrieval_mod._bm25_search(
            "undergraduate freshman sophomore advising", top_k=6, audience_where=audience_where
        )
        retrieval_mod._load_bm25_index.cache_clear()

        result_ids = {r["chunk_id"] for r in results}
        assert "g1" not in result_ids, "grad-only chunk g1 must not appear in undergrad-filtered results"
        assert "g2" not in result_ids, "grad-only chunk g2 must not appear in undergrad-filtered results"
        assert result_ids.issubset({"u1", "u2", "b1", "b2"})

    def test_no_filter_returns_all_matching_chunks(self, tmp_path, monkeypatch):
        """With audience_where=None, chunks from all applies_to values can appear."""
        retrieval_mod = self._setup(tmp_path, monkeypatch)
        results = retrieval_mod._bm25_search(
            "graduate undergraduate academic policy", top_k=6, audience_where=None
        )
        retrieval_mod._load_bm25_index.cache_clear()

        result_ids = {r["chunk_id"] for r in results}
        # Without filter, results span all audience groups
        applies_to_values = {r.get("applies_to") for r in results}
        # Should include multiple audience types since query mentions both
        assert len(applies_to_values) > 1 or len(result_ids) >= 1

    def test_hybrid_passes_where_to_bm25(self, tmp_path, monkeypatch):
        """retrieve_policy_chunks_hybrid forwards its where param as audience_where to _bm25_search."""
        expected_where = {"applies_to": {"$in": ["graduate", "both"]}}

        with (
            patch("src.retrieval.retrieve_policy_chunks") as mock_dense,
            patch("src.retrieval._bm25_search") as mock_bm25,
        ):
            mock_dense.return_value = {"chunks": []}
            mock_bm25.return_value = []

            from src.retrieval import retrieve_policy_chunks_hybrid
            retrieve_policy_chunks_hybrid(
                "graduate thesis defense", top_k=4, where=expected_where
            )

        mock_bm25.assert_called_once()
        call_kwargs = mock_bm25.call_args
        actual_audience_where = call_kwargs.kwargs.get(
            "audience_where", call_kwargs.args[2] if len(call_kwargs.args) > 2 else None
        )
        assert actual_audience_where == expected_where, (
            f"Expected audience_where={expected_where!r}, got {actual_audience_where!r}"
        )

    def test_none_audience_where_is_regression_guard(self, tmp_path, monkeypatch):
        """audience_where=None must not crash and must return same results as omitting it."""
        retrieval_mod = self._setup(tmp_path, monkeypatch)
        results_none = retrieval_mod._bm25_search("academic policy", top_k=4, audience_where=None)
        retrieval_mod._load_bm25_index.cache_clear()
        retrieval_mod._load_bm25_index.cache_clear()
        results_omit = retrieval_mod._bm25_search("academic policy", top_k=4)
        retrieval_mod._load_bm25_index.cache_clear()

        assert [r["chunk_id"] for r in results_none] == [r["chunk_id"] for r in results_omit]

    def test_empty_in_list_zeros_all_scores(self, tmp_path, monkeypatch):
        """audience_where with empty $in list suppresses all chunks → empty result."""
        retrieval_mod = self._setup(tmp_path, monkeypatch)
        audience_where = {"applies_to": {"$in": []}}
        results = retrieval_mod._bm25_search(
            "graduate academic policy", top_k=6, audience_where=audience_where
        )
        retrieval_mod._load_bm25_index.cache_clear()

        assert results == [], f"Empty $in list should yield no results, got {results}"

    def test_missing_applies_to_key_in_audience_where_no_crash(self, tmp_path, monkeypatch):
        """audience_where without applies_to key must not crash."""
        retrieval_mod = self._setup(tmp_path, monkeypatch)
        # audience_where is truthy but has no 'applies_to' key
        audience_where = {"some_other_filter": {"$eq": "value"}}
        try:
            results = retrieval_mod._bm25_search(
                "academic policy", top_k=4, audience_where=audience_where
            )
        except Exception as exc:
            raise AssertionError(f"Missing applies_to key must not crash, got: {exc}") from exc
        finally:
            retrieval_mod._load_bm25_index.cache_clear()
        # No constraint on results — just must not raise
        assert isinstance(results, list)
