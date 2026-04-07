"""Tests for BM25 hybrid retrieval functions in src/retrieval.py."""

import json
from unittest.mock import patch


class TestRecipRankFusion:
    """_reciprocal_rank_fusion merges two lists correctly."""

    def setup_method(self):
        from src.retrieval import _reciprocal_rank_fusion
        self.rrf = _reciprocal_rank_fusion

    def test_empty_inputs_return_empty(self):
        assert self.rrf([], [], top_k=4) == []

    def test_dense_only_when_sparse_empty(self):
        chunk = {"chunk_id": "a1", "text": "policy text", "distance": 0.5}
        result = self.rrf([chunk], [], top_k=4)
        assert len(result) == 1
        assert result[0]["chunk_id"] == "a1"

    def test_deduplicates_same_chunk_id(self):
        chunk = {"chunk_id": "a1", "text": "same chunk", "distance": 0.5}
        result = self.rrf([chunk], [dict(chunk, bm25_score=1.0)], top_k=4)
        chunk_ids = [c.get("chunk_id") for c in result]
        assert len(set(chunk_ids)) == len(chunk_ids)

    def test_respects_top_k(self):
        dense = [{"chunk_id": f"d{i}", "text": f"text {i}", "distance": float(i) * 0.1}
                 for i in range(6)]
        sparse = [{"chunk_id": f"s{i}", "text": f"sparse {i}", "bm25_score": float(6 - i)}
                  for i in range(6)]
        result = self.rrf(dense, sparse, top_k=4)
        assert len(result) <= 4

    def test_higher_ranked_items_score_better(self):
        """Items appearing at rank 1 in both lists should outscore items only in one."""
        shared = {"chunk_id": "shared", "text": "shared text", "distance": 0.3}
        dense_only = {"chunk_id": "dense_only", "text": "dense only", "distance": 0.1}
        sparse_only = {"chunk_id": "sparse_only", "text": "sparse only", "bm25_score": 5.0}
        result = self.rrf([shared, dense_only], [shared, sparse_only], top_k=3)
        # "shared" appears rank 1 in both — should be first in merged result
        assert result[0]["chunk_id"] == "shared"

    def test_fallback_key_for_chunks_without_chunk_id(self):
        """Chunks without chunk_id use text[:80] as dedup key."""
        c1 = {"text": "A" * 100, "distance": 0.5}
        c2 = {"text": "B" * 100, "distance": 0.6}
        result = self.rrf([c1, c2], [], top_k=4)
        assert len(result) == 2


class TestBM25Search:
    """_bm25_search gracefully handles missing cache and returns useful results."""

    def test_returns_empty_when_cache_missing(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.retrieval._TEXT_CACHE_PATH", tmp_path / "missing.json")
        from src.retrieval import _bm25_search, _load_bm25_index
        _load_bm25_index.cache_clear()
        result = _bm25_search("academic probation", top_k=4)
        assert result == []

    def test_returns_empty_on_load_error(self, tmp_path, monkeypatch):
        """If _load_bm25_index raises any exception, _bm25_search returns []."""
        from src.retrieval import _bm25_search, _load_bm25_index

        _load_bm25_index.cache_clear()
        # Patch the cache function itself to simulate a failure
        with patch("src.retrieval._load_bm25_index", side_effect=RuntimeError("broken")):
            result = _bm25_search("academic probation", top_k=4)
        assert result == []

    def test_finds_relevant_result(self, tmp_path, monkeypatch):
        """BM25 should rank the matching document first.

        Uses 5+ documents so IDF is non-trivial and BM25 produces non-zero scores.
        BM25Okapi returns all-zero scores for very small corpora where avgdl ≈ dl.
        """
        import src.retrieval as retrieval_mod

        # 5-document corpus so IDF kicks in
        cache = {
            "probation": "academic probation is assigned when cumulative GPA falls below two point zero at UNC Charlotte",
            "suspension": "academic suspension occurs after repeated academic probation semesters at the university",
            "graduation": "graduation requirements include completing one hundred twenty credit hours with passing grades",
            "grading": "grading policy defines letter grades from A through F and their quality point values",
            "withdrawal": "withdrawal procedures allow students to drop courses before the published deadline each term",
        }
        cache_path = tmp_path / "chunks_text_cache.json"
        cache_path.write_text(json.dumps(cache))
        meta_records = [
            {"chunk_id": cid, "source_id": "s", "title": "T",
             "official_url": "", "section": "S", "page_or_anchor": ""}
            for cid in cache
        ]
        meta_path = tmp_path / "chunks_metadata_build.json"
        meta_path.write_text(json.dumps(meta_records))

        monkeypatch.setattr(retrieval_mod, "_TEXT_CACHE_PATH", cache_path)
        monkeypatch.setattr(retrieval_mod, "_META_CACHE_PATH", meta_path)
        retrieval_mod._load_bm25_index.cache_clear()

        results = retrieval_mod._bm25_search("academic probation GPA", top_k=3)
        retrieval_mod._load_bm25_index.cache_clear()

        assert len(results) >= 1
        top_ids = [r["chunk_id"] for r in results]
        # "probation" and "suspension" both mention academic probation;
        # one of them must be ranked first
        assert top_ids[0] in ("probation", "suspension")


class TestHybridRetrieval:
    """retrieve_policy_chunks_hybrid falls back correctly when BM25 unavailable."""

    def test_falls_back_to_dense_when_bm25_empty(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.retrieval._TEXT_CACHE_PATH", tmp_path / "missing.json")
        from src.retrieval import _load_bm25_index
        _load_bm25_index.cache_clear()

        dense_chunks = [{"chunk_id": "c1", "text": "test", "distance": 0.5,
                         "source_title": "T", "source_id": "s",
                         "official_url": "", "section": "S", "page_or_anchor": ""}]

        with patch("src.retrieval.retrieve_policy_chunks") as mock_dense:
            mock_dense.return_value = {"chunks": dense_chunks}
            from src.retrieval import retrieve_policy_chunks_hybrid
            result = retrieve_policy_chunks_hybrid("academic probation", top_k=4)

        assert len(result["chunks"]) == 1
        assert result["chunks"][0]["chunk_id"] == "c1"

    def test_returns_top_k_limit(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.retrieval._TEXT_CACHE_PATH", tmp_path / "missing.json")
        from src.retrieval import _load_bm25_index
        _load_bm25_index.cache_clear()

        many_chunks = [
            {"chunk_id": f"c{i}", "text": f"text {i}", "distance": float(i) * 0.1,
             "source_title": "T", "source_id": "s",
             "official_url": "", "section": "S", "page_or_anchor": ""}
            for i in range(10)
        ]
        with patch("src.retrieval.retrieve_policy_chunks") as mock_dense:
            mock_dense.return_value = {"chunks": many_chunks}
            from src.retrieval import retrieve_policy_chunks_hybrid
            result = retrieve_policy_chunks_hybrid("query", top_k=4)

        # With BM25 unavailable, returns dense[:4]
        assert len(result["chunks"]) <= 4
