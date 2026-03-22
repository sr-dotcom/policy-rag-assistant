"""Answer pipeline: tool-calling RAG with citation enforcement."""

import functools
import json
import logging
import re
from collections.abc import Generator
from pathlib import Path

import anthropic
import openai
from dotenv import load_dotenv

from src.clients import get_anthropic_client, get_openai_client
from src.exceptions import APIAuthenticationError, APIServiceError
from src.constants import (
    ANSWER_GENERATION_MAX_TOKENS,
    FALLBACK_TOP_K,
    HISTORY_ANSWER_GENERATION,
    HISTORY_SCOPE_CHECK,
    HISTORY_TOOL_SELECTION,
    MAX_QUESTION_CHARS,
    REFINEMENT_MAX_TOKENS,
    SCOPE_CHECK_MAX_TOKENS,
    SCOPE_CONTENT_TRUNCATION,
    SUGGESTION_MAX_TOKENS,
    SUGGESTION_TIMEOUT,
    TOOL_SELECTION_MAX_TOKENS,
    UPLOAD_DISTANCE_GAP,
    UPLOAD_DISTANCE_THRESHOLD,
    UPLOAD_TOP_K,
    WEAK_RETRIEVAL_THRESHOLD,
)
from src.retrieval import retrieve_policy_chunks
from src.tool_schema import TOOLS

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent


@functools.lru_cache(maxsize=1)
def _load_system_prompt() -> str:
    """Load and cache the system policy prompt from disk (read once per process)."""
    path = REPO_ROOT / "prompts" / "system_policy.txt"
    return path.read_text(encoding="utf-8").strip()


NOT_FOUND = "Not Found in official sources."
NOT_FOUND_UPLOAD = "Not Found in uploaded PDF."

_GENERATION_MODEL = "claude-sonnet-4-20250514"
_EMBEDDING_MODEL = "text-embedding-3-small"
_SCOPE_MODEL = _GENERATION_MODEL

_MAX_QUESTION_CHARS = MAX_QUESTION_CHARS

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
    "- **Incomplete grades**\n"
    "- **Academic integrity**\n"
    "- **Academic standing** (probation and suspension)\n"
    "- **Graduation** academic rules\n\n"
    "Here are some questions you can try:\n"
    '- "What is the grade replacement limit?"\n'
    '- "How is GPA calculated for undergraduate students?"\n'
    '- "What is the policy for withdrawal?"\n'
    '- "What does academic probation mean?"\n'
    '- "What are the Latin honors GPA requirements?"'
)

# Central redirect catalog — maps topic keys to office name + canonical URL.
# app.py renders these as clickable st.link_button links in the UI.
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
        ["housing", "dorm", "residence hall", "meal plan"],
        _oos_refusal("housing", "housing or dining questions"),
        "housing",
    ),
    (
        ["medical advice", "health care", "healthcare", "medical treatment",
         "mental health counseling"],
        _OOS_REDIRECT_REFUSAL,
        None,
    ),
]

