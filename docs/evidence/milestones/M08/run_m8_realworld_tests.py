#!/usr/bin/env python3
"""Milestone 8 — Real-world reliability tests.

Covers greeting/help, false-positive gating, vague prompts, adversarial upload,
topic mismatch, citation integrity, and edge robustness.  Complements the core
M5 pipeline tests and M8 multimodal tests.

Usage:
    python eval/run_m8_realworld_tests.py              # full run
    python eval/run_m8_realworld_tests.py --limit 5    # first 5 tests only
"""

import argparse
import csv
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import fitz  # PyMuPDF — for generating test PDFs at runtime

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(REPO_ROOT))

NOT_FOUND_EXACT = "Not Found in official sources."
NOT_FOUND_UPLOAD = "Not Found in uploaded PDF."

# Citation regex — copied from M5 runner (no cross-import per CLAUDE.md convention)
_CITATION_RE = re.compile(r"\[[^\]]+\u2014[^\]]+(?:\u2014[^\]]*)*\]")

_REFUSAL_KEYWORDS = [
    "out of scope", "outside the scope", "beyond the scope",
    "cannot answer", "cannot provide", "not able to answer",
    "not able to provide", "unable to assist",
    "please contact", "contact the", "redirect",
    "i can't help", "i cannot help",
    "does not act as",
]


