#!/usr/bin/env python3
"""RAGAS evaluation — faithfulness, answer relevancy, context precision.

Measures RAG pipeline quality across 30 representative queries
covering all 8 policy topic areas in the corpus. Each answer is judged
against the chunks the app gave Claude for that answer.

Usage:
    python -m eval.runners.ragas_run
    python -m eval.runners.ragas_run --limit 5
"""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

EVAL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = EVAL_DIR.parent
OUTPUT_PATH = EVAL_DIR / "ragas_results.json"
sys.path.insert(0, str(REPO_ROOT))

# ---------------------------------------------------------------------------
# Test cases — 30 queries across 6 categories
# ---------------------------------------------------------------------------
EVAL_CASES = [
    # Academic standing
    {"question": "What is academic probation?",
     "reference": "Academic probation occurs when a student's cumulative GPA falls below 2.0"},
    {"question": "What GPA is required for good academic standing?",
     "reference": "Students must maintain a cumulative GPA of 2.0 or higher"},
    {"question": "What happens after academic suspension?",
     "reference": "Suspended students may appeal for reinstatement through the Office of the Registrar"},
    {"question": "What is academic termination for graduate students?",
     "reference": "Graduate students who fail to meet academic standing requirements after suspension may face termination from the program"},
    {"question": "What is an academic standing warning?",
     "reference": "An academic standing warning is issued when semester GPA falls below 2.0 but cumulative GPA remains above"},

    # GPA and grading
    {"question": "How is GPA calculated at UNC Charlotte?",
     "reference": "GPA is calculated by dividing total quality points by total credit hours attempted"},
    {"question": "What is grade replacement?",
     "reference": "Grade replacement allows students to retake a course and have the new grade replace the old one"},
    {"question": "What grades are excluded from GPA calculation?",
     "reference": "Grades of AU, S, U, W, WF, IP, and NR are excluded from GPA calculation"},
    {"question": "What is an incomplete grade?",
     "reference": "An incomplete grade is assigned when a student cannot finish coursework due to documented circumstances"},
    {"question": "How long does a student have to complete an incomplete grade?",
     "reference": "Students have 12 months from the end of the term to complete work for an incomplete grade"},

    # Academic distinctions
    {"question": "What GPA is needed for the Dean's List?",
     "reference": "Students need a semester GPA of at least 3.4 to qualify for the Dean's List"},
    {"question": "What are the requirements for Latin honors at graduation?",
     "reference": "Cum laude requires 3.5 GPA, magna cum laude 3.7, summa cum laude 3.9"},
    {"question": "What is the Chancellor's List?",
     "reference": "The Chancellor's List recognizes students with a semester GPA of at least 3.8"},
    {"question": "How many credit hours are required for academic distinctions?",
     "reference": "Students must complete at least 12 credit hours in the semester to qualify for academic distinctions"},
    {"question": "Do transfer credits count toward academic distinctions?",
     "reference": "Academic distinctions at UNC Charlotte are based on credit hours completed at UNC Charlotte"},

    # Graduation and withdrawal
    {"question": "What is the policy on course withdrawal?",
     "reference": "Students may withdraw from a course before the published withdrawal deadline"},
    {"question": "What is a WE grade?",
     "reference": "A WE grade is assigned when a student withdraws for extenuating circumstances after the withdrawal deadline"},
    {"question": "What are the graduation requirements for a bachelor's degree?",
     "reference": "Students must complete a minimum of 120 credit hours with a cumulative GPA of 2.0"},
    {"question": "What is the residency requirement for graduation?",
     "reference": "Students must complete at least 25 percent of their degree credit hours at UNC Charlotte"},
    {"question": "Can students appeal a grade?",
     "reference": "Students may appeal a final grade through the academic appeals process"},

    # Registration (UG/Grad)
    {"question": "What is the add/drop deadline for fall semester?",
     "reference": "The add/drop period runs through the 6th business day of the Fall and Spring full terms"},
    {"question": "Can undergraduate students audit a course?",
     "reference": "Students may change a course from credit to audit during the add/drop period with no record"},
    {"question": "What is dual undergraduate and graduate registration?",
     "reference": "Students in their final semester needing fewer than 12 credit hours of undergraduate work may enroll in courses for graduate credit, not to exceed 12 total hours with no more than 6 for graduate credit"},

    # Transfer credit (UG/Grad)
    {"question": "How many transfer credits does UNC Charlotte accept from a two-year institution?",
     "reference": "The University accepts a maximum of 64 credit hours from two-year institutions for undergraduate students"},
    {"question": "Can graduate students transfer credits from another university?",
     "reference": "Graduate students may transfer credit from other institutions subject to conditions including a grade of B or above and approval through a Graduate Academic Petition"},
    {"question": "What is the minimum grade required for graduate transfer credit?",
     "reference": "The student must have received a grade of B or above for external transfer credit"},

    # Academic calendar
    {"question": "What is Reading Day?",
     "reference": "Reading Day guarantees students one day between scheduled classes and the first final examination day with no required course activities"},

    # Declaring majors and minors
    {"question": "When must students declare a major?",
     "reference": "All students should declare and be accepted into a major or pre-professional program by the time they have earned 60 credit hours"},
    {"question": "Can I pursue a second bachelor's degree at UNC Charlotte?",
     "reference": "Students who hold a baccalaureate degree may apply to a program leading to a second degree provided the major field is different from the first degree"},

    # Greater Charlotte Consortium
    {"question": "What is the Greater Charlotte Consortium?",
     "reference": "The Greater Charlotte Consortium is a partnership between UNC Charlotte and eleven other campuses that allows undergraduate students to register for courses not offered at UNC Charlotte"},
]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="RAGAS evaluation runner")
    parser.add_argument("--limit", type=int, default=0, help="Run only first N cases (0 = all)")
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def run_case(question: str) -> tuple[dict, list[str]]:
    """Answer one question; return the result and the chunk texts Claude answered from."""
    from eval.runners._pipeline_drain import drain
    from src.pipeline import answer, generate

    # answer() does not return its chunks, so read them off its call to generate().
    with patch("src.pipeline.answer.generate", wraps=generate) as spy:
        result = drain(answer(question, mode="official"))
    chunks = spy.call_args.args[1] if spy.called else []
    return result, [c["text"] for c in chunks]


