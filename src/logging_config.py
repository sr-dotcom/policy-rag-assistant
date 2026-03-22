"""Centralized logging configuration — call once from app.py at startup."""

import logging


def configure_logging(level: str = "INFO") -> None:
    """Set up root logger with timestamp, module name, and level.

    Must be called exactly once, before any other module logs.
    """
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
