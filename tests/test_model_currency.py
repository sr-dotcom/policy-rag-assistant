"""Guard against stale model identifiers in src.constants.

Snapshot models (claude-*-YYYYMMDD) silently deprecate and
return empty text streams in production. Use stable aliases.
"""

from src.constants import EMBEDDING_MODEL, GENERATION_MODEL

CURRENT_GENERATION_MODELS = {
    "claude-opus-4-7",
    "claude-opus-4-6",
    "claude-sonnet-4-6",
    "claude-haiku-4-5-20251001",
}

CURRENT_EMBEDDING_MODELS = {
    "text-embedding-3-small",
    "text-embedding-3-large",
}


def test_generation_model_is_current():
    assert GENERATION_MODEL in CURRENT_GENERATION_MODELS, (
        f"GENERATION_MODEL='{GENERATION_MODEL}' is not in the "
        f"current approved set. Snapshot identifiers like "
        f"'claude-sonnet-4-20250514' silently deprecate and cause "
        f"empty-stream failures. Update src/constants.py."
    )


def test_embedding_model_is_current():
    assert EMBEDDING_MODEL in CURRENT_EMBEDDING_MODELS, (
        f"EMBEDDING_MODEL='{EMBEDDING_MODEL}' is not in the "
        f"current approved set. Update src/constants.py."
    )
