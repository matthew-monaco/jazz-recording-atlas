"""Prepare (but do not execute) an ordered retry of all failed albums."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def prepare_resume(queue: dict[str, Any], state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    albums = queue.get("albums", []) or []
    ids = [str(album.get("id")) for album in albums if album.get("id")]
    completed = set(state.get("completed", []) or [])
    failed = set(state.get("failed", []) or [])
    retry_queue = [album_id for album_id in ids if album_id in failed and album_id not in completed]
    if not retry_queue:
        raise ValueError("No failed, incomplete albums are available to retry")
    by_id = {str(album.get("id")): album for album in albums if album.get("id")}
    for album_id in retry_queue:
        album = by_id[album_id]
        if not (album.get("musicbrainz_release_group_id") and album.get("musicbrainz_release_id")
                and int(album.get("expected_original_tracks", 0) or 0) > 0):
            raise ValueError(f"Failed album {album_id!r} is not configured for research")

    state["retry_queue"] = retry_queue
    state["queue_paused"] = False
    state.pop("pause_reason", None)
    state.pop("paused_at", None)
    state["consecutive_failures"] = 0
    first = retry_queue[0]
    dispatch = {
        "album_id": first,
        "publish_to_site": True,
        "auto_advance": True,
        "request_id": "resume-failed-albums-in-order",
    }
    return state, dispatch


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare-only", action="store_true",
                        help="Print the proposed state/dispatch without writing files")
    args = parser.parse_args()
    base = Path("data/rebuild")
    queue = json.loads((base / "queue.json").read_text(encoding="utf-8"))
    state = json.loads((base / "state.json").read_text(encoding="utf-8"))
    updated, dispatch = prepare_resume(queue, state)
    if args.prepare_only:
        print(json.dumps({"state": updated, "dispatch": dispatch}, indent=2))
        return
    (base / "state.json").write_text(json.dumps(updated, indent=2) + "\\n", encoding="utf-8")
    (base / "dispatch.json").write_text(json.dumps(dispatch, indent=2) + "\\n", encoding="utf-8")
    print(f"Prepared retry queue: {', '.join(updated['retry_queue'])}. First dispatch: {dispatch['album_id']}.")


if __name__ == "__main__":
    main()
