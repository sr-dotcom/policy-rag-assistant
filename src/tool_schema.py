"""Anthropic tool schema definition for retrieve_policy_chunks."""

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
    {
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
    },
]
