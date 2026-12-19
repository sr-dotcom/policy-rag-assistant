# Deployment Runbook — UNC Charlotte Academic Policy Assistant

**Last updated:** April 2026  
**Stack:** FastAPI + Vanilla JS + Chroma + Cloudflare Tunnel  
**Live URL:** https://policy.gnsr.dev

> **Update, December 2026:** this page describes the first deployment, on a home server. The live app now runs on an Oracle Ampere A1 server (arm64). See the [runbook](operations/runbook.md) for how new images are built.

---

## Production Architecture

```
Internet
  └─► policy.gnsr.dev (DNS → Cloudflare Tunnel)
        └─ /  → homelab:8000  (FastAPI — policy-api container)
               ├─ /api/*     → API routes
               └─ /          → Static frontend (frontend/)
```

| Service | Container | Port | Exposure |
|---------|-----------|------|----------|
| FastAPI + Static UI | `policy-api` | 8000 | Public via Cloudflare Tunnel |
| Cloudflare tunnel | `cloudflared` | — | Routes all traffic to port 8000 |

Shared named volumes:
- `chroma_data` → `/app/index` (vector index, read-write by the API container)
- `logs` → `/app/logs` (structured JSON access logs)

---

## Day-to-Day Operations

### Start all services
```bash
docker compose up -d
```

### Check service health
```bash
# API health endpoint
curl http://localhost:8000/api/health

# All container statuses
docker compose ps
```

### View logs
```bash
# Follow all services
docker compose logs -f

# API only
docker compose logs -f policy-api

# Tunnel only
docker compose logs -f cloudflared
```

### Stop all services
```bash
docker compose down
```

---

## Re-ingest After Corpus Changes

When source documents in `data/sources/` or `data/source_registry.csv` change:

```bash
docker exec policy-api python -m src.ingest
```

Expected output: `Loaded N documents total` followed by `Chroma collection ready`.

> **Note:** Re-ingestion rebuilds the vector index in-place inside the `chroma_data` volume. The API container will use the updated index immediately (no restart needed).

---

## Rollback Procedure

If the API container is unhealthy, restart it:

```bash
docker compose restart policy-api
docker compose logs policy-api | tail -20
```

For a full redeploy (e.g., after a bad image push):

```bash
docker compose down
docker compose pull   # if using a registry
docker compose up -d
```

If the tunnel is the issue, restart `cloudflared` independently:

```bash
docker compose restart cloudflared
```

No DNS TTL wait required — Cloudflare Tunnel reconnects within seconds.

---

## Secrets Management

All secrets live in `.env` at the project root (gitignored — never commit).

| Variable | Purpose |
|----------|---------|
| `ANTHROPIC_API_KEY` | Claude API key for answer generation |
| `OPENAI_API_KEY` | OpenAI key for text-embedding-3-small |
| `CLOUDFLARE_TUNNEL_TOKEN` | Authenticates the `cloudflared` container to your tunnel |
| `CORS_ORIGINS` | Allowed CORS origins (set to `https://policy.gnsr.dev` in prod) |

Bootstrap from the template:
```bash
cp .env.example .env
# Edit .env and fill in real values
```

To verify `.env` is NOT baked into a Docker image:
```bash
docker run --rm policy-api:latest ls /app/.env 2>&1 | grep -q "No such file" && echo "OK — .env absent from image"
```

---

## Cloudflare Tunnel Configuration Reference

Configuration file: `cloudflared-config.yml` (used when running `cloudflared` outside Docker).

Docker Compose deployment uses the `CLOUDFLARE_TUNNEL_TOKEN` env var instead — the config file is informational only in that mode.

Key routing rule: all traffic for `policy.gnsr.dev` → `localhost:8000`. FastAPI serves both the API (`/api/*`) and the static frontend (`/`).

**SSE streaming note:** FastAPI sets `X-Accel-Buffering: no` on all SSE responses. Cloudflare respects this header and does not buffer chunked responses. No additional tunnel configuration is required.

---

## CI / CD Reference

| Workflow | Trigger | What it checks |
|----------|---------|----------------|
| `.github/workflows/ci.yml` | Push / PR | Unit tests (pytest), ruff lint, API import smoke test |
| `.github/workflows/docker.yml` | Dockerfile changes | `docker build`, `/api/health` polling, `.env` absence |
| `.github/workflows/golden-tests.yml` | PRs changing `src/`, `prompts/` or the source registry | 28 golden pipeline tests (not run in this repository yet) |

Run tests locally before pushing:
```bash
python -m pytest tests/ -q --no-header
```

Expected baseline: **374 passed, 2 skipped** on a fresh clone (December 2026).

---

## Troubleshooting

### API returns 500 on first request after restart
The Chroma index may not have finished loading. Wait 5–10 seconds and retry. Check logs:
```bash
docker compose logs policy-api | tail -20
```

### SSE tokens arrive all at once (buffering)
Verify the response header is present:
```bash
curl -I -X POST http://localhost:8000/api/query/stream \
  -H 'Content-Type: application/json' \
  -d '{"question":"test"}' 2>&1 | grep -i buffering
# Expected: x-accel-buffering: no
```

If header is missing, check `api/main.py` `StreamingResponse` headers dict.

### Cloudflare tunnel disconnects
```bash
docker compose restart cloudflared
docker compose logs cloudflared | tail -20
```

Verify `CLOUDFLARE_TUNNEL_TOKEN` is correct and the tunnel is active in the Cloudflare dashboard.

### Re-ingest fails with permission error
The `chroma_data` volume may have files owned by a different UID. Fix:
```bash
docker compose down
docker volume rm <project>_chroma_data
docker compose up -d
docker exec policy-api python -m src.ingest
```
