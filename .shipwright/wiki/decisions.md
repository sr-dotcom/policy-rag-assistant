---
title: Architecture Decision Records
updated: 2026-04-11
---

# Decisions

## ADR-001: Install ShipWright, archive GSD-1
**Context:** GSD-1 state was frozen at 2026-02-26 describing a Streamlit app. The project migrated to FastAPI weeks ago. All GSD planning files were stale and misleading.
**Decision:** Archive .planning/ to .archive/gsd-v1.7/. Install ShipWright as replacement orchestration.
**Consequence:** Lose GSD-1 milestone history from active context. Preserved in archive for reference.

## ADR-002: Rewrite CLAUDE.md from scratch
**Context:** Existing CLAUDE.md was 123 lines, >50% referencing deleted Streamlit code (app.py, st.session_state, streamlit run). Every Claude Code session was building on wrong context.
**Decision:** Delete and rewrite with accurate FastAPI-era description.
**Consequence:** Claude Code sessions now have correct project understanding from first message.

## ADR-003: Keep eval runners as copy-paste islands (for now)
**Context:** 9 eval runners share duplicated patterns. CLAUDE.md previously forbade cross-importing. This is tech debt but not blocking.
**Decision:** Accept duplication for now. Refactor into shared eval utilities in a future task.
**Consequence:** Fixing citation regex still requires touching all 9 files. Acceptable until eval framework stabilizes.