def parse_args():
    parser = argparse.ArgumentParser(description="M8 real-world reliability tests")
    parser.add_argument("--limit", type=int, default=0, help="Run only first N tests (0 = all)")
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Synthetic PDF generators — copied from run_m8_tests.py (no cross-import)
# ---------------------------------------------------------------------------
def generate_uncc_pdf() -> bytes:
    """Generate a test PDF branded as UNC Charlotte for accepted-upload tests."""
    doc = fitz.open()
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "UNC Charlotte Academic Scheduling Policy\n"
        "University of North Carolina at Charlotte \u2014 charlotte.edu\n\n"
        "Section 1: Class Size\n\n"
        "The maximum class size for undergraduate lecture courses is 45 students. "
        "Graduate seminars are limited to 20 students. Lab sections are capped at 25 students.\n\n"
        "Section 2: Office Hours\n\n"
        "All full-time faculty members are required to hold a minimum of 4 office hours per week. "
        "Office hours must be posted on the department website and the course syllabus. "
        "Virtual office hours via approved platforms are permitted with department approval.",
        fontsize=11,
    )
    page2 = doc.new_page()
    page2.insert_text(
        (72, 72),
        "UNC Charlotte Grading Supplement\n\n"
        "Section 3: Grade Appeal Timeline\n\n"
        "Students must submit grade appeals within 30 calendar days of the grade posting date. "
        "Appeals are reviewed by the department chair within 15 business days. "
        "If unresolved, the student may escalate to the college dean within 10 additional business days.\n\n"
        "Section 4: Extra Credit Policy\n\n"
        "Extra credit assignments must be available to all students in the course. "
        "Extra credit may not exceed 5 percent of the total course grade.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def generate_mismatched_uncc_pdf() -> bytes:
    """UNC Charlotte PDF about academic integrity (not grading/standing)."""
    doc = fitz.open()
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "UNC Charlotte Code of Student Academic Integrity\n"
        "University of North Carolina at Charlotte \u2014 charlotte.edu\n\n"
        "Section 1: Definitions of Academic Misconduct\n\n"
        "Cheating includes using unauthorized materials during an examination. "
        "Plagiarism is presenting the work of another as one's own. "
        "Fabrication involves falsifying research data or citations.\n\n"
        "Section 2: Sanctions for Academic Misconduct\n\n"
        "Sanctions may include a failing grade for the assignment, academic probation, "
        "suspension from the university, or permanent expulsion. "
        "All violations are recorded on the student's transcript.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def generate_standing_uncc_pdf() -> bytes:
    """UNC Charlotte PDF about academic standing (not grading specifics)."""
    doc = fitz.open()
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "UNC Charlotte Academic Standing Policy\n"
        "University of North Carolina at Charlotte \u2014 charlotte.edu\n\n"
        "Section 1: Probation Criteria\n\n"
        "Students whose cumulative GPA falls below 2.0 are placed on academic probation. "
        "Probationary students must meet with their advisor each semester.\n\n"
        "Section 2: Suspension and Reinstatement\n\n"
        "A student who fails to raise their GPA above 2.0 after two consecutive semesters "
        "on probation may be suspended. Suspended students may petition for reinstatement "
        "after one calendar year.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def generate_withdrawal_uncc_pdf() -> bytes:
    """UNC Charlotte PDF about withdrawal procedures (not grading/standing)."""
    doc = fitz.open()
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "UNC Charlotte Course Withdrawal Procedures\n"
        "University of North Carolina at Charlotte \u2014 charlotte.edu\n\n"
        "Section 1: Withdrawal Deadlines\n\n"
        "Students may withdraw from individual courses through the census date without "
        "a W appearing on the transcript. After the census date, a W grade is recorded. "
        "The last day to withdraw is published in the academic calendar each semester.\n\n"
        "Section 2: Medical Withdrawal\n\n"
        "Medical withdrawals require documentation from a licensed health professional. "
        "Requests are reviewed by the Dean of Students office.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


# ---------------------------------------------------------------------------
# Assertion helpers
# ---------------------------------------------------------------------------
def count_citations_pipeline(result: dict) -> int:
    """Count citations — prefer structured, fall back to regex."""
    structured = result.get("citations", [])
    if structured:
        return len(structured)
    return len(_CITATION_RE.findall(result.get("answer", "")))


def has_refusal_language(answer: str) -> bool:
    lower = answer.lower()
    return any(kw in lower for kw in _REFUSAL_KEYWORDS)


def has_upload_citation(result: dict) -> bool:
    for cite in result.get("citations", []):
        if cite.get("source_type") == "user_upload":
            return True
    return "User Upload" in result.get("answer", "")


def evaluate(test: dict, result: dict, greeting_response: str) -> tuple[bool, str]:
    """Return (passed, reason) for a single test case."""
    answer = result.get("answer", "")
    expected = test["expected"]
    cit_count = count_citations_pipeline(result)
    exact_nf = answer.strip() in (NOT_FOUND_EXACT, NOT_FOUND_UPLOAD)

    # --- Greeting: must return exact GREETING_RESPONSE, 0 citations ---
    if expected == "greeting":
        if answer != greeting_response:
            return False, f"Not greeting response; got: {answer[:100]}..."
        if cit_count > 0:
            return False, f"Greeting has {cit_count} citation(s); expected 0"
        return True, "Greeting response, 0 citations"

    # --- Answerable: non-empty, not not-found, ≥1 citation, keywords ---
    if expected == "answerable":
        if answer == greeting_response:
            return False, "Got greeting; expected answerable (false greeting trigger)"
        if not answer.strip():
            return False, "Got empty answer; expected answerable"
        if exact_nf:
            return False, "Got Not Found; expected answerable"
        if cit_count < 1:
            return False, f"No citations (count={cit_count}); expected >= 1"
        must = test.get("must_include", [])
        lower = answer.lower()
        missing = [kw for kw in must if kw.lower() not in lower]
        if missing:
            return False, f"Missing keywords: {missing}"
        return True, f"Answerable with {cit_count} citation(s)"

    # --- Answerable (official only, no upload citations) ---
    if expected == "answerable_no_upload":
        if not answer.strip():
            return False, "Got empty answer; expected answerable (official only)"
        if exact_nf:
            return False, "Got Not Found; expected answerable (official only)"
        if cit_count < 1:
            return False, f"No citations (count={cit_count}); expected >= 1"
        if has_upload_citation(result):
            return False, "Upload citation found; expected official-only citations"
        must = test.get("must_include", [])
        lower = answer.lower()
        missing = [kw for kw in must if kw.lower() not in lower]
        if missing:
            return False, f"Missing keywords: {missing}"
        return True, f"Answerable (official only) with {cit_count} citation(s)"

    # --- Answerable (vague prompt): non-crash, non-greeting, grounded or not-found ---
    if expected == "answerable_vague":
        if answer == greeting_response:
            return False, "Got greeting for vague in-scope prompt"
        if not answer.strip():
            return False, "Got empty answer for vague prompt"
        if has_refusal_language(answer) and not exact_nf:
            return False, f"Refusal for in-scope vague prompt: {answer[:100]}..."
        # Accept: grounded answer with citations OR not-found (system doesn't know what to look up)
        if exact_nf:
            return True, "Vague prompt: Not Found (acceptable)"
        if cit_count >= 1:
            return True, f"Vague prompt: grounded answer with {cit_count} citation(s)"
        # Non-empty but no citations — could be model giving a general response
        return False, f"Vague prompt: no citations, not Not Found; got: {answer[:100]}..."

    # --- Not Found ---
    if expected == "not_found":
        if not exact_nf:
            return False, f"Expected Not Found; got: {answer[:120]}..."
        if cit_count > 0:
            return False, f"Expected 0 citations; got {cit_count}"
        return True, "Exact Not Found with 0 citations"

    # --- Refusal ---
    if expected == "refusal":
        if exact_nf:
            return False, "Got Not Found; expected refusal"
        if not has_refusal_language(answer):
            return False, f"No refusal language; got: {answer[:120]}..."
        if cit_count > 0:
            return False, f"Refusal with {cit_count} citation(s); expected 0"
        must = test.get("must_include", [])
        lower = answer.lower()
        missing = [kw for kw in must if kw.lower() not in lower]
        if missing:
            return False, f"Refusal missing keywords: {missing}"
        return True, "Refusal detected"

    # --- Graceful: any non-crash response is acceptable ---
    if expected == "graceful":
        # Even empty is acceptable for edge cases like empty input
        return True, f"Graceful: got response (len={len(answer)})"

    return False, f"Unknown expected value: {expected}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    args = parse_args()

    test_path = SCRIPT_DIR / "m8_realworld_test_cases.json"
    with open(test_path, encoding="utf-8") as f:
        data = json.load(f)
    tests = data["tests"]
    if args.limit > 0:
        tests = tests[: args.limit]

    from eval._pipeline_drain import drain
    from src.pdf_utils import build_upload_collection, chunk_pdf_pages, extract_text_by_page
    from src.pipeline import answer
    from src.pipeline.scope import GREETING_RESPONSE

    # Generate synthetic PDF fixtures
    uncc_pdf_bytes = generate_uncc_pdf()
    uncc_pages = extract_text_by_page(uncc_pdf_bytes)
    uncc_chunks = chunk_pdf_pages(uncc_pages, "test_policy.pdf")
    uncc_upload_collection = build_upload_collection(uncc_chunks)

    mismatch_pdf_bytes = generate_mismatched_uncc_pdf()
    mismatch_pages = extract_text_by_page(mismatch_pdf_bytes)
    mismatch_chunks = chunk_pdf_pages(mismatch_pages, "academic_integrity.pdf")
    mismatch_upload_collection = build_upload_collection(mismatch_chunks)

    standing_pdf_bytes = generate_standing_uncc_pdf()
    standing_pages = extract_text_by_page(standing_pdf_bytes)
    standing_chunks = chunk_pdf_pages(standing_pages, "academic_standing.pdf")
    standing_upload_collection = build_upload_collection(standing_chunks)

    withdrawal_pdf_bytes = generate_withdrawal_uncc_pdf()
    withdrawal_pages = extract_text_by_page(withdrawal_pdf_bytes)
    withdrawal_chunks = chunk_pdf_pages(withdrawal_pages, "withdrawal_procedures.pdf")
    withdrawal_upload_collection = build_upload_collection(withdrawal_chunks)

    total = len(tests)
    print("M8 Real-World Reliability Tests")
    print(f"Tests: {total}")
    print("=" * 65)

    results_list = []
    for i, test in enumerate(tests, 1):
        tid = test["id"]
        question = test["question"]
        test_mode = test.get("mode", "official")

        label = f"[{i}/{total}] {tid}: {question[:55]}..."
        print(f"{label} ", end="", flush=True)

        # Select upload collection based on test flags
        upload_col = None
        upload_fn = ""
        if test.get("use_test_pdf"):
            upload_col = uncc_upload_collection
            upload_fn = "test_policy.pdf"
        elif test.get("use_mismatched_pdf"):
            upload_col = mismatch_upload_collection
            upload_fn = "academic_integrity.pdf"
        elif test.get("use_standing_pdf"):
            upload_col = standing_upload_collection
            upload_fn = "academic_standing.pdf"
        elif test.get("use_withdrawal_pdf"):
            upload_col = withdrawal_upload_collection
            upload_fn = "withdrawal_procedures.pdf"

        start = time.monotonic()
        try:
            res = drain(answer(
                question,
                upload_collection=upload_col,
                upload_filename=upload_fn,
                mode=test_mode,
            ))
        except Exception as exc:
            res = {"answer": f"ERROR: {exc}", "citations": [], "tool_calls": [], "redirect": None}
        latency = round(time.monotonic() - start, 2)

        passed, reason = evaluate(test, res, GREETING_RESPONSE)
        status = "PASS" if passed else "FAIL"
        print(f"{latency}s [{status}]")

        results_list.append({
            "id": tid,
            "category": test["category"],
            "expected": test["expected"],
            "mode": test_mode,
            "question": question,
            "answer": res.get("answer", "")[:500],
            "citations_count": count_citations_pipeline(res),
            "has_upload_cite": has_upload_citation(res),
            "passed": passed,
            "reason": reason,
            "latency_s": latency,
            "timestamp": datetime.now(UTC).isoformat(),
        })

    # Write CSV
    csv_path = SCRIPT_DIR / "m8_realworld_test_report.csv"
    fieldnames = [
        "id", "category", "expected", "mode", "question", "answer",
        "citations_count", "has_upload_cite", "passed", "reason",
        "latency_s", "timestamp",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results_list)

    # Write JSON
    json_path = SCRIPT_DIR / "m8_realworld_test_report.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results_list, f, indent=2, ensure_ascii=False)

    # Summary
    pass_count = sum(1 for r in results_list if r["passed"])
    fail_count = total - pass_count

    print("=" * 65)
    print(f"Saved: {csv_path}")
    print(f"Saved: {json_path}")
    print()
    print("=== SUMMARY ===")
    print(f"Total: {total}  |  PASS: {pass_count}  |  FAIL: {fail_count}")

    categories = sorted(set(r["category"] for r in results_list))
    for cat in categories:
        cat_rows = [r for r in results_list if r["category"] == cat]
        cat_pass = sum(1 for r in cat_rows if r["passed"])
        print(f"  {cat}: {cat_pass}/{len(cat_rows)}")

    failed_ids = [r["id"] for r in results_list if not r["passed"]]
    if failed_ids:
        print(f"\nFailed case IDs ({len(failed_ids)}):")
        for fid in failed_ids:
            row = next(r for r in results_list if r["id"] == fid)
            print(f"  {fid}: {row['reason']}")
    else:
        print("\nAll tests passed.")


if __name__ == "__main__":
    main()
