"""Public orchestration interface for the UNC Charlotte Academic Policy Assistant.

PolicyAgent is the entry point called by app.py. It provides centralized
logging and an error boundary around the RAG pipeline functions.
"""

import logging
import time
from collections.abc import Generator
from typing import Any

from src.answer_pipeline import (
    run_pipeline,
    run_pipeline_streaming,
)
from src.constants import LOG_TRUNCATION_LEN

logger = logging.getLogger(__name__)


class PolicyAgent:
    """Entry-point agent providing centralized logging and error boundary
    for the RAG pipeline.

    Provides run() for synchronous responses and stream() for streaming.
    Both methods log the incoming question and mode, delegate to the
    pipeline functions, and re-raise any exceptions after logging them.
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
        _t0 = time.perf_counter()
        logger.info("PolicyAgent.run: question=%s mode=%s", question[:LOG_TRUNCATION_LEN], mode)
        try:
            result = run_pipeline(
                question,
                collection=collection,
                embedding_cache=embedding_cache,
                upload_collection=upload_collection,
                upload_filename=upload_filename,
                mode=mode,
                conversation_history=conversation_history,
            )
            logger.info("Agent complete latency=%.3fs q=%s", time.perf_counter() - _t0, question[:60])
            return result
        except Exception:  # Intentional broad catch: centralized error boundary — log and re-raise
            logger.exception("PolicyAgent.run failed")
            raise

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
        logger.info("PolicyAgent.stream: question=%s mode=%s", question[:LOG_TRUNCATION_LEN], mode)
        try:
            yield from run_pipeline_streaming(
                question,
                collection=collection,
                embedding_cache=embedding_cache,
                upload_collection=upload_collection,
                upload_filename=upload_filename,
                mode=mode,
                conversation_history=conversation_history,
            )
        except Exception:  # Intentional broad catch: centralized error boundary — log and re-raise
            logger.exception("PolicyAgent.stream failed")
            raise
