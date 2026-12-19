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

### Documentation drifted from code — the RAGAS judge

The RAGAS judge was `gpt-4o-mini` at first. On 31 March 2026 it was
switched to Claude Sonnet 4, for stricter verdicts (commit `c2fccaf`).
That was also the model that wrote the answers, so the judge could
favour its own text. `eval/README.md` still said that GPT-4 was the
judge.

This stayed so for almost four weeks. On 25 April the cost chapter put
one RAGAS run at about $0.43, at Claude prices. A few hours later the
judge was `gpt-4o-mini` again (commit `25af72b`, on the branch
`branch/restructure-cleanup`). The scores then went up, not down, so the
runs show no sign that Claude had favoured itself (Chapter 09).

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
retrieval was judged better than asking for clarification.

The untracked consequence: adversarial queries that previously routed to
`clarify_question` (one Anthropic call, estimated at ~$0.003) now go
through full retrieval and generation (estimated at ~$0.019). That is
about six times as much per question, and no CI gate checks token usage
per query type. Documented in Chapter 12.

**The lesson:** cost is a non-functional requirement. A change that
improves functional correctness can simultaneously introduce a cost
regression. The only way to catch this is a gate — a CI assertion that
measures average tokens per query type against a known baseline and
fails when the delta exceeds a threshold. We have a lint gate, and we
have golden and RAGAS gates that are set up but have not run in this
repository yet. We do not have a token-usage gate.

### Three pipelines, one truth — the M002 debt

The v1 MVP shipped on `run_pipeline()`. Streaming was a copy of that
function, `run_pipeline_streaming()`. Git has both from 17 March 2026.
The agentic framing came on 22 March as a third independent path in
`PolicyAgent.run()`. Three implementations of the same core operation,
diverging with every feature added.