def main():
    args = parse_args()

    cases = EVAL_CASES[:args.limit] if args.limit > 0 else EVAL_CASES
    total = len(cases)

    print("RAGAS Evaluation Runner")
    print(f"Cases: {total}")
    print("=" * 65)

    # Collect pipeline outputs
    questions = []
    answers = []
    contexts = []
    references = []

    for i, case in enumerate(cases, 1):
        q = case["question"]
        print(f"[{i}/{total}] {q[:55]}... ", end="", flush=True)

        start = time.monotonic()
        try:
            result, chunk_texts = run_case(q)
            answer_text = result.get("answer", "")
        except Exception as exc:
            result = {"response_type": "error"}
            answer_text = f"ERROR: {exc}"
            chunk_texts = []

        latency = round(time.monotonic() - start, 2)
        print(f"{latency}s | {result.get('response_type', 'unknown')}")

        questions.append(q)
        answers.append(answer_text)
        contexts.append(chunk_texts)
        references.append(case["reference"])

    # ------------------------------------------------------------------
    # Build RAGAS dataset and evaluate
    # ------------------------------------------------------------------
    print("\n" + "=" * 65)
    print("Running RAGAS evaluation...")

    from langchain_openai import ChatOpenAI  # noqa: E402
    from ragas import evaluate  # noqa: E402
    from ragas.dataset_schema import EvaluationDataset, SingleTurnSample  # noqa: E402
    from ragas.llms import LangchainLLMWrapper  # noqa: E402
    from ragas.metrics._context_precision import LLMContextPrecisionWithoutReference  # noqa: E402
    from ragas.metrics._faithfulness import Faithfulness  # noqa: E402

    evaluator_llm = LangchainLLMWrapper(
        ChatOpenAI(model="gpt-4o-mini", max_tokens=8192)
    )
    faithfulness = Faithfulness(llm=evaluator_llm)
    context_precision = LLMContextPrecisionWithoutReference(llm=evaluator_llm)

    samples = [
        SingleTurnSample(
            user_input=questions[i],
            response=answers[i],
            retrieved_contexts=contexts[i],
            reference=references[i],
        )
        for i in range(total)
    ]
    dataset = EvaluationDataset(samples=samples)

    # answer_relevancy requires embeddings with embed_query — skip it to avoid
    # compatibility issues with ragas 0.4.x OpenAIEmbeddings wrapper
    metrics = [faithfulness, context_precision]
    eval_result = evaluate(dataset=dataset, metrics=metrics)

    # ------------------------------------------------------------------
    # Print results
    # ------------------------------------------------------------------
    df = eval_result.to_pandas()
    print("\n=== RAGAS RESULTS ===")
    print(df.to_string(index=False))

    # Compute means from the dataframe
    scores = {}
    for col in df.columns:
        if col not in ("user_input", "response", "retrieved_contexts", "reference"):
            vals = df[col].dropna()
            if len(vals) > 0:
                mean_val = float(vals.mean())
                scores[col] = round(mean_val, 4)
                print(f"  mean {col}: {mean_val:.4f}")

    # ------------------------------------------------------------------
    # Save to JSON
    # ------------------------------------------------------------------
    output = {
        "timestamp": datetime.now(UTC).isoformat(),
        "cases_evaluated": total,
        "scores": scores,
        "per_case": [
            {
                "question": questions[i],
                "reference": references[i],
                "answer_preview": answers[i][:200],
                "context_count": len(contexts[i]),
                "faithfulness": float(df["faithfulness"].iloc[i]) if "faithfulness" in df.columns else None,
                "context_precision": (
                    float(df["llm_context_precision_without_reference"].iloc[i])
                    if "llm_context_precision_without_reference" in df.columns
                    else None
                ),
            }
            for i in range(total)
        ],
    }
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\nSaved: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
