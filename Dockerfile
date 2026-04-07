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

# Copy only the application code needed to run Streamlit
COPY app.py .
COPY src/ src/
COPY prompts/ prompts/
COPY data/ data/
COPY static/ static/
COPY .env.example .

# Non-root user for security
RUN useradd -m -u 1000 appuser && chown -R appuser /app
USER appuser

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
  CMD curl -f http://localhost:8501/_stcore/health || exit 1

ENTRYPOINT ["streamlit", "run", "app.py", \
  "--server.port=8501", \
  "--server.headless=true", \
  "--server.address=0.0.0.0", \
  "--browser.gatherUsageStats=false"]
