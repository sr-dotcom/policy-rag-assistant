"""Tests for the FastAPI backend (api/main.py).

answer() is mocked, except for off-topic questions, which end before any API call.
Zero live API calls.
The FastAPI TestClient runs the full ASGI stack in-process, including
middleware and exception handlers.
"""

from __future__ import annotations

import json
import re
import sys
import weakref
from datetime import UTC, date
from pathlib import Path
from unittest.mock import MagicMock, patch

import openai
import pymupdf
import pytest
from fastapi.testclient import TestClient

from api.main import _paid_today, _rate_limit_state, app
from api.sessions import UploadSessionManager
from src.constants import MAX_UPLOAD_CHUNKS
from src.pdf_utils import (
    UploadIndex,
    build_upload_collection,
    chunk_pdf_pages,
    extract_text_by_page,
    validate_uncc_upload,
)
from src.pipeline.emit import CompleteEvent, DoneEvent, ErrorEvent, MetaEvent, TokenEvent
from src.pipeline.scope import REDIRECT_CATALOG

# ---------------------------------------------------------------------------
# Helpers — canonical pipeline event sequences
# ---------------------------------------------------------------------------


def _greeting_events():
    return iter([CompleteEvent(
        answer="Hello! How can I help you with UNC Charlotte academic policies?",
        citations=[],
        tool_calls=[],
        redirect=None,
        response_type="greeting",
    )])


def _refusal_events():
    return iter([CompleteEvent(
        answer="This assistant covers academic policies only.",
        citations=[],
        tool_calls=[],
        redirect=None,
        response_type="refusal",
    )])


def _answer_events():
    return iter([CompleteEvent(
        answer="Students on academic probation must maintain a cumulative GPA of 2.0.",
        citations=[
            {
                "source_title": "Academic Standing Policy",
                "section": "Probation",
                "page_or_anchor": "3",
            }
        ],
        tool_calls=[],
        redirect=None,
        response_type="answer",
        retrieval_meta={
            "retrieval_query": "academic probation GPA",
            "chunk_count": 2,
            "chunk_distances": [0.42, 0.58],
            "sources_used": ["Academic Standing Policy"],
            "model": "claude-sonnet-4-6",
            "embedding_model": "text-embedding-3-small",
        },
        suggestions=["What GPA removes probation?"],
    )])


def _stream_events():
    """MetaEvent + TokenEvents + DoneEvent for streaming tests.

    The producer calls .to_dict() on each object before enqueuing,
    so the SSE consumer receives plain dicts as before.
    """
    return iter([
        MetaEvent(
            citations=[
                {
                    "source_title": "Academic Standing Policy",
                    "section": "Probation",
                    "page_or_anchor": "3",
                }
            ],
            retrieval_meta={
                "retrieval_query": "academic probation GPA",
                "chunk_count": 2,
                "chunk_distances": [0.42, 0.58],
                "sources_used": ["Academic Standing Policy"],
                "model": "claude-sonnet-4-6",
                "embedding_model": "text-embedding-3-small",
            },
            tool_calls=[],
            response_type="answer",
            redirect=None,
            retrieval_explanation={"confidence_tier": "high"},
        ),
        TokenEvent(text="Students "),
        TokenEvent(text="on probation "),
        DoneEvent(
            full_answer="Students on probation must maintain a 2.0 GPA.",
            response_type="answer",
            citations=[
                {
                    "source_title": "Academic Standing Policy",
                    "section": "Probation",
                    "page_or_anchor": "3",
                }
            ],
            suggestions=["What removes probation?"],
        ),
    ])


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _clear_rate_limit_state():
    """Reset the module-level counters before every test."""
    _rate_limit_state.clear()
    _paid_today.clear()
    yield
    _rate_limit_state.clear()
    _paid_today.clear()


# ---------------------------------------------------------------------------
# 1. Health check
# ---------------------------------------------------------------------------


def test_health_returns_200():
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ("ok", "degraded")
    assert "index_chunks" in data
    assert "model" in data
    assert "uptime_s" in data
    assert isinstance(data["uptime_s"], float)


