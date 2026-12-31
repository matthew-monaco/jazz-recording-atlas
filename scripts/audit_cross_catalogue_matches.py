#!/usr/bin/env python3
"""Audit fuzzy Discogs release-track to MusicBrainz recording candidates.

Reads the atlas SQLite database and writes a review report only. It never links,
merges, edits, or deletes catalogue records.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.fuzzy_recording_match import candidate_pairs


def _table_exists(db: sqlite3.Connection, name: str) -> bool:
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def load_catalogues(db: sqlite3.Connection):
    recording_artists = defaultdict(list)
    for recording_id, name in db.execute(
        "SELECT recording_id, credited_name FROM recording_artist_credit ORDER BY display_order"
    ):
        recording_artists[recording_id].append(name)

    recordings = []
    for rid, title, duration, recording_date in db.execute(
        """SELECT id, canonical_title, duration_ms, recording_date
           FROM recording WHERE canonical_title IS NOT NULL"""
    ):
        recordings.append({
            "id": rid, "title": title, "duration_ms": duration,
            "recording_date": recording_date,
            "artists": recording_artists.get(rid, []), "catalogue": "MusicBrainz",
        })

    release_artists = defaultdict(list)
    if _table_exists(db, "release_source_artist_credit"):
        for release_id, name in db.execute(
            """SELECT release_id, credited_name FROM release_source_artist_credit
               WHERE source_id='discogs-data-dump' ORDER BY display_order"""
        ):
            release_artists[release_id].append(name)
    else:
        # Compatibility with databases created before source-specific release
        # credits were added to the schema.
        for release_id, name in db.execute(
            "SELECT release_id, credited_name FROM release_artist_credit ORDER BY display_order"
        ):
            release_artists[release_id].append(name)

    has_track_credits = _table_exists(db, "release_track_artist_credit")
    track_artists = defaultdict(list)
    if has_track_credits:
        for track_id, name in db.execute(
            """SELECT release_track_id, credited_name
               FROM release_track_artist_credit ORDER BY display_order"""
        ):
            track_artists[track_id].append(name)

    tracks = []
    query = """
        SELECT rt.id, rt.release_id, rt.track_title, rt.duration_ms, rt.position,
               r.title, r.release_date, r.label, r.catalog_number, r.discogs_release_id
        FROM release_track rt JOIN release r ON r.id=rt.release_id
        WHERE rt.recording_id IS NULL AND r.discogs_release_id IS NOT NULL
    """
    for row in db.execute(query):
        track_id, release_id, title, duration, position, release_title, date, label, catno, discogs_id = row
        exact_track_artists = track_artists.get(track_id, [])
        tracks.append({
            "id": track_id, "title": title, "duration_ms": duration,
            "artists": exact_track_artists or release_artists.get(release_id, []),
            "artist_credit_scope": "track" if exact_track_artists else "release_fallback",
            "catalogue": "Discogs", "releaseId": release_id,
            "discogsReleaseId": discogs_id, "releaseTitle": release_title,
            "releaseDate": date, "label": label, "catalogNumber": catno,
            "position": position,
        })
    return tracks, recordings


def build_report(tracks: list[dict], recordings: list[dict]) -> dict:
    pairs = candidate_pairs(tracks, recordings)
    track_by_id = {row["id"]: row for row in tracks}
    recording_by_id = {row["id"]: row for row in recordings}
    results = []
    for pair in pairs:
        left = track_by_id[pair["leftId"]]
        right = recording_by_id[pair["rightId"]]
        results.append({
            **pair,
            "discogs": {
                key: left.get(key) for key in (
                    "id", "title", "releaseId", "discogsReleaseId", "releaseTitle",
                    "releaseDate", "label", "catalogNumber", "position", "artists",
                    "artist_credit_scope", "duration_ms"
                )
            },
            "musicbrainz": {
                key: right.get(key) for key in (
                    "id", "title", "artists", "duration_ms", "recording_date"
                )
            },
            "decision": "unreviewed",
            "linkApplied": False,
        })
    return {
        "schemaVersion": 2,
        "discogsUnlinkedTrackCount": len(tracks),
        "musicbrainzRecordingCount": len(recordings),
        "candidatePairCount": len(results),
        "automaticLinksApplied": 0,
        "policy": (
            "Track-level Discogs artist credits are preferred. Album-level artist "
            "credits are explicitly marked as weaker fallback evidence and require "
            "near-exact title and artist agreement. Explicit take/live-studio/vocal "
            "conflicts are excluded; date and mix differences are surfaced for review. "
            "No links or merges are applied."
        ),
        "pairs": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/atlas.sqlite3")
    parser.add_argument("--output", default="data/reconciliation/cross-catalogue-candidates.json")
    args = parser.parse_args()
    with sqlite3.connect(args.db) as db:
        tracks, recordings = load_catalogues(db)
    report = build_report(tracks, recordings)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Found {report['candidatePairCount']} cross-catalogue candidates from "
        f"{report['discogsUnlinkedTrackCount']} unlinked Discogs tracks and "
        f"{report['musicbrainzRecordingCount']} MusicBrainz recordings; "
        "0 links or merges applied."
    )


if __name__ == "__main__":
    main()