By the time unification happened (commit `db5149f`, 23 April), the M002
sprint changed 69 files, 7,225 insertions, and 2,991 deletions. Tests that
covered `run_pipeline()` didn't cover `run_pipeline_streaming()`. The
agent's `assess-decide-act` loop existed in one path and not the other.
Chapter 08 had to document a known divergence ("streaming path skips
the assess loop") rather than a coherent design.

**The lesson:** parallel implementations of the same core operation are
architectural debt that compounds with every feature. The correct time
to unify was when the second path was introduced, not weeks later. This is not a novel observation — it is an observation that
is easy to defer when a feature deadline is close and hard to revisit
when the debt has accumulated.

### "Done" without verification — the invented pipeline phase

Chapter 08 originally listed `tool-selection` as a peer pipeline phase
alongside `scope`, `retrieve`, `assess`, `refine`, `generate`, and
`emit`. No such module exists in `src/pipeline/`. Tool selection is one
function, `make_tool_selection_call()` in `src/pipeline_helpers.py`.
`answer.py` calls it before the search.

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
`src/pipeline/answer.py`. The unit tests, the golden tests, the RAGAS
runner and the live app all call it. The known divergence ("streaming
path skips the assess loop") existed from 7 April 2026 until the
unification on 23 April; it no longer does.

### Few calls, short outputs

A question that matches the scope gate's word lists is answered without
an API call. An empty search skips generation. `answer.py` searches a
second time at most once. Five constants in `src/constants.py` cap how
much Claude can write in each kind of call.

This keeps the number of calls per question small and easy to read from
the code. The costs in Chapter 12 are still estimates. No run has
measured them.

### Three places for "I don't know"

1. The scope gate answers known topics outside the corpus with a fixed
   "Not Found", before any search.
2. An empty search result ends the same way, without a call to write an
   answer.
3. For everything else, Rule 3 of the system prompt tells Claude to
   reply "Not Found in official sources." when the context does not hold
   the answer.

The first two are code. The third is an instruction, and a model can
fail to follow it. The `assess` phase does not block an answer either. It
rates the search as high, good or low. A low rating leads to one more
search, and if that is also low, the answer gets a warning before and
after it. The golden cases C25 to C28 were written to test the third
place, and they have not been run yet.

### Deterministic Chroma index in the repository

The 346-chunk Chroma index is committed at `index/chroma/` and baked
into the Docker image at build time. Any reviewer who clones the
repository and runs `docker compose up` searches the same index that is
in the published image. RAGAS scores can still differ between two runs,
because Claude and the judge write new text each time.

The tradeoff — about 13 MB of binary data in the repository, an image
rebuild required to update the corpus — is explicitly accepted. A corpus update that
changes retrieval results should require an intentional build and
deploy, not happen silently on container restart.

### Test discipline through restructure

When this chapter was written, the branch `branch/restructure-cleanup`
had 19 commits across 280+ files changed. The test suite was run at each checkpoint. 355 tests
passed throughout — zero regressions across a restructure that moved
most of the eval directory, renamed CI workflows, subdivided the test
suite, and archived milestone documents. Verification at each bucket,
not only at the end, is what made the restructure low-risk.

---

## Things we'd do differently

### Unify the pipeline before adding features

The M9 MVP shipped on `run_pipeline()`. The streaming fork should have
been a refactor of that function, not a copy. The agent path should have
been a mode argument, not a third implementation. The third path came on
22 March 2026, and the three became one on 23 April. The right time to
pay this debt was when it was incurred.

### Cost regression gate from day one

The adversarial cost regression would have been caught immediately by a
CI step asserting that the average Anthropic token count per query type
stays within N% of a recorded baseline. Neither the gate nor the
baseline exists. `eval/results/load_latest.json` holds response times,
not token counts. The app logs the tokens of some calls
(`log_api_usage()` in `src/logging_utils.py`), but not of the call that
writes the answer, which costs the most. That line has to come first.
Then one run of the golden suite can record the baseline.

### Documentation that runs

The RAGAS judge (`ragas_run.py` vs `eval/README.md`) and the invented pipeline phase (Chapter 08) are both documentation-vs-code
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
The two can return different documents for the same question.

The published 0.896 is still the dense-only number, over the 48 queries
that have a right document (0.906 if the five without one count as
hits). No saved run measures Recall@4 with hybrid search, so nobody can
say from this repository whether hybrid search helps or hurts.

The rule is: the eval runner must call the same function as the
production path. When the two diverge, you are evaluating a system that
does not exist.

The RAGAS runner broke the same rule until December 2026: the app
answered from hybrid search, and the judge read chunks from a separate
dense search. It now reads the chunks the app used.

### The corpus grew, and the score was not measured again

Recall@4 over all 53 queries was 0.953 on 7 April 2026. Two days later
the corpus grew from 15 to 21 documents. The next saved run is from 26
April, and it gave 0.906. Three questions lost points, and in all three,
new documents took places in the top 4 (Chapter 09 lists them).

This section first blamed the embeddings, and that was wrong. OpenAI does
return slightly different vectors for the same text, but the differences
are tiny. Of the 177 older chunks, 50 have a different vector in the index
of 18 April than in the index of 8 April, by at most 0.012.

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

**Citations are not a polish feature.** The source list under an answer
comes from chunk metadata, never from the model's text, so every listed
source is a real document that the search found. The list does not prove
the answer. It shows what Claude was given, not which sentence rests on
which source. Its value is that the reader can open the policy and check.

**Refusal is a feature.** A RAG system that answers every query
confidently is broken. The scope gate, the "Not Found" reply and the
confidence level in the "Why this answer?" panel show the user where the
system's knowledge ends. Systems that refuse gracefully are harder to
build than systems that answer fluently — and more useful.

---

## What still scares the maintainer

The Chroma collection lives inside the Docker image. If it becomes
corrupted — a write failure during a future ingest, a malformed chunk,
a SQLite lock — there is no automated rebuild path. Restoring requires a
manual `git checkout` and a container rebuild.

The in-process rate limiter resets on container restart. After a restart
the count of every visitor starts again at zero.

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
