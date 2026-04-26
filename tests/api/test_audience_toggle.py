"""Unit tests for audience filter threading through the pipeline.

Covers:
- _audience_to_where() helper in api.main
- QueryRequest validation for the audience field
"""

import pytest
from pydantic import ValidationError

from api.main import _audience_to_where
from api.models import QueryRequest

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
