#!/usr/bin/env python3
"""Normalize saved MusicBrainz release JSON into album-family and track-level review data.

The output is evidence-oriented candidate data, not publication-ready catalogue
content. Release editions and their tracklists remain separate and ordered.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def life_dates(artist: dict) -> dict:
    span = artist.get("life-span") or {}
    return {
        "begin": span.get("begin"),
        "end": span.get("end"),
        "ended": span.get("ended"),
    }


def person_credit(artist: dict, instrument: list[str] | None = None) -> dict:
    return {
        "name": artist.get("name") or artist.get("sort-name") or "",
        "musicbrainz_artist_id": artist.get("id"),
        "disambiguation": artist.get("disambiguation") or None,
        "life_dates": life_dates(artist),
        "instruments": list(dict.fromkeys(instrument or [])),
    }


def dedupe_people(items: list[dict]) -> list[dict]:
    result = {}
    for item in items:
        key = item.get("musicbrainz_artist_id") or item.get("name", "").casefold()
        if not key:
            continue
        if key not in result:
            result[key] = item
        else:
            result[key]["instruments"] = list(dict.fromkeys(
                result[key].get("instruments", []) + item.get("instruments", [])
            ))
            if not any(result[key].get("life_dates", {}).values()) and any(item.get("life_dates", {}).values()):
                result[key]["life_dates"] = item["life_dates"]
    return list(result.values())


def track_record(medium: dict, track: dict, release: dict, response_sha: str) -> dict:
    recording = track.get("recording") or {}
    composers, lyricists, personnel, works = [], [], [], []
    recording_date_candidates = []
    for relation in recording.get("relations") or []:
        relation_type = str(relation.get("type") or "").casefold()
        if relation_type == "instrument" and isinstance(relation.get("artist"), dict):
            personnel.append(person_credit(relation["artist"], relation.get("attributes") or []))
        if relation.get("begin") and relation_type in {"performance", "recording"}:
            recording_date_candidates.append({
                "date": relation["begin"],
                "relationship_type": relation_type,
                "source": "MusicBrainz recording relationship",
            })
        work = relation.get("work")
        if relation.get("target-type") == "work" and isinstance(work, dict):
            works.append({
                "musicbrainz_work_id": work.get("id"),
                "title": work.get("title"),
                "disambiguation": work.get("disambiguation") or None,
            })
            for work_relation in work.get("relations") or []:
                role = str(work_relation.get("type") or "").casefold()
                artist = work_relation.get("artist")
                if not isinstance(artist, dict):
                    continue
                if role == "composer":
                    composers.append(person_credit(artist))
                elif role in {"lyricist", "writer", "librettist"}:
                    lyricists.append({**person_credit(artist), "relationship_role": role})

    return {
        "position": track.get("position"),
        "track_number": track.get("number"),
        "title": track.get("title") or recording.get("title") or "",
        "duration_ms": track.get("length") or recording.get("length"),
        "track_artist_credit": track.get("artist-credit") or recording.get("artist-credit") or [],
        "recording_mbid": recording.get("id"),
        "recording_title": recording.get("title"),
        "recording_disambiguation": recording.get("disambiguation") or None,
        "recording_first_release_date": recording.get("first-release-date"),
        "recording_date_candidates": recording_date_candidates,
        "works": works,
        "composers": dedupe_people(composers),
        "lyricists": dedupe_people(lyricists),
        "lyricist_status": "credited" if lyricists else "not_recorded_in_musicbrainz",
        "track_specific_personnel": dedupe_people(personnel),
        "source": {
            "release_mbid": release.get("id"),
            "response_sha256": response_sha,
            "medium_position": medium.get("position"),
            "track_position": track.get("position"),
        },
    }


def build(input_dir: Path, output_path: Path) -> dict:
    releases_dir = input_dir / "releases"
    families = {}
    processed = 0
    for path in sorted(releases_dir.glob("*.json")):
        raw = path.read_bytes()
        release = json.loads(raw)
        if not isinstance(release.get("media"), list):
            continue
        processed += 1
        release_id = release.get("id") or path.stem
        group = release.get("release-group") or {}
        group_id = group.get("id")
        family_key = "release-group:" + group_id if group_id else "release:" + release_id
        family = families.setdefault(family_key, {
            "album_family_key": family_key,
            "release_group_mbid": group_id,
            "title": group.get("title") or release.get("title") or "",
            "artist_credit": release.get("artist-credit") or [],
            "earliest_release_date_candidate": None,
            "earliest_release_year_candidate": None,
            "editions": [],
            "review_status": "candidate_not_publication_ready",
            "source": "MusicBrainz Web Service v2 release lookup",
        })
        release_date = release.get("date") or ""
        if release_date and (not family["earliest_release_date_candidate"] or release_date < family["earliest_release_date_candidate"]):
            family["earliest_release_date_candidate"] = release_date
            family["earliest_release_year_candidate"] = release_date[:4]
        edition = {
            "release_mbid": release_id,
            "title": release.get("title") or "",
            "date": release_date or None,
            "country": release.get("country"),
            "status": release.get("status"),
            "barcode": release.get("barcode"),
            "label_info": release.get("label-info") or [],
            "artist_credit": release.get("artist-credit") or [],
            "release_group_mbid": group_id,
            "response_sha256": hashlib.sha256(raw).hexdigest(),
            "media": [],
        }
        for medium in release.get("media") or []:
            medium_out = {
                "position": medium.get("position"),
                "format": medium.get("format"),
                "title": medium.get("title"),
                "track_count": medium.get("track-count"),
                "tracks": [
                    track_record(medium, track, release, edition["response_sha256"])
                    for track in medium.get("tracks") or []
                ],
            }
            edition["media"].append(medium_out)
        family["editions"].append(edition)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for family in sorted(families.values(), key=lambda x: (
            x.get("earliest_release_date_candidate") or "9999",
            x.get("title") or "",
            x["album_family_key"],
        )):
            family["editions"].sort(key=lambda x: (x.get("date") or "9999", x["release_mbid"]))
            handle.write(json.dumps(family, ensure_ascii=False, separators=(",", ":")) + "\n")
    return {
        "release_records_processed": processed,
        "album_families": len(families),
        "output": str(output_path),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "policy": "preserve release editions; track personnel is recording-relationship evidence only; no auto-publication",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("data/musicbrainz-catalog"))
    parser.add_argument("--output", type=Path, default=Path("data/musicbrainz-catalog/album-families.jsonl"))
    args = parser.parse_args()
    print(json.dumps(build(args.input_dir, args.output), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
