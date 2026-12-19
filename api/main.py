"""FastAPI application entry-point for the UNC Charlotte Academic Policy Assistant.

Startup
-------
    uvicorn api.main:app --host 0.0.0.0 --port 8000

The lifespan handler loads the Chroma collection once at startup; all
endpoints share the same objects through app.state rather than
re-initialising per request.

Rate limiting
-------------
A simple in-process sliding-window counter is used (30 req/min per visitor),
and questions and uploads have a limit per day, because they cost money.
This is sufficient for the academic-project deployment footprint; a
production service would replace this with Redis + token-bucket.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import threading
import time
from collections import Counter, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import chromadb
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api.models import FeedbackRequest, HealthResponse, QueryRequest, QueryResponse, UploadResponse
from api.sessions import session_manager
from src.client_ip import client_ip, visitor_key
from src.constants import (
    CHROMA_PERSIST_DIR,
    COLLECTION_NAME,
    GENERATION_MODEL,
    MAX_PAID_REQUESTS_PER_DAY,
    MAX_PAID_REQUESTS_PER_VISITOR,
    MAX_PARALLEL_UPLOADS,
    MAX_REQUEST_BYTES,
    MAX_UPLOAD_CHUNKS,
    MAX_UPLOAD_SIZE_MB,
    RATE_LIMIT_REQUESTS,
    RATE_LIMIT_WINDOW_S,
)
from src.exceptions import APIAuthenticationError, APIServiceError
from src.logging_config import configure_logging
from src.logging_utils import new_request_id
from src.pdf_utils import (
    build_upload_collection,
    chunk_pdf_pages,
    extract_text_by_page,
    validate_uncc_upload,
)
from src.pipeline.answer import answer

logger = logging.getLogger(__name__)


def _sse_dumps(obj: Any) -> bytes:
    """Serialize *obj* to JSON bytes, replacing non-finite floats with a large
    finite value so the output is always valid JSON (JSON does not support
    ``Infinity`` or ``NaN``).  Chromium's ``JSON.parse`` rejects bare
    ``Infinity`` literals emitted by Python's stdlib ``json.dumps``.
    """

    def _sanitize(val: Any) -> Any:
        if isinstance(val, float) and (math.isinf(val) or math.isnan(val)):
            return 9999.0
        if isinstance(val, dict):
            return {k: _sanitize(v) for k, v in val.items()}
        if isinstance(val, list):
            return [_sanitize(v) for v in val]
        return val

    return json.dumps(_sanitize(obj)).encode()


# ---------------------------------------------------------------------------
# Configuration from environment
# ---------------------------------------------------------------------------

_CORS_ORIGINS_DEFAULT = "http://localhost:3000,http://localhost:8000"
# PRODUCTION NOTE: Set the CORS_ORIGINS environment variable in .env before deployment.
# Example for policy.gnsr.dev:
#   CORS_ORIGINS=https://policy.gnsr.dev,http://localhost:8000
# The default value (localhost only) will reject cross-origin requests from the
# production domain, causing all API calls from the deployed frontend to fail.
_CORS_ORIGINS: list[str] = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", _CORS_ORIGINS_DEFAULT).split(",")
    if o.strip()
]

_MAX_UPLOAD_BYTES: int = MAX_UPLOAD_SIZE_MB * 1024 * 1024

# Rate limit thresholds — imported from src.constants (single source of truth)
_RATE_LIMIT_REQUESTS: int = RATE_LIMIT_REQUESTS
_RATE_LIMIT_WINDOW_S: float = RATE_LIMIT_WINDOW_S

# ---------------------------------------------------------------------------
# In-process limits (keyed by visitor_key(ip))
# ---------------------------------------------------------------------------

# Maps visitor -> deque of request timestamps (floats, seconds since epoch)
_rate_limit_state: dict[str, deque[float]] = {}

# The count of the day is in memory, so a restart sets it to 0. The last protection is
# the monthly limit in the Claude and OpenAI accounts.
_paid_today: Counter[str] = Counter()
_paid_day: date | None = None

_DAILY_LIMIT_TEXT: str = "This free demo has a daily limit, and today it is used up. Please come back tomorrow."


def _is_rate_limited(ip: str) -> bool:
    """Return True if *ip* has exceeded the rate limit.

    Keeps only timestamps within the current sliding window.
    """
    now = time.monotonic()
    window_start = now - _RATE_LIMIT_WINDOW_S
    if len(_rate_limit_state) > 10_000:
        for idle in [key for key, times in _rate_limit_state.items() if times[-1] < window_start]:
            del _rate_limit_state[idle]
    q = _rate_limit_state.setdefault(ip, deque())
    # Evict timestamps older than the window
    while q and q[0] < window_start:
        q.popleft()
    if len(q) >= _RATE_LIMIT_REQUESTS:
        return True
    q.append(now)
    return False


def _daily_limit_reached(visitor: str) -> bool:
    """Count one question or upload, unless the day (UTC) is used up."""
    global _paid_day
    today = datetime.now(UTC).date()
    if today != _paid_day:
        _paid_day = today
        _paid_today.clear()
    if _paid_today[visitor] >= MAX_PAID_REQUESTS_PER_VISITOR or _paid_today.total() >= MAX_PAID_REQUESTS_PER_DAY:
        return True
    _paid_today[visitor] += 1
    return False


# ---------------------------------------------------------------------------
# Lifespan — startup / shutdown
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[type-arg]
    """Load shared resources once at startup; release on shutdown."""
    configure_logging(level=os.getenv("LOG_LEVEL", "INFO"))
    logger.info("startup | loading Chroma collection")

    persist_dir = Path(CHROMA_PERSIST_DIR)
    collection: Any = None
    chunk_count: int = 0

    if persist_dir.exists():
        try:
            client = chromadb.PersistentClient(path=str(persist_dir))
            collection = client.get_collection(name=COLLECTION_NAME)
            chunk_count = collection.count()
            logger.info("startup | collection=%s chunks=%d", COLLECTION_NAME, chunk_count)
        except Exception as exc:  # Intentional broad catch: Chroma errors are untyped
            logger.warning("startup | Chroma unavailable: %s — serving in degraded mode", exc)
    else:
        logger.warning("startup | index dir '%s' not found — serving in degraded mode", persist_dir)

    start_time = time.monotonic()

    app.state.collection = collection
    app.state.chunk_count = chunk_count
    app.state.start_time = start_time

    yield


# ---------------------------------------------------------------------------
# Application instance
# ---------------------------------------------------------------------------

app = FastAPI(
    title="UNC Charlotte Academic Policy Assistant",
    version="1.0.0",
    description=(
        "Citation-first RAG Q&A system for UNC Charlotte academic policies. "
        "Powered by Claude and ChromaDB."
    ),
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS middleware
# ---------------------------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Request size
# ---------------------------------------------------------------------------


class _BodyLimit:
    """Stop reading a request that is too large. Its Content-Length header may be missing or wrong."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        left = _MAX_UPLOAD_BYTES + MAX_REQUEST_BYTES if scope.get("path") == "/api/upload" else MAX_REQUEST_BYTES

        async def limited_receive() -> Message:
            nonlocal left
            message = await receive()
            left -= len(message.get("body", b""))
            if left < 0:
                raise HTTPException(status_code=413, detail="The request is too large.")
            return message

        await self.app(scope, limited_receive, send)


