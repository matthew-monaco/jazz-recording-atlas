#!/usr/bin/env python3
"""Import staged Discogs Master records as source evidence, never canonical families."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import BinaryIO, Iterator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingest_discogs import SOURCE_ID, register_source, stable_id


def iter_master_jsonl(stream: BinaryIO) -> Iterator[dict]:
    for line_number, raw_line in enumerate(stream, start=1):
        if not raw_line.strip():
            continue
        try:
            record = json.loads(raw_line)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError(f"invalid Discogs Master JSONL at line {line_number}: {error}") from error
        if not isinstance(record, dict):
            raise ValueError(f"Discogs Master JSONL line {line_number} must be an object")
        if not record.get("discogs_master_id") or not record.get("title"):
            raise ValueError(f"Discogs Master JSONL line {line_number} lacks a master ID or title")
        yield record


def import_master_records(db: sqlite3.Connection, records: Iterator[dict], snapshot_label: str) -> int:
    register_source(db)
    db.execute(
        """CREATE TABLE IF NOT EXISTS discogs_master_source_record (
             id TEXT PRIMARY KEY,
             master_id TEXT NOT NULL,
             main_release_discogs_id TEXT,
             title TEXT NOT NULL,
             year TEXT,
             artists_json TEXT NOT NULL DEFAULT '[]',
             genres_json TEXT NOT NULL DEFAULT '[]',
             styles_json TEXT NOT NULL DEFAULT '[]',
             source_id TEXT NOT NULL REFERENCES source(id),
             source_url TEXT,
             source_locator TEXT NOT NULL,
             UNIQUE(master_id,source_id,source_locator)
           )"""
    )
    db.execute(
        """CREATE INDEX IF NOT EXISTS idx_discogs_master_source_record_master
           ON discogs_master_source_record(master_id)"""
    )
    imported = 0
    for record in records:
        master_id = str(record["discogs_master_id"]).strip()
        if not master_id:
            continue
        source_locator = f"Master {master_id}; Discogs data dump {snapshot_label}"
        cursor = db.execute(
            """INSERT OR IGNORE INTO discogs_master_source_record
               (id,master_id,main_release_discogs_id,title,year,artists_json,
                genres_json,styles_json,source_id,source_url,source_locator)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                stable_id("discogs-master-source-record", f"{master_id}:{snapshot_label}"),
                master_id,
                str(record.get("main_release_discogs_id") or "").strip() or None,
                str(record["title"]).strip(),
                str(record.get("year") or "").strip() or None,
                json.dumps(record.get("artists") or [], ensure_ascii=False),
                json.dumps(record.get("genres") or [], ensure_ascii=False),
                json.dumps(record.get("styles") or [], ensure_ascii=False),
                SOURCE_ID,
                record.get("source_url") or f"https://www.discogs.com/master/{master_id}",
                source_locator,
            ),
        )
        imported += cursor.rowcount
    db.commit()
    return imported


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Staged Jazz Discogs Masters JSONL")
    parser.add_argument("--db", type=Path, required=True, help="Separate derived SQLite database")
    parser.add_argument("--snapshot-label", default="unspecified", help="Dump date or provenance label")
    args = parser.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        with args.input.open("rb") as stream:
            count = import_master_records(db, iter_master_jsonl(stream), args.snapshot_label)
    print(json.dumps({
        "status": "completed",
        "masters_imported": count,
        "snapshot_label": args.snapshot_label,
        "database": str(args.db),
        "canonical_family_creation": "none",
    }, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
