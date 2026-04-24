"""Centralized logging configuration — call once from api.main at startup."""

import logging
import os


def configure_logging(level: str = "INFO", json_format: bool | None = None) -> None:
    """Set up root logger with timestamp, module name, and level.

    Must be called exactly once, before any other module logs.

    Args:
        level: Log level string (INFO, DEBUG, WARNING, ERROR).
        json_format: If True, emit logs as JSON objects for structured
            log aggregation (ELK, CloudWatch). If None (default), reads
            the LOG_FORMAT env var: "json" → True, anything else → False.
    """
    if json_format is None:
        json_format = os.getenv("LOG_FORMAT", "").lower() == "json"

    if json_format:
        import json as _json

        from src.logging_utils import get_request_id

        class JSONFormatter(logging.Formatter):
            def format(self, record):
                log_entry = {
                    "timestamp": self.formatTime(record),
                    "level": record.levelname,
                    "request_id": get_request_id(),
                    "module": record.name,
                    "message": record.getMessage(),
                }
                if record.exc_info:
                    log_entry["exception"] = self.formatException(record.exc_info)
                return _json.dumps(log_entry)

        handler = logging.StreamHandler()
        handler.setFormatter(JSONFormatter())
        logging.root.handlers = [handler]
        logging.root.setLevel(getattr(logging, level.upper(), logging.INFO))
    else:
        logging.basicConfig(
            level=getattr(logging, level.upper(), logging.INFO),
            format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
            force=True,
        )