app.add_middleware(_BodyLimit)


# ---------------------------------------------------------------------------
# Rate-limiting middleware
# ---------------------------------------------------------------------------


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Enforce the rate limit and the daily limit before any endpoint runs."""
    # Resolve the real client via the trusted-proxy chain (see src/client_ip.py).
    # Previously this read X-Forwarded-For's leftmost entry, which is both
    # client-spoofable and — behind cloudflared in host netns — always the Docker
    # gateway, so every caller shared one rate-limit bucket.
    ip = client_ip(
        request.client.host if request.client else None,
        request.headers,
    )

    # Expose the resolved address so endpoint handlers can log it too.
    request.state.client_ip = ip

    visitor = visitor_key(ip)
    if _is_rate_limited(visitor):
        logger.warning(
            "rate_limited | ip=%s path=%s", ip, request.url.path
        )
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "detail": "Rate limit exceeded. Maximum 30 requests per minute.",
                "retry_after_s": _RATE_LIMIT_WINDOW_S,
            },
        )

    costs_money = request.method == "POST" and request.scope["path"].startswith(("/api/query", "/api/upload"))
    if costs_money and _daily_limit_reached(visitor):
        logger.warning("daily_limit | ip=%s path=%s", ip, request.url.path)
        return JSONResponse(  # the page shows "error" for a question and "detail" for an upload
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"error": _DAILY_LIMIT_TEXT, "detail": _DAILY_LIMIT_TEXT},
        )

    response = await call_next(request)

    # Access log keyed on the real client. uvicorn's own --access-log reports the
    # TCP peer (the Docker gateway behind cloudflared), so it cannot be used to
    # attribute traffic; this line is the authoritative one.
    logger.info(
        "access | ip=%s method=%s path=%s status=%s",
        ip,
        request.method,
        request.url.path,
        response.status_code,
    )
    return response


# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------


@app.exception_handler(APIAuthenticationError)
async def auth_error_handler(request: Request, exc: APIAuthenticationError) -> JSONResponse:
    """Map authentication failures to 503 (service unavailable, not client error)."""
    logger.error("auth_error | %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Service unavailable — authentication error. Try again later."},
    )


@app.exception_handler(APIServiceError)
async def service_error_handler(request: Request, exc: APIServiceError) -> JSONResponse:
    """Map transient API errors to 503."""
    logger.error("service_error | %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Service temporarily unavailable. Please retry in a moment."},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return 422 with structured error details for invalid request bodies."""
    errors = [{key: e[key] for key in ("type", "loc", "msg")} for e in exc.errors()]  # without the input
    logger.info("validation_error | %s %s: %s", request.method, request.url.path, errors)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": errors},
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_RESPONSE_TYPE_MAP: dict[str, str] = {
    # pipeline returns these types not in QueryResponse Literal — normalise them
    "clarification": "greeting",   # model asked for clarification → treat as greeting-class
    "input_invalid": "not_found",  # invalid input → treat as not_found for API consumers
}


