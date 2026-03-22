"""Custom exception hierarchy for the UNC Charlotte Academic Policy Assistant."""


class PolicyAssistantError(Exception):
    """Base exception for all pipeline errors."""


class APIAuthenticationError(PolicyAssistantError):
    """API key missing, invalid, or expired."""


class APIServiceError(PolicyAssistantError):
    """Transient API error — rate limit, timeout, server error."""


class EmbeddingError(PolicyAssistantError):
    """Raised when the embedding API call fails."""


class RetrievalError(PolicyAssistantError):
    """Vector store query failed."""


class IndexNotFoundError(RetrievalError):
    """Chroma collection does not exist."""
