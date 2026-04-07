"""Tests for BoundedEmbeddingCache, generate_follow_up_suggestions, and _retrieve_upload_chunks."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.answer_pipeline import _retrieve_upload_chunks, generate_follow_up_suggestions
from src.bounded_cache import BoundedEmbeddingCache
from src.constants import MAX_SUGGESTION_CHARS, UPLOAD_DISTANCE_THRESHOLD

# ---------------------------------------------------------------------------
# BoundedEmbeddingCache tests
# ---------------------------------------------------------------------------


class TestBoundedCacheEviction:

    def test_bounded_cache_eviction(self):
        """Inserting a 4th item into a max_size=3 cache evicts the oldest."""
        cache = BoundedEmbeddingCache(max_size=3)
        cache["a"] = 1
        cache["b"] = 2
        cache["c"] = 3
        cache["d"] = 4

        assert "a" not in cache
        assert len(cache) == 3
        assert "d" in cache

    def test_bounded_cache_overwrite_moves_to_end(self):
        """Overwriting an existing key refreshes it; the next eviction skips it."""
        cache = BoundedEmbeddingCache(max_size=3)
        cache["a"] = 1
        cache["b"] = 2
        cache["c"] = 3

        # Overwrite "a" — moves it to the end of the order
        cache["a"] = 999

        # Insert "d" — should evict "b" (now the oldest), not "a"
        cache["d"] = 4

        assert "a" in cache
        assert cache["a"] == 999
        assert "b" not in cache
        assert "d" in cache
        assert len(cache) == 3

    def test_bounded_cache_is_dict_compatible(self):
        """BoundedEmbeddingCache is an OrderedDict subclass and supports dict interface."""
        cache = BoundedEmbeddingCache(max_size=10)

        assert isinstance(cache, dict)

        cache["key"] = [1.0, 2.0]
        assert cache["key"] == [1.0, 2.0]
        assert "key" in cache


# ---------------------------------------------------------------------------
# generate_follow_up_suggestions tests
# ---------------------------------------------------------------------------


class TestFollowUpSuggestions:

    def test_suggestions_happy_path(self):
        """Normal response returns parsed suggestions list."""
        mock_response = SimpleNamespace(
            content=[SimpleNamespace(
                type="text",
                text='["What about GPA?", "Grade replacement?"]',
            )]
        )
        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_response

        with patch("src.answer_pipeline.get_anthropic_client", return_value=mock_client):
            result = generate_follow_up_suggestions(
                "What is probation?", "Probation means..."
            )

        assert result == ["What about GPA?", "Grade replacement?"]

    def test_suggestions_api_error_returns_empty(self):
        """API errors are swallowed; returns [] per never-raise contract."""
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = Exception("API down")

        with patch("src.answer_pipeline.get_anthropic_client", return_value=mock_client):
            result = generate_follow_up_suggestions("test", "test")

        assert result == []

    def test_suggestions_filters_long_strings(self):
        """Suggestions exceeding MAX_SUGGESTION_CHARS are filtered out."""
        long_string = "x" * 150
        mock_response = SimpleNamespace(
            content=[SimpleNamespace(
                type="text",
                text=f'["short", "{long_string}"]',
            )]
        )
        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_response

        with patch("src.answer_pipeline.get_anthropic_client", return_value=mock_client):
            result = generate_follow_up_suggestions("q", "a")

        assert result == ["short"]
        # Confirm our long string actually exceeds the limit
        assert len(long_string) > MAX_SUGGESTION_CHARS


# ---------------------------------------------------------------------------
# _retrieve_upload_chunks tests
# ---------------------------------------------------------------------------


class TestRetrieveUploadChunks:

    def test_retrieve_upload_chunks_happy_path(self):
        """Chunks beyond UPLOAD_DISTANCE_THRESHOLD are filtered; kept chunks are tagged."""
        chunks_from_retrieval = [
            {"text": "chunk A", "distance": 0.5, "section": "s1", "page_or_anchor": "p1"},
            {"text": "chunk B", "distance": 0.8, "section": "s2", "page_or_anchor": "p2"},
            {"text": "chunk C", "distance": 1.6, "section": "s3", "page_or_anchor": "p3"},
        ]
        mock_collection = MagicMock()
        mock_collection.count.return_value = 3

        with patch(
            "src.answer_pipeline.retrieve_policy_chunks",
            return_value={"chunks": chunks_from_retrieval},
        ):
            result = _retrieve_upload_chunks("query", mock_collection, "file.pdf")

        # Only chunks with distance <= UPLOAD_DISTANCE_THRESHOLD (1.5) kept
        assert len(result) == 2
        assert all(c["distance"] <= UPLOAD_DISTANCE_THRESHOLD for c in result)
        # chunk C (distance 1.6) must be filtered out
        assert all(c["text"] != "chunk C" for c in result)
        # Verify tagging
        for c in result:
            assert c["source_type"] == "user_upload"
            assert c["source_title"] == "User Upload"
            assert c["official_url"] == ""
            assert c["filename"] == "file.pdf"

    def test_retrieve_upload_chunks_none_collection(self):
        """Passing None as upload_collection returns [] immediately."""
        result = _retrieve_upload_chunks("query", None, "file.pdf")
        assert result == []


# ---------------------------------------------------------------------------
# Exception hierarchy tests
# ---------------------------------------------------------------------------


class TestExceptionHierarchy:

    def test_embedding_error_is_subclass(self):
        """EmbeddingError must be a subclass of PolicyAssistantError."""
        from src.exceptions import EmbeddingError, PolicyAssistantError

        assert issubclass(EmbeddingError, PolicyAssistantError) is True


# ---------------------------------------------------------------------------
# Embedding error propagation from retrieval.py
# ---------------------------------------------------------------------------

import openai

from src.exceptions import EmbeddingError


class TestEmbeddingErrorInRetrieval:

    def _make_collection_mock(self):
        """Return a MagicMock collection whose count() returns 5."""
        col = MagicMock()
        col.count.return_value = 5
        return col

    def test_embedding_error_in_retrieval_auth(self):
        """AuthenticationError from OpenAI is wrapped in EmbeddingError."""
        from src.retrieval import retrieve_policy_chunks

        mock_client = MagicMock()
        mock_client.embeddings.create.side_effect = openai.AuthenticationError(
            message="bad key",
            response=MagicMock(status_code=401),
            body={},
        )

        with patch("src.retrieval.get_openai_client", return_value=mock_client):
            with pytest.raises(EmbeddingError) as exc:
                retrieve_policy_chunks(
                    "test query",
                    collection=self._make_collection_mock(),
                    embedding_cache=None,
                )
        assert "authentication" in str(exc.value).lower()

    def test_embedding_error_in_retrieval_connection(self):
        """APIConnectionError from OpenAI is wrapped in EmbeddingError."""
        from src.retrieval import retrieve_policy_chunks

        mock_client = MagicMock()
        mock_client.embeddings.create.side_effect = openai.APIConnectionError(
            request=MagicMock(),
        )

        with patch("src.retrieval.get_openai_client", return_value=mock_client):
            with pytest.raises(EmbeddingError) as exc:
                retrieve_policy_chunks(
                    "test query",
                    collection=self._make_collection_mock(),
                    embedding_cache=None,
                )
        assert "connection" in str(exc.value).lower()

    def test_embedding_error_in_retrieval_status(self):
        """APIStatusError from OpenAI is wrapped in EmbeddingError."""
        from src.retrieval import retrieve_policy_chunks

        mock_client = MagicMock()
        mock_client.embeddings.create.side_effect = openai.APIStatusError(
            message="err",
            response=MagicMock(status_code=500),
            body={},
        )

        with patch("src.retrieval.get_openai_client", return_value=mock_client):
            with pytest.raises(EmbeddingError) as exc:
                retrieve_policy_chunks(
                    "test query",
                    collection=self._make_collection_mock(),
                    embedding_cache=None,
                )
        assert "500" in str(exc.value)


# ---------------------------------------------------------------------------
# _retrieve_upload_chunks distance filtering
# ---------------------------------------------------------------------------


class TestRetrieveUploadChunksDistanceFilter:

    def test_retrieve_upload_chunks_filters_by_distance(self):
        """All returned chunks have distance <= UPLOAD_DISTANCE_THRESHOLD and source_type set."""
        chunks_from_retrieval = [
            {"text": "close", "distance": 0.3, "section": "s1", "page_or_anchor": "p1"},
            {"text": "medium", "distance": 0.5, "section": "s2", "page_or_anchor": "p2"},
            {"text": "near threshold", "distance": 0.95, "section": "s3", "page_or_anchor": "p3"},
        ]
        mock_collection = MagicMock()
        mock_collection.count.return_value = 3

        with patch(
            "src.answer_pipeline.retrieve_policy_chunks",
            return_value={"chunks": chunks_from_retrieval},
        ):
            result = _retrieve_upload_chunks("query", mock_collection, "file.pdf")

        assert len(result) > 0
        assert all(c["distance"] <= UPLOAD_DISTANCE_THRESHOLD for c in result)
        assert all(c["source_type"] == "user_upload" for c in result)


# ---------------------------------------------------------------------------
# Chroma path constant
# ---------------------------------------------------------------------------

class TestChromaPersistDir:

    def test_chroma_persist_dir_default(self):
        """CHROMA_PERSIST_DIR defaults to 'index/chroma/' when env var is not set."""
        from src.constants import CHROMA_PERSIST_DIR
        assert isinstance(CHROMA_PERSIST_DIR, str)
        assert CHROMA_PERSIST_DIR == "index/chroma/"
