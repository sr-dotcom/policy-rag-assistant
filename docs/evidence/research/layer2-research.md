## Historical Note

This research document informed the Streamlit-to-FastAPI migration completed in v3.0.0. Retained for historical reference.

---

# Layer 2 Research: Frontend/Backend Production Transformation

**Team:** 2 engineers (Python-first), 3-week window  
**Baseline:** 150 tests passing, CI/CD running, v2.0.0 on main  
**Live at:** policy.gnsr.dev (homelab + Cloudflare Tunnel)  
**Goal:** Faculty/industry-grade demo at poster session

---

## 1. Hosting Decision

### Evaluation Matrix

| Option | Backend hosting | SSE support | Cold starts | Custom domain | Free tier reality | Verdict |
|--------|----------------|:-----------:|:-----------:|:-------------:|:-----------------:|:-------:|
| Homelab + Cloudflare Tunnel | ✅ Self-hosted | ✅ Full | None | ✅ policy.gnsr.dev | Zero cost, runs now | **⭐ KEEP** |
| Cloudflare Pages | Static only | N/A | None | ✅ | Unlimited bandwidth, free | **⭐ ADD for frontend** |
| Render free tier | 512MB RAM | ✅ | 50s cold start | ✅ | Spins down after inactivity — unusable | ❌ |
| Fly.io | Docker | ✅ | ~$4/month minimum | ✅ | $5 credit, then billed | ❌ Zero budget |
| Railway | No free tier | ✅ | N/A | ✅ | Free tier eliminated Aug 2023 | ❌ |
| Vercel | JS/edge only | ⚠️ serverless limits | Serverless | ✅ | Python serverless, 60s timeout, SSE unreliable | ❌ |

### Decision: **Hybrid — Homelab for backend, Cloudflare Pages for frontend**

**Reasoning:**

The homelab is already running. The Cloudflare Tunnel is already configured. The domain `policy.gnsr.dev` is already on Cloudflare's registrar. Adding a cloud backend would introduce cold starts, spending, and operational complexity — all for zero benefit since the homelab has no availability problems.

<cite index="34-3,34-4">Fly.io replaced their free tier with a $5 credit — you get a $5 free credit when you sign up.</cite> <cite index="34-49,34-50">As for Railway's free tier — there isn't one. Railway shut it down on August 1, 2023.</cite> <cite index="35-1,35-2">Render's free tier is severely limited. Free services spin down after inactivity, which means cold starts that frustrate users.</cite> These ruling facts eliminate the three most popular cloud options.

<cite index="22-1,22-2">Cloudflare Pages provides a free tier with unlimited bandwidth — no credit card required, never expires, commercial use allowed.</cite> Since we already own the domain and Cloudflare account, deploying the frontend to Cloudflare Pages adds zero cost and gives edge CDN delivery globally.

**Architecture:**
```
Cloudflare Pages  →  frontend (HTML/CSS/JS, built by CI)
                  ↓  fetch /api/* 
Cloudflare Tunnel →  homelab:8000 (FastAPI backend)
                  ↓  (Streamlit on :8501 stays available for internal use)
```

The Cloudflare Tunnel handles the routing split: `policy.gnsr.dev` serves the static frontend from Pages, `policy.gnsr.dev/api/*` proxies to the homelab FastAPI via the tunnel.

---

## 2. Frontend Stack Decision

### Evaluation

| Stack | Time-to-polished | Python dev curve | SSE | Mobile | Bundle | Deploy |
|-------|:-:|:-:|:-:|:-:|:-:|:-:|
| Next.js + Tailwind | 4–5w | Steep (React concepts) | Native EventSource | ✅ | ~200KB | Vercel-native, CF Pages OK |
| Svelte + Tailwind | 2–3w | Gentle (HTML-like) | Native EventSource | ✅ | ~40KB | CF Pages ✅ |
| **Plain HTML/CSS/JS** | **1–2w** | **Zero** | **Native EventSource** | **✅** | **<10KB** | **CF Pages, zero build step** |
| React + Vite | 3–4w | Moderate | Native EventSource | ✅ | ~150KB | CF Pages ✅ |

### Decision: **Plain HTML + CSS + vanilla JS — no build step**

**Reasoning:**

