# Chapter 04 — Tool Calling

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## Why tools, not just prompting

A policy assistant that generates cited answers has a hard dependency:
the model must retrieve before it can cite. If retrieval is
discretionary — if the model can choose to answer from training data
when a question seems familiar — the citation contract is unenforceable.

Prompting alone does not solve this. A system prompt instruction to
"always call the retrieval tool before answering" is advice to the
model, not a structural guarantee. Under a sufficiently familiar
query, the model may produce a fluent, plausible answer without
calling the tool at all.

`tool_choice={"type": "any"}` in the Anthropic API is a structural
guarantee. When it is set, the model must call one of the tools in
the schema before responding with text. For a schema containing one
tool — `retrieve_policy_chunks` — this means every query goes through
retrieval, unconditionally. Not as a preference. Not as a strong
suggestion. As an API-enforced constraint.

---

## The active schema

The tool schema is defined in `src/tool_schema.py`. One tool is
active:

```
retrieve_policy_chunks
  query    — string, required. The search query.
  top_k    — integer, optional. Chunks to retrieve (default 4).
```

The full schema passed to the API:

```json
{
  "name": "retrieve_policy_chunks",
  "description": "Search the approved UNC Charlotte academic policy
    document index. Returns the most relevant text chunks with source
    metadata for citation. You MUST call this tool before answering
    any policy question.",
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
}
```

`query` is the only required field. `top_k` has a default of 4; the
pipeline can override it via `top_k_override` — for example, source-
title boost queries use `BOOSTED_TOP_K=10` from `src/constants.py`.
There is no `audience` field in the schema; audience filtering is
applied in the retrieval layer, not in the tool call.

---

## The two-call pattern

Generating a cited answer requires two calls to the Anthropic API:

**Call 1 — forced retrieval.**

```python
tool_choice={"type": "any"}
```

The model receives the user's question, the system prompt, and the
tool schema. It must emit a `tool_use` block calling
`retrieve_policy_chunks`. The `query` field in that block is the
model's reformulation of the user's question into a search query.
The pipeline extracts the query, runs hybrid retrieval, and builds
the context string from the returned chunks.

**Call 2 — generation from context.**

Both `tools=` and `tool_choice=` are intentionally omitted.

The model receives the original conversation extended with the tool
result (the retrieved chunks). It responds with text, streaming
`TokenEvent`s back to the caller via `generate.py`.

On claude-sonnet-4-6, passing `tools=` with `tool_choice={"type": "none"}` causes
`content=[]` when the retrieved context is irrelevant to the query —
the model attempts a tool re-call which `tool_choice=none` silently
blocks. Both parameters are omitted on Call 2. The Anthropic API
accepts a conversation containing a prior `tool_use` block without
the schema present on the subsequent call.

---

## Why clarify_question was removed

`src/tool_schema.py` preserves the inactive schema for a second tool,
`clarify_question`, which would have asked the user for clarification
before attempting retrieval. It is not in `TOOLS`. The docstring
documents why:

1. **Retrieval is always better than clarification on this corpus.**
   With 346 chunks from 21 well-scoped documents, the model can
   formulate a useful search query for any vague policy question.
   A `not_found` result is a cleaner signal than a clarification loop
   — it tells the user the corpus doesn't cover the topic, rather
   than asking them to restate a question the corpus can't answer
   anyway.

2. **It created a response-type lie.** The FastAPI layer maps
   `response_type` values to frontend behavior. `clarify_question`
   emitted `response_type="clarification"`, which the session layer
   remapped to `"greeting"` — a misclassification that made
   monitoring unreliable. Every clarification looked like a greeting
   in the event log.

3. **With `tool_choice=any` and one tool, retrieval is unconditional.**
   Removing `clarify_question` from the schema ensures the model is
   always forced to attempt retrieval. The forced-retrieval guarantee
   only holds while the schema contains exactly the tools you want
   the model to call.

The schema is preserved as `CLARIFY_TOOL_SCHEMA` (not deleted) in
case the corpus grows to a scale — 1,000+ documents — where
clarification would genuinely help navigation rather than defer a
query the corpus cannot answer.

---

## Why one tool, not many

The system prompt names the corpus scope explicitly: grading, academic
standing, withdrawal, grade replacement, graduation requirements,
degree requirements, course registration, transfer credit, academic
calendar, and declaring majors and minors. All 21 documents are
indexed in a single Chroma collection.

Splitting `retrieve_policy_chunks` into per-topic tools — one for
grading, one for graduation requirements, etc. — would require the
model to classify the query before retrieving. That classification
is fallible: questions about grade replacement touch both grading and
academic standing policies. Hybrid retrieval across the full corpus
handles cross-topic queries better than any schema-level routing.

The single-tool design also keeps `tool_choice={"type": "any"}`
semantically clean: one tool in the schema means the forced call is
always the right call.

---

## What tool calling doesn't buy

**No multi-hop retrieval.** The pipeline calls `retrieve_policy_chunks`
once per query. The model does not issue a second retrieval call to
follow a cross-reference. If a policy document refers to another
policy, the referenced content is only available if it was also
indexed and returned in the same retrieval round.

**No tool use in the generation call.** Call 2 omits both `tools=`
and `tool_choice=`. The model answers from the context it was given
on Call 1 and cannot issue a second retrieval call to supplement
weak context during generation; the assess phase handles this case
structurally by detecting weak retrieval confidence and running a
refinement round (Chapter 08).

**No external tools.** The schema contains no web search, no
calculator, no calendar lookup. The corpus is the only source of
truth. Chapter 10 — Security covers why external tool calls are
excluded from the threat model.

**No agentic loop.** The two-call pattern is deterministic: one tool
call, one generation call, done. The `PolicyAgent.run()` path
(`src/pipeline/answer.py`) implements an assess-decide-act loop with optional
re-retrieval, but even that loop runs a bounded number of refinement
rounds set by constants in `src/constants.py:48`.

---

## What this decision shows

Forced tool use is the structural mechanism that makes the citation
contract enforceable. The prompt instructs the model to cite. The
`tool_choice={"type": "any"}` constraint ensures the model sees
retrieved context before generating any text. The two mechanisms
together — prompt contract and API constraint — eliminate the case
where the model answers confidently from training data and fabricates
a citation to match.

The implementation is 44 lines of tool schema (`src/tool_schema.py`)
and a two-call pattern in `src/pipeline/generate.py`. The behavioral
guarantee it provides — every answer from retrieved context, every
time — is worth more than its complexity cost.