def _build_query_response(pipeline_result: dict) -> QueryResponse:
    """Convert a run_pipeline() result dict to a QueryResponse model instance.

    Maps internal pipeline response_type values that are not in the public API
    Literal ("clarification", "input_invalid") to their closest public equivalents
    so Pydantic validation never raises a 500 on valid pipeline output.
    """
    raw_type = pipeline_result.get("response_type", "not_found")
    response_type = _RESPONSE_TYPE_MAP.get(raw_type, raw_type)
    # Normalise each citation dict to include all CitationItem fields so the sync
    # endpoint returns identical citation shapes to the streaming SSE payload.
    raw_citations = pipeline_result.get("citations", [])
    citations = [
        {
            "source_title": c.get("source_title", ""),
            "section": c.get("section", ""),
            "page_or_anchor": c.get("page_or_anchor", ""),
            "official_url": c.get("official_url", ""),
            "source_text": c.get("source_text", ""),
            "source_type": c.get("source_type", "official"),
            "citation": c.get("citation", ""),
        }
        for c in raw_citations
    ]
    return QueryResponse(
        answer=pipeline_result.get("answer", ""),
        citations=citations,
        response_type=response_type,
        redirect=pipeline_result.get("redirect"),
        retrieval_meta=pipeline_result.get("retrieval_meta"),
        suggestions=pipeline_result.get("suggestions", []),
        confidence=pipeline_result.get("confidence"),
    )


# ---------------------------------------------------------------------------
# Health endpoint
# ---------------------------------------------------------------------------


@app.get(
    "/api/health",
    response_model=HealthResponse,
    summary="Service health check",
    tags=["System"],
)
async def health(request: Request) -> HealthResponse:
    """Return service status, index size, model name, and uptime."""
    rid = new_request_id()
    uptime_s = time.monotonic() - request.app.state.start_time
    collection = request.app.state.collection
    chunk_count: int = request.app.state.chunk_count

    # Re-read count from collection if available (reflects any runtime re-ingestion)
    if collection is not None:
        try:
            chunk_count = collection.count()
        except Exception as exc:  # Intentional broad catch: Chroma errors are untyped
            logger.warning("health | collection.count() failed rid=%s: %s", rid, exc)

    health_status = "ok" if collection is not None else "degraded"
    logger.info(
        "health | rid=%s status=%s chunks=%d uptime_s=%.1f",
        rid, health_status, chunk_count, uptime_s,
    )
    return HealthResponse(
        status=health_status,
        index_chunks=chunk_count,
        model=GENERATION_MODEL,
        uptime_s=round(uptime_s, 3),
    )


