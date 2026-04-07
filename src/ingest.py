"""Ingestion pipeline: registry -> documents -> chunks -> embeddings -> Chroma index."""

import csv
import json
import logging
import re
import time
from pathlib import Path

import chromadb
import openai
from dotenv import load_dotenv

from src.clients import get_openai_client
from src.constants import (
    CHROMA_PERSIST_DIR,
    CHUNK_OVERLAP_CHARS,
    COLLECTION_NAME,
    EMBED_BATCH_SIZE,
    EMBEDDING_MODEL,
    MAX_PARA_CHARS,
    MIN_PARA_CHARS,
)

load_dotenv()

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent

HEADER_SEP = "=" * 70

_ANCHOR_STRIP_RE = re.compile(r"[^a-z0-9]+")


def _make_section_anchor(section: str) -> str:
    """Convert a section heading to a URL-safe anchor slug.

    Returns an empty string for unlabeled sections (no anchor to link to).

    Examples:
        "Grade Point Average"   → "#grade-point-average"
        "II. Academic Probation" → "#ii-academic-probation"
        "Dean's List"           → "#dean-s-list"
        "(Section not labeled)" → ""
    """
    if not section or section == "(Section not labeled)":
        return ""
    slug = _ANCHOR_STRIP_RE.sub("-", section.lower()).strip("-")
    return f"#{slug}"

# Pattern 1: Roman numeral / Chapter N / Section N headings
ROMAN_HEADING_RE = re.compile(
    r'^((?:[IVX]+\.|Chapter\s+\d+:?|Section\s+[IVX]+:?)\s+.+)$',
    re.MULTILINE,
)
# Pattern 2: Underline headings — "Grade Types and Scale\n---------------------"
UNDERLINE_HEADING_RE = re.compile(
    r'^([A-Z][^\n]+)\n-{3,}',
    re.MULTILINE,
)
# Pattern 3: All-caps labels — "CHANCELLOR'S LIST", "DEAN'S LIST"
ALLCAPS_HEADING_RE = re.compile(
    r"^([A-Z][A-Z\s']{4,59})$",
    re.MULTILINE,
)


def parse_source_url(text: str) -> str:
    """Extract URL from 'Source: <url>' line in the file header (first 5 lines)."""
    for line in text.splitlines()[:5]:
        if line.startswith("Source:"):
            url = line[len("Source:"):].strip()
            if url:
                return url
    return ""


def resolve_official_url(registry_entry: dict, file_text: str) -> str:
    """Resolve official_url with precedence. Raises ValueError if none found.

    Priority 1: 'official_url' column in source_registry.csv (entry.get — safe if column absent)
    Priority 2: 'Source: <url>' header line in the .txt file
    Failure: ValueError with source_id in message (never silently produce empty URL)
    """
    url = registry_entry.get("official_url", "").strip()
    if url:
        return url
    url = parse_source_url(file_text)
    if url:
        return url
    raise ValueError(
        f"No official_url for source_id={registry_entry['source_id']!r}. "
        "Add 'official_url' to source_registry.csv or ensure 'Source:' header exists in the .txt file."
    )


