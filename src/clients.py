"""Singleton API clients — constructed once per process, reused everywhere."""

import functools

import anthropic
import openai


@functools.lru_cache(maxsize=1)
def get_anthropic_client() -> anthropic.Anthropic:
    """Return a cached Anthropic client.

    Reads ANTHROPIC_API_KEY from environment on first call.
    Subsequent calls return the same instance.
    """
    return anthropic.Anthropic()


@functools.lru_cache(maxsize=1)
def get_openai_client() -> openai.OpenAI:
    """Return a cached OpenAI client.

    Reads OPENAI_API_KEY from environment on first call.
    Subsequent calls return the same instance.
    """
    return openai.OpenAI()
