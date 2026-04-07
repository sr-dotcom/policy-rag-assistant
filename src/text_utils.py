"""Shared text processing utilities.

Both src/ingest.py and src/pdf_utils.py use identical paragraph-splitting
logic. This module provides the single implementation to eliminate that
duplication.
"""

import re

from src.constants import MAX_PARA_CHARS, MIN_PARA_CHARS


def split_paragraphs(body: str) -> list[str]:
    """Split body text into paragraphs with overlong-paragraph guard and short-para merge.

    Algorithm (two passes):
    1. Split on double-newlines. For paragraphs exceeding MAX_PARA_CHARS,
       split further at sentence boundaries (.!?) to stay within the limit.
    2. Merge paragraphs shorter than MIN_PARA_CHARS forward into the next
       paragraph, so isolated header lines don't become standalone tiny chunks.

    Args:
        body: Raw text body — the document content after header stripping
              (official sources) or per-page text (PDF uploads).

    Returns:
        List of paragraph strings. No paragraph exceeds MAX_PARA_CHARS chars.
        The list may be empty if body contains only whitespace.
    """
    raw_paras = re.split(r"\n\n+", body)

    # Pass 1: enforce MAX_PARA_CHARS
    split_paras: list[str] = []
    for para in raw_paras:
        para = para.strip()
        if not para:
            continue
        if len(para) <= MAX_PARA_CHARS:
            split_paras.append(para)
        else:
            # Safety fallback: split overlong paragraph at sentence boundary
            sentences = re.split(r"(?<=[.!?])\s+", para)
            current = ""
            for sentence in sentences:
                if current and len(current) + len(sentence) + 1 > MAX_PARA_CHARS:
                    split_paras.append(current.strip())
                    current = sentence
                else:
                    current = (current + " " + sentence).strip() if current else sentence
            if current:
                split_paras.append(current.strip())

    # Pass 2: merge short paragraphs forward so isolated header lines
    # don't become standalone chunks.
    paragraphs: list[str] = []
    pending = ""
    for para in split_paras:
        if pending:
            merged = pending + "\n\n" + para
            if len(merged) <= MAX_PARA_CHARS:
                pending = merged
            else:
                # Merged would be too long — emit pending as-is and start fresh
                paragraphs.append(pending)
                pending = para if len(para) < MIN_PARA_CHARS else ""
                if not pending:
                    paragraphs.append(para)
        elif len(para) < MIN_PARA_CHARS:
            pending = para
        else:
            paragraphs.append(para)
    if pending:
        paragraphs.append(pending)

    return paragraphs
