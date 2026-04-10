"""Answer pipeline: tool-calling RAG with citation enforcement.

API calls per answerable question (worst case):
1. Tool selection          — Anthropic (choose retrieve tool + formulate query)
2. Context scope check     — Anthropic (10-token yes/no, only if ambiguous + history)
3. Query refinement        — Anthropic (60-token rewrite, only if weak retrieval distance)
4. Answer generation       — Anthropic (main response with citations)
5. Follow-up suggestions   — Anthropic (120-token suggestion list)
6. Embedding               — OpenAI (query embedding for retrieval)
7. Embedding (round 2)     — OpenAI (only if query refinement triggered)

Worst case: 5 Anthropic + 2 OpenAI = 7 API calls per question.
Typical case: 3 Anthropic + 1 OpenAI = 4 API calls.
"""

from __future__ import annotations

import functools
import json
import logging
import re
import time
from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING

import anthropic
import openai
from dotenv import load_dotenv

if TYPE_CHECKING:
    import chromadb

from src.clients import get_anthropic_client
from src.constants import (
    ANSWER_GENERATION_MAX_TOKENS,
    DEFAULT_TOP_K,
    DISTANCE_SENTINEL,
    EMBEDDING_MODEL,
    GENERATION_MODEL,
    HISTORY_SCOPE_CHECK,
    MAX_QUESTION_CHARS,
    MAX_SUGGESTION_CHARS,
    NOT_FOUND_RESPONSE,
    NOT_FOUND_UPLOAD_RESPONSE,
    SCOPE_CHECK_MAX_TOKENS,
    SCOPE_CONTENT_TRUNCATION,
    SUGGESTION_MAX_TOKENS,
    SUGGESTION_TIMEOUT,
    UPLOAD_DISTANCE_THRESHOLD,
    UPLOAD_TOP_K,
)
from src.exceptions import APIAuthenticationError, APIServiceError, EmbeddingError
from src.logging_utils import get_elapsed_ms, log_api_usage, new_request_id
from src.pipeline_helpers import (
    build_answer_messages,
    check_scope_gate,
    handle_clarification_tool,
    make_tool_selection_call,
    parse_tool_response,
    retrieve_chunks_for_query,
)
from src.retrieval import retrieve_policy_chunks

load_dotenv()

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent


@functools.lru_cache(maxsize=1)
def _load_system_prompt() -> str:
    """Load and cache the system policy prompt from disk (read once per process)."""
    path = REPO_ROOT / "prompts" / "system_policy.txt"
    return path.read_text(encoding="utf-8").strip()


# Public aliases — eval scripts import these names
NOT_FOUND = NOT_FOUND_RESPONSE
NOT_FOUND_UPLOAD = NOT_FOUND_UPLOAD_RESPONSE

_GENERATION_MODEL = GENERATION_MODEL
_EMBEDDING_MODEL = EMBEDDING_MODEL
_SCOPE_MODEL = GENERATION_MODEL

# ---------------------------------------------------------------------------
# Greeting / help intent — deterministic, no retrieval
# ---------------------------------------------------------------------------
_GREETING_RE = re.compile(
    r"^(?:hi|hello|hey|howdy|greetings|good\s+(?:morning|afternoon|evening))"
    r"(?:\s+there)?[!.\s]*$",
    re.IGNORECASE,
)
_HELP_RE = re.compile(
    r"^(?:help|help\s+me|what\s+can\s+you\s+do|how\s+can\s+you\s+help(?:\s+me)?"
    r"|what\s+do\s+you\s+do|how\s+do\s+you\s+work"
    r"|what\s+can\s+i\s+ask(?:\s+you)?|what\s+are\s+you|who\s+are\s+you)[?!.\s]*$",
    re.IGNORECASE,
)

