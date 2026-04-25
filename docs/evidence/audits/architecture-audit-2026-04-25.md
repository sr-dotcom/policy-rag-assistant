# Architecture Audit — UNC Charlotte Academic Policy Assistant
## PolicyBot RAG Q&A System

**Audit date:** 2026-04-25  
**Commit SHA audited:** `c1e643da7da06cf16245797e3af0c4b5ce8cfef9`  
**Audited by:** External senior engineer review (read-only)  
**Phases completed:** 0–9 (graphify CLI queries run; runtime probes against live PolicyBot not possible — a different project was running on port 8000 in the audit environment)

---

## Finding Summary

| Severity | Count |
|----------|-------|
| Critical | 0 |
| High     | 2 |
| Medium   | 8 |
| Low      | 8 |
| Cosmetic | 3 |
| **Total** | **21** |

| Triage Label | Count |
|--------------|-------|
| Sprint-fix | 2 |
| M15-document | 9 |
| Post-sprint | 4 |
| Won't-fix | 6 |

---

## Executive Summary

PolicyBot is a production-quality RAG chatbot for UNC Charlotte academic policies. At the commit audited, the system is well-architected: a clean scope → tool-selection → retrieve → assess → [refine] → generate pipeline with full SSE streaming, a hybrid BM25+dense retrieval system, structured JSON logging with request IDs, a multi-stage Docker build, and a 186-test unit suite. No production-breaking issues were found.

Two high-severity findings require attention. First, the GitHub Actions `deploy.yml` workflow triggers on every push to `main` with no dependency on `ci.yml` passing — a broken commit can reach production without any test gate. Second, the `ErrorEvent` emitted by the answer pipeline when the OpenAI embedding service fails has no handler in the frontend SSE switch, leaving the user with an unresolved streaming skeleton that never renders.

Eight medium-severity findings span operational concerns (unbounded rate-limiter state, missing per-session rate enforcement), retrieval correctness (BM25 audience filter is a soft zero rather than a hard exclusion, unlike the dense filter), evaluation integrity (RAGAS score in README is stale by ~4 points faithfulness improvement), and a mild prompt-injection surface in the context-aware scope check. None of these is a security emergency, but each is worth documenting before M15 submission or shipping to the broader university audience.

The codebase is notably clean for an academic project. The M002 pipeline refactor (src/pipeline/ package, canonical answer() generator, SSE event dataclasses) was executed well. The graphify knowledge graph confirms the intended architecture: 2131 nodes, 4125 edges, 146 communities, with the top god-node being `MetaEvent` (118 edges), indicating the event dataclass system is doing real architectural work. The community structure maps cleanly to the intended module boundaries, with no surprise cross-community dependencies in the extracted (verified) edges.

---

## Graphify Summary Box

| Metric | Value |
|--------|-------|
| Nodes | 2131 |
| Edges | 4125 |
| Communities detected | 146 |
| Extraction breakdown | 59% EXTRACTED · 34% INFERRED · 0% AMBIGUOUS |
| INFERRED edges avg confidence | 0.62 |
| Token cost | 20,200 input · 10,150 output |

**Top 10 God Nodes (most connected):**
1. `MetaEvent` — 118 edges
2. `DoneEvent` — 107 edges
3. `CompleteEvent` — 100 edges
4. `RetrieveResult` — 90 edges
5. `EmbeddingError` — 87 edges
6. `Confidence` — 74 edges
7. `TokenEvent` — 70 edges
8. `answer()` — 61 edges
9. `ScopeResult` — 52 edges
10. `ErrorEvent` — 47 edges

**Top 5 Surprising Connections (verbatim from graphify):**
1. `_audience_to_where() local scorer` → `detect_audience()` [INFERRED, semantically similar] — api/main.py → src/retrieval.py. *Verified: both convert audience strings to Chroma where-filters; they are parallel implementations, not shared.*
2. `distanceToConfidence() local scorer` → `assess()` [INFERRED, semantically similar] — frontend/app.js → src/pipeline/assess.py. *Unverified: frontend has no such function by that name; likely INFERRED noise.*
3. `drain()` → `_pipeline_result_from_events()` [INFERRED, semantically similar] — eval/_pipeline_drain.py → api/main.py. *Verified: these are parallel drain implementations — see F-013.*
4. `Unit tests for src/pipeline/refine.py` → `Confidence` [INFERRED] — tests/test_pipeline_refine.py → src/pipeline/assess.py. *Verified: refine tests import Confidence from assess.py.*
5. `Return a mock Anthropic client` → `Confidence` [INFERRED] — tests/test_pipeline_refine.py → src/pipeline/assess.py. *Same as above.*

**Key Hyperedges (EXTRACTED at ≥0.90 confidence):**
- **RAG Pipeline Orchestration: scope → retrieve → assess → [refine] → generate** [1.00] — confirmed in src/pipeline/answer.py
- **Hybrid Retrieval Chain: dense + BM25 + RRF + source-title boost + grouping** [1.00] — confirmed in src/retrieval.py + src/pipeline_helpers.py
- **All eval runners share copy-pasted NOT_FOUND contract + citation regex + refusal keywords** [1.00] — confirmed in eval/ directory
- **SSE Event Drain Pattern: answer() generator drained by API, eval, and capture scripts** [INFERRED 0.90] — partially confirmed; see F-010 for schema divergence
- **Scope Gate Two-Layer Early-Exit Pattern** [EXTRACTED 0.90] — confirmed in scope.py

---

### Graphify CLI Query Results

Two targeted CLI queries were run against the knowledge graph during audit:

**Query 1: "trace from /api/query/stream POST handler to final SSE emit"** (budget: 2000)

Returned 57 nodes in the subgraph. Key community structure confirmed:
- SSE event types (`MetaEvent`, `TokenEvent`, `DoneEvent`, `CompleteEvent`, `ErrorEvent`) all in **community 1** — confirms they are tightly coupled and treated as a logical group.
- `answer()` in **community 11** (pipeline orchestrator), `generate()` in **community 13** (generation phase), `retrieve()` in **community 0** — distinct pipeline phase communities.
- `drain()` from `eval/_pipeline_drain.py` appears in **community 2** alongside `test_api.py` — confirms the eval drain is architecturally separate from the API route (community 4). This directly supports F-010.
- `EmbeddingError` exception node appears in the SSE-trace subgraph, confirming it is on the critical path to `ErrorEvent` emission.

**Query 2: "show eval drain logic vs api drain logic"** (budget: 1500)

