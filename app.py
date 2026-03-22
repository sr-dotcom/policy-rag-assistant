"""Streamlit UI for UNC Charlotte Academic Policy Assistant."""

import logging
import time

import streamlit as st
from dotenv import load_dotenv

st.set_page_config(
    page_title="UNC Charlotte Academic Policy Assistant",
    layout="centered",
    page_icon="\U0001f3db",
)

load_dotenv()

# OPS-01: import for index check — keep after load_dotenv, before UI elements
import os  # noqa: E402
from pathlib import Path  # noqa: E402
import chromadb  # noqa: E402
from chromadb.errors import NotFoundError as ChromaNotFoundError  # noqa: E402

from src.answer_pipeline import run_pipeline, run_pipeline_streaming, NOT_FOUND, NOT_FOUND_UPLOAD  # noqa: E402
from src.agent import PolicyAgent  # noqa: E402
from src.exceptions import APIAuthenticationError, APIServiceError  # noqa: E402
from src.pdf_utils import (  # noqa: E402
    extract_text_by_page,
    chunk_pdf_pages,
    build_upload_collection,
    validate_uncc_upload,
)

# OPS-01: Index directory path — mirrors REPO_ROOT convention from src/ modules
_INDEX_DIR = Path(__file__).resolve().parent / "index" / "chroma"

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
    """Load the Chroma collection once per process — cached across all reruns (PERF-01)."""
    logger.info("Chroma collection: first load from disk (cache miss)")
    if not _INDEX_DIR.exists():
        return None
    client = chromadb.PersistentClient(path=str(_INDEX_DIR))
    try:
        col = client.get_collection(name="policy_chunks")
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
        col = client.get_collection("policy_chunks")
        return col.count() > 0
    except ChromaNotFoundError:
        return False
    except Exception as e:  # Intentional broad catch: index check must not crash app
        logger.warning("Index ready check error: %s", e)
        return False


# OPS-01: Show banner and halt if index is missing or empty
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
    st.session_state["embedding_cache"] = {}
if "messages" not in st.session_state:
    st.session_state["messages"] = []
