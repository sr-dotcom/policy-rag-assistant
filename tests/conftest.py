"""Shared test fixtures — all API clients are mocked, no live calls."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def mock_anthropic_response_tool_use():
    """Anthropic API response containing a tool_use block for retrieve_policy_chunks."""
    tool_block = SimpleNamespace(
        type="tool_use",
        name="retrieve_policy_chunks",
        id="tool_abc123",
        input={"query": "academic probation GPA", "top_k": 4},
    )
    return SimpleNamespace(content=[tool_block], stop_reason="tool_use")


@pytest.fixture
def mock_anthropic_response_clarify():
    """Anthropic response with clarify_question tool."""
    tool_block = SimpleNamespace(
        type="tool_use",
        name="clarify_question",
        id="tool_xyz789",
        input={"clarification": "Could you specify which program you are asking about?"},
    )
    return SimpleNamespace(content=[tool_block], stop_reason="tool_use")


@pytest.fixture
def mock_anthropic_response_text():
    """Anthropic response with plain text (no tool use)."""
    text_block = SimpleNamespace(type="text", text="I cannot find relevant information.")
    return SimpleNamespace(content=[text_block], stop_reason="end_turn")


@pytest.fixture
def mock_anthropic_answer():
    """Anthropic follow-up response with an answer."""
    text_block = SimpleNamespace(
        type="text",
        text=(
            "According to UNC Charlotte policy, students on academic probation "
            "must maintain a 2.0 GPA. [Academic Standing Policy — Probation — 3]"
        ),
    )
    return SimpleNamespace(content=[text_block], stop_reason="end_turn")


@pytest.fixture
def sample_chunks():
    """Representative chunk dicts from the policy corpus."""
    return [
        {
            "text": "Students placed on academic probation must achieve a cumulative GPA of at least 2.0.",
            "source_title": "Academic Standing Policy",
            "source_id": "academic_standing",
            "source_type": "official",
            "official_url": "https://provost.charlotte.edu/standing",
            "section": "Probation Requirements",
            "page_or_anchor": "3",
            "distance": 0.42,
        },
        {
            "text": "Academic probation is removed when the student's cumulative GPA reaches 2.0 or higher.",
            "source_title": "Academic Standing Policy",
            "source_id": "academic_standing",
            "source_type": "official",
            "official_url": "https://provost.charlotte.edu/standing",
            "section": "Removing Probation",
            "page_or_anchor": "4",
            "distance": 0.58,
        },
        {
            "text": "The Dean's List requires a semester GPA of 3.5 or above with at least 12 credit hours.",
            "source_title": "Academic Distinctions Policy",
            "source_id": "academic_distinctions",
            "source_type": "official",
            "official_url": "https://provost.charlotte.edu/distinctions",
            "section": "Dean's List",
            "page_or_anchor": "1",
            "distance": 0.91,
        },
    ]


@pytest.fixture
def sample_upload_chunks():
    """Representative chunk dicts from an uploaded PDF."""
    return [
        {
            "text": "Graduate students must maintain a 3.0 GPA.",
            "source_title": "User Upload",
            "source_id": "user_upload",
            "source_type": "user_upload",
            "official_url": "",
            "section": "Page 1",
            "page_or_anchor": "Page 1",
            "filename": "grad_policy.pdf",
            "distance": 0.65,
        },
    ]


@pytest.fixture
def mock_chroma_collection(sample_chunks):
    """Chroma collection mock that returns sample_chunks on query."""
    collection = MagicMock()
    collection.count.return_value = len(sample_chunks)
    collection.query.return_value = {
        "ids": [[f"chunk_{i}" for i in range(len(sample_chunks))]],
        "documents": [[c["text"] for c in sample_chunks]],
        "metadatas": [[
            {
                "source_id": c["source_id"],
                "title": c["source_title"],
                "official_url": c.get("official_url", ""),
                "section": c["section"],
                "page_or_anchor": c["page_or_anchor"],
            }
            for c in sample_chunks
        ]],
        "distances": [[c["distance"] for c in sample_chunks]],
    }
    return collection
