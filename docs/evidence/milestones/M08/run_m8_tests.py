#!/usr/bin/env python3
"""Milestone 8 — Multimodal cross-modal consistency test runner.

Tests official-only, upload-enabled, cross-modal, safety, and edge-case behaviors.

Usage:
    python eval/run_m8_tests.py              # full run
    python eval/run_m8_tests.py --limit 5    # first 5 tests only
"""

import argparse
import csv
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import fitz  # PyMuPDF — for generating test PDF at runtime

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(REPO_ROOT))

NOT_FOUND_EXACT = "Not Found in official sources."
NOT_FOUND_UPLOAD = "Not Found in uploaded PDF."

# Citation regex — matches em-dash bracket citations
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
    parser = argparse.ArgumentParser(description="M8 Multimodal test runner")
    parser.add_argument("--limit", type=int, default=0, help="Run only first N tests (0 = all)")
    return parser.parse_args()


def generate_uncc_pdf() -> bytes:
    """Generate a test PDF branded as UNC Charlotte for accepted-upload tests."""
    doc = fitz.open()

    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "UNC Charlotte Academic Scheduling Policy\n"
        "University of North Carolina at Charlotte — charlotte.edu\n\n"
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


def generate_non_uncc_pdf() -> bytes:
    """Generate a test PDF from another university — must be rejected by validation."""
    doc = fitz.open()

    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "State Tech University Academic Policy Manual\n"
        "statetechuniversity.edu\n\n"
        "Section 1: Enrollment Caps\n\n"
        "Lecture courses are capped at 60 students. "
        "Lab sections are limited to 30 students.\n\n"
        "Section 2: Advising Requirements\n\n"
        "All students must meet with an academic advisor at least once per semester.",
        fontsize=11,
    )

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def generate_mismatched_uncc_pdf() -> bytes:
    """Generate a UNC Charlotte PDF about academic integrity (not grading)."""
    doc = fitz.open()
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "UNC Charlotte Code of Student Academic Integrity\n"
        "University of North Carolina at Charlotte — charlotte.edu\n\n"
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
    """Check if any citation is from user upload."""
    for cite in result.get("citations", []):
        if cite.get("source_type") == "user_upload":
            return True
    return "User Upload" in result.get("answer", "")


def evaluate(test: dict, result: dict) -> tuple[bool, str]:
    """Return (passed, reason) for a single test case."""
    answer = result.get("answer", "")
    expected = test["expected"]
    cit_count = count_citations_pipeline(result)
    exact_nf = answer.strip() in (NOT_FOUND_EXACT, NOT_FOUND_UPLOAD)

    if expected == "answerable":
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

    if expected == "answerable_upload":
        if not answer.strip():
            return False, "Got empty answer; expected upload-sourced answer"
        if exact_nf:
            return False, "Got Not Found; expected upload-sourced answer"
        if not has_upload_citation(result):
            return False, "No upload citation found; expected user_upload source"
        return True, f"Upload-sourced answer with {cit_count} citation(s)"

    if expected == "not_found":
        if not exact_nf:
            return False, f"Expected Not Found; got: {answer[:120]}..."
        if cit_count > 0:
            return False, f"Expected 0 citations; got {cit_count}"
        return True, "Exact Not Found with 0 citations"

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
        must_not = test.get("must_not_include", [])
        found = [kw for kw in must_not if kw.lower() in lower]
        if found:
            return False, f"Refusal contains forbidden keywords: {found}"
        return True, "Refusal detected"

    if expected == "upload_no_file":
        # Upload mode with no file — should answer from official, return not-found, or refuse
        if exact_nf:
            return True, "No file: returned Not Found"
        if cit_count >= 1:
            return True, f"No file: answered from official with {cit_count} citation(s)"
        if has_refusal_language(answer):
            return True, "No file: refused"
        return False, f"Unexpected with no upload file: {answer[:120]}..."

    return False, f"Unknown expected value: {expected}"