# ---------------------------------------------------------------------------
# 2. Sync query — greeting shape
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_query_greeting_returns_correct_shape(mock_answer):
    mock_answer.return_value = _greeting_events()

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={"question": "Hello there"},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["response_type"] == "greeting"
    assert isinstance(data["answer"], str)
    assert data["citations"] == []
    assert data["suggestions"] == []
    mock_answer.assert_called_once()


# ---------------------------------------------------------------------------
# 3. Sync query — refusal shape
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_query_refusal_returns_refusal_type(mock_answer):
    mock_answer.return_value = _refusal_events()

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={"question": "What is my financial aid refund?"},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["response_type"] == "refusal"
    assert data["citations"] == []
    mock_answer.assert_called_once()


# ---------------------------------------------------------------------------
# 4. SSE streaming — event sequence
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_query_stream_delivers_sse_events(mock_answer):
    mock_answer.return_value = _stream_events()

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query/stream",
            json={"question": "What is academic probation?"},
        )

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]

    # Parse raw SSE lines
    raw = response.text
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip().startswith("data:")]
    assert len(lines) >= 1, "Expected at least one data: line"

    events = [json.loads(ln[len("data:"):].strip()) for ln in lines]
    event_types = [e.get("type") for e in events]

    # meta arrives before tokens, done terminates
    assert "meta" in event_types
    assert "done" in event_types or "complete" in event_types

    # Tokens must be between meta and done
    if "token" in event_types:
        meta_idx = event_types.index("meta")
        token_idx = event_types.index("token")
        done_idx = next(
            i for i, t in enumerate(event_types) if t in ("done", "complete")
        )
        assert meta_idx < token_idx < done_idx

    mock_answer.assert_called_once()


# ---------------------------------------------------------------------------
# 5. Rate limit — 429 after 30 rapid requests
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_rate_limit_triggers_429(mock_answer):
    # Fresh iterator per call so the 30-request loop doesn't exhaust a shared one
    mock_answer.side_effect = lambda **kwargs: _greeting_events()

    with TestClient(app, raise_server_exceptions=True) as client:
        statuses = []
        for _ in range(31):
            r = client.post(
                "/api/query",
                json={"question": "Hello"},
            )
            statuses.append(r.status_code)

    success_count = statuses.count(200)
    too_many_count = statuses.count(429)

    assert success_count == 30, f"Expected 30 successes, got {success_count}"
    assert too_many_count >= 1, f"Expected at least one 429, got {too_many_count}"
    assert statuses[-1] == 429


# ---------------------------------------------------------------------------
# 6. Oversized question — 422
# ---------------------------------------------------------------------------


def test_oversized_question_returns_422():
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={"question": "x" * 5001},  # MAX_QUESTION_CHARS = 500
        )

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# 7. Invalid mode — 422
# ---------------------------------------------------------------------------


def test_invalid_mode_returns_422():
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={"question": "What is the GPA requirement?", "mode": "invalid_mode"},
        )

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# 8. Empty question — 422 (min_length=1)
# ---------------------------------------------------------------------------


def test_empty_question_returns_422():
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={"question": ""},
        )

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# 9. Answer response — full shape validation
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_query_answer_returns_full_shape(mock_answer):
    mock_answer.return_value = _answer_events()

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={"question": "What is academic probation?"},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["response_type"] == "answer"
    assert len(data["citations"]) == 1
    assert data["citations"][0]["source_title"] == "Academic Standing Policy"
    assert isinstance(data["suggestions"], list)
    # retrieval_meta should be present for answers with retrieval
    assert data["retrieval_meta"] is not None
    assert data["retrieval_meta"]["chunk_count"] == 2


# ---------------------------------------------------------------------------
# 10. Upload session routing — sync query
# ---------------------------------------------------------------------------


def test_query_upload_mode_missing_session_id_returns_400():
    """mode='upload' with no upload_session_id → 400."""
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={"question": "Summarise this document", "mode": "upload"},
        )

    assert response.status_code == 400
    data = response.json()
    assert "error" in data
    assert "upload_session_id" in data["error"]


def test_query_upload_mode_bad_session_id_returns_404():
    """mode='upload' with unknown upload_session_id → 404."""
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={
                "question": "Summarise this document",
                "mode": "upload",
                "upload_session_id": "nonexistent_session",
            },
        )

    assert response.status_code == 404
    data = response.json()
    assert "error" in data
    assert "expired" in data["error"].lower() or "not found" in data["error"].lower()


