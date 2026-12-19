# eval/cases/

Input test cases for the evaluation runners. Each file is a versioned
contract: changing a case is a behavior change, not a housekeeping task.

## Files

| File | Cases | Schema keys | Used by |
|---|---|---|---|
| `golden_28.json` | 28 | `id`, `category`, `expected`, `question` | `runners/golden_run.py` |
| `retrieval_53.json` | 53 | `id`, `category`, `query`, `expected_source_ids`, `top_k` | `runners/retrieval_run.py` |
| `scope_gate.json` | 495 | `id`, `expected`, `source` or `office`, `question`, `known_wrong` | `tests/pipeline/test_scope.py` |

All files are JSON objects with a `notes` key (metadata) and a `tests` key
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

### scope_gate.json

495 questions for the word lists in `src/pipeline/scope.py`: 322 about an academic
policy, which must get through, and 173 for another office, which must be refused. They
run with the unit tests and need no API key. AI agents wrote almost all of them on
19 December 2026, without a look at the code. Every label was checked. P001 to P232 name
the document they are about. P233 to P322 and O86 to O173 were written to contain a
listed word, such as "due date" or "grant".

`known_wrong` marks the 45 questions that the gate gets wrong: it refuses 44 policy
questions and sends one question to the wrong office. 36 of the 44 name health or
counseling. Such a question goes to the office by design, because a word list cannot
tell a reason for a withdrawal from a call for help. The test fails when a marked
question starts to work, so that somebody removes the mark. The rule was adjusted while
looking at these questions, so expect more mistakes on new ones.

Questions about a refund, financial aid or housing after a withdrawal count as questions
for another office. The withdrawal policy mentions these subjects, but the app sends
them to the office in charge.

## Adding a case

1. Match the existing schema in the target file (preserve the `notes` and `tests` structure).
2. Hand-curate ground truth — do not auto-generate expected outputs.
3. Run the corresponding runner to confirm the case is well-formed.
4. Commit the case alongside any expected score change.

Cases are part of the test contract. Treat additions with the same review
rigor as code changes.
