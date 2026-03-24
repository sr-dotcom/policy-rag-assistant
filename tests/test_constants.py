"""Tests for constants.py — sanity checks on all named constants."""

from src import constants


class TestConstantsImportable:

    def test_all_constants_exist(self):
        names = [
            "MAX_PARA_CHARS", "MIN_PARA_CHARS", "CHUNK_OVERLAP_CHARS",
            "EMBED_BATCH_SIZE", "WEAK_RETRIEVAL_THRESHOLD",
            "UPLOAD_DISTANCE_THRESHOLD",
            "UPLOAD_TOP_K", "FALLBACK_TOP_K",
            "GENERATION_MODEL", "EMBEDDING_MODEL",
            "COLLECTION_NAME", "NOT_FOUND_RESPONSE", "NOT_FOUND_UPLOAD_RESPONSE",
            "HISTORY_TOOL_SELECTION", "HISTORY_ANSWER_GENERATION",
            "HISTORY_SCOPE_CHECK", "SCOPE_CONTENT_TRUNCATION",
            "TOOL_SELECTION_MAX_TOKENS", "ANSWER_GENERATION_MAX_TOKENS",
            "REFINEMENT_MAX_TOKENS", "SUGGESTION_MAX_TOKENS",
            "SCOPE_CHECK_MAX_TOKENS", "SUGGESTION_TIMEOUT",
            "MAX_QUESTION_CHARS",
        ]
        for name in names:
            assert hasattr(constants, name), f"Missing constant: {name}"
            assert getattr(constants, name) is not None


class TestHistoryWindows:

    def test_all_positive(self):
        assert constants.HISTORY_TOOL_SELECTION > 0
        assert constants.HISTORY_ANSWER_GENERATION > 0
        assert constants.HISTORY_SCOPE_CHECK > 0
        assert constants.SCOPE_CONTENT_TRUNCATION > 0

    def test_tool_selection_wider_than_answer(self):
        assert constants.HISTORY_TOOL_SELECTION >= constants.HISTORY_ANSWER_GENERATION


class TestThresholdRanges:

    def test_weak_retrieval_positive(self):
        assert 0 < constants.WEAK_RETRIEVAL_THRESHOLD < 5.0

    def test_embed_batch_size_reasonable(self):
        assert 0 < constants.EMBED_BATCH_SIZE <= 2048

    def test_max_tokens_positive(self):
        assert constants.TOOL_SELECTION_MAX_TOKENS > 0
        assert constants.ANSWER_GENERATION_MAX_TOKENS > 0
        assert constants.REFINEMENT_MAX_TOKENS > 0
        assert constants.SUGGESTION_MAX_TOKENS > 0

    def test_question_length_limit(self):
        assert constants.MAX_QUESTION_CHARS > 0
        assert constants.MAX_QUESTION_CHARS <= 10000
