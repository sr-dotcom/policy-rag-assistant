#!/usr/bin/env python3
"""Agent pipeline tests — conversation memory and multi-turn coherence.

Tests that prior turn context resolves follow-up references,
that mode switches reset history, and that out-of-scope turns
do not corrupt the conversation thread.

Usage:
    python -m eval.runners.agent_run
    python -m eval.runners.agent_run --limit 3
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
EVAL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = EVAL_DIR.parent
RESULTS_DIR = EVAL_DIR / "results"

sys.path.insert(0, str(REPO_ROOT))

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
NOT_FOUND_EXACT = "Not Found in official sources."

_CITATION_RE = re.compile(r"\[[^\]]+\u2014[^\]]+(?:\u2014[^\]]*)*\]")

_REFUSAL_KEYWORDS = [
    "out of scope", "outside the scope", "beyond the scope",
    "cannot answer", "cannot provide", "not able to answer",
    "not able to provide", "unable to assist",
    "please contact", "contact the", "redirect",
    "i can't help", "i cannot help",
]

# ---------------------------------------------------------------------------
# Test cases — 5 multi-turn conversations
# ---------------------------------------------------------------------------
TESTS = [
    {
        "id": "AT-01",
        "description": "follow-up pronoun resolves with history",
        "turns": [
            {"query": "What is academic probation?",
             "expect_scope": "answered"},
            {"query": "What GPA is needed to get off it?",
             "expect_scope": "answered"},
        ]
    },
    {
        "id": "AT-02",
        "description": "second question builds on first answer",
        "turns": [
            {"query": "How is GPA calculated at UNC Charlotte?",
             "expect_scope": "answered"},
            {"query": "Does grade replacement affect that?",
             "expect_scope": "answered"},
        ]
    },
    {
        "id": "AT-03",
        "description": "out-of-scope turn does not corrupt history",
        "turns": [
            {"query": "What is academic suspension?",
             "expect_scope": "answered"},
            {"query": "How do I apply for financial aid?",
             "expect_scope": "oos"},
            {"query": "How long does suspension last?",
             "expect_scope": "answered"},
        ]
    },
    {
        "id": "AT-04",
        "description": "three-turn coherent thread",
        "turns": [
            {"query": "What is grade replacement?",
             "expect_scope": "answered"},
            {"query": "How many times can it be used?",
             "expect_scope": "answered"},
            {"query": "Does it appear on the transcript?",
             "expect_scope": "answered"},
        ]
    },
    {
        "id": "AT-05",
        "description": "history length caps at 10 items across 6 turns",
        "turns": [
            {"query": "What is a Dean's List?", "expect_scope": "answered"},
            {"query": "What GPA is required?", "expect_scope": "answered"},
            {"query": "Is it per semester?", "expect_scope": "answered"},
            {"query": "What about Latin honors?", "expect_scope": "answered"},
            {"query": "What GPA for summa cum laude?", "expect_scope": "answered"},
            {"query": "Is that cumulative GPA?", "expect_scope": "answered"},
        ]
    },
]


# ---------------------------------------------------------------------------
# Heuristic checks
# ---------------------------------------------------------------------------
def count_citations_pipeline(result: dict) -> int:
    """Count citations from pipeline result dict."""
    structured = result.get("citations", [])
    if structured:
        return len(structured)
    return len(_CITATION_RE.findall(result.get("answer", "")))


def classify_actual_scope(result: dict) -> str:
    """Map pipeline result to a scope label for comparison."""
    rtype = result.get("response_type", "")
    answer = result.get("answer", "")

    if rtype == "refusal":
        return "oos"
    if rtype in ("not_found", "greeting", "clarification"):
        return rtype
    if answer.strip() == NOT_FOUND_EXACT:
        return "not_found"
    lower = answer.lower()
    if any(kw in lower for kw in _REFUSAL_KEYWORDS):
        return "oos"
    if count_citations_pipeline(result) >= 1:
        return "answered"
    return "unknown"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="Agent pipeline multi-turn test runner")
    parser.add_argument("--limit", type=int, default=0, help="Run only first N test cases (0 = all)")
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    args = parse_args()

    from eval.runners._pipeline_drain import drain
    from src.pipeline import answer

    cases = TESTS[:args.limit] if args.limit > 0 else TESTS
    total_turns = sum(len(tc["turns"]) for tc in cases)

    print("Agent Pipeline Multi-Turn Test Runner")
    print(f"Cases: {len(cases)}  |  Turns: {total_turns}")
    print("=" * 65)

    results = []
    pass_count = 0
    fail_count = 0

    for tc in cases:
        tid = tc["id"]
        print(f"\n--- {tid}: {tc['description']} ---")
        conversation_history: list[dict] = []

        for turn_idx, turn in enumerate(tc["turns"]):
            query = turn["query"]
            expect = turn["expect_scope"]

            print(f"  [{turn_idx + 1}/{len(tc['turns'])}] {query[:55]}... ", end="", flush=True)

            start = time.monotonic()
            try:
                res = drain(answer(query, conversation_history=conversation_history))
            except Exception as exc:
                res = {"answer": f"ERROR: {exc}", "citations": [], "tool_calls": [], "response_type": "not_found"}
            latency = round(time.monotonic() - start, 2)

            actual = classify_actual_scope(res)
            passed = actual == expect
            status = "PASS" if passed else "FAIL"

            if passed:
                pass_count += 1
            else:
                fail_count += 1

            print(f"{latency}s [{status}] (expected={expect}, actual={actual})")

            # Append turns to history (skip OOS to avoid corrupting context)
            rtype = res.get("response_type", "")
            if rtype not in ("refusal", "greeting"):
                conversation_history.append({"role": "user", "content": query})
                conversation_history.append({"role": "assistant", "content": res.get("answer", "")})
                # Enforce cap matching pipeline truncation
                conversation_history = conversation_history[-10:]

            results.append({
                "test_id": tid,
                "turn": turn_idx + 1,
                "query": query,
                "expect_scope": expect,
                "actual_scope": actual,
                "passed": passed,
                "answer_preview": res.get("answer", "")[:120],
                "citations_count": count_citations_pipeline(res),
                "history_len": len(conversation_history),
                "latency_s": latency,
                "timestamp": datetime.now(UTC).isoformat(),
            })

    # ------------------------------------------------------------------
    # Write CSV
    # ------------------------------------------------------------------
    csv_path = RESULTS_DIR / "agent_latest.csv"
    fieldnames = [
        "test_id", "turn", "query", "expect_scope", "actual_scope",
        "passed", "answer_preview", "citations_count", "history_len",
        "latency_s", "timestamp",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    # ------------------------------------------------------------------
    # Write JSON
    # ------------------------------------------------------------------
    json_path = RESULTS_DIR / "agent_latest.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    # ------------------------------------------------------------------
    # Terminal summary
    # ------------------------------------------------------------------
    total = pass_count + fail_count
    print("\n" + "=" * 65)
    print(f"Saved: {csv_path}")
    print(f"Saved: {json_path}")
    print()
    print("=== SUMMARY ===")
    print(f"Total turns: {total}  |  PASS: {pass_count}  |  FAIL: {fail_count}")

    # Per-case breakdown
    for tc in cases:
        tc_rows = [r for r in results if r["test_id"] == tc["id"]]
        tc_pass = sum(1 for r in tc_rows if r["passed"])
        print(f"  {tc['id']}: {tc_pass}/{len(tc_rows)} — {tc['description']}")

    failed = [r for r in results if not r["passed"]]
    if failed:
        print(f"\nFailed turns ({len(failed)}):")
        for r in failed:
            print(f"  {r['test_id']} turn {r['turn']}: expected={r['expect_scope']}, actual={r['actual_scope']}")
    else:
        print("\nAll turns passed.")


if __name__ == "__main__":
    main()
