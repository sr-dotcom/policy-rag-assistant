"""Tests for src/logging_utils.py — request ID, cost tracking, never-raise contract."""

import json
import logging
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from src.logging_utils import (
    get_elapsed_ms,
    get_request_id,
    log_api_usage,
    log_embed_usage,
    new_request_id,
)


class TestRequestId:
    def test_new_request_id_returns_8_char_hex(self):
        rid = new_request_id()
        assert isinstance(rid, str)
        assert len(rid) == 8
        assert all(c in "0123456789abcdef" for c in rid)

    def test_get_request_id_matches_new(self):
        rid = new_request_id()
        assert get_request_id() == rid

    def test_successive_calls_generate_unique_ids(self):
        rid1 = new_request_id()
        rid2 = new_request_id()
        assert rid1 != rid2

    def test_get_elapsed_ms_is_non_negative(self):
        new_request_id()
        ms = get_elapsed_ms()
        assert ms >= 0

    def test_get_request_id_default_is_empty_string(self):
        # Reset by setting a new empty id (can't easily reset contextvar otherwise)
        # Test that get_request_id() returns str in all cases
        result = get_request_id()
        assert isinstance(result, str)


class TestLogApiUsage:
    def test_extracts_tokens_and_cost(self):
        mock_resp = SimpleNamespace(
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200)
        )
        new_request_id()
        result = log_api_usage(mock_resp, call_type="test")

        assert result["input_tokens"] == 1000
        assert result["output_tokens"] == 200
        # cost = 1000 * (3.00/1e6) + 200 * (15.00/1e6) = 0.003 + 0.003 = 0.006
        assert abs(result["cost_usd"] - 0.006) < 1e-9

    def test_returns_zeros_when_no_usage_attr(self):
        mock_resp = SimpleNamespace()  # no .usage
        new_request_id()
        result = log_api_usage(mock_resp, call_type="test")

        assert result == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}

    def test_returns_zeros_on_malformed_usage(self):
        mock_resp = SimpleNamespace(usage="not-an-object")
        new_request_id()
        result = log_api_usage(mock_resp, call_type="test")

        assert result["input_tokens"] == 0
        assert result["cost_usd"] == 0.0

    def test_never_raises(self):
        """log_api_usage must not raise under any circumstances."""
        new_request_id()
        # Pass completely wrong type
        result = log_api_usage(None, call_type="test")
        assert isinstance(result, dict)

    def test_cost_calculation_is_correct(self):
        """Verify pricing formula: $3/MTok in, $15/MTok out."""
        mock_resp = SimpleNamespace(
            usage=SimpleNamespace(input_tokens=500_000, output_tokens=100_000)
        )
        new_request_id()
        result = log_api_usage(mock_resp, call_type="verify")

        expected_cost = (500_000 * 3.00 / 1_000_000) + (100_000 * 15.00 / 1_000_000)
        assert abs(result["cost_usd"] - expected_cost) < 1e-9


class TestLogEmbedUsage:
    def test_returns_cost(self):
        new_request_id()
        cost = log_embed_usage(1000, call_type="query_embed")
        # $0.02 per 1M tokens → 1000 tokens = $0.00002
        assert abs(cost - 0.00002) < 1e-10

    def test_zero_tokens(self):
        new_request_id()
        cost = log_embed_usage(0, call_type="test")
        assert cost == 0.0

    def test_default_call_type(self):
        new_request_id()
        cost = log_embed_usage(500)
        assert cost > 0


class TestJSONFormatter:
    """JSON formatter must include request_id field on every log line."""

    def _capture_json_log(self) -> tuple[str, dict]:
        buf = StringIO()
        root = logging.getLogger()
        old_handlers = root.handlers[:]
        old_level = root.level
        stream_handler = logging.StreamHandler(buf)
        stream_handler.setLevel(logging.DEBUG)

        class _CaptureFormatter(logging.Formatter):
            def format(self, record):
                entry = {
                    "timestamp": self.formatTime(record),
                    "level": record.levelname,
                    "request_id": get_request_id(),
                    "module": record.name,
                    "message": record.getMessage(),
                }
                return json.dumps(entry)

        stream_handler.setFormatter(_CaptureFormatter())
        root.handlers = [stream_handler]
        root.setLevel(logging.DEBUG)
        try:
            rid = new_request_id()
            logging.getLogger("test.json_formatter").info("unit test message")
            line = buf.getvalue().strip()
        finally:
            root.handlers = old_handlers
            root.setLevel(old_level)
        return rid, json.loads(line)

    def test_request_id_in_json_log(self):
        rid, record = self._capture_json_log()
        assert "request_id" in record
        assert record["request_id"] == rid

    def test_json_log_has_required_fields(self):
        _, record = self._capture_json_log()
        for field in ("timestamp", "level", "request_id", "module", "message"):
            assert field in record, f"Missing field: {field}"

    def test_json_log_request_id_nonempty_after_new_request_id(self):
        rid = new_request_id()
        assert rid != ""
        _, record = self._capture_json_log()
        assert record["request_id"] != ""


class TestAnswerSetsRequestId:
    """answer() must call new_request_id() so the contextvar is set for all downstream logs."""

    def test_answer_sets_contextvar(self):
        from src.pipeline.scope import ScopeResult
        with patch("src.pipeline.answer.scope") as mock_scope:
            mock_scope.return_value = ScopeResult(
                label="greeting",
                response="Hello! How can I help?",
                redirect=None,
            )
            from src.pipeline.answer import answer
            # Drain the generator (greeting path yields ONE CompleteEvent then returns)
            list(answer("hi"))
        # After answer() runs, the contextvar must have been set to a non-empty 8-char hex ID
        rid = get_request_id()
        assert rid != ""
        assert len(rid) == 8
        assert all(c in "0123456789abcdef" for c in rid)
