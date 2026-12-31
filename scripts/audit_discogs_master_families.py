#!/usr/bin/env python3
"""Build a read-only report of Discogs Master ID release-family candidates."""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from scripts.ingest_discogs import normalize_name


def release_snapshot(db: sqlite3.Connection, release_id: str) -> dict:
    row = db.execute(
        """SELECT id,title,release_date,release_date_precision,country,label,
                  catalog_number,format,discogs_release_id,musicbrainz_release_id
           FROM release WHERE id=?""",
        (release_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"master-ID evidence references missing release {release_id}")
    tracks = db.execute(
        """SELECT disc_number,track_number,position,track_title,duration_ms
           FROM release_track WHERE release_id=?
           ORDER BY disc_number,track_number,id""",
        (release_id,),
    ).fetchall()
    return {
        "release_id": row[0],
        "title": row[1],
        "release_date": row[2],
        "release_date_precision": row[3],
        "country": row[4],
        "label": row[5],
        "catalog_number": row[6],
        "format": row[7],
        "discogs_release_id": row[8],
        "musicbrainz_release_id": row[9],
        "tracks": [
            {
                "disc_number": track[0],
                "track_number": track[1],
                "position": track[2],
                "title": track[3],
                "duration_ms": track[4],
            }
            for track in tracks
        ],
    }


def tracklist_evidence(left: dict, right: dict) -> dict:
    left_titles = [normalize_name(track["title"]) for track in left["tracks"]]
    right_titles = [normalize_name(track["title"]) for track in right["tracks"]]
    left_titles = [title for title in left_titles if title]
    right_titles = [title for title in right_titles if title]
    left_set, right_set = set(left_titles), set(right_titles)
    union = left_set | right_set
    return {
        "left_track_count": len(left_titles),
        "right_track_count": len(right_titles),
        "shared_normalized_titles": len(left_set & right_set),
        "jaccard_title_overlap": round(len(left_set & right_set) / len(union), 4) if union else None,
        "ordered_title_similarity": round(SequenceMatcher(a=left_titles, b=right_titles).ratio(), 4)
        if left_titles and right_titles else None,
        "is_exact_ordered_tracklist": bool(left_titles) and left_titles == right_titles,
    }


def build_report(db: sqlite3.Connection) -> dict:
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "release_source_identifier" not in tables:
        raise ValueError("release_source_identifier table is missing; run the current Discogs importer first")
    grouped: dict[str, list[tuple[str, str, str | None, str | None]]] = defaultdict(list)
    for master_id, release_id, source_id, source_url, locator in db.execute(
        """SELECT external_id,release_id,source_id,source_url,source_locator
           FROM release_source_identifier
           WHERE namespace='discogs-master'
           ORDER BY external_id,release_id"""
    ):
        grouped[str(master_id)].append((str(release_id), str(source_id), source_url, locator))

    has_master_records = "discogs_master_source_record" in tables
    families = []
    for master_id, evidence_rows in sorted(grouped.items()):
        release_ids = sorted({row[0] for row in evidence_rows})
        if len(release_ids) < 2:
            continue
        releases = [release_snapshot(db, release_id) for release_id in release_ids]
        master_records = []
        main_release_claims = set()
        if has_master_records:
            for master_row in db.execute(
                """SELECT main_release_discogs_id,title,year,artists_json,genres_json,
                          styles_json,source_id,source_url,source_locator
                   FROM discogs_master_source_record WHERE master_id=?
                   ORDER BY source_locator""",
                (master_id,),
            ):
                main_release_id = master_row[0]
                if main_release_id:
                    main_release_claims.add(str(main_release_id))
                master_records.append({
                    "main_release_discogs_id": main_release_id,
                    "title": master_row[1],
                    "year": master_row[2],
                    "artists": json.loads(master_row[3] or "[]"),
                    "genres": json.loads(master_row[4] or "[]"),
                    "styles": json.loads(master_row[5] or "[]"),
                    "source_id": master_row[6],
                    "source_url": master_row[7],
                    "source_locator": master_row[8],
                })
        mapped_main_release_ids = []
        for claimed_id in sorted(main_release_claims):
            mapped = db.execute(
                """SELECT entity_id FROM external_identifier
                   WHERE entity_type='release' AND namespace='discogs-release'
                     AND external_id=?""",
                (claimed_id,),
            ).fetchone()
            if mapped and mapped[0] in release_ids:
                mapped_main_release_ids.append(mapped[0])
        ordered_by_date = sorted(
            releases,
            key=lambda release: (release["release_date"] or "9999", release["release_id"]),
        )
        pairwise = []
        for index, left in enumerate(releases):
            for right in releases[index + 1:]:
                pairwise.append({
                    "left_release_id": left["release_id"],
                    "right_release_id": right["release_id"],
                    "tracklist": tracklist_evidence(left, right),
                })
        families.append({
            "discogs_master_id": master_id,
            "candidate_status": "review_required",
            "automatic_family_creation": False,
            "possible_earliest_release_id": ordered_by_date[0]["release_id"],
            "earliest_release_note": "Date-based lead only; not proof of original issue.",
            "discogs_master_source_records": master_records,
            "discogs_main_release_claims": sorted(main_release_claims),
            "mapped_discogs_main_release_candidate_ids": mapped_main_release_ids,
            "main_release_note": "Discogs' main_release pointer is a source claim; it is not automatically verified as the original issue.",
            "release_count": len(releases),
            "releases": releases,
            "pairwise_tracklist_evidence": pairwise,
            "source_evidence": [
                {
                    "release_id": release_id,
                    "source_id": source_id,
                    "source_url": source_url,
                    "source_locator": locator,
                }
                for release_id, source_id, source_url, locator in evidence_rows
            ],
        })

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "read_only_candidate_report",
        "master_ids_examined": len(grouped),
        "candidate_family_count": len(families),
        "release_family_candidates": families,
        "limitations": [
            "A shared Discogs Master ID is a source assertion, not automatic proof of one album family.",
            "The report does not create or verify release_family records.",
            "A date-based earliest-edition lead is not proof of the original release.",
            "Compilation, expanded-edition, and tracklist differences require human review.",
            "Source identifiers and locators are retained independently for review.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with sqlite3.connect(args.db) as db:
        report = build_report(db)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "master_ids_examined": report["master_ids_examined"],
        "candidate_family_count": report["candidate_family_count"],
        "output": str(args.output),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