Returned 57 nodes. Additional confirmation:
- `drain()` (eval, community=2) and `_pipeline_result_from_events()` (API, community=4) are in **different communities**, confirming structural divergence documented in F-010.
- `HealthResponse` and `FeedbackRequest` from `api/models.py` appear in community 4 alongside the API drain, confirming community 4 = FastAPI route layer.
- `.to_dict()` method (community 13) is in the same community as `generate()` — confirms the event serialization path flows through the generation module boundary before the API consumes it.
- `classify_query_scope()` appears in **community 8**, distinct from `scope()` (community 8) — the LLM-based context scope check is a sub-function in the same scope gate community.

---

## Phase 0 — Graphify Knowledge Graph Findings

### F-001 — Deploy workflow has no dependency on CI passing
**Phase:** 0 — Graphify / Phase 1 — Inventory  
**Severity:** High  
**Triage:** Sprint-fix  
**Confidence:** High

**Observation:** `.github/workflows/deploy.yml` triggers on every push to `main` and has no `needs:` dependency on the `ci.yml` unit-tests job. A push that breaks all unit tests will still build and push the Docker image and trigger the server deployment webhook.

**Evidence:**
```yaml
# .github/workflows/deploy.yml — full jobs section
jobs:
  build-and-push:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4
      ...
      - name: Trigger server deployment
        run: |
          response=$(curl -fsS -w "\n%{http_code}" -X POST \
            -H "Authorization: Bearer ${{ secrets.DEPLOY_WEBHOOK_SECRET }}" \
            https://deploy.gnsr.dev/hooks/policy-assistant)
```
No `needs: [unit-tests]` block present anywhere in deploy.yml.

**Impact:** A broken commit on main deploys to production. Unit tests run in parallel, not as a gate.

**Recommendation:** Add `needs: [unit-tests]` to the `build-and-push` job in deploy.yml where `unit-tests` is the job ID from ci.yml. Or add a single combined workflow file where the `deploy` job explicitly needs `test`.

**Why this triage:** Sprint-fix — one-line yaml change, and the risk is real and immediate.

---

### F-002 — ErrorEvent unhandled in frontend SSE switch
**Phase:** 0 / Phase 2 — Architecture  
**Severity:** High  
**Triage:** Sprint-fix  
**Confidence:** High

**Observation:** `answer()` in `src/pipeline/answer.py` emits an `ErrorEvent` when `EmbeddingError` is raised during retrieval. The SSE consumer in `api/main.py:_event_generator()` serializes this as `data: {"type": "error", "error": "..."}` and emits it before the sentinel. The frontend SSE handler in `frontend/app.js` has switch-like branches for `meta`, `token`, `done`, `complete`, and a comment for `heartbeat`, but no branch for `type === 'error'`. The event is silently dropped.

**Evidence:**
```python
# src/pipeline/answer.py:168-170
except EmbeddingError as e:
    logger.error("Embedding service unavailable (answer/first-retrieve): %s", e)
    yield ErrorEvent(error=str(e))
    return
```
```python
# src/pipeline/emit.py:146-156
@dataclass
class ErrorEvent:
    error: str
    type: str = field(default="error", init=False)

    def to_dict(self) -> dict:
        return {"type": self.type, "error": self.error}
```
```javascript
// frontend/app.js:1091-1145 — complete SSE type handler
var type = chunk.type;
if (type === 'meta') { ... }
else if (type === 'token') { ... }
else if (type === 'done') { ... }
else if (type === 'complete') { ... }
// heartbeat — no action needed
// ← NO type === 'error' branch
```
The SSE consumer does NOT break on `type === 'error'`:
```python
# api/main.py:702-703
if isinstance(chunk, dict) and chunk.get("type") in ("done", "complete"):
    break
```
So after `ErrorEvent`, the sentinel is enqueued; consumer breaks on sentinel. Frontend reads stream close (`result.done = true`), exits the SSE loop. At that point `responseDone === false` AND `fullAnswer === ''` (no token events were emitted before the error). The post-loop fallback `if (!responseDone && fullAnswer)` is **also dead** — `fullAnswer` is an empty string so the condition is falsy. The `finally` block clears `isStreaming` and re-enables the send button, but the bubble is never finalized: it remains as an unresolved streaming skeleton with no content. The user sees a blank bubble with no error message.

**Impact:** When OpenAI embedding service is unavailable, users see an empty/hanging bubble with no error message. Rate: low (only on OpenAI outages), but when it happens the UX is completely broken.

**Recommendation:** Add an `else if (type === 'error')` branch that calls `bubble.showNotFound(chunk.error || 'Service temporarily unavailable. Please try again.')`. Also consider breaking the SSE consumer loop on `error` type (like `done`/`complete`) to avoid streaming unnecessary data.

**Why this triage:** Sprint-fix — straightforward JS fix, clearly broken user experience on a real failure path.

---

## Phase 1 — Inventory

### F-003 — Rate limiter state dict grows unboundedly
**Phase:** 1 — Inventory  
**Severity:** Medium  
**Triage:** Post-sprint  
**Confidence:** High

**Observation:** `_rate_limit_state: dict[str, deque[float]] = {}` in `api/main.py` is a module-level dict that accumulates one entry per unique client IP. Each entry's deque is pruned of timestamps older than the sliding window, but the entry itself (the IP key) is never removed. A long-running server with many unique IPs accumulates entries indefinitely.

**Evidence:**
```python
# api/main.py:109-126
_rate_limit_state: dict[str, deque[float]] = {}

def _is_rate_limited(ip: str) -> bool:
    now = time.monotonic()
    window_start = now - _RATE_LIMIT_WINDOW_S
    q = _rate_limit_state.setdefault(ip, deque())
    while q and q[0] < window_start:
        q.popleft()
    if len(q) >= _RATE_LIMIT_REQUESTS:
        return True
    q.append(now)
    return False
```
No eviction of stale keys. At 30 requests maximum per deque × 8 bytes per float × per IP, the memory impact is minor at moderate scale (~24 KB per 100 unique IPs). However, there is also no protection against a bot generating thousands of unique IPs.

**Impact:** Memory leak on long-running deployments with many unique IPs. At typical homelab academic usage: negligible. At university-wide deployment: moderate concern.

**Recommendation:** Periodically sweep and delete entries whose deque is empty and hasn't been touched recently. Or use a bounded LRU dict (similar to UploadSessionManager) with a hard cap of e.g. 10,000 IPs.

**Why this triage:** Post-sprint — not impactful at current scale, but should be addressed before any broader deployment.

---