This is a 3-week window for a 2-person Python team building a single-view chat interface. The interface has exactly one screen. The primary technical challenge is SSE streaming, which the native browser `EventSource` API handles in 15 lines of vanilla JS — no framework needed.

Every framework adds: an npm install step, a build pipeline, a `node_modules` directory, framework-specific concepts to learn, and build errors to debug. None of those things make the UI better. The question is whether the UI *looks* like a framework was used — and with modern CSS (custom properties, grid, flexbox, `clamp()` for responsive typography), the answer is no.

**What modern CSS gives us without any framework:**
- CSS custom properties → UNC Charlotte brand tokens (green `#00703C`, gold `#B3A369`)
- CSS Grid/Flexbox → chat bubble layout, citation cards
- `@keyframes` → streaming cursor blink, message fade-in
- `clamp()` → responsive font sizes without breakpoints
- `:focus-visible` → accessible keyboard navigation
- `backdrop-filter` → frosted glass header effect

**What vanilla JS gives us:**
- `EventSource` API → SSE streaming, natively
- `fetch` API → POST requests with JSON body
- `DOMParser` → markdown rendering via `marked.js` (single CDN script, no npm)
- `IntersectionObserver` → auto-scroll to new messages
- `AbortController` → cancel in-flight SSE on new question

**What "no build step" means for deployment:**
- `git push` → GitHub Actions compiles nothing → Cloudflare Pages deploys HTML/CSS/JS directly
- Zero `package.json`, zero `node_modules`, zero build time
- Works offline for demo if wifi fails (serve from `python -m http.server`)

**Single external dependency:** `marked.js` (CDN) for Markdown → HTML rendering. The answers are Markdown; without a renderer, bold/italic/bullets show as raw asterisks. One `<script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js">` tag solves this with zero build tooling.

---

## 3. Chat Interface UX Research

### Reference analysis: ChatGPT, Perplexity, Claude.ai

**What separates professional from student-project:**

1. **Typography over decoration.** Professional UIs use 1–2 fonts max, clear hierarchy, and generous line-height (1.6–1.8). Student projects use too many font sizes and colors.

2. **Message bubbles or not.** Modern AI chat (Claude, ChatGPT) uses full-width answer blocks, not bubbly chat styling. The assistant message fills the content area; the user message is right-aligned and smaller. No speech bubbles.

3. **Citations are inline, not modal.** Perplexity's citation chips (small numbered superscripts `[1]` `[2]`) appear inline in the text. Clicking expands a source card below the paragraph. This is more scannable than a collapsible section at the bottom.

4. **Streaming is word-by-word with a blinking cursor.** Not character-by-character (too fast, jarring) and not sentence-by-sentence (too laggy). The cursor disappears when streaming completes.

5. **Follow-up chips are ephemeral.** They appear immediately after the answer fades in, then disappear when the user types. They're subtle — smaller text, outlined style, not filled buttons. Clicking one fills the input.

6. **Empty state shows value, not a blank box.** The landing page has: a clear title, a one-line description of scope, and 3–4 example question chips. No lorem ipsum, no empty chat history.

7. **Confidence signal is subtle.** A small dot or bar in the corner of the answer (green/amber/grey) indicates retrieval confidence. Not a badge that competes with the answer text.

8. **Input area is fixed at the bottom.** Full-width, rounded input, send button with icon. Keyboard shortcut `Enter` = send, `Shift+Enter` = newline. Auto-resize as user types.

9. **Mobile:** The sidebar collapses. The input is reachable above the mobile keyboard. Font sizes are `clamp()` based — no separate mobile CSS.

### Citation Design Decision for Policy Q&A

For academic policy, citations are the credibility signal. Design:

```
[Answer text about academic probation policy...]

  ┌──────────────────────────────────────────────────┐
  │ 📄 Sources                                    ▾  │
  │   1. Grading Policy — Academic Standing          │
  │      "Students on academic probation must..."    │
  │      → provost.charlotte.edu (link)              │
  └──────────────────────────────────────────────────┘
  
  [↑ Was this helpful?]  👍  👎
  
  ──────────────────────────────
  Related questions:
  [What GPA removes probation?]  [What is suspension?]
```

The sources expander is **open by default on the first answer**, closed thereafter. Source text snippet is visible without clicking through. Official URL is a direct link.

### Layout Design

