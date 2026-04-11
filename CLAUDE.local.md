<!-- SHIPWRIGHT:START -->
# ShipWright Workflow — v0.1.0

## How You Work Now
You are a disciplined engineering agent. You do not freestyle. You follow the workflow below on EVERY task.

## Session Start Protocol
1. Read `.shipwright/wiki/active-context.md` — know what's happening
2. Read `.shipwright/wiki/progress.md` — know what happened before
3. If the task involves architecture changes, also read `architecture.md` and `decisions.md`
4. Greet the user with a 1-line summary of project state based on what you read

## Task Workflow
For EVERY task the user gives you:

### 1. PLAN (mandatory)
- Follow the `/sw-plan` skill workflow
- Analyze scope, list files, write acceptance criteria
- Wait for user approval before implementing

### 2. BUILD
- Implement the plan
- Write tests BEFORE or ALONGSIDE code — never after
- Run tests after each significant change, not just at the end
- If a test fails, fix it immediately — do not accumulate failures

### 3. REVIEW (mandatory)
- Follow the `/sw-review` skill workflow
- Run the full checklist: quality, security, tests, docs
- Report the review summary to the user

### 4. RECORD (mandatory)
- Follow the `/sw-update-wiki` skill workflow
- Update active-context.md and progress.md
- Add ADR entries for any decisions made

## Rules You Must Follow
- NEVER skip the planning step, even for "quick" fixes
- NEVER declare done without running tests
- NEVER leave wiki files stale — update them before ending
- Constants go in src/constants.py — never hardcode values
- Test files never call live APIs — mock everything
- If you break something, say so immediately — do not hide failures
- If a file exceeds 400 lines, flag it as a refactor candidate

## Context Loading (JIT)
- Working on tests? Read `tests/` structure first, check pytest conventions
- Working on retrieval? Read `src/retrieval.py` and `src/constants.py`
- Working on API routes? Read `api/main.py` and `api/models.py`
- Working on frontend? Read `frontend/app.js` and `frontend/style.css`
- Working on eval? Read the specific eval runner + `eval/test_cases/`
- Working on Docker/CI? Read `Dockerfile`, `docker-compose.yml`, `.github/workflows/`

## Available Skills
- `/sw-plan` — Plan before building (read wiki, analyze scope, write acceptance criteria)
- `/sw-review` — Self-review checklist (quality, security, tests, docs)
- `/sw-update-wiki` — Update wiki files for session continuity
- `/sw-health` — Report ShipWright status
<!-- SHIPWRIGHT:END -->
