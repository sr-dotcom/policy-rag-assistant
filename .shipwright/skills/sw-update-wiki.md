---
name: sw-update-wiki
description: Update wiki files at end of session to preserve context for future sessions.
---

# Wiki Update Workflow

Run this when the user says they're done, or when you've completed a significant task.

## What to Update

### active-context.md
- What is the current focus NOW (after this session)?
- What branch are you on?
- What blockers exist?
- What should the NEXT session pick up?

### progress.md
- Add a dated entry: what was done, what was the outcome
- Keep entries concise — 2-4 bullet points per session
- Do NOT delete old entries — this is an append-only log

### architecture.md
- Only update if system design changed (new component, new pattern, removed module)
- Update the "Known Debt" section if you introduced or resolved tech debt

### decisions.md
- Only update if a significant technical decision was made
- Use ADR format: Context → Decision → Consequence
- Number sequentially (ADR-004, ADR-005, etc.)

## Rules
- Each wiki file must stay UNDER 200 lines
- If progress.md approaches 200 lines, archive older entries to `.shipwright/wiki/archive/`
- Write for your future self — assume next session starts with zero memory
- Be specific: "fixed OOM in training loop by adding gradient checkpointing" not "made improvements"
