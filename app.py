"""Streamlit UI for UNC Charlotte Academic Policy Assistant."""

import html
import logging
import os
import time
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

st.set_page_config(
    page_title="UNC Charlotte Academic Policy Assistant",
    layout="centered",
    page_icon="\U0001f3db",
)

load_dotenv()

from src.logging_config import configure_logging  # noqa: E402
from src.logging_utils import get_request_id  # noqa: E402

configure_logging(level=os.getenv("LOG_LEVEL", "INFO"))

# Third-party imports that must follow load_dotenv() so env vars are available
import chromadb  # noqa: E402
from chromadb.errors import NotFoundError as ChromaNotFoundError  # noqa: E402

from src.agent import PolicyAgent  # noqa: E402
from src.answer_pipeline import NOT_FOUND, NOT_FOUND_UPLOAD, run_pipeline  # noqa: E402
from src.bounded_cache import BoundedEmbeddingCache  # noqa: E402
from src.constants import (  # noqa: E402
    CHROMA_PERSIST_DIR,
    COLLECTION_NAME,
    CONFIDENCE_GOOD_THRESHOLD,
    CONFIDENCE_HIGH_THRESHOLD,
    MAX_UPLOAD_SIZE_MB,
    MIN_QUERY_INTERVAL_SECONDS,
    SOURCE_TEXT_PREVIEW_LEN,
)
from src.exceptions import APIAuthenticationError, APIServiceError  # noqa: E402
from src.pdf_utils import (  # noqa: E402
    build_upload_collection,
    chunk_pdf_pages,
    extract_text_by_page,
    validate_uncc_upload,
)

# Index directory path — configurable via CHROMA_PERSIST_DIR env var
_INDEX_DIR = Path(__file__).resolve().parent / CHROMA_PERSIST_DIR

# Startup API key validation
if not os.getenv("ANTHROPIC_API_KEY"):
    st.error("ANTHROPIC_API_KEY is not set. The assistant cannot function without it.")
    st.stop()
if not os.getenv("OPENAI_API_KEY"):
    st.error("OPENAI_API_KEY is not set. Retrieval will not work.")
    st.stop()

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Chroma collection (cached)
# ---------------------------------------------------------------------------
@st.cache_resource
def _get_agent():
    """Cache PolicyAgent across Streamlit reruns."""
    return PolicyAgent()


@st.cache_resource
def _load_chroma_collection():
    """Load the Chroma collection once per process — cached across all reruns."""
    logger.info("Chroma collection: first load from disk (cache miss)")
    if not _INDEX_DIR.exists():
        return None
    client = chromadb.PersistentClient(path=str(_INDEX_DIR))
    try:
        col = client.get_collection(name=COLLECTION_NAME)
        logger.info("Chroma collection loaded: %d chunks", col.count())
        return col
    except ChromaNotFoundError:
        return None
    except Exception as e:  # Intentional broad catch: startup Chroma load must not crash app
        logger.warning("Chroma collection load error: %s", e)
        return None


def _index_is_ready() -> bool:
    """Return True if the Chroma index exists and contains at least one chunk."""
    if not _INDEX_DIR.exists():
        return False
    try:
        client = chromadb.PersistentClient(path=str(_INDEX_DIR))
        col = client.get_collection(COLLECTION_NAME)
        return col.count() > 0
    except ChromaNotFoundError:
        return False
    except Exception as e:  # Intentional broad catch: index check must not crash app
        logger.warning("Index ready check error: %s", e)
        return False


# Show banner and halt if index is missing or empty
if not _index_is_ready():
    st.error(
        "**Index not found or empty.**  \n"
        "Run `python -m src.ingest` in your terminal to build the index, "
        "then refresh this page."
    )
    st.stop()


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
if "embedding_cache" not in st.session_state:
    st.session_state["embedding_cache"] = BoundedEmbeddingCache()
if "messages" not in st.session_state:
    st.session_state["messages"] = []
if "conversation_history" not in st.session_state:
    st.session_state.conversation_history = []


