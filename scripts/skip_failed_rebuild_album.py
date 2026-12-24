"""Mark one research attempt as failed and dispatch the next configured queue item.

Partial research files and people-cache entries are intentionally left untouched for
later review/debunking. A failed album is not marked completed or published.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def skip_failed_album(queue: dict[str, Any], state: dict[str, Any], current_album_id: str,
                      research_run_id: int) -> tuple[dict[str, Any], dict[str, Any] | None]:
    albums = queue.get("albums", []) or []
    ids = [str(album.get("id")) for album in albums if album.get("id")]
    if current_album_id not in ids:
        raise ValueError(f"Album id {current_album_id!r} is not in the rebuild queue")

    failed = set(state.get("failed", []) or [])
    failed.add(current_album_id)
    state["failed"] = [album_id for album_id in ids if album_id in failed]
    completed = set(state.get("completed", []) or [])
    if current_album_id in completed:
        # A delayed duplicate failure must never undo a successful publication.
        state["failed"] = [x for x in (state.get("failed", []) or []) if x != current_album_id]
        state["retry_queue"] = [x for x in (state.get("retry_queue", []) or []) if x != current_album_id]
        state["priority_queue"] = [x for x in (state.get("priority_queue", []) or []) if x != current_album_id]
        return state, None

    state["last_failed_album"] = current_album_id
    state["last_failed_research_run_id"] = research_run_id

    retry_queue = [x for x in (state.get("retry_queue", []) or []) if x != current_album_id]
    priority_queue = [x for x in (state.get("priority_queue", []) or []) if x != current_album_id]
    state["retry_queue"] = retry_queue
    state["priority_queue"] = priority_queue
    if int(state.get("last_counted_failure_run_id", -1) or -1) != research_run_id:
        state["consecutive_failures"] = int(state.get("consecutive_failures", 0) or 0) + 1
    state["last_counted_failure_run_id"] = research_run_id

    index = max(int(state.get("next_album_index", 0) or 0), ids.index(current_album_id) + 1)
    completed = set(state.get("completed", []) or [])
    while index < len(ids) and (ids[index] in completed or ids[index] in failed):
        index += 1
    state["next_album_index"] = index

    if state.get("queue_paused"):
        state.pop("blocked_next_album", None)
        return state, None

    if retry_queue:
        next_id = retry_queue[0]
    elif priority_queue:
        next_id = priority_queue[0]
    elif index < len(ids):
        next_id = ids[index]
    else:
        state.pop("blocked_next_album", None)
        return state, None

    next_album = next(album for album in albums if album.get("id") == next_id)
    configured = bool(
        next_album.get("musicbrainz_release_group_id")
        and next_album.get("musicbrainz_release_id")
        and int(next_album.get("expected_original_tracks", 0) or 0) > 0
    )
    if not configured:
        state["blocked_next_album"] = next_id
        return state, None

    state.pop("blocked_next_album", None)
    return state, {
        "album_id": next_id,
        "publish_to_site": True,
        "auto_advance": True,
        "request_id": f"auto-failed-{current_album_id}-run-{research_run_id}-to-{next_id}",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--research-run-id", type=int, required=True)
    parser.add_argument("--album-id", help="Album id from the failed run's original dispatch snapshot")
    parser.add_argument("--failure-stage", choices=("research", "validation", "publication"), default="research")
    args = parser.parse_args()

    base = Path("data/rebuild")
    queue = json.loads((base / "queue.json").read_text(encoding="utf-8"))
    state = json.loads((base / "state.json").read_text(encoding="utf-8"))
    dispatch_path = base / "dispatch.json"
    dispatch = json.loads(dispatch_path.read_text(encoding="utf-8")) if dispatch_path.exists() else {}
    album_id = str(args.album_id or dispatch.get("album_id") or "").strip()
    if not album_id:
        raise RuntimeError("Cannot identify failed album: pass --album-id or provide dispatch.json")

    report_path = base / "research" / f"{album_id}.json"
    checkpoint_path = base / "checkpoints" / f"{album_id}.json"
    people_path = base / "people.json"
    failure_dir = base / "failures"
    failure_dir.mkdir(parents=True, exist_ok=True)
    was_completed = album_id in (state.get("completed", []) or [])
    failure_record = {
        "album_id": album_id,
        "research_run_id": args.research_run_id,
        "status": "superseded_by_successful_publication" if was_completed else "failed_advanced_to_next_album",
        "failure_stage": args.failure_stage,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "partial_research_report": str(report_path) if report_path.exists() else None,
        "resumable_checkpoint": str(checkpoint_path) if checkpoint_path.exists() else None,
        "checkpoint_preserved": checkpoint_path.exists(),
        "people_cache_preserved": people_path.exists(),
        "note": ("A delayed duplicate failure was ignored because the album is already completed."
                 if was_completed else
                 "Any partial report, resumable checkpoint and people cache are retained for later review; this album was skipped, not completed or published."),
    }
    failure_path = failure_dir / f"{album_id}-run-{args.research_run_id}.json"
    failure_path.write_text(json.dumps(failure_record, indent=2) + "\n", encoding="utf-8")

    state, next_dispatch = skip_failed_album(queue, state, album_id, args.research_run_id)
    if not was_completed:
        (base / "state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        start_path = base / "start.json"
        if start_path.exists():
            try:
                start_marker = json.loads(start_path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                start_marker = {}
            if start_marker.get("album_id") == album_id:
                start_path.unlink()
        if args.failure_stage == "publication":
            pending_path = base / "pending-publication.json"
            if pending_path.exists():
                try:
                    pending = json.loads(pending_path.read_text(encoding="utf-8"))
                except (OSError, ValueError, TypeError):
                    pending = {}
                if int(pending.get("research_run_id", -1)) == args.research_run_id:
                    pending_path.unlink(missing_ok=True)
        if next_dispatch is None:
            dispatch_path.unlink(missing_ok=True)
            print(f"Marked {album_id} failed. No configured next album remains.")
        else:
            dispatch_path.write_text(json.dumps(next_dispatch, indent=2) + "\n", encoding="utf-8")
            print(f"Marked {album_id} failed; queued {next_dispatch['album_id']} next.")
    else:
        print(f"Ignored delayed failure for {album_id}; it is already completed.")
    print(json.dumps(failure_record, indent=2))


if __name__ == "__main__":
    main()
