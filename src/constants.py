"""Shared constants for the UNC Charlotte Academic Policy Assistant pipeline."""

import os

# ---------------------------------------------------------------------------
# Model identifiers — single source of truth for all API calls
# ---------------------------------------------------------------------------

GENERATION_MODEL: str = "claude-sonnet-4-6"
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
# 20MB covers any reasonable policy PDF

MAX_UPLOAD_CHUNKS: int = 5000
# about 500 full pages; a PDF with more text is refused before the embedding call

PDF_TIMEOUT_S: float = 15.0
# a PDF that needs longer is refused

MAX_PARALLEL_UPLOADS: int = 2
# the next uploads wait, so that the memory they need stays small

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

CONFIDENCE_HIGH_THRESHOLD: float = 0.85
# L2 distance below this indicates high-confidence retrieval (hybrid BM25+dense calibrated)

CONFIDENCE_GOOD_THRESHOLD: float = 1.05
# L2 distance below this (above high) indicates good-confidence retrieval
# Matches WEAK_RETRIEVAL_THRESHOLD and the agent Assess-Decide-Act loop boundaries

SOURCE_TEXT_PREVIEW_LEN: int = 500
# max characters shown in the source text viewer to avoid UI overflow

# ---------------------------------------------------------------------------
# API limits — requests, paid requests and chat history
# ---------------------------------------------------------------------------

RATE_LIMIT_REQUESTS: int = 30
# Maximum number of requests per client IP within the sliding window

RATE_LIMIT_WINDOW_S: float = 60.0
# Sliding window size in seconds for the per-IP rate limiter

MAX_PAID_REQUESTS_PER_DAY: int = 100
# questions and uploads of all visitors together; they cost money at Claude or OpenAI

MAX_PAID_REQUESTS_PER_VISITOR: int = 50
# so that one visitor cannot use up the day for everybody

MAX_REQUEST_BYTES: int = 1_000_000
# for everything except uploads; the page sends the whole chat with each question

MAX_HISTORY_MESSAGE_BYTES: int = 4_000
# bytes kept of one chat message; the longest answer in eval/results/golden_latest.json has 3,791

# ---------------------------------------------------------------------------
# Generation — system prompt addenda
# ---------------------------------------------------------------------------

HEDGING_ADDENDUM: str = (
    "\n\nNOTE: The retrieved context for this question is moderately relevant. "
    "Answer as precisely as possible from the context provided. "
    "If any aspect of the question is not fully covered, explicitly state what "
    "information is missing rather than inferring beyond the retrieved text."
)
# Appended to system prompt when retrieval confidence is GOOD (borderline)

PARTIAL_ANSWER_PREAMBLE: str = (
    "I found some related policy information but cannot fully answer your question "
    "from the official sources available. Here is what the retrieved documents contain:\n\n"
)
# Prepended to the generated answer when confidence remains LOW after refinement

PARTIAL_ANSWER_SUFFIX: str = (
    "\n\nFor complete or authoritative information on this topic, "
    "please contact the Office of the Registrar or the relevant academic office."
)
# Appended to the generated answer when confidence remains LOW after refinement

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