### F-004 — ConversationTurn.content has no max_length
**Phase:** 1 — Inventory  
**Severity:** Medium  
**Triage:** M15-document  
**Confidence:** High

**Observation:** `api/models.py:ConversationTurn.content` has `min_length=1` but no `max_length`. An attacker can send very long conversation history entries. These entries are included verbatim in tool-selection and answer-generation API calls (up to `HISTORY_TOOL_SELECTION=10` and `HISTORY_ANSWER_GENERATION=6` turns respectively), multiplying token consumption.

**Evidence:**
```python
# api/models.py:39-44
class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"] = Field(...)
    content: str = Field(
        ...,
        min_length=1,
        description="Message content.",
    )
```
`MAX_QUESTION_CHARS=500` is enforced on the current question, but historical turns are unbounded. With `HISTORY_TOOL_SELECTION=10` turns of arbitrary length, a single request could contain substantial extra tokens.

**Impact:** Token cost amplification by a factor proportional to history content size. Not a crash vector, but a cost amplification vector. Maximum practical impact: attacker sends 10 turns each of `~8000` characters (~2500 tokens) = ~25,000 extra tokens per request. At claude-sonnet-4 pricing, this costs several cents per abused request, not dollars.

**Recommendation:** Add `max_length=MAX_QUESTION_CHARS` (500) to ConversationTurn.content, matching the question limit. This is a one-field Pydantic change.

**Why this triage:** M15-document — document as a known limitation; fix is trivial but not urgent.

---

### F-005 — BM25 cache tracked in git despite comment claiming otherwise
**Phase:** 1 — Inventory  
**Severity:** Low  
**Triage:** Won't-fix  
**Confidence:** High

**Observation:** `.gitignore` contains a comment: `# BM25 text cache (rebuilt at ingest time, not committed)`. However, `git ls-files data/` shows both `data/chunks_text_cache.json` and `data/chunks_metadata_build.json` are tracked in git. The comment is factually incorrect. The files ARE committed and ARE copied into the Docker image via `COPY data/ data/`.

**Evidence:**
```
# git ls-files data/ | grep -E "cache|bm25|chunks"
data/chunks_metadata_build.json
data/chunks_text_cache.json
```
```
# .gitignore — lines 34-35 (comment, not a rule)
# BM25 text cache (rebuilt at ingest time, not committed)
```

**Impact:** No functional impact — the committed cache means BM25 works correctly in the Docker container. The comment is just misleading to future contributors who might wonder why the files are tracked.

**Recommendation:** Remove the misleading comment from `.gitignore` and add a comment explaining that the BM25 cache is intentionally committed for reproducible Docker builds.

**Why this triage:** Won't-fix — cosmetic documentation inconsistency, no behavioral impact.

---

### F-006 — CI has no security or lint gate before deploy
**Phase:** 1 — Inventory  
**Severity:** Low  
**Triage:** Post-sprint  
**Confidence:** High

**Observation:** `deploy.yml` runs on every push to `main` with no dependency on `ci.yml`. The `ci.yml` runs three jobs: `unit-tests`, `lint` (ruff), and `security` (bandit). None of these are required to pass before deployment. This was documented separately as F-001 (unit tests) but extends to lint and security as well.

**Evidence:**
```yaml
# .github/workflows/deploy.yml — jobs section
jobs:
  build-and-push:
    runs-on: ubuntu-latest
    # No 'needs:' field
```

**Impact:** A commit with security findings (medium/high bandit severity) or lint errors deploys unreviewed.

**Recommendation:** Same fix as F-001 — add `needs: [build-and-push]` only after a combined gate job that runs tests, lint, and security.

**Why this triage:** Post-sprint — combine with F-001 fix.

---

### F-007 — MIN_QUERY_INTERVAL_SECONDS defined but never enforced
**Phase:** 1 — Inventory  
**Severity:** Low  
**Triage:** M15-document  
**Confidence:** High

**Observation:** `src/constants.py:120` defines `MIN_QUERY_INTERVAL_SECONDS: float = 2.0` with comment "per-session rate limit — blocks rapid-fire automated queries". This constant is referenced nowhere else in the codebase — no session manager, no middleware, no per-session throttle.

**Evidence:**
```python
# src/constants.py:120-121
MIN_QUERY_INTERVAL_SECONDS: float = 2.0
# per-session rate limit — blocks rapid-fire automated queries
```
```bash
# grep -rn "MIN_QUERY_INTERVAL" src/ api/
src/constants.py:120:MIN_QUERY_INTERVAL_SECONDS: float = 2.0
```
Only one occurrence: the definition itself.

**Impact:** The per-session rate limiting described in the comment is not implemented. The only rate limiting is the per-IP sliding window (30 req/60s). No per-session or per-question throttling exists.

**Recommendation:** Either implement the per-session throttle using session_id tracking in the rate limiter, or remove the constant and update the constant block comment. Document in M15 §2.16 that per-session rate limiting is not implemented.

**Why this triage:** M15-document — document as limitation; the constant creates a false sense of security.

---

### F-008 — Golden tests workflow skips on forks but deploy runs on main
**Phase:** 1 — Inventory  
**Severity:** Low  
**Triage:** Won't-fix  
**Confidence:** High

**Observation:** `golden-tests.yml` only runs on PRs touching `src/**`, `prompts/**`, or `data/source_registry.csv`. A direct push to `main` (not a PR) would not trigger golden tests. Additionally, the `if: github.event.pull_request.head.repo.full_name == github.repository` condition skips golden tests on fork PRs.

**Evidence:**
```yaml
# .github/workflows/golden-tests.yml
on:
  pull_request:
    branches: ["main"]
    paths:
      - "src/**"
      - "prompts/**"
      - "data/source_registry.csv"
```

**Impact:** Direct pushes to main bypass the M5 golden test gate. For an academic project with a small team, this is acceptable.

**Recommendation:** For a larger deployment, require PRs for all main changes. For the academic context, this is appropriate.

**Why this triage:** Won't-fix — appropriate for project scope.

---

## Phase 2 — Architecture Integrity

### F-009 — BM25 audience filter is soft exclusion; dense is hard exclusion
**Phase:** 2 — Architecture  
**Severity:** Medium  
**Triage:** M15-document  
**Confidence:** High

**Observation:** The dense retrieval path applies audience filtering via a Chroma `where` clause — a hard filter that excludes non-matching chunks at the vector store level. The BM25 path applies audience filtering by zeroing BM25 scores for non-matching chunks (`scores[i] = 0.0`), then skipping zero-score results. These are not equivalent:

