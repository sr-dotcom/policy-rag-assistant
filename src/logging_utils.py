"""Structured logging utilities — request correlation and API cost tracking.

Usage
-----
At the start of each pipeline invocation (run_pipeline / run_pipeline_streaming):

    from src.logging_utils import new_request_id, get_request_id, log_api_usage

    rid = new_request_id()   # generates UUID, stores in contextvar

Then in any log call:

    logger.info("event | rid=%s scope=%s", get_request_id(), scope)

After each Anthropic API response:

    log_api_usage(response, call_type="answer")

After each OpenAI embedding response:

    log_embed_usage(response.usage.total_tokens, call_type="query_embed")

Design notes
------------
- ContextVar is used instead of thread-locals so request IDs are isolated
  per coroutine in any future async migration.
- Costs are estimates based on published pricing and are logged for
  visibility, not billing. Actual costs may differ due to caching,
  batching, or pricing changes.
- log_api_usage() never raises — a failed extraction logs at DEBUG and
  returns zeros so calling code is never disrupted.
"""

from __future__ import annotations

import logging
import time
import uuid
from contextvars import ContextVar
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Request-scoped correlation ID
# ---------------------------------------------------------------------------

_request_id_var: ContextVar[str] = ContextVar("request_id", default="")
_request_start_var: ContextVar[float] = ContextVar("request_start", default=0.0)


def new_request_id() -> str:
    """Generate a short request ID and bind it to the current context.

    Call exactly once per pipeline invocation, before any API calls.
    Returns the 8-char hex ID so callers can embed it in the first log line.
    """
    rid = uuid.uuid4().hex[:8]
    _request_id_var.set(rid)
    _request_start_var.set(time.perf_counter())
    return rid


def get_request_id() -> str:
    """Return the current request ID, or '' if new_request_id() was not called."""
    return _request_id_var.get()


def get_elapsed_ms() -> int:
    """Return milliseconds elapsed since new_request_id() was called."""
    start = _request_start_var.get()
    return int((time.perf_counter() - start) * 1000) if start else 0


# ---------------------------------------------------------------------------
# API cost estimation (published pricing, 2026-04)
# ---------------------------------------------------------------------------

# Claude Sonnet 4 (claude-sonnet-4-20250514)
_ANTHROPIC_IN_COST: float = 3.00 / 1_000_000   # per input token
_ANTHROPIC_OUT_COST: float = 15.00 / 1_000_000  # per output token

# OpenAI text-embedding-3-small
_OPENAI_EMBED_COST: float = 0.02 / 1_000_000    # per token


def log_api_usage(response: Any, *, call_type: str) -> dict[str, Any]:
    """Extract token usage from an Anthropic response and emit a structured log line.

    Works with both synchronous Message objects (response.usage) and the
    final message from a streaming session (stream.get_final_message()).

    Args:
        response: Anthropic Message object with a .usage attribute.
        call_type: Human-readable label for the call site, e.g.
            "tool_selection", "answer", "answer_stream", "suggestion",
            "scope_check", "query_refinement".

    Returns:
        dict with input_tokens, output_tokens, cost_usd — zeros on failure.
    """
    rid = get_request_id()
    try:
        usage = response.usage
        in_tok: int = usage.input_tokens
        out_tok: int = usage.output_tokens
        cost: float = in_tok * _ANTHROPIC_IN_COST + out_tok * _ANTHROPIC_OUT_COST
        logger.info(
            "api_usage | rid=%s provider=anthropic call=%s in_tok=%d out_tok=%d cost_usd=%.5f",
            rid, call_type, in_tok, out_tok, cost,
        )
        return {"input_tokens": in_tok, "output_tokens": out_tok, "cost_usd": cost}
    except AttributeError:
        logger.debug(
            "api_usage | rid=%s call=%s — response has no .usage attribute",
            rid, call_type,
        )
        return {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    except Exception as exc:  # Intentional broad catch: observability must never crash the pipeline
        logger.debug("api_usage | rid=%s call=%s — extraction failed: %s", rid, call_type, exc)
        return {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}


def log_embed_usage(total_tokens: int, *, call_type: str = "embedding") -> float:
    """Log token count and estimated cost for an OpenAI embedding call.

    Args:
        total_tokens: response.usage.total_tokens from the embedding response.
        call_type: Label for the call site, e.g. "query_embed", "ingest_embed",
            "upload_embed".

    Returns:
        Estimated cost in USD.
    """
    rid = get_request_id()
    cost: float = total_tokens * _OPENAI_EMBED_COST
    logger.info(
        "api_usage | rid=%s provider=openai call=%s tokens=%d cost_usd=%.7f",
        rid, call_type, total_tokens, cost,
    )
    return cost
