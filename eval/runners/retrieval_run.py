#!/usr/bin/env python3
"""Phase 4 — Retrieval precision@k / recall@k evaluation runner.

Calls retrieve_policy_chunks() directly: embedding search alone, no BM25, no
scope gate, no Claude. Needs OPENAI_API_KEY for the query embeddings. A hit is
the right document in the top k, not the right passage.
53 queries, 5 of them with no right document in the corpus.

With --hybrid it measures the search of the app instead: embeddings and BM25, the
app's own top_k, and its audience filter. The result goes into its own file.

Usage:
    python -m eval.runners.retrieval_run              # full run
    python -m eval.runners.retrieval_run --hybrid     # the search of the app
    python -m eval.runners.retrieval_run --limit 10   # first 10 cases only
"""
import argparse
import csv
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = EVAL_DIR.parent
CASES_PATH = EVAL_DIR / "cases" / "retrieval_53.json"
RESULTS_DIR = EVAL_DIR / "results"
sys.path.insert(0, str(REPO_ROOT))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args():
    parser = argparse.ArgumentParser(
        description="Phase 4 retrieval precision@k / recall@k runner"
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="Run only first N cases (0 = all)"
    )
    parser.add_argument(
        "--hybrid", action="store_true", help="Measure the search of the app, not embeddings alone"
    )
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def compute_precision_recall(
    retrieved_source_ids: list, expected_source_ids: list
) -> tuple:
    """
    retrieved_source_ids: deduplicated source_ids from retrieve_policy_chunks() result
    expected_source_ids: ground-truth source_ids from eval case
    """
    if not expected_source_ids:
        # not_found case: precision=1.0 if nothing retrieved, else 0.0
        precision = 1.0 if not retrieved_source_ids else 0.0
        recall = 1.0  # nothing to find — trivially satisfied
        return precision, recall

    retrieved_set = set(retrieved_source_ids)
    expected_set = set(expected_source_ids)
    hits = retrieved_set & expected_set

    precision = len(hits) / len(retrieved_set) if retrieved_set else 0.0
    recall = len(hits) / len(expected_set)
    return precision, recall


def with_right_document(results: list[dict]) -> list[dict]:
    """Leave out queries with no right document: their recall is always 1.0."""
    return [r for r in results if json.loads(r["expected_source_ids"])]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    args = parse_args()

    # Load eval cases
    with open(CASES_PATH, encoding="utf-8") as f:
        data = json.load(f)
    cases = data["tests"]
    if args.limit > 0:
        cases = cases[: args.limit]

    # Import retrieval (loads .env, connects to Chroma)
    from src.constants import DEFAULT_TOP_K  # noqa: E402
    from src.retrieval import retrieve_policy_chunks, retrieve_policy_chunks_hybrid  # noqa: E402

    search = retrieve_policy_chunks_hybrid if args.hybrid else retrieve_policy_chunks
    report = "retrieval_hybrid_latest" if args.hybrid else "retrieval_latest"

    total = len(cases)
    print("Phase 4 Retrieval Eval Runner (precision@k / recall@k)")
    print(f"Cases: {total}")
    print("=" * 65)

    results = []
    for i, case in enumerate(cases, 1):
        cid = case["id"]
        query = case["query"]
        top_k = DEFAULT_TOP_K if args.hybrid else case.get("top_k", data.get("default_top_k", 4))
        expected = case["expected_source_ids"]
        category = case["category"]

        print(f"[{i}/{total}] {cid}: {query[:55]}... ", end="", flush=True)

        start = time.monotonic()
        try:
            result = search(query, top_k=top_k)
            retrieved_ids = list(
                dict.fromkeys(c["source_id"] for c in result["chunks"])
            )
        except Exception as exc:
            retrieved_ids = []
            print(f"ERROR: {exc}")
        latency = round(time.monotonic() - start, 2)

        precision, recall = compute_precision_recall(retrieved_ids, expected)
        print(f"{latency}s  P={precision:.2f}  R={recall:.2f}")

        results.append(
            {
                "id": cid,
                "category": category,
                "query": query,
                "expected_source_ids": json.dumps(expected),
                "retrieved_source_ids": json.dumps(retrieved_ids),
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "top_k": top_k,
                "latency_s": latency,
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )

    # ------------------------------------------------------------------
    # Write CSV
    # ------------------------------------------------------------------
    fieldnames = [
        "id",
        "category",
        "query",
        "expected_source_ids",
        "retrieved_source_ids",
        "precision",
        "recall",
        "top_k",
        "latency_s",
        "timestamp",
    ]
    csv_path = RESULTS_DIR / f"{report}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    # ------------------------------------------------------------------
    # Write JSON
    # ------------------------------------------------------------------
    json_path = RESULTS_DIR / f"{report}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    # ------------------------------------------------------------------
    # Terminal summary
    # ------------------------------------------------------------------
    print("=" * 65)
    print(f"Saved: {csv_path}")
    print(f"Saved: {json_path}")
    print()
    print("=== SUMMARY ===")
    print(f"Total: {total}")

    # Per-category breakdown
    categories = sorted(set(r["category"] for r in results))
    for cat in categories:
        cat_rows = [r for r in results if r["category"] == cat]
        avg_p = sum(r["precision"] for r in cat_rows) / len(cat_rows)
        avg_r = sum(r["recall"] for r in cat_rows) / len(cat_rows)
        print(
            f"  {cat}: precision={avg_p:.3f}, recall={avg_r:.3f} ({len(cat_rows)} queries)"
        )

    for label, rows in (("overall", results), ("with a right document", with_right_document(results))):
        avg_p = sum(r["precision"] for r in rows) / len(rows)
        avg_r = sum(r["recall"] for r in rows) / len(rows)
        print(f"  {label}: precision={avg_p:.3f}, recall={avg_r:.3f} ({len(rows)} queries)")


if __name__ == "__main__":
    main()