GREETING_RESPONSE = (
    "I\u2019m the UNC Charlotte Academic Policy Assistant. "
    "I can answer questions about official university academic policies, including:\n\n"
    "- **Grading** and **GPA** calculation\n"
    "- **Withdrawal** policies\n"
    "- **Academic standing** (probation and suspension)\n"
    "- **Graduation** requirements\n"
    "- **Course registration** (add/drop, auditing, enrollment)\n"
    "- **Transfer credit** (accepting credits from other schools)\n"
    "- **Academic calendar** (semesters, deadlines, Reading Day)\n"
    "- **Declaring a major** (when and how to choose your program)\n\n"
    "Here are some questions you can try:\n"
    '- "What is the add/drop deadline?"\n'
    '- "How is GPA calculated for undergraduate students?"\n'
    '- "How many transfer credits can I bring from a community college?"\n'
    '- "What does academic probation mean?"\n'
    '- "When must I declare a major?"'
)

# Central redirect catalog — maps topic keys to office name + canonical URL.
# Returned via API as part of the response dict; frontend renders as redirect cards.
REDIRECT_CATALOG: dict[str, dict[str, str]] = {
    "isso": {
        "office": "International Student & Scholar Office (ISSO)",
        "url": "https://isso.charlotte.edu/",
    },
    "financial_aid": {
        "office": "Office of Financial Aid",
        "url": "https://financialaid.charlotte.edu/",
    },
    "student_accounts": {
        "office": "Student Accounts / Bursar's Office",
        "url": "https://studentaccounts.charlotte.edu/",
    },
    "housing": {
        "office": "Housing and Residence Life",
        "url": "https://housing.charlotte.edu/",
    },
}


def _oos_refusal(catalog_key: str, topic_desc: str) -> str:
    """Build a refusal message referencing the REDIRECT_CATALOG entry."""
    entry = REDIRECT_CATALOG[catalog_key]
    return (
        "This question is outside the scope of this academic policy assistant. "
        f"For {topic_desc}, please contact the {entry['office']}."
    )


# ---------------------------------------------------------------------------
# Policy scope gate — keyword-based pre-filter applied before retrieval
# ---------------------------------------------------------------------------

_OOS_REDIRECT_REFUSAL = (
    "This question is outside the scope of this academic policy assistant. "
    "Please contact the appropriate UNC Charlotte office for assistance."
)

_OOS_GENERIC_REFUSAL = (
    "This assistant only supports UNC Charlotte academic policy questions "
    "grounded in approved university sources. It does not act as a general "
    "document-chat assistant."
)

# Each entry: (list-of-phrases, refusal-message, catalog_key)
_OOS_RULES: list[tuple[list[str], str, str | None]] = [
    (
        ["immigration", "sevis", "isso"],
        _oos_refusal("isso", "immigration, visa, or ISSO-related topics"),
        "isso",
    ),
    (
        ["financial aid", "fafsa", "scholarship"],
        _oos_refusal("financial_aid", "financial aid inquiries"),
        "financial_aid",
    ),
    (
        ["tuition", "payment deadline", "billing", "due date",
         "student accounts", "bursar"],
        _oos_refusal("student_accounts", "tuition, billing, or payment questions"),
        "student_accounts",
    ),
    (
        ["refund"],
        _oos_refusal("student_accounts", "refund inquiries"),
        "student_accounts",
    ),
    (
        ["housing", "dorm", "residence hall", "meal plan", "dining"],
        _oos_refusal("housing", "housing or dining questions"),
        "housing",
    ),
    (
        ["medical advice", "health care", "healthcare", "medical treatment",
         "mental health counseling", "counseling", "mental health"],
        _OOS_REDIRECT_REFUSAL,
        None,
    ),
    (
        ["parking", "transportation", "shuttle", "bus",
         "student clubs", "student organizations",
         "recreation", "gym", "intramural"],
        _OOS_REDIRECT_REFUSAL,
        None,
    ),
]

# Short tokens that need word-boundary matching to avoid false positives
# (e.g. "opt" must not match "option", "grant" must not match "granted")
# opt/cpt/visa get a dedicated ISSO redirect; grant/loan are generic OOS
_OOS_WORDS_ISSO_RE = re.compile(r"\b(?:opt|cpt|visa)\b", re.IGNORECASE)
_OOS_WORDS_GENERIC_RE = re.compile(r"\b(?:grants?|loans?)\b", re.IGNORECASE)

