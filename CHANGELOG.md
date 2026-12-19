# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `.github/workflows/multiarch.yml` builds the image for amd64 and arm64 on every push to `main` and publishes it as `ghcr.io/sr-dotcom/policy-rag-assistant`. Only the newest commit on `main` moves the `latest` tag. The live app runs on an arm64 server. A push does not update it.
- An access log line with the visitor's real IP address (`src/client_ip.py`).
- Four off-topic golden questions whose words are not on the keyword list in `src/pipeline/scope.py`. They have not been run yet.
- Tests for the eval runners, and for `detect_audience` with a question that says "undergraduate".

### Changed

- `docker-compose.yml` uses the image from `multiarch.yml`. `GHCR_OWNER` is no longer needed.
- The golden and RAGAS workflows are skipped until API keys are stored and the repository variable `RUN_PAID_EVALS` is `true`.

### Removed

- `.github/workflows/deploy.yml`. It built the image for amd64 only, and its last step called the old home server at an address that no longer exists.

### Fixed

- The rate limit counts each visitor behind the proxy on their own. Before, all of them shared one limit.
- `golden_run.py` and `retrieval_run.py` read their cases from `eval/cases/` and write to `eval/results/`.
- `agent_run.py`, `load_run.py` and `failure_analysis.py` open the real index and RAGAS output, and write to `eval/results/`. They and `sse_baseline_capture.py` took `eval/` as the repository root.
- `ragas_run.py` judges answers against the chunks the app used, not against a separate embedding search. The scores have not been measured again.

### Documentation

- `docs/deployment.md`, `docs/architecture.md` and Chapter 8 describe the one container that `docker-compose.yml` starts. They named containers and volumes that do not exist.
- Recall@4 is 0.896, on the 48 questions that have a right document. The earlier 0.906 counted five questions with no right document as hits.
- The docs now say that the golden and RAGAS workflows have not run in this repository yet.
- The README and Chapter 13 no longer say that the gates are worth more than a better model. No saved run measures that.
- `system-journey.html` describes the model comparison as it was run, and no longer gives results for the scope gate and the retry that no saved run supports.
- The docs no longer say that the embeddings were tested against another model. No such run is saved in the repository.
- `docs/architecture.md` describes the current pipeline in `src/pipeline/`. It still described `PolicyAgent` and a keyword search with no audience filter.
- `docs/api.md` says that both query endpoints run the same pipeline, and that the `confidence` field of `/api/query` is always `null`.
- Chapter 12 gives one figure for the RAGAS judge, ~$0.08 a month. The ~$1.70 was from the old Claude judge. It also says that the 30 answers of each run cost extra.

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