def load_registry(path: str = "data/source_registry.csv") -> list[dict]:
    """Read the source registry CSV and return a list of dicts."""
    full_path = REPO_ROOT / path
    logger.info("Loading registry from %s", full_path)
    with open(full_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    logger.info("Registry contains %d entries", len(rows))
    return rows


def load_documents(registry: list[dict]) -> list[dict]:
    """Read files referenced in registry entries. Returns list of {source_id, title, official_url, text}."""
    if not registry:
        logger.info("Registry is empty; returning no documents.")
        return []

    documents = []
    for entry in registry:
        file_path = REPO_ROOT / entry["url_or_path"]
        if not file_path.exists():
            logger.warning("File not found, skipping: %s", file_path)
            continue
        text = file_path.read_text(encoding="utf-8")

        # Resolve official_url with precedence (CSV column > Source: header > ValueError)
        official_url = resolve_official_url(entry, text)

        documents.append(
            {
                "source_id": entry["source_id"],
                "title": entry["title"],
                "official_url": official_url,
                "text": text,
            }
        )
        logger.info("Loaded document %s (%d chars)", entry["source_id"], len(text))

    logger.info("Loaded %d documents total", len(documents))
    return documents


def extract_body(text: str) -> str:
    """Strip the 4-line file header (Title/Source/Retrieved + === separator); return body only."""
    idx = text.find(HEADER_SEP)
    if idx == -1:
        return text.strip()
    return text[idx + len(HEADER_SEP):].strip()


def extract_headings(body: str) -> list[tuple[int, str]]:
    """Return sorted (char_pos, heading_text) for all headings found in body."""
    headings = []
    for pattern in (ROMAN_HEADING_RE, UNDERLINE_HEADING_RE, ALLCAPS_HEADING_RE):
        for m in pattern.finditer(body):
            headings.append((m.start(), m.group(1).strip()))
    headings.sort(key=lambda x: x[0])
    return headings


def assign_section(para_offset: int, headings: list[tuple[int, str]]) -> str:
    """Return the most recent heading at or before para_offset, or fallback label."""
    label = "(Section not labeled)"
    for pos, text in headings:
        if pos <= para_offset:
            label = text
        else:
            break
    return label


def split_into_paragraphs(body: str) -> list[str]:
    """Split body on double-newlines; guard overlong paragraphs at sentence boundaries.

    Short paragraphs (< MIN_PARA_CHARS) are merged forward into the following
    paragraph to avoid standalone header lines becoming isolated tiny chunks.
    This keeps section headers attached to their first content paragraph,
    improving retrieval quality.
    """
    raw_paras = re.split(r'\n\n+', body)
    # First pass: split/keep each raw paragraph within MAX_PARA_CHARS
    split_paras = []
    for para in raw_paras:
        para = para.strip()
        if not para:
            continue
        if len(para) <= MAX_PARA_CHARS:
            split_paras.append(para)
        else:
            # Safety fallback: split overlong paragraph at sentence boundary
            sentences = re.split(r'(?<=[.!?])\s+', para)
            current = ""
            for sentence in sentences:
                if current and len(current) + len(sentence) + 1 > MAX_PARA_CHARS:
                    split_paras.append(current.strip())
                    current = sentence
                else:
                    current = (current + " " + sentence).strip() if current else sentence
            if current:
                split_paras.append(current.strip())

    # Second pass: merge short paragraphs forward so isolated header lines
    # don't become standalone chunks (e.g. "Chapter 6: Prohibited Behaviors\n\n1. Cheating...")
    paragraphs = []
    pending = ""
    for para in split_paras:
        if pending:
            # Try to merge pending short paragraph with current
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


def chunk_documents(documents: list[dict]) -> list[dict]:
    """
    Split each document into paragraph-aware chunks with section labels and official_url.

    Each chunk dict carries: chunk_id, source_id, title, official_url, section, page_or_anchor, text
    No mid-sentence splits. Section labels from heading regex. official_url from document dict.
    """
    chunks = []
    for doc in documents:
        raw_text = doc["text"]
        source_id = doc["source_id"]
        title = doc["title"]
        official_url = doc["official_url"]  # populated by load_documents()

        body = extract_body(raw_text)
        headings = extract_headings(body)
        paragraphs = split_into_paragraphs(body)

        doc_chunks = []
        search_start = 0
        for idx, para in enumerate(paragraphs):
            para_offset = body.find(para, search_start)
            if para_offset == -1:
                para_offset = search_start
            search_start = para_offset + len(para)

            section = assign_section(para_offset, headings)

            # Prepend section heading to chunks that don't already begin with it.
            # This ensures every chunk carries enough context for retrieval — otherwise
            # paragraphs deep in a section (e.g. item 7 in a numbered list) rank low
            # because they lack the policy/section name that ties them to query terms.
            fallback = "(Section not labeled)"
            if section != fallback and not para.startswith(section):
                chunk_text = f"{section}\n\n{para}"
            else:
                chunk_text = para

            doc_chunks.append({
                "chunk_id": f"{source_id}_{idx}",
                "source_id": source_id,
                "title": title,
                "official_url": official_url,
                "section": section,
                "page_or_anchor": _make_section_anchor(section),
                "text": chunk_text,
            })

        # Apply overlap between consecutive chunks within the same document
        max_overlapped_len = int(MAX_PARA_CHARS * 1.2)
        overlapped = []
        for i, chunk in enumerate(doc_chunks):
            if i == 0:
                overlapped.append(chunk)
                continue
            prev_text = overlapped[i - 1]["text"]
            overlap_text = prev_text[-CHUNK_OVERLAP_CHARS:].strip()
            if overlap_text and not chunk["text"].startswith(overlap_text):
                combined = overlap_text + "\n\n" + chunk["text"]
                if len(combined) > max_overlapped_len:
                    combined = chunk["text"]  # drop overlap if combined is too long
                chunk = dict(chunk)
                chunk["text"] = combined
            overlapped.append(chunk)
        chunks.extend(overlapped)

    logger.info("Created %d chunks from %d documents", len(chunks), len(documents))
    return chunks


def generate_embeddings(texts: list[str]) -> list[list[float]]:
    """Call OpenAI text-embedding-3-small with retry on RateLimitError.

    Sends texts in batches of up to 100 items to stay within the API's
    per-request token limit (8192 tokens per batch).
    """
    client = get_openai_client()
    all_embeddings: list[list[float]] = []

    for batch_start in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[batch_start: batch_start + EMBED_BATCH_SIZE]
        backoff = 1
        for attempt in range(3):
            try:
                response = client.embeddings.create(
                    model=EMBEDDING_MODEL,
                    input=batch,
                )
                all_embeddings.extend(item.embedding for item in response.data)
                break
            except openai.RateLimitError:
                if attempt < 2:
                    logger.warning(
                        "Rate limited, retrying in %ds (attempt %d/3)", backoff, attempt + 1
                    )
                    time.sleep(backoff)
                    backoff *= 2
                else:
                    raise

    return all_embeddings


def build_chroma_index(
    chunks: list[dict], persist_directory: str = CHROMA_PERSIST_DIR
) -> None:
    """Create (or recreate) a Chroma collection with chunk embeddings."""
    full_path = str(REPO_ROOT / persist_directory)
    logger.info("Building Chroma index at %s", full_path)

    client = chromadb.PersistentClient(path=full_path)

    # Delete existing collection if present, then recreate
    existing = [c.name for c in client.list_collections()]
    if COLLECTION_NAME in existing:
        client.delete_collection(COLLECTION_NAME)
        logger.info("Deleted existing %s collection", COLLECTION_NAME)

    collection = client.create_collection(name=COLLECTION_NAME)

    if not chunks:
        logger.info("No chunks to index; created empty collection.")
        return

    # Generate embeddings in batches
    texts = [c["text"] for c in chunks]
    logger.info("Generating embeddings for %d chunks...", len(texts))
    embeddings = generate_embeddings(texts)

    ids = [c["chunk_id"] for c in chunks]
    documents = texts
    metadatas = [
        {
            "source_id": c["source_id"],
            "title": c["title"],
            "official_url": c["official_url"],
            "section": c["section"],
            "page_or_anchor": c["page_or_anchor"],
        }
        for c in chunks
    ]

    collection.add(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas,
    )
    logger.info("Indexed %d chunks into Chroma", len(ids))


def main() -> None:
    """CLI entrypoint: run the full ingestion pipeline."""
    logger.info("=== Ingestion pipeline started ===")

    registry = load_registry()
    documents = load_documents(registry)
    chunks = chunk_documents(documents)
    build_chroma_index(chunks)

    # Write chunk metadata (without text/embeddings)
    metadata_path = REPO_ROOT / "data" / "chunks_metadata_build.json"
    metadata_records = [
        {
            "chunk_id": c["chunk_id"],
            "source_id": c["source_id"],
            "title": c["title"],
            "official_url": c["official_url"],
            "section": c["section"],
            "page_or_anchor": c["page_or_anchor"],
        }
        for c in chunks
    ]
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata_records, f, indent=2)
    logger.info("Wrote chunk metadata to %s", metadata_path)

    # Summary
    logger.info("=== Ingestion pipeline complete ===")
    logger.info("  Registry entries: %d", len(registry))
    logger.info("  Documents loaded: %d", len(documents))
    logger.info("  Chunks created:   %d", len(chunks))


if __name__ == "__main__":
    main()