# ---------------------------------------------------------------------------
# Upload endpoint
# ---------------------------------------------------------------------------

_UPLOAD_SLOTS = asyncio.Semaphore(MAX_PARALLEL_UPLOADS)


async def _upload_slot() -> AsyncIterator[None]:
    async with _UPLOAD_SLOTS:
        yield


@app.post(
    "/api/upload",
    response_model=UploadResponse,
    dependencies=[Depends(_upload_slot)],
    summary="Upload a UNC Charlotte policy PDF for temporary retrieval",
    tags=["Upload"],
)
async def upload(
    request: Request,
    file: UploadFile = File(..., description="PDF file to upload (max 20 MB)."),
) -> UploadResponse:
    """Accept a PDF upload, validate it as UNC Charlotte content, embed it, and return a session ID.

    The caller passes the returned ``upload_session_id`` in subsequent
    POST /api/query requests with ``mode='upload'``.

    Errors:
    - 400 if the PDF is rejected by the UNC Charlotte validator.
    - 413 if the file exceeds MAX_UPLOAD_SIZE_MB, or its text MAX_UPLOAD_CHUNKS.
    - 422 if no file is provided (standard FastAPI validation).
    """
    rid = new_request_id()
    filename = (file.filename or "upload.pdf")[:200]
    logger.info("upload | rid=%s filename=%s", rid, filename)

    # ---- Read bytes -------------------------------------------------------
    pdf_bytes = await file.read()

    # ---- Size guard -------------------------------------------------------
    if len(pdf_bytes) > _MAX_UPLOAD_BYTES:
        logger.warning(
            "upload | rid=%s filename=%s size=%d exceeds limit=%d",
            rid, filename, len(pdf_bytes), _MAX_UPLOAD_BYTES,
        )
        return JSONResponse(  # type: ignore[return-value]
            status_code=413,
            content={
                "detail": (
                    f"File exceeds the {MAX_UPLOAD_SIZE_MB} MB upload limit "
                    f"({len(pdf_bytes) / 1_048_576:.1f} MB received)."
                )
            },
        )

    # ---- UNC Charlotte validation ------------------------------------------
    accepted, reason = await asyncio.to_thread(validate_uncc_upload, pdf_bytes)
    if not accepted:
        logger.info("upload | rid=%s filename=%s rejected: %s", rid, filename, reason)
        return JSONResponse(  # type: ignore[return-value]
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": reason},
        )

    # ---- Extract, chunk, embed (blocking I/O — run in thread pool) ---------
    loop = asyncio.get_running_loop()

    def _process() -> tuple[list[dict], list[dict], Any]:
        pages = extract_text_by_page(pdf_bytes)
        chunks = chunk_pdf_pages(pages, filename)
        collection = build_upload_collection(chunks) if len(chunks) <= MAX_UPLOAD_CHUNKS else None
        return pages, chunks, collection

    pages, chunks, collection = await loop.run_in_executor(None, _process)

    if len(chunks) > MAX_UPLOAD_CHUNKS:
        logger.warning(
            "upload | rid=%s filename=%s chunks=%d exceeds limit=%d",
            rid, filename, len(chunks), MAX_UPLOAD_CHUNKS,
        )
        return JSONResponse(  # type: ignore[return-value]
            status_code=413,
            content={
                "detail": (
                    f"This PDF has too much text ({len(chunks):,} passages, the limit is {MAX_UPLOAD_CHUNKS:,}). "
                    "Please upload only the part that you need."
                )
            },
        )

    if collection is None:
        logger.warning("upload | rid=%s filename=%s — no chunks produced", rid, filename)
        return JSONResponse(  # type: ignore[return-value]
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Could not read the text of the PDF."},
        )

    # ---- Register session --------------------------------------------------
    session_id = uuid4().hex
    page_count = len(pages)
    chunk_count = len(chunks)

    session_manager.store(
        session_id=session_id,
        collection=collection,
        filename=filename,
        page_count=page_count,
        chunk_count=chunk_count,
    )

    logger.info(
        "upload | rid=%s session_id=%s filename=%s pages=%d chunks=%d",
        rid, session_id, filename, page_count, chunk_count,
    )

    return UploadResponse(
        upload_session_id=session_id,
        page_count=page_count,
        chunk_count=chunk_count,
        filename=filename,
    )


# ---------------------------------------------------------------------------
# Audience filter helper
# ---------------------------------------------------------------------------


