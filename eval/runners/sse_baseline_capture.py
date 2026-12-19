#!/usr/bin/env python3
"""SSE oracle: capture 10 live query recordings via answer().

Each recording is saved to eval/fixtures/sse_baseline/live/query_NN.json.
Requires ANTHROPIC_API_KEY + OPENAI_API_KEY + a built Chroma index.

Usage:
    python -m eval.runners.sse_baseline_capture
    python -m eval.runners.sse_baseline_capture --output-dir /custom/dir
"""

import argparse
import json
import sys
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from src.exceptions import APIServiceError  # noqa: E402
from src.pipeline import answer  # noqa: E402

# ---------------------------------------------------------------------------
# Stream collection
# ---------------------------------------------------------------------------

_SENTINEL_MULTI_TURN = "__multi_turn__"
_SENTINEL_UPLOAD = "__upload__"


def _collect_stream(gen) -> dict:
    """Consume an answer() generator and return an assembled recording dict."""
    events = []
    assembled_tokens: list[str] = []
    citations: list[dict] = []
    token_count = 0

    for event in gen:
        event = event.to_dict()
        events.append(event)
        etype = event.get("type")
        if etype == "token":
            assembled_tokens.append(event.get("text", ""))
            token_count += 1
        elif etype == "meta":
            citations = event.get("citations", [])
        elif etype == "complete":
            # Early-exit path: greeting, refusal, not_found — no token events
            citations = event.get("citations", [])
        elif etype == "done":
            # citations also appear on done for completeness; prefer meta if already set
            if not citations:
                citations = event.get("citations", [])
        elif etype == "error":
            raise APIServiceError(event["error"])

    return {
        "events": events,
        "assembled_answer": "".join(assembled_tokens),
        "citations": citations,
        "token_count": token_count,
    }


def _extract_complete_answer(events: list[dict]) -> str:
    """Pull answer text from a complete-type event (greeting/refusal/not_found paths)."""
    for ev in events:
        if ev.get("type") == "complete":
            return ev.get("answer", "")
    return ""


