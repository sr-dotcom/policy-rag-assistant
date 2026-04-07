# Deployment Runbook — UNC Charlotte Academic Policy Assistant

**Last updated:** April 2026  
**Stack:** FastAPI + Streamlit + Chroma + Cloudflare Tunnel  
**Live URL:** https://policy.gnsr.dev

---

## Production Architecture

```
Internet
  └─► policy.gnsr.dev (DNS → Cloudflare Tunnel)
        ├─ /api/*  → homelab:8000  (FastAPI — policy-api container)
        └─ /       → homelab:8501  (Streamlit — policy-assistant container)
```

| Service | Container | Port | Exposure |
|---------|-----------|------|----------|
| FastAPI API | `policy-api` | 8000 | Public via Cloudflare Tunnel |
| Streamlit UI | `policy-assistant` | 8501 | Internal / fallback only |
| Cloudflare tunnel | `cloudflared` | — | Routes by path prefix |

Shared named volumes:
- `chroma_data` → `/app/index` (vector index, read-write by both services)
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

> **Note:** Re-ingestion rebuilds the vector index in-place inside the `chroma_data` volume. Both the API and Streamlit containers will use the updated index immediately (no restart needed).

---

## Rollback to Streamlit UI (< 60 seconds)

Use this when the FastAPI service is unhealthy and you need to restore public access immediately.

**No container restart or SSH access required — only a Cloudflare dashboard change:**

1. Log in to [Cloudflare Zero Trust dashboard](https://one.cloudflare.com)
2. Navigate to **Networks → Tunnels**
3. Click **Edit** on the `policy.gnsr.dev` tunnel
4. In the **Public Hostname** tab, find the ingress rule for path `/api/.*` pointing to `localhost:8000`
5. Change the target to `localhost:8501` (or delete the `/api/.*` rule entirely so all traffic falls through to the Streamlit catch-all at `localhost:8501`)
6. Click **Save tunnel**

Traffic routes to Streamlit within seconds. No DNS TTL wait. No container restart needed.

**To restore FastAPI routing** once the issue is resolved: reverse step 5 — set `/api/.*` back to `localhost:8000`.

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

## Streamlit Decommission Plan

Streamlit remains active as a hot-standby fallback and for internal demos.

| Milestone | Action |
|-----------|--------|
| Poster session (Spring 2026) | Keep both services running |
| +2 weeks post-poster | Evaluate API stability; decision point |
| Stability confirmed | Remove `policy-assistant` service from `docker-compose.yml` and `Dockerfile` from repo |
| Optional final step | Remove `app.py` and Streamlit dependencies from `requirements.txt` |

> Do **not** remove Streamlit before the poster session. It is the fallback if the API has issues during the demo.

---

## Cloudflare Tunnel Configuration Reference

Configuration file: `cloudflared-config.yml` (used when running `cloudflared` outside Docker).

Docker Compose deployment uses the `CLOUDFLARE_TUNNEL_TOKEN` env var instead — the config file is informational only in that mode.

Key routing rules (order matters — first match wins):
1. `policy.gnsr.dev` + path `/api/.*` → `localhost:8000`
2. `policy.gnsr.dev` (all other paths) → `localhost:8501`
3. Catch-all → HTTP 404

**SSE streaming note:** FastAPI sets `X-Accel-Buffering: no` on all SSE responses. Cloudflare respects this header and does not buffer chunked responses. No additional tunnel configuration is required.

---

## CI / CD Reference

| Workflow | Trigger | What it checks |
|----------|---------|----------------|
| `.github/workflows/ci.yml` | Push / PR | Unit tests (pytest), ruff lint, API import smoke test |
| `.github/workflows/docker.yml` | Dockerfile changes | `docker build` for both images, `/api/health` polling, `.env` absence |

Run tests locally before pushing:
```bash
python -m pytest tests/ -q --no-header
```

Expected baseline: **177 passed** (as of April 2026).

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
