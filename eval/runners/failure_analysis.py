"""RAGAS failure analysis: categorise low-scoring cases and produce a report.

Loads ragas_results.json, flags cases where faithfulness < 0.7 or
context_precision < 0.5, categorises each failure by root cause, and
writes failure_analysis_report.json with:
  - per-failure details (question, scores, failure_categories, diagnosis)
  - aggregate counts by category
  - specific recommendations per category
  - a retrieval_vs_generation breakdown

Failure categories:
  - vocabulary_mismatch: query terminology differs from chunk wording
  - partial_relevance:   retrieved chunks cover the topic but not the specific aspect asked
  - wrong_source:        chunks from unrelated source dominated retrieval
  - grad_undergrad_confusion: answer blends graduate and undergraduate rules
  - enumeration_failure: policy lists multiple items but answer omits some
  - not_enough_context:  retrieved chunks lack the specific policy detail
  - faithfulness_gap:    answer makes claims not directly supported by context

Usage:
    python eval/failure_analysis.py [--input PATH] [--output PATH]

Defaults: eval/ragas_results.json → eval/results/failure_analysis_latest.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = REPO_ROOT / "eval" / "ragas_results.json"
DEFAULT_OUTPUT = REPO_ROOT / "eval" / "failure_analysis_report.json"

# Thresholds — flags a case as a failure if any score is below these
FAITHFULNESS_THRESHOLD: float = 0.7
CONTEXT_PRECISION_THRESHOLD: float = 0.5

# ─────────────────────────────────────────────────────────────────────────────
# Heuristic detection helpers
# ─────────────────────────────────────────────────────────────────────────────

_GRAD_UNDERGRAD_RE = re.compile(
    r"\b(graduate|master'?s|doctoral|phd|undergraduate|bachelor'?s)\b",
    re.IGNORECASE,
)

# Keywords that indicate a policy enumerates multiple items
_ENUMERATION_SIGNALS = [
    "requirements", "must", "following", "criteria", "list", "items",
    "steps", "conditions", "options", "grades",
]

# Phrases that appear when the answer acknowledges it couldn't find something
_PARTIAL_COVERAGE_SIGNALS = [
    "based on available", "cannot find", "not found", "no information",
    "does not contain", "does not cover", "based on the context",
    "the provided context", "from the context",
]


def _detect_categories(case: dict) -> list[str]:
    """Heuristically assign one or more failure categories to a case.

    Uses the question, answer preview, and score values. These are
    heuristics — they are directionally correct, not exhaustive.
    """
    question: str = case.get("question", "").lower()
    answer: str = case.get("answer_preview", "").lower()
    faithfulness: float | None = case.get("faithfulness")
    context_precision: float | None = case.get("context_precision")

    categories: list[str] = []

    # 1. Grad/undergrad confusion — answer blends policies for different populations
    q_pop = _GRAD_UNDERGRAD_RE.findall(case.get("question", ""))
    a_pop = _GRAD_UNDERGRAD_RE.findall(case.get("answer_preview", ""))
    if len(set(p.lower() for p in a_pop)) >= 2 and len(set(p.lower() for p in q_pop)) <= 1:
        categories.append("grad_undergrad_confusion")

    # 2. Enumeration failure — policy lists items but faithfulness is low
    has_enum_signal = any(w in question for w in _ENUMERATION_SIGNALS)
    if has_enum_signal and faithfulness is not None and faithfulness < 0.65:
        categories.append("enumeration_failure")

    # 3. Partial relevance — answer explicitly hedges or acknowledges limited context
    if any(sig in answer for sig in _PARTIAL_COVERAGE_SIGNALS):
        categories.append("partial_relevance")

    # 4. Faithfulness gap — high-level faithfulness issue not covered above
    if faithfulness is not None and faithfulness < FAITHFULNESS_THRESHOLD:
        if "faithfulness_gap" not in categories and "enumeration_failure" not in categories:
            categories.append("faithfulness_gap")

    # 5. Vocabulary mismatch — low context precision suggests wrong chunks
    if context_precision is not None and context_precision < CONTEXT_PRECISION_THRESHOLD:
        categories.append("vocabulary_mismatch")

    # 6. Catch-all — context precision very low → wrong source dominated
    if context_precision is not None and context_precision < 0.3:
        categories.append("wrong_source")

    # 7. Not enough context — low context_precision + faithfulness < 0.5
    if (
        context_precision is not None and context_precision < 0.5
        and faithfulness is not None and faithfulness < 0.5
        and "wrong_source" not in categories
    ):
        categories.append("not_enough_context")

    return categories if categories else ["faithfulness_gap"]


def _diagnosis(case: dict, categories: list[str]) -> str:
    """Generate a human-readable one-sentence diagnosis."""
    q = case.get("question", "")
    faith = case.get("faithfulness")
    cp = case.get("context_precision")
    score_str = f"faithfulness={faith:.3f}" if faith is not None else ""
    if cp is not None:
        score_str += f", context_precision={cp:.3f}"

    if "grad_undergrad_confusion" in categories:
        return (
            f"'{q}' — answer blends graduate and undergraduate rules "
            f"without clearly distinguishing populations ({score_str})."
        )
    if "enumeration_failure" in categories:
        return (
            f"'{q}' — policy likely enumerates multiple items but answer "
            f"omits some, reducing faithfulness ({score_str})."
        )
    if "vocabulary_mismatch" in categories:
        return (
            f"'{q}' — query vocabulary may not match chunk terminology, "
            f"retrieving lower-precision context ({score_str})."
        )
    if "wrong_source" in categories:
        return (
            f"'{q}' — context precision very low, suggesting chunks from "
            f"the wrong source dominated retrieval ({score_str})."
        )
    if "partial_relevance" in categories:
        return (
            f"'{q}' — retrieved context partially relevant; answer "
            f"correctly hedges but coverage is incomplete ({score_str})."
        )
    if "not_enough_context" in categories:
        return (
            f"'{q}' — both scores low; policy detail missing from corpus "
            f"or query failed to retrieve the right chunks ({score_str})."
        )
    return f"'{q}' — answer faithfulness below threshold ({score_str})."


# ─────────────────────────────────────────────────────────────────────────────
# Recommendations by category
# ─────────────────────────────────────────────────────────────────────────────

RECOMMENDATIONS: dict[str, str] = {
    "grad_undergrad_confusion": (
        "Add system prompt Rule 6 (now present): explicitly instruct the model to "
        "distinguish undergraduate vs graduate policies in every answer. "
        "Also ensure ingest chunks from provost_grading_graduate.txt and "
        "provost_grading_undergraduate.txt are not interleaved in the same retrieval batch."
    ),
    "enumeration_failure": (
        "RAGAS faithfulness scoring penalises answers that enumerate fewer items than "
        "the context contains. This is partly a RAGAS scoring artefact — the model "
        "correctly summarises but RAGAS counts omitted list items as unfaithful. "
        "Mitigation: ensure DEFAULT_TOP_K >= 6 so all relevant chunks are retrieved, "
        "and keep the system prompt Rule 1 completeness instruction ("
        "'your response MUST include every item found across ALL provided passages')."
    ),
    "partial_relevance": (
        "The retrieved context covers the topic partially. The new graduated confidence "
        "system (confidence='good' with hedging addendum) addresses this by explicitly "
        "instructing the model to state what is not covered. "
        "System prompt Rule 8 (now present) provides the same instruction."
    ),
    "vocabulary_mismatch": (
        "Query terminology differs from policy document vocabulary. "
        "Addressed by: (1) BM25 hybrid retrieval in retrieve_policy_chunks_hybrid(), "
        "(2) colloquial synonym map in COLLOQUIAL_SOURCE_MAP + _detect_boosted_titles(), "
        "(3) context-aware query refinement in _build_refinement_prompt() when "
        "best_distance > WEAK_RETRIEVAL_THRESHOLD."
    ),
    "wrong_source": (
        "Retrieval pulled chunks from a source that discusses adjacent topics. "
        "The source-title keyword boost + colloquial synonym map should reduce this. "
        "Consider reviewing the query formulation for this case specifically — "
        "the tool-selection LLM may have produced a query that is too generic."
    ),
    "not_enough_context": (
        "Both faithfulness and context precision are low, suggesting the relevant "
        "policy detail is absent from the corpus or query refinement did not help. "
        "Action: check whether the policy text for this question is in data/sources/. "
        "If absent, add the source to data/source_registry.csv and re-ingest."
    ),
    "faithfulness_gap": (
        "Answer makes claims not directly traceable to retrieved context. "
        "This can occur when the model draws on training knowledge instead of context. "
        "The system prompt Rule 1 grounding constraint and temperature=0 mitigate this. "
        "For persistent cases, review whether the retrieved chunks actually contain "
        "the policy detail needed to answer the question."
    ),
}


# ─────────────────────────────────────────────────────────────────────────────
# Main analysis
# ─────────────────────────────────────────────────────────────────────────────

def is_failure(case: dict) -> bool:
    """Return True if the case meets the failure threshold."""
    faith = case.get("faithfulness")
    cp = case.get("context_precision")
    if faith is not None and faith < FAITHFULNESS_THRESHOLD:
        return True
    if cp is not None and cp < CONTEXT_PRECISION_THRESHOLD:
        return True
    return False


def analyse(results: dict) -> dict:
    """Run failure analysis on a ragas_results dict.

    Returns a structured report dict suitable for JSON serialisation.
    """
    per_case = results.get("per_case", [])
    total_cases = len(per_case)
    total_failures = 0

    failures: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {}
    retrieval_failures = 0
    generation_failures = 0

    for case in per_case:
        if not is_failure(case):
            continue

        total_failures += 1
        categories = _detect_categories(case)
        diagnosis = _diagnosis(case, categories)

        # Classify as retrieval vs generation problem
        is_retrieval = any(
            c in categories for c in ("vocabulary_mismatch", "wrong_source", "not_enough_context")
        )
        is_generation = any(
            c in categories for c in ("grad_undergrad_confusion", "enumeration_failure", "faithfulness_gap")
        )
        # partial_relevance can be either; assign to retrieval as primary cause
        if "partial_relevance" in categories:
            is_retrieval = True

        if is_retrieval:
            retrieval_failures += 1
        if is_generation:
            generation_failures += 1

        for cat in categories:
            category_counts[cat] = category_counts.get(cat, 0) + 1

        failures.append({
            "question": case.get("question", ""),
            "faithfulness": case.get("faithfulness"),
            "context_precision": case.get("context_precision"),
            "answer_preview": case.get("answer_preview", "")[:200],
            "context_count": case.get("context_count", 0),
            "failure_categories": categories,
            "diagnosis": diagnosis,
            "primary_cause": "retrieval" if is_retrieval else "generation",
        })

    # Recommendations for categories that actually appear
    active_recommendations = {
        cat: RECOMMENDATIONS[cat]
        for cat in category_counts
        if cat in RECOMMENDATIONS
    }

    # Aggregate scores
    all_faith = [c["faithfulness"] for c in per_case if c.get("faithfulness") is not None]
    all_cp = [c["context_precision"] for c in per_case if c.get("context_precision") is not None]

    return {
        "summary": {
            "total_cases": total_cases,
            "total_failures": total_failures,
            "pass_rate": round(1.0 - total_failures / total_cases, 4) if total_cases else 0.0,
            "avg_faithfulness": round(sum(all_faith) / len(all_faith), 4) if all_faith else None,
            "avg_context_precision": round(sum(all_cp) / len(all_cp), 4) if all_cp else None,
            "thresholds_used": {
                "faithfulness": FAITHFULNESS_THRESHOLD,
                "context_precision": CONTEXT_PRECISION_THRESHOLD,
            },
        },
        "failure_breakdown": {
            "total_failures": total_failures,
            "retrieval_problems": retrieval_failures,
            "generation_problems": generation_failures,
            "mixed_problems": max(0, retrieval_failures + generation_failures - total_failures),
            "by_category": category_counts,
        },
        "failures": failures,
        "recommendations": active_recommendations,
        "meta": {
            "ragas_timestamp": results.get("timestamp", ""),
            "cases_evaluated": results.get("cases_evaluated", total_cases),
        },
    }


def main(input_path: Path, output_path: Path) -> int:
    if not input_path.exists():
        print(f"ERROR: input file not found: {input_path}", file=sys.stderr)
        return 1

    raw = json.loads(input_path.read_text(encoding="utf-8"))
    report = analyse(raw)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Human-readable summary to stdout
    s = report["summary"]
    fb = report["failure_breakdown"]
    print(f"\n{'='*60}")
    print("RAGAS Failure Analysis Report")
    print(f"{'='*60}")
    print(f"Total cases evaluated : {s['total_cases']}")
    print(f"Pass rate             : {s['pass_rate']:.1%}")
    print(f"Avg faithfulness      : {s['avg_faithfulness']}")
    print(f"Avg context precision : {s['avg_context_precision']}")
    print(f"\nFailures              : {fb['total_failures']}")
    print(f"  Retrieval problems  : {fb['retrieval_problems']}")
    print(f"  Generation problems : {fb['generation_problems']}")
    print("\nFailures by category:")
    for cat, count in sorted(fb["by_category"].items(), key=lambda x: -x[1]):
        pct = 100 * count / s["total_cases"] if s["total_cases"] else 0
        print(f"  {cat:<30} {count:>3}  ({pct:.0f}% of all cases)")
    print(f"\nReport written to: {output_path}")
    print(f"{'='*60}\n")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analyse RAGAS evaluation failures.")
    parser.add_argument(
        "--input", type=Path, default=DEFAULT_INPUT,
        help=f"Path to ragas_results.json (default: {DEFAULT_INPUT})",
    )
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT,
        help=f"Path for failure_analysis_report.json (default: {DEFAULT_OUTPUT})",
    )
    args = parser.parse_args()
    sys.exit(main(args.input, args.output))