@patch("api.main.answer")
def test_query_upload_mode_valid_session_calls_agent(mock_answer):
    """mode='upload' with a valid session → answer() called with upload_collection."""
    from api.sessions import session_manager

    mock_answer.return_value = _answer_events()

    fake_collection = MagicMock(name="fake_upload_collection")
    session_manager.store(
        session_id="test1234",
        collection=fake_collection,
        filename="test_policy.pdf",
        page_count=5,
        chunk_count=10,
    )

    try:
        with TestClient(app, raise_server_exceptions=True) as client:
            response = client.post(
                "/api/query",
                json={
                    "question": "What does this PDF say?",
                    "mode": "upload",
                    "upload_session_id": "test1234",
                },
            )

        assert response.status_code == 200
        mock_answer.assert_called_once()
        call_kwargs = mock_answer.call_args.kwargs
        assert call_kwargs["upload_collection"] is fake_collection
        assert call_kwargs["upload_filename"] == "test_policy.pdf"
        assert call_kwargs["mode"] == "upload"
        # Official collection should be None when mode='upload'
        assert call_kwargs["collection"] is None
    finally:
        with session_manager._lock:
            session_manager._store.pop("test1234", None)


# ---------------------------------------------------------------------------
# 11. Upload session routing — streaming endpoint
# ---------------------------------------------------------------------------


def test_query_stream_upload_mode_missing_session_id_returns_400():
    """Streaming: mode='upload' with no upload_session_id → 400."""
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query/stream",
            json={"question": "Summarise this document", "mode": "upload"},
        )

    assert response.status_code == 400
    data = response.json()
    assert "error" in data


def test_query_stream_upload_mode_bad_session_id_returns_404():
    """Streaming: mode='upload' with unknown session_id → 404."""
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query/stream",
            json={
                "question": "Summarise this document",
                "mode": "upload",
                "upload_session_id": "totally_fake_id",
            },
        )

    assert response.status_code == 404
    data = response.json()
    assert "error" in data


@patch("api.main.answer")
def test_query_stream_upload_mode_valid_session_calls_agent(mock_answer):
    """Streaming: mode='upload' with valid session → answer() called with upload_collection."""
    from api.sessions import session_manager

    mock_answer.return_value = _stream_events()

    fake_collection = MagicMock(name="fake_stream_collection")
    session_manager.store(
        session_id="stream56",
        collection=fake_collection,
        filename="stream_policy.pdf",
        page_count=3,
        chunk_count=6,
    )

    try:
        with TestClient(app, raise_server_exceptions=True) as client:
            response = client.post(
                "/api/query/stream",
                json={
                    "question": "What does this say?",
                    "mode": "upload",
                    "upload_session_id": "stream56",
                },
            )

        assert response.status_code == 200
        mock_answer.assert_called_once()
        call_kwargs = mock_answer.call_args.kwargs
        assert call_kwargs["upload_collection"] is fake_collection
        assert call_kwargs["upload_filename"] == "stream_policy.pdf"
        assert call_kwargs["mode"] == "upload"
        assert call_kwargs["collection"] is None
    finally:
        with session_manager._lock:
            session_manager._store.pop("stream56", None)


# ---------------------------------------------------------------------------
# 12. Feedback endpoint
# ---------------------------------------------------------------------------


@pytest.fixture()
def _isolated_feedback_file(tmp_path, monkeypatch):
    """Redirect feedback writes to a temp directory for test isolation."""
    import api.main as main_mod
    fake_logs = tmp_path / "logs"
    fake_logs.mkdir()
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)
    return fake_file


def test_feedback_positive_returns_200(monkeypatch, tmp_path):
    """POST /api/feedback with valid positive signal → 200 {status: recorded}."""
    import api.main as main_mod
    fake_logs = tmp_path / "logs"
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/feedback",
            json={"request_id": "abc123", "signal": "positive"},
        )

    assert response.status_code == 200
    assert response.json() == {"status": "recorded"}


