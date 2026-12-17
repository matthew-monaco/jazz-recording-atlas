#!/usr/bin/env python3
"""Probe MusicBrainz recording URL relationships for Spotify track links."""
from __future__ import annotations

import time
import requests

BASE = "https://musicbrainz.org/ws/2"
MILES_DAVIS_MBID = "561d854a-6a28-4aa7-8c99-323e6ce46c2a"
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
    queries = [
        'url:"https://open.spotify.com/track"',
        'url_ancestor:"https://open.spotify.com"',
        'url:open.spotify.com',
        'url:spotify.com',
    ]
    urls = []
    for query in queries:
        response = get_with_retry(
            session,
            f"{BASE}/url/",
            {"query": query, "fmt": "json", "limit": 2},
        )
        result = response.json()
        urls = result.get("urls", [])
        print(f"MusicBrainz URL query {query!r} returned {len(urls)} URL(s).")
        if urls:
            break
        time.sleep(1.1)
    if not urls:
        raise SystemExit("MusicBrainz URL search returned no Spotify URLs.")
    url_entity = urls[0]
    print(f"Sample URL entity: {url_entity}")
    time.sleep(1.1)
    lookup = get_with_retry(
        session,
        f"{BASE}/url/{url_entity['id']}",
        {"fmt": "json", "inc": "url-rels"},
    )
    full = lookup.json()
    relations = full.get("relations", [])
    targets = []
    for relation in relations:
        for entity_type in ("recording", "release", "release-group", "artist"):
            entity = relation.get(entity_type)
            if entity:
                targets.append((entity_type, entity.get("id"), relation.get("type")))
    print(f"URL lookup included {len(relations)} relationships; targets={targets}")
    print(f"Spotify resource: {full.get('resource')}")
    if not relations:
        raise SystemExit("MusicBrainz URL lookup did not return URL relationships.")


if __name__ == "__main__":
    main()
