"""
Multi-agent orchestrator for the UNC Charlotte Academic Policy Assistant.

Three specialised agents handle distinct responsibilities:
  ScopeAgent     — determines if a question is answerable
  RetrievalAgent — retrieves and ranks relevant policy chunks
  AnswerAgent    — generates a cited, grounded answer

The PolicyAgent class orchestrates all three and exposes the same
interface as run_pipeline() and run_pipeline_streaming() so
app.py requires minimal changes.
"""

import logging
from typing import Generator

import anthropic

from src.answer_pipeline import (
    classify_query_scope,
    run_pipeline,
    run_pipeline_streaming,
    NOT_FOUND,
    NOT_FOUND_UPLOAD,
    _GENERATION_MODEL,
    generate_follow_up_suggestions,
)
from src.constants import WEAK_RETRIEVAL_THRESHOLD
from src.retrieval import retrieve_policy_chunks

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Agent 1: ScopeAgent
# ---------------------------------------------------------------------------

class ScopeAgent:
    """Decides whether a question is within the answerable policy domain.

    Uses the existing classify_query_scope() function which combines
    keyword-based rules with a context-aware model check.
    """

    def evaluate(
        self,
        question: str,
        conversation_history: list[dict] | None = None,
    ) -> dict:
        """Returns scope decision dict from classify_query_scope."""
        result = classify_query_scope(
            question,
            conversation_history=conversation_history,
        )
        scope, message, catalog_key = result
        return {
            "scope": scope,
            "message": message,
            "catalog_key": catalog_key,
            "allowed": scope == "allowed",
        }


# ---------------------------------------------------------------------------
# Agent 2: RetrievalAgent
# ---------------------------------------------------------------------------

class RetrievalAgent:
    """Retrieves and evaluates policy chunks for a given query.

    Handles query formulation, vector search, and confidence assessment.
    Reports retrieval quality so the orchestrator can decide on fallback.
    """

    def retrieve(
        self,
        query: str,
        top_k: int = 4,
        collection=None,
        embedding_cache: dict | None = None,
    ) -> dict:
        """Retrieve chunks and return with confidence assessment."""
        result = retrieve_policy_chunks(
            query=query,
            top_k=top_k,
            collection=collection,
            embedding_cache=embedding_cache,
        )
        chunks = result.get("chunks", [])
        best_distance = min(
            (c.get("distance", 999) for c in chunks), default=999
        )
        return {
            "chunks": chunks,
            "best_distance": best_distance,
            "chunk_count": len(chunks),
            "confidence": "high" if best_distance < WEAK_RETRIEVAL_THRESHOLD else "low",
        }


# ---------------------------------------------------------------------------
# Agent 3: AnswerAgent
# ---------------------------------------------------------------------------

class AnswerAgent:
    """Generates a cited, grounded answer from retrieved context.

    Delegates to run_pipeline_streaming() which handles tool calling,
    citation building, and streaming token delivery.
    """

    def stream(
        self,
        question: str,
        mode: str = "official",
        top_k_override: int | None = None,
        collection=None,
        embedding_cache=None,
        upload_collection=None,
        upload_filename: str = "",
        conversation_history: list[dict] | None = None,
    ) -> Generator[dict, None, None]:
        """Stream answer tokens by delegating to run_pipeline_streaming."""
        yield from run_pipeline_streaming(
            question=question,
            top_k_override=top_k_override,
            collection=collection,
            embedding_cache=embedding_cache,
            upload_collection=upload_collection,
            upload_filename=upload_filename,
            mode=mode,
            conversation_history=conversation_history,
        )


# ---------------------------------------------------------------------------
# PolicyAgent: orchestrates all three agents
# ---------------------------------------------------------------------------

class PolicyAgent:
    """Orchestrates ScopeAgent, RetrievalAgent, and AnswerAgent.

    Exposes run() and stream() methods with the same signatures as
    run_pipeline() and run_pipeline_streaming() for drop-in compatibility.
    """

    def __init__(self) -> None:
        self.scope_agent = ScopeAgent()
        self.retrieval_agent = RetrievalAgent()
        self.answer_agent = AnswerAgent()

    def run(
        self,
        question: str,
        mode: str = "official",
        top_k_override: int | None = None,
        collection=None,
        embedding_cache=None,
        upload_collection=None,
        upload_filename: str = "",
        conversation_history: list[dict] | None = None,
    ) -> dict:
        """Non-streaming pipeline via run_pipeline() — used by eval scripts."""
        logger.info("PolicyAgent.run: question=%s mode=%s", question[:60], mode)
        return run_pipeline(
            question=question,
            top_k_override=top_k_override,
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
        mode: str = "official",
        top_k_override: int | None = None,
        collection=None,
        embedding_cache=None,
        upload_collection=None,
        upload_filename: str = "",
        conversation_history: list[dict] | None = None,
    ) -> Generator[dict, None, None]:
        """Streaming pipeline — called by app.py.

        Routing logic:
        1. ScopeAgent evaluates the question
        2. If out of scope — yield refusal immediately, skip AnswerAgent
        3. If in scope — AnswerAgent streams the full response
        """
        logger.info("PolicyAgent.stream: question=%s mode=%s", question[:60], mode)

        # Step 1: ScopeAgent — fast, no API cost for keyword matches
        scope_result = self.scope_agent.evaluate(
            question,
            conversation_history=conversation_history,
        )

        if not scope_result["allowed"]:
            logger.info(
                "PolicyAgent: ScopeAgent blocked question (scope=%s)",
                scope_result["scope"],
            )
            yield {
                "type": "complete",
                "answer": scope_result["message"],
                "citations": [],
                "tool_calls": [],
                "redirect": None,
                "response_type": scope_result["scope"],
            }
            return

        # Step 2: AnswerAgent streams the full response
        logger.info("PolicyAgent: ScopeAgent allowed, routing to AnswerAgent")
        yield from self.answer_agent.stream(
            question=question,
            mode=mode,
            top_k_override=top_k_override,
            collection=collection,
            embedding_cache=embedding_cache,
            upload_collection=upload_collection,
            upload_filename=upload_filename,
            conversation_history=conversation_history,
        )
