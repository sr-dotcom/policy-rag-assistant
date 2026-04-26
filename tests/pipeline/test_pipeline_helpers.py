"""Tests for pipeline_helpers.py — shared helper functions."""


from src.pipeline_helpers import (
    build_answer_messages,
    group_chunks_by_source,
    parse_tool_response,
)

# ---------------------------------------------------------------------------
# parse_tool_response
# ---------------------------------------------------------------------------

class TestParseToolResponse:

    def test_with_tool_use(self, mock_anthropic_response_tool_use):
        block, info = parse_tool_response(mock_anthropic_response_tool_use)
        assert block is not None
        assert info["name"] == "retrieve_policy_chunks"
        assert info["id"] == "tool_abc123"
        assert "query" in info["input"]

    def test_no_tool_use(self, mock_anthropic_response_text):
        block, info = parse_tool_response(mock_anthropic_response_text)
        assert block is None
        assert info is None

    def test_clarify_tool(self, mock_anthropic_response_clarify):
        block, info = parse_tool_response(mock_anthropic_response_clarify)
        assert block is not None
        assert info["name"] == "clarify_question"


# ---------------------------------------------------------------------------
# build_answer_messages
# ---------------------------------------------------------------------------

class TestBuildAnswerMessages:

    def test_message_structure(self, mock_anthropic_response_tool_use):
        response = mock_anthropic_response_tool_use
        tool_block = response.content[0]
        messages = build_answer_messages(
            "What is GPA?", response, tool_block, "context text here", None,
        )
        assert len(messages) >= 3
        assert messages[-3]["role"] == "user"
        assert messages[-3]["content"] == "What is GPA?"
        assert messages[-2]["role"] == "assistant"
        assert messages[-1]["role"] == "user"
        assert messages[-1]["content"][0]["type"] == "tool_result"

    def test_with_conversation_history(self, mock_anthropic_response_tool_use):
        history = [
            {"role": "user", "content": "First question"},
            {"role": "assistant", "content": "First answer"},
        ]
        response = mock_anthropic_response_tool_use
        tool_block = response.content[0]
        messages = build_answer_messages(
            "Follow up?", response, tool_block, "ctx", history,
        )
        assert messages[0]["role"] == "user"
        assert messages[0]["content"] == "First question"
        assert len(messages) == 5  # 2 history + user + assistant + tool_result


# ---------------------------------------------------------------------------
# group_chunks_by_source
# ---------------------------------------------------------------------------

class TestGroupChunksBySource:

    def test_groups_by_source_id(self, sample_chunks):
        grouped = group_chunks_by_source(sample_chunks)
        assert len(grouped) == len(sample_chunks)
        # academic_standing chunks should come before academic_distinctions
        ids = [c["source_id"] for c in grouped]
        first_standing = ids.index("academic_standing")
        first_distinctions = ids.index("academic_distinctions")
        assert first_standing < first_distinctions

    def test_empty_input(self):
        assert group_chunks_by_source([]) == []

    def test_single_source(self):
        chunks = [
            {"source_id": "a", "section": "S2", "text": "second"},
            {"source_id": "a", "section": "S1", "text": "first"},
        ]
        grouped = group_chunks_by_source(chunks)
        assert grouped[0]["section"] == "S1"
        assert grouped[1]["section"] == "S2"


