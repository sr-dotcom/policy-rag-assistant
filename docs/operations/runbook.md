# Post-Deploy Verification Runbook

## 1. Deploy pipeline

Push to `main` → GitHub Actions `deploy.yml` builds and pushes `ghcr.io/uncc-llm/policy-assistant:latest` → webhook fires at `https://deploy.gnsr.dev/hooks/policy-assistant` → `deploy.sh` runs `docker-compose pull && docker-compose up -d`.

Typical end-to-end deploy time: 2–4 minutes.

## 2. Health check

```bash
curl -sf https://policy.gnsr.dev/api/health
# Expected: {"status":"ok","index_chunks":346,"model":"claude-sonnet-4-6","uptime_s":...}
```

If this fails, the container did not start. Check `docker-compose logs policy-assistant` on the server.

## 3. Sync API smoke check

```bash
curl -s -X POST https://policy.gnsr.dev/api/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What is academic probation?", "audience": "undergraduate"}' \
  | python3 -c "import sys,json; d=json.load(sys.stdin); \
    print('type:', d.get('response_type')); \
    print('body_len:', len(d.get('answer',''))); \
    print('citations:', len(d.get('citations', [])))"
# Expected: type: answer  |  body_len: >500  |  citations: >0
```

## 4. Streaming smoke check

```bash
curl -sN -X POST https://policy.gnsr.dev/api/query/stream \
  -H "Content-Type: application/json" \
  -d '{"question": "What is academic probation?", "audience": "undergraduate"}' \
  | grep '"type": "done"' \
  | python3 -c "import sys,json; d=json.loads(sys.stdin.read().split('data: ',1)[-1]); \
    print('type:', d.get('response_type')); \
    print('suggestions:', d.get('suggestions'))"
# Expected: type: answer  |  suggestions: [<two strings>]
```

If `suggestions: []`, the markdown-fence strip in `generate_follow_up_suggestions` may have regressed — check `src/pipeline/generate.py`.

## 5. Full E2E suite

```bash
make e2e
# or:
.venv/bin/python3 -m pytest tests/e2e/ -v -o addopts="" --base-url=https://policy.gnsr.dev
```

All 12 cases must pass. Each test case covers:

| # | Test | What it checks |
|---|------|---------------|
| 1 | `test_homepage_loads` | `#question-input` and `#empty-state` visible |
| 2 | `test_legal_banner_visible` | Banner present before dismiss |
| 3 | `test_legal_banner_dismisses` | Banner hidden after dismiss click |
| 4 | `test_disclaimer_link_opens_tab` | Disclaimer link opens GitHub tab |
| 5 | `test_policy_question_returns_answer` | Valid policy Q → answer card, no not-found card |
| 6 | `test_not_found_question_renders_card` | Out-of-corpus Q → `.not-found-card` |
| 7 | `test_out_of_scope_reaches_terminal_state` | OOS Q → terminal state renders |
| 8 | `test_citations_appear_after_policy_answer` | `.source-chip` present after answer |
| 9 | `test_suggestion_chips_appear_after_answer` | `.suggestion-chip` present after answer |
| 10 | `test_audience_toggle_works` | Grad toggle + Q → terminal state |
| 11 | `test_clear_button_resets_ui` | `#clear-btn` → `#empty-state` visible |
| 12 | `test_multi_turn_conversation` | Two questions → two assistant cards |

## 6. Default unit suite

```bash
make test
# or:
.venv/bin/python3 -m pytest -q
```

Expected: **359 passed, 1 skipped** (the E2E tests are excluded by `--ignore=tests/e2e` in `pyproject.toml`).

## 7. Rollback

```bash
# On the deploy server:
docker-compose pull ghcr.io/uncc-llm/policy-assistant:<previous-sha>
docker-compose up -d
```

## 8. Refreshing demonstration screenshots

After significant UI changes, regenerate the README screenshots:

```bash
make screenshots
```

Captures six PNGs from https://policy.gnsr.dev at 1280×800 viewport using
Playwright (`tests/e2e/capture_screenshots.py`). Old screenshots are preserved
in `docs/evidence/screenshots/audit-pre-screenshots-*/` directories.

The six scenarios captured:

| File | Query / scenario |
|---|---|
| `01-empty-state.png` | Empty landing page with banner visible |
| `02-in-scope-answer.png` | Academic probation — in-scope answer with citations |
| `03-not-found.png` | Dress code — not-found card (not in corpus) |
| `04-graduate-toggle.png` | Grad GPA minimum — grad audience toggle active |
| `05-citation-detail.png` | Probation GPA — source chips visible |
| `06-suggestions.png` | Academic probation — follow-up suggestion chips |