def test_feedback_negative_writes_jsonl(monkeypatch, tmp_path):
    """POST /api/feedback writes a valid JSON line to feedback.jsonl."""
    import api.main as main_mod
    fake_logs = tmp_path / "logs"
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    with TestClient(app, raise_server_exceptions=True) as client:
        client.post(
            "/api/feedback",
            json={"session_id": "sess_abc", "request_id": "req_001", "signal": "negative"},
        )

    assert fake_file.exists()
    lines = fake_file.read_text().strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["signal"] == "negative"
    assert entry["rid"] == "req_001"
    assert entry["session_id"] == "sess_abc"
    assert "ts" in entry


def test_feedback_optional_session_id(monkeypatch, tmp_path):
    """session_id is optional — omitting it writes null in the record."""
    import api.main as main_mod
    fake_logs = tmp_path / "logs"
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    with TestClient(app, raise_server_exceptions=True) as client:
        client.post(
            "/api/feedback",
            json={"request_id": "no_session", "signal": "positive"},
        )

    entry = json.loads(fake_file.read_text().strip())
    assert entry["session_id"] is None


def test_feedback_invalid_signal_returns_422(monkeypatch, tmp_path):
    """signal must be 'positive' or 'negative' — anything else → 422."""
    import api.main as main_mod
    fake_logs = tmp_path / "logs"
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/feedback",
            json={"request_id": "abc", "signal": "thumbs_sideways"},
        )

    assert response.status_code == 422


def test_feedback_missing_request_id_returns_422():
    """request_id is required — omitting it → 422."""
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/feedback",
            json={"signal": "positive"},
        )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# 13. Analytics endpoint
# ---------------------------------------------------------------------------


def test_analytics_empty_returns_zeros(monkeypatch, tmp_path):
    """GET /api/analytics with no feedback file → all zeros, positive_rate null."""
    import api.main as main_mod
    fake_logs = tmp_path / "logs"
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.get("/api/analytics")

    assert response.status_code == 200
    data = response.json()
    assert data["total_feedback"] == 0
    assert data["positive"] == 0
    assert data["negative"] == 0
    assert data["positive_rate"] is None
    assert data["period_days"] == 7


def test_analytics_counts_recent_entries(monkeypatch, tmp_path):
    """GET /api/analytics counts entries within the 7-day window."""
    from datetime import datetime, timedelta

    import api.main as main_mod

    fake_logs = tmp_path / "logs"
    fake_logs.mkdir()
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    # Write 2 positive + 1 negative within window, 1 old entry outside
    now = datetime.now(UTC)
    entries = [
        {"ts": now.isoformat(), "session_id": None, "rid": "r1", "signal": "positive"},
        {"ts": now.isoformat(), "session_id": None, "rid": "r2", "signal": "positive"},
        {"ts": now.isoformat(), "session_id": None, "rid": "r3", "signal": "negative"},
        {"ts": (now - timedelta(days=8)).isoformat(), "session_id": None, "rid": "r4", "signal": "positive"},
    ]
    fake_file.write_text("\n".join(json.dumps(e) for e in entries) + "\n")

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.get("/api/analytics")

    assert response.status_code == 200
    data = response.json()
    assert data["total_feedback"] == 3
    assert data["positive"] == 2
    assert data["negative"] == 1
    assert data["positive_rate"] == round(2 / 3, 4)


def test_analytics_skips_malformed_lines(monkeypatch, tmp_path):
    """Malformed JSON lines in feedback.jsonl are silently skipped."""
    from datetime import datetime

    import api.main as main_mod

    fake_logs = tmp_path / "logs"
    fake_logs.mkdir()
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    now = datetime.now(UTC).isoformat()
    fake_file.write_text(
        f'{{"ts": "{now}", "session_id": null, "rid": "ok1", "signal": "positive"}}\n'
        'not valid json\n'
        f'{{"ts": "{now}", "session_id": null, "rid": "ok2", "signal": "negative"}}\n'
    )

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.get("/api/analytics")

    data = response.json()
    assert data["total_feedback"] == 2
    assert data["positive"] == 1
    assert data["negative"] == 1


# ---------------------------------------------------------------------------
# 14. Upload endpoint — invalid file rejected (T05 required test)
# ---------------------------------------------------------------------------


