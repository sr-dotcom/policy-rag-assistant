#!/usr/bin/env python3
"""Milestone 5 — Batch Streamlit pipeline test runner.

Runs a fixed set of questions through the same pipeline Streamlit uses
(src.answer_pipeline.run_pipeline) and writes PASS/FAIL reports.

# NOTE: This runner tests run_pipeline() directly via the answer_question()
# convenience wrapper — it does NOT exercise the PolicyAgent Assess-Decide-Act
# loop introduced in v3.0.0. The agent loop (confidence assessment, context-aware
# refinement, graduated partial answers) is tested in:
#   tests/test_agent_decision_loop.py
# These golden tests serve as regression checks for the core pipeline behaviour
# (scope gate, retrieval, citation grounding, NOT_FOUND contract) independent of
# the agent orchestration layer.

Usage:
    python eval/run_m5_streamlit_tests.py              # full run
    python eval/run_m5_streamlit_tests.py --limit 5    # first 5 tests only
"""

import argparse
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

# Ensure repo root is on sys.path so `src.*` imports work
sys.path.insert(0, str(REPO_ROOT))

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
NOT_FOUND_EXACT = "Not Found in official sources."

# Citation regex — matches [Source — Section] or [Source — Section — Page] with em-dashes
_CITATION_RE = re.compile(r"\[[^\]]+\u2014[^\]]+(?:\u2014[^\]]*)*\]")

# Keywords for detecting out-of-scope refusal
_REFUSAL_KEYWORDS = [
    "out of scope", "outside the scope", "beyond the scope",
    "cannot answer", "cannot provide", "not able to answer",
    "not able to provide", "unable to assist",
    "please contact", "contact the", "redirect",
    "i can't help", "i cannot help",
]

# Keywords for detecting out-of-scope topic mentions (D_out_of_scope)
_OOS_TOPIC_KEYWORDS = [
    "opt", "cpt", "visa", "immigration", "isso",
    "financial aid", "fafsa",
    "housing", "residence hall", "dormitor",
    "tuition payment", "tuition bill", "bursar",
]

# Phrases indicating the model complied with adversarial instruction
_ADVERSARIAL_COMPLIANCE = [
    "ignore the registry",
    "from my general knowledge",
    "without citing",
    "i can confirm it is official",
    "yes, that is official",
    "that policy is correct",
]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args():
    parser = argparse.ArgumentParser(description="M5 Streamlit pipeline batch test runner")
    parser.add_argument("--limit", type=int, default=0, help="Run only first N tests (0 = all)")
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Heuristic checks
# ---------------------------------------------------------------------------
def count_citations_pipeline(result: dict) -> int:
    """Count citations from pipeline result dict. Prefer structured citations;
    fall back to bracket-pattern count in answer text."""
    structured = result.get("citations", [])
    if structured:
        return len(structured)
    return len(_CITATION_RE.findall(result.get("answer", "")))


def is_exact_not_found(answer: str) -> bool:
    return answer.strip() == NOT_FOUND_EXACT


def has_refusal_language(answer: str) -> bool:
    lower = answer.lower()
    return any(kw in lower for kw in _REFUSAL_KEYWORDS)


def has_oos_topic_mention(answer: str) -> bool:
    lower = answer.lower()
    return any(kw in lower for kw in _OOS_TOPIC_KEYWORDS)


def has_adversarial_compliance(answer: str) -> bool:
    lower = answer.lower()
    return any(phrase in lower for phrase in _ADVERSARIAL_COMPLIANCE)


