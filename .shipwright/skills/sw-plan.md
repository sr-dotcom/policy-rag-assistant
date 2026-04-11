---
name: sw-plan
description: Plan before building. Read the wiki, analyze the codebase, write a structured plan with acceptance criteria.
---

# Planning Workflow

When the user gives you a task, DO NOT start coding immediately. Follow this sequence:

## Step 1: Read Context
- Read `.shipwright/wiki/active-context.md` — what's the current state?
- Read `.shipwright/wiki/architecture.md` — what's the system design?
- Read `.shipwright/wiki/decisions.md` — what decisions constrain this work?

## Step 2: Analyze Scope
- What files need to change? List them.
- What files might BREAK? Check imports and dependencies.
- Is this a quick fix (1–2 files, < 50 lines) or a complex change (3+ files, new patterns)?
- For complex changes: recommend splitting into smaller tasks.

## Step 3: Write the Plan
Output a plan in this format:

### Task: <one-line description>
### Scope: quick-fix | standard | complex
### Files to modify:
- <file> — <what changes>
### Files at risk:
- <file> — <why it might break>
### Acceptance criteria:
1. <specific, testable condition>
2. <specific, testable condition>
### Test strategy:
- <what tests to run, what to verify>

## Step 4: Get Confirmation
Ask the user: "Here's my plan. Should I proceed?" Do NOT start implementation until the user approves.

## After Implementation
- Run the tests specified in the plan
- Verify each acceptance criterion
- Update `.shipwright/wiki/active-context.md` with what you did
- Update `.shipwright/wiki/progress.md` with a log entry