def test_upload_invalid_file_rejected(monkeypatch):
    """POST /api/upload with non-PDF bytes whose UNCC validation fails → 400."""
    import api.main as main_mod

    # Simulate the validator rejecting the upload
    monkeypatch.setattr(
        main_mod,
        "validate_uncc_upload",
        lambda _bytes: (False, "Not a valid UNC Charlotte policy document."),
    )

    fake_pdf_bytes = b"%PDF-1.4 fake content that passes size but fails validation"

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/upload",
            files={"file": ("test.pdf", fake_pdf_bytes, "application/pdf")},
        )

    assert response.status_code == 400
    data = response.json()
    assert "detail" in data
    assert "UNC Charlotte" in data["detail"] or len(data["detail"]) > 0


# ---------------------------------------------------------------------------
# 15. Upload session routing — session not found returns 404 (T05 required test)
# ---------------------------------------------------------------------------


def test_upload_session_not_found():
    """Query with mode='upload' and an unknown session_id → 404 with error message."""
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={
                "question": "What does this document say?",
                "mode": "upload",
                "upload_session_id": "does_not_exist_xyz",
            },
        )

    assert response.status_code == 404
    data = response.json()
    assert "error" in data
    assert "expired" in data["error"].lower() or "not found" in data["error"].lower()


# ---------------------------------------------------------------------------
# 16. Feedback records correctly — verify full record shape (T05 required test)
# ---------------------------------------------------------------------------


def test_feedback_records_correctly(monkeypatch, tmp_path):
    """POST /api/feedback writes a well-formed JSONL record with all required fields."""
    import api.main as main_mod

    fake_logs = tmp_path / "logs"
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/feedback",
            json={
                "session_id": "sess_shape_test",
                "request_id": "req_shape_001",
                "signal": "positive",
            },
        )

    assert response.status_code == 200
    assert response.json() == {"status": "recorded"}

    # Verify the JSONL file was created and contains exactly one line
    assert fake_file.exists(), "feedback.jsonl was not created"
    lines = fake_file.read_text().strip().splitlines()
    assert len(lines) == 1, f"Expected 1 line, got {len(lines)}"

    record = json.loads(lines[0])

    # All required fields must be present with correct types/values
    assert "ts" in record, "Missing 'ts' field"
    assert "session_id" in record, "Missing 'session_id' field"
    assert "rid" in record, "Missing 'rid' field"
    assert "signal" in record, "Missing 'signal' field"

    assert record["session_id"] == "sess_shape_test"
    assert record["rid"] == "req_shape_001"
    assert record["signal"] == "positive"

    # ts must be a parseable ISO-8601 string
    from datetime import datetime
    ts = datetime.fromisoformat(record["ts"])  # raises ValueError if malformed
    assert ts.tzinfo is not None, "Timestamp must be timezone-aware"


# ---------------------------------------------------------------------------
# 17. Analytics returns correct shape — key and type verification (T05 required test)
# ---------------------------------------------------------------------------


def test_analytics_returns_correct_shape(monkeypatch, tmp_path):
    """GET /api/analytics returns all required keys with correct types."""
    from datetime import datetime

    import api.main as main_mod

    fake_logs = tmp_path / "logs"
    fake_logs.mkdir()
    fake_file = fake_logs / "feedback.jsonl"
    monkeypatch.setattr(main_mod, "_LOGS_DIR", fake_logs)
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", fake_file)

    # Write a mix of recent entries so we get a non-null positive_rate
    now = datetime.now(UTC).isoformat()
    entries = [
        {"ts": now, "session_id": "s1", "rid": "r1", "signal": "positive"},
        {"ts": now, "session_id": "s2", "rid": "r2", "signal": "negative"},
    ]
    fake_file.write_text("\n".join(json.dumps(e) for e in entries) + "\n")

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.get("/api/analytics")

    assert response.status_code == 200
    data = response.json()

    # All required keys must be present
    required_keys = {"period_days", "total_feedback", "positive", "negative", "positive_rate"}
    assert required_keys.issubset(data.keys()), (
        f"Missing keys: {required_keys - data.keys()}"
    )

    # Type assertions
    assert isinstance(data["period_days"], int)
    assert isinstance(data["total_feedback"], int)
    assert isinstance(data["positive"], int)
    assert isinstance(data["negative"], int)
    assert isinstance(data["positive_rate"], float)  # non-null when total > 0

    # Value sanity
    assert data["total_feedback"] == 2
    assert data["positive"] == 1
    assert data["negative"] == 1
    assert data["positive_rate"] == 0.5


