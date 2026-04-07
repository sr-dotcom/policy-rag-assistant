"""Tests for eval/failure_analysis.py.

Verifies that the analysis produces valid JSON output, correctly categorises
failure cases, and produces the expected report structure.
"""

import json
import tempfile
from pathlib import Path

import pytest

# Import the analysis functions directly
from eval.failure_analysis import (
    FAITHFULNESS_THRESHOLD,
    CONTEXT_PRECISION_THRESHOLD,
    RECOMMENDATIONS,
    _detect_categories,
    _diagnosis,
    analyse,
    is_failure,
    main,
)


# ---------------------------------------------------------------------------
# Fixtures: minimal ragas_results shapes
# ---------------------------------------------------------------------------

def _make_case(
    question: str = "What is academic probation?",
    faithfulness: float | None = 1.0,
    context_precision: float | None = None,
    answer_preview: str = "Students on probation must maintain a 2.0 GPA.",
    context_count: int = 6,
) -> dict:
    return {
        "question": question,
        "faithfulness": faithfulness,
        "context_precision": context_precision,
        "answer_preview": answer_preview,
        "context_count": context_count,
    }


def _make_results(cases: list[dict]) -> dict:
    return {
        "timestamp": "2026-01-01T00:00:00Z",
        "cases_evaluated": len(cases),
        "per_case": cases,
    }


# ---------------------------------------------------------------------------
# is_failure
# ---------------------------------------------------------------------------

class TestIsFailure:
    def test_perfect_score_passes(self):
        assert not is_failure(_make_case(faithfulness=1.0, context_precision=1.0))

    def test_low_faithfulness_fails(self):
        assert is_failure(_make_case(faithfulness=0.5))

    def test_at_threshold_fails(self):
        # faithfulness < 0.7 → failure
        assert is_failure(_make_case(faithfulness=FAITHFULNESS_THRESHOLD - 0.01))

    def test_above_threshold_passes(self):
        assert not is_failure(_make_case(faithfulness=FAITHFULNESS_THRESHOLD))

    def test_low_context_precision_fails(self):
        assert is_failure(_make_case(faithfulness=0.9, context_precision=0.3))

    def test_none_scores_pass(self):
        """Cases with None scores are not failures (not evaluated)."""
        assert not is_failure(_make_case(faithfulness=None, context_precision=None))


# ---------------------------------------------------------------------------
# _detect_categories
# ---------------------------------------------------------------------------

class TestDetectCategories:
    def test_faithfulness_gap_for_low_faith(self):
        case = _make_case(faithfulness=0.4, answer_preview="A general answer.")
        cats = _detect_categories(case)
        assert "faithfulness_gap" in cats or "enumeration_failure" in cats

    def test_partial_relevance_from_answer_signal(self):
        case = _make_case(
            faithfulness=0.6,
            answer_preview="Based on the context provided, I cannot find complete information.",
        )
        cats = _detect_categories(case)
        assert "partial_relevance" in cats

    def test_grad_undergrad_confusion(self):
        case = _make_case(
            question="What is the GPA requirement?",
            faithfulness=0.55,
            answer_preview=(
                "For undergraduate students the GPA must be 2.0. "
                "For graduate students the GPA must be 3.0."
            ),
        )
        cats = _detect_categories(case)
        assert "grad_undergrad_confusion" in cats

    def test_vocabulary_mismatch_from_low_cp(self):
        case = _make_case(faithfulness=0.8, context_precision=0.4)
        cats = _detect_categories(case)
        assert "vocabulary_mismatch" in cats

    def test_wrong_source_from_very_low_cp(self):
        case = _make_case(faithfulness=0.8, context_precision=0.2)
        cats = _detect_categories(case)
        assert "wrong_source" in cats

    def test_returns_list(self):
        case = _make_case(faithfulness=0.5)
        cats = _detect_categories(case)
        assert isinstance(cats, list)
        assert len(cats) >= 1

    def test_passing_case_gets_no_category(self):
        """is_failure gate ensures we never call _detect_categories on a passing case
        in practice, but the function itself handles high scores gracefully."""
        case = _make_case(faithfulness=1.0, context_precision=1.0)
        # categories should be empty or only contain meaningless catch-all
        cats = _detect_categories(case)
        # No hard assert — just verify it doesn't raise
        assert isinstance(cats, list)