_NOT_FOUND_PHRASES = [
    "dress code",
    "parking ticket", "parking fine",
    "library late fee", "library fee",
]

# Generic upload-about queries — user asks about the PDF itself, not an academic policy topic.
# These patterns match queries whose INTENT is to discuss the upload, not queries that
# mention "uploaded PDF" while asking about a specific academic policy topic.
_GENERIC_UPLOAD_PHRASES = [
    "talk about the uploaded",
    "tell me about the uploaded",
    "tell me about this pdf",
    "tell me about this document",
    "tell me about the pdf",
    "tell me about the document",
    "summarize the uploaded",
    "summarize the pdf",
    "summarize the document",
    "summarize the file",
    "summarize this pdf",
    "summarize this document",
    "what is in the pdf",
    "what's in the pdf",
    "what is in this pdf",
    "what's in this pdf",
    "what is in the document",
    "what's in the document",
    "what is in this document",
    "what is in the file",
    "what is this pdf",
    "what is this document about",
    "what is this document",
    "what is this pdf about",
    "describe the uploaded",
    "describe this pdf",
    "describe this document",
    "read the uploaded",
    "tell me what the pdf says",
    "tell me what the document says",
    "tell me what this pdf says",
    "tell me what this document says",
]


def classify_query_scope(
    question: str,
    conversation_history: list[dict] | None = None,
) -> tuple[str, str, str | None]:
    """Classify a question before retrieval.

    Two-layer gate: deterministic keyword/regex matching (layer 1) followed
    by a lightweight LLM check when conversation history makes the intent
    ambiguous (layer 2). Layer 2 only fires for word-boundary OOS matches
    that conversation context might override.

    Returns:
        (label, refusal_message, catalog_key) where label is one of:
        - ``"allowed"`` — proceed to retrieval
        - ``"greeting"`` — user sent hello/help
        - ``"not_found_topic"`` — topic known absent from corpus
        - ``"out_of_scope_refusal"`` — outside policy domain
        - ``"input_invalid"`` — too long or empty input
    """
    # Sanitize unicode line separators and null bytes before any processing
    question = question.replace("\u2028", " ").replace("\u2029", " ").replace("\x00", "")

    # Input length guard — reject excessively long inputs
    if len(question) > MAX_QUESTION_CHARS:
        return (
            "input_invalid",
            "Your question is too long. Please keep questions under "
            "500 characters for accurate policy answers.",
            None,
        )

    stripped = question.strip()
    lower = stripped.lower()

    # 0) Greeting / help intent — no retrieval needed
    if _GREETING_RE.match(stripped) or _HELP_RE.match(stripped):
        return "greeting", "", None

    # B) Not-found topics — checked first (most specific)
    for phrase in _NOT_FOUND_PHRASES:
        if phrase in lower:
            return "not_found_topic", "", None

    # A) Out-of-scope refusal — phrase rules
    for phrases, msg, catalog_key in _OOS_RULES:
        for phrase in phrases:
            if phrase in lower:
                return "out_of_scope_refusal", msg, catalog_key

    # A-cont.) Out-of-scope refusal — word-boundary tokens (context-overridable)
    if _OOS_WORDS_ISSO_RE.search(question):
        if not conversation_history or not _context_scope_check(
            question, conversation_history
        ):
            return (
                "out_of_scope_refusal",
                _oos_refusal("isso", "immigration, visa, or ISSO-related topics"),
                "isso",
            )
        # context overrides — fall through to allowed
    if _OOS_WORDS_GENERIC_RE.search(question):
        if not conversation_history or not _context_scope_check(
            question, conversation_history
        ):
            return "out_of_scope_refusal", _OOS_REDIRECT_REFUSAL, None
        # context overrides — fall through to allowed

    # A-cont.) Generic upload-about queries — not an academic policy topic
    for phrase in _GENERIC_UPLOAD_PHRASES:
        if phrase in lower:
            return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None

    # C) Allowed
    return "allowed", "", None