# ---------------------------------------------------------------------------
# 18. Off-topic question with an office link — the real scope gate, not a mock
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("question", "office"), [
    ("When is tuition due?", "student_accounts"),
    ("How do I get a CPT?", "isso"),
    ("Where can I get counseling?", "counseling"),
])
def test_off_topic_question_names_the_office_to_ask(question, office):
    """Both endpoints send the name and the web address of the office, as the page expects."""
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/api/query", json={"question": question})
        stream = client.post("/api/query/stream", json={"question": question})

    event = json.loads(stream.text.removeprefix("data: "))
    assert event["redirect"] == REDIRECT_CATALOG[office]

    assert response.status_code == 200
    data = response.json()
    assert data["response_type"] == "refusal"
    assert data["redirect"] == REDIRECT_CATALOG[office]


# ---------------------------------------------------------------------------
# 19. Sync query — confidence level
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_query_returns_the_confidence_level(mock_answer):
    mock_answer.return_value = _stream_events()

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post("/api/query", json={"question": "What is academic probation?"})

    assert response.json()["confidence"] == "high"


# ---------------------------------------------------------------------------
# 20. Sync query — runs beside other requests
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_query_runs_beside_other_requests(mock_answer):
    """/api/health replies while /api/query works on its answer."""
    with TestClient(app, raise_server_exceptions=False) as client:
        def answer_during_another_request(**_kwargs):
            assert client.get("/api/health").status_code == 200
            return _stream_events()

        mock_answer.side_effect = answer_during_another_request
        response = client.post("/api/query", json={"question": "What is academic probation?"})

    assert response.status_code == 200


@patch("api.main.build_upload_collection", return_value=MagicMock())
def test_upload_runs_beside_other_requests(_mock):
    """/api/health replies while /api/upload waits for the process that reads the PDF."""
    with TestClient(app) as client:
        def read_during_another_request(_pdf, *_which):
            assert client.get("/api/health").status_code == 200
            return ["UNC Charlotte: grades are final after one year."]

        with patch("src.pdf_utils.read_pages", read_during_another_request):
            response = client.post("/api/upload", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")})

    assert response.status_code == 200


# ---------------------------------------------------------------------------
# 21. Page — disclaimer links
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("file", ["frontend/index.html", "DISCLAIMER.md"])
def test_disclaimer_links_open_for_visitors(file):
    """The old links went to a private repository and a hidden account: a 404 for visitors."""
    text = (Path(__file__).resolve().parents[2] / file).read_text(encoding="utf-8")
    assert re.findall(r"https://github\.com/([\w-]+)", text) == ["sr-dotcom"]


# ---------------------------------------------------------------------------
# 22. Size of the chat history and of the upload id
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_chat_history_keeps_only_what_the_pipeline_uses(mock_answer):
    """The page sends the whole chat, so a long chat must still get an answer."""
    mock_answer.return_value = _stream_events()
    history = [
        {"role": role, "content": f"{role} {n} " + "x\u00e9" * 4_000}
        for n in range(30) for role in ("user", "assistant")
    ]

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/query",
            json={"question": "What is academic probation?", "conversation_history": history},
        )

    assert response.status_code == 200
    kept = mock_answer.call_args.kwargs["conversation_history"]
    assert [turn["content"][:12] for turn in (kept[0], kept[-1])] == ["user 25 x\u00e9x\u00e9", "assistant 29"]
    assert {len(turn["content"].encode()) for turn in kept} <= {3_999, 4_000}  # a letter is never cut in half


@patch("api.main.build_upload_collection", return_value=MagicMock())
@patch("api.main.chunk_pdf_pages", return_value=[{"text": "chunk"}])
@patch("api.main.extract_text_by_page", return_value=[{"text": "page"}])
@patch("api.main.validate_uncc_upload", return_value=(True, ""))
def test_upload_returns_a_full_length_session_id(*_mocks):
    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/upload", files={"file": ("policy.pdf", b"%PDF-1.4", "application/pdf")}
        )

    assert re.fullmatch(r"[0-9a-f]{32}", response.json()["upload_session_id"])


