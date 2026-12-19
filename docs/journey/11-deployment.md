# Chapter 11 — Deployment

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

> **Update, December 2026:** this chapter describes the first deployment, on a home
> server. The live app now runs on an Oracle Ampere A1 server (arm64). The CI/CD
> section describes how the image is built today.

## Why self-hosted, why Cloudflare Tunnel

The deployment target is a homelab server running Ubuntu 24.04. That
choice is deliberate, not accidental:

- **Cost is bounded.** Provider spend caps on the Anthropic and OpenAI
  dashboards set hard limits on what a burst of traffic can cost. There's
  no compute bill that scales with load.
- **Latency is predictable.** The server is always warm; there's no cold
  start, no Lambda spin-up, no container recycling under idle.
- **The deployment story is honest.** A course project that runs "in the
  cloud" often means "in a free tier that will vanish in 90 days." A
  homelab server that works is better than a cloud deployment that
  expires.

The server has no static IP and no open inbound ports. Cloudflare Tunnel
bridges that gap: the `cloudflared` daemon on the host opens an outbound
connection to Cloudflare's edge, and all traffic reaches the container
through that tunnel without a port-forward, without a public IP, and
without exposing the origin to direct attack.

---

## Production topology

```mermaid
%%{init: {'theme':'base', 'themeVariables': {
  'primaryColor':'#1e293b',
  'primaryTextColor':'#f1f5f9',
  'primaryBorderColor':'#475569',
  'lineColor':'#94a3b8',
  'secondaryColor':'#0f172a',
  'tertiaryColor':'#334155',
  'fontFamily':'ui-monospace, SFMono-Regular, Menlo, monospace',
  'fontSize':'14px'
}, 'flowchart': {'nodeSpacing': 60, 'rankSpacing': 80, 'padding': 20, 'htmlLabels': true}}}%%
flowchart LR
    U([User browser]) -->|HTTPS| CF[Cloudflare edge\npolicy.gnsr.dev]
    CF -->|Tunnel\noutbound conn| CLD[cloudflared daemon\n/opt/projects/cloudflared/]
    CLD -->|http://localhost:8000| PA[policy-assistant\ncontainer :8000]
    PA -->|StaticFiles| FE[frontend/\nHTML + JS + CSS]
    PA -->|FastAPI routes| API[api/main.py\nSSE · query · upload · health]
    PA -->|read-only| IDX[index/chroma/\nbaked into image]
```

Traffic routing from `cloudflared-config.yml`:

- `/api/.*` → `http://localhost:8000` (FastAPI routes, SSE streaming, health)
- `/` → `http://localhost:8000` (vanilla JS frontend served as StaticFiles)

The `cloudflared` daemon runs as a **separate stack** at
`/opt/projects/cloudflared/` on the host — it is not a service in this
project's `docker-compose.yml`. The `CLOUDFLARE_TUNNEL_TOKEN` in `.env`
is documentation; it is consumed by that separate stack, not here.

SSE buffering: FastAPI sets `X-Accel-Buffering: no` on all streaming
responses. Cloudflare respects this header for chunked transfer-encoding,
so token-by-token streaming reaches the browser without batching.

---

## Container layout

The image is built in two stages (`Dockerfile`):

**Stage 1 — builder (`python:3.12-slim`):**  
Installs `gcc`, then runs `pip install --prefix=/install -r requirements.txt`
so compiled artifacts land in a separate prefix, not mixed with the base image.

**Stage 2 — production (`python:3.12-slim`):**

| Concern | What's in the image |
|---------|---------------------|
| Python packages | Copied from builder's `/install` prefix |
| Application code | `src/`, `api/`, `frontend/`, `prompts/`, `data/` |
| Chroma index | `index/chroma/` — baked in at build time |
| Runtime user | `appuser` (uid 1000, non-root) |
| Exposed port | `8000` |
| Healthcheck | `curl -f http://localhost:8000/api/health` every 30 s |
| Entrypoint | `uvicorn api.main:app --host 0.0.0.0 --port 8000 --access-log` |

Baking the Chroma index into the image is a deliberate choice: every
deploy of the same image tag serves the same 346 chunks with the same
embeddings. There is no re-embedding at startup, no external volume to
mount, and no way for a botched ingest to silently corrupt a running
deployment.

**`docker-compose.yml`:**

| Field | Value |
|-------|-------|
| Service | `policy-assistant` |
| Image | `ghcr.io/sr-dotcom/policy-rag-assistant:latest` |
| Restart policy | `unless-stopped` |
| Port mapping | `8000:8000` |
| Config | `env_file: .env` |
| Log driver | `json-file`, `max-size: 10m`, `max-file: 3` |
| Named volumes | None — Chroma is in the image |
| Network | `app-net` (bridge) |

There are no named volumes. The compose file is intentionally minimal:
one service, one network, one env file.

---

## CI/CD

