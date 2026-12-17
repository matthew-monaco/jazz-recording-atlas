#!/usr/bin/env python3
"""Probe MusicBrainz recording URL relationships for Spotify track links."""
from __future__ import annotations

import time
import requests

BASE = "https://musicbrainz.org/ws/2"
MILES_DAVIS_MBID = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
HEADERS = {"User-Agent": "JazzRecordingAtlas/0.1 (https://github.com/matthew-monaco/jazz-recording-atlas)"}


def spotify_urls(recording: dict) -> list[str]:
    found = []
    for relation in recording.get("relations", []):
        resource = (relation.get("url") or {}).get("resource", "")
        if "open.spotify.com/track/" in resource:
            found.append(resource)
    return found


def main() -> None:
    session = requests.Session()
    session.headers.update(HEADERS)
    response = session.get(
        f"{BASE}/recording/",
        params={
            "query": f'recording:"So What" AND arid:{MILES_DAVIS_MBID}',
            "fmt": "json",
            "limit": 1,
            "inc": "url-rels",
        },
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    recordings = result.get("recordings", [])
    print(f"Search returned {len(recordings)} recording(s); keys={list(recordings[0]) if recordings else []}")
    if not recordings:
        raise SystemExit("MusicBrainz returned no sample recording.")
    recording = recordings[0]
    print(f"Search result included {len(recording.get('relations', []))} URL/other relationships.")
    time.sleep(1.1)
    lookup = session.get(
        f"{BASE}/recording/{recording['id']}",
        params={"fmt": "json", "inc": "url-rels"},
        timeout=30,
    )
    lookup.raise_for_status()
    full = lookup.json()
    urls = spotify_urls(full)
    print(f"Lookup included {len(full.get('relations', []))} relationships.")
    print(f"Spotify track links found: {urls}")
    if "relations" not in full:
        raise SystemExit("MusicBrainz lookup did not return URL relationships.")


if __name__ == "__main__":
    main()
