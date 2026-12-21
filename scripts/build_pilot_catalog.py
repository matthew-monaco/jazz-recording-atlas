#!/usr/bin/env python3
"""Build a clean, isolated catalogue from the approved original-album pilot."""
from __future__ import annotations

import argparse
import json
import re
import random
import sqlite3
import requests
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingest_musicbrainz import (
    MusicBrainzClient, SOURCE_ID, stable_id,
    import_recording_artist_credits, import_work_relationships,
)
from scripts.ingest_release_history import import_release_appearance


def norm(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def release_artist_names(credits: list[dict[str, Any]]) -> list[str]:
    return [
        str((item.get("artist") or {}).get("name") or item.get("name") or "").strip()
        for item in credits or []
    ]


def lookup_release(client: MusicBrainzClient, mbid: str) -> dict[str, Any]:
    """Use MusicBrainz release lookup with the same retry discipline as the shared client."""
    for attempt in range(client.max_retries + 1):
        wait = client.pause - (time.monotonic() - client.last_request)
        if wait > 0:
            time.sleep(wait)
        response = None
        try:
            response = client.session.get(
                "https://musicbrainz.org/ws/2/release/" + mbid,
                params={"inc": "recordings+media+labels+artist-credits", "fmt": "json"},
                timeout=45,
            )
            client.last_request = time.monotonic()
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= client.max_retries:
                    response.raise_for_status()
                retry_after = client._retry_after(response)
                delay = retry_after if retry_after is not None else min(60.0, 2.0 ** attempt)
                time.sleep(max(client.pause, delay) + random.uniform(0, 0.25))
                continue
            response.raise_for_status()
            return response.json()
        except (requests.ConnectionError, requests.Timeout):
            client.last_request = time.monotonic()
            if attempt >= client.max_retries:
                raise
            time.sleep(max(client.pause, min(60.0, 2.0 ** attempt)) + random.uniform(0, 0.25))
    raise RuntimeError("MusicBrainz release lookup retry loop exited unexpectedly")

def choose_release(client: MusicBrainzClient, album: dict[str, Any]) -> dict[str, Any]:
    title, artist = album["album"], album["artist"]
    result = client.get("release", {
        "query": f'release:"{title}"',
        "limit": 100,
    })
    candidates = []
    for hit in result.get("releases", []) or []:
        if norm(hit.get("title")) != norm(title):
            continue
        names = release_artist_names(hit.get("artist-credit") or [])
        expected_tokens = set(norm(artist).split()) - {"and", "the"}
        credit_matches = any(
            expected_tokens <= (set(norm(name).split()) - {"and", "the"})
            for name in names
        )
        if not credit_matches:
            continue
        date = str(hit.get("date") or "")
        year = date[:4] if re.match(r"^\d{4}", date) else None
        if year and year != str(album["release_year"]):
            continue
        candidates.append(hit)
    if not candidates:
        raise RuntimeError(f"No exact MusicBrainz release match for {title} by {artist} ({album['release_year']}).")
    # Prefer an original-year issue and a release with a complete media tracklist.
    candidates.sort(key=lambda x: (
        0 if str(x.get("date") or "").startswith(str(album["release_year"])) else 1,
        0 if x.get("track-count") else 1,
        str(x.get("id") or ""),
    ))
    selected = candidates[0]
    detail = lookup_release(client, str(selected["id"]))
    if detail.get("id") != selected.get("id"):
        raise RuntimeError(f"MusicBrainz release lookup did not return expected ID for {title}.")
    return detail


def release_tracks(release: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for medium in release.get("media", []) or []:
        for index, track in enumerate(medium.get("tracks", []) or [], 1):
            recording = track.get("recording") or {}
            rows.append({
                "title": str(track.get("title") or recording.get("title") or "").strip(),
                "recording": recording,
                "track": track,
                "disc": int(medium.get("position") or 1),
                "number": int(track.get("position") or index),
            })
    return rows


def ensure_recording(db: sqlite3.Connection, recording: dict[str, Any]) -> str:
    mbid = str(recording["id"])
    rid = stable_id("recording", mbid)
    title = str(recording.get("title") or "Untitled recording").strip()
    duration = recording.get("length")
    try:
        duration = int(duration) if duration and int(duration) > 0 else None
    except (TypeError, ValueError):
        duration = None
    db.execute(
        """INSERT INTO recording(id,canonical_title,duration_ms,review_status)
           VALUES(?,?,?,'candidate')
           ON CONFLICT(id) DO UPDATE SET
             duration_ms=COALESCE(recording.duration_ms,excluded.duration_ms)""",
        (rid, title, duration),
    )
    db.execute(
        """INSERT OR IGNORE INTO external_identifier
           (id,entity_type,entity_id,namespace,external_id,source_id)
           VALUES(?,?,?,?,?,?)""",
        (stable_id("recording-xid", mbid), "recording", rid,
         "musicbrainz-recording", mbid, SOURCE_ID),
    )
    return rid


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default="data/pilot-albums.json")
    parser.add_argument("--db", default="data/pilot.sqlite3")
    parser.add_argument("--pause", type=float, default=1.1)
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    expected = int(manifest["expected_track_count"])
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    client = MusicBrainzClient(pause=args.pause)
    total = 0
    with sqlite3.connect(db_path) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        db.execute("INSERT OR IGNORE INTO source(id,name,source_type,url,license_name,terms_url,attribution_text,notes) VALUES(?,?,?,?,?,?,?,?)",
                   (SOURCE_ID, "MusicBrainz Core", "database", "https://musicbrainz.org/", "CC0 1.0",
                    "https://musicbrainz.org/doc/About/Data_License", "MusicBrainz Core data; CC0 1.0.",
                    "Targeted album-release lookup for the four-album pilot."))
        for album in manifest["albums"]:
            release = choose_release(client, album)
            tracks = release_tracks(release)
            expected_by_title = {norm(title): title for title in album["tracks"]}
            matched: dict[str, dict[str, Any]] = {}
            for row in tracks:
                key = norm(row["title"])
                if key in expected_by_title:
                    matched.setdefault(key, row)
            missing = [title for title in album["tracks"] if norm(title) not in matched]
            if missing:
                raise RuntimeError(f"{album['album']}: MusicBrainz original-year release is missing expected tracks: {missing}")
            release_year = str(release.get("date") or album["release_year"])[:4]
            if release_year != str(album["release_year"]):
                raise RuntimeError(f"{album['album']}: selected release year {release_year} conflicts with approved original year.")
            for expected_title in album["tracks"]:
                row = matched[norm(expected_title)]
                recording = row["recording"]
                if not recording.get("id"):
                    raise RuntimeError(f"{album['album']} / {expected_title}: MusicBrainz release track has no recording ID.")
                rid = ensure_recording(db, recording)
                artist_credits = recording.get("artist-credit") or []
                if artist_credits:
                    import_recording_artist_credits(db, rid, [
                        {"id": str((x.get("artist") or {}).get("id") or ""),
                         "name": str(x.get("name") or (x.get("artist") or {}).get("name") or ""),
                         "entityType": str((x.get("artist") or {}).get("type") or "unknown").casefold()
                         if str((x.get("artist") or {}).get("type") or "").casefold() in {"person","group"}
                         else "unknown"}
                        for x in artist_credits
                        if (x.get("artist") or {}).get("id") and (x.get("name") or (x.get("artist") or {}).get("name"))
                    ])
                # Track-level recording lookup supplies work relationships and any
                # explicit recording artist credits; it is not inferred from the album roster.
                full_recording = client.get("recording", {
                    "id": recording["id"],
                    "inc": "artist-credits+work-rels+work-level-rels+artist-rels+isrcs+url-rels",
                })
                if full_recording.get("relations"):
                    import_work_relationships(db, rid, full_recording)
                if full_recording.get("artist-credit"):
                    import_recording_artist_credits(db, rid, [
                        {"id": str((x.get("artist") or {}).get("id") or ""),
                         "name": str(x.get("name") or (x.get("artist") or {}).get("name") or ""),
                         "entityType": str((x.get("artist") or {}).get("type") or "unknown").casefold()
                         if str((x.get("artist") or {}).get("type") or "").casefold() in {"person","group"}
                         else "unknown"}
                        for x in full_recording["artist-credit"]
                        if (x.get("artist") or {}).get("id") and (x.get("name") or (x.get("artist") or {}).get("name"))
                    ])
                db.execute(
                    """INSERT OR IGNORE INTO source_assertion
                       (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                        source_locator,confidence,assertion_status,notes)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (stable_id("pilot-track-title", f"{recording['id']}:{expected_title}"),
                     "recording", rid, "pilot_album_track_title", expected_title, SOURCE_ID,
                     f"https://musicbrainz.org/recording/{recording['id']}",
                     f"{album['album']} track {row['number']}", "medium", "candidate",
                     "Exact normalized match to an original-album track in the approved pilot manifest."),
                )
                total += 1
            import_release_appearance(db, release)
            print(f"Imported {album['album']}: {len(album['tracks'])} original-program tracks; MusicBrainz release {release['id']}.")
            db.commit()
    if total != expected:
        raise RuntimeError(f"Pilot invariant failed: expected {expected} track rows, imported {total}.")
    print(f"Pilot inventory complete: {total} expected album-track appearances across {len(manifest['albums'])} albums.")


if __name__ == "__main__":
    main()
