"""Anthropic tool schema definitions for the policy assistant.

TOOLS is the active list passed to the Anthropic API. Only retrieve_policy_chunks
is active — clarify_question has been removed from the active list because:

1. With 177 chunks from 15 well-scoped documents, attempting retrieval is always
   better than asking for clarification. The model can formulate a useful search
   query for any vague policy question; returning NOT_FOUND is a cleaner signal
   than a clarification loop.
2. clarify_question created a misclassified response_type ("clarification" → mapped
   to "greeting" in the FastAPI layer) — a type lie that made monitoring unreliable.
3. With tool_choice={"type":"any"}, removing clarify_question means the model is
   always forced to attempt retrieval, which is the correct behavior for a grounded
   policy Q&A system.

The clarify_question schema is preserved below (CLARIFY_TOOL_SCHEMA) for
documentation and potential future use (e.g., if the corpus grows to 1000+
documents where clarification would genuinely help navigation).
"""

TOOLS = [
    {
        "name": "retrieve_policy_chunks",
        "description": (
            "Search the approved UNC Charlotte academic policy document index. "
            "Returns the most relevant text chunks with source metadata for citation. "
            "You MUST call this tool before answering any policy question."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query to find relevant policy passages."
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of chunks to retrieve (default 4).",
                    "default": 4
                }
            },
            "required": ["query"]
        }
    },
]

# Preserved for documentation — not passed to the API
CLARIFY_TOOL_SCHEMA = {
    "name": "clarify_question",
    "description": (
        "Use when the question is too vague to retrieve accurate "
        "policy information. Returns a focused clarifying question "
        "to ask the user before attempting retrieval."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "clarification": {
                "type": "string",
                "description": (
                    "The specific clarifying question to ask the user."
                )
            }
        },
        "required": ["clarification"]
    }
}
