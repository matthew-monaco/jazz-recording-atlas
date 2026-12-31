#!/usr/bin/env python3
"""Build a Discogs-only album-family review database from staged JSONL files."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.audit_discogs_master_families import build_report
from scripts.ingest_discogs import import_releases, iter_staged_discogs_releases
from scripts.ingest_discogs_masters import import_master_records, iter_master_jsonl

DERIVED_DIR = Path(r"E:\MusicBrainzShadow\atlas-derived\discogs-2026-12-01")
DATABASE = Path(r"E:\MusicBrainzShadow\atlas-derived\atlas.sqlite3")
FAMILY_REPORT = DERIVED_DIR / "master-family-candidates.json"
SUMMARY = DERIVED_DIR / "family-pipeline-summary.json"
RELEASE_JSONL = DERIVED_DIR / "jazz-releases.jsonl"
MASTER_JSONL = DERIVED_DIR / "jazz-masters.jsonl"
DUMP_CONTAINER = Path(r"E:\MusicBrainzShadow\discogs-dumps")


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def validate_paths() -> None:
    dump_container = DUMP_CONTAINER.resolve(strict=False)
    for path in (DATABASE, FAMILY_REPORT, SUMMARY):
        resolved = path.resolve(strict=False)
        if resolved == dump_container or dump_container in resolved.parents:
            raise ValueError(f"Derived output must not be written inside the source dump container: {resolved}")
    for path in (RELEASE_JSONL, MASTER_JSONL):
        if not path.is_file():
            raise FileNotFoundError(f"Required staged input is missing: {path}")
        resolved = path.resolve(strict=True)
        if dump_container in resolved.parents:
            raise ValueError(f"Staged JSONL must be outside the source dump container: {resolved}")


def run() -> dict:
    validate_paths()
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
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
            "release_records_with_discogs_ids": db.execute(
                "SELECT COUNT(*) FROM release WHERE discogs_release_id IS NOT NULL"
            ).fetchone()[0],
        }
        _atomic_json(FAMILY_REPORT, report)
        summary = {
            "status": "completed",
            "source_dump_access": "none; this stage consumes only the two staged JSONL files",
            "database": str(DATABASE),
            "database_is_derived": True,
            "releases_scanned": releases_scanned,
            "recording_matches": recordings_matched,
            "track_artist_credits_imported": track_credits,
            "masters_imported": masters_imported,
            "master_ids_examined": report["master_ids_examined"],
            "review_required_family_candidates": report["candidate_family_count"],
            "musicbrainz_recordings_available": report["database_context"]["musicbrainz_recordings_available"],
            "automatic_recording_merges": 0,
            "automatic_family_verifications": 0,
            "family_report": str(FAMILY_REPORT),
            "publication": "not_published",
        }
        _atomic_json(SUMMARY, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    try:
        run()
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
