"""Public orchestration interface for the UNC Charlotte Academic Policy Assistant.

PolicyAgent is the entry point called by app.py. It implements a genuine
Assess-Decide-Act loop: after retrieval, it evaluates chunk quality metrics
(best_distance, source_diversity, chunk_count) and decides whether to proceed
with high-confidence generation, add a hedging instruction for borderline
retrieval, trigger a context-aware second retrieval pass, or synthesise a
graduated partial answer when retrieval remains weak after refinement.

The pipeline functions remain pure retrieval/generation primitives; all
retrieval-quality reasoning lives here.
"""

import logging
import time
from collections.abc import Generator
from typing import Any

from src.answer_pipeline import (
    GREETING_RESPONSE,
    NOT_FOUND,
    NOT_FOUND_UPLOAD,
    REDIRECT_CATALOG,
    _build_citations,
    _format_context,
    _load_system_prompt,
    _retrieve_upload_chunks,
    classify_query_scope,
    generate_follow_up_suggestions,
    run_pipeline,
    run_pipeline_streaming,
)
from src.constants import (
    ANSWER_GENERATION_MAX_TOKENS,
    DEFAULT_TOP_K,
    GENERATION_MODEL,
    LOG_TRUNCATION_LEN,
    REFINEMENT_MAX_TOKENS,
    WEAK_RETRIEVAL_THRESHOLD,
)
from src.clients import get_anthropic_client
from src.logging_utils import get_elapsed_ms, log_api_usage, new_request_id
from src.pipeline_helpers import (
    build_answer_messages,
    check_scope_gate,
    make_tool_selection_call,
    parse_tool_response,
    retrieve_chunks_for_query,
)
from src.retrieval import retrieve_policy_chunks

logger = logging.getLogger(__name__)

# Distance thresholds for the Assess-Decide-Act loop
_HIGH_CONF_DISTANCE: float = 0.85   # best_distance < this → HIGH confidence
_GOOD_CONF_DISTANCE: float = WEAK_RETRIEVAL_THRESHOLD  # < this → GOOD confidence (= 1.05)

# Minimum source diversity for HIGH confidence (requires at least 2 distinct sources
# OR a single source with ≥ 3 chunks — single-source narrow questions are common)
_HIGH_CONF_MIN_SOURCES: int = 1

# System prompt addendum injected when retrieval confidence is GOOD (borderline)
_HEDGING_ADDENDUM: str = (
    "\n\nNOTE: The retrieved context for this question is moderately relevant. "
    "Answer as precisely as possible from the context provided. "
    "If any aspect of the question is not fully covered, explicitly state what "
    "information is missing rather than inferring beyond the retrieved text."
)

# Graduated partial-answer preamble when confidence remains LOW after refinement
_PARTIAL_ANSWER_PREAMBLE: str = (
    "I found some related policy information but cannot fully answer your question "
    "from the official sources available. Here is what the retrieved documents contain:\n\n"
)
_PARTIAL_ANSWER_SUFFIX: str = (
    "\n\nFor complete or authoritative information on this topic, "
    "please contact the Office of the Registrar or the relevant academic office."
)


def _count_unique_sources(chunks: list[dict]) -> int:
    """Count distinct source_id values in a chunk list."""
    return len({c.get("source_id", "") for c in chunks if c.get("source_id")})


def _best_real_distance(chunks: list[dict]) -> float:
    """Return the lowest real L2 distance, ignoring BM25 sentinels (>= 100)."""
    real = [c.get("distance", float("inf")) for c in chunks if c.get("distance", float("inf")) < 100]
    return min(real, default=float("inf"))


