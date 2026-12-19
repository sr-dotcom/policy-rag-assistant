"""src/pipeline/refine.py — single-site LLM query-refinement module (M002 S03).

One canonical site for query refinement.  The orchestrator (answer.py) decides
whether to re-retrieve and re-assess; refine() only reformulates the query.
"""

from __future__ import annotations

import logging

from src.clients import get_anthropic_client
from src.constants import GENERATION_MODEL, REFINEMENT_MAX_TOKENS
from src.logging_utils import log_api_usage
from src.pipeline.assess import Confidence
from src.pipeline_helpers import _build_refinement_prompt

logger = logging.getLogger(__name__)


def refine(query: str, chunks: list[dict], confidence: Confidence) -> str | None:
    """Reformulate *query* via LLM when retrieval confidence is LOW.

    Returns:
        str  — the refined query string (stripped), when confidence is LOW and
               the LLM call succeeds.
        None — immediately when confidence is not LOW (no LLM call made), or
               when the LLM call raises any exception (WARNING logged; the
               orchestrator proceeds with the original chunks).

    No re-retrieval happens here.  Re-retrieve + re-assess is the orchestrator's
    responsibility (answer.py, T04).
    """
    if confidence != Confidence.LOW:
        return None

    try:
        real = [
            c.get("distance", float("inf"))
            for c in chunks
            if c.get("distance", float("inf")) < 100
        ]
        best_distance = min(real, default=float("inf"))
        prompt = _build_refinement_prompt(query, chunks, best_distance)
        client = get_anthropic_client()
        response = client.messages.create(
            model=GENERATION_MODEL,
            max_tokens=REFINEMENT_MAX_TOKENS,
            temperature=0,
            messages=[{"role": "user", "content": prompt}],
        )
        log_api_usage(response, call_type="query_refinement")
        return response.content[0].text.strip()
    except Exception as exc:
        logger.warning("refine: LLM refinement failed: %s", exc)
        return None