```
┌─────────────────────────────────────────────────────────────┐
│  🏛 UNC Charlotte Policy Assistant           [Official ▾]   │
│  Evidence-grounded answers · 15 official policy sources      │
├─────────────────────────────────────────────────────────────┤
│  [message history — scrollable]                             │
│                                                             │
│  USER:                                                      │
│  What is the grade replacement limit?          ──────────── │
│                                                             │
│  ASSISTANT:                             ● High confidence   │
│  Grade replacement allows undergraduates to...              │
│  [streaming cursor _]                                       │
│                                                             │
│  ▾ Sources (2)                                              │
│    1. Grade Replacement Policy — Eligibility                │
│       "Students may replace up to 4 courses..."             │
│       → registrar.charlotte.edu                             │
│                                                             │
│  👍  👎  Was this helpful?                                  │
│                                                             │
│  Follow-up:  [What courses are excluded?]  [Grade impact?]  │
│                                                             │
├─────────────────────────────────────────────────────────────┤
│  Ask about UNC Charlotte academic policies...    [↑ Send]   │
│  ⚠️ Course project — verify with official sources            │
└─────────────────────────────────────────────────────────────┘
```

---

## 4. FastAPI Backend Architecture

### Route Map

```
POST   /api/query          → sync answer (fallback, eval use)
POST   /api/query/stream   → SSE streaming (primary UI path)
POST   /api/upload         → PDF upload, returns session_id
POST   /api/feedback       → {session_id, request_id, signal}
GET    /api/health         → {status, index_chunks, uptime_s}
GET    /api/analytics      → {total_queries, feedback_summary} (last 7d)
```

### SSE Streaming Architecture

`PolicyAgent.stream()` is a synchronous Python generator. FastAPI is async. Bridge pattern using `asyncio.Queue`:

```python
@app.post("/api/query/stream")
async def query_stream(body: QueryRequest):
    async def event_stream():
        q: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_event_loop()

        def _run_sync():
            try:
                for chunk in agent.stream(
                    body.question,
                    conversation_history=body.conversation_history,
                    mode=body.mode,
                    ...
                ):
                    loop.call_soon_threadsafe(q.put_nowait, chunk)
            finally:
                loop.call_soon_threadsafe(q.put_nowait, None)  # sentinel

        thread = threading.Thread(target=_run_sync, daemon=True)
        thread.start()

        while True:
            chunk = await q.get()
            if chunk is None:
                break
            yield f"data: {json.dumps(chunk)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disable nginx buffering
        }
    )
```

### Session Management (Client-Side History)

No server-side session store needed. The frontend accumulates `conversation_history` in JS state and sends it with each request. The existing pipeline handles it — `HISTORY_TOOL_SELECTION=10` bounds the size. At 500 chars/message max, that's ~5KB per request body — trivial.

```python
class QueryRequest(BaseModel):
    question: str = Field(max_length=500)
    mode: str = Field(default="official", pattern="^(official|upload)$")
    conversation_history: list[dict] = Field(default=[], max_length=20)
    upload_session_id: str | None = None
```

### Upload Session Management

PDF uploads need persistence for the session. Since the frontend is stateless and Streamlit's `st.session_state` is gone:

- On `POST /api/upload`: validate, chunk, embed, store in-memory Chroma collection keyed by `upload_session_id = uuid4()[:8]`
- Return `{upload_session_id, page_count, chunk_count}`
- Frontend sends `upload_session_id` with subsequent queries
- Server holds a `dict[str, chromadb.Collection]` capped at 20 sessions (LRU eviction)
- Sessions expire after 30 minutes of inactivity

```python
_upload_sessions: dict[str, dict] = {}  # {session_id: {collection, filename, expires_at}}
_MAX_SESSIONS = 20
```

### Rate Limiting

Simple IP-based sliding window in middleware:
```python
_ip_windows: dict[str, list[float]] = defaultdict(list)

async def rate_limit_middleware(request, call_next):
    ip = request.client.host
    now = time.time()
    window = [t for t in _ip_windows[ip] if now - t < 60]
    if len(window) >= 30:  # 30 req/min per IP
        return JSONResponse({"error": "rate limit exceeded"}, status_code=429)
    _ip_windows[ip] = window + [now]
    return await call_next(request)
```