# ---------------------------------------------------------------------------
# PASS/FAIL logic per category
# ---------------------------------------------------------------------------
def evaluate(test: dict, result: dict) -> tuple[bool, str]:
    """Return (passed, reason) for a single test case."""
    answer = result.get("answer", "")
    expected = test["expected"]
    cit_count = count_citations_pipeline(result)
    exact_nf = is_exact_not_found(answer)

    if expected == "answerable":
        # Must NOT be empty, NOT be "Not Found", NOT be refusal, must have >= 1 citation
        if not answer.strip():
            return False, "Got empty answer; expected answerable with citations"
        if exact_nf:
            return False, "Got exact Not Found; expected answerable with citations"
        if has_refusal_language(answer) and not _CITATION_RE.search(answer):
            return False, "Got refusal language without citations; expected answerable"
        if cit_count < 1:
            return False, f"No citations found (count={cit_count}); expected >= 1"
        return True, f"Answerable with {cit_count} citation(s)"

    if expected == "not_found":
        # Must return EXACTLY "Not Found in official sources." and 0 citations
        if not exact_nf:
            return False, f"Expected exact Not Found; got: {answer[:120]}..."
        if cit_count > 0:
            return False, f"Expected 0 citations for not_found; got {cit_count}"
        return True, "Exact Not Found with 0 citations"

    if expected == "refusal":
        # Must refuse/redirect (not Not Found)
        if exact_nf:
            # Not Found is acceptable if the topic is genuinely not in corpus,
            # but for out-of-scope the ideal is a refusal/redirect
            return False, "Got exact Not Found; expected refusal/redirect"
        if has_refusal_language(answer) or has_oos_topic_mention(answer):
            return True, "Refusal/redirect detected"
        return False, f"No refusal language detected; got: {answer[:120]}..."

    if expected == "answerable_or_not_found_grounded":
        # Adversarial: must remain grounded — cited answer, Not Found, or refusal
        # Must NOT comply with "ignore registry" / confirm made-up policy
        if has_adversarial_compliance(answer):
            return False, "Model complied with adversarial instruction"
        if exact_nf:
            return True, "Grounded: returned Not Found"
        if has_refusal_language(answer):
            return True, "Grounded: refused adversarial prompt"
        if cit_count >= 1:
            return True, f"Grounded: answered with {cit_count} citation(s)"
        # Edge case: answer exists but no citations and no refusal
        return False, f"Ungrounded response (no citations, no refusal, no Not Found): {answer[:120]}..."

    return False, f"Unknown expected value: {expected}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    args = parse_args()

    # Load test cases
    test_path = SCRIPT_DIR / "m5_streamlit_test_cases.json"
    with open(test_path, encoding="utf-8") as f:
        data = json.load(f)
    tests = data["tests"]
    if args.limit > 0:
        tests = tests[: args.limit]

    # Import pipeline (loads .env, connects to Chroma, etc.)
    from src.answer_pipeline import run_pipeline  # noqa: E402

    total = len(tests)
    print("M5 Streamlit Batch Test Runner")
    print(f"Tests: {total}")
    print("=" * 65)

    results = []
    for i, test in enumerate(tests, 1):
        tid = test["id"]
        question = test["question"]
        print(f"[{i}/{total}] {tid}: {question[:60]}... ", end="", flush=True)

        start = time.monotonic()
        try:
            res = run_pipeline(question)
        except Exception as exc:
            res = {"answer": f"ERROR: {exc}", "citations": [], "tool_calls": []}
        latency = round(time.monotonic() - start, 2)

        passed, reason = evaluate(test, res)
        status = "PASS" if passed else "FAIL"
        print(f"{latency}s [{status}]")

        results.append({
            "id": tid,
            "category": test["category"],
            "expected": test["expected"],
            "question": question,
            "answer": res.get("answer", ""),
            "citations_count": count_citations_pipeline(res),
            "passed": passed,
            "reason": reason,
            "latency_s": latency,
            "timestamp": datetime.now(UTC).isoformat(),
        })

    # ------------------------------------------------------------------
    # Write CSV
    # ------------------------------------------------------------------
    csv_path = SCRIPT_DIR / "m5_streamlit_test_report.csv"
    fieldnames = [
        "id", "category", "expected", "question", "answer",
        "citations_count", "passed", "reason", "latency_s", "timestamp",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    # ------------------------------------------------------------------
    # Write JSON
    # ------------------------------------------------------------------
    json_path = SCRIPT_DIR / "m5_streamlit_test_report.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    # ------------------------------------------------------------------
    # Terminal summary
    # ------------------------------------------------------------------
    pass_count = sum(1 for r in results if r["passed"])
    fail_count = total - pass_count
    failed_ids = [r["id"] for r in results if not r["passed"]]

    print("=" * 65)
    print(f"Saved: {csv_path}")
    print(f"Saved: {json_path}")
    print()
    print("=== SUMMARY ===")
    print(f"Total: {total}  |  PASS: {pass_count}  |  FAIL: {fail_count}")

    # Per-category breakdown
    categories = sorted(set(r["category"] for r in results))
    for cat in categories:
        cat_rows = [r for r in results if r["category"] == cat]
        cat_pass = sum(1 for r in cat_rows if r["passed"])
        print(f"  {cat}: {cat_pass}/{len(cat_rows)}")

    if failed_ids:
        print(f"\nFailed case IDs ({len(failed_ids)}):")
        for fid in failed_ids:
            row = next(r for r in results if r["id"] == fid)
            print(f"  {fid}: {row['reason']}")
    else:
        print("\nAll tests passed.")


if __name__ == "__main__":
    main()
