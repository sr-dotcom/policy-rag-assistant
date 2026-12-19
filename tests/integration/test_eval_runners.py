"""Tests for eval/runners: file paths, report files, RAGAS contexts, recall. No API calls."""

import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from eval.runners import (
    agent_run,
    failure_analysis,
    golden_run,
    load_run,
    ragas_run,
    retrieval_run,
    sse_baseline_capture,
)
from src.constants import DEFAULT_TOP_K
from src.exceptions import APIServiceError
from src.pipeline.assess import Confidence
from src.pipeline.emit import MetaEvent
from src.pipeline.retrieve import RetrieveResult
from src.pipeline.scope import ScopeResult, scope

REPO_ROOT = Path(__file__).resolve().parents[2]
REFUSAL = ScopeResult(label="out_of_scope_refusal", response="Please contact the office.")
OUTAGE = patch("src.pipeline.answer.make_tool_selection_call", side_effect=APIServiceError("Service busy."))


def test_runners_look_in_the_real_folders():
    """The workflows run these files as scripts, so `src` and `eval` must be importable."""
    runners = [agent_run, golden_run, load_run, ragas_run, retrieval_run, sse_baseline_capture]
    assert {r.__name__: r.REPO_ROOT for r in runners} == {r.__name__: REPO_ROOT for r in runners}
    assert failure_analysis.DEFAULT_INPUT == ragas_run.OUTPUT_PATH
    assert failure_analysis.DEFAULT_OUTPUT.exists()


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

    with patch("src.pipeline.answer.scope", return_value=REFUSAL):
        golden_run.main()

    cases = json.loads(golden_run.CASES_PATH.read_text(encoding="utf-8"))["tests"]
    report = json.loads((tmp_path / "golden_latest.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in report] == [case["id"] for case in cases]
    assert (tmp_path / "golden_latest.csv").exists()


def test_golden_run_does_not_count_an_outage_as_passed(tmp_path, monkeypatch):
    """Only the questions that the word lists answer can pass. The others need Claude."""
    monkeypatch.setattr(golden_run, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["golden_run"])

    with OUTAGE:
        golden_run.main()

    report = json.loads((tmp_path / "golden_latest.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in report if row["passed"]] == [row["id"] for row in report if scope(row["question"])]


def test_agent_run_writes_every_turn_to_its_report(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_run, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["agent_run"])

    with patch("src.pipeline.answer.scope", return_value=REFUSAL):
        agent_run.main()

    turns = [turn["query"] for case in agent_run.TESTS for turn in case["turns"]]
    report = json.loads((tmp_path / "agent_latest.json").read_text(encoding="utf-8"))
    assert [row["query"] for row in report] == turns
    assert (tmp_path / "agent_latest.csv").exists()


def test_agent_run_does_not_report_an_outage_as_not_found(tmp_path, monkeypatch):
    """One of the 16 turns asks about financial aid. The word lists answer it."""
    monkeypatch.setattr(agent_run, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["agent_run"])

    with OUTAGE:
        agent_run.main()

    report = json.loads((tmp_path / "agent_latest.json").read_text(encoding="utf-8"))
    assert Counter(row["actual_scope"] for row in report) == {"unknown": 15, "oos": 1}


def test_load_run_opens_the_real_index_and_writes_its_report(tmp_path, monkeypatch):
    monkeypatch.setattr(load_run, "RESULTS_DIR", tmp_path)

    with (
        patch.object(load_run.chromadb, "PersistentClient") as client,
        patch("src.pipeline.answer.scope", return_value=REFUSAL),
    ):
        load_run.main()

    assert Path(client.call_args.kwargs["path"]) == REPO_ROOT / load_run.CHROMA_PERSIST_DIR
    report = json.loads((tmp_path / "load_latest.json").read_text(encoding="utf-8"))
    assert [level["summary"]["errors"] for level in report["levels"]] == [0, 0, 0]


def test_load_run_writes_its_report_during_an_outage(tmp_path, monkeypatch):
    """Two of the ten questions need no Claude: the greeting and the one about dining."""
    monkeypatch.setattr(load_run, "RESULTS_DIR", tmp_path)

    with patch.object(load_run.chromadb, "PersistentClient"), OUTAGE:
        load_run.main()

    report = json.loads((tmp_path / "load_latest.json").read_text(encoding="utf-8"))
    assert [level["summary"]["errors"] for level in report["levels"]] == [8, 8, 8]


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


def test_retrieval_run_can_measure_the_search_of_the_app(tmp_path, monkeypatch):
    """--hybrid searches as the app does, and leaves the saved embedding-only result alone."""
    monkeypatch.setattr(retrieval_run, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["retrieval_run", "--hybrid"])

    # Only the embedding search calls an API. The keyword search runs on the real texts.
    with patch("src.retrieval.retrieve_policy_chunks", return_value={"chunks": []}) as embedding:
        retrieval_run.main()

    name = "retrieval_hybrid_latest"
    assert {p.name for p in tmp_path.iterdir()} == {f"{name}.json", f"{name}.csv"}
    report = json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))
    assert {row["top_k"] for row in report} == {DEFAULT_TOP_K}
    assert any(row["recall"] for row in retrieval_run.with_right_document(report))
    filters = {call.kwargs["query"]: call.kwargs["where"] for call in embedding.call_args_list}
    assert filters["How is a grade of Incomplete awarded for undergraduates?"] == {
        "applies_to": {"$in": ["undergraduate", "both"]}
    }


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
    with patch("src.pipeline.answer.scope", return_value=REFUSAL):
        _, contexts = ragas_run.run_case("When is tuition due?")
    assert contexts == []


def test_ragas_run_goes_on_when_the_first_question_fails(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["ragas_run", "--limit", "1"])
    monkeypatch.setitem(sys.modules, "langchain_openai", None)  # stops the run before the paid part

    with OUTAGE, pytest.raises(ImportError):
        ragas_run.main()

    assert "| error" in capsys.readouterr().out


def test_sse_capture_saves_no_recording_of_an_outage(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["sse_baseline_capture", "--output-dir", str(tmp_path)])

    with OUTAGE:
        sse_baseline_capture.main()

    recordings = [path.read_text(encoding="utf-8") for path in tmp_path.glob("*.json")]
    assert recordings
    assert not [text for text in recordings if '"type": "error"' in text]


def test_readme_recall_matches_the_saved_run():
    """Questions with no right document always score recall 1.0, so the README leaves them out."""
    saved = json.loads((retrieval_run.RESULTS_DIR / "retrieval_latest.json").read_text(encoding="utf-8"))
    rows = retrieval_run.with_right_document(saved)
    recall = sum(row["recall"] for row in rows) / len(rows)

    assert all(row["recall"] == 1.0 for row in saved if row not in rows)
    assert f"{recall:.3f} on {len(rows)} questions" in (REPO_ROOT / "README.md").read_text(encoding="utf-8")