def _audience_to_where(audience: str | None) -> dict | None:
    """Convert explicit audience selection to a Chroma where-filter.

    Returns a filter dict when audience is set, None to preserve auto-detection.
    """
    if audience is None:
        return None
    return {"applies_to": {"$in": [audience, "both"]}}


# ---------------------------------------------------------------------------
# Canonical pipeline drain helper
# ---------------------------------------------------------------------------


def _pipeline_result_from_events(gen) -> dict:  # type: ignore[type-arg]
    """Drain the answer() generator and collect results into a dict for _build_query_response().

    Event semantics:
      meta     — capture citations, retrieval_meta + confidence level (precedes tokens)
      token    — accumulate text deltas
      done     — terminal after tokens; full_answer, response_type, citations, suggestions
      complete — early-exit path; answer, response_type, citations, redirect, retrieval_meta
      error    — Claude or OpenAI failed; raised, so the reply is a 503
    """
    result: dict = {
        "answer": "",
        "citations": [],
        "response_type": "not_found",
        "redirect": None,
        "retrieval_meta": None,
        "suggestions": [],
        "confidence": None,
    }
    text_chunks: list[str] = []
    for event in gen:
        d = event.to_dict()
        t = d.get("type")
        if t == "meta":
            result["citations"] = d.get("citations", [])
            result["retrieval_meta"] = d.get("retrieval_meta")
            result["confidence"] = d.get("retrieval_explanation", {}).get("confidence_tier")
        elif t == "token":
            text_chunks.append(d.get("text", ""))
        elif t == "done":
            result["answer"] = d.get("full_answer", "".join(text_chunks))
            result["response_type"] = d.get("response_type", result["response_type"])
            result["citations"] = d.get("citations", result["citations"])
            result["suggestions"] = d.get("suggestions", [])
        elif t == "complete":
            result["answer"] = d.get("answer", "")
            result["response_type"] = d.get("response_type", "not_found")
            result["citations"] = d.get("citations", [])
            result["redirect"] = d.get("redirect")
            if "retrieval_meta" in d:
                result["retrieval_meta"] = d["retrieval_meta"]
            result["suggestions"] = d.get("suggestions", [])
        elif t == "error":
            raise APIServiceError(d["error"])
    if text_chunks and not result["answer"]:
        result["answer"] = "".join(text_chunks)
    return result


# ---------------------------------------------------------------------------
# Sync query endpoint
# ---------------------------------------------------------------------------


@app.post(
    "/api/query",
    response_model=QueryResponse,
    summary="Answer a policy question (synchronous)",
    tags=["Query"],
)
def query(request: Request, body: QueryRequest) -> QueryResponse:
    """Run the full RAG pipeline synchronously and return the complete answer."""
    # No async: FastAPI then runs this in a worker thread.
    rid = new_request_id()
    logger.info(
        "query | rid=%s mode=%s question=%s",
        rid, body.mode, body.question[:80],
    )

    # ---- Upload session routing -------------------------------------------
    upload_collection = None
    upload_filename = ""

    if body.mode == "upload":
        if not body.upload_session_id:
            logger.info("query | rid=%s mode=upload missing upload_session_id", rid)
            return JSONResponse(  # type: ignore[return-value]
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"error": "upload_session_id is required when mode='upload'."},
            )
        session = session_manager.get(body.upload_session_id)
        if session is None:
            logger.info(
                "query | rid=%s upload_session_id=%s not found or expired",
                rid, body.upload_session_id,
            )
            return JSONResponse(  # type: ignore[return-value]
                status_code=status.HTTP_404_NOT_FOUND,
                content={"error": "Upload session not found or expired. Please re-upload your PDF."},
            )
        upload_collection = session["collection"]
        upload_filename = session["filename"]
        logger.info(
            "query | rid=%s upload_session_id=%s filename=%s resolved",
            rid, body.upload_session_id, upload_filename,
        )

    # ---- Conversation history --------------------------------------------
    conversation_history = (
        [turn.model_dump() for turn in body.conversation_history]
        if body.conversation_history
        else None
    )

    audience_where = _audience_to_where(body.audience)
    result = _pipeline_result_from_events(answer(
        question=body.question,
        mode=body.mode,
        conversation_history=conversation_history,
        collection=request.app.state.collection if body.mode == "official" else None,
        embedding_cache=None,
        upload_collection=upload_collection,
        upload_filename=upload_filename,
        audience_where=audience_where,
    ))

    response = _build_query_response(result)
    logger.info(
        "query | rid=%s response_type=%s citations=%d pipeline=canonical",
        rid, response.response_type, len(response.citations),
    )
    return response


