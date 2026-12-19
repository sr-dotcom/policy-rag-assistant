# Chapter 13 — Lessons Learned

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## What this chapter is

Not a postmortem — nothing catastrophically failed. Not a victory lap —
that would misrepresent a project that still has real gaps. What follows
is the set of engineering mistakes that surfaced during the build, and
the architectural decisions that held up under pressure. Each lesson is
tied to a specific commit, file, or chapter in this repository. Generic
advice without a grounding event isn't a lesson; it's a slogan.

---

## Lessons that cost us time

### Documentation drifted from code — the judge bias incident

Chapter 09 correctly reasoned that using the same model family as both
system under test and evaluator introduces self-enhancement bias. It
stated that `gpt-4o-mini` was used as the RAGAS judge. The code at
`eval/runners/ragas_run.py:180` used `claude-sonnet-4-20250514` — the
same model that generated the answers being judged.

The documentation was right. The code was the gap. This discrepancy
existed for weeks and was caught only when Chapter 12's cost section
estimated the weekly eval spend at ~$0.43 (Claude pricing) rather than
the expected ~$0.02 (gpt-4o-mini pricing). The cost mismatch was the
signal; the methodology drift was the underlying fault. Fixed in commit
`25af72b`.

**The lesson:** documentation that makes engineering claims about what
the code does is not just prose — it is a specification. When prose says
"we use X" and code does Y, the gap is a bug. At minimum, code
references in documentation should be spot-checked before the document
is considered complete. A CI step that lints file paths and function
names in Markdown against the live codebase would catch this class of
drift automatically.

### Silent cost regression on the adversarial path

The `clarify_question` tool was removed from `src/tool_schema.py` to fix
a real correctness problem: it created a response-type lie
(`clarification` → mapped to `greeting`) that made monitoring
unreliable, and with 346 chunks and 21 well-scoped sources, attempting
retrieval is always better than asking for clarification.

That was the right fix. The untracked consequence: adversarial queries
that previously routed to `clarify_question` (one Anthropic call,
~$0.003) now go through full retrieval and generation (~$0.019). A 6×
increase in per-adversarial-query cost, undetected because no CI gate
asserts on token usage per query type. Documented in Chapter 12.

**The lesson:** cost is a non-functional requirement. A change that
improves functional correctness can simultaneously introduce a cost
regression. The only way to catch this is a gate — a CI assertion that
measures average tokens per query type against a known baseline and
fails when the delta exceeds a threshold. We have a lint gate, and we
have golden and RAGAS gates that are set up but have not run in this
repository yet. We do not have a token-usage gate.

### Three pipelines, one truth — the M002 debt

The v1 MVP shipped on `run_pipeline()`. Streaming was added later by
duplicating and forking that function into `run_pipeline_streaming()`.
The agentic framing was added as a third independent path in
`PolicyAgent.run()`. Three implementations of the same core operation,
diverging with every feature added.