# Short tokens that need word-boundary matching to avoid false positives
# (e.g. "opt" must not match "option", "grant" must not match "granted")
# opt/cpt/visa get a dedicated ISSO redirect (REDIR-03); grant/loan are generic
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

    Returns ``(label, refusal_message, catalog_key)`` where *label* is one of
    ``"allowed"``, ``"out_of_scope_refusal"``, or ``"not_found_topic"``.
    *refusal_message* is only meaningful when label is
    ``"out_of_scope_refusal"``.  *catalog_key* is a REDIRECT_CATALOG key (or
    None) for out_of_scope_refusal; None for all other labels.
    """
    # Input length guard — reject excessively long inputs
    if len(question) > _MAX_QUESTION_CHARS:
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

    # Layer 2: context-aware check when history exists
    if conversation_history:
        if not _context_scope_check(question, conversation_history):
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
    prompt = (
        f"Conversation so far:\n{context_str}\n\n"
        f"New question: {question}\n\n"
        f"Is this question about UNC Charlotte academic policies "
        f"(grading, GPA, academic standing, graduation, grade appeals)? "
        f"Reply with only: yes or no"
    )
    try:
        client = get_anthropic_client()
        response = client.messages.create(
            model=_SCOPE_MODEL,
            max_tokens=SCOPE_CHECK_MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}]
        )
        answer = response.content[0].text.strip().lower()
        return answer.startswith("yes")
    except (anthropic.APIError, anthropic.APIConnectionError) as e:
        logger.warning("Context scope check failed, allowing by default: %s", e)
        return True  # Fail open: if scope check breaks, allow the query through


# ---------------------------------------------------------------------------
# Multimodal helpers — keep run_pipeline as orchestrator
# ---------------------------------------------------------------------------

_UPLOAD_ONLY_PROMPT_ADDENDUM = (
    "\n\nYou are answering from a user-uploaded UNC Charlotte PDF only. "
    "The context passages below come from this uploaded document. "
    "When citing, use the format: [User Upload \u2014 <filename> \u2014 Page N]. "
    "If the uploaded document does not contain sufficient information to answer, "
    "respond with exactly: Not Found in uploaded PDF."
)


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
                "citation": (
                    f"{chunk['source_title']} \u2014 "
                    f"{chunk['section']} \u2014 "
                    f"{chunk['page_or_anchor']}"
                ),
            })
    return citations


_UPLOAD_DISTANCE_THRESHOLD = UPLOAD_DISTANCE_THRESHOLD
_UPLOAD_DISTANCE_GAP = UPLOAD_DISTANCE_GAP
_WEAK_RETRIEVAL_THRESHOLD = WEAK_RETRIEVAL_THRESHOLD

def _retrieve_upload_chunks(
    query: str, upload_collection, upload_filename: str, embedding_cache=None,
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
                query, len(upload_chunks), _UPLOAD_DISTANCE_THRESHOLD,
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
            if uc.get("distance", 999) <= _UPLOAD_DISTANCE_THRESHOLD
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
    collection=None,         # forwarded to retrieve_policy_chunks (PERF-01)
    embedding_cache=None,    # forwarded to retrieve_policy_chunks (PERF-02)
    upload_collection=None,  # ephemeral Chroma collection for uploaded PDF
    upload_filename: str = "",  # original filename for citation labeling
    mode: str = "official",  # "official" or "upload"
    conversation_history: list[dict] | None = None,
) -> dict:
    """Run the full RAG answer pipeline for a given question.

    Returns a dict with keys ``answer``, ``citations``, ``tool_calls``,
    ``redirect``, and ``response_type``.  ``response_type`` is one of
    ``"greeting"``, ``"not_found"``, ``"refusal"``, or ``"answer"``.
    """
    # 0. Scope gate — short-circuit before ANY retrieval (official or upload)
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD
    scope, refusal_msg, catalog_key = classify_query_scope(
        question, conversation_history=conversation_history,
    )
    if scope == "greeting":
        logger.info("Scope gate: greeting for question: %s", question[:80])
        return {"answer": GREETING_RESPONSE, "citations": [], "tool_calls": [], "redirect": None, "response_type": "greeting"}
    if scope == "not_found_topic":
        logger.info("Scope gate: not_found_topic for question: %s", question[:80])
        return {"answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}
    if scope == "out_of_scope_refusal":
        logger.info("Scope gate: out_of_scope_refusal for question: %s", question[:80])
        redirect = REDIRECT_CATALOG.get(catalog_key) if catalog_key else None
        return {"answer": refusal_msg, "citations": [], "tool_calls": [], "redirect": redirect, "response_type": "refusal"}

    # 1. Load system prompt
    system_prompt = _load_system_prompt()

    # 2. Create Anthropic client
    client = get_anthropic_client()

    # 3. Send initial message — force tool use
    history = (conversation_history or [])[-HISTORY_TOOL_SELECTION:]
    messages = [*history, {"role": "user", "content": question}]
    try:
        response = client.messages.create(
            model=_GENERATION_MODEL,
            system=system_prompt,
            messages=messages,
            tools=TOOLS,
            tool_choice={"type": "any"},
            max_tokens=TOOL_SELECTION_MAX_TOKENS,
        )
    except anthropic.AuthenticationError as e:
        logger.error("Anthropic authentication failed: %s", e)
        raise APIAuthenticationError(
            "Service configuration error — API key may be missing or invalid."
        ) from e
    except anthropic.RateLimitError as e:
        logger.warning("Anthropic rate limit: %s", e)
        raise APIServiceError("Service busy. Please try again in a moment.") from e
    except anthropic.APIStatusError as e:
        logger.error("Anthropic API status %s: %s", e.status_code, e)
        raise APIServiceError("Service temporarily unavailable.") from e
    except anthropic.APIConnectionError as e:
        logger.error("Cannot reach Anthropic API: %s", e)
        raise APIServiceError("Cannot reach the AI service.") from e

    # 4. Parse response for tool_use block
    tool_use_block = None
    for block in response.content:
        if block.type == "tool_use":
            tool_use_block = block
            break

    if tool_use_block is None:
        logger.warning("No tool_use block in response")
        return {"answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}

    tool_call_info = {
        "name": tool_use_block.name,
        "input": tool_use_block.input,
        "id": tool_use_block.id,
    }

    # 5. Handle clarify_question — return clarification without retrieval
    if tool_use_block.name == "clarify_question":
        clarification = tool_use_block.input.get("clarification", "")
        return {
            "answer": clarification,
            "citations": [],
            "tool_calls": [tool_call_info],
            "redirect": None,
            "response_type": "clarification",
        }

    # 5b. Validate tool name
    if tool_use_block.name != "retrieve_policy_chunks":
        logger.warning("Unexpected tool name: %s", tool_use_block.name)
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}

    # 6. Retrieval — branched by mode
    retrieval_query = tool_use_block.input["query"]

    if mode == "upload":
        # Upload-only mode: retrieve ONLY from uploaded PDF, no official sources
        upload_chunks = _retrieve_upload_chunks(
            retrieval_query, upload_collection, upload_filename, embedding_cache,
        )
        retrieval_meta = {
            "retrieval_query": retrieval_query,
            "chunk_count": len(upload_chunks),
            "chunk_distances": [round(uc.get("distance", 0.0), 4) for uc in upload_chunks],
            "sources_used": [upload_filename] if upload_chunks else [],
            "model": _GENERATION_MODEL,
            "embedding_model": _EMBEDDING_MODEL,
        }
        if not upload_chunks:
            return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}
        all_chunks = upload_chunks
        active_prompt = system_prompt + _UPLOAD_ONLY_PROMPT_ADDENDUM
    else:
        # Official mode: retrieve from indexed official sources only
        retrieval_result = retrieve_policy_chunks(
            query=retrieval_query,
            top_k=top_k_override if top_k_override is not None else tool_use_block.input.get("top_k", 6),
            collection=collection,
            embedding_cache=embedding_cache,
        )
        chunks = retrieval_result.get("chunks", [])
        for chunk in chunks:
            chunk["source_type"] = "official"
        if logger.isEnabledFor(logging.DEBUG):
            _top_k_used = top_k_override if top_k_override is not None else tool_use_block.input.get("top_k", 6)
            logger.debug("Official retrieval | query=%r top_k=%d chunks=%d", retrieval_query, _top_k_used, len(chunks))
            for _i, _c in enumerate(chunks):
                logger.debug(
                    "  chunk[%d] dist=%.4f | %s / %s / %s",
                    _i,
                    _c.get("distance", float("nan")),
                    _c.get("source_title", ""),
                    _c.get("section", ""),
                    _c.get("page_or_anchor", ""),
                )
        retrieval_meta = {
            "retrieval_query": retrieval_query,
            "chunk_count": len(chunks),
            "chunk_distances": [round(c.get("distance", 0.0), 4) for c in chunks],
            "sources_used": list(dict.fromkeys(c.get("source_title", "") for c in chunks)),
            "model": _GENERATION_MODEL,
            "embedding_model": _EMBEDDING_MODEL,
        }
        if not chunks:
            return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}

        # Two-round retrieval: reformulate query when best distance is weak
        best_distance = min(
            (c.get("distance", 999) for c in chunks), default=999
        )

        if (
            best_distance > _WEAK_RETRIEVAL_THRESHOLD
            and mode == "official"
            and len(chunks) > 0
        ):
            refinement = client.messages.create(
                model=_GENERATION_MODEL,
                max_tokens=REFINEMENT_MAX_TOKENS,
                messages=[{
                    "role": "user",
                    "content": (
                        f"Rewrite this search query to better find "
                        f"UNC Charlotte academic policy information. "
                        f"Return only the rewritten query.\n\n"
                        f"Original: {retrieval_query}"
                    )
                }]
            )
            refined_query = refinement.content[0].text.strip()
            fallback_result = retrieve_policy_chunks(
                query=refined_query,
                top_k=FALLBACK_TOP_K,
                collection=collection,
                embedding_cache=embedding_cache,
            )
            fallback_chunks = fallback_result.get("chunks", [])
            fallback_best = min(
                (c.get("distance", 999) for c in fallback_chunks),
                default=999
            )
            if fallback_best < best_distance:
                chunks = fallback_chunks
                for chunk in chunks:
                    chunk["source_type"] = "official"
                retrieval_query = refined_query
                retrieval_meta["retrieval_query"] = refined_query
                retrieval_meta["chunk_count"] = len(chunks)
                retrieval_meta["chunk_distances"] = [round(c.get("distance", 0.0), 4) for c in chunks]
                retrieval_meta["sources_used"] = list(dict.fromkeys(c.get("source_title", "") for c in chunks))
                logger.info(
                    "retrieval: round 2 used (%.3f < %.3f)",
                    fallback_best, best_distance
                )

        # Group official chunks by source (preserves relevance order)
        _first_pos: dict[str, int] = {}
        _groups: dict[str, list[tuple[int, dict]]] = {}
        for _idx, _chunk in enumerate(chunks):
            _sid = _chunk["source_id"]
            if _sid not in _first_pos:
                _first_pos[_sid] = _idx
                _groups[_sid] = []
            _groups[_sid].append((_idx, _chunk))
        for _sid in _groups:
            _groups[_sid].sort(key=lambda t: (t[1]["section"], t[0]))
        _source_order = sorted(_first_pos, key=lambda s: _first_pos[s])
        all_chunks = [_chunk for _sid in _source_order for _, _chunk in _groups[_sid]]
        active_prompt = system_prompt

    # 9. Format context with source-type labels
    context_string = _format_context(all_chunks)

    # 10. Send follow-up message with tool result
    history = (conversation_history or [])[-HISTORY_ANSWER_GENERATION:]
    try:
        follow_up = client.messages.create(
            model=_GENERATION_MODEL,
            system=active_prompt,
            messages=[
                *history,
                {"role": "user", "content": question},
                {"role": "assistant", "content": response.content},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_use_block.id,
                            "content": context_string,
                        }
                    ],
                },
            ],
            max_tokens=ANSWER_GENERATION_MAX_TOKENS,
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
        logger.error("Cannot reach Anthropic API (follow-up): %s", e)
        raise APIServiceError("Cannot reach the AI service.") from e

    # 11. Extract final text answer
    answer_text = ""
    for block in follow_up.content:
        if block.type == "text":
            answer_text = block.text
            break

    # 12. Response-state contract: NOT_FOUND variants or empty → no citations
    if answer_text.strip() in (NOT_FOUND, NOT_FOUND_UPLOAD) or not answer_text.strip():
        return {"answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}

    # 13. Build deduplicated citations via helper
    citations = _build_citations(all_chunks)

    # 14. Generate follow-up suggestions (best-effort; skipped silently on failure)
    _source_titles = list(dict.fromkeys(c["source_title"] for c in citations))
    suggestions = generate_follow_up_suggestions(question, answer_text, source_titles=_source_titles)

    return {"answer": answer_text, "citations": citations, "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "answer", "suggestions": suggestions}


def answer_question(question: str) -> str:
    """Convenience wrapper: returns only the answer string from *run_pipeline*."""
    return run_pipeline(question)["answer"]


def generate_follow_up_suggestions(
    question: str, answer: str, *, source_titles: list[str] | None = None,
) -> list[str]:
    """Generate follow-up question suggestions for a given Q&A pair.

    Makes a lightweight API call with max_tokens=200 and a 10-second timeout.
    Returns up to 2 short suggestion strings (each ≤ 80 characters), or []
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
                "(4) Keep each suggestion under 80 characters. "
                "Return ONLY a JSON array of 2 strings."
            ),
            messages=[{
                "role": "user",
                "content": f"Question: {question}\n\nAnswer: {answer}{source_ctx}",
            }],
            max_tokens=SUGGESTION_MAX_TOKENS,
            timeout=SUGGESTION_TIMEOUT,
        )
        raw = response.content[0].text.strip()
        suggestions = json.loads(raw)
        if not isinstance(suggestions, list):
            return []
        return [s for s in suggestions if isinstance(s, str) and s.strip() and len(s.strip()) <= 100][:2]
    except Exception as e:  # Intentional broad catch: never-raise contract, suggestions are best-effort
        logger.debug("Failed to generate follow-up suggestions: %s", e)
        return []


