"""Streamlit UI rendering helpers for the UNC Charlotte Policy Assistant.

Extracted from app.py to keep app.py as a pure orchestration file.
All functions call st.* APIs directly.

Import note: this module imports streamlit at the function level only
where necessary — that avoids import-time side effects when running
eval scripts that import from src.* without a Streamlit context.
"""

import html
from pathlib import Path

import streamlit as st

from src.constants import (
    CONFIDENCE_GOOD_THRESHOLD,
    CONFIDENCE_HIGH_THRESHOLD,
    SOURCE_TEXT_PREVIEW_LEN,
)


def render_citations(citations: list, *, expanded: bool = False) -> None:
    """Render citations inside a Streamlit expander.

    Splits citations into official sources and user-upload sources,
    renders each with optional source-text viewer. HTML-escapes
    source_text before rendering to prevent XSS from uploaded PDFs.
    """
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
                            f'<div class="source-text-viewer">'
                            f'{html.escape(_src_text[:SOURCE_TEXT_PREVIEW_LEN])}'
                            f"</div>",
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
                            f'<div class="source-text-viewer">'
                            f'{html.escape(_src_text[:SOURCE_TEXT_PREVIEW_LEN])}'
                            f"</div>",
                            unsafe_allow_html=True,
                        )


def render_citation_bar(citations: list) -> None:
    """Render a compact inline citation-pill summary above the expander."""
    if not citations:
        return
    seen: set[str] = set()
    sources: list[str] = []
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


def render_confidence_badge(retrieval_meta: dict | None) -> None:
    """Show a colour-coded confidence badge based on best L2 retrieval distance.

    BM25-only chunks carry a sentinel distance of 9999.0 (clamped from
    float('inf')). These are not real L2 distances and must be excluded
    before computing the best distance, matching the frontend JS logic
    (distances.filter(d => d < 100)). If no real distances remain after
    filtering, the badge is suppressed entirely.
    """
    if not retrieval_meta:
        return
    distances: list = retrieval_meta.get("chunk_distances", [])
    # Filter out BM25 sentinel values — any distance >= 100 is not a real L2 value
    real_distances = [d for d in distances if isinstance(d, (int, float)) and d < 100]
    if not real_distances:
        return  # no real Chroma distances — suppress badge rather than show misleading value
    best: float = min(real_distances)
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


def render_assistant_msg(msg: dict, *, expanded_sources: bool = False) -> None:
    """Render an assistant message from session state into the chat container.

    Handles all response types: greeting, not_found, refusal, clarification,
    input_invalid, and answer.
    """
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
        render_confidence_badge(meta.get("retrieval_meta"))
        render_citation_bar(meta.get("citations", []))
        st.markdown('<div class="answer-separator"></div>', unsafe_allow_html=True)
        render_citations(meta.get("citations", []), expanded=expanded_sources)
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


def load_css() -> str:
    """Read the CSS stylesheet from static/styles.css relative to the repo root."""
    css_path = Path(__file__).resolve().parent.parent / "static" / "styles.css"
    return css_path.read_text()