# ---------------------------------------------------------------------------
# Feedback logging
# ---------------------------------------------------------------------------
def _log_feedback(request_id: str, signal: str, question_len: int) -> None:
    """Append a feedback record to logs/feedback.jsonl.

    Silently swallows all errors — feedback loss is acceptable, but the
    pipeline must never crash because of a feedback write failure.
    """
    import json as _json

    record = {
        "ts": time.time(),
        "rid": request_id,
        "signal": signal,   # "positive" or "negative"
        "q_len": question_len,
    }
    try:
        _log_dir = Path(__file__).parent / "logs"
        _log_dir.mkdir(exist_ok=True)
        with open(_log_dir / "feedback.jsonl", "a", encoding="utf-8") as _f:
            _f.write(_json.dumps(record) + "\n")
        logger.info("user_feedback | rid=%s signal=%s", request_id, signal)
    except Exception as _e:  # Intentional broad catch: feedback must not disrupt the UI
        logger.debug("Feedback log failed (non-critical): %s", _e)


# ---------------------------------------------------------------------------
# Helpers — citation and message rendering
# ---------------------------------------------------------------------------
def _render_citations(citations: list, *, expanded: bool = False):
    """Render citations inside an expander."""
    if not citations:
        return
    official = [c for c in citations if c.get("source_type") != "user_upload"]
    uploaded = [c for c in citations if c.get("source_type") == "user_upload"]
    with st.expander(f"Sources ({len(citations)})", expanded=expanded):
        if official:
            for i, c in enumerate(official, 1):
                label = f"{i}. {c['source_title']} \u2014 {c['section']}"
                url = c.get("official_url", "")
                if url:
                    st.link_button(label, url)
                else:
                    st.write(label)
                _src_text = c.get("source_text", "")
                if _src_text:
                    with st.expander("View source passage", expanded=False):
                        st.markdown(
                            f'<div class="source-text-viewer">{html.escape(_src_text[:SOURCE_TEXT_PREVIEW_LEN])}</div>',
                            unsafe_allow_html=True,
                        )
        if uploaded:
            for i, c in enumerate(uploaded, 1):
                fn = c.get("filename") or c.get("section", "uploaded.pdf")
                page = c.get("page_or_anchor", "")
                st.write(f"{i}. {fn} \u2014 {page}")
                _src_text = c.get("source_text", "")
                if _src_text:
                    with st.expander("View source passage", expanded=False):
                        st.markdown(
                            f'<div class="source-text-viewer">{html.escape(_src_text[:SOURCE_TEXT_PREVIEW_LEN])}</div>',
                            unsafe_allow_html=True,
                        )


def _render_citation_bar(citations: list):
    """Render a compact inline citation summary above the expander."""
    if not citations:
        return
    seen = set()
    sources = []
    for c in citations:
        title = c.get("source_title", "")
        if title and title not in seen:
            seen.add(title)
            page = c.get("page_or_anchor", "")
            sources.append(f"{title} ({page})" if page else title)
    if not sources:
        return
    pills_html = " ".join(
        f'<span class="citation-pill">{s}</span>' for s in sources[:4]
    )
    st.markdown(
        f'<div class="citation-bar">Based on: {pills_html}</div>',
        unsafe_allow_html=True,
    )


def _render_confidence_badge(retrieval_meta: dict | None) -> None:
    """Show a confidence badge based on best L2 distance from retrieval."""
    if not retrieval_meta:
        return
    distances: list = retrieval_meta.get("chunk_distances", [])
    if not distances:
        return
    best: float = min(distances)
    if best <= CONFIDENCE_HIGH_THRESHOLD:
        label, css_class = "High confidence", "confidence-high"
    elif best <= CONFIDENCE_GOOD_THRESHOLD:
        label, css_class = "Good confidence", "confidence-good"
    else:
        label, css_class = "Moderate confidence", "confidence-moderate"
    st.markdown(
        f'<span class="confidence-badge {css_class}">{label}</span>',
        unsafe_allow_html=True,
    )


