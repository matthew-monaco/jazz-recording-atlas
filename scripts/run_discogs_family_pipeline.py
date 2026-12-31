#!/usr/bin/env python3
"""Build the shared MusicBrainz, Discogs, and JTD jazz catalog from local staged sources."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.audit_discogs_master_families import build_report
from scripts.ingest_discogs import import_releases, iter_staged_discogs_releases
from scripts.ingest_musicbrainz_postgres_catalog import import_catalog as import_musicbrainz_catalog
from scripts.ingest_discogs_masters import import_master_records, iter_master_jsonl
from scripts.ingest_jtd import open_jtd_archive, iter_jtd_records, import_records

DERIVED_ROOT = ROOT / "artifacts"
DERIVED_DIR = DERIVED_ROOT / "discogs-2026-12-01"
DATABASE = DERIVED_ROOT / "atlas.sqlite3"
FAMILY_REPORT = DERIVED_DIR / "master-family-candidates.json"
JTD_ARCHIVE = Path("/mnt/e/MusicBrainzShadow/jazz-research-datasets/jtd/jazz-trio-database-v02.zip")
SUMMARY = DERIVED_DIR / "family-pipeline-summary.json"
RELEASE_JSONL = DERIVED_DIR / "jazz-releases.jsonl"
MASTER_JSONL = DERIVED_DIR / "jazz-masters.jsonl"
MUSICBRAINZ_RELEASE_CSV = DERIVED_DIR / "musicbrainz-release-export.csv"
MUSICBRAINZ_TRACK_CSV = DERIVED_DIR / "musicbrainz-release-track-export.csv"
MUSICBRAINZ_RECORDING_CSV = DERIVED_DIR / "musicbrainz-recording-export.csv"


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def validate_paths() -> None:
    derived_root = DERIVED_ROOT.resolve(strict=False)
    for path in (DATABASE, FAMILY_REPORT, SUMMARY, RELEASE_JSONL, MASTER_JSONL, MUSICBRAINZ_RELEASE_CSV, MUSICBRAINZ_TRACK_CSV, MUSICBRAINZ_RECORDING_CSV):
        resolved = path.resolve(strict=False)
        if resolved != derived_root and derived_root not in resolved.parents:
            raise ValueError(f"All generated and staged files must remain inside the runner workspace: {resolved}")
    for path in (RELEASE_JSONL, MASTER_JSONL, MUSICBRAINZ_RELEASE_CSV, MUSICBRAINZ_TRACK_CSV, MUSICBRAINZ_RECORDING_CSV):
        if not path.is_file():
            raise FileNotFoundError(f"Required staged input is missing: {path}")


def run() -> dict:
    validate_paths()
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    # Build beside the published database and replace it only after the full
    # three-source import succeeds. A failed rebuild must not destroy the
    # last completed catalog.
    build_database = DATABASE.with_name(DATABASE.name + ".building")
    build_database.unlink(missing_ok=True)
    with sqlite3.connect(build_database) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        musicbrainz_summary = import_musicbrainz_catalog(db, MUSICBRAINZ_RELEASE_CSV, MUSICBRAINZ_TRACK_CSV, MUSICBRAINZ_RECORDING_CSV)
        if not JTD_ARCHIVE.is_file():
            raise FileNotFoundError(f"Approved JTD metadata archive is missing: {JTD_ARCHIVE}")
        with open_jtd_archive(str(JTD_ARCHIVE)) as archive:
            jtd_seen, jtd_created, jtd_performers, jtd_leaders = import_records(db, iter_jtd_records(archive))
        with RELEASE_JSONL.open("rb") as release_stream:
            releases_scanned, recordings_matched, track_credits = import_releases(
                db, iter_staged_discogs_releases(release_stream)
            )
        with MASTER_JSONL.open("rb") as master_stream:
            masters_imported = import_master_records(
                db, iter_master_jsonl(master_stream), "2026-12-01"
            )
        report = build_report(db)
        report["database_context"] = {
            "musicbrainz_recordings_available": db.execute("SELECT COUNT(*) FROM recording").fetchone()[0],
            "musicbrainz_release_records": musicbrainz_summary["releases_imported"],
            "musicbrainz_release_tracks": musicbrainz_summary["release_tracks_imported"],
            "musicbrainz_release_group_families": musicbrainz_summary["release_group_families_imported"],
            "release_records_with_discogs_ids": db.execute(
                "SELECT COUNT(*) FROM release WHERE discogs_release_id IS NOT NULL"
            ).fetchone()[0],
        }
        _atomic_json(FAMILY_REPORT, report)
        summary = {
            "status": "completed",
            "source_dump_access": "Discogs staged JSONL, MusicBrainz PostgreSQL exports, and approved JTD metadata archive",
            "database": str(DATABASE),
            "derived_output_root": str(DERIVED_ROOT),
            "database_is_derived": True,
            "musicbrainz_import": musicbrainz_summary,
            "releases_scanned": releases_scanned,
            "recording_matches": recordings_matched,
            "track_artist_credits_imported": track_credits,
            "masters_imported": masters_imported,
            "jtd_recordings_processed": jtd_seen,
            "jtd_recordings_created": jtd_created,
            "jtd_performer_credits_added": jtd_performers,
            "jtd_leader_credits_added": jtd_leaders,
            "cross_source_recording_linking": "evidence-weighted fuzzy title and artist matching with soft duration evidence; explicit conflicting take numbers remain distinct",
            "jtd_musicbrainz_id_linking": "exact MusicBrainz recording MBID; unmatched Discogs tracks remain unlinked",
            "master_ids_examined": report["master_ids_examined"],
            "review_required_family_candidates": report["candidate_family_count"],
            "musicbrainz_recordings_available": report["database_context"]["musicbrainz_recordings_available"],
            "automatic_recording_merges": 0,
            "automatic_family_verifications": 0,
            "family_report": str(FAMILY_REPORT),
            "publication": "not_published",
        }
    db.close()
    os.replace(build_database, DATABASE)
    _atomic_json(SUMMARY, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    try:
        run()
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