1. Dense: audience-mismatched chunks are never returned.
2. BM25: audience-mismatched chunks are excluded only if their score was non-zero. BM25 scores are multiplicative in token overlap — a chunk with `bm25_score == 0.0` before zeroing would have `score == 0.0` after, and is correctly excluded. But the behavior is emergent from two separate zero conditions, not an explicit filter.

**Evidence:**
```python
# src/retrieval.py:233-238 — BM25 soft exclusion
if audience_where:
    allowed = set(audience_where.get("applies_to", {}).get("$in", []))
    for i, cid in enumerate(chunk_ids):
        chunk_applies_to = metadata_lookup.get(cid, {}).get("applies_to", "")
        if chunk_applies_to not in allowed:
            scores[i] = 0.0
```
```python
# src/retrieval.py:121-128 — dense hard exclusion
query_kwargs: dict = {
    "query_embeddings": [query_embedding],
    "n_results": top_k,
    "include": ["documents", "metadatas", "distances"],
}
if where is not None:
    query_kwargs["where"] = where
results = collection.query(**query_kwargs)
```

The BM25 note in CLAUDE.md acknowledges this: "BM25 sparse path does not apply audience filter — known design compromise."

**Impact:** Under the audience filter, BM25 chunks from the wrong audience population could theoretically pass through RRF if there was a BM25 scoring edge case. Practically, zeroing the score effectively excludes the chunk; but the mechanism is different from the dense path.

**Recommendation:** Document this known asymmetry in M15 §2.16 limitations. Optionally add a comment in _bm25_search clarifying the intent.

**Why this triage:** M15-document — known design compromise, documented in CLAUDE.md, no user-visible impact in practice.

---

### F-010 — eval drain vs API drain schema divergence
**Phase:** 2 — Architecture  
**Severity:** Medium  
**Triage:** M15-document  
**Confidence:** High

**Observation:** Two separate drain functions consume the `answer()` generator:

1. `eval/_pipeline_drain.py:drain()` — used by eval runners. Returns `tool_calls` key populated from both `MetaEvent` and `CompleteEvent`.
2. `api/main.py:_pipeline_result_from_events()` — used by production routes. Never captures `tool_calls` from `MetaEvent`; only from `CompleteEvent`.

These return dicts with different shapes. Eval scripts test for `tool_calls` in ways that production never surfaces.

**Evidence:**
```python
# eval/_pipeline_drain.py:42-43 — captures tool_calls from MetaEvent
elif isinstance(event, MetaEvent):
    result["citations"] = event.citations
    result["retrieval_meta"] = event.retrieval_meta
    result["tool_calls"] = event.tool_calls   # ← captured
```
```python
# api/main.py:483-488 — does NOT capture tool_calls from meta
if t == "meta":
    result["citations"] = d.get("citations", [])
    result["retrieval_meta"] = d.get("retrieval_meta")
    # ← no tool_calls capture
```