COLLOQUIAL_SOURCE_MAP: dict[str, str] = {
    # Academic distinctions — colloquial variants → canonical source title
    "dean's list": "Academic Distinctions",
    "deans list": "Academic Distinctions",
    "chancellor's list": "Academic Distinctions",
    "chancellors list": "Academic Distinctions",
    "honor roll": "Academic Distinctions",
    "graduation with distinction": "Academic Distinctions",
    "latin honors": "Academic Distinctions",
    "cum laude": "Academic Distinctions",
    "magna cum laude": "Academic Distinctions",
    "summa cum laude": "Academic Distinctions",
    # Academic integrity
    "cheating": "Academic Integrity",
    "plagiarism": "Academic Integrity",
    "academic dishonesty": "Academic Integrity",
    "plagiarize": "Academic Integrity",
    "honor code": "Academic Integrity",
    # Academic standing
    "kicked out": "Academic Standing",
    "suspended": "Academic Standing",
    "suspension": "Academic Standing",
    "academic suspension": "Academic Standing",
    "failing out": "Academic Standing",
    "academic probation": "Academic Standing",
    "on probation": "Academic Standing",
    "dismissal": "Academic Standing",
    "academic termination": "Academic Standing",
    # Grading
    "failing": "Grading",
    "failed the class": "Grading",
    "fail a course": "Grading",
    "gpa calculation": "Grading",
    "quality points": "Grading",
    "incomplete grade": "Grading",
    "i grade": "Grading",
    "grade of i": "Grading",
    "w grade": "Grading",
    "wf grade": "Grading",
    "pass fail": "Grading",
    "pass/fail": "Grading",
    "p/n grade": "Grading",
    "pass/unsatisfactory": "Grading",
    "pass/no-credit": "Grading",
    "ip grade": "Grading",
    "in progress grade": "Grading",
    "ip vs i grade": "Grading",
    "grade ip": "Grading",
    # Withdrawal
    "drop a class": "Withdrawal",
    "drop a course": "Withdrawal",
    "dropping a course": "Withdrawal",
    "withdraw from": "Withdrawal",
    "withdrawal": "Withdrawal",
    "course withdrawal": "Withdrawal",
    "medical withdrawal": "Withdrawal",
    # Grade replacement / appeals
    "grade replacement": "Grade Replacement",
    "replace a grade": "Grade Replacement",
    "retake a course": "Grade Replacement",
    "grade forgiveness": "Grade Replacement",
    "appeal a grade": "Grade Appeals",
    "grade appeal": "Grade Appeals",
    "dispute a grade": "Grade Appeals",
    # Graduation
    "graduation requirements": "Graduation",
    "graduate requirements": "Graduation",
    "degree requirements": "Graduation",
    "how many credits to graduate": "Graduation",
    "residency requirement": "Graduation",
    # Academic appeals
    "academic appeal": "Academic Appeals",
    "appeal a decision": "Academic Appeals",
    "petition": "Academic Appeals",
    # Registration (Undergraduate)
    "add drop": "Registration",
    "add/drop": "Registration",
    "register for classes": "Registration",
    "enrollment": "Registration",
    "course registration": "Registration",
    "audit a course": "Registration",
    "auditing": "Registration",
    "full time student": "Registration",
    "full-time enrollment": "Registration",
    "full time credits": "Registration",
    "how many credits full time": "Registration",
    "minimum credits full time": "Registration",
    # Registration (Graduate)
    "grad registration": "Registration",
    "graduate registration": "Registration",
    # Transfer credit (Undergraduate)
    "transfer credit": "Transfer Credit",
    "transfer credits": "Transfer Credit",
    "transfer my credits": "Transfer Credit",
    "community college credits": "Transfer Credit",
    "two-year institution": "Transfer Credit",
    # Transfer credit (Graduate)
    "grad transfer": "Transfer Credit",
    "graduate transfer credit": "Transfer Credit",
    "credit by exam": "Transfer Credit",
    "challenge exam": "Transfer Credit",
    # Academic calendar
    "reading day": "Academic Calendar",
    "academic calendar": "Academic Calendar",
    "semester dates": "Academic Calendar",
    "final exam schedule": "Academic Calendar",
    "instructional time": "Academic Calendar",
    # Declaring majors and minors
    "declare a major": "Declaring Undergraduate Majors and Minors",
    "declaring a major": "Declaring Undergraduate Majors and Minors",
    "change major": "Declaring Undergraduate Majors and Minors",
    "change my major": "Declaring Undergraduate Majors and Minors",
    "switch major": "Declaring Undergraduate Majors and Minors",
    "second degree": "Declaring Undergraduate Majors and Minors",
    "double major": "Declaring Undergraduate Majors and Minors",
    "minor": "Declaring Undergraduate Majors and Minors",
    "undeclared": "Declaring Undergraduate Majors and Minors",
}
# Maps colloquial student phrases to canonical UNC Charlotte source title substrings.
# Used by _detect_boosted_titles to trigger targeted secondary retrieval for
# queries that use everyday language instead of policy document terminology.
# Keys are lower-cased substrings; matching is case-insensitive substring search.