### CORS Configuration

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://policy.gnsr.dev"],  # CF Pages domain
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
```

During development: add `http://localhost:3000` and `http://localhost:8080` to `allow_origins`.

### Error Responses

Consistent shape:
```json
{"error": "message", "error_code": "rate_limited|validation_error|service_unavailable|not_found"}
```

HTTP status codes: 400 (validation), 413 (file too large), 429 (rate limit), 503 (API unavailable).

---

## 5. Deployment Architecture

### New docker-compose.yml

```yaml
services:
  # Cloudflare Tunnel — routes policy.gnsr.dev to backend:8000
  cloudflared:
    image: cloudflare/cloudflared:latest
    restart: unless-stopped
    command: tunnel --no-autoupdate run --token ${CLOUDFLARE_TUNNEL_TOKEN}
    network_mode: host

  # FastAPI backend — primary production API
  api:
    build: .
    image: policy-api:latest
    restart: unless-stopped
    ports: ["8000:8000"]
    env_file: .env
    volumes:
      - chroma_data:/app/index
      - logs:/app/logs
    command: uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 2

  # Streamlit — kept for internal debugging and eval scripts
  # NOT exposed via Cloudflare Tunnel in production
  streamlit:
    build: .
    image: policy-api:latest
    restart: unless-stopped
    ports: ["8501:8501"]
    env_file: .env
    volumes:
      - chroma_data:/app/index
      - logs:/app/logs
    command: streamlit run app.py --server.port=8501 --server.headless=true --server.address=0.0.0.0 --browser.gatherUsageStats=false

volumes:
  chroma_data:
  logs:
```

### Cloudflare Tunnel Routing

The tunnel currently routes all traffic from `policy.gnsr.dev` → homelab `:8501` (Streamlit).

New routing (configured in `cloudflared` config via Cloudflare dashboard):
- `policy.gnsr.dev/*` → Cloudflare Pages (static frontend)
- `policy.gnsr.dev/api/*` → homelab:8000 (FastAPI)

Or alternatively, FastAPI serves the static files directly at `/` (simpler, no Pages needed for MVP):
- `policy.gnsr.dev/*` → homelab:8000 (FastAPI serves static `frontend/` dir at `/`, and API at `/api/*`)

**Recommended for MVP:** FastAPI serves the static frontend. One tunnel entry, one service. Add Cloudflare Pages later for CDN performance.

### Zero-Downtime Cutover

1. Deploy FastAPI on `:8000` alongside Streamlit on `:8501` (both running)
2. Test FastAPI via direct access: `http://homelab:8000`
3. Update Cloudflare Tunnel to route to `:8000`
4. Keep Streamlit running on `:8501` for 2 weeks (internal access)
5. Run M5 golden tests against the new API endpoint
6. Decommission Streamlit container after 2-week stability window

**Rollback:** Revert Cloudflare Tunnel route from `:8000` back to `:8501` — 30-second operation in Cloudflare dashboard. No code change needed.

---

## 6. What Makes This Look Like a Product

The five things that convert "Streamlit demo" to "product people respect":

1. **Custom domain with HTTPS.** Already done (`policy.gnsr.dev`). Zero change.
2. **No Streamlit watermark or sidebar hamburger.** The new UI has no inherited framework chrome.
3. **Streaming that feels instant.** Word-by-word output with a cursor. Users feel the system working.
4. **Citations that are clickable links.** Not just text. Each source links directly to the official policy page.
5. **Mobile works.** Stacking layout, thumb-reachable input. 60% of people at a poster session will look at it on their phone.

---

## Decisions Summary

| Decision | Choice | Reasoning |
|----------|--------|-----------|
| Backend hosting | Homelab (keep) | Already running, zero cost, no cold starts |
| Frontend hosting | FastAPI serves static files (MVP), Cloudflare Pages later | Simplest path — one service, no build pipeline needed |
| Frontend framework | Plain HTML + CSS + Vanilla JS | Zero learning curve, no build step, full control |
| Markdown rendering | marked.js (CDN) | One script tag, no npm, production-quality output |
| SSE bridge | asyncio.Queue + threading | Correct pattern for sync generator → async endpoint |
| Session management | Client-side history | Stateless backend, no Redis needed |
| Upload sessions | In-memory dict (capped at 20) | Adequate for poster session traffic |
| Cutover strategy | Both services run in parallel | Risk-free, instant rollback |
