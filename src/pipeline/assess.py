"""src/pipeline/assess.py — pure-function retrieval confidence assessment.

No I/O, no LLM, no retrieval.  Extracted from src/agent.py:_assess_retrieval.
"""

from enum import Enum

from src.constants import CONFIDENCE_GOOD_THRESHOLD, CONFIDENCE_HIGH_THRESHOLD

_HIGH_CONF_MIN_SOURCES: int = 1


class Confidence(Enum):
    HIGH = "high"
    GOOD = "good"
    LOW = "low"


def assess(chunks: list[dict], query: str) -> Confidence:
    """Score retrieval quality and return a Confidence band.

    Confidence bands:
      HIGH: best real distance < CONFIDENCE_HIGH_THRESHOLD (0.85) AND ≥1 source
      GOOD: best real distance < CONFIDENCE_GOOD_THRESHOLD (1.05)
      LOW:  otherwise (including empty chunk list)

    BM25 sentinel chunks (distance >= 100) are excluded from the
    best-distance calculation.  Empty chunks always return Confidence.LOW.
    query is accepted but unused — reserved for future extensibility.
    """
    if not chunks:
        return Confidence.LOW

    real_distances = [
        c.get("distance", float("inf"))
        for c in chunks
        if c.get("distance", float("inf")) < 100
    ]
    best = min(real_distances, default=float("inf"))

    n_sources = len({c.get("source_title", "") for c in chunks if c.get("source_title")})

    if best < CONFIDENCE_HIGH_THRESHOLD and n_sources >= _HIGH_CONF_MIN_SOURCES:
        return Confidence.HIGH
    if best < CONFIDENCE_GOOD_THRESHOLD:
        return Confidence.GOOD
    return Confidence.LOW


def _best_real_distance(chunks: list[dict]) -> float:
    """Lowest L2 distance, ignoring BM25 sentinels (distance ≥ 100)."""
    real = [c.get("distance", float("inf")) for c in chunks if c.get("distance", float("inf")) < 100]
    return min(real, default=float("inf"))


def _count_unique_sources(chunks: list[dict]) -> int:
    """Count distinct source_id values in a chunk list."""
    return len({c.get("source_id", "") for c in chunks if c.get("source_id")})


def _assess_retrieval(chunks: list[dict], rid: str = "") -> Confidence:
    """Legacy wrapper — keeps the `rid` kwarg signature from the agent.py era."""
    return assess(chunks, rid)
