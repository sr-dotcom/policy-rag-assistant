"""Tests for generate_follow_up_suggestions and _retrieve_upload_chunks."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.constants import MAX_SUGGESTION_CHARS, UPLOAD_DISTANCE_THRESHOLD
from src.context_builder import _retrieve_upload_chunks
from src.pipeline.generate import generate_follow_up_suggestions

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

        with patch("src.pipeline.generate.get_anthropic_client", return_value=mock_client):
            result = generate_follow_up_suggestions(
                "What is probation?", "Probation means..."
            )

        assert result == ["What about GPA?", "Grade replacement?"]

    def test_suggestions_api_error_returns_empty(self):
        """API errors are swallowed; returns [] per never-raise contract."""
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = Exception("API down")

        with patch("src.pipeline.generate.get_anthropic_client", return_value=mock_client):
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

        with patch("src.pipeline.generate.get_anthropic_client", return_value=mock_client):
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
            "src.context_builder.retrieve_policy_chunks",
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

    @pytest.mark.parametrize("search", ["official", "upload"])
    @patch("src.retrieval.time.sleep")
    def test_embedding_error_when_the_quota_is_used_up(self, _sleep, search):
        """OpenAI answers with RateLimitError on every try."""
        from src.retrieval import retrieve_policy_chunks

        mock_client = MagicMock()
        mock_client.embeddings.create.side_effect = openai.RateLimitError(
            message="quota",
            response=MagicMock(status_code=429),
            body={},
        )
        collection = self._make_collection_mock()

        with patch("src.retrieval.get_openai_client", return_value=mock_client), pytest.raises(EmbeddingError):
            if search == "official":
                retrieve_policy_chunks("test query", collection=collection)
            else:
                _retrieve_upload_chunks("test query", collection, "policy.pdf")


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
            "src.context_builder.retrieve_policy_chunks",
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
