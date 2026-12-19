# eval/cases/

Input test cases for the evaluation runners. Each file is a versioned
contract: changing a case is a behavior change, not a housekeeping task.

## Files

| File | Cases | Schema keys | Used by |
|---|---|---|---|
| `golden_28.json` | 28 | `id`, `category`, `expected`, `question` | `runners/golden_run.py` |
| `retrieval_53.json` | 53 | `id`, `category`, `query`, `expected_source_ids`, `top_k` | `runners/retrieval_run.py` |

Both files are JSON objects with a `notes` key (metadata) and a `tests` key
(array of cases). `retrieval_53.json` also carries `default_top_k`.

### golden_28.json

28 cases across five categories: answerable, multi-turn style, not-found,
out-of-scope, adversarial. Each case gives the question and the expected kind of
response. It names no source, so the suite checks that an answer has citations,
not that the answer is right.

24 cases were written by hand. They have been in git since 17 March 2026, when the
corpus had 15 documents (it has 21 since 9 April). The keyword list in
`src/pipeline/scope.py` answers nine of them before any search or call to Claude. C25–C28 were added on 18 December 2026 and have not been run yet:
off-topic questions whose words are not on that list, so they do reach search and
Claude.

### retrieval_53.json

53 queries with `expected_source_ids` — the source documents expected to appear
in the top-4 retrieved chunks. Used to compute Recall@4. Covers single-source,
multi-source, and not-found query types. The five not-found queries have no right
document, so Recall@4 is published over the other 48. Written by hand, in git since
17 March 2026.

## Adding a case

1. Match the existing schema in the target file (preserve the `notes` and `tests` structure).
2. Hand-curate ground truth — do not auto-generate expected outputs.
3. Run the corresponding runner to confirm the case is well-formed.
4. Commit the case alongside any expected score change.

Cases are part of the test contract. Treat additions with the same review
rigor as code changes.
