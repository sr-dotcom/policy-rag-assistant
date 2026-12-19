# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `.github/workflows/multiarch.yml` builds the image for amd64 and arm64 on every push to `main` and publishes it as `ghcr.io/sr-dotcom/policy-rag-assistant`. Only the newest commit on `main` moves the `latest` tag. The live app runs on an arm64 server. A push does not update it.
- An access log line with the visitor's real IP address (`src/client_ip.py`).
- A limit of 100 questions and uploads a day for all visitors together, and 50 for one address (`src/constants.py`). When it is used up, the page says so.
- Four off-topic golden questions whose words are not on the keyword list in `src/pipeline/scope.py`. They have not been run yet.
- 495 questions for the scope gate (`eval/cases/scope_gate.json`). The unit tests check that policy questions get through and that questions for other offices are refused. The 45 that the gate gets wrong are marked.
- A question about counseling, and a message with a listed phrase about suicide or self-harm, gets the link of the counseling center and the numbers 988 and 911. Other wordings do not.
- Tests for the eval runners, and for `detect_audience` with a question that says "undergraduate".
- `retrieval_run.py --hybrid` measures the search that the app uses, and saves the result in its own file. It has not been run yet.

### Changed

- The API keeps the last 10 messages of the chat history and shortens long ones.
- An uploaded PDF is read in a process of its own (`src/pdf_reader.py`), with limits for time and memory. PyMuPDF is 2.3 or newer.
- A request can have 1 MB, an upload 20 MB, and an id 64 characters.
- The container test runs on arm64, like the live server, and reads a PDF in the image.
- The id of an uploaded PDF has 32 characters.
- Each uploaded PDF is kept apart from the others, in memory and outside Chroma. An upload that has expired after one hour is deleted at the next upload, or when somebody asks with its id.
- An upload may have 5,000 passages at most. `/api/upload` refuses a longer PDF with `413`, and the page says what to do.
- `docker-compose.yml` uses the image from `multiarch.yml`. `GHCR_OWNER` is no longer needed.
- The golden and RAGAS workflows are skipped until API keys are stored and the repository variable `RUN_PAID_EVALS` is `true`.

### Removed

- `.github/workflows/deploy.yml`. It built the image for amd64 only, and its last step called the old home server at an address that no longer exists.

### Fixed

- The scope gate matches whole words. "bus" is on its off-topic list, so it refused questions with "business" or "syllabus". It sent questions with "Missouri" to the immigration office, because of the entry "isso".
- The scope gate refuses fewer policy questions that use a listed word in its ordinary meaning, such as "Can I opt out of grade replacement?" or "What is the due date for a grade appeal?". It refuses 44 of the 322 policy questions in `eval/cases/scope_gate.json`. Before, it refused 109.
- After a second search, the page shows the sources of that search. It showed those of the first search, although the answer came from the second. If the second search fails, the app answers from the first.
- For an off-topic question with an office on the app's list, such as "When is tuition due?", the page shows the link to that office again, and `/api/query` returns the office name and address. The link was missing, and `/api/query` returned a 500 error.
- When Claude or OpenAI fails, the page asks the visitor to try again, and no longer says that the topic is not in the documents. The same goes for the request limit, a timeout and an expired upload: the page shows the real reason.
- An answer that breaks off in the middle has a note that says so. It looked like a full answer.
- If the first try to write an answer fails and the second works, the page shows the sources, the confidence level and the warning of a weak search. They were missing.
- `/api/query` returns `503` when Claude or OpenAI fails. It returned `200` with the type `not_found`.
- `/api/upload` returns `503` when OpenAI fails. It blamed the PDF. The same file can then be chosen again.
- In the mode "Uploaded PDF", a topic button or a suggested question asks for a PDF first. The page said that the topic is not in the documents.
- `/api/query` fills its `confidence` field. It was always `null`.
- `/api/query` runs in a worker thread.
- The log has a cost line for the call that writes the answer and for the one that rewords a weak search query. Both were missing.
- The "Full disclaimer" link on the page and the GitHub link in `DISCLAIMER.md` open. Both led to pages that visitors cannot see.
- The rate limit counts each visitor behind the proxy on their own. Before, all of them shared one limit.
- `golden_run.py` and `retrieval_run.py` read their cases from `eval/cases/` and write to `eval/results/`.
- `agent_run.py`, `load_run.py` and `failure_analysis.py` open the real index and RAGAS output, and write to `eval/results/`. They and `sse_baseline_capture.py` took `eval/` as the repository root.
- `docker.yml` can pass. Its check for `.env` and `.venv` in the image passed `ls` to the app instead of running it.
- The eval runners report a failure of Claude or OpenAI as an error. They took it for "Not Found", so a golden run could count it as passed.
- `ragas_run.py` judges answers against the chunks the app used, not against a separate embedding search. The scores have not been measured again.

### Documentation