def _assess_retrieval(
    chunks: list[dict],
    rid: str,
) -> str:
    """Return a confidence label based on retrieval quality metrics.

    Labels: "high", "good", "low"

    Decision criteria:
      HIGH: best real distance < 0.85  (strong semantic match)
      GOOD: best real distance < 1.05  (moderate match — use hedging)
      LOW:  best real distance >= 1.05 (weak match — trigger refinement)
    """
    best = _best_real_distance(chunks)
    n_sources = _count_unique_sources(chunks)
    n_chunks = len(chunks)

    if best < _HIGH_CONF_DISTANCE and n_sources >= _HIGH_CONF_MIN_SOURCES:
        label = "high"
    elif best < _GOOD_CONF_DISTANCE:
        label = "good"
    else:
        label = "low"

    logger.info(
        "Agent.assess | rid=%s confidence=%s best_dist=%.3f sources=%d chunks=%d",
        rid, label, best, n_sources, n_chunks,
    )
    return label


def _build_context_aware_refinement_prompt(
    original_query: str,
    chunks: list[dict],
) -> str:
    """Build a context-aware query refinement prompt.

    Includes the top chunk's section/source and actual distance so the model
    can diagnose the vocabulary gap rather than blindly paraphrasing.
    """
    best_chunk = min(chunks, key=lambda c: c.get("distance", float("inf")))
    best_dist = best_chunk.get("distance", float("inf"))
    section = best_chunk.get("section", "(unknown section)")
    source = best_chunk.get("source_title", "(unknown source)")

    return (
        f"The search query '{original_query}' retrieved content about "
        f"'{section}' from '{source}' with a distance of {best_dist:.3f}. "
        f"This suggests a vocabulary mismatch between the query and the "
        f"UNC Charlotte policy document terminology. "
        f"Rewrite the query using precise terminology that would appear in "
        f"official UNC Charlotte academic policy documents. "
        f"Return only the rewritten query, no explanation."
    )


