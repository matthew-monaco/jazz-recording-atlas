"""Resolve one album request from workflow inputs, dispatch.json, or queue state."""
from __future__ import annotations
import json, os
from pathlib import Path
from typing import Any

def as_bool(value: Any, default: bool = False) -> bool:
    if value is None: return default
    if isinstance(value, bool): return value
    return str(value).strip().casefold() in {"1", "true", "yes", "on"}

def album_is_configured(album: dict[str, Any]) -> bool:
    return bool(
        album.get("musicbrainz_release_group_id")
        and album.get("musicbrainz_release_id")
        and int(album.get("expected_original_tracks", 0) or 0) > 0
    )

def load_dispatch(base: Path) -> dict[str, Any] | None:
    path = base / "dispatch.json"
    start_path = base / "start.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if start_path.exists():
        # The start marker survives successful deployments that consume dispatch.json.
        return json.loads(start_path.read_text(encoding="utf-8"))
    return None


def next_pending_album(queue: dict[str, Any], state: dict[str, Any]) -> str | None:
    albums = queue.get("albums", []) or []
    completed = set(state.get("completed", []) or [])
    failed = set(state.get("failed", []) or [])
    ids = {str(album.get("id")) for album in albums if album.get("id")}
    # Explicit recovery queue takes priority over untouched albums.
    for album_id in state.get("retry_queue", []) or []:
        if album_id in ids and album_id not in completed:
            return album_id
    index = max(0, int(state.get("next_album_index", 0) or 0))
    while index < len(albums) and (albums[index].get("id") in completed or albums[index].get("id") in failed): index += 1
    return albums[index].get("id") if index < len(albums) else None

def resolve_request(queue, state, dispatch=None, event_name="push", inputs=None,
                    pending_publication=None):
    inputs = inputs or {}
    ids = {str(a.get("id")) for a in queue.get("albums", []) if a.get("id")}
    if state.get("queue_paused") or (pending_publication or {}).get("album_id"):
        # A researched album must finish its live deployment before another
        # request can start or overwrite the single pending-publication marker.
        return {"album_id":"", "publish_to_site":False, "auto_advance":False, "skip":True}
    if event_name == "workflow_run":
        # Legacy workflow_run-triggered jobs may already be queued behind a stale lock.
        # New queue work is driven by schedule/push; retire those obsolete queued jobs.
        return {"album_id":"", "publish_to_site":True, "auto_advance":False, "skip":True}
    if event_name == "workflow_dispatch":
        album_id = str(inputs.get("album_id") or "").strip() or next_pending_album(queue, state)
        publish = as_bool(inputs.get("publish_to_site"), True)
        auto = as_bool(inputs.get("auto_advance"), True)
    elif event_name == "schedule" and dispatch is None:
        # Scheduled polls are only a safety net for a durable handoff request.
        # Never start arbitrary queue entries merely because the timer fired.
        return {"album_id":"", "publish_to_site":True, "auto_advance":False, "skip":True}
    elif dispatch is not None:
        album_id = str(dispatch.get("album_id") or "").strip() or next_pending_album(queue, state)
        publish = as_bool(dispatch.get("publish_to_site"), True)
        auto = as_bool(dispatch.get("auto_advance"), True)
    else:
        album_id, publish, auto = next_pending_album(queue, state), True, True
    if not album_id: return {"album_id":"", "publish_to_site":publish, "auto_advance":False, "skip":True}
    # Push/scheduled events can wait in GitHub's concurrency queue while an
    # earlier run advances the durable dispatch. Re-check state at execution
    # time so a stale dispatch cannot re-run an already completed or failed
    # album. Explicit workflow_dispatch remains the deliberate manual retry
    # path; retry_queue entries also remain eligible.
    if event_name != "workflow_dispatch":
        completed = set(state.get("completed", []) or [])
        failed = set(state.get("failed", []) or [])
        retry = set(state.get("retry_queue", []) or [])
        if album_id in completed or (album_id in failed and album_id not in retry):
            album_id = next_pending_album(queue, state)
    if not album_id: return {"album_id":"", "publish_to_site":publish, "auto_advance":False, "skip":True}
    if album_id not in ids: raise ValueError(f"Album id {album_id!r} is not in data/rebuild/queue.json")
    album = next(a for a in queue.get("albums", []) if a.get("id") == album_id)
    if not album_is_configured(album):
        raise ValueError(
            f"Album {album_id!r} is queued but not configured: add MusicBrainz release-group "
            "and release IDs plus expected_original_tracks before running the research pipeline."
        )
    return {"album_id":album_id, "publish_to_site":publish, "auto_advance":auto, "skip":False}

def main():
    queue = json.loads(Path("data/rebuild/queue.json").read_text(encoding="utf-8"))
    state = json.loads(Path("data/rebuild/state.json").read_text(encoding="utf-8"))
    dispatch = load_dispatch(Path("data/rebuild"))
    pending_path = Path("data/rebuild/pending-publication.json")
    pending = json.loads(pending_path.read_text(encoding="utf-8")) if pending_path.exists() else None
    result = resolve_request(queue, state, dispatch, os.environ.get("GITHUB_EVENT_NAME","push"), {
        "album_id":os.environ.get("INPUT_ALBUM_ID",""),
        "publish_to_site":os.environ.get("INPUT_PUBLISH_TO_SITE","true"),
        "auto_advance":os.environ.get("INPUT_AUTO_ADVANCE","false")}, pending)
    lines = [f"{k}={str(v).lower() if isinstance(v,bool) else v}" for k,v in result.items()]
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output,"a",encoding="utf-8") as f: f.write("\n".join(lines)+"\n")
    print(json.dumps(result,indent=2))

if __name__ == "__main__": main()
