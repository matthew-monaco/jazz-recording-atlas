#!/usr/bin/env python3
"""Pause the album queue after a failed research run; preserve that album for retry."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def pause_failed_album(queue: dict[str, Any], state: dict[str, Any], current_album_id: str,
                      research_run_id: int, failure_stage: str = "research",
                      current_dispatch: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any] | None]:
    albums = queue.get("albums", []) or []
    ids = [str(album.get("id")) for album in albums if album.get("id")]
    if current_album_id not in ids:
        raise ValueError(f"Album id {current_album_id!r} is not in the rebuild queue")

    completed = set(state.get("completed", []) or [])
    if current_album_id in completed:
        # A duplicate/late failure must not undo a publication that already
        # completed, nor clear the next album's dispatch.
        state["failed"] = [x for x in (state.get("failed", []) or []) if x != current_album_id]
        return state, None
    completed.discard(current_album_id)
    state["completed"] = [album_id for album_id in ids if album_id in completed]

    failed = set(state.get("failed", []) or [])
    failed.add(current_album_id)
    state["failed"] = [album_id for album_id in ids if album_id in failed]

    retry_queue = [x for x in (state.get("retry_queue", []) or []) if x != current_album_id]
    state["retry_queue"] = [current_album_id, *retry_queue]
    state["queue_paused"] = True
    stage_label = "publication/deployment validation" if failure_stage == "publication" else "research"
    state["pause_reason"] = (
        f"{stage_label.capitalize()} failed for {current_album_id} (research run {research_run_id}); "
        "diagnose the failure before retrying or advancing."
    )
    state["last_failed_album"] = current_album_id
    state["last_failed_research_run_id"] = research_run_id
    if int(state.get("last_counted_failure_run_id", -1) or -1) != research_run_id:
        state["consecutive_failures"] = int(state.get("consecutive_failures", 0) or 0) + 1
    state["last_counted_failure_run_id"] = research_run_id
    state.pop("blocked_next_album", None)

    dispatch = {
        "album_id": "",
        "publish_to_site": False,
        "auto_advance": False,
        "request_id": f"paused-after-failed-run-{research_run_id}",
    }
    return state, dispatch


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--research-run-id", type=int, required=True)
    parser.add_argument("--album-id", required=True, help="Album id from the failed run's original dispatch snapshot")
    parser.add_argument("--failure-stage", choices=("research", "publication"), default="research")
    args = parser.parse_args()

    base = Path("data/rebuild")
    queue = json.loads((base / "queue.json").read_text(encoding="utf-8"))
    state = json.loads((base / "state.json").read_text(encoding="utf-8"))
    dispatch_path = base / "dispatch.json"
    current_dispatch = json.loads(dispatch_path.read_text(encoding="utf-8")) if dispatch_path.exists() else None
    was_completed = args.album_id in (state.get("completed", []) or [])
    state, dispatch = pause_failed_album(
        queue, state, args.album_id, args.research_run_id, args.failure_stage, current_dispatch)

    report_path = base / "research" / f"{args.album_id}.json"
    checkpoint_path = base / "checkpoints" / f"{args.album_id}.json"
    people_path = base / "people.json"
    failure_dir = base / "failures"
    failure_dir.mkdir(parents=True, exist_ok=True)
    failure_record = {
        "album_id": args.album_id,
        "research_run_id": args.research_run_id,
        "status": "superseded_by_successful_publication" if was_completed else "failed_paused_for_review",
        "failure_stage": args.failure_stage,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "partial_research_report": str(report_path) if report_path.exists() else None,
        "resumable_checkpoint": str(checkpoint_path) if checkpoint_path.exists() else None,
        "checkpoint_preserved": checkpoint_path.exists(),
        "people_cache_preserved": people_path.exists(),
        "note": (
            "A later duplicate failure was superseded by the successful publication; completed state and next dispatch were preserved."
            if was_completed else
            "The failed album remains first in retry_queue. Partial report, checkpoint and people cache are preserved; no next album was dispatched."
        ),
    }
    (failure_dir / f"{args.album_id}-run-{args.research_run_id}.json").write_text(
        json.dumps(failure_record, indent=2) + "\n", encoding="utf-8")
    (base / "state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    if dispatch is not None:
        dispatch_path.write_text(json.dumps(dispatch, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"state": state, "dispatch": dispatch, "failure": failure_record}, indent=2))


if __name__ == "__main__":
    main()