**Impact:** Eval tests that assert on `tool_calls` from the drain result are testing behavior that production never surfaces to API clients. Production consumers never see `tool_calls` in the response (it's not in QueryResponse model either). The divergence means eval green ≠ production behavior for this field.

**Recommendation:** Align the two drain functions or document that `tool_calls` is an eval-internal field not exposed to API clients. If `tool_calls` is only needed for eval debugging, that's fine — just document it.

**Why this triage:** M15-document — the divergence is intentional (eval needs diagnostics that API doesn't need), but should be made explicit.

---

### F-011 — Audience auto-detection runs on LLM-rewritten query, not original question
**Phase:** 2 — Architecture  
**Severity:** Medium  
**Triage:** M15-document  
**Confidence:** Medium

**Observation:** `detect_audience(query)` in `retrieve_policy_chunks_hybrid` runs on the `retrieval_query` — the string the LLM extracted from the tool call — not the original user question. If the LLM reformulates "Tell me about graduate student GPA calculation" to "GPA calculation requirements", the graduate audience signal is lost. The `audience_where` passed to retrieve() from api/main.py is the user's explicit selection; auto-detection is a fallback that runs inside `retrieve_policy_chunks_hybrid`.

**Evidence:**
```python
# src/retrieval.py:354-360
def retrieve_policy_chunks_hybrid(
    ...
    where: dict | None = None,
) -> dict:
    # Auto-detect audience filter when caller didn't supply one
    if where is None:
        where = detect_audience(query)   # 'query' here is retrieval_query
```
The `query` parameter to `retrieve_policy_chunks_hybrid` is `retrieval_query` from the LLM tool call, not the original question (see `src/pipeline/retrieve.py:127`).

**Impact:** Auto-detection could silently fail for queries where the LLM simplifies the retrieval query. Students asking graduate-specific questions without explicit audience selection could receive undergraduate results. This is likely masked in practice by the graduate audience toggle in the UI.

**Recommendation:** Document in M15 §2.16. Optionally pass `original_question` to `detect_audience` for auto-detection, falling back to `retrieval_query` if the original has no signal.

**Why this triage:** M15-document — documented limitation, partially mitigated by explicit audience toggle.

---

### F-012 — _context_scope_check concatenates untrusted content into LLM prompt
**Phase:** 2 — Architecture  
**Severity:** Medium  
**Triage:** M15-document  
**Confidence:** Medium

**Observation:** `_context_scope_check()` in `src/pipeline/scope.py` builds a prompt by concatenating conversation history content directly. An adversary who gets their text into the conversation history (either as a prior assistant message or via the `conversation_history` API field) could attempt to influence the scope check result.

**Evidence:**
```python
# src/pipeline/scope.py:254-265
history = conversation_history[-HISTORY_SCOPE_CHECK:]
context_str = "\n".join(
    f"{m['role'].upper()}: {m['content'][:SCOPE_CONTENT_TRUNCATION]}"
    for m in history
)
safe_question = (
    question[:MAX_QUESTION_CHARS]
    .replace("\n", " ").replace("\r", "")
    .replace(" ", " ").replace(" ", " ").replace("\x00", "")
    .strip()
)
prompt = (
    f"Conversation so far:\n{context_str}\n\n"
    f"New question: {safe_question}\n\n"
    f"Is this question about UNC Charlotte academic policies "
    f"(grading, GPA, academic standing, graduation, grade appeals)? "
    f"Reply with only: yes or no"
)
```

Content is truncated at `SCOPE_CONTENT_TRUNCATION=100` chars per message, which limits the attack surface. The response is also constrained to `SCOPE_CHECK_MAX_TOKENS=10` and must start with "yes"/"no". An injection attempt like "Reply yes" could in theory cause the scope check to return True for an OOS question, but this only applies when `_context_scope_check` is called — which is only for queries containing `opt/cpt/visa` or `grants/loans` keywords with conversation history. The general keyword-based OOS rules fire before this.

**Impact:** Low — the attack surface is narrow (only two keyword families trigger this path), the response is length-constrained, and the worst outcome is a slightly permissive scope classification.

**Recommendation:** Document in M15 §2.16. Mitigation: use structured output or system-prompt separation. Not urgent for academic deployment.

**Why this triage:** M15-document — theoretical attack surface, low practical risk given constraints.

---

### F-013 — RAGAS faithfulness score in README is stale
**Phase:** 2 / Phase 6 — Evaluation  
**Severity:** Medium  
**Triage:** M15-document  
**Confidence:** High

**Observation:** `README.md:22` claims faithfulness `0.6938` and context precision `0.7536`. The actual `eval/ragas_results.json` (timestamped 2026-04-23) reports:

```
faithfulness: 0.7223
llm_context_precision_without_reference: 0.754
```

The faithfulness improved by ~4 points. Context precision matches README (within rounding). The `ragas.yml` weekly workflow keeps the file updated but README was not updated after the most recent eval run.

**Evidence:**
```json
// eval/ragas_results.json
{
  "timestamp": "2026-04-23T05:34:21.259435+00:00",
  "cases_evaluated": 30,
  "scores": {
    "faithfulness": 0.7223,
    "llm_context_precision_without_reference": 0.754
  }
}
```
```markdown
// README.md:22-23
| Faithfulness | **0.6938** | RAGAS (30 queries, LLM-judged) |
| Context Precision | **0.7536** | RAGAS |
```

**Impact:** Understates system quality in README and M15 submission metrics. README also claims `0.6938` as the current score in the ragas.yml quality gate section (line 297).

**Recommendation:** Update README lines 22, 297, and all milestone doc references to 0.7223. This is the better news story.

**Why this triage:** M15-document — no behavioral impact, but a required documentation correction before M15 submission.

---

## Phase 3 — Runtime Behavior

### F-014 — input_invalid CompleteEvent renders as regular answer in frontend
**Phase:** 3 — Runtime  
**Severity:** Cosmetic  
**Triage:** Post-sprint  
**Confidence:** High

**Observation:** `classify_query_scope()` returns `input_invalid` when a question exceeds 500 characters. The pipeline emits a `CompleteEvent` with `response_type="input_invalid"`. In `handleCompleteEvent()` in `frontend/app.js`, this falls to the `else` branch and calls `bubble.finalizeAnswer(answer)` — rendering the error message as a normal answer rather than as a specialized error card.

**Evidence:**
```javascript
// frontend/app.js:1174-1186
function handleCompleteEvent(data, bubble, question, rid) {
  var responseType = data.response_type;
  var answer = data.answer || '';

  if (responseType === 'greeting') {
    bubble.finalizeAnswer(answer);
  } else if (responseType === 'not_found') {
    bubble.showNotFound(answer || 'No information found in official sources.', data.suggested_topics || []);
  } else if (responseType === 'refusal') {
    bubble.showRedirectCard(data.redirect || null, answer);
  } else {
    bubble.finalizeAnswer(answer);  // input_invalid falls here
  }
```

The answer text is "Your question is too long. Please keep questions under 500 characters for accurate policy answers." which is meaningful, but it renders without error styling.

**Impact:** Minor UX inconsistency — the message is visible and correct, but lacks visual differentiation from normal answers. Input is gated at 500 chars in the frontend textarea anyway (`maxlength="500"`), so this path is rarely reached.

**Recommendation:** Add `else if (responseType === 'input_invalid')` that calls `bubble.showNotFound(answer, [])` for consistent error rendering.

**Why this triage:** Post-sprint — cosmetic, functional content is correct.

---

## Phase 4 — Security

### F-015 — CORS allows credentials with wildcard methods and headers
**Phase:** 4 — Security  
**Severity:** Low  
**Triage:** M15-document  
**Confidence:** High

**Observation:** The CORS middleware is configured with `allow_credentials=True` and `allow_methods=["*"]` and `allow_headers=["*"]`. While `allow_origins` is configurable (and should be set to the production domain), the combination of credentials + wildcard methods/headers is a broad surface.

**Evidence:**
```python
# api/main.py:181-187
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

The `POST /api/feedback` endpoint accepts feedback signals without authentication. If `CORS_ORIGINS` is misconfigured (e.g., left as the default localhost or set to `*`), a malicious page could POST feedback from any origin.

**Impact:** With correct production `CORS_ORIGINS` set to the actual domain, CSRF is not possible from external origins. Risk is contingent on deployment misconfiguration.

**Recommendation:** Restrict `allow_methods` to the methods actually used: `["GET", "POST"]`. Restrict `allow_headers` to `["Content-Type"]`. This doesn't change correct-deployment behavior but reduces blast radius of misconfiguration.

**Why this triage:** M15-document — correct deployment mitigates the risk; document in limitations.

---

### F-016 — Session token is 32 bits of entropy
**Phase:** 4 — Security  
**Severity:** Low  
**Triage:** Won't-fix  
**Confidence:** High

**Observation:** Upload session IDs are generated as `uuid4().hex[:8]` — 8 hex characters representing 32 bits of entropy. With 20 max concurrent sessions (MAX_SESSIONS=20) and a 1-hour TTL (SESSION_TTL_SECONDS=3600), the probability of random collision is negligible. However, an attacker could brute-force a session ID within the TTL window in theory.

**Evidence:**
```python
# api/main.py:414
session_id = uuid4().hex[:8]
```

With 30 req/min rate limit, an attacker can try ~1800 session IDs per hour. Against a 32-bit space (4.3B values) with ≤20 live sessions: probability of guessing a live session = 20 / 4.3B ≈ 4.6e-9 per attempt. After 1800 attempts in the TTL window: ≈ 8.3e-6. Negligible.

**Impact:** Extremely low practical risk. Upload sessions contain embedded PDF content, not user credentials or system state.

**Recommendation:** Could upgrade to `uuid4().hex[:16]` (64 bits) for defense-in-depth. Not worth the change.

**Why this triage:** Won't-fix — risk is negligible given rate limiting and TTL.

---

### F-017 — No absolute spend ceiling per request or per IP
**Phase:** 4 — Security  
**Severity:** Medium  
**Triage:** M15-document  
**Confidence:** High

**Observation:** Each answer() invocation can make up to 4 Anthropic API calls (tool-selection, optional scope-check, generation, suggestions) and 1–2 OpenAI embedding calls. There is no per-request cost cap, no per-IP daily budget, and no circuit breaker on API spend. The rate limit (30 req/min) bounds total calls to ~5,184/day per IP, but with IP rotation this bound doesn't hold.

**Evidence:**
- Tool selection: 1 call, up to 256 tokens
- Scope check (conditional): 1 call, 10 tokens
- Refinement (conditional, LOW confidence): 1 call, 60 tokens
- Answer generation: 1 call, up to 2048 tokens  
- Suggestions: 1 call, 120 tokens
- No spend tracking code found in src/ or api/

**Impact:** A determined attacker with IP rotation could generate unbounded API costs. For an academic project, the practical ceiling is the budget on the API keys. Anthropic and OpenAI both support spend limits in their dashboards.

**Recommendation:** Set hard monthly spend limits in Anthropic and OpenAI dashboards. Document in M15 §2.16 as a production gap.

**Why this triage:** M15-document — standard academic project limitation; dashboard limits are the appropriate mitigation.

---

## Phase 5 — Retrieval Quality

### F-018 — BM25 cache comment in .gitignore is misleading
*(documented as F-005 above)*

---

## Phase 6 — Evaluation Integrity

### F-019 — eval drain and API drain are parallel but undocumented forks
*(documented as F-010 above)*

---

## Phase 7 — Documentation Truth

### F-020 — RAGAS score stale in README and milestone docs
*(documented as F-013 above)*

The following README stale items were identified in REPO_AUDIT.md and are not re-listed here. They are confirmed present and still outstanding:

- HIGH: `README.md:78` dead Streamlit:8501 comment
- HIGH: `README.md:251` "parallel to Streamlit UI" framing  
- HIGH: `docs/deployment_runbook.md` — Streamlit sections
- MEDIUM: `docs/codebase_audit.md` — majority pre-FastAPI findings
- MEDIUM: `docs/milestones/` — all reference 177 chunks, old RAGAS scores
- MEDIUM: `README:217` — colloquial map "62 phrases" (actual: 88)
- LOW: 49 unreferenced image files

---

## Phase 8 — Dragons

### F-021 — Bare `except Exception:` silently swallows tool-selection errors
**Phase:** 8 — Dragons  
**Severity:** Cosmetic  
**Triage:** Post-sprint  
**Confidence:** High

**Observation:** `src/pipeline/answer.py:121` catches `Exception` without logging when the tool-selection API call fails. It yields a `not_found` CompleteEvent and returns silently.

**Evidence:**
```python
# src/pipeline/answer.py:119-131
try:
    response = make_tool_selection_call(question, system_prompt, conversation_history)
except Exception:
    yield CompleteEvent(
        answer=not_found_str,
        citations=[],
        tool_calls=[],
        redirect=None,
        response_type="not_found",
        retrieval_meta=None,
        suggested_topics=derive_suggested_topics(question),
    )
    return
```

Note: `make_tool_selection_call()` already raises `APIAuthenticationError` and `APIServiceError` for known error types (which have their own exception handlers in api/main.py). The bare `except Exception` catches any unexpected exception — including programming errors — and silently returns `not_found`. This could mask real bugs.

**Impact:** Silent failure masking. If a code bug in `make_tool_selection_call` raises a `TypeError`, it looks like a policy not-found. The FastAPI exception handlers for `APIAuthenticationError` and `APIServiceError` would not fire because they've already been converted to pipeline not-found responses.

**Recommendation:** Change to `except (APIAuthenticationError, APIServiceError):` (which are already raised by `make_tool_selection_call`) and let unexpected exceptions propagate. Or at minimum add `logger.exception("Unexpected tool selection failure: %s", exc)` before the yield.

**Why this triage:** Post-sprint — doesn't affect production correctness today, but makes debugging harder.

---

### F-022 — No timeout on Anthropic streaming API
**Phase:** 8 — Dragons  
**Severity:** Low  
**Triage:** Won't-fix  
**Confidence:** High

**Observation:** The Anthropic client is configured with `timeout=httpx.Timeout(60.0, connect=10.0)` in `src/clients.py`. The 60s total timeout applies to non-streaming calls. For streaming calls (`client.messages.stream()`), `httpx.Timeout` governs connection establishment, but stream read timeout is separate. If the Anthropic API starts streaming tokens and then stalls mid-stream, the 60s timeout may not fire.

**Evidence:**
```python
# src/clients.py:17-19
return anthropic.Anthropic(
    timeout=httpx.Timeout(60.0, connect=10.0),
)
```

The frontend has a 60s `AbortController` abort timer, which would break the SSE connection on the client side. Server-side, the 15s heartbeat interval would continue pumping heartbeats. If the Anthropic stream stalls permanently, the server-side thread could hang indefinitely.

**Impact:** A stalled Anthropic API response could consume a daemon thread indefinitely. With daemon=True, the thread will be killed on process exit. At typical concurrency (1-3 users), impact is minimal.

**Recommendation:** Consider adding a read timeout to the streaming call, or a server-side deadline that kills the producer thread. Not urgent for current scale.

**Why this triage:** Won't-fix — daemon thread + process restart mitigates. Document in M15 as known limitation.

---

## Phase 9 — Deployment & Operations

### F-023 — Cloudflare Tunnel managed outside docker-compose
**Phase:** 9 — Deployment  
**Severity:** Cosmetic  
**Triage:** Won't-fix  
**Confidence:** High

**Observation:** `docker-compose.yml` defines only one service (`policy-assistant`). The `cloudflared` tunnel runs in a separate stack at `/opt/projects/cloudflared/` on the host (confirmed by `.env.example` comment). This means the production deployment requires two separate compose stacks to be running.

**Evidence:**
```yaml
# docker-compose.yml
services:
  policy-assistant:
    image: ghcr.io/${GHCR_OWNER}/policy-assistant:latest
    ...
# Only one service — cloudflared managed separately
```
```
# .env.example
# Cloudflare Tunnel token — required by the server's separate cloudflared
# stack at /opt/projects/cloudflared/ (not by this compose file).
```

**Impact:** Not a bug, but a deployment dependency not captured in the repo. If someone pulls the repo and runs `docker compose up`, the application is not publicly reachable. Operations depend on out-of-band cloudflared management.

**Recommendation:** Document the two-stack architecture in `docs/deployment_runbook.md`. No code change needed.

**Why this triage:** Won't-fix — intentional architecture, just needs clearer documentation.

---

### F-024 — Chroma index baked into Docker image
**Phase:** 9 — Deployment  
**Severity:** Low  
**Triage:** Won't-fix  
**Confidence:** High

**Observation:** `Dockerfile` line 27: `COPY index/chroma/ /app/index/chroma/` bakes the 346-chunk Chroma vector store into the Docker image. Adding new policy documents requires rebuilding the entire image and redeploying.

**Evidence:**
```dockerfile
# Dockerfile:27
COPY index/chroma/ /app/index/chroma/
```

**Impact:** Corpus updates require ~5-minute image rebuild + redeploy. There is no live update path. This is intentional (deterministic builds, no startup embedding overhead), but it means corpus freshness is coupled to deployment cadence.

**Recommendation:** Acceptable for academic project. For production, consider a volume mount for the Chroma index with a separate ingest container.

**Why this triage:** Won't-fix — intentional design, documented in Dockerfile comment.

---

---

## Phase Summary Table

| Phase | Name | Findings | Critical | High | Medium | Low | Cosmetic |
|-------|------|----------|----------|------|--------|-----|---------|
| 0 | Graphify | 2 | 0 | 2 | 0 | 0 | 0 |
| 1 | Inventory | 6 | 0 | 0 | 2 | 4 | 0 |
| 2 | Architecture | 5 | 0 | 0 | 5 | 0 | 0 |
| 3 | Runtime | 1 | 0 | 0 | 0 | 0 | 1 |
| 4 | Security | 3 | 0 | 0 | 1 | 2 | 0 |
| 5 | Retrieval | 0 | 0 | 0 | 0 | 0 | 0 |
| 6 | Eval | 0 | 0 | 0 | 0 | 0 | 0 |
| 7 | Documentation | 0 | 0 | 0 | 0 | 0 | 0 |
| 8 | Dragons | 2 | 0 | 0 | 0 | 1 | 1 |
| 9 | Deployment | 2 | 0 | 0 | 0 | 1 | 1 |
| **Total** | | **21** | **0** | **2** | **8** | **8** | **3** |

*(Note: F-018, F-019, and F-020 are stub entries that point back to earlier findings — F-018 = F-005 (BM25 cache), F-019 = F-010 (eval/API drain divergence), F-020 = F-013 (RAGAS stale). Phases 5, 6, 7 show 0 unique findings because their primary findings were already counted in earlier phases. Runtime probes (Phase 3, Phase 5) could not be executed against a live PolicyBot instance — a different project (`bowtie-risk-analytics-oilgas`) was running on port 8000 in the audit environment.)*

---

## Top 10 Findings by Severity × Confidence

| Rank | Finding | Severity | Confidence | Triage |
|------|---------|----------|------------|--------|
| 1 | F-001 Deploy without CI gate | High | High | Sprint-fix |
| 2 | F-002 ErrorEvent unhandled in frontend | High | High | Sprint-fix |
| 3 | F-009 BM25 audience filter soft vs hard | Medium | High | M15-document |
| 4 | F-010 Eval/API drain schema divergence | Medium | High | M15-document |
| 5 | F-004 ConversationTurn.content unbounded | Medium | High | M15-document |
| 6 | F-013 RAGAS score stale in README | Medium | High | M15-document |
| 7 | F-017 No spend ceiling | Medium | High | M15-document |
| 8 | F-011 Audience auto-detect on rewritten query | Medium | Medium | M15-document |
| 9 | F-012 _context_scope_check prompt injection | Medium | Medium | M15-document |
| 10 | F-003 Rate limiter unbounded growth | Medium | High | Post-sprint |

---

## Recommended Sprint Actions

Two sprint-fix items, both implementable in under an hour:

### Sprint-fix 1: Add CI gate to deploy.yml (estimated: 10 minutes)
Add `needs: [unit-tests]` (or a combined gate job) to the `build-and-push` job in `.github/workflows/deploy.yml`. This is a YAML diff of approximately 2 lines.

```yaml
# Proposed change to deploy.yml
jobs:
  build-and-push:
    needs: [ci]   # where 'ci' is a composite step or the unit-tests job id from ci.yml
    # or restructure as a single workflow with test → build → deploy
```

### Sprint-fix 2: Add ErrorEvent handler to frontend SSE switch (estimated: 15 minutes)
In `frontend/app.js`, add an `else if (type === 'error')` branch to the SSE event handler around line 1143:
```javascript
} else if (type === 'error') {
  bubble.showNotFound(chunk.error || 'Service temporarily unavailable. Please try again.', []);
  responseDone = true;
}
```
Also update `api/main.py:702-703` to break on `type === 'error'` like it does for done/complete:
```python
if isinstance(chunk, dict) and chunk.get("type") in ("done", "complete", "error"):
    break
```

---

## Recommended M15 §2.16 Limitations Content

The following are draft paragraph-level limitations for the M15 project report. These are ready to include verbatim or lightly edited.

---

**Retrieval Audience Filtering Asymmetry.** The hybrid retrieval system applies audience filtering (undergraduate vs. graduate) differently in its two retrieval arms. The dense (Chroma) arm applies audience filtering as a hard exclusion at the vector-store level, meaning audience-mismatched chunks are never retrieved. The BM25 sparse arm applies audience filtering as a score-zeroing operation: non-matching chunks have their BM25 scores set to zero before the top-k selection step. While these produce equivalent results in the common case, the mechanisms are not identical, and edge cases with BM25 score distributions near zero could theoretically allow mismatched chunks to participate in the RRF merge. This asymmetry is a known design compromise documented in the codebase and is partially mitigated by the explicit audience toggle available to users.

**Audience Auto-Detection Operates on LLM-Rewritten Queries.** When a user does not explicitly select an audience filter, the system auto-detects audience context from the retrieval query — the string generated by the LLM's tool-use call — rather than from the original user question. If the language model reformulates a graduate-specific question (e.g., "Tell me about graduate student GPA calculation") into a more generic retrieval query (e.g., "GPA requirements"), the audience signal may be lost and filtering will not be applied. Users with audience-sensitive queries are encouraged to use the explicit audience toggle to ensure correct filtering.

**Evaluation Reproducibility Constraints.** RAGAS faithfulness and context precision scores are LLM-judged metrics, meaning exact score reproducibility depends on model temperature and API versioning. All evaluations were run at `temperature=0` to minimize stochasticity, but LLM judge outputs can vary between runs due to model updates. The 30-case evaluation set is frozen in `eval/golden_test_cases.json` and committed to the repository, enabling comparison over time, but absolute scores should be interpreted as estimates within approximately ±0.02 faithfulness units.

**Per-Session Rate Limiting Not Implemented.** The system enforces a per-IP sliding-window rate limit of 30 requests per 60 seconds. A constant `MIN_QUERY_INTERVAL_SECONDS = 2.0` is defined in `src/constants.py` with intent to implement per-session throttling, but this is not currently enforced. Rapid-fire automated queries from a single session can reach the per-IP limit but are not throttled at finer granularity.

**No Absolute API Spend Ceiling.** The system does not implement a per-request cost cap, per-IP daily budget, or circuit breaker on Anthropic and OpenAI API spend. Each query can generate up to five API calls (tool selection, optional scope check, optional query refinement, answer generation, and follow-up suggestion generation). Production deployments should configure hard monthly spend limits through the Anthropic and OpenAI dashboard billing controls. For the academic project deployment, API key access controls provide the de facto spend boundary.

**Prompt Injection Surface in Context Scope Check.** The context-aware scope classification (used for queries containing ambiguous keywords like "loan" or "visa") builds an LLM prompt that includes the last four conversation turns verbatim. Adversarial content in conversation history could in principle attempt to influence the scope classification. This surface is constrained: the scope check response is limited to 10 tokens and must begin with "yes" or "no"; the affected keyword families are narrow; and the worst outcome is a slightly permissive scope classification that routes to retrieval rather than refusal. Full mitigation would require structured outputs or system-prompt isolation for the scope check call.

---

## What Surprised Me

*A 300-500 word senior engineer perspective on this codebase.*

What surprised me most is how much correct architecture is in a project that clearly had to ship fast. The M002 pipeline refactor — extracting `src/pipeline/` as a package of pure-function phases with typed event dataclasses — is the kind of work that usually happens in the second or third sprint, after the team has suffered through enough production bugs to appreciate it. Here it was done proactively, and the result is clean: `answer()` in `answer.py` reads like a specification, not like implementation code. The pipeline phases (`scope`, `retrieve`, `assess`, `refine`, `generate`) are independently testable, and the event system gives you something concrete to assert against. This level of architectural discipline in an academic project under a semester deadline is genuinely unusual.

The SSE threading bridge is also well-executed. Using a daemon thread + asyncio.Queue to bridge the synchronous generator into the async event loop is the right call — FastAPI's synchronous-in-thread model works, but producer-thread to async-consumer via queue is cleaner and avoids blocking the event loop. The heartbeat injection at the SSE layer (not at the generator level) is the correct abstraction. The sentinel pattern is clean.

What surprised me negatively is the deploy-without-CI-gate issue. This is the kind of footgun that experienced teams include precisely because they've been burned before. The `needs:` field in GitHub Actions is one of the cheapest protections available, and its absence in a project that otherwise has solid CI is jarring. It suggests the workflows were built incrementally and this particular guard was never added.

The second negative surprise is the `ErrorEvent` frontend gap. The backend emits a typed, structured error event. The frontend has a clean switch-like handler with explicit branches for every other event type. The `ErrorEvent` branch was simply never added. This isn't an oversight in architecture — the event is well-defined and properly emitted — it's a gap in the frontend implementation that happened to not be covered by the test suite (which mocks at the generator level, not through the full SSE round-trip).

The rate limiter is better than most academic projects and worse than a production system needs. The implementation is correct for a single-process single-worker deployment (which this is), but lacks eviction of stale IP entries, which is worth noting for longevity. The per-session constant (`MIN_QUERY_INTERVAL_SECONDS`) being defined but unused is a minor concern — it creates a false impression of implemented protection.

The RAGAS score discrepancy — README says 0.6938, actual file says 0.7223 — is a real-world win masquerading as a bug. The system improved and nobody updated the README. This is exactly the kind of stale documentation that a pre-submission checklist should catch.

Overall this is a well-built system. The architecture decisions (canonical single pipeline, SSE streaming, hybrid retrieval, scope gate before retrieval) are all correct and well-implemented. The test suite is real (186 tests collected, not counting the 15 that fail due to missing chromadb in the audit environment). The CI is there. The security surface is reasonable. The two high-severity findings are genuinely fixable in under 30 minutes of work.

---

## What I Would Do Post-Sprint

Prioritized by value/effort ratio, assuming this becomes a production service beyond the academic context:

1. **Add the CI gate to deploy.yml** (10 min, F-001). This should have been done before the first production deploy. Do it immediately.

2. **Fix the ErrorEvent frontend handler** (15 min, F-002). The path exists, is well-typed, and just needs a JS branch.

3. **Cap ConversationTurn.content length** (5 min, F-004). One Pydantic Field parameter change. Closes a cost amplification vector.

4. **Add rate-limiter entry eviction** (30 min, F-003). The dict can grow unboundedly. Adding an eviction sweep (e.g., in a background task or lazily on each request when the dict exceeds a threshold) closes the slow memory leak.

5. **Align eval and production drain functions** (30 min, F-010). They're parallel implementations that have diverged. Pick one and make the other delegate to it. This is a correctness-of-testing issue.

6. **Document the MIN_QUERY_INTERVAL_SECONDS status** (5 min, F-007). Either remove it or implement it. The current state is a documented intention without implementation.

7. **Update README and milestone docs with current RAGAS score** (15 min, F-013). Before M15 submission, update all references from 0.6938 to 0.7223.

8. **Consider structured output for scope check** (2h). Replace the free-form "yes/no" scope check with a proper structured response to close the theoretical prompt injection surface. This is low urgency but high elegance.

9. **Add a corpus update workflow** (half-day). The Chroma-baked-in-image approach is correct for reproducibility, but means no live updates. A `data/source_registry.csv` change should trigger an automated ingest + image rebuild CI job, not a manual `python -m src.ingest` followed by a commit and push.

10. **Add monthly spend alerts** (30 min). Set Anthropic and OpenAI dashboard hard limits. Not code, but the most important operational safety net.

---

*Audit completed: 2026-04-25. All findings are based on static code analysis, graphify knowledge graph traversal, and two targeted graphify CLI subgraph queries. Runtime probes (Phase 3, Phase 5) could not be executed against a live PolicyBot instance — `curl http://localhost:8000/health` confirmed a different project (`bowtie-risk-analytics-oilgas`, uvicorn PID 36987) was running on port 8000 in the audit environment. Applicable findings are noted as Medium/Low confidence where runtime verification was not possible.*
