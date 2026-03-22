"""Tests for error handling — verify custom exceptions are raised on API failures."""

from unittest.mock import patch, MagicMock

import anthropic
import pytest

from src.exceptions import APIAuthenticationError, APIServiceError
from src.pipeline_helpers import make_tool_selection_call


class TestMakeToolSelectionCallErrors:
    """Verify that specific Anthropic errors become custom exceptions."""

    @patch("src.pipeline_helpers.get_anthropic_client")
    def test_auth_error_raises_api_auth(self, mock_get_client):
        client = MagicMock()
        client.messages.create.side_effect = anthropic.AuthenticationError(
            message="Invalid API key",
            response=MagicMock(status_code=401),
            body={"error": {"message": "Invalid API key"}},
        )
        mock_get_client.return_value = client

        with pytest.raises(APIAuthenticationError, match="API key"):
            make_tool_selection_call("What is GPA?", "system prompt", None)

    @patch("src.pipeline_helpers.get_anthropic_client")
    def test_rate_limit_raises_service_error(self, mock_get_client):
        client = MagicMock()
        client.messages.create.side_effect = anthropic.RateLimitError(
            message="Rate limited",
            response=MagicMock(status_code=429),
            body={"error": {"message": "Rate limited"}},
        )
        mock_get_client.return_value = client

        with pytest.raises(APIServiceError, match="busy"):
            make_tool_selection_call("What is GPA?", "system prompt", None)

    @patch("src.pipeline_helpers.get_anthropic_client")
    def test_connection_error_raises_service_error(self, mock_get_client):
        client = MagicMock()
        client.messages.create.side_effect = anthropic.APIConnectionError(
            request=MagicMock(),
        )
        mock_get_client.return_value = client

        with pytest.raises(APIServiceError, match="Cannot reach"):
            make_tool_selection_call("What is GPA?", "system prompt", None)

    @patch("src.pipeline_helpers.get_anthropic_client")
    def test_status_error_raises_service_error(self, mock_get_client):
        client = MagicMock()
        client.messages.create.side_effect = anthropic.APIStatusError(
            message="Server error",
            response=MagicMock(status_code=500),
            body={"error": {"message": "Server error"}},
        )
        mock_get_client.return_value = client

        with pytest.raises(APIServiceError, match="unavailable"):
            make_tool_selection_call("What is GPA?", "system prompt", None)
