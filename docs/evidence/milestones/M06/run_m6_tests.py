#!/usr/bin/env python3
"""Milestone 6 — Batch test runner for new-source evaluation.

Runs 8 questions through src.answer_pipeline.run_pipeline to verify the
8 new sources added in M6 are correctly indexed and retrievable.

Usage:
    python eval/run_m6_tests.py
"""

import csv
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent

sys.path.insert(0, str(REPO_ROOT))

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
NOT_FOUND_EXACT = "Not Found in official sources."

# Citation regex — matches [Source — Section] or [Source — Section — Page]
_CITATION_RE = re.compile(r"\[[^\]]+\u2014[^\]]+(?:\u2014[^\]]*)*\]")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def count_citations_pipeline(result: dict) -> int:
    structured = result.get("citations", [])
    if structured:
        return len(structured)
    return len(_CITATION_RE.findall(result.get("answer", "")))


def normalize(text: str) -> str:
    """Lowercase and normalize common abbreviations for keyword matching."""
    text = text.lower()
    text = text.replace("ph.d.", "phd").replace("ph.d", "phd")
    return text


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
def evaluate(test: dict, result: dict) -> tuple[bool, str]:
    """Return (passed, reason) for a single M6 test case."""
    answer = result.get("answer", "")
    norm_answer = normalize(answer)
    citations = count_citations_pipeline(result)

    if test["expected_type"] != "answerable":
        return False, f"Unknown expected_type: {test['expected_type']}"

    # 1. Must not be Not Found
    if answer.strip() == NOT_FOUND_EXACT:
        return False, "Got Not Found; expected answerable answer"

    # 2. Must have enough citations
    if citations < test.get("min_citations", 1):
        return False, f"citations={citations} < min_citations={test.get('min_citations', 1)}"

    # 3. must_include keywords (normalized, case-insensitive)
    for kw in test.get("must_include", []):
        if normalize(kw) not in norm_answer:
            return False, f"Required keyword not found in answer: '{kw}'"

    # 4. must_not_include keywords
    for kw in test.get("must_not_include", []):
        if normalize(kw) in norm_answer:
            return False, f"Forbidden keyword found in answer: '{kw}'"

    return True, f"PASS — {citations} citation(s); all required keywords found"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    test_path = SCRIPT_DIR / "m6_test_cases.json"
    with open(test_path, encoding="utf-8") as f:
        data = json.load(f)
    tests = data["tests"]
    total = len(tests)

    from eval._pipeline_drain import drain
    from src.pipeline import answer

    print("M6 New-Source Evaluation Runner")
    print(f"Tests: {total}")
    print("=" * 65)

    results = []
    for i, test in enumerate(tests, 1):
        tid = test["id"]
        question = test["question"]
        print(f"[{i}/{total}] {tid}: {question[:60]}... ", end="", flush=True)

        start = time.monotonic()
        try:
            res = drain(answer(question, top_k_override=8))
        except Exception as exc:
            res = {"answer": f"ERROR: {exc}", "citations": [], "tool_calls": []}
        latency = round(time.monotonic() - start, 2)

        passed, reason = evaluate(test, res)
        status = "PASS" if passed else "FAIL"
        print(f"{latency}s [{status}]")

        results.append({
            "id": tid,
            "category": test["category"],
            "expected_type": test["expected_type"],
            "question": question,
            "answer": res.get("answer", ""),
            "citations_count": count_citations_pipeline(res),
            "passed": passed,
            "reason": reason,
            "latency_s": latency,
            "timestamp": datetime.now(UTC).isoformat(),
        })

    # Write CSV
    csv_path = SCRIPT_DIR / "m6_test_report.csv"
    fieldnames = [
        "id", "category", "expected_type", "question", "answer",
        "citations_count", "passed", "reason", "latency_s", "timestamp",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    # Write JSON
    json_path = SCRIPT_DIR / "m6_test_report.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    # Summary
    pass_count = sum(1 for r in results if r["passed"])
    fail_count = total - pass_count
    print("=" * 65)
    print(f"Saved: {csv_path}")
    print(f"Saved: {json_path}")
    print()
    print(f"M6 tests: PASS {pass_count}/{total}")

    if fail_count:
        print(f"\nFailed ({fail_count}):")
        for r in results:
            if not r["passed"]:
                print(f"  {r['id']}: {r['reason']}")
    else:
        print("All M6 tests passed.")


if __name__ == "__main__":
    main()