# ---------------------------------------------------------------------------
# SSE streaming endpoint
# ---------------------------------------------------------------------------

_SSE_HEARTBEAT_INTERVAL_S: float = 15.0  # seconds between keepalive pings
_SSE_QUEUE_SENTINEL: object = object()   # signal that the producer thread is done


# Both /api/query and /api/query/stream drain the canonical answer() generator.

@app.post(
    "/api/query/stream",
    summary="Answer a policy question (SSE streaming)",
    tags=["Query"],
    response_class=StreamingResponse,
)
async def query_stream(request: Request, body: QueryRequest) -> StreamingResponse:
    """Stream the RAG pipeline response as Server-Sent Events.

    SSE event types:
    - ``meta``      — citations and retrieval diagnostics, arrives first
    - ``token``     — one text token from the generation model
    - ``done``      — terminal event with full answer and suggestions
    - ``complete``  — early-exit (scope gate / not-found), equivalent to done
    - ``error``     — Claude or OpenAI failed; text that came before is not a full answer
    - ``heartbeat`` — keepalive; sent every 15 s when no tokens arrive
    """
    rid = new_request_id()
    logger.info(
        "query_stream | rid=%s mode=%s question=%s",
        rid, body.mode, body.question[:80],
    )

    # ---- Upload session routing -------------------------------------------
    upload_collection = None
    upload_filename = ""

    if body.mode == "upload":
        if not body.upload_session_id:
            logger.info("query_stream | rid=%s mode=upload missing upload_session_id", rid)
            return JSONResponse(  # type: ignore[return-value]
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"error": "upload_session_id is required when mode='upload'."},
            )
        session = session_manager.get(body.upload_session_id)
        if session is None:
            logger.info(
                "query_stream | rid=%s upload_session_id=%s not found or expired",
                rid, body.upload_session_id,
            )
            return JSONResponse(  # type: ignore[return-value]
                status_code=status.HTTP_404_NOT_FOUND,
                content={"error": "Upload session not found or expired. Please re-upload your PDF."},
            )
        upload_collection = session["collection"]
        upload_filename = session["filename"]
        logger.info(
            "query_stream | rid=%s upload_session_id=%s filename=%s resolved",
            rid, body.upload_session_id, upload_filename,
        )

    official_collection = request.app.state.collection if body.mode == "official" else None

    conversation_history = (
        [turn.model_dump() for turn in body.conversation_history]
        if body.conversation_history
        else None
    )
    audience_where = _audience_to_where(body.audience)

    # Bridge: synchronous generator → asyncio.Queue
    queue: asyncio.Queue[dict | object] = asyncio.Queue()
    stop_event = threading.Event()
    loop = asyncio.get_running_loop()

    def _producer() -> None:
        """Run the synchronous stream generator in a daemon thread.

        Puts each yielded chunk onto the shared queue.  Puts the sentinel
        when the generator is exhausted or stop_event is set.
        """
        try:
            for event in answer(
                question=body.question,
                mode=body.mode,
                conversation_history=conversation_history,
                collection=official_collection,
                embedding_cache=None,
                upload_collection=upload_collection,
                upload_filename=upload_filename,
                audience_where=audience_where,
            ):
                if stop_event.is_set():
                    break
                loop.call_soon_threadsafe(queue.put_nowait, event.to_dict())
        except Exception as exc:  # Intentional broad catch: surface all errors to consumer
            logger.exception("query_stream | rid=%s producer error: %s", rid, exc)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, _SSE_QUEUE_SENTINEL)

    thread = threading.Thread(target=_producer, daemon=True, name=f"sse-producer-{rid}")
    thread.start()

    async def _event_generator():  # type: ignore[return]
        """Async generator yielding raw SSE-formatted byte strings."""
        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        queue.get(), timeout=_SSE_HEARTBEAT_INTERVAL_S
                    )
                except TimeoutError:
                    # No token arrived within the heartbeat window — send keepalive
                    yield b"data: " + _sse_dumps({"type": "heartbeat"}) + b"\n\n"
                    continue

                if chunk is _SSE_QUEUE_SENTINEL:
                    break

                yield b"data: " + _sse_dumps(chunk) + b"\n\n"

                # Terminal events: stop consuming after the final payload
                if isinstance(chunk, dict) and chunk.get("type") in ("done", "complete"):
                    break

        except GeneratorExit:
            # Client disconnected — signal the producer thread to stop
            logger.info("query_stream | rid=%s client disconnected", rid)
            stop_event.set()
        finally:
            stop_event.set()   # always signal, even on normal completion
            logger.info("query_stream | rid=%s generator finished", rid)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ---------------------------------------------------------------------------