Five GitHub Actions workflows test the code and build the image. None of them
updates the live app:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {
  'primaryColor':'#1e293b',
  'primaryTextColor':'#f1f5f9',
  'primaryBorderColor':'#475569',
  'lineColor':'#94a3b8',
  'secondaryColor':'#0f172a',
  'tertiaryColor':'#334155',
  'fontFamily':'ui-monospace, SFMono-Regular, Menlo, monospace',
  'fontSize':'14px'
}}}%%
flowchart TD
    PUSH[push to main] --> CI[ci.yml\nunit-tests · lint · security]
    PR[pull request → main] --> CI
    PR --> DOCKER[docker.yml\nbuild + health check\non Dockerfile / requirements changes]
    PR --> GOLDEN[golden-tests.yml\n28 golden cases\non src / prompts / corpus changes]
    PUSH --> BUILD[multiarch.yml\nbuild image for amd64 + arm64\n→ ghcr.io]
    SCHED([Monday 06:00 UTC]) --> RAGAS[ragas.yml\nfaithfulness ≥ 0.65]
```

**`ci.yml`** — triggers on push to `main`/`feature/**` and PRs to `main`:
- `unit-tests`: Python 3.12, `pytest tests/` (393 tests, no API keys required)
- `lint`: `ruff check src/ eval/ tests/ api/`
- `security`: `bandit -r src/ api/ -ll` (medium + high severity only)

**`multiarch.yml`** — triggers on push to `main`, also manually dispatchable:
- Logs into `ghcr.io` with `GITHUB_TOKEN`
- Builds the image on an amd64 runner and on an arm64 runner
- Publishes both as `ghcr.io/sr-dotcom/policy-rag-assistant`, tagged `latest`
  and with the commit SHA; fails if one of the two is missing
- Only the newest commit on `main` moves `latest`, so an older build that
  finishes late cannot overwrite a newer one
- GHA layer cache (`cache-from: type=gha`) keeps rebuild time down
- Does not update the live app. An earlier workflow, `deploy.yml`, called the
  home server after each build. It was removed in December 2026, because the
  address it called no longer exists.

**`docker.yml`** — triggers on PRs that touch `Dockerfile`,
`requirements.txt`, or `.dockerignore`:
- Builds the image locally
- Asserts: `.env` absent from image, `.venv` absent, process user is
  `appuser`, `GET /api/health` returns 200 within 30 s

**`golden-tests.yml`** — triggers on PRs that touch `src/**`,
`prompts/**`, or `data/source_registry.csv`:
- Builds the Chroma index (cache keyed on corpus hash; skip on hit)
- Runs `eval/runners/golden_run.py` and asserts that all 28 cases pass
- Skips on fork PRs (no access to org secrets); uploads report artifact

**`ragas.yml`** — scheduled Monday 06:00 UTC, also manually dispatchable:
- Runs `eval/runners/ragas_run.py` against main after the week's merges
- Asserts faithfulness ≥ 0.65 (current baseline: 0.7788)
- Uploads `eval/ragas_results.json` artifact (retained 90 days)

`golden-tests.yml` and `ragas.yml` have not run in this repository: GitHub showed
0 runs of both on 18 December 2026. They need `ANTHROPIC_API_KEY` and
`OPENAI_API_KEY` as repository secrets. GitHub skips them until the keys are
stored and the repository variable `RUN_PAID_EVALS` is `true`.

---

## Observability

What is actually instrumented:

**Structured logs.** `src/logging_config.py` emits either plain-text or
JSON format, controlled by the `LOG_FORMAT` environment variable:
`LOG_FORMAT=json` switches to a `JSONFormatter` that emits each log line
as a JSON object with `timestamp`, `level`, `logger`, `message`, and
`request_id` fields.

**Request correlation.** `src/logging_utils.py` allocates an 8-character
hex UUID per pipeline invocation via a `ContextVar`. Every log line in
that request's lifetime carries `rid=<id>`. The contextvar is coroutine-
scoped, not thread-scoped, so it remains correct across async call sites.

**API cost logging.** `log_api_usage()` and `log_embed_usage()` emit a
structured log line after every Anthropic and OpenAI call:

```
api_usage | rid=a3f1b2c4 provider=anthropic call=answer in_tok=1842 out_tok=312 cost_usd=0.02223
```

These are estimates based on published pricing (2026-04). They are useful
for per-query cost visibility without any external billing integration.

**Health endpoint.** `GET /api/health` (`api/main.py:325`) returns:

```json
{"status": "ok", "chunks": 346, "uptime_s": 3721.4}
```

or `"status": "degraded"` if the Chroma collection is unavailable.
Docker's `HEALTHCHECK` polls this every 30 s; compose health checks do
the same.

**Frontend explainer.** The "Why this answer?" collapsible section
(`frontend/app.js:951`) surfaces `confidence_tier` and
`confidence_reasoning` from the pipeline response to the user — making
retrieval quality visible without requiring log access.

What is **not** instrumented: there is no Prometheus scrape endpoint, no
Grafana dashboard, no Sentry integration, no APM agent, and no log
aggregator. Logs are ephemeral: Docker's `json-file` driver retains up to
30 MB (3 × 10 MB files) and rolls after that.

---

## Post-Deploy Verification

Once a new image runs on the server, run the post-deploy checks described in
[`docs/operations/runbook.md`](../operations/runbook.md):

1. `curl -sf https://policy.gnsr.dev/health` → `{"status":"ok"}`
2. Sync API smoke check (academic probation question) → `type: answer`
3. Streaming smoke check → `suggestions: [<two strings>]`
4. `make e2e` → all 12 Playwright cases pass

The E2E suite is the most comprehensive post-deploy gate: it exercises the
browser, Cloudflare Tunnel, SSE streaming, and the frontend state machine
together, catching integration regressions that unit tests cannot see.

---

## Configuration

All runtime configuration passes through `.env`, loaded by compose via
`env_file: .env`. Variables from `.env.example`:

| Variable | Purpose |
|----------|---------|
| `ANTHROPIC_API_KEY` | Claude Sonnet 4 generation calls |
| `OPENAI_API_KEY` | `text-embedding-3-small` embeddings only |
| `CLOUDFLARE_TUNNEL_TOKEN` | Read by the separate cloudflared stack |
| `CORS_ORIGINS` | Comma-separated allowed origins (default: localhost) |
| `LOG_LEVEL` | Logging verbosity (`INFO` default) |
| `CHROMA_PERSIST_DIR` | Path to Chroma index (`index/chroma/` default) |

Secrets (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `CLOUDFLARE_TUNNEL_TOKEN`)
never enter the repository. `.dockerignore` explicitly excludes `.env`
and all `*.env.*` files to prevent accidental image inclusion.
`docker.yml` CI actively asserts that `.env` is absent from the built
image before any push.

Provider spend caps are configured at the Anthropic and OpenAI dashboards
and are the primary cost guardrail — the rate limiter in the app is a
request-frequency control, not a spending control.

---

## Reproducibility

The deploy is reproducible end-to-end:

```bash
git clone <repo>
cp .env.example .env   # fill in ANTHROPIC_API_KEY, OPENAI_API_KEY
docker compose up -d
```

The Chroma index is committed to the repository at `index/chroma/` and
baked into the image at build time. Any clone of the same commit produces
a container that serves the same 346 chunks with the same embedding
vectors, yielding the same retrieval results. RAGAS scores are
reproducible against the same query set.

This is a deliberate property: the index is treated as a build artifact,
not a runtime dependency. The tradeoff is that index updates require a
new image build and push. The benefit is that every deployed image tag is
fully auditable — reviewers can `docker pull` a specific SHA tag and
reproduce any query's retrieval behavior exactly.

---

## What this deployment buys

- **Cost-bounded.** Provider spend caps + a 30-req/60-s rate limiter
  (per IP) prevent runaway API spend from traffic bursts.
- **Origin hidden.** Cloudflare Tunnel masks the homelab IP; the origin
  is never directly reachable from the internet.
- **One-command local reproduction.** `docker compose up` is the entire
  local setup after filling in `.env`.
- **Deterministic retrieval.** The committed Chroma index means every
  image tag serves identical embeddings.
- **Automatic restart.** `restart: unless-stopped` brings the container
  back after an OOM kill or crash without manual intervention.
- **Validated images.** The `docker.yml` CI workflow asserts `.env`
  exclusion, non-root user, and `/api/health` liveness before any PR
  that touches the container definition is mergeable.

---

## What it doesn't buy — Deferred controls

This deployment is fit for a public course demo, not an SLO-bound
production service. The gaps are real and documented here.

**Single host, no HA.** Hardware failure means downtime. There is no
failover replica, no health-check-driven reroute, and no standby. For a
course project with a bounded demo window, this is acceptable. A
production version would require at minimum a second host and a load
balancer, or a managed container platform.

**No log aggregation.** Docker's `json-file` driver retains up to 30 MB.
Logs older than two or three rollovers are gone. There is no forwarding
to Loki, CloudWatch, or any other aggregator. Failures are detected by
user reports or by Docker's healthcheck — not by alerts.

**No alerting.** There is no PagerDuty integration, no uptime monitor,
and no on-call rotation. If the container crashes and `unless-stopped`
fails to restart it (e.g., repeated OOM), the service is down until
someone checks.

**No automated rollback.** Rolling back a bad deploy means putting an
earlier image back on the server by hand, by its commit SHA tag. There is
no previous-image retention strategy beyond GHCR's default.

**No staging environment.** Branch testing is the only pre-production
gate. Pull request CI (`golden-tests.yml`, `docker.yml`) is set up but
has not run in this repository yet, and there is no live staging URL
that mirrors production traffic.

**No traffic split or canary.** All traffic goes to `latest`. There is
no mechanism to route a percentage of requests to a new image before full
promotion.

**In-process rate limiter does not survive restart.** As noted in Chapter
10, the `SlowAPI` token bucket lives in memory and resets on container
restart. A restart under a traffic burst provides no rate protection
until the bucket refills.

Each of these would be revisited if the project moved from a course demo
to a sustained deployment. For now, they are known, documented, and
intentionally deferred.
