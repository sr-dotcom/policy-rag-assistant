# eval/cases/

Input test cases for the evaluation runners. Each file is a versioned
contract: changing a case is a behavior change, not a housekeeping task.

## Files

| File | Cases | Schema keys | Used by |
|---|---|---|---|
| `golden_24.json` | 24 | `id`, `category`, `expected`, `question` | `runners/golden_run.py` |
| `retrieval_53.json` | 53 | `id`, `category`, `query`, `expected_source_ids`, `top_k` | `runners/retrieval_run.py` |

Both files are JSON objects with a `notes` key (metadata) and a `tests` key
(array of cases). `golden_24.json` also carries top-level config; `retrieval_53.json`
carries `default_top_k`.

### golden_24.json

24 cases across four categories: answerable, out-of-scope, adversarial, not-found.
Each case specifies the query text, the expected response category, and for
answerable cases the expected citation source IDs. Hand-authored at M05 against
the 21 official policy sources.

### retrieval_53.json

53 queries with `expected_source_ids` — the source documents expected to appear
in the top-4 retrieved chunks. Used to compute Recall@4. Covers single-source,
multi-source, and not-found query types. Hand-authored at M07.

## Adding a case

1. Match the existing schema in the target file (preserve the `notes` and `tests` structure).
2. Hand-curate ground truth — do not auto-generate expected outputs.
3. Run the corresponding runner to confirm the case is well-formed.
4. Commit the case alongside any expected score change.

Cases are part of the test contract. Treat additions with the same review
rigor as code changes.