def _render_assistant_msg(msg: dict, *, expanded_sources: bool = False):
    """Render an assistant message (answer, refusal, or not-found)."""
    content = msg["content"]
    meta = msg.get("meta", {})
    msg_type = meta.get("type", "answer")

    if msg_type == "greeting":
        st.markdown(content)
    elif msg_type == "not_found":
        st.info(content)
    elif msg_type == "refusal":
        st.warning(content)
        redirect = meta.get("redirect")
        if redirect:
            st.link_button(f"Visit {redirect['office']}", redirect["url"])
    elif msg_type == "clarification":
        st.info(f"Could you clarify your question? {content}")
    elif msg_type == "input_invalid":
        st.warning(content)
    else:
        st.markdown(content)
        _render_confidence_badge(meta.get("retrieval_meta"))
        _render_citation_bar(meta.get("citations", []))
        st.markdown('<div class="answer-separator"></div>', unsafe_allow_html=True)
        _render_citations(meta.get("citations", []), expanded=expanded_sources)
        _rmeta = meta.get("retrieval_meta")
        if _rmeta:
            with st.expander("Pipeline details", expanded=False):
                st.markdown('<div class="pipeline-separator"></div>', unsafe_allow_html=True)
                _dc1, _dc2, _dc3 = st.columns(3)
                _el = meta.get("elapsed")
                _dc1.metric("Response time", f"{_el:.1f}s" if _el is not None else "—")
                _dc2.metric("Chunks retrieved", _rmeta["chunk_count"])
                _dd = _rmeta["chunk_distances"]
                _dc3.metric("Best distance (L2)", f"{min(_dd):.3f}" if _dd else "—")
                st.caption(
                    f"**Query:** {_rmeta['retrieval_query']}  \n"
                    f"**Model:** {_rmeta['model']} · "
                    f"**Embedding:** {_rmeta['embedding_model']}"
                )


# ---------------------------------------------------------------------------
# CSS design system — loaded from static/styles.css
# ---------------------------------------------------------------------------
def _load_css() -> str:
    css_path = Path(__file__).parent / "static" / "styles.css"
    return css_path.read_text()