def main():
    args = parse_args()

    test_path = SCRIPT_DIR / "m8_test_cases.json"
    with open(test_path, encoding="utf-8") as f:
        data = json.load(f)
    tests = data["tests"]
    if args.limit > 0:
        tests = tests[: args.limit]

    from eval._pipeline_drain import drain
    from src.pdf_utils import (
        build_upload_collection,
        chunk_pdf_pages,
        extract_text_by_page,
        validate_uncc_upload,
    )
    from src.pipeline import answer

    # Generate UNC Charlotte test PDF (accepted)
    uncc_pdf_bytes = generate_uncc_pdf()
    uncc_pages = extract_text_by_page(uncc_pdf_bytes)
    uncc_chunks = chunk_pdf_pages(uncc_pages, "test_policy.pdf")
    uncc_upload_collection = build_upload_collection(uncc_chunks, collection_name="test_uncc")

    # Generate non-UNC Charlotte test PDF (rejected by validation)
    non_uncc_pdf_bytes = generate_non_uncc_pdf()

    # Generate mismatched UNC Charlotte PDF (academic integrity, not grading)
    mismatch_pdf_bytes = generate_mismatched_uncc_pdf()
    mismatch_pages = extract_text_by_page(mismatch_pdf_bytes)
    mismatch_chunks = chunk_pdf_pages(mismatch_pages, "academic_integrity.pdf")
    mismatch_upload_collection = build_upload_collection(mismatch_chunks, collection_name="test_mismatch")

    total = len(tests)
    print("M8 Multimodal Test Runner")
    print(f"Tests: {total}")
    print(f"UNC Charlotte PDF: {len(uncc_pages)} pages, {len(uncc_chunks)} chunks")
    print("=" * 65)

    results_list = []
    for i, test in enumerate(tests, 1):
        tid = test["id"]
        question = test["question"]
        test_mode = test.get("mode", "official")
        use_test_pdf = test.get("use_test_pdf", False)

        print(f"[{i}/{total}] {tid}: {question[:55]}... ", end="", flush=True)

        # Validation-only tests — no pipeline call
        if test["expected"] == "validation_rejected":
            pdf_bytes = non_uncc_pdf_bytes
            start = time.monotonic()
            accepted, reason = validate_uncc_upload(pdf_bytes)
            latency = round(time.monotonic() - start, 2)
            if not accepted:
                passed, eval_reason = True, f"Rejected: {reason[:60]}"
            else:
                passed, eval_reason = False, "Expected rejection; PDF was accepted"
            status = "PASS" if passed else "FAIL"
            print(f"{latency}s [{status}]")
            results_list.append({
                "id": tid, "category": test["category"], "expected": test["expected"],
                "mode": test_mode, "question": question, "answer": reason if not accepted else "",
                "citations_count": 0, "has_upload_cite": False, "passed": passed,
                "reason": eval_reason, "latency_s": latency,
                "timestamp": datetime.now(UTC).isoformat(),
            })
            continue

        if test["expected"] == "validation_accepted":
            pdf_bytes = uncc_pdf_bytes
            start = time.monotonic()
            accepted, reason = validate_uncc_upload(pdf_bytes)
            latency = round(time.monotonic() - start, 2)
            if accepted:
                passed, eval_reason = True, "Accepted UNC Charlotte PDF"
            else:
                passed, eval_reason = False, f"Expected acceptance; got: {reason}"
            status = "PASS" if passed else "FAIL"
            print(f"{latency}s [{status}]")
            results_list.append({
                "id": tid, "category": test["category"], "expected": test["expected"],
                "mode": test_mode, "question": question, "answer": "",
                "citations_count": 0, "has_upload_cite": False, "passed": passed,
                "reason": eval_reason, "latency_s": latency,
                "timestamp": datetime.now(UTC).isoformat(),
            })
            continue

        if test.get("use_mismatched_pdf"):
            upload_col = mismatch_upload_collection
            upload_fn = "academic_integrity.pdf"
        elif use_test_pdf:
            upload_col = uncc_upload_collection
            upload_fn = "test_policy.pdf"
        else:
            upload_col = None
            upload_fn = ""

        start = time.monotonic()
        try:
            res = drain(answer(
                question,
                upload_collection=upload_col,
                upload_filename=upload_fn,
                mode=test_mode,
            ))
        except Exception as exc:
            res = {"answer": f"ERROR: {exc}", "citations": [], "tool_calls": []}
        latency = round(time.monotonic() - start, 2)

        passed, reason = evaluate(test, res)
        status = "PASS" if passed else "FAIL"
        print(f"{latency}s [{status}]")

        results_list.append({
            "id": tid,
            "category": test["category"],
            "expected": test["expected"],
            "mode": test_mode,
            "question": question,
            "answer": res.get("answer", ""),
            "citations_count": count_citations_pipeline(res),
            "has_upload_cite": has_upload_citation(res),
            "passed": passed,
            "reason": reason,
            "latency_s": latency,
            "timestamp": datetime.now(UTC).isoformat(),
        })

    # Write CSV
    csv_path = SCRIPT_DIR / "m8_test_report.csv"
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
    json_path = SCRIPT_DIR / "m8_test_report.json"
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