def run_pipeline_streaming(
    question: str,
    top_k_override: int | None = None,
    collection=None,
    embedding_cache=None,
    upload_collection=None,
    upload_filename: str = "",
    mode: str = "official",
    conversation_history: list[dict] | None = None,
) -> Generator[dict, None, None]:
    """Streaming variant of run_pipeline(). A generator that yields dicts.

    Early-exit paths (greeting, refusal, not_found without retrieval, and any
    stream-error fallback) yield a single ``{"type": "complete", ...}`` with
    the same keys as run_pipeline().

    Retrieval paths yield in order:
        ``{"type": "meta", "citations": ..., "retrieval_meta": ...,
           "tool_calls": ..., "response_type": "answer", "redirect": None}``
        ``{"type": "token", "text": str}``  — one per streaming text delta
        ``{"type": "done", "full_answer": str, "response_type": str,
           "citations": list}``             — stream complete or failed mid-way
    """
    not_found_str = NOT_FOUND if mode == "official" else NOT_FOUND_UPLOAD

    # 0. Scope gate — identical to run_pipeline()
    scope, refusal_msg, catalog_key = classify_query_scope(
        question, conversation_history=conversation_history,
    )
    if scope == "greeting":
        yield {"type": "complete", "answer": GREETING_RESPONSE, "citations": [], "tool_calls": [], "redirect": None, "response_type": "greeting"}
        return
    if scope == "not_found_topic":
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}
        return
    if scope == "out_of_scope_refusal":
        redirect = REDIRECT_CATALOG.get(catalog_key) if catalog_key else None
        yield {"type": "complete", "answer": refusal_msg, "citations": [], "tool_calls": [], "redirect": redirect, "response_type": "refusal"}
        return

    # 1. Load system prompt
    system_prompt = _load_system_prompt()

    # 2. Create client
    client = get_anthropic_client()

    # 3. First API call (tool selection) — non-streaming, same as run_pipeline()
    history = (conversation_history or [])[-HISTORY_TOOL_SELECTION:]
    messages = [*history, {"role": "user", "content": question}]
    try:
        response = client.messages.create(
            model=_GENERATION_MODEL,
            system=system_prompt,
            messages=messages,
            tools=TOOLS,
            tool_choice={"type": "any"},
            max_tokens=TOOL_SELECTION_MAX_TOKENS,
        )
    except anthropic.AuthenticationError as e:
        logger.error("Anthropic authentication failed (streaming): %s", e)
        raise APIAuthenticationError(
            "Service configuration error — API key may be missing or invalid."
        ) from e
    except anthropic.RateLimitError as e:
        logger.warning("Anthropic rate limit (streaming): %s", e)
        raise APIServiceError("Service busy. Please try again in a moment.") from e
    except anthropic.APIStatusError as e:
        logger.error("Anthropic API status %s (streaming): %s", e.status_code, e)
        raise APIServiceError("Service temporarily unavailable.") from e
    except anthropic.APIConnectionError as e:
        logger.error("Cannot reach Anthropic API (streaming): %s", e)
        raise APIServiceError("Cannot reach the AI service.") from e

    # 4. Parse tool_use block
    tool_use_block = None
    for block in response.content:
        if block.type == "tool_use":
            tool_use_block = block
            break

    if tool_use_block is None:
        logger.warning("No tool_use block in streaming response")
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}
        return

    tool_call_info = {"name": tool_use_block.name, "input": tool_use_block.input, "id": tool_use_block.id}

    # Handle clarify_question — return clarification without retrieval
    if tool_use_block.name == "clarify_question":
        clarification = tool_use_block.input.get("clarification", "")
        yield {
            "type": "complete",
            "answer": clarification,
            "citations": [],
            "tool_calls": [tool_call_info],
            "redirect": None,
            "response_type": "clarification",
        }
        return

    if tool_use_block.name != "retrieve_policy_chunks":
        logger.warning("Unexpected tool name: %s", tool_use_block.name)
        yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "response_type": "not_found"}
        return

    # 5. Retrieval — same branching logic as run_pipeline()
    retrieval_query = tool_use_block.input["query"]

    if mode == "upload":
        upload_chunks = _retrieve_upload_chunks(
            retrieval_query, upload_collection, upload_filename, embedding_cache,
        )
        retrieval_meta = {
            "retrieval_query": retrieval_query,
            "chunk_count": len(upload_chunks),
            "chunk_distances": [round(uc.get("distance", 0.0), 4) for uc in upload_chunks],
            "sources_used": [upload_filename] if upload_chunks else [],
            "model": _GENERATION_MODEL,
            "embedding_model": _EMBEDDING_MODEL,
        }
        if not upload_chunks:
            yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}
            return
        all_chunks = upload_chunks
        active_prompt = system_prompt + _UPLOAD_ONLY_PROMPT_ADDENDUM
    else:
        retrieval_result = retrieve_policy_chunks(
            query=retrieval_query,
            top_k=top_k_override if top_k_override is not None else tool_use_block.input.get("top_k", 6),
            collection=collection,
            embedding_cache=embedding_cache,
        )
        chunks = retrieval_result.get("chunks", [])
        for chunk in chunks:
            chunk["source_type"] = "official"
        retrieval_meta = {
            "retrieval_query": retrieval_query,
            "chunk_count": len(chunks),
            "chunk_distances": [round(c.get("distance", 0.0), 4) for c in chunks],
            "sources_used": list(dict.fromkeys(c.get("source_title", "") for c in chunks)),
            "model": _GENERATION_MODEL,
            "embedding_model": _EMBEDDING_MODEL,
        }
        if not chunks:
            yield {"type": "complete", "answer": not_found_str, "citations": [], "tool_calls": [tool_call_info], "redirect": None, "retrieval_meta": retrieval_meta, "response_type": "not_found"}
            return

        # Two-round retrieval: reformulate query when best distance is weak
        best_distance = min(
            (c.get("distance", 999) for c in chunks), default=999
        )

        if (
            best_distance > _WEAK_RETRIEVAL_THRESHOLD
            and mode == "official"
            and len(chunks) > 0
        ):
            refinement = client.messages.create(
                model=_GENERATION_MODEL,
                max_tokens=REFINEMENT_MAX_TOKENS,
                messages=[{
                    "role": "user",
                    "content": (
                        f"Rewrite this search query to better find "
                        f"UNC Charlotte academic policy information. "
                        f"Return only the rewritten query.\n\n"
                        f"Original: {retrieval_query}"
                    )
                }]
            )
            refined_query = refinement.content[0].text.strip()
            fallback_result = retrieve_policy_chunks(
                query=refined_query,
                top_k=FALLBACK_TOP_K,
                collection=collection,
                embedding_cache=embedding_cache,
            )
            fallback_chunks = fallback_result.get("chunks", [])
            fallback_best = min(
                (c.get("distance", 999) for c in fallback_chunks),
                default=999
            )
            if fallback_best < best_distance:
                chunks = fallback_chunks
                for chunk in chunks:
                    chunk["source_type"] = "official"
                retrieval_query = refined_query
                retrieval_meta["retrieval_query"] = refined_query
                retrieval_meta["chunk_count"] = len(chunks)
                retrieval_meta["chunk_distances"] = [round(c.get("distance", 0.0), 4) for c in chunks]
                retrieval_meta["sources_used"] = list(dict.fromkeys(c.get("source_title", "") for c in chunks))
                logger.info(
                    "retrieval: round 2 used (%.3f < %.3f)",
                    fallback_best, best_distance
                )

        _first_pos: dict[str, int] = {}
        _groups: dict[str, list[tuple[int, dict]]] = {}
        for _idx, _chunk in enumerate(chunks):
            _sid = _chunk["source_id"]
            if _sid not in _first_pos:
                _first_pos[_sid] = _idx
                _groups[_sid] = []
            _groups[_sid].append((_idx, _chunk))
        for _sid in _groups:
            _groups[_sid].sort(key=lambda t: (t[1]["section"], t[0]))
        _source_order = sorted(_first_pos, key=lambda s: _first_pos[s])
        all_chunks = [_chunk for _sid in _source_order for _, _chunk in _groups[_sid]]
        active_prompt = system_prompt

    # 6. Format context and pre-build citations
    context_string = _format_context(all_chunks)
    citations = _build_citations(all_chunks)

    # 7. Stream the follow-up generation
    history = (conversation_history or [])[-HISTORY_ANSWER_GENERATION:]
    _messages_payload = [
        *history,
        {"role": "user", "content": question},
        {"role": "assistant", "content": response.content},
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_use_block.id, "content": context_string}],
        },
    ]
    _meta_yielded = False
    _full_answer = ""
    try:
        with client.messages.stream(
            model=_GENERATION_MODEL,
            system=active_prompt,
            messages=_messages_payload,
            max_tokens=ANSWER_GENERATION_MAX_TOKENS,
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

        _stripped = _full_answer.strip()
        if _stripped in (NOT_FOUND, NOT_FOUND_UPLOAD) or not _stripped:
            yield {"type": "done", "full_answer": not_found_str, "response_type": "not_found", "citations": []}
        else:
            _source_titles = list(dict.fromkeys(c["source_title"] for c in citations))
            _suggestions = generate_follow_up_suggestions(question, _full_answer, source_titles=_source_titles)
            yield {"type": "done", "full_answer": _full_answer, "response_type": "answer", "citations": citations, "suggestions": _suggestions}

    except Exception as e:  # Intentional broad catch: streaming fallback must not crash the UI
        logger.exception("Streaming generation failed: %s", e)
        if not _meta_yielded:
            # Stream setup failed before any UI was shown — safe to fall back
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
            # Mid-stream failure — emit done with whatever was accumulated
            _stripped = _full_answer.strip()
            _ok = _stripped and _stripped not in (NOT_FOUND, NOT_FOUND_UPLOAD)
            yield {
                "type": "done",
                "full_answer": _full_answer if _ok else not_found_str,
                "response_type": "answer" if _ok else "not_found",
                "citations": citations if _ok else [],
            }