def _context_scope_check(
    question: str,
    conversation_history: list[dict] | None = None,
) -> bool:
    """Returns True if question is in scope given conversation context.

    Only called when keyword gate passes but context may change meaning.
    Uses a minimal API call — max_tokens=10, no tools.
    """
    if not conversation_history:
        return True  # no history, trust keyword gate result

    history = conversation_history[-HISTORY_SCOPE_CHECK:]
    context_str = "\n".join(
        f"{m['role'].upper()}: {m['content'][:SCOPE_CONTENT_TRUNCATION]}"
        for m in history
    )
    safe_question = (
        question[:MAX_QUESTION_CHARS]
        .replace("\n", " ").replace("\r", "")
        .replace("\u2028", " ").replace("\u2029", " ").replace("\x00", "")
        .strip()
    )
    prompt = (
        f"Conversation so far:\n{context_str}\n\n"
        f"New question: {safe_question}\n\n"
        f"Is this question about UNC Charlotte academic policies "
        f"(grading, GPA, academic standing, graduation, grade appeals)? "
        f"Reply with only: yes or no"
    )
    try:
        client = get_anthropic_client()
        response = client.messages.create(
            model=_SCOPE_MODEL,
            max_tokens=SCOPE_CHECK_MAX_TOKENS,
            temperature=0,
            messages=[{"role": "user", "content": prompt}]
        )
        log_api_usage(response, call_type="scope_check")
        answer = response.content[0].text.strip().lower()
        return answer.startswith("yes")
    except (anthropic.APIError, anthropic.APIConnectionError) as e:
        logger.warning("Context scope check failed, allowing by default: %s", e)
        return True  # Fail open: if scope check breaks, allow the query through


# ---------------------------------------------------------------------------
# Multimodal helpers — keep run_pipeline as orchestrator
# ---------------------------------------------------------------------------

def _format_context(chunks: list[dict]) -> str:
    """Format chunks into a labeled context string for the model."""
    parts = []
    for chunk in chunks:
        if chunk.get("source_type") == "user_upload":
            header = (
                f"[User Upload \u2014 {chunk.get('filename', 'uploaded.pdf')} "
                f"\u2014 {chunk['page_or_anchor']}]"
            )
        else:
            _page = chunk["page_or_anchor"]
            if _page:
                header = (
                    f"[Official UNC Source: {chunk['source_title']} \u2014 "
                    f"{chunk['section']} \u2014 "
                    f"{_page}]"
                )
            else:
                header = (
                    f"[Official UNC Source: {chunk['source_title']} \u2014 "
                    f"{chunk['section']}]"
                )
        parts.append(f"{header}\n{chunk['text']}")
    return "\n\n".join(parts)


def _build_citations(chunks: list[dict]) -> list[dict]:
    """Build deduplicated citation list from chunks, respecting source_type."""
    seen: set[tuple] = set()
    citations: list[dict] = []
    for chunk in chunks:
        if chunk.get("source_type") == "user_upload":
            key = ("user_upload", chunk.get("filename", ""), chunk["page_or_anchor"])
        else:
            key = (chunk["source_title"], chunk["section"], chunk["page_or_anchor"])
        if key in seen:
            continue
        seen.add(key)
        if chunk.get("source_type") == "user_upload":
            citations.append({
                "source_id": "user_upload",
                "source_title": "User Upload",
                "official_url": "",
                "section": chunk.get("filename", "uploaded.pdf"),
                "page_or_anchor": chunk["page_or_anchor"],
                "source_type": "user_upload",
                "filename": chunk.get("filename", ""),
                "source_text": chunk.get("text", ""),
                "citation": (
                    f"User Upload \u2014 "
                    f"{chunk.get('filename', '')} \u2014 "
                    f"{chunk['page_or_anchor']}"
                ),
            })
        else:
            citations.append({
                "source_id": chunk.get("source_id", ""),
                "source_title": chunk["source_title"],
                "official_url": chunk.get("official_url", ""),
                "section": chunk["section"],
                "page_or_anchor": chunk["page_or_anchor"],
                "source_type": "official",
                "source_text": chunk.get("text", ""),
                "citation": (
                    f"{chunk['source_title']} \u2014 "
                    f"{chunk['section']} \u2014 "
                    f"{chunk['page_or_anchor']}"
                ),
            })
    return citations


