"""Tests for eval/runners: file paths, report files, RAGAS contexts, recall. No API calls."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from eval.runners import golden_run, ragas_run, retrieval_run
from src.pipeline.assess import Confidence
from src.pipeline.emit import MetaEvent
from src.pipeline.retrieve import RetrieveResult
from src.pipeline.scope import ScopeResult, scope

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("runner", [golden_run, retrieval_run, ragas_run])
def test_runner_finds_the_repo_root(runner):
    """The workflows run these files as scripts, so `src` and `eval` must be importable."""
    assert runner.REPO_ROOT == REPO_ROOT


@pytest.mark.parametrize(
    ("workflow", "path"),
    [
        ("golden-tests.yml", golden_run.CASES_PATH),
        ("golden-tests.yml", golden_run.RESULTS_DIR / "golden_latest.json"),
        ("ragas.yml", ragas_run.OUTPUT_PATH),
    ],
)
def test_workflow_reads_the_files_the_runner_uses(workflow, path):
    text = (REPO_ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    assert path.relative_to(REPO_ROOT).as_posix() in text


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


def test_some_off_topic_golden_questions_get_past_the_keyword_list():
    """The keyword list answers C14-C16 by itself. C25-C28 reach search and Claude."""
    cases = json.loads(golden_run.CASES_PATH.read_text(encoding="utf-8"))["tests"]
    off_topic = [case for case in cases if case["category"] == "C_not_found"]
    reach_search = [case["id"] for case in off_topic if scope(case["question"]) is None]
    assert reach_search == ["C25", "C26", "C27", "C28"]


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


def _search(*texts):
    """Stand-in for retrieve(): yields its MetaEvent, then returns these chunks."""
    chunks = [
        {"text": text, "source_title": "Grading Policy", "source_id": "grading-ug",
         "section": "Incomplete", "page_or_anchor": "", "distance": 0.5}
        for text in texts
    ]
    yield MetaEvent(citations=[], retrieval_meta={}, tool_calls=[], response_type="answer")
    return RetrieveResult(chunks=chunks, retrieval_meta={}, prompt_addendum="", tool_call_info={})


def test_ragas_contexts_are_the_chunks_claude_answered_from():
    """A weak first search is replaced by a refined one, so RAGAS must judge against the second."""
    tool_use = SimpleNamespace(name="retrieve_policy_chunks", id="t1", input={"query": "first"})
    claude = MagicMock()
    claude.messages.stream.return_value.__enter__.return_value.text_stream = ["An answer."]

    with (
        patch("src.pipeline.answer.scope", return_value=None),
        patch("src.pipeline.answer.make_tool_selection_call"),
        patch("src.pipeline.answer.parse_tool_response", return_value=(tool_use, {})),
        patch("src.pipeline.answer.retrieve", side_effect=[_search("weak"), _search("good 1", "good 2")]),
        patch("src.pipeline.answer.assess", side_effect=[Confidence.LOW, Confidence.HIGH]),
        patch("src.pipeline.answer.refine", return_value="second"),
        patch("src.pipeline.generate.get_anthropic_client", return_value=claude),
        patch("src.pipeline.generate.generate_follow_up_suggestions", return_value=[]),
    ):
        result, contexts = ragas_run.run_case("What is an Incomplete grade?")

    assert result["answer"] == "An answer."
    assert contexts == ["good 1", "good 2"]
    sent_to_claude = str(claude.messages.stream.call_args)
    assert all(text in sent_to_claude for text in contexts)
    assert "weak" not in sent_to_claude


def test_ragas_contexts_are_empty_when_claude_was_not_asked():
    refusal = ScopeResult(label="out_of_scope_refusal", response="Please contact the office.")
    with patch("src.pipeline.answer.scope", return_value=refusal):
        _, contexts = ragas_run.run_case("When is tuition due?")
    assert contexts == []


def test_readme_recall_matches_the_saved_run():
    """Questions with no right document always score recall 1.0, so the README leaves them out."""
    saved = json.loads((retrieval_run.RESULTS_DIR / "retrieval_latest.json").read_text(encoding="utf-8"))
    rows = retrieval_run.with_right_document(saved)
    recall = sum(row["recall"] for row in rows) / len(rows)

    assert all(row["recall"] == 1.0 for row in saved if row not in rows)
    assert f"{recall:.3f} on {len(rows)} questions" in (REPO_ROOT / "README.md").read_text(encoding="utf-8")