# Feedback endpoint
# ---------------------------------------------------------------------------

_LOGS_DIR = Path("logs")
_FEEDBACK_FILE = _LOGS_DIR / "feedback.jsonl"
_FEEDBACK_LOCK = threading.Lock()


@app.post(
    "/api/feedback",
    summary="Record a feedback signal for a query turn",
    tags=["Feedback"],
)
async def feedback(body: FeedbackRequest, request: Request) -> JSONResponse:
    """Append a feedback signal to logs/feedback.jsonl.

    Each line is a JSON object: ``{ts, session_id, rid, signal}``.

    - ``ts``         — ISO-8601 UTC timestamp
    - ``session_id`` — client session identifier (may be null)
    - ``rid``        — request_id of the query turn being rated
    - ``signal``     — "positive" or "negative"
    """
    rid = new_request_id()
    record = {
        "ts": datetime.now(UTC).isoformat(),
        "session_id": body.session_id,
        "rid": body.request_id,
        "signal": body.signal,
    }

    def _write() -> None:
        _LOGS_DIR.mkdir(parents=True, exist_ok=True)
        with _FEEDBACK_LOCK:
            with _FEEDBACK_FILE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _write)

    logger.info(
        "feedback | rid=%s request_id=%s signal=%s session_id=%s",
        rid, body.request_id, body.signal, body.session_id,
    )
    return JSONResponse(status_code=200, content={"status": "recorded"})


# ---------------------------------------------------------------------------
# Analytics endpoint
# ---------------------------------------------------------------------------

_ANALYTICS_PERIOD_DAYS: int = 7


@app.get(
    "/api/analytics",
    summary="Feedback analytics for the last 7 days",
    tags=["Feedback"],
)
async def analytics() -> JSONResponse:
    """Return aggregated feedback statistics for the trailing 7-day window.

    Response shape::

        {
            "period_days": 7,
            "total_feedback": <int>,
            "positive": <int>,
            "negative": <int>,
            "positive_rate": <float | null>
        }

    ``positive_rate`` is ``null`` when ``total_feedback`` is 0.
    """
    rid = new_request_id()

    def _read() -> dict:
        if not _FEEDBACK_FILE.exists():
            return {"period_days": _ANALYTICS_PERIOD_DAYS, "total_feedback": 0, "positive": 0, "negative": 0, "positive_rate": None}

        cutoff = datetime.now(UTC).timestamp() - _ANALYTICS_PERIOD_DAYS * 86400
        total = 0
        positive = 0
        negative = 0

        with _FEEDBACK_FILE.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    ts_str = entry.get("ts", "")
                    ts = datetime.fromisoformat(ts_str).timestamp()
                    if ts < cutoff:
                        continue
                    total += 1
                    if entry.get("signal") == "positive":
                        positive += 1
                    elif entry.get("signal") == "negative":
                        negative += 1
                except (json.JSONDecodeError, ValueError, KeyError):
                    continue  # skip malformed lines

        return {
            "period_days": _ANALYTICS_PERIOD_DAYS,
            "total_feedback": total,
            "positive": positive,
            "negative": negative,
            "positive_rate": round(positive / total, 4) if total > 0 else None,
        }

    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, _read)

    logger.info(
        "analytics | rid=%s total=%d positive=%d negative=%d",
        rid, result["total_feedback"], result["positive"], result["negative"],
    )
    return JSONResponse(status_code=200, content=result)


# ---------------------------------------------------------------------------
# Static file serving — mount frontend build at / if directory exists
# ---------------------------------------------------------------------------

_FRONTEND_DIR = Path("frontend")
if _FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIR), html=True), name="frontend")
    logger.info("static | serving frontend build from %s", _FRONTEND_DIR)
