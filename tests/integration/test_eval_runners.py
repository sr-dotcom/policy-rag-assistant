"""Tests for eval/runners: file paths, report files, RAGAS contexts, recall. No API calls."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from eval.runners import golden_run, ragas_run, retrieval_run
from src.pipeline.scope import ScopeResult

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("runner", [golden_run, retrieval_run, ragas_run])
def test_runner_finds_the_repo_root(runner):
    """The workflows run these files as scripts, so `src` and `eval` must be importable."""
    assert runner.REPO_ROOT == REPO_ROOT


@pytest.mark.parametrize(
    ("workflow", "report"),
    [
        ("golden-tests.yml", golden_run.RESULTS_DIR / "golden_latest.json"),
        ("ragas.yml", ragas_run.OUTPUT_PATH),
    ],
)
def test_report_lands_where_the_workflow_reads_it(workflow, report):
    text = (REPO_ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    assert report.relative_to(REPO_ROOT).as_posix() in text


def test_golden_run_reads_every_case_and_writes_its_report(tmp_path, monkeypatch):
    monkeypatch.setattr(golden_run, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["golden_run"])
    refusal = ScopeResult(label="out_of_scope_refusal", response="Please contact the office.")

    with patch("src.pipeline.answer.scope", return_value=refusal):
        golden_run.main()

    cases = json.loads(golden_run.CASES_PATH.read_text(encoding="utf-8"))["tests"]
    report = json.loads((tmp_path / "golden_latest.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in report] == [case["id"] for case in cases]
    assert (tmp_path / "golden_latest.csv").exists()


def test_retrieval_run_reads_every_case_and_writes_its_report(tmp_path, monkeypatch):
    monkeypatch.setattr(retrieval_run, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["retrieval_run"])
    found = {"chunks": [{"source_id": "grading-ug"}]}

    with patch("src.retrieval.retrieve_policy_chunks", return_value=found):
        retrieval_run.main()

    cases = json.loads(retrieval_run.CASES_PATH.read_text(encoding="utf-8"))["tests"]
    report = json.loads((tmp_path / "retrieval_latest.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in report] == [case["id"] for case in cases]
    assert (tmp_path / "retrieval_latest.csv").exists()