By the time unification happened (commit `db5149f`), the M002 sprint
changed 69 files, 7,225 insertions, and 2,991 deletions. Tests that
covered `run_pipeline()` didn't cover `run_pipeline_streaming()`. The
agent's `assess-decide-act` loop existed in one path and not the other.
Chapter 08 had to document a known divergence ("streaming path skips
the assess loop") rather than a coherent design.

**The lesson:** parallel implementations of the same core operation are
architectural debt that compounds with every feature. The correct time
to unify was when the second path was introduced, not months and three
sprints later. The fix cost more than it would have at the point of
divergence. This is not a novel observation — it is an observation that
is easy to defer when a feature deadline is close and hard to revisit
when the debt has accumulated.

### "Done" without verification — the invented pipeline phase

Chapter 08 originally listed `tool-selection` as a peer pipeline phase
alongside `scope`, `retrieve`, `assess`, `refine`, `generate`, and
`emit`. No such module exists. Tool selection happens inside
`generate.py` during Claude's tool-use loop — it is not a distinct
phase with its own file or function boundary.

The invented phase was introduced during authoring and caught only when
cross-checking the chapter's phase list against `src/pipeline/` before
the next chapter could reference it. Fixed in commit `e2cb752`.

**The lesson:** completion of a writing task does not mean the claims in
the writing are verified. Spot-checking the smallest verifiable unit —
`ls src/pipeline/`, `grep -n "def scope"` — before treating a document
as done is non-negotiable. This applies to documentation, code reviews,
and generated outputs equally.

---

## Engineering decisions that held up

### Single canonical execution path

The five-day M002 unification sprint was expensive. Every chapter in
this narrative since Chapter 08 has been easier to write because there
is exactly one thing to describe: a six-phase generator (`scope →
retrieve → assess → refine → generate → emit`) orchestrated by
`src/pipeline/answer.py`. Tests, CI, golden tests, RAGAS, and
production all execute the same code path. The known divergence
("streaming path skips the assess loop") existed for months before
unification; it no longer does.

### Architectural cost bounds

Out-of-scope queries cost zero generation tokens because `scope.py`
short-circuits before any API call. `not_found` verdicts skip
generation. Refinement is bounded to one cycle by the threshold check
at `src/constants.py:48`. Tool calls are capped per response. Five
separate `max_tokens` constants in `src/constants.py` set an upper
bound on every Anthropic call.

The maximum spend per query is computable from code, not estimated from
telemetry. This is a structural property — not a hoped-for heuristic
— and it holds regardless of what the model generates, because the
bounds are enforced before the model is called.

### Structural "I don't know"

The `assess` phase classifies retrieval confidence into `good`, `weak`,
and `not_found`. A `not_found` verdict returns a structured policy-grade
response without invoking generation. This is the architectural slot for
"I don't know" — the place where the system signals the boundary of its
knowledge rather than generating fluent text that isn't supported by the
corpus.

RAG systems without an explicit not-found path default to fabrication:
the model has retrieved weak or irrelevant chunks and synthesises them
into a plausible-sounding answer. The assess phase makes that failure
mode structurally impossible on the `not_found` branch.

### Deterministic Chroma index in the repository

The 346-chunk Chroma index is committed at `index/chroma/` and baked
into the Docker image at build time. Any reviewer who clones the
repository and runs `docker compose up` gets the same retrievals as the
production deployment. RAGAS scores are reproducible against the same
query set.

The tradeoff — ~50 MB of binary data in git, an image rebuild required
to update the corpus — is explicitly accepted. A corpus update that
changes retrieval results should require an intentional build and
deploy, not happen silently on container restart.

### Test discipline through restructure

The branch `branch/restructure-cleanup` has 19 commits across 280+
files changed. The test suite was run at each checkpoint. 355 tests
passed throughout — zero regressions across a restructure that moved
most of the eval directory, renamed CI workflows, subdivided the test
suite, and archived milestone documents. Verification at each bucket,
not only at the end, is what made the restructure low-risk.

---

## Things we'd do differently

### Unify the pipeline before adding features

The M9 MVP shipped on `run_pipeline()`. The streaming fork should have
been a refactor of that function, not a copy. The agent path should have
been a mode argument, not a third implementation. The divergence was
visible by month two; the fix was taken at month four. The right time to
pay this debt was when it was incurred.

### Cost regression gate from day one

The adversarial cost regression would have been caught immediately by a
CI step asserting that the average Anthropic token count per query type
stays within N% of a recorded baseline. The baseline numbers exist in
`eval/results/load_latest.json`. The gate does not exist. Adding it
retroactively requires establishing what "normal" is from historical
data, which is harder than recording it on a known-good build. This gate
costs one afternoon to implement and prevents a class of silent
regressions that no functional test can detect.

### Documentation that runs

The judge bias incident (`ragas_run.py:180` vs Chapter 09) and the
invented pipeline phase (Chapter 08) are both documentation-vs-code
drift bugs. The common fix is documentation that is validated by the
same CI that validates code. File paths in Markdown should be checked
against the live tree. Module names should be grepped. Function
signatures referenced in prose should be verified to exist.

This is not a new problem — it is the reason code examples in
documentation rot faster than the prose around them. The specific gap
here: no pre-commit hook or CI step enforces that file paths and module
names referenced in `docs/journey/*.md` exist in the repository.

### The eval runner measured the wrong path

The retrieval eval runner called `retrieve_policy_chunks` (dense-only).
Production calls `retrieve_policy_chunks_hybrid` (BM25 + dense + RRF).
The two paths return different ranked lists for vocabulary-mismatch
queries — exactly the queries where you most want the eval to be honest.

The April 7 baseline of 0.953 was measured against the dense-only path
on an index that no longer exists (re-ingested on April 18, `fb5a8be`).
The current number is 0.896 on the committed index, over the 48 queries
that have a right document (0.906 if the five without one count as
hits), and it is still the dense-only path. Switching the runner to
hybrid during the pre-merge audit revealed equal-and-opposite wins and
losses — net neutral on aggregate, but different per-case behavior.

The rule is: the eval runner must call the same function as the
production path. When the two diverge, you are evaluating a system that
does not exist.

The RAGAS runner broke the same rule until December 2026: the app
answered from hybrid search, and the judge read chunks from a separate
dense search. It now reads the chunks the app used.

### Embeddings are not reproducible across re-ingestion

`text-embedding-3-small` returns slightly different floating-point
vectors on successive calls for the same input text. The difference is
sub-threshold for any individual comparison but can shift borderline
chunks in or out of top-4. Three cases that ranked within top-4 on the
April 7 index fell outside top-4 on the April 18 index — not because the
model or the corpus changed, but because the embeddings drifted.

This is documented behavior for OpenAI embedding models. The implication
for eval: a recall baseline measured against one ingest run is not valid
against a later ingest run. The version of truth is the committed index
(which is why the index is committed to the repository), not the
embedding model.

If you re-ingest, you re-baseline. If you publish a number, include which
index version it was measured against.

### Smaller commits during multi-day sprints

Several commits on this restructure branch include 50+ file moves in a
single unit. When a verification step failed, the rollback unit was the
entire bucket. A pattern of one logical operation per commit — one
directory move, one file rename, one chapter — makes `git bisect`
viable and keeps the blast radius of a bad revert small. Commit message
quality was high throughout; commit granularity was not.

---

## What this project shows about how to build RAG

**What the gates are worth has not been measured.** The scope gate turns
off-topic questions away, the `assess` phase rates the search results, and
a weak result gets one reworded search. No saved run switches any of these
off, and none compares two models in this pipeline, so this project cannot
say whether they are worth more than a better model. The one saved model
comparison is M03: three models, three questions, outside the pipeline.
All three got full marks for groundedness, and `gpt-4o-mini` was ruled out
because it answered "Not Found" to an immigration question that it should
have refused. M11 also reports four scope-gate settings on 40 questions,
but the outputs were not saved. The missing test is to run the golden and
RAGAS suites with each step switched off, and then with another Claude
model in `src/constants.py`.

**Citations are not a polish feature.** A system that must cite specific
source documents and page anchors cannot fabricate without exposing
itself — the citation metadata is ground truth, not model output. The
citation contract (every answer carries `source_title`, `section`, and
`page_or_anchor` from chunk metadata, never from the model's text) is
what makes the faithfulness score meaningful rather than gameable.

**Refusal is a feature.** A RAG system that answers every query
confidently is broken. The scope gate, the `not_found` verdict, and the
confidence tier in the retrieval explainer together signal the system's
epistemic limits to the user. That signal is what makes the answers the
system does provide trustworthy. Systems that refuse gracefully are
harder to build than systems that answer fluently — and more useful.

---

## What still scares the maintainer

The Chroma collection lives inside the Docker image. If it becomes
corrupted — a write failure during a future ingest, a malformed chunk,
a SQLite lock — there is no automated rebuild path. Restoring requires a
manual `git checkout` and a container rebuild.

The in-process rate limiter resets on container restart. A
`docker stop` followed by a traffic burst during startup has no
protection until the token bucket refills.

The deployment is single-host with no failover. Hardware failure is
downtime, full stop.

There is no cost regression gate. A 30% increase in average response
length would not fail any build.

None of these are solved. All of them would be the first incidents in a
production service with users who depend on it. The system is fit for a
public demo today — it is not yet fit for a service with an SLA. That
is the honest summary of where this project stands, and it is worth
saying out loud so the next person reading this code knows what they are
inheriting.
