# ── Stage 1: builder — install all Python deps (including dev/eval) ──────────
FROM python:3.12-slim AS builder
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── Stage 2: production — runtime only, no dev tools baked in ────────────────
FROM python:3.12-slim
WORKDIR /app

# System tools needed at runtime (curl for healthcheck)
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder stage
COPY --from=builder /install /usr/local

# Copy only the application code needed to run the FastAPI backend
COPY src/ src/
COPY api/ api/
COPY frontend/ frontend/
COPY prompts/ prompts/
COPY data/ data/

# Bake the Chroma index into the image so every deploy serves the same
# corpus — avoids re-embedding at startup and keeps deploys deterministic.
COPY index/chroma/ /app/index/chroma/

# Non-root user for security
RUN useradd -m -u 1000 appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
  CMD curl -f http://localhost:8000/api/health || exit 1

ENTRYPOINT ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--access-log"]