def _retrieve_upload_chunks(
    query: str,
    upload_collection: chromadb.Collection | None,
    upload_filename: str,
    embedding_cache: dict[str, list[float]] | None = None,
) -> list[dict]:
    """Retrieve chunks from an upload collection, tag them, and filter by relevance."""
    if upload_collection is None:
        return []
    try:
        if upload_collection.count() == 0:
            return []
    except Exception as e:  # Intentional broad catch: Chroma has no clean base exception
        logger.debug("Upload collection count check failed: %s", e)
        return []
    try:
        result = retrieve_policy_chunks(
            query=query, top_k=UPLOAD_TOP_K,
            collection=upload_collection,
            embedding_cache=embedding_cache,
        )
        upload_chunks = result.get("chunks", [])
        # DEBUG: log raw upload retrieval before filtering
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Upload retrieval | query=%r top_k=5 raw_chunks=%d threshold=%.2f",
                query, len(upload_chunks), UPLOAD_DISTANCE_THRESHOLD,
            )
            for _i, _uc in enumerate(upload_chunks):
                logger.debug(
                    "  upload_chunk[%d] dist=%.4f | %s / %s",
                    _i,
                    _uc.get("distance", float("nan")),
                    _uc.get("section", ""),
                    _uc.get("page_or_anchor", ""),
                )
        # Filter by distance threshold — drop weak matches
        pre_filter_count = len(upload_chunks)
        upload_chunks = [
            uc for uc in upload_chunks
            if uc.get("distance", DISTANCE_SENTINEL) <= UPLOAD_DISTANCE_THRESHOLD
        ]
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Upload threshold filter | before=%d after=%d (dropped %d)",
                pre_filter_count, len(upload_chunks), pre_filter_count - len(upload_chunks),
            )
        for uc in upload_chunks:
            uc["source_type"] = "user_upload"
            uc["source_title"] = "User Upload"
            uc["official_url"] = ""
            uc["filename"] = upload_filename
        if not upload_chunks:
            logger.info("Upload chunks dropped: all below relevance threshold.")
        return upload_chunks
    except (openai.OpenAIError, Exception) as e:  # Broad catch includes Chroma errors
        logger.warning("Upload chunk retrieval failed: %s", e)
        return []


