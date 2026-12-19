"""In-memory upload session manager for the UNC Charlotte Academic Policy Assistant.

Uploaded PDFs are embedded into a short-lived Chroma collection that lives for
the duration of the HTTP session.  This module keeps a bounded, LRU-evicting
registry of those sessions so the query endpoints can look them up by a short
opaque token.

Thread safety
-------------
All mutations and reads go through a single ``threading.Lock`` so that
concurrent uploads (or simultaneous query look-ups) never race on the internal
dictionary.

Eviction
--------
Expired entries are removed on ``get()`` and before every new entry.  When the
store still has ``MAX_SESSIONS`` entries, the *oldest* one (by insertion
order — Python dicts are ordered since 3.7) is removed too.
A removed entry lets go of its collection, and Chroma then deletes the data
(see ``build_upload_collection`` in src/pdf_utils.py).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

MAX_SESSIONS: int = 20
"""Hard cap on the number of concurrent upload sessions held in memory."""

SESSION_TTL_SECONDS: float = 3600.0
"""Sessions older than one hour are considered expired and return None on get()."""


# ---------------------------------------------------------------------------
# Session record type alias (for documentation / type-checker clarity)
# ---------------------------------------------------------------------------

SessionRecord = dict[str, Any]
"""Keys: collection, filename, page_count, chunk_count, expires_at."""


# ---------------------------------------------------------------------------
# UploadSessionManager
# ---------------------------------------------------------------------------


class UploadSessionManager:
    """Thread-safe, LRU-evicting registry of in-memory upload sessions.

    Usage::

        from api.sessions import session_manager

        # Store after a successful upload:
        session_manager.store(
            session_id="a1b2c3d4",
            collection=chromadb_collection_object,
            filename="policy.pdf",
            page_count=12,
            chunk_count=47,
        )

        # Retrieve before answering a query:
        record = session_manager.get("a1b2c3d4")
        if record is None:
            # session expired or never existed
            ...
    """

    def __init__(
        self,
        max_sessions: int = MAX_SESSIONS,
        ttl_seconds: float = SESSION_TTL_SECONDS,
    ) -> None:
        self._max_sessions = max_sessions
        self._ttl_seconds = ttl_seconds
        self._store: dict[str, SessionRecord] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get(self, session_id: str) -> SessionRecord | None:
        """Return the session record, or ``None`` if missing or expired.

        Args:
            session_id: Opaque identifier returned by the upload endpoint.

        Returns:
            The session record dict, or ``None``.
        """
        with self._lock:
            record = self._store.get(session_id)
            if record is None:
                return None
            if time.monotonic() >= record["expires_at"]:
                # Lazy expiry — remove and return None.
                del self._store[session_id]
                logger.debug("upload session %s expired, removed", session_id)
                return None
            return record

    def store(
        self,
        session_id: str,
        collection: Any,
        filename: str,
        page_count: int,
        chunk_count: int,
    ) -> None:
        """Persist an upload session, evicting the oldest if at capacity.

        Args:
            session_id:  Opaque token (``uuid4().hex``).
            collection:  The Chroma ``Collection`` object holding the PDF chunks.
            filename:    Original filename of the uploaded PDF.
            page_count:  Number of pages extracted.
            chunk_count: Number of embedding chunks stored.
        """
        with self._lock:
            self._make_room()
            self._store[session_id] = {
                "collection": collection,
                "filename": filename,
                "page_count": page_count,
                "chunk_count": chunk_count,
                "expires_at": time.monotonic() + self._ttl_seconds,
            }
            logger.debug(
                "upload session %s stored: filename=%s pages=%d chunks=%d",
                session_id,
                filename,
                page_count,
                chunk_count,
            )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _make_room(self) -> None:
        """Remove expired entries, then the oldest one if the store is still full.

        Must be called with ``self._lock`` already held.
        """
        now = time.monotonic()
        self._store = {key: record for key, record in self._store.items() if record["expires_at"] > now}
        if len(self._store) >= self._max_sessions:
            oldest_id = next(iter(self._store))
            del self._store[oldest_id]
            logger.warning(
                "upload session store full (%d); evicted oldest session %s",
                self._max_sessions,
                oldest_id,
            )

    # ------------------------------------------------------------------
    # Diagnostics (useful for health-check / tests)
    # ------------------------------------------------------------------

    def __len__(self) -> int:
        """Return the current number of stored sessions (including expired ones)."""
        with self._lock:
            return len(self._store)

    def active_count(self) -> int:
        """Return the number of sessions that are not yet expired."""
        now = time.monotonic()
        with self._lock:
            return sum(
                1 for r in self._store.values() if r["expires_at"] > now
            )


# ---------------------------------------------------------------------------
# Module-level singleton — all endpoints share this instance
# ---------------------------------------------------------------------------

session_manager = UploadSessionManager()
"""Singleton used by all FastAPI endpoints in api/main.py."""
