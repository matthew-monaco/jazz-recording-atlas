"""Advance the rebuild queue only after an album passes publication validation."""
from __future__ import annotations
import argparse, json
from pathlib import Path

def advance_queue(queue, state, current_album_id):
    albums = queue.get("albums", []) or []
    ids = [str(a.get("id")) for a in albums if a.get("id")]
    if current_album_id not in ids: raise ValueError(f"Album id {current_album_id!r} is not in the rebuild queue")
    completed = set(state.get("completed", []) or [])
    completed.add(current_album_id)
    state["completed"] = [x for x in ids if x in completed]
    state["failed"] = [x for x in (state.get("failed", []) or []) if x != current_album_id]
    state["last_successful_album"] = current_album_id
    state["consecutive_failures"] = 0

    retry_queue = [x for x in (state.get("retry_queue", []) or []) if x != current_album_id and x not in completed]
    priority_queue = [x for x in (state.get("priority_queue", []) or []) if x != current_album_id and x not in completed]
    state["retry_queue"] = retry_queue
    state["priority_queue"] = priority_queue
    if retry_queue:
        next_id = retry_queue[0]
    elif priority_queue:
        next_id = priority_queue[0]
    else:
        index = max(int(state.get("next_album_index", 0) or 0), ids.index(current_album_id)+1)
        while index < len(ids) and ids[index] in completed: index += 1
        state["next_album_index"] = index
        if index >= len(ids):
            state.pop("blocked_next_album", None)
            return state, None
        next_id = ids[index]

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
    return state, {"album_id":next_id,"publish_to_site":True,"auto_advance":True,
                   "request_id":f"auto-{current_album_id}-to-{next_id}"}

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--album-id",required=True); args=parser.parse_args()
    base=Path("data/rebuild"); queue=json.loads((base/"queue.json").read_text(encoding="utf-8"))
    state=json.loads((base/"state.json").read_text(encoding="utf-8"))
    state, dispatch=advance_queue(queue,state,args.album_id)
    (base/"state.json").write_text(json.dumps(state,indent=2)+"\n",encoding="utf-8")
    path=base/"dispatch.json"
    if dispatch is None:
        path.unlink(missing_ok=True); print("Queue complete; removed dispatch.json.")
    else:
        path.write_text(json.dumps(dispatch,indent=2)+"\n",encoding="utf-8")
        print(f"Advanced queue to {dispatch['album_id']}.")

if __name__ == "__main__": main()
