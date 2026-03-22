"""Public orchestration interface for the UNC Charlotte Academic Policy Assistant.

PolicyAgent is the entry point called by app.py. It delegates to the
RAG pipeline functions which handle scope gating, retrieval, and
answer generation internally.
"""

import logging
from collections.abc import Generator
from typing import Any

from src.answer_pipeline import (
    run_pipeline,
    run_pipeline_streaming,
)

logger = logging.getLogger(__name__)


class PolicyAgent:
    """Orchestrates question answering over UNC Charlotte academic policies.

    Provides run() for synchronous responses and stream() for streaming.
    Both methods delegate to the pipeline functions which handle scope
    classification, retrieval, two-round refinement, and citation building.
    """

    def run(
        self,
        question: str,
        collection: Any = None,
        embedding_cache: dict | None = None,
        upload_collection: Any = None,
        upload_filename: str = "",
        mode: str = "official",
        conversation_history: list[dict] | None = None,
    ) -> dict:
        """Run the full pipeline and return a response dict."""
        return run_pipeline(
            question,
            collection=collection,
            embedding_cache=embedding_cache,
            upload_collection=upload_collection,
            upload_filename=upload_filename,
            mode=mode,
            conversation_history=conversation_history,
        )

    def stream(
        self,
        question: str,
        collection: Any = None,
        embedding_cache: dict | None = None,
        upload_collection: Any = None,
        upload_filename: str = "",
        mode: str = "official",
        conversation_history: list[dict] | None = None,
    ) -> Generator[dict, None, None]:
        """Stream the pipeline response. Yields dicts with type key."""
        yield from run_pipeline_streaming(
            question,
            collection=collection,
            embedding_cache=embedding_cache,
            upload_collection=upload_collection,
            upload_filename=upload_filename,
            mode=mode,
            conversation_history=conversation_history,
        )
