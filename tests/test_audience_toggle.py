"""Unit tests for audience filter threading through the pipeline.

Covers:
- _audience_to_where() helper in api.main
- retrieve_chunks_for_query() forwarding audience_where to Chroma
- answer_question() single-arg contract preservation
- QueryRequest validation for the audience field
"""

from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from api.main import _audience_to_where
from api.models import QueryRequest
from src.answer_pipeline import answer_question
from src.pipeline_helpers import retrieve_chunks_for_query


# ---------------------------------------------------------------------------
# _audience_to_where
# ---------------------------------------------------------------------------

class TestAudienceToWhere:

    def test_audience_to_where_undergraduate(self):
        result = _audience_to_where("undergraduate")
        assert result == {"applies_to": {"$in": ["undergraduate", "both"]}}

    def test_audience_to_where_graduate(self):
        result = _audience_to_where("graduate")
        assert result == {"applies_to": {"$in": ["graduate", "both"]}}

    def test_audience_to_where_none(self):
        result = _audience_to_where(None)
        assert result is None


# ---------------------------------------------------------------------------
# retrieve_chunks_for_query — audience_where forwarding
# ---------------------------------------------------------------------------

class TestRetrieveChunksAudienceForwarding:

    @patch("src.pipeline_helpers.retrieve_policy_chunks_hybrid")
    def test_retrieve_chunks_forwards_audience_where(self, mock_hybrid):
        """When audience_where is set, it must be passed as where= to hybrid retrieval."""
        mock_hybrid.return_value = {"chunks": []}
        audience_where = {"applies_to": {"$in": ["undergraduate", "both"]}}

        retrieve_chunks_for_query(
            retrieval_query="transfer credit policy",
            mode="official",
            top_k_override=None,
            tool_input_top_k=6,
            collection=MagicMock(),
            embedding_cache=None,
            upload_collection=None,
            upload_filename="",
            retrieve_upload_fn=MagicMock(),
            audience_where=audience_where,
        )

        call_kwargs = mock_hybrid.call_args.kwargs
        assert call_kwargs.get("where") == audience_where

    @patch("src.pipeline_helpers.retrieve_policy_chunks_hybrid")
    def test_retrieve_chunks_none_audience_skips_where(self, mock_hybrid):
        """When audience_where is None, no where= kwarg should be passed to hybrid retrieval."""
        mock_hybrid.return_value = {"chunks": []}

        retrieve_chunks_for_query(
            retrieval_query="graduation requirements",
            mode="official",
            top_k_override=None,
            tool_input_top_k=6,
            collection=MagicMock(),
            embedding_cache=None,
            upload_collection=None,
            upload_filename="",
            retrieve_upload_fn=MagicMock(),
            audience_where=None,
        )

        call_kwargs = mock_hybrid.call_args.kwargs
        assert "where" not in call_kwargs


# ---------------------------------------------------------------------------
# answer_question — single-arg contract
# ---------------------------------------------------------------------------

class TestAnswerQuestionContract:

    @patch("src.answer_pipeline.run_pipeline")
    def test_answer_question_single_arg_contract(self, mock_run_pipeline):
        """answer_question() must accept a single positional arg and return the answer string."""
        mock_run_pipeline.return_value = {"answer": "test answer"}

        result = answer_question("test question")

        assert result == "test answer"
        mock_run_pipeline.assert_called_once_with("test question")


# ---------------------------------------------------------------------------
# QueryRequest — audience field validation
# ---------------------------------------------------------------------------

class TestQueryRequestAudienceValidation:

    def test_audience_undergraduate_valid(self):
        req = QueryRequest(question="test", audience="undergraduate")
        assert req.audience == "undergraduate"

    def test_audience_graduate_valid(self):
        req = QueryRequest(question="test", audience="graduate")
        assert req.audience == "graduate"

    def test_audience_none_valid(self):
        req = QueryRequest(question="test", audience=None)
        assert req.audience is None

    def test_audience_default_none(self):
        req = QueryRequest(question="test")
        assert req.audience is None

    def test_audience_invalid_raises(self):
        with pytest.raises(ValidationError):
            QueryRequest(question="test", audience="invalid")