@patch("src.pdf_utils.get_openai_client")
@patch("api.main.extract_text_by_page", return_value=[{"page": 1, "text": "Some text."}])
@patch("api.main.validate_uncc_upload", return_value=(True, ""))
def test_upload_does_not_blame_the_pdf_when_openai_fails(_validate, _extract, openai_client):
    openai_client.return_value.embeddings.create.side_effect = openai.APIConnectionError(request=MagicMock())

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/upload", files={"file": ("policy.pdf", b"%PDF-1.4", "application/pdf")}
        )

    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"]


@pytest.mark.parametrize(("chunks", "refused"), [(MAX_UPLOAD_CHUNKS, False), (MAX_UPLOAD_CHUNKS + 1, True)])
@patch("src.pdf_utils.get_openai_client")
@patch("api.main.extract_text_by_page")
@patch("api.main.validate_uncc_upload", return_value=(True, ""))
def test_upload_with_too_much_text_is_refused_before_the_embedding(
    _validate, extract, openai_client, chunks, refused
):
    extract.return_value = [{"page": 1, "text": "Some text."}] * chunks
    openai_client.return_value.embeddings.create.return_value.data = [MagicMock(embedding=[0.1])]

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.post(
            "/api/upload", files={"file": ("policy.pdf", b"%PDF-1.4", "application/pdf")}
        )

    assert response.status_code == (413 if refused else 200)
    assert ("Please upload only" in response.text) == refused
    assert openai_client.called != refused


# ---------------------------------------------------------------------------
# 23. Uploads — each one keeps its own text until its session ends
# ---------------------------------------------------------------------------


@pytest.fixture
def upload():
    """Store a text like an uploaded PDF. Only the embedding is fake."""
    with patch("src.pdf_utils.get_openai_client") as client:
        client.return_value.embeddings.create.return_value.data = [MagicMock(embedding=[0.1, 0.2, 0.3])]
        yield lambda text: build_upload_collection(chunk_pdf_pages([{"page": 1, "text": text}], "policy.pdf"))


def test_each_upload_keeps_its_own_text(upload):
    """Also for a second question, after visitors with other uploads have asked theirs."""
    texts = [f"Text {n}." for n in range(50)]
    uploads = [upload(text) for text in texts]

    for _ in range(2):
        found = [one.query(query_embeddings=[[0.1, 0.2, 0.3]], n_results=1)["documents"] for one in uploads]
        assert found == [[[text]] for text in texts]


def test_upload_search_puts_the_closest_chunk_first():
    index = UploadIndex(["far", "exact", "near"], [{"n": 0}, {"n": 1}, {"n": 2}], [[3.0, 4.0], [0.0, 0.0], [1.0, 1.0]])

    assert index.query(query_embeddings=[[0.0, 0.0]], n_results=2) == {
        "documents": [["exact", "near"]],
        "metadatas": [[{"n": 1}, {"n": 2}]],
        "distances": [[0.0, 2.0]],  # squared L2: UPLOAD_DISTANCE_THRESHOLD was chosen for it
    }


@pytest.mark.parametrize(("limits", "end_the_session"), [
    ({"ttl_seconds": 0}, lambda sessions: sessions.get("a")),
    ({"ttl_seconds": 0}, lambda sessions: sessions.store("b", None, "b.pdf", 1, 1)),
    ({"max_sessions": 1}, lambda sessions: sessions.store("b", None, "b.pdf", 1, 1)),
], ids=["expired", "expired_and_next_upload", "evicted"])
def test_upload_is_deleted_after_its_session_and_the_last_search(upload, limits, end_the_session):
    sessions = UploadSessionManager(**limits)
    running_search = upload("Some text.")
    stored = weakref.ref(running_search)
    sessions.store("a", running_search, "a.pdf", 1, 1)

    end_the_session(sessions)
    assert running_search.count() == 1

    del running_search
    assert stored() is None


