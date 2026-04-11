---
name: sw-health
description: Report ShipWright system health and project status.
---

# Health Check

Run these checks and report:

## ShipWright Status
- [ ] .shipwright/wiki/ exists with 5 core files
- [ ] CLAUDE.local.md exists at project root with SHIPWRIGHT markers
- [ ] CLAUDE.md exists and references ShipWright
- [ ] .shipwright/skills/ has sw-plan, sw-review, sw-update-wiki, sw-health

## Project Health
- [ ] Tests collect: `python -m pytest tests/ --co -q 2>&1 | tail -3`
- [ ] Lint passes: `ruff check . 2>&1 | tail -3`
- [ ] Git status clean: `git status --short`

## Wiki Freshness
- Read each wiki file's `updated` frontmatter date
- Flag any file not updated in the last 7 days as STALE

## Output Format
```
ShipWright Health Report
========================
ShipWright:  INSTALLED / MISSING <component>
Wiki:        5/5 files (N stale)
Skills:      4/4 registered
Tests:       PASS / FAIL (X collecting)
Lint:        PASS / FAIL
Git:         clean / N uncommitted changes
Last update: <most recent wiki date>
```
