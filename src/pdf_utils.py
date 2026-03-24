"""PDF utilities: extract text, chunk, and embed uploaded PDFs for temporary retrieval."""

import logging
import re

import chromadb
import fitz  # PyMuPDF
import openai
from dotenv import load_dotenv

from src.clients import get_openai_client
from src.constants import EMBED_BATCH_SIZE, EMBEDDING_MODEL, MAX_PARA_CHARS, MIN_PARA_CHARS

load_dotenv()

logger = logging.getLogger(__name__)

# Allowlist markers — at least one must appear on page 1 text (case-insensitive)
_UNCC_MARKERS = [
    "unc charlotte",
    "university of north carolina at charlotte",
    "charlotte.edu",
    "uncc",
]


def validate_uncc_upload(pdf_bytes: bytes) -> tuple[bool, str]:
    """Check whether a PDF appears to be an official UNC Charlotte document.

    Examines the first page text for UNC Charlotte markers.
    Returns ``(accepted, reason)`` — *reason* is empty on success.
    """
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        if len(doc) == 0:
            doc.close()
            return False, "PDF has no pages."
        first_page_text = doc[0].get_text("text").strip().lower()
        doc.close()
    except Exception as e:  # Intentional broad catch: PyMuPDF raises various internal errors for corrupt PDFs
        logger.debug("PDF validation failed: %s", e)
        return False, "Could not read the PDF."

    if not first_page_text:
        return False, "First page has no extractable text."

    for marker in _UNCC_MARKERS:
        if marker in first_page_text:
            return True, ""

    return (
        False,
        "This upload was not loaded. Only official UNC Charlotte policy "
        "PDFs are supported in this mode.",
    )


def extract_text_by_page(pdf_bytes: bytes) -> list[dict]:
    """Extract text from PDF bytes, returning a list of {page: int, text: str}.

    Pages are 1-indexed. Pages with no extractable text are skipped.
    """
    pages = []
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text("text").strip()
            if text:
                pages.append({"page": page_num + 1, "text": text})
        doc.close()
    except Exception as e:  # Intentional broad catch: PyMuPDF raises various errors for malformed pages
        logger.exception("Failed to extract text from PDF: %s", e)
    return pages


def chunk_pdf_pages(pages: list[dict], filename: str) -> list[dict]:
    """Chunk extracted PDF pages into retrieval-ready dicts.

    Uses paragraph-splitting logic matching ingest.py conventions.
    """
    chunks = []
    chunk_idx = 0

    for page_info in pages:
        page_num = page_info["page"]
        page_text = page_info["text"]

        # Split on double-newlines
        raw_paras = re.split(r"\n\n+", page_text)
        paragraphs: list[str] = []

        for para in raw_paras:
            para = para.strip()
            if not para:
                continue
            if len(para) <= MAX_PARA_CHARS:
                paragraphs.append(para)
            else:
                sentences = re.split(r"(?<=[.!?])\s+", para)
                current = ""
                for sentence in sentences:
                    if current and len(current) + len(sentence) + 1 > MAX_PARA_CHARS:
                        paragraphs.append(current.strip())
                        current = sentence
                    else:
                        current = (current + " " + sentence).strip() if current else sentence
                if current:
                    paragraphs.append(current.strip())

        # Merge short paragraphs forward
        merged: list[str] = []
        pending = ""
        for para in paragraphs:
            if pending:
                combined = pending + "\n\n" + para
                if len(combined) <= MAX_PARA_CHARS:
                    pending = combined
                else:
                    merged.append(pending)
                    pending = para if len(para) < MIN_PARA_CHARS else ""
                    if not pending:
                        merged.append(para)
            elif len(para) < MIN_PARA_CHARS:
                pending = para
            else:
                merged.append(para)
        if pending:
            merged.append(pending)

        for para in merged:
            chunks.append({
                "chunk_id": f"upload_{chunk_idx}",
                "source_id": "user_upload",
                "source_title": "User Upload",
                "official_url": "",
                "section": f"Page {page_num}",
                "page_or_anchor": f"Page {page_num}",
                "text": para,
                "source_type": "user_upload",
                "filename": filename,
            })
            chunk_idx += 1

    logger.info("Chunked uploaded PDF '%s': %d chunks from %d pages", filename, len(chunks), len(pages))
    return chunks


def build_upload_collection(chunks: list[dict], collection_name: str = "user_upload") -> chromadb.Collection | None:
    """Embed chunks and store in an ephemeral in-memory Chroma collection.

    Returns the collection, or None if no chunks or embedding fails.
    """
    if not chunks:
        return None

    texts = [c["text"] for c in chunks]

    # Generate embeddings
    client = get_openai_client()
    embeddings: list[list[float]] = []
    for batch_start in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[batch_start : batch_start + EMBED_BATCH_SIZE]
        try:
            response = client.embeddings.create(
                model=EMBEDDING_MODEL,
                input=batch,
            )
            embeddings.extend(item.embedding for item in response.data)
        except openai.OpenAIError as e:
            logger.error("Embedding generation failed for upload chunks: %s", e)
            return None

    # Ephemeral Chroma — no persistence
    ephemeral_client = chromadb.Client()
    existing = [c.name for c in ephemeral_client.list_collections()]
    if collection_name in existing:
        ephemeral_client.delete_collection(collection_name)

    collection = ephemeral_client.create_collection(name=collection_name)
    collection.add(
        ids=[c["chunk_id"] for c in chunks],
        documents=texts,
        embeddings=embeddings,
        metadatas=[
            {
                "source_id": c["source_id"],
                "title": c["source_title"],
                "official_url": "",
                "section": c["section"],
                "page_or_anchor": c["page_or_anchor"],
                "source_type": "user_upload",
                "filename": c["filename"],
            }
            for c in chunks
        ],
    )
    logger.info("Built ephemeral upload collection: %d chunks", len(chunks))
    return collection
