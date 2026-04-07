"""Shared constants for the UNC Charlotte Academic Policy Assistant pipeline."""

import os

# ---------------------------------------------------------------------------
# Model identifiers — single source of truth for all API calls
# ---------------------------------------------------------------------------

GENERATION_MODEL: str = "claude-sonnet-4-20250514"
# Anthropic model used for tool selection, answer generation, scope check, suggestions

EMBEDDING_MODEL: str = "text-embedding-3-small"
# OpenAI model used for query and chunk embeddings

# ---------------------------------------------------------------------------
# Vector store — collection and contract strings
# ---------------------------------------------------------------------------

COLLECTION_NAME: str = "policy_chunks"
# Chroma collection name for the official policy index

NOT_FOUND_RESPONSE: str = "Not Found in official sources."
# Exact string returned when the corpus lacks sufficient information

NOT_FOUND_UPLOAD_RESPONSE: str = "Not Found in uploaded PDF."
# Exact string returned when the uploaded PDF lacks sufficient information

# ---------------------------------------------------------------------------
# Chunking — controls paragraph splitting and overlap in ingest + upload
# ---------------------------------------------------------------------------

MAX_PARA_CHARS: int = 600
# longest observed paragraph in corpus is 572 chars; 600 gives margin

MIN_PARA_CHARS: int = 200
# paragraphs shorter than this are merged forward to avoid isolated headers

CHUNK_OVERLAP_CHARS: int = 120
# chars of prior chunk prepended to current chunk for cross-boundary context

EMBED_BATCH_SIZE: int = 100
# OpenAI text-embedding-3-small accepts up to 8192 tokens per batch request

# ---------------------------------------------------------------------------
# Retrieval — distance thresholds and top_k defaults
# ---------------------------------------------------------------------------

WEAK_RETRIEVAL_THRESHOLD: float = 1.05
# Chroma L2 distance above which a second retrieval round is triggered;
# calibrated from answerable range 0.56–0.98 vs not-found 1.10–1.26

UPLOAD_DISTANCE_THRESHOLD: float = 1.5
# upload chunks with L2 distance above this are dropped as irrelevant

UPLOAD_TOP_K: int = 5
# number of chunks retrieved from uploaded PDF collections

FALLBACK_TOP_K: int = 4
# number of chunks retrieved during two-round retrieval fallback

# ---------------------------------------------------------------------------
# Conversation history — truncation windows for API calls
# ---------------------------------------------------------------------------

HISTORY_TOOL_SELECTION: int = 10
# messages kept when building the tool-selection (first) API call;
# 10 items = 5 user/assistant turn pairs

HISTORY_ANSWER_GENERATION: int = 6
# messages kept when building the answer-generation (second) API call;
# shorter to leave token budget for retrieved context

HISTORY_SCOPE_CHECK: int = 4
# messages kept for the lightweight context-aware scope check;
# 4 items = last 2 turn pairs, enough to resolve pronouns

SCOPE_CONTENT_TRUNCATION: int = 100
# max chars per message when summarizing history for scope check;
# keeps the scope-check prompt small (max_tokens=10 response)

# ---------------------------------------------------------------------------
# API token budgets — max_tokens for each type of API call
# ---------------------------------------------------------------------------

TOOL_SELECTION_MAX_TOKENS: int = 256
# first call forces a tool use; response is just a tool_use block

ANSWER_GENERATION_MAX_TOKENS: int = 2048
# second call generates the full cited answer

REFINEMENT_MAX_TOKENS: int = 60
# two-round retrieval: model rewrites the search query in a few words

SUGGESTION_MAX_TOKENS: int = 120
# follow-up suggestions: JSON array of 2 short strings

SCOPE_CHECK_MAX_TOKENS: int = 10
# context-aware scope check: model responds with only "yes" or "no"

SUGGESTION_TIMEOUT: float = 10.0
# seconds before the suggestion API call is abandoned

# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

MAX_QUESTION_CHARS: int = 500
# questions over this length are rejected before any API call

# ---------------------------------------------------------------------------
# Security — upload, cache, and rate limits
# ---------------------------------------------------------------------------

MAX_UPLOAD_SIZE_MB: int = 20
# 20MB covers any reasonable policy PDF; blocks memory-bomb uploads

MAX_EMBEDDING_CACHE_SIZE: int = 500
# evict oldest entries after 500 unique queries (~3MB at 1536-dim float32)

MIN_QUERY_INTERVAL_SECONDS: float = 2.0
# per-session rate limit — blocks rapid-fire automated queries

# ---------------------------------------------------------------------------
# Sentinel and default values
# ---------------------------------------------------------------------------

DISTANCE_SENTINEL: float = float("inf")
# used in min() calls when a chunk has no distance — ensures it never wins

DEFAULT_TOP_K: int = 6
# default number of chunks when the model doesn't specify top_k in tool input

MAX_RETRIEVAL_TOP_K: int = 20
# server-side cap on top_k — prevents the model from requesting an
# unreasonably large result set regardless of what it specifies in the tool call

MAX_SUGGESTION_CHARS: int = 100
# follow-up suggestions longer than this are filtered out

LOG_TRUNCATION_LEN: int = 80
# max chars of question text included in log messages

CONFIDENCE_HIGH_THRESHOLD: float = 0.75
# L2 distance at or below this indicates high-confidence retrieval

CONFIDENCE_GOOD_THRESHOLD: float = 1.0
# L2 distance at or below this (above high) indicates good-confidence retrieval

SOURCE_TEXT_PREVIEW_LEN: int = 500
# max characters shown in the source text viewer to avoid UI overflow

# ---------------------------------------------------------------------------
# Paths — configurable via environment variables
# ---------------------------------------------------------------------------

CHROMA_PERSIST_DIR: str = os.getenv("CHROMA_PERSIST_DIR", "index/chroma/")
# Chroma vector store directory; override via CHROMA_PERSIST_DIR env var

# ---------------------------------------------------------------------------
# Retrieval — source-title keyword boosting
# ---------------------------------------------------------------------------

SOURCE_TITLE_BOOST: float = 0.30
# L2 distance bonus subtracted from chunks whose source title keywords match the query

BOOSTED_TOP_K: int = 10
# when source-title boosting is active, return this many chunks instead of effective_top_k

SOURCE_TITLE_STOP_WORDS: frozenset[str] = frozenset({
    "academic", "policy", "policies", "university", "unc", "charlotte",
    "student", "students", "undergraduate", "graduate", "program",
    "programs", "general", "regulation", "regulations", "information",
    "and", "of", "the", "for", "in", "at", "to", "a", "an",
})
# Words excluded when extracting distinctive keywords from source titles
