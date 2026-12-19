"""Live-baseline SSE regression stub — runs at S05 integrated verification.

This file exists so pytest collects and surfaces the skip throughout M002,
preventing any agent from forgetting to implement the full comparison.

Baseline recordings are captured by eval/runners/sse_baseline_capture.py and
stored under eval/fixtures/sse_baseline/live/ (10 JSON files, one per query).
"""

from __future__ import annotations

import pytest


@pytest.mark.skip(
    reason=(
        "Live baseline comparison runs only at S05 integrated verification"
        " — see eval/runners/sse_baseline_capture.py for baseline capture"
    )
)
def test_live_baseline() -> None:
    # S05 implementation must:
    #
    # 1. Discover all 10 live-baseline recordings:
    #      live_dir = Path("eval/fixtures/sse_baseline/live")
    #      recordings = sorted(live_dir.glob("*.json"))
    #      assert len(recordings) == 10
    #
    # 2. For each recording, fire the real query against the running server
    #    (or replay via the pipeline directly) and collect the SSE event list.
    #
    # 3. Compare event-type sequence (exact order match):
    #      baseline_types = [e["event"] for e in baseline["events"]]
    #      live_types     = [e["event"] for e in live_events]
    #      assert live_types == baseline_types, f"Event order mismatch for {recording.name}"
    #
    # 4. Compare citations (exact match):
    #      baseline_complete = next(e for e in baseline["events"] if e["event"] == "complete")
    #      live_complete     = next(e for e in live_events       if e["event"] == "complete")
    #      assert live_complete["data"]["citations"] == baseline_complete["data"]["citations"]
    #
    # 5. Compare assembled answer (exact string match):
    #      baseline_answer = "".join(
    #          e["data"]["token"] for e in baseline["events"] if e["event"] == "token"
    #      )
    #      live_answer = "".join(
    #          e["data"]["token"] for e in live_events if e["event"] == "token"
    #      )
    #      assert live_answer == baseline_answer, f"Answer mismatch for {recording.name}"
    #
    # 6. Compare token delta count (within ±10% of baseline count):
    #      baseline_token_count = sum(1 for e in baseline["events"] if e["event"] == "token")
    #      live_token_count     = sum(1 for e in live_events         if e["event"] == "token")
    #      tolerance = max(1, round(baseline_token_count * 0.10))
    #      assert abs(live_token_count - baseline_token_count) <= tolerance, (
    #          f"Token count out of ±10% tolerance for {recording.name}: "
    #          f"baseline={baseline_token_count}, live={live_token_count}"
    #      )
    pass