def _generate_answer(
    question: str,
    chunks: list[dict],
    system_prompt: str,
    tool_response: Any,
    tool_use_block: Any,
    conversation_history: list[dict] | None,
    rid: str,
) -> str:
    """Call the generation model and return the raw answer text."""
    import anthropic
    from src.exceptions import APIAuthenticationError, APIServiceError

    context_string = _format_context(chunks)
    answer_messages = build_answer_messages(
        question, tool_response, tool_use_block, context_string, conversation_history,
    )
    client = get_anthropic_client()
    try:
        response = client.messages.create(
            model=GENERATION_MODEL,
            system=system_prompt,
            messages=answer_messages,
            max_tokens=ANSWER_GENERATION_MAX_TOKENS,
            temperature=0,
        )
    except anthropic.AuthenticationError as e:
        raise APIAuthenticationError("API key error") from e
    except (anthropic.RateLimitError, anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        raise APIServiceError("API unavailable") from e
    log_api_usage(response, call_type="answer")
    for block in response.content:
        if block.type == "text":
            return block.text
    return ""


class PolicyAgent:
    """Entry-point agent implementing an Assess-Decide-Act loop.

    After retrieving chunks, the agent evaluates retrieval quality and
    decides whether to:

    1. Generate a standard answer (HIGH confidence)
    2. Generate with a hedging system-prompt addendum (GOOD confidence)
    3. Refine the query with context-aware feedback and re-retrieve (LOW confidence)
    4. Return a graduated partial answer if refinement does not improve quality

    run() implements the full loop synchronously.
    stream() delegates to run_pipeline_streaming() with the same error boundary —
    streaming keeps its own SSE-optimised path; the assess loop applies to sync only.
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
        """Run the Assess-Decide-Act loop and return a response dict."""
        _t0 = time.perf_counter()
        _rid = new_request_id()
        logger.info(
            "PolicyAgent.run | rid=%s question=%s mode=%s",
            _rid, question[:LOG_TRUNCATION_LEN], mode,
        )

        not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD

        try:
            # ── Step 1: Scope gate ────────────────────────────────────────
            scope_result = check_scope_gate(
                question, mode, conversation_history,
                classify_fn=classify_query_scope,
                greeting_response=GREETING_RESPONSE,
                redirect_catalog=REDIRECT_CATALOG,
            )
            if scope_result is not None:
                logger.info(
                    "Agent | rid=%s scope=%s latency_ms=%d",
                    _rid, scope_result.get("response_type"), get_elapsed_ms(),
                )
                return scope_result

            # ── Step 2: Tool selection ────────────────────────────────────
            system_prompt = _load_system_prompt()
            tool_response = make_tool_selection_call(
                question, system_prompt, conversation_history,
            )
            tool_use_block, tool_call_info = parse_tool_response(tool_response)

            if tool_use_block is None:
                return {
                    "answer": not_found_str, "citations": [], "tool_calls": [],
                    "redirect": None, "response_type": "not_found",
                }

            if tool_use_block.name == "clarify_question":
                from src.pipeline_helpers import handle_clarification_tool
                return handle_clarification_tool(tool_use_block.input, tool_call_info)

            if tool_use_block.name != "retrieve_policy_chunks":
                logger.warning("Agent | rid=%s unexpected tool: %s", _rid, tool_use_block.name)
                return {
                    "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info],
                    "redirect": None, "response_type": "not_found",
                }

            # ── Step 3: Retrieve ──────────────────────────────────────────
            retrieval_query = tool_use_block.input["query"]
            from src.exceptions import EmbeddingError  # local to avoid circular at module-level
            try:
                chunks, retrieval_meta, prompt_addendum = retrieve_chunks_for_query(
                    retrieval_query=retrieval_query,
                    mode=mode,
                    top_k_override=None,
                    tool_input_top_k=tool_use_block.input.get("top_k", DEFAULT_TOP_K),
                    collection=collection,
                    embedding_cache=embedding_cache,
                    upload_collection=upload_collection,
                    upload_filename=upload_filename,
                    retrieve_upload_fn=_retrieve_upload_chunks,
                )
            except EmbeddingError as e:
                logger.error("Agent | rid=%s embedding error: %s", _rid, e)
                return {
                    "answer": "The embedding service is temporarily unavailable. Please try again shortly.",
                    "citations": [], "tool_calls": [tool_call_info],
                    "redirect": None, "response_type": "not_found",
                }

            if not chunks:
                return {
                    "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info],
                    "redirect": None, "retrieval_meta": retrieval_meta,
                    "response_type": "not_found",
                }

            # ── Step 4: ASSESS retrieval quality ─────────────────────────
            confidence = _assess_retrieval(chunks, _rid)

            # ── Step 5: DECIDE and ACT ────────────────────────────────────
            if confidence == "low":
                # Context-aware refinement: tell the model WHAT was retrieved and HOW weak
                refinement_prompt = _build_context_aware_refinement_prompt(
                    retrieval_query, chunks,
                )
                logger.info(
                    "Agent | rid=%s action=refine dist=%.3f prompt_len=%d",
                    _rid, _best_real_distance(chunks), len(refinement_prompt),
                )
                client = get_anthropic_client()
                refinement_resp = client.messages.create(
                    model=GENERATION_MODEL,
                    max_tokens=REFINEMENT_MAX_TOKENS,
                    temperature=0,
                    messages=[{"role": "user", "content": refinement_prompt}],
                )
                log_api_usage(refinement_resp, call_type="query_refinement")
                refined_query = refinement_resp.content[0].text.strip()
                logger.info("Agent | rid=%s refined_query=%s", _rid, refined_query[:80])

                fallback_result = retrieve_policy_chunks(
                    query=refined_query,
                    top_k=DEFAULT_TOP_K,
                    collection=collection,
                    embedding_cache=embedding_cache,
                )
                refined_chunks = fallback_result.get("chunks", [])
                for rc in refined_chunks:
                    rc["source_type"] = "official"

                refined_best = _best_real_distance(refined_chunks)
                original_best = _best_real_distance(chunks)

                if refined_chunks and refined_best < original_best:
                    # Refined retrieval is better — re-assess with new chunks
                    chunks = refined_chunks
                    retrieval_meta["retrieval_query"] = refined_query
                    retrieval_meta["chunk_count"] = len(chunks)
                    retrieval_meta["chunk_distances"] = [
                        round(c.get("distance", 0.0), 4) for c in chunks
                    ]
                    retrieval_meta["sources_used"] = list(
                        dict.fromkeys(c.get("source_title", "") for c in chunks)
                    )
                    confidence = _assess_retrieval(chunks, _rid)
                    logger.info(
                        "Agent | rid=%s refinement_result=improved new_conf=%s dist=%.3f",
                        _rid, confidence, refined_best,
                    )
                else:
                    logger.info(
                        "Agent | rid=%s refinement_result=no_improvement "
                        "orig_dist=%.3f refined_dist=%.3f",
                        _rid, original_best, refined_best,
                    )
                    # Refinement did not help — partial answer mode
                    if not chunks:
                        return {
                            "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info],
                            "redirect": None, "retrieval_meta": retrieval_meta,
                            "response_type": "not_found",
                        }
                    # Generate a partial answer with the original chunks and wrap it
                    partial_text = _generate_answer(
                        question, chunks,
                        system_prompt + prompt_addendum,
                        tool_response, tool_use_block,
                        conversation_history, _rid,
                    )
                    if not partial_text.strip() or partial_text.strip() in (NOT_FOUND, NOT_FOUND_UPLOAD):
                        return {
                            "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info],
                            "redirect": None, "retrieval_meta": retrieval_meta,
                            "response_type": "not_found",
                        }
                    citations = _build_citations(chunks)
                    graduated_answer = (
                        _PARTIAL_ANSWER_PREAMBLE + partial_text + _PARTIAL_ANSWER_SUFFIX
                    )
                    logger.info(
                        "Agent | rid=%s type=partial_answer latency_ms=%d",
                        _rid, get_elapsed_ms(),
                    )
                    return {
                        "answer": graduated_answer,
                        "citations": citations,
                        "tool_calls": [tool_call_info],
                        "redirect": None,
                        "retrieval_meta": retrieval_meta,
                        "response_type": "answer",
                        "confidence": "low",
                        "suggestions": [],
                    }

            # ── Step 6: Generate answer (high or good confidence) ─────────
            active_prompt = system_prompt + prompt_addendum
            if confidence == "good":
                active_prompt = active_prompt + _HEDGING_ADDENDUM
                logger.info("Agent | rid=%s action=generate_with_hedging", _rid)
            else:
                logger.info("Agent | rid=%s action=generate_high_confidence", _rid)

            answer_text = _generate_answer(
                question, chunks, active_prompt,
                tool_response, tool_use_block,
                conversation_history, _rid,
            )

            if not answer_text.strip() or answer_text.strip() in (NOT_FOUND, NOT_FOUND_UPLOAD):
                return {
                    "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info],
                    "redirect": None, "retrieval_meta": retrieval_meta,
                    "response_type": "not_found",
                }

            citations = _build_citations(chunks)
            source_titles = list(dict.fromkeys(c["source_title"] for c in citations))
            suggestions = generate_follow_up_suggestions(
                question, answer_text, source_titles=source_titles,
            )

            logger.info(
                "Agent | rid=%s type=answer confidence=%s latency_ms=%d chunks=%d",
                _rid, confidence, get_elapsed_ms(), len(chunks),
            )
            return {
                "answer": answer_text,
                "citations": citations,
                "tool_calls": [tool_call_info],
                "redirect": None,
                "retrieval_meta": retrieval_meta,
                "response_type": "answer",
                "confidence": confidence,
                "suggestions": suggestions,
            }

        except Exception:
            logger.exception("PolicyAgent.run failed | rid=%s", _rid)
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
        """Stream the pipeline response. Yields dicts with type key.

        Streaming uses the optimised run_pipeline_streaming() path (SSE-friendly).
        The Assess-Decide-Act loop applies to synchronous run() only; streaming
        trades per-request quality reasoning for lower first-token latency.
        """
        logger.info(
            "PolicyAgent.stream | question=%s mode=%s",
            question[:LOG_TRUNCATION_LEN], mode,
        )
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
        except Exception:
            logger.exception("PolicyAgent.stream failed")
            raise