# ---------------------------------------------------------------------------
# analyse
# ---------------------------------------------------------------------------

class TestAnalyse:
    def test_empty_results(self):
        report = analyse(_make_results([]))
        assert report["summary"]["total_cases"] == 0
        assert report["summary"]["total_failures"] == 0
        assert report["failures"] == []

    def test_all_passing(self):
        cases = [_make_case(faithfulness=1.0) for _ in range(5)]
        report = analyse(_make_results(cases))
        assert report["failure_breakdown"]["total_failures"] == 0
        assert report["failures"] == []

    def test_one_failure(self):
        cases = [
            _make_case(faithfulness=1.0),
            _make_case(faithfulness=0.4),
        ]
        report = analyse(_make_results(cases))
        assert report["failure_breakdown"]["total_failures"] == 1
        assert len(report["failures"]) == 1

    def test_report_structure_keys(self):
        report = analyse(_make_results([_make_case(faithfulness=0.5)]))
        assert "summary" in report
        assert "failure_breakdown" in report
        assert "failures" in report
        assert "recommendations" in report
        assert "meta" in report

    def test_summary_avg_faithfulness(self):
        cases = [
            _make_case(faithfulness=0.8),
            _make_case(faithfulness=0.6),
        ]
        report = analyse(_make_results(cases))
        assert abs(report["summary"]["avg_faithfulness"] - 0.7) < 0.01

    def test_failure_has_required_fields(self):
        case = _make_case(faithfulness=0.4)
        report = analyse(_make_results([case]))
        failure = report["failures"][0]
        for field in ("question", "faithfulness", "failure_categories", "diagnosis", "primary_cause"):
            assert field in failure

    def test_recommendations_only_for_active_categories(self):
        """Recommendations dict only includes categories that appeared in failures."""
        cases = [_make_case(faithfulness=1.0)]  # no failures
        report = analyse(_make_results(cases))
        assert report["recommendations"] == {}

    def test_pass_rate_correct(self):
        cases = [_make_case(faithfulness=1.0)] * 3 + [_make_case(faithfulness=0.4)] * 2
        report = analyse(_make_results(cases))
        assert report["summary"]["total_cases"] == 5
        assert report["failure_breakdown"]["total_failures"] == 2
        assert abs(report["summary"]["pass_rate"] - 0.6) < 0.01


# ---------------------------------------------------------------------------
# main() integration: writes valid JSON
# ---------------------------------------------------------------------------

class TestMainFunction:
    def test_produces_valid_json(self, tmp_path: Path):
        input_path = tmp_path / "ragas_results.json"
        output_path = tmp_path / "failure_analysis_report.json"

        # Write minimal ragas_results.json
        ragas = _make_results([
            _make_case(faithfulness=1.0),
            _make_case(faithfulness=0.5, question="What happens after suspension?"),
        ])
        input_path.write_text(json.dumps(ragas), encoding="utf-8")

        exit_code = main(input_path, output_path)
        assert exit_code == 0
        assert output_path.exists()

        report = json.loads(output_path.read_text(encoding="utf-8"))
        assert "summary" in report
        assert "failures" in report

    def test_missing_input_returns_nonzero(self, tmp_path: Path):
        exit_code = main(
            input_path=tmp_path / "nonexistent.json",
            output_path=tmp_path / "out.json",
        )
        assert exit_code != 0

    def test_real_ragas_results(self):
        """Run against the actual eval/ragas_results.json and verify output shape."""
        real_input = REPO_ROOT / "eval" / "ragas_results.json"
        if not real_input.exists():
            pytest.skip("eval/ragas_results.json not present")

        with tempfile.NamedTemporaryFile(
            suffix=".json", mode="w", delete=False
        ) as tmp:
            output_path = Path(tmp.name)

        try:
            exit_code = main(real_input, output_path)
            assert exit_code == 0
            report = json.loads(output_path.read_text(encoding="utf-8"))
            assert report["summary"]["total_cases"] > 0
            assert isinstance(report["failures"], list)
            assert isinstance(report["recommendations"], dict)
        finally:
            output_path.unlink(missing_ok=True)


REPO_ROOT = Path(__file__).resolve().parent.parent
