# Deployment Runbook — UNC Charlotte Academic Policy Assistant

**Last updated:** December 2026  
**Stack:** FastAPI + Vanilla JS + Chroma in one Docker container  
**Live URL:** https://policy.gnsr.dev

---

## What Runs

`docker-compose.yml` starts one container:

| Service | Image | Port | What it serves |
|---------|-------|------|----------------|
| `policy-assistant` | `ghcr.io/sr-dotcom/policy-rag-assistant:latest` | 8000 | API routes (`/api/*`) and the static frontend (`/`) |

- **Image:** GitHub Actions builds it for amd64 and arm64 on every push to `main` (`.github/workflows/multiarch.yml`).
- **Corpus and Chroma index:** both are part of the image. There are no volumes.
- **Feedback votes:** the app writes them to `logs/feedback.jsonl` inside the container. They are lost when the container is replaced.
- **Cloudflare Tunnel:** not part of this Compose file.

The live app runs on an Oracle Ampere A1 server (arm64), behind Cloudflare. A push to `main` does not update it, and the steps to update that server are not written down in this repository yet. The commands on this page are for any machine that runs this Compose file.

---

## Day-to-Day Operations

### Start the app
Create `.env` first, see [Secrets Management](#secrets-management).
```bash
docker compose up -d
```

### Check its health
```bash
curl http://localhost:8000/api/health
docker compose ps
```

### View logs
```bash
docker compose logs -f
```

### Stop the app
```bash
docker compose down
```

---

## Update the Corpus

The index is part of the image, so a change in `data/sources/` or `data/source_registry.csv` needs a new image:

1. Rebuild the index on your computer. This needs `OPENAI_API_KEY`:
   ```bash
   python -m src.ingest
   ```
   The log ends with `Ingestion pipeline complete` and the number of chunks.
2. Commit the changed sources together with `index/chroma/`, `data/chunks_metadata_build.json` and `data/chunks_text_cache.json`. The keyword search reads the two JSON files.
3. Merge to `main`. GitHub Actions builds the new image.
4. Get the new image:
   ```bash
   docker compose pull
   docker compose up -d
   ```

---

## Rollback Procedure

If the container is unhealthy, look at the logs and restart it:

```bash
docker compose logs --tail 20
docker compose restart
```

To go back to an earlier version, replace `latest` in `docker-compose.yml` with the full SHA of an earlier commit on `main`. Each push to `main` publishes an image under the SHA of its last commit, since December 2026. Then run:

```bash
docker compose pull
docker compose up -d
```

---

## Secrets Management

All secrets live in `.env` at the project root (gitignored — never commit).

| Variable | Purpose |
|----------|---------|
| `ANTHROPIC_API_KEY` | Claude API key for answer generation |
| `OPENAI_API_KEY` | OpenAI key for text-embedding-3-small |
| `CLOUDFLARE_TUNNEL_TOKEN` | Read by a separate `cloudflared`, not by this Compose file |
| `CORS_ORIGINS` | Allowed CORS origins (set to `https://policy.gnsr.dev` in prod) |

Bootstrap from the template:
```bash
cp .env.example .env
# Edit .env and fill in real values
```

To verify `.env` is NOT baked into the image:
```bash
docker run --rm --entrypoint ls ghcr.io/sr-dotcom/policy-rag-assistant:latest /app/.env
# Expected: No such file or directory
```

---

## Cloudflare Tunnel Configuration Reference

`cloudflared-config.yml` is a reference for running `cloudflared` next to the container. `docker-compose.yml` does not start `cloudflared`.

Key routing rule: all traffic for `policy.gnsr.dev` → `localhost:8000`. FastAPI serves both the API (`/api/*`) and the static frontend (`/`).

**SSE streaming note:** FastAPI sets `X-Accel-Buffering: no` on all SSE responses. Cloudflare respects this header and does not buffer chunked responses. No additional tunnel configuration is required.

---

## CI / CD Reference

The workflows are listed in [architecture.md](architecture.md#cicd).

Run tests locally before pushing:
```bash
python -m pytest tests/ -q --no-header
```

Expected: all tests pass and 2 are skipped (3 on Windows and Mac) on a fresh clone.

---

## Troubleshooting

### `/api/health` returns `degraded`
The app could not open the Chroma index. The start-up lines in the log say why:
```bash
docker compose logs | grep startup
```

### SSE tokens arrive all at once (buffering)
Verify the response header is present:
```bash
curl -s -D - -o /dev/null http://localhost:8000/api/query/stream \
  -H 'Content-Type: application/json' \
  -d '{"question":"test"}' | grep -i buffering
# Expected: x-accel-buffering: no
```

If header is missing, check `api/main.py` `StreamingResponse` headers dict.

### Cloudflare tunnel disconnects
The tunnel runs outside this Compose file. Check `cloudflared` where it runs. Check in the Cloudflare dashboard that the tunnel is active and that `CLOUDFLARE_TUNNEL_TOKEN` is correct.
