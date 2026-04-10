"""Singleton API clients — constructed once per process, reused everywhere."""

import functools

import anthropic
import httpx
import openai


@functools.lru_cache(maxsize=1)
def get_anthropic_client() -> anthropic.Anthropic:
    """Return a cached Anthropic client with timeout configuration.

    Reads ANTHROPIC_API_KEY from environment on first call.
    Timeout: 10s connect, 60s total (LLM generation can be slow).
    """
    return anthropic.Anthropic(
        timeout=httpx.Timeout(60.0, connect=10.0),
    )


@functools.lru_cache(maxsize=1)
def get_openai_client() -> openai.OpenAI:
    """Return a cached OpenAI client with timeout configuration.

    Reads OPENAI_API_KEY from environment on first call.
    Timeout: 10s connect, 30s total (embeddings should be fast).
    """
    return openai.OpenAI(
        timeout=httpx.Timeout(30.0, connect=10.0),
    )