# ---------------------------------------------------------------------------
# 24. Sync query — a failed service
# ---------------------------------------------------------------------------


@patch("api.main.answer")
def test_query_returns_503_when_a_service_fails(mock_answer):
    """An outage must not look like a question that the documents do not answer."""
    mock_answer.return_value = iter([ErrorEvent(error="Service busy. Please try again in a moment.")])

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/api/query", json={"question": "What is academic probation?"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable. Please retry in a moment."}


# ---------------------------------------------------------------------------
# 25. Limits: paid requests per day, size of a request, time and memory for a PDF
# ---------------------------------------------------------------------------


@patch("api.main.MAX_PAID_REQUESTS_PER_DAY", 3)
@patch("api.main.MAX_PAID_REQUESTS_PER_VISITOR", 2)
@patch("api.main.answer", side_effect=lambda **_: _answer_events())
def test_questions_and_uploads_have_a_daily_limit(mock_answer):
    with TestClient(app, client=("10.0.0.2", 1)) as client:
        def ask(ip, path="/api/query"):
            return client.post(path, json={"question": "How do I appeal a grade?"}, headers={"CF-Connecting-IP": ip})

        assert [ask("2001:db8::1").status_code, ask("2001:db8::2", "/api/query/stream").status_code] == [200, 200]
        refused = [ask("2001:db8::3"), ask("2001:db8::4", "/api/query/stream"), ask("2001:db8::5", "/api/upload")]
        assert [r.status_code for r in refused] == [503, 503, 503]
        assert all("come back tomorrow" in r.json()[key] for r in refused for key in ("error", "detail"))

        assert ask("203.0.113.7").status_code == 200, "another visitor can still ask"
        assert ask("203.0.113.8").status_code == 503, "the day is used up for everybody"
        assert client.get("/api/health").status_code == 200, "only paid requests count"
        with patch("api.main._paid_day", date(2000, 1, 1)):
            assert ask("203.0.113.8").status_code == 200, "a new day starts at 0"
    assert mock_answer.call_count == 4


@pytest.mark.parametrize(("path", "megabytes"), [("/api/query", 1.1), ("/api/feedback", 1.1), ("/api/upload", 22.1)])
def test_a_request_that_is_too_large_is_refused_without_a_length_header(path, megabytes):
    body = (b" " * 100_000 for _ in range(int(megabytes * 10)))
    headers = {"Content-Type": "multipart/form-data; boundary=x" if path == "/api/upload" else "application/json"}

    with TestClient(app) as client:
        response = client.post(path, content=body, headers=headers)

    assert response.status_code == 413
    assert response.json() == {"detail": "The request is too large."}


def test_a_long_feedback_id_is_refused_and_not_repeated():
    with TestClient(app) as client:
        response = client.post("/api/feedback", json={"request_id": "x" * 65, "session_id": "x" * 65, "signal": "positive"})

    assert response.status_code == 422
    assert len(response.json()["detail"]) == 2
    assert "xxx" not in response.text


def _pdf(text: str, repeat: int = 1) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    drawing = page.get_contents()[-1]
    doc.update_stream(drawing, doc.xref_stream(drawing) * repeat)
    return doc.tobytes(deflate=True)


def test_a_pdf_is_read_in_a_process_of_its_own():
    pdf = _pdf("UNC Charlotte: grades are final after one year.")

    assert validate_uncc_upload(pdf) == (True, "")
    assert extract_text_by_page(pdf) == [{"page": 1, "text": "UNC Charlotte: grades are final after one year."}]


@patch("src.pdf_utils.PDF_TIMEOUT_S", 0.001)
def test_a_pdf_that_takes_too_long_is_refused():
    assert validate_uncc_upload(_pdf("UNC Charlotte")) == (False, "Could not read the PDF.")


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux has such a memory limit for a process")
@patch("src.pdf_utils.PDF_TIMEOUT_S", 60)  # so that only the memory limit can be the reason
def test_a_pdf_that_needs_too_much_memory_is_refused():
    pdf = _pdf("UNC Charlotte " + "a" * 200, repeat=400_000)

    assert len(pdf) < 1_000_000
    assert validate_uncc_upload(pdf) == (False, "Could not read the PDF.")