if "conversation_history" not in st.session_state:
    st.session_state.conversation_history = []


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
        if uploaded:
            for i, c in enumerate(uploaded, 1):
                fn = c.get("filename") or c.get("section", "uploaded.pdf")
                page = c.get("page_or_anchor", "")
                st.write(f"{i}. {fn} \u2014 {page}")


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
# CSS design system
# ---------------------------------------------------------------------------
st.markdown(
    """<style>
    /* ── Page container — wider, better breathing room ── */
    .block-container {
        padding-top: 2rem !important;
        padding-bottom: 3rem !important;
        max-width: 860px !important;
    }
    /* ── Header ──────────────────────────────────── */
    .policy-header {
        display: flex;
        align-items: flex-start;
        gap: 1rem;
        padding: 1.25rem 0 1.1rem 0;
        border-bottom: 1px solid rgba(255,255,255,0.07);
        margin-bottom: 1.25rem;
    }
    .policy-header-accent {
        width: 4px;
        min-height: 3rem;
        background: linear-gradient(to bottom, #10b981, rgba(16,185,129,0.15));
        border-radius: 3px;
        flex-shrink: 0;
        margin-top: 0.05rem;
    }
    .policy-title {
        font-size: 1.5rem;
        font-weight: 700;
        color: #f0f2f8;
        margin: 0 0 0.25rem 0;
        line-height: 1.25;
        letter-spacing: -0.02em;
    }
    .policy-subtitle {
        font-size: 0.875rem;
        color: #9ca3af;
        margin: 0;
        line-height: 1.4;
    }
    .hero-meta {
        display: flex;
        gap: 1.25rem;
        margin-top: 0.65rem;
    }
    .hero-meta-item {
        display: flex;
        align-items: center;
        gap: 0.35rem;
        font-size: 0.72rem;
        color: #6b7585;
        letter-spacing: 0.02em;
    }
    .hero-meta-dot {
        width: 5px;
        height: 5px;
        border-radius: 50%;
        background: #10b981;
        opacity: 0.65;
        flex-shrink: 0;
    }
    /* ── Section labels ───────────────────────────── */
    .section-label {
        font-size: 0.68rem;
        font-weight: 700;
        color: #6b7585;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        margin: 0 0 0.45rem 0;
    }
    /* ── Mode description ─────────────────────────── */
    .mode-description {
        font-size: 0.8rem;
        color: #9ca3af;
        margin-top: 0.35rem;
        line-height: 1.4;
    }
    /* ── Example questions — 2-column grid ───────── */
    .empty-state-label {
        font-size: 0.68rem;
        font-weight: 700;
        color: #6b7585;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        margin: 1.5rem 0 0.6rem 0;
    }
    .example-list {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 0.5rem;
        margin-bottom: 1.5rem;
    }
    .example-q {
        background: #1a1d27;
        border: 1px solid rgba(255,255,255,0.07);
        border-left: 3px solid rgba(16,185,129,0.45);
        border-radius: 10px;
        padding: 0.65rem 0.9rem;
        font-size: 0.84rem;
        color: #c9cfe0;
        line-height: 1.5;
    }
    /* ── Answer separator ─────────────────────────── */
    .answer-separator {
        height: 1px;
        background: rgba(255,255,255,0.06);
        margin: 1.2rem 0 1rem 0;
    }
    /* ── Upload panel ─────────────────────────────── */
    .upload-panel-label {
        font-size: 0.7rem;
        font-weight: 600;
        color: #10b981;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        margin: 0 0 0.4rem 0;
    }
    /* ── Follow-up suggestion chips ───────────────── */
    .suggestion-label {
        font-size: 0.68rem;
        font-weight: 700;
        color: #6b7585;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        margin: 1.4rem 0 0.5rem 0;
    }
    /* Pill chip style for suggestion buttons — scoped via :has() */
    div[data-testid="element-container"]:has(.suggestion-label) ~ div .stButton button,
    div[data-testid="element-container"]:has(.suggestion-label) ~ div[data-testid="stHorizontalBlock"] .stButton button {
        font-size: 0.78rem !important;
        padding: 0.32rem 0.95rem 0.32rem 0.75rem !important;
        border-radius: 20px !important;
        background: rgba(20,23,32,0.45) !important;
        border: 1px solid rgba(255,255,255,0.11) !important;
        border-left: 3px solid rgba(16,185,129,0.42) !important;
        color: #b8c2d4 !important;
        font-weight: 400 !important;
        line-height: 1.45 !important;
        height: auto !important;
        min-height: 0 !important;
        white-space: normal !important;
        text-align: left !important;
        box-shadow: none !important;
    }
    div[data-testid="element-container"]:has(.suggestion-label) ~ div .stButton button:hover,
    div[data-testid="element-container"]:has(.suggestion-label) ~ div[data-testid="stHorizontalBlock"] .stButton button:hover {
        border-color: rgba(16,185,129,0.65) !important;
        border-left-color: rgba(16,185,129,0.65) !important;
        background: rgba(16,185,129,0.07) !important;
        color: #e2edf7 !important;
    }
    /* ── Pipeline details dashboard ───────────────── */
    .pipeline-separator {
        height: 1px;
        background: rgba(255,255,255,0.07);
        margin: 0 0 0.85rem 0;
    }
    div[data-testid="stExpander"] div[data-testid="stMetric"] {
        background: rgba(255,255,255,0.025);
        border-radius: 8px;
        border: 1px solid rgba(255,255,255,0.06);
        padding: 0.55rem 0.75rem !important;
    }
    /* ── Chat message bubbles — more breathing room ── */
    div[data-testid="stChatMessage"] {
        padding: 1rem 1.1rem !important;
        gap: 0.85rem !important;
    }
    /* ── Footer ───────────────────────────────────── */
    .footer-bar {
        border-top: 1px solid rgba(255,255,255,0.08);
        padding-top: 1.1rem;
        margin-top: 0.5rem;
    }
    .footer-disclaimer {
        font-size: 0.78rem;
        color: #6b7585;
        line-height: 1.55;
        margin: 0;
    }
    </style>""",
    unsafe_allow_html=True,
)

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

# ---------------------------------------------------------------------------
# Follow-up suggestions — rendered in the settled rerun after streaming (BUG-C1 fix)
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
    "What GPA is needed for the Dean\u2019s List?",
    "How is GPA calculated?",
    "What are the requirements for Latin honors?",
    "What is the policy for incomplete grades?",
]
if not st.session_state["messages"]:
    st.markdown('<div class="empty-state-label">Try asking</div>', unsafe_allow_html=True)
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
        st.success(f"\U0001f4c4 **{fname}** attached \u2014 {pg} pages, {ch} chunks")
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
if question := (st.chat_input("Ask about UNC Charlotte academic policies\u2026") or _clicked_example or _clicked_suggestion):
    # Guard: whitespace-only input
    if not question.strip():
        st.stop()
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
                with st.spinner(_spinner_text):
                    _first = next(_gen)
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
                    meta["type"] = "answer"
                    meta["citations"] = citations
                    meta["evidence_path"] = (
                        "Uploaded PDF only" if _pipeline_mode == "upload"
                        else "Official sources only"
                    )
                    _render_citations(citations, expanded=True)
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
                    _render_citations(citations, expanded=True)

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
        # Trigger a settled rerun so _pending_suggestions renders after chat history (BUG-C1)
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
