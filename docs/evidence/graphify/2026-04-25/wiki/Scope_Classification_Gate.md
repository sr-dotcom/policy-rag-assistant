# Scope Classification Gate

> 60 nodes · cohesion 0.05

## Key Concepts

- **classify_query_scope()** (28 connections) — `src/scope.py`
- **test_scope.py** (12 connections) — `tests/test_scope.py`
- **_context_scope_check()** (11 connections) — `src/scope.py`
- **TestScopeRefusal** (7 connections) — `tests/test_scope.py`
- **TestScopeAllowed** (6 connections) — `tests/test_scope.py`
- **TestScopeGreeting** (6 connections) — `tests/test_scope.py`
- **test_scope_module.py** (5 connections) — `tests/test_scope_module.py`
- **scope.py** (4 connections) — `src/scope.py`
- **TestScopeInputValidation** (4 connections) — `tests/test_scope.py`
- **TestScopeNotFound** (4 connections) — `tests/test_scope.py`
- **test_context_scope_check_api_failure_returns_true()** (3 connections) — `tests/test_run_pipeline.py`
- **test_context_scope_check_no()** (3 connections) — `tests/test_run_pipeline.py`
- **test_context_scope_check_returns_false_on_no()** (3 connections) — `tests/test_run_pipeline.py`
- **test_context_scope_check_returns_true_on_yes()** (3 connections) — `tests/test_run_pipeline.py`
- **test_context_scope_check_yes()** (3 connections) — `tests/test_run_pipeline.py`
- **_oos_refusal()** (2 connections) — `src/scope.py`
- **When the model responds 'yes', the question is in scope.** (2 connections) — `tests/test_run_pipeline.py`
- **When the model responds 'no', the question is out of scope.** (2 connections) — `tests/test_run_pipeline.py`
- **_context_scope_check returns True when the model answers 'yes'.** (2 connections) — `tests/test_run_pipeline.py`
- **_context_scope_check returns False when the model answers 'no'.** (2 connections) — `tests/test_run_pipeline.py`
- **When the scope-check API call fails, _context_scope_check fails open (True).** (2 connections) — `tests/test_run_pipeline.py`
- **test_classify_allowed()** (2 connections) — `tests/test_scope_module.py`
- **test_classify_greeting()** (2 connections) — `tests/test_scope_module.py`
- **test_classify_oos_financial_aid()** (2 connections) — `tests/test_scope_module.py`
- **test_greeting_with_history_still_caught()** (2 connections) — `tests/test_scope.py`
- *... and 35 more nodes in this community*

## Relationships

- No strong cross-community connections detected

## Source Files

- `src/scope.py`
- `tests/test_run_pipeline.py`
- `tests/test_scope.py`
- `tests/test_scope_module.py`

## Audit Trail

- EXTRACTED: 113 (63%)
- INFERRED: 66 (37%)
- AMBIGUOUS: 0 (0%)

---

*Part of the graphify knowledge wiki. See [[index]] to navigate.*