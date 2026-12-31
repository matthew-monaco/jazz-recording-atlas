#!/usr/bin/env python3
"""Audit fuzzy Discogs release-track to MusicBrainz recording candidates.

Reads the atlas SQLite database and writes a review report only. It never links,
merges, edits, or deletes catalogue records.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from scripts.fuzzy_recording_match import candidate_pairs


def load_catalogues(db: sqlite3.Connection):
    recording_artists = defaultdict(list)
    for recording_id, name in db.execute(
        "SELECT recording_id, credited_name FROM recording_artist_credit ORDER BY display_order"
    ):
        recording_artists[recording_id].append(name)

    recordings = []
    for rid, title, duration in db.execute(
        "SELECT id, canonical_title, duration_ms FROM recording WHERE canonical_title IS NOT NULL"
    ):
        recordings.append({
            "id": rid, "title": title, "duration_ms": duration,
            "artists": recording_artists.get(rid, []), "catalogue": "MusicBrainz",
        })

    release_artists = defaultdict(list)
    for release_id, name in db.execute(
        "SELECT release_id, credited_name FROM release_artist_credit ORDER BY display_order"
    ):
        release_artists[release_id].append(name)

    tracks = []
    query = """
        SELECT rt.id, rt.release_id, rt.track_title, rt.duration_ms, rt.position,
               r.title, r.release_date, r.label, r.catalog_number, r.discogs_release_id
        FROM release_track rt JOIN release r ON r.id=rt.release_id
        WHERE rt.recording_id IS NULL AND r.discogs_release_id IS NOT NULL
    """
    for row in db.execute(query):
        track_id, release_id, title, duration, position, release_title, date, label, catno, discogs_id = row
        tracks.append({
            "id": track_id, "title": title, "duration_ms": duration,
            "artists": release_artists.get(release_id, []), "catalogue": "Discogs",
            "releaseId": release_id, "discogsReleaseId": discogs_id,
            "releaseTitle": release_title, "releaseDate": date,
            "label": label, "catalogNumber": catno, "position": position,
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
                    "releaseDate", "label", "catalogNumber", "position", "artists", "duration_ms"
                )
            },
            "musicbrainz": {
                key: right.get(key) for key in ("id", "title", "artists", "duration_ms")
            },
            "decision": "unreviewed",
            "linkApplied": False,
        })
    return {
        "schemaVersion": 1,
        "discogsUnlinkedTrackCount": len(tracks),
        "musicbrainzRecordingCount": len(recordings),
        "candidatePairCount": len(results),
        "automaticLinksApplied": 0,
        "policy": (
            "Fuzzy matching broadens discovery across Discogs and MusicBrainz. "
            "Scores and evidence are review aids, not identity decisions. Explicit "
            "take/performance conflicts are excluded. No links or merges are applied."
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
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print(
        f"Found {report['candidatePairCount']} cross-catalogue candidates from "
        f"{report['discogsUnlinkedTrackCount']} unlinked Discogs tracks and "
        f"{report['musicbrainzRecordingCount']} MusicBrainz recordings; "
        "0 links or merges applied."
    )


if __name__ == "__main__":
    main()
