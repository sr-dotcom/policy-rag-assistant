"""Tests for pipeline_helpers.py — shared helper functions."""

from unittest.mock import MagicMock, patch

from src.pipeline_helpers import (
    build_answer_messages,
    check_scope_gate,
    group_chunks_by_source,
    handle_clarification_tool,
    parse_tool_response,
    retrieve_chunks_for_query,
)

# ---------------------------------------------------------------------------
# check_scope_gate
# ---------------------------------------------------------------------------

class TestCheckScopeGate:

    def test_allowed_returns_none(self):
        classify_fn = MagicMock(return_value=("allowed", "", None))
        result = check_scope_gate(
            "What is GPA?", "official", None,
            classify_fn=classify_fn,
            greeting_response="Hello!",
            redirect_catalog={},
        )
        assert result is None

    def test_greeting_returns_dict(self):
        classify_fn = MagicMock(return_value=("greeting", "", None))
        result = check_scope_gate(
            "Hello", "official", None,
            classify_fn=classify_fn,
            greeting_response="I'm the assistant.",
            redirect_catalog={},
        )
        assert result is not None
        assert result["response_type"] == "greeting"
        assert result["answer"] == "I'm the assistant."
        assert result["citations"] == []

    def test_refusal_with_redirect(self):
        classify_fn = MagicMock(return_value=("out_of_scope_refusal", "Contact the office.", "financial_aid"))
        catalog = {"financial_aid": {"office": "Financial Aid", "url": "https://fa.edu"}}
        result = check_scope_gate(
            "financial aid?", "official", None,
            classify_fn=classify_fn,
            greeting_response="",
            redirect_catalog=catalog,
        )
        assert result["response_type"] == "refusal"
        assert result["redirect"] == catalog["financial_aid"]

    def test_not_found_topic(self):
        classify_fn = MagicMock(return_value=("not_found_topic", "", None))
        result = check_scope_gate(
            "dress code?", "official", None,
            classify_fn=classify_fn,
            greeting_response="",
            redirect_catalog={},
        )
        assert result["response_type"] == "not_found"

    def test_upload_mode_uses_upload_not_found(self):
        classify_fn = MagicMock(return_value=("not_found_topic", "", None))
        result = check_scope_gate(
            "dress code?", "upload", None,
            classify_fn=classify_fn,
            greeting_response="",
            redirect_catalog={},
        )
        assert "uploaded PDF" in result["answer"]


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
# handle_clarification_tool
# ---------------------------------------------------------------------------

class TestHandleClarificationTool:

    def test_returns_clarification_dict(self):
        tool_input = {"clarification": "Which program?"}
        tool_call_info = {"name": "clarify_question", "input": tool_input, "id": "t1"}
        result = handle_clarification_tool(tool_input, tool_call_info)
        assert result["response_type"] == "clarification"
        assert result["answer"] == "Which program?"
        assert result["citations"] == []
        assert result["tool_calls"] == [tool_call_info]

    def test_empty_clarification(self):
        result = handle_clarification_tool({}, {"name": "clarify_question", "input": {}, "id": "t2"})
        assert result["answer"] == ""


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


# ---------------------------------------------------------------------------
# retrieve_chunks_for_query (with mocked retrieval)
# ---------------------------------------------------------------------------

class TestRetrieveChunksForQuery:

    @patch("src.pipeline_helpers.retrieve_policy_chunks")
    @patch("src.pipeline_helpers.retrieve_policy_chunks_hybrid")
    def test_official_mode_returns_chunks(self, mock_hybrid, mock_dense, sample_chunks):
        # mock_hybrid covers the primary retrieval path
        mock_hybrid.return_value = {"chunks": sample_chunks}
        # mock_dense covers the source-title boosting path (retrieve_policy_chunks
        # is called directly for targeted secondary retrieval — must be mocked so
        # no real OpenAI client is created when running without env vars on CI)
        mock_dense.return_value = {"chunks": []}
        chunks, meta, addendum = retrieve_chunks_for_query(
            retrieval_query="academic probation",
            mode="official",
            top_k_override=None,
            tool_input_top_k=6,
            collection=MagicMock(),
            embedding_cache=None,
            upload_collection=None,
            upload_filename="",
            retrieve_upload_fn=MagicMock(),
        )
        assert len(chunks) > 0
        assert meta["chunk_count"] > 0
        assert addendum == ""

    def test_upload_mode_calls_upload_fn(self, sample_upload_chunks):
        upload_fn = MagicMock(return_value=sample_upload_chunks)
        chunks, meta, addendum = retrieve_chunks_for_query(
            retrieval_query="grad requirements",
            mode="upload",
            top_k_override=None,
            tool_input_top_k=4,
            collection=None,
            embedding_cache=None,
            upload_collection=MagicMock(),
            upload_filename="grad_policy.pdf",
            retrieve_upload_fn=upload_fn,
        )
        upload_fn.assert_called_once()
        assert len(chunks) == 1
        assert "uploaded" in addendum.lower() and "pdf" in addendum.lower()

    @patch("src.pipeline_helpers.retrieve_policy_chunks_hybrid")
    def test_empty_retrieval_returns_empty(self, mock_retrieve):
        mock_retrieve.return_value = {"chunks": []}
        chunks, meta, addendum = retrieve_chunks_for_query(
            retrieval_query="nonexistent topic",
            mode="official",
            top_k_override=None,
            tool_input_top_k=4,
            collection=MagicMock(),
            embedding_cache=None,
            upload_collection=None,
            upload_filename="",
            retrieve_upload_fn=MagicMock(),
        )
        assert chunks == []
        assert meta["chunk_count"] == 0
