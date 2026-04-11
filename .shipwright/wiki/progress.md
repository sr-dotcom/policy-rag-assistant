---
title: Progress Log
updated: 2026-04-11
---

# Progress Log

## 2026-04-11 — ShipWright Installation
- Archived stale GSD-1 state (.planning/ frozen since 2026-02-26)
- Rewrote CLAUDE.md from scratch (was 50% wrong, referenced deleted Streamlit code)
- Cleaned root-level planning debris
- Fixed test suite: root cause was 48,789 WSL2 Zone.Identifier files in .venv/ corrupting jsonschema_specifications — deleted them, 282/282 tests now collect
- Created .shipwright/ directory structure
- Wrote initial wiki pages (project-brief, architecture, active-context, progress, decisions)
- Installed ShipWright skills and CLAUDE.local.md

## Pre-ShipWright History (untracked)
- v1.0–v1.7: Streamlit-based development (tracked in .archive/gsd-v1.7/)
- v1.8+: FastAPI migration, hybrid retrieval, agent layer, frontend redesign
- Recent: Dark mode, typeahead, citation UX, typography polish
