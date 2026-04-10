# Milestone: v4.0.0 — Portfolio-Grade Product Evolution

## What This Project Is

The UNC Charlotte Academic Policy Assistant is a citation-first RAG Q&A system that answers natural language questions about university academic policies with inline source citations. It is live at policy.gnsr.dev.

**Current state (v3.1.3):** Multi-agent architecture (PolicyAgent orchestrates ScopeAgent + RetrievalAgent + AnswerAgent), 21 policy documents, 346 chunks in ChromaDB, hybrid retrieval (dense + BM25 + RRF), SSE streaming, FastAPI backend + vanilla HTML/CSS/JS frontend, Docker + Cloudflare Tunnel deployment. 282 tests passing, 4 CI workflows, 28 consecutive green runs.

## Why This Milestone

The backend is strong. Evaluation is honest. But the product looks like every other RAG chatbot on GitHub: text box, answer, sources. A hiring manager gives a portfolio 30 seconds. This milestone transforms the system from "course project that works" into "product that ships" — with differentiated UX features that make the engineering depth visible.

This is also the final submission (M13 + M14 + M15 milestone documents are due by April 28).

## Vision

When complete, a user visits policy.gnsr.dev and experiences an intelligent policy assistant, not a chatbot. The interface guides them, the answers cite precisely, the confidence is transparent, and the experience works on desktop and mobile in light and dark mode.

## Features to Build

### Tier 1: Citation & Typography Foundation

**1. Superscript Citations**
Replace the current bracket citation format with numbered superscript citations inline in the answer text (like Wikipedia). Each superscript is clickable. Hovering shows a card with the source document title and relevant excerpt. This requires changes across all three layers: prompt engineering (AI/ML), pipeline citation indexing (Architect), SSE response shape (Architect), frontend renderer + hover cards (UI/FE).

**2. Answer Typography Polish**
Base font size 16px for answer text. Proper spacing for h2/h3 headings within answers. Line height 1.6 for readability. Clean visual hierarchy.

**3. Confidence as Left Border Color**
Replace the current expandable confidence panel with a simple colored left border on the answer card. Green = high confidence, amber = medium, red = low. Instant visual signal, zero interaction required. Kill the expand panel entirely.

**4. Source Card Cap**
Limit visible source cards to 3 by default. Add an "Show all N sources" expander if more exist. Prevents source overload on complex multi-document answers.

### Tier 2: Landing & Navigation

**5. Landing Page Redesign**
Replace the blank-textbox landing with a hero search bar, descriptive tagline, and suggestion pills showing example questions. The suggestion pills are organized by policy category. The landing page communicates what the system can do before the user types anything.

**6. Instant Answer Preview (Typeahead)**
As the user types in the search bar, show a dropdown of matching pre-mapped queries (30-40 entries in a static JSON map). Selecting one auto-submits. This gives users a sense of the system's coverage and reduces cold-start friction.

**7. My Situation Toggle**
A toggle (undergraduate / graduate) that filters retrieval via the existing `applies_to` metadata on chunks. When active, topic suggestion pills update to audience-relevant topics, and answers are prefixed with audience context ("For undergraduate students:"). Uses the existing metadata infrastructure — no new backend data required.

### Tier 3: Intelligence Features

**8. Smart Context Bar**
After each answer, show a context bar with curated next-step suggestions based on the policy type of the retrieved documents. Not generic "ask another question" — specific pathway-aware suggestions like "You asked about withdrawal. Related: Grade replacement policy, Tuition refund schedule, Academic standing impact."

**9. Cross-Policy Alert**
When an answer draws from chunks spanning 2+ distinct policy documents, show a subtle banner: "This answer references multiple policies: [Policy A], [Policy B]." Signals complexity and builds trust through transparency.

**10. Visual Source Timeline**
For multi-step policy processes (e.g., "How do I withdraw from a class?"), detect the sequential nature of the answer and render a visual step-by-step timeline instead of plain text. Step indicator component with numbered stages.

**11. Policy Checklist**
For requirement-based answers (e.g., "What do I need to graduate?"), detect the list/requirement nature and render interactive checkboxes. Users can check off items they've completed. State is session-local, not persisted.

**12. Redirect Cards for OOS**
When a question is out of scope, don't just say "I can't help." Show a redirect card with the specific office, phone number, email, or website where the student should go. Pre-mapped for common OOS categories (financial aid, housing, IT help, counseling).

### Tier 4: Polish & Accessibility

**13. Dark Mode**
Full dark theme using CSS variables. Toggle in the header with localStorage persistence. Every component audited in both themes. No hardcoded colors anywhere.

**14. Micro-interactions**
Subtle animations that make the interface feel alive: source chip click flash, suggestion chip shrink-fade on selection, avatar pulse during streaming, card stagger fade-in on load, skeleton shimmer gradient during streaming placeholder.