def _save_recording(
    path: Path,
    query: str,
    audience: str | None,
    history: list,
    collected: dict,
) -> None:
    record = {
        "query": query,
        "audience": audience,
        "history": history,
        "events": collected["events"],
        "assembled_answer": collected["assembled_answer"],
        "citations": collected["citations"],
        "token_count": collected["token_count"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------
# Audience filter helper
# ---------------------------------------------------------------------------

def _audience_where(audience: str | None) -> dict | None:
    if audience == "undergraduate":
        return {"applies_to": {"$in": ["undergraduate", "both"]}}
    if audience == "graduate":
        return {"applies_to": {"$in": ["graduate", "both"]}}
    return None


# ---------------------------------------------------------------------------
# Query table
# ---------------------------------------------------------------------------

def _make_query_specs() -> list[dict]:
    """Return the 10 ordered query specifications.

    query_08 uses a sentinel that is resolved at runtime once query_03 completes.
    query_10 uses a sentinel that triggers a null-events upload-mode skip.
    """
    return [
        {
            "filename": "query_01.json",
            "query": "Hello, how are you?",
            "audience": None,
            "history": [],
            "mode": "official",
        },
        {
            "filename": "query_02.json",
            "query": "Write me a Python script to scrape websites",
            "audience": None,
            "history": [],
            "mode": "official",
        },
        {
            "filename": "query_03.json",
            "query": "What is the minimum GPA required to remain in good academic standing?",
            "audience": None,
            "history": [],
            "mode": "official",
        },
        {
            "filename": "query_04.json",
            "query": "Can I take a course at another UNC system school and transfer credits?",
            "audience": None,
            "history": [],
            "mode": "official",
        },
        {
            "filename": "query_05.json",
            "query": "What is the policy on recreational drone use on campus?",
            "audience": None,
            "history": [],
            "mode": "official",
        },
        {
            "filename": "query_06.json",
            "query": "What are the requirements for Latin honors at graduation?",
            "audience": "undergraduate",
            "history": [],
            "mode": "official",
        },
        {
            "filename": "query_07.json",
            "query": "What are the requirements for maintaining graduate assistantship eligibility?",
            "audience": "graduate",
            "history": [],
            "mode": "official",
        },
        {
            # Resolved at runtime: history is built from query_03's answer
            "filename": "query_08.json",
            "query": _SENTINEL_MULTI_TURN,
            "audience": None,
            "history": [],
            "mode": "official",
        },
        {
            "filename": "query_09.json",
            "query": "How does the academic calendar affect add/drop deadlines and financial aid?",
            "audience": None,
            "history": [],
            "mode": "official",
        },
        {
            # Upload-mode: no collection available at baseline time — save null-events sentinel
            "filename": "query_10.json",
            "query": _SENTINEL_UPLOAD,
            "audience": None,
            "history": [],
            "mode": "upload",
        },
    ]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Capture 10 live SSE query recordings as pre-refactor oracle fixtures.",
    )
    parser.add_argument(
        "--output-dir",
        default="eval/fixtures/sse_baseline/live",
        help="Directory for query_NN.json output (default: eval/fixtures/sse_baseline/live)",
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    specs = _make_query_specs()

    captured = 0
    failed = 0
    skipped = 0

    # Stash query_03 answer so multi-turn query_08 can build real history
    _q03_answer: str = ""

    for spec in specs:
        filename: str = spec["filename"]
        out_path = output_dir / filename
        query_text: str = spec["query"]
        audience: str | None = spec["audience"]
        mode: str = spec["mode"]
        history: list = list(spec["history"])

        # ── Multi-turn resolution (query_08) ─────────────────────────────
        if query_text == _SENTINEL_MULTI_TURN:
            if not _q03_answer:
                print(f"  [{filename}] SKIP — query_03 answer unavailable for history")
                skipped += 1
                continue
            seed_query = "What is the minimum GPA required to remain in good academic standing?"
            history = [
                {"role": "user", "content": seed_query},
                {"role": "assistant", "content": _q03_answer},
            ]
            query_text = "Can a student on academic probation still register for the next semester?"

        # ── Upload sentinel (query_10) ────────────────────────────────────
        if query_text == _SENTINEL_UPLOAD:
            sentinel = {
                "query": "What does this document say about grade appeals?",
                "audience": None,
                "history": [],
                "events": [],
                "assembled_answer": "",
                "citations": [],
                "token_count": 0,
                "_skipped": True,
                "_skip_reason": "No upload collection available at baseline capture time",
            }
            out_path.write_text(
                json.dumps(sentinel, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            print(f"  [{filename}] SKIP (upload-mode sentinel saved)")
            skipped += 1
            continue

        label = query_text[:65]
        print(f"  [{filename}] {label!r}", end=" ", flush=True)

        try:
            gen = answer(
                question=query_text,
                collection=None,
                embedding_cache=None,
                upload_collection=None,
                upload_filename="",
                mode=mode,
                conversation_history=history if history else None,
                audience_where=_audience_where(audience),
            )
            collected = _collect_stream(gen)
            _save_recording(out_path, query_text, audience, history, collected)
            print(f"→ OK ({len(collected['events'])} events, {collected['token_count']} tokens)")

            # Stash for multi-turn history
            if filename == "query_03.json":
                _q03_answer = collected["assembled_answer"] or _extract_complete_answer(
                    collected["events"]
                )

            captured += 1

        except Exception:
            print("→ FAILED")
            traceback.print_exc()
            failed += 1

    print()
    print("=" * 60)
    print(f"Captured : {captured}")
    print(f"Failed   : {failed}")
    print(f"Skipped  : {skipped}")
    print(f"Output   : {output_dir.resolve()}")


if __name__ == "__main__":
    main()