def run_pipeline(
    question: str,
    top_k_override: int | None = None,
    collection: chromadb.Collection | None = None,
    embedding_cache: dict[str, list[float]] | None = None,
    upload_collection: chromadb.Collection | None = None,
    upload_filename: str = "",
    mode: str = "official",
    conversation_history: list[dict] | None = None,
) -> dict:
    """Run the full RAG answer pipeline: scope gate, tool selection,
    retrieval (with optional two-round refinement), and answer generation.

    Returns a dict with keys: answer, citations, tool_calls, redirect,
    response_type, and optionally retrieval_meta and suggestions.
    response_type is one of: greeting, not_found, refusal, clarification,
    input_invalid, or answer.
    """
    _t0 = time.perf_counter()
    _rid = new_request_id()
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD

    # 1. Scope gate
    scope_result = check_scope_gate(
        question, mode, conversation_history,
        classify_fn=classify_query_scope,
        greeting_response=GREETING_RESPONSE,
        redirect_catalog=REDIRECT_CATALOG,
    )
    if scope_result is not None:
        logger.info(
            "pipeline | rid=%s scope=%s latency_ms=%d q=%s",
            _rid, scope_result.get("response_type", "unknown"),
            get_elapsed_ms(), question[:60],
        )
        return scope_result

    # 2. Tool selection
    system_prompt = _load_system_prompt()
    response = make_tool_selection_call(question, system_prompt, conversation_history)

    # 3. Parse tool response
    tool_use_block, tool_call_info = parse_tool_response(response)
    if tool_use_block is None:
        return {"answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}

    # 4. Clarification
    if tool_use_block.name == "clarify_question":
        return handle_clarification_tool(tool_use_block.input, tool_call_info)

    # 5. Unknown tool
    if tool_use_block.name != "retrieve_policy_chunks":
        logger.warning("Unexpected tool name: %s", tool_use_block.name)
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}

    # 6. Retrieve chunks
    retrieval_query = tool_use_block.input["query"]
    try:
        all_chunks, retrieval_meta, prompt_addendum = retrieve_chunks_for_query(
            retrieval_query=retrieval_query,
            mode=mode,
            top_k_override=top_k_override,
            tool_input_top_k=tool_use_block.input.get("top_k", DEFAULT_TOP_K),
            collection=collection,
            embedding_cache=embedding_cache,
            upload_collection=upload_collection,
            upload_filename=upload_filename,
            retrieve_upload_fn=_retrieve_upload_chunks,
        )
    except EmbeddingError as e:
        logger.error("Embedding service unavailable: %s", e)
        return {"answer": "The embedding service is temporarily unavailable. Please try again shortly.", "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}

    logger.info("Pipeline retrieval chunks=%d best_dist=%.3f latency=%.3fs", len(all_chunks), all_chunks[0]["distance"] if all_chunks else -1, time.perf_counter() - _t0)

    if not all_chunks:
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}

    # 7. Build context and answer messages
    active_prompt = system_prompt + prompt_addendum
    context_string = _format_context(all_chunks)
    answer_messages = build_answer_messages(
        question, response, tool_use_block, context_string, conversation_history,
    )

    # 8. Generate answer (non-streaming)
    client = get_anthropic_client()
    try:
        follow_up = client.messages.create(
            model=_GENERATION_MODEL,
            system=active_prompt,
            messages=answer_messages,
            max_tokens=ANSWER_GENERATION_MAX_TOKENS,
            temperature=0,
        )
    except anthropic.AuthenticationError as e:
        logger.error("Anthropic authentication failed (follow-up): %s", e)
        raise APIAuthenticationError(
            "Service configuration error — API key may be missing or invalid."
        ) from e
    except anthropic.RateLimitError as e:
        logger.warning("Anthropic rate limit (follow-up): %s", e)
        raise APIServiceError("Service busy. Please try again in a moment.") from e
    except anthropic.APIStatusError as e:
        logger.error("Anthropic API status %s (follow-up): %s", e.status_code, e)
        raise APIServiceError("Service temporarily unavailable.") from e
    except anthropic.APIConnectionError as e:
        logger.error("Anthropic authentication failed (follow-up): %s", e)
        raise APIServiceError("Cannot reach the AI service.") from e

    log_api_usage(follow_up, call_type="answer")

    # 9. Extract text answer
    answer_text = ""
    for block in follow_up.content:
        if block.type == "text":
            answer_text = block.text
            break

    # 10. Not-found contract
    if answer_text.strip() in (NOT_FOUND, NOT_FOUND_UPLOAD) or not answer_text.strip():
        logger.info(
            "pipeline | rid=%s type=not_found latency_ms=%d q=%s",
            _rid, get_elapsed_ms(), question[:60],
        )
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}

    # 11. Citations and suggestions
    citations = _build_citations(all_chunks)
    _source_titles = list(dict.fromkeys(c["source_title"] for c in citations))
    suggestions = generate_follow_up_suggestions(question, answer_text, source_titles=_source_titles)

    logger.info(
        "pipeline | rid=%s type=answer latency_ms=%d chunks=%d q=%s",
        _rid, get_elapsed_ms(), len(all_chunks), question[:60],
    )
    return {"answer": answer_text, "citations": citations, "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "answer", "suggestions": suggestions}


def answer_question(question: str) -> str:
    """Convenience wrapper: returns only the answer string from *run_pipeline*."""
    return run_pipeline(question)["answer"]


def generate_follow_up_suggestions(
    question: str, answer: str, *, source_titles: list[str] | None = None,
) -> list[str]:
    """Generate follow-up question suggestions for a given Q&A pair.

    Makes a lightweight API call with max_tokens=SUGGESTION_MAX_TOKENS (120)
    and a SUGGESTION_TIMEOUT (10s) deadline.
    Returns up to 2 short suggestion strings (each ≤ 100 characters), or []
    on any failure — never raises.
    """
    try:
        source_ctx = ""
        if source_titles:
            source_ctx = (
                f"\n\nThe answer was sourced from: {', '.join(source_titles)}. "
                "Stay within these topic areas."
            )
        client = get_anthropic_client()
        response = client.messages.create(
            model=_GENERATION_MODEL,
            system=(
                "You are helping a student explore UNC Charlotte academic policies. "
                "Given the question and answer below, suggest exactly 2 follow-up questions. "
                "CRITICAL RULES: "
                "(1) Each suggestion must be directly answerable from the SAME source documents "
                "that were used to answer the original question. "
                "(2) Suggestions must stay within the same policy topic — if the answer was about "
                "grading, suggest grading-related follow-ups. If about academic standing, suggest "
                "academic standing follow-ups. "
                "(3) Do NOT suggest questions about specific courses, specific departments, "
                "prerequisites, financial aid, housing, immigration, or anything outside academic policies. "
                "(4) Keep each suggestion under 100 characters. "
                "Return ONLY a JSON array of 2 strings."
            ),
            messages=[{
                "role": "user",
                "content": f"Question: {question}\n\nAnswer: {answer}{source_ctx}",
            }],
            max_tokens=SUGGESTION_MAX_TOKENS,
            timeout=SUGGESTION_TIMEOUT,
            temperature=0,
        )
        log_api_usage(response, call_type="suggestion")
        raw = response.content[0].text.strip()
        suggestions = json.loads(raw)
        if not isinstance(suggestions, list):
            return []
        return [s for s in suggestions if isinstance(s, str) and s.strip() and len(s.strip()) <= MAX_SUGGESTION_CHARS][:2]
    except Exception as e:  # Intentional broad catch: never-raise contract, suggestions are best-effort
        logger.debug("Failed to generate follow-up suggestions: %s", e)
        return []


def run_pipeline_streaming(
    question: str,
    top_k_override: int | None = None,
    collection: chromadb.Collection | None = None,
    embedding_cache: dict[str, list[float]] | None = None,
    upload_collection: chromadb.Collection | None = None,
    upload_filename: str = "",
    mode: str = "official",
    conversation_history: list[dict] | None = None,
) -> Generator[dict, None, None]:
    """Streaming variant of run_pipeline(). A generator that yields dicts.

    Early-exit paths yield a single ``{"type": "complete", ...}`` with
    the same keys as run_pipeline().

    Retrieval paths yield in order:
        ``{"type": "meta", ...}``  — citations, retrieval_meta, tool_calls
        ``{"type": "token", "text": str}``  — one per streaming delta
        ``{"type": "done", ...}``  — stream complete or failed mid-way
    """
    _t0 = time.perf_counter()
    _rid = new_request_id()
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD

    # 1. Scope gate — same helper as run_pipeline()
    scope_result = check_scope_gate(
        question, mode, conversation_history,
        classify_fn=classify_query_scope,
        greeting_response=GREETING_RESPONSE,
        redirect_catalog=REDIRECT_CATALOG,
    )
    if scope_result is not None:
        logger.info(
            "pipeline | rid=%s scope=%s latency_ms=%d q=%s",
            _rid, scope_result.get("response_type", "unknown"),
            get_elapsed_ms(), question[:60],
        )
        yield {"type": "complete", **scope_result}
        return

    # 2. Tool selection — same helper as run_pipeline()
    system_prompt = _load_system_prompt()
    response = make_tool_selection_call(question, system_prompt, conversation_history)

    # 3. Parse tool response
    tool_use_block, tool_call_info = parse_tool_response(response)
    if tool_use_block is None:
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}
        return

    # 4. Clarification
    if tool_use_block.name == "clarify_question":
        result = handle_clarification_tool(tool_use_block.input, tool_call_info)
        yield {"type": "complete", **result}
        return

    # 5. Unknown tool
    if tool_use_block.name != "retrieve_policy_chunks":
        logger.warning("Unexpected tool name: %s", tool_use_block.name)
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}
        return

    # 6. Retrieve chunks — same helper as run_pipeline()
    retrieval_query = tool_use_block.input["query"]
    try:
        all_chunks, retrieval_meta, prompt_addendum = retrieve_chunks_for_query(
            retrieval_query=retrieval_query,
            mode=mode,
            top_k_override=top_k_override,
            tool_input_top_k=tool_use_block.input.get("top_k", DEFAULT_TOP_K),
            collection=collection,
            embedding_cache=embedding_cache,
            upload_collection=upload_collection,
            upload_filename=upload_filename,
            retrieve_upload_fn=_retrieve_upload_chunks,
        )
    except EmbeddingError as e:
        logger.error("Embedding service unavailable (streaming): %s", e)
        yield {"type": "complete", "answer": "The embedding service is temporarily unavailable. Please try again shortly.", "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}
        return

    if not all_chunks:
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}
        return

    # 7. Build context, citations, and answer messages
    active_prompt = system_prompt + prompt_addendum
    context_string = _format_context(all_chunks)
    citations = _build_citations(all_chunks)
    answer_messages = build_answer_messages(
        question, response, tool_use_block, context_string, conversation_history,
    )

    # 8. Stream the answer generation (this part differs from run_pipeline)
    client = get_anthropic_client()
    _meta_yielded = False
    _full_answer = ""
    try:
        with client.messages.stream(
            model=_GENERATION_MODEL,
            system=active_prompt,
            messages=answer_messages,
            max_tokens=ANSWER_GENERATION_MAX_TOKENS,
            temperature=0,
        ) as stream:
            yield {
                "type": "meta",
                "citations": citations,
                "retrieval_meta": retrieval_meta,
                "tool_calls": [tool_call_info],
                "response_type": "answer",
                "redirect": None,
            }
            _meta_yielded = True
            for delta in stream.text_stream:
                _full_answer += delta
                yield {"type": "token", "text": delta}

        log_api_usage(stream.get_final_message(), call_type="answer_stream")
        _stripped = _full_answer.strip()
        if _stripped in (NOT_FOUND, NOT_FOUND_UPLOAD) or not _stripped:
            logger.info(
                "pipeline | rid=%s type=not_found latency_ms=%d q=%s",
                _rid, get_elapsed_ms(), question[:60],
            )
            yield {"type": "done", "full_answer": not_found_str, "response_type": "not_found", "citations": []}
        else:
            _source_titles = list(dict.fromkeys(c["source_title"] for c in citations))
            _suggestions = generate_follow_up_suggestions(question, _full_answer, source_titles=_source_titles)
            logger.info(
                "pipeline | rid=%s type=answer latency_ms=%d chunks=%d q=%s",
                _rid, get_elapsed_ms(), len(all_chunks), question[:60],
            )
            yield {"type": "done", "full_answer": _full_answer, "response_type": "answer", "citations": citations, "suggestions": _suggestions}

    except Exception as e:  # Intentional broad catch: streaming fallback must not crash the UI
        logger.exception("Streaming generation failed: %s", e)
        if not _meta_yielded:
            try:
                _fallback = run_pipeline(
                    question,
                    top_k_override=top_k_override,
                    collection=collection,
                    embedding_cache=embedding_cache,
                    upload_collection=upload_collection,
                    upload_filename=upload_filename,
                    mode=mode,
                    conversation_history=conversation_history,
                )
                yield {"type": "complete", **_fallback}
            except Exception as e2:  # Intentional broad catch: last-resort fallback
                logger.exception("Fallback run_pipeline also failed: %s", e2)
                yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}
        else:
            _stripped = _full_answer.strip()
            _ok = _stripped and _stripped not in (NOT_FOUND, NOT_FOUND_UPLOAD)
            yield {
                "type": "done",
                "full_answer": _full_answer if _ok else not_found_str,
                "response_type": "answer" if _ok else "not_found",
                "citations": citations if _ok else [],
            }