**15. Streaming Skeleton**
While the answer streams, show an animated skeleton placeholder that fills in as tokens arrive. Replaces the current blank-then-text pattern.

**16. Mobile-First Layout**
Every component responsive at 375px minimum viewport. Touch-friendly tap targets (44px minimum). Answer cards, source cards, suggestion chips all reflow properly on mobile.

**17. Print/Export**
Copy-answer button (copies markdown with citations). Print stylesheet that formats citations as footnotes. Clean clipboard format for pasting into documents.

**18. Favicon + OG Meta Tags**
Proper favicon (UNC Charlotte themed). Open Graph meta tags for link previews when sharing policy.gnsr.dev.

## Milestone Documents Required

These are course deliverables that must be produced as part of this milestone:

**M13 — Deployment Documentation:** How the system is deployed (Docker + Cloudflare Tunnel on self-hosted homelab), the live URL, monitoring approach, deployment runbook. This is documentation, not new code.

**M14 — Cost Analysis:** Per-query cost breakdown from real observability logs. Projected monthly cost at 100/1,000/10,000 active users. Token usage analysis by pipeline stage. This requires extracting data from actual API logs and computing real costs.

**M15 — Final Report:** Complete project report covering architecture, evaluation results (RAGAS before/after if metrics change), feature inventory with screenshots, limitations and future roadmap, cost analysis integration. This is the capstone document.

## Architecture Constraints

- **Frontend is three files only:** `frontend/app.js`, `frontend/style.css`, `frontend/index.html`. Do not create new JS/CSS files. Everything in these three.
- **CSS variables only:** No hardcoded hex colors. All colors through `var(--name)` from `:root`.
- **SSE contract is sacred:** Event format is `data: {JSON}\n\n`. Event types: `token`, `sources`, `done`, `error`. Do not change the contract without updating both `api/main.py` and `frontend/app.js`.
- **Three pipeline code paths exist:** `run_pipeline()`, `run_pipeline_streaming()`, `PolicyAgent.run()`. Any prompt or retrieval change must work across all three.
- **282 tests must pass** before any commit. If a change breaks tests, fix the change, not the tests.
- **No AI tool names** in committed code or comments.
- **Constants in `src/constants.py`** — import, never hardcode.

## Key Files

| File | Purpose | Lines |
|------|---------|-------|
| `api/main.py` | FastAPI app, SSE streaming, all routes | 793 |
| `frontend/app.js` | All frontend JavaScript | 1156 |
| `frontend/style.css` | All styles | 1199 |
| `frontend/index.html` | HTML structure | — |
| `src/answer_pipeline.py` | Core RAG pipeline, citation logic | 877 |
| `src/pipeline_helpers.py` | Pipeline utilities, confidence | 552 |
| `src/agent.py` | PolicyAgent orchestrator | 439 |
| `src/retrieval.py` | Hybrid retrieval (dense+BM25+RRF) | 330 |
| `src/constants.py` | All system constants | 247 |
| `prompts/system_policy.txt` | LLM system prompt | — |

## Evaluation Baseline (v3.1.3)

These are the current scores. They must not regress.

| Metric | Score |
|--------|-------|
| RAGAS faithfulness | 0.6938 |
| RAGAS context precision | 0.7536 |
| RAGAS recall@4 | 0.962 |
| Golden tests | 24/24 |
| OOS rejection | 10/10 |
| Security tests | 9/9 |
| Unit tests | 282 passing |

## Success Criteria

1. All 18 features functional and visually polished
2. Dark mode works across every component
3. Mobile layout correct at 375px viewport
4. Superscript citations render correctly with hover cards
5. All 282+ existing tests still pass
6. No RAGAS score regression (faithfulness >= 0.69, context precision >= 0.75)
7. M13, M14, M15 documents complete and submission-ready
8. Live deployment at policy.gnsr.dev updated with all features
9. Repository tagged v4.0.0

## What Is NOT In Scope

- GPA calculator
- Analytics dashboard
- Policy comparison view
- Query autocomplete with semantic search
- Share/export to PDF
- Multi-university generalization
- Refactoring the three pipeline code paths into one (tech debt, post-ship)
- Fixing BM25 audience filtering (documented limitation, post-ship)

These are documented as future roadmap items in the M15 report.

## Risk

The single biggest risk is superscript citations. It touches all three layers (prompt, pipeline, frontend) and changes the SSE response shape. If citations break, the core product breaks. Build and verify this first before anything else.

Second risk: dark mode across every component. CSS variable audit must be exhaustive. One hardcoded color breaks the theme.

## Definition of Done

The milestone is complete when a person visits policy.gnsr.dev on their phone in dark mode, asks "How do I withdraw from a class as a graduate student?", sees a streamed answer with superscript citations, hovers a citation to see the source excerpt, toggles to undergraduate mode and sees the answer adapt, copies the answer with citations formatted as footnotes, and the whole experience feels like a product — not a homework assignment.
