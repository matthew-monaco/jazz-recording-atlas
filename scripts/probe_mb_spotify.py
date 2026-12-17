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


def get_with_retry(session: requests.Session, url: str, params: dict) -> requests.Response:
    last_error = None
    for attempt in range(6):
        try:
            response = session.get(url, params=params, timeout=45)
            if response.status_code in {429, 502, 503, 504}:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else min(2 ** attempt, 30)
                print(f"MusicBrainz returned HTTP {response.status_code}; retrying in {delay}s.")
                time.sleep(delay)
                continue
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_error = exc
            if attempt == 5:
                raise
            delay = min(2 ** attempt, 30)
            print(f"MusicBrainz request failed ({exc}); retrying in {delay}s.")
            time.sleep(delay)
    raise RuntimeError(f"MusicBrainz request failed after retries: {last_error}")


def main() -> None:
    session = requests.Session()
    session.headers.update(HEADERS)
    response = get_with_retry(
        session,
        f"{BASE}/recording/",
        {
            "query": f'recording:"So What" AND arid:{MILES_DAVIS_MBID}',
            "fmt": "json",
            "limit": 1,
            "inc": "url-rels",
        },
    )
    result = response.json()
    recordings = result.get("recordings", [])
    print(f"Search returned {len(recordings)} recording(s); keys={list(recordings[0]) if recordings else []}")
    if not recordings:
        raise SystemExit("MusicBrainz returned no sample recording.")
    recording = recordings[0]
    print(f"Search result included {len(recording.get('relations', []))} URL/other relationships.")
    time.sleep(1.1)
    lookup = get_with_retry(
        session,
        f"{BASE}/recording/{recording['id']}",
        {"fmt": "json", "inc": "url-rels"},
    )
    full = lookup.json()
    urls = spotify_urls(full)
    print(f"Lookup included {len(full.get('relations', []))} relationships.")
    print(f"Spotify track links found: {urls}")
    if "relations" not in full:
        raise SystemExit("MusicBrainz lookup did not return URL relationships.")


if __name__ == "__main__":
    main()
