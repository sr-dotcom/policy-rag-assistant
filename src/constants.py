"""Shared constants for the UNC Charlotte Academic Policy Assistant pipeline."""

import os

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

UPLOAD_DISTANCE_GAP: float = 0.20
# max gap between upload best and official best before dropping uploads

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