st.markdown(f"<style>{_load_css()}</style>", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.markdown(
    '<div class="policy-header">'
    '<div class="policy-header-accent"></div>'
    '<div>'
    '<p class="policy-title">UNC Charlotte Academic Policy Assistant</p>'
    '<p class="policy-subtitle">Evidence-grounded answers from official university policy documents</p>'
    '<div class="hero-meta">'
    '<span class="hero-meta-item"><span class="hero-meta-dot"></span>15 official documents</span>'
    '<span class="hero-meta-item"><span class="hero-meta-dot"></span>Citation-grounded</span>'
    '<span class="hero-meta-item"><span class="hero-meta-dot"></span>Two-mode search</span>'
    '</div>'
    '</div>'
    '</div>',
    unsafe_allow_html=True,
)
st.caption(
    "\u26a0\ufe0f Course project for DSBA 6010 \u2014 not an official university "
    "service. Source policies are publicly available. Verify with "
    "[official sources](https://www.charlotte.edu) before making academic decisions."
)

# ---------------------------------------------------------------------------
# Sidebar — system health
# ---------------------------------------------------------------------------
with st.sidebar:
    with st.expander("System Status", expanded=False):
        _checks = {
            "Anthropic API": bool(os.getenv("ANTHROPIC_API_KEY")),
            "OpenAI API": bool(os.getenv("OPENAI_API_KEY")),
            "Policy Index": _index_is_ready(),
        }
        for _name, _ok in _checks.items():
            st.markdown(f"{'✅' if _ok else '❌'} {_name}")

# ---------------------------------------------------------------------------
# Mode selector
# ---------------------------------------------------------------------------
_MODE_OPTIONS = ["Official Policies", "Uploaded PDF"]
st.markdown('<div class="section-label">Source</div>', unsafe_allow_html=True)
selected_mode = st.segmented_control(
    "Mode",
    options=_MODE_OPTIONS,
    default="Official Policies",
    label_visibility="collapsed",
)
# Normalize: segmented_control returns None if nothing selected (shouldn't happen with default)
if selected_mode is None:
    selected_mode = "Official Policies"
_pipeline_mode = "upload" if selected_mode == "Uploaded PDF" else "official"
# Reset conversation history when mode changes
if st.session_state.get("_prev_mode") != _pipeline_mode:
    st.session_state.conversation_history = []
    if st.session_state.get("_prev_mode") is not None:
        st.toast("Conversation cleared \u2014 switched mode", icon="\U0001f504")
    st.session_state["_prev_mode"] = _pipeline_mode
_mode_desc = (
    "Answers drawn from official UNC Charlotte policy documents."
    if _pipeline_mode == "official"
    else "Answers drawn from the UNC Charlotte PDF you upload below."
)
st.markdown(f'<p class="mode-description">{_mode_desc}</p>', unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Utility actions (visible only when there is something to act on)
# ---------------------------------------------------------------------------
_has_messages = len(st.session_state["messages"]) > 0
_has_upload = st.session_state.get("upload_collection") is not None

if _has_messages or _has_upload:
    cols = st.columns([1, 1, 3])
    with cols[0]:
        if _has_messages and st.button("Clear chat", use_container_width=True):
            st.session_state["messages"] = []
            st.session_state.conversation_history = []
            st.session_state.pop("_pending_suggestions", None)
            st.rerun()
    with cols[1]:
        if _has_upload and st.button("Remove PDF", use_container_width=True):
            for k in ("upload_collection", "upload_filename",
                       "upload_page_count", "upload_chunk_count",
                       "upload_reject_msg"):
                st.session_state.pop(k, None)
            st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# Conversation history
# ---------------------------------------------------------------------------
for msg in st.session_state["messages"]:
    with st.chat_message(msg["role"]):
        if msg["role"] == "assistant":
            _render_assistant_msg(msg, expanded_sources=False)
        else:
            st.markdown(msg["content"])

_turn_count = len(st.session_state.conversation_history) // 2
if _turn_count > 0:
    st.caption(f"\u2713 Conversation context active \u2014 {_turn_count} turn{'s' if _turn_count != 1 else ''}")

# ---------------------------------------------------------------------------
# Follow-up suggestions — rendered in the settled rerun after streaming
# _pending_suggestions is set during the streaming run; on Streamlit's final
# rerun (when if question: is False), we pop and render the buttons here.
# ---------------------------------------------------------------------------
_pending_sugg = st.session_state.get("_pending_suggestions", [])
if _pending_sugg:
    st.markdown('<div class="suggestion-label">Follow-up questions</div>', unsafe_allow_html=True)
    _scols = st.columns(min(len(_pending_sugg), 2))
    for _si, _sq in enumerate(_pending_sugg[:2]):
        with _scols[_si]:
            if st.button(_sq, key=f"suggestion_{_si}", use_container_width=True):
                st.session_state["_clicked_suggestion"] = _sq
                st.session_state.pop("_pending_suggestions", None)
                st.rerun()

# ---------------------------------------------------------------------------
# Empty chat state — show example questions when no messages yet
# ---------------------------------------------------------------------------
_EXAMPLE_QUESTIONS = [
    "What GPA do I need for the Dean\u2019s List?",
    "Can I replace a grade I got in a previous semester?",
    "What happens if I\u2019m on academic probation?",
    "What are the rules for incomplete grades?",
]
if not st.session_state["messages"]:
    st.markdown(
        '<p class="welcome-heading">What can I help you find?</p>'
        '<p class="welcome-description">'
        "I have access to 15 official UNC Charlotte policy documents \u2014 "
        "from grade appeals to graduation requirements. "
        "Every answer includes the exact source."
        "</p>",
        unsafe_allow_html=True,
    )
    _ecols = st.columns(2)
    _clicked_example = None
    for _i, _eq in enumerate(_EXAMPLE_QUESTIONS):
        with _ecols[_i % 2]:
            if st.button(_eq, key=f"example_q_{_i}", use_container_width=True):
                _clicked_example = _eq
else:
    _clicked_example = None

# ---------------------------------------------------------------------------
# Upload area — only visible in "Uploaded PDF" mode
# ---------------------------------------------------------------------------
if _pipeline_mode == "upload":
    if _has_upload:
        fname = st.session_state.get("upload_filename", "")
        pg = st.session_state.get("upload_page_count", 0)
        ch = st.session_state.get("upload_chunk_count", 0)
        st.success(f"\U0001f4c4 **{fname}** attached \u2014 {pg} pages indexed, ready to query")
    else:
        with st.container(border=True):
            st.markdown('<p class="upload-panel-label">Upload a UNC Charlotte PDF</p>', unsafe_allow_html=True)
            # Show persistent rejection message if set
            if st.session_state.get("upload_reject_msg"):
                st.warning(st.session_state["upload_reject_msg"])
            uploaded_file = st.file_uploader(
                "Select PDF",
                type=["pdf"],
                help="Upload an official UNC Charlotte PDF to ask questions about it.",
                label_visibility="collapsed",
            )
            st.caption("Only official UNC Charlotte PDFs are accepted.")
        if uploaded_file is not None:
            with st.spinner("Processing PDF\u2026"):
                pdf_bytes = uploaded_file.read()
                if len(pdf_bytes) > MAX_UPLOAD_SIZE_MB * 1024 * 1024:
                    st.error(
                        f"File too large ({len(pdf_bytes) / 1024 / 1024:.1f}MB). "
                        f"Maximum is {MAX_UPLOAD_SIZE_MB}MB."
                    )
                    st.stop()
                accepted, reject_reason = validate_uncc_upload(pdf_bytes)
                if not accepted:
                    st.session_state["upload_reject_msg"] = reject_reason
                    st.rerun()
                else:
                    st.session_state.pop("upload_reject_msg", None)
                    pages = extract_text_by_page(pdf_bytes)
                    if not pages:
                        st.error(
                            "Could not extract text from this PDF. "
                            "It may be image-only or corrupted."
                        )
                    else:
                        file_chunks = chunk_pdf_pages(pages, uploaded_file.name)
                        upload_col = build_upload_collection(file_chunks)
                        st.session_state["upload_collection"] = upload_col
                        st.session_state["upload_filename"] = uploaded_file.name
                        st.session_state["upload_page_count"] = len(pages)
                        st.session_state["upload_chunk_count"] = len(file_chunks)
                        st.rerun()

# ---------------------------------------------------------------------------
# Chat input
# ---------------------------------------------------------------------------
# Guard: in upload mode without a file, show message instead of processing
_upload_mode_no_file = _pipeline_mode == "upload" and not _has_upload

_clicked_suggestion = st.session_state.pop("_clicked_suggestion", None)
_input_placeholder = (
    "Ask about your uploaded document\u2026"
    if _pipeline_mode == "upload"
    else "Ask about UNC Charlotte academic policies\u2026"
)
if question := (st.chat_input(_input_placeholder) or _clicked_example or _clicked_suggestion):
    # Guard: whitespace-only input
    if not question.strip():
        st.stop()

    # Rate limit — prevent rapid-fire queries
    if "last_query_time" not in st.session_state:
        st.session_state["last_query_time"] = 0.0
    _elapsed = time.time() - st.session_state["last_query_time"]
    if _elapsed < MIN_QUERY_INTERVAL_SECONDS:
        st.toast("Please wait a moment between questions.", icon="\u23f3")
        st.stop()
    st.session_state["last_query_time"] = time.time()

    # Clear any pending suggestions — user started a new question
    st.session_state.pop("_pending_suggestions", None)

    # Append user message to history
    st.session_state["messages"].append({"role": "user", "content": question})

    # Render user bubble
    with st.chat_message("user"):
        st.markdown(question)

    # Guard: upload mode but no file loaded
    if _upload_mode_no_file:
        guard_msg = "Please upload a UNC Charlotte PDF to use Uploaded PDF mode."
        with st.chat_message("assistant"):
            st.info(guard_msg)
        st.session_state["messages"].append({
            "role": "assistant",
            "content": guard_msg,
            "meta": {"type": "not_found"},
        })
    else:
        # Run pipeline and render assistant bubble
        with st.chat_message("assistant"):
            _spinner_text = (
                "Searching uploaded PDF\u2026" if _pipeline_mode == "upload"
                else "Searching policies\u2026"
            )
            _t_start = time.perf_counter()
            _agent = _get_agent()
            _gen = _agent.stream(
                question,
                collection=_load_chroma_collection(),
                embedding_cache=st.session_state["embedding_cache"],
                upload_collection=st.session_state.get("upload_collection") if _pipeline_mode == "upload" else None,
                upload_filename=st.session_state.get("upload_filename", "") if _pipeline_mode == "upload" else "",
                mode=_pipeline_mode,
                conversation_history=st.session_state.conversation_history,
            )
            try:
                with st.status("Thinking...", expanded=True) as _status:
                    _status.update(label="Understanding your question...", state="running")
                    _first = next(_gen)
                    if _first["type"] == "meta":
                        _status.update(label="Searching policy documents...", state="running")
                    _status.update(label="Done", state="complete", expanded=False)
            except StopIteration:
                _first = {"type": "complete", "answer": NOT_FOUND, "citations": [], "tool_calls": [], "redirect": None, "response_type": "not_found"}
            except APIAuthenticationError:
                st.error("Service configuration error. The API key may be missing or expired. Please contact the administrator.")
                st.stop()
            except APIServiceError as e:
                st.warning(f"{e}")
                st.stop()
            except Exception as e:  # Intentional broad catch: last-resort UI safety net
                logger.exception("Unexpected pipeline error: %s", e)
                _err_msg = "Something went wrong. Please try again or rephrase your question."
                st.error(_err_msg)
                st.session_state["messages"].append({
                    "role": "assistant",
                    "content": _err_msg,
                    "meta": {"type": "not_found"},
                })
                st.stop()

            meta: dict = {}
            retrieval_meta = None
            suggestions: list = []

            if _first["type"] == "complete":
                # Non-streaming: greeting, refusal, early not_found, or stream fallback
                _elapsed = time.perf_counter() - _t_start
                answer = _first["answer"]
                citations = _first.get("citations", [])
                redirect = _first.get("redirect")
                rtype = _first.get("response_type", "answer")
                retrieval_meta = _first.get("retrieval_meta")
                suggestions = _first.get("suggestions", [])

                if rtype == "greeting":
                    st.markdown(answer)
                    meta["type"] = "greeting"
                elif rtype == "not_found":
                    st.info(answer if answer.strip() else NOT_FOUND)
                    meta["type"] = "not_found"
                elif rtype == "refusal":
                    st.warning(answer)
                    if redirect:
                        st.link_button(f"Visit {redirect['office']}", redirect["url"])
                    meta["type"] = "refusal"
                    meta["redirect"] = redirect
                elif rtype == "clarification":
                    st.info(f"Could you clarify your question? {answer}")
                    meta["type"] = "clarification"
                elif rtype == "input_invalid":
                    st.warning(answer)
                    meta["type"] = "input_invalid"
                else:  # "answer"
                    st.markdown(answer)
                    _render_confidence_badge(retrieval_meta)
                    _render_citation_bar(citations)
                    meta["type"] = "answer"
                    meta["citations"] = citations
                    meta["evidence_path"] = (
                        "Uploaded PDF only" if _pipeline_mode == "upload"
                        else "Official sources only"
                    )
                    _render_citations(citations, expanded=True)
                    _fb_rid = get_request_id()
                    _fb_cols = st.columns([1, 1, 8])
                    with _fb_cols[0]:
                        if st.button("👍", key=f"fb_up_{_fb_rid}", help="Helpful answer"):
                            _log_feedback(_fb_rid, "positive", len(question))
                            st.toast("Thanks for the feedback!", icon="✅")
                    with _fb_cols[1]:
                        if st.button("👎", key=f"fb_down_{_fb_rid}", help="Needs improvement"):
                            _log_feedback(_fb_rid, "negative", len(question))
                            st.toast("Noted — we'll work to improve this.", icon="📝")
                    st.session_state["_pending_suggestions"] = suggestions

            else:
                # Streaming path: _first is {"type": "meta", ...}
                citations = _first["citations"]
                retrieval_meta = _first["retrieval_meta"]
                rtype = "answer"
                _done_data: dict = {}

                def _token_stream():
                    for _chunk in _gen:
                        if _chunk["type"] == "token":
                            yield _chunk["text"]
                        elif _chunk["type"] == "done":
                            _done_data.update(_chunk)
                            break

                full_answer = st.write_stream(_token_stream())
                _elapsed = time.perf_counter() - _t_start
                rtype = _done_data.get("response_type", "answer")
                citations = _done_data.get("citations", citations)
                suggestions = _done_data.get("suggestions", [])
                answer = _done_data.get("full_answer", full_answer or "")

                # Fallback: if streaming produced empty visible output, try non-streaming
                if not full_answer or not full_answer.strip():
                    try:
                        _fb = run_pipeline(
                            question,
                            collection=_load_chroma_collection(),
                            embedding_cache=st.session_state["embedding_cache"],
                            upload_collection=st.session_state.get("upload_collection") if _pipeline_mode == "upload" else None,
                            upload_filename=st.session_state.get("upload_filename", "") if _pipeline_mode == "upload" else "",
                            mode=_pipeline_mode,
                            conversation_history=st.session_state.conversation_history,
                        )
                        answer = _fb["answer"]
                        rtype = _fb.get("response_type", "answer")
                        citations = _fb.get("citations", [])
                        retrieval_meta = _fb.get("retrieval_meta", retrieval_meta)
                        suggestions = _fb.get("suggestions", [])
                    except APIAuthenticationError:
                        st.error("Service configuration error. The API key may be missing or expired.")
                        st.stop()
                    except APIServiceError as svc_e:
                        st.warning(f"{svc_e}")
                        st.stop()
                    except Exception as e:  # Intentional broad catch: last-resort fallback
                        logger.exception("Fallback pipeline also failed: %s", e)
                        answer = NOT_FOUND if _pipeline_mode == "official" else NOT_FOUND_UPLOAD
                        rtype = "not_found"
                    # Display the answer that streaming missed
                    if rtype == "not_found":
                        st.info(answer)
                    elif rtype == "answer":
                        st.markdown(answer)

                if rtype == "answer":
                    st.session_state["_pending_suggestions"] = suggestions

                if rtype == "not_found":
                    meta["type"] = "not_found"
                else:
                    meta["type"] = "answer"
                    meta["citations"] = citations
                    meta["evidence_path"] = (
                        "Uploaded PDF only" if _pipeline_mode == "upload"
                        else "Official sources only"
                    )
                    _render_confidence_badge(retrieval_meta)
                    _render_citation_bar(citations)
                    _render_citations(citations, expanded=True)
                    _fb_rid = get_request_id()
                    _fb_cols = st.columns([1, 1, 8])
                    with _fb_cols[0]:
                        if st.button("👍", key=f"fb_up_{_fb_rid}", help="Helpful answer"):
                            _log_feedback(_fb_rid, "positive", len(question))
                            st.toast("Thanks for the feedback!", icon="✅")
                    with _fb_cols[1]:
                        if st.button("👎", key=f"fb_down_{_fb_rid}", help="Needs improvement"):
                            _log_feedback(_fb_rid, "negative", len(question))
                            st.toast("Noted — we'll work to improve this.", icon="📝")

            # Pipeline details expander — shown for any path that went through retrieval
            meta["elapsed"] = _elapsed
            meta["retrieval_meta"] = retrieval_meta
            if retrieval_meta and rtype == "answer":
                with st.expander("Pipeline details", expanded=False):
                    st.markdown('<div class="pipeline-separator"></div>', unsafe_allow_html=True)
                    _pc1, _pc2, _pc3 = st.columns(3)
                    _pc1.metric("Response time", f"{_elapsed:.1f}s")
                    _pc2.metric("Chunks retrieved", retrieval_meta["chunk_count"])
                    _dists = retrieval_meta["chunk_distances"]
                    _pc3.metric("Best distance (L2)", f"{min(_dists):.3f}" if _dists else "—")
                    st.caption(
                        f"**Query:** {retrieval_meta['retrieval_query']}  \n"
                        f"**Model:** {retrieval_meta['model']} · "
                        f"**Embedding:** {retrieval_meta['embedding_model']}"
                    )

            # Persist assistant message
            st.session_state["messages"].append({
                "role": "assistant",
                "content": answer,
                "meta": meta,
            })

            # Append both turns to conversation history for multi-turn context
            st.session_state.conversation_history.append(
                {"role": "user", "content": question}
            )
            st.session_state.conversation_history.append(
                {"role": "assistant", "content": answer}
            )
        # Trigger a settled rerun so _pending_suggestions renders after chat history
        if st.session_state.get("_pending_suggestions"):
            st.rerun()

# ---------------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------------
st.markdown(
    '<div class="footer-bar"><p class="footer-disclaimer">'
    "Answers are grounded in official UNC Charlotte policy documents or uploaded PDFs. "
    "The assistant returns <em>Not Found</em> when evidence is insufficient. "
    "Verify with the relevant university office for official decisions."
    "</p></div>",
    unsafe_allow_html=True,
)