- `docs/deployment.md`, `docs/architecture.md` and Chapter 8 describe the one container that `docker-compose.yml` starts. They named containers and volumes that do not exist.
- Recall@4 is 0.896, on the 48 questions that have a right document. The earlier 0.906 counted five questions with no right document as hits.
- The docs now say that the golden and RAGAS workflows have not run in this repository yet.
- The README and Chapter 13 no longer say that the gates are worth more than a better model. No saved run measures that.
- `system-journey.html` describes the model comparison as it was run, and no longer gives results for the scope gate and the retry that no saved run supports.
- The docs no longer say that the embeddings were tested against another model. No such run is saved in the repository.
- `docs/architecture.md` describes the current pipeline in `src/pipeline/`. It still described `PolicyAgent` and a keyword search with no audience filter.
- `docs/api.md` says that both query endpoints run the same pipeline.
- Chapter 12 gives one figure for the RAGAS judge, ~$0.08 a month. The ~$1.70 was from the old Claude judge. It also says that the 30 answers of each run cost extra.
- Recall@4 over all 53 questions fell from 0.953 to 0.906 in April 2026 because six documents were added. Chapters 9 and 13 blamed changes in OpenAI's vectors.
- The docs no longer say that hybrid search came out level with embedding search. No saved run measures Recall@4 with hybrid search.
- Chapters 9 and 13 give the history of the RAGAS judge as git shows it. They no longer explain why the two judges scored differently, because no run shows it.
- Chapters 1 to 5, 8, 10 and 13 and the README separate what the code enforces from what the prompt only asks for. They called wrong citations and answers from training data impossible.
- Chapter 12 uses the current size of the system prompt (2,980 characters, not 2,710). The estimate for a typical question stays at ~$0.019.
- Chapter 9 says that the load test called the pipeline directly, not the live site, and gives the answer times (7 to 65 seconds).
- Chapter 6 says that source links open the official page at the top. The official pages do not have the section anchors.
- Chapter 7 says that an uploaded PDF stays in the server's memory after the browser is closed.
- Chapter 5 names both runs of the M06 tests: 8 of 8 on 11 March 2026, and 7 of 8 on 22 March, the one saved in the repository.
- `eval/cases/README.md` says that the golden and retrieval questions were written when the corpus had 15 documents. It said 21.

## [v4.0.0] — 2026-04-27

### Architecture

- Pipeline unification: three historical execution paths (synchronous pipeline, streaming pipeline, agent loop) collapsed into a single canonical `answer()` async generator composed of six phase modules: `scope`, `retrieve`, `assess`, `refine`, `generate`, `emit`. Both synchronous and streaming HTTP routes drain the same generator. Removed approximately 1,367 lines of duplicated logic across `src/agent.py` and `src/answer_pipeline.py`, both of which were deleted.

### Fixed

- Generation-turn empty-content failure on `claude-sonnet-4-6`. The combination of `tools=TOOLS_FOR_GENERATION` and `tool_choice={"type": "none"}` on the generation-turn API call caused `content=[]` responses when retrieved context was irrelevant to the query. The model attempted a tool re-call which `tool_choice=none` silently blocked. Diagnosed via controlled API testing: the same conversation history with `tools=` removed produces a normal text response. Affects three previously-failing homepage queries: academic integrity policy, grade appeal process, course registration. These now return honest text responses with citations where retrieval surfaces the relevant document, or honest partial responses naming the policy when retrieval misses.

- Latent ruff F401 in `src/pipeline/generate.py`. The `TOOLS` import had been unused since an earlier refactor; the Bug A fix exposed it as the only name on the import line.

### Removed

- `src/agent.py` (PolicyAgent orchestrator, replaced by phase composition).
- `src/answer_pipeline.py` (replaced by `src/pipeline/answer.py`).
- `tools=TOOLS_FOR_GENERATION` and `tool_choice={"type": "none"}` arguments from both generation-turn API call sites in `src/pipeline/generate.py`.

### Documentation

- Added `LICENSE` (MIT).
- `docs/architecture.md` updated: colloquial source map count corrected (102 → 88), Known Limitation #5 rewritten from stale "Dual pipeline maintenance" to accurate "Streaming skips source-diversity confidence."
- `docs/journey/04-tool-calling.md` updated to reflect current generation-turn API signature.

### Known Limitations

- Retrieval candidate-set seeding from a colloquial-source map is post-hoc re-ranking; sources never retrieved cannot be rescued by the boost. Affects the Latin Honors query specifically (Academic Distinctions document does not enter the candidate set).
- Out-of-scope queries surface retrieved-source pills in the UI even when the model correctly refuses to answer. Cosmetic; user-facing answer text is correct.

### Metrics

- Unit tests: 359 passing, 1 skipped (live baseline stub).
- Golden tests: 24 of 24 passing across all five categories (answerable, multi-turn, not-found, out-of-scope, adversarial).
- Retrieval recall@4: 0.906.
- Production deployment: [policy.gnsr.dev](https://policy.gnsr.dev), self-hosted homelab via Docker and Cloudflare Tunnel.

---

## Earlier Releases

Releases v1.0.0 through v3.1.3 (March–April 2026) are recorded as git tags. They predate this CHANGELOG and represent the project's earlier architecture. v4.0.0 is the first release with formal release notes.
