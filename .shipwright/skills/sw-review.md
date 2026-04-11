---
name: sw-review
description: Self-review changes before declaring done. Check quality, security, test coverage, and wiki accuracy.
---

# Review Workflow

Before telling the user you're done, run this checklist:

## Code Quality
- [ ] No files over 400 lines added (if creating new files)
- [ ] No hardcoded values — constants go in src/constants.py
- [ ] No duplicate logic introduced — check if a helper already exists
- [ ] Function/variable names are clear without comments

## Security (check EVERY file you modified)
- [ ] No hardcoded API keys, tokens, or secrets
- [ ] No eval(), exec(), or dynamic code execution
- [ ] No unsanitized user input in queries or file paths
- [ ] No SQL injection vectors (if touching database code)

## Tests
- [ ] Existing tests still pass: `python -m pytest tests/ -x -q`
- [ ] New behavior has test coverage (or explain why not)
- [ ] No live API calls in unit tests — mock everything

## Documentation
- [ ] CLAUDE.md still accurate after your changes? If not, update it.
- [ ] Any architecture decisions made? Add to `.shipwright/wiki/decisions.md`

## Report
After running the checklist, output:
```
## Review Summary
- Files changed: <list>
- Tests: PASS/FAIL (X/Y)
- Security: CLEAR / <issues found>
- Docs updated: YES/NO
- Wiki updated: YES/NO
```
