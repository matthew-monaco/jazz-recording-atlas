#!/usr/bin/env python3
"""Expand the jazz recording inventory from MusicBrainz paginated tag search.

Only recordings explicitly returned by the jazz-tag search are added. They
remain candidate records; no session dates or personnel are inferred.
"""
from __future__ import annotations
import argparse
import calendar
import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from scripts.ingest_musicbrainz import (
    SOURCE_ID, MusicBrainzClient, artist_credit_entries,
    import_recording_artist_credits, import_recording_identifiers,
    register_source, stable_id,
)

ROOT = Path(__file__).resolve().parents[1]
PAGE_SIZE = 100
SPLIT_THRESHOLD = 950


def date_query(start: str, end: str) -> str:
    return f"tag:jazz AND firstreleasedate:[{start} TO {end}]"


def add_recording_items(db: sqlite3.Connection, items: list[dict[str, Any]]) -> dict[str, int]:
    created = credits = identifiers = assertions = 0
    for item in items:
        mbid = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        if not mbid or not title:
            continue
        recording_id = stable_id("recording", mbid)
        exists = db.execute(
            """SELECT 1 FROM external_identifier
            WHERE entity_type='recording' AND namespace='musicbrainz-recording' AND external_id=?""",
            (mbid,),
        ).fetchone()
        length = item.get("length")
        try:
            duration_ms = int(length) if length is not None and int(length) > 0 else None
        except (TypeError, ValueError):
            duration_ms = None
        first_release = str(item.get("first-release-date") or "").strip() or None
        precision = ("day" if first_release and len(first_release) >= 10 else
                     "month" if first_release and len(first_release) >= 7 else
                     "year" if first_release and len(first_release) >= 4 else "unknown")
        db.execute(
            """INSERT OR IGNORE INTO recording
            (id,canonical_title,duration_ms,earliest_release_date,
             earliest_release_precision,review_status)
            VALUES(?,?,?,?,?,'candidate')""",
            (recording_id, title, duration_ms, first_release, precision),
        )
        db.execute(
            """INSERT OR IGNORE INTO external_identifier
            (id,entity_type,entity_id,namespace,external_id,source_id)
            VALUES(?,?,?,?,?,?)""",
            (stable_id("recording-xid", mbid), "recording", recording_id,
             "musicbrainz-recording", mbid, SOURCE_ID),
        )
        credits += import_recording_artist_credits(
            db, recording_id, artist_credit_entries(item.get("artist-credit"), {})
        )
        identifiers += import_recording_identifiers(db, recording_id, mbid, item.get("isrcs") or [])
        source_url = f"https://musicbrainz.org/recording/{mbid}"
        fields = [("title", title), ("musicbrainz_tag", "jazz")]
        if duration_ms is not None:
            fields.append(("duration_ms", str(duration_ms)))
        if first_release:
            fields.append(("earliest_release_date", first_release))
        for field, value in fields:
            before = db.total_changes
            db.execute(
                """INSERT OR IGNORE INTO source_assertion
                (id,entity_type,entity_id,field_name,asserted_value,source_id,
                 source_url,source_locator,confidence,assertion_status,notes)
                VALUES(?,?,?,?,?,?,?,'recording-search:tag:jazz','medium','candidate',?)""",
                (stable_id(f"assertion:{field}", mbid), "recording", recording_id,
                 field, value, SOURCE_ID, source_url,
                 "MusicBrainz recording search result for tag:jazz; community-applied tag is discovery evidence, not a reviewed genre classification."),
            )
            assertions += int(db.total_changes > before)
        created += int(exists is None)
    return {"created": created, "credits": credits, "identifiers": identifiers, "assertions": assertions}


class JazzTagImporter:
    def __init__(self, db: sqlite3.Connection, client: MusicBrainzClient, max_recordings: int):
        self.db = db
        self.client = client
        self.max_recordings = max_recordings if max_recordings > 0 else None
        self.scanned = self.created = self.pages = self.partitions = 0

    def _at_limit(self) -> bool:
        return self.max_recordings is not None and self.scanned >= self.max_recordings

    def _process_page(self, items: list[dict[str, Any]]) -> None:
        if not items or self._at_limit():
            return
        batch = items if self.max_recordings is None else items[: self.max_recordings - self.scanned]
        result = add_recording_items(self.db, batch)
        self.db.commit()
        self.scanned += len(batch)
        self.created += result["created"]
        self.pages += 1
        print(f"PAGE {self.pages}: {len(batch)} results, {result['created']} new; total {self.created} new / {self.scanned} scanned")

    def fetch_partition(self, query: str, depth: str = "year") -> None:
        if self._at_limit():
            return
        try:
            first = self.client.get("recording", {"query": query, "limit": PAGE_SIZE, "offset": 0})
        except Exception as exc:
            print(f"WARN unavailable MusicBrainz partition ({query}): {exc}")
            return
        self.partitions += 1
        count = int(first.get("count") or len(first.get("recordings") or []))
        if count > SPLIT_THRESHOLD and depth in {"year", "month"}:
            if depth == "year":
                start = query.rsplit("[", 1)[-1].split(" TO ", 1)[0]
                year = int(start[:4])
                for month in range(1, 13):
                    last = calendar.monthrange(year, month)[1]
                    lo, hi = f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last:02d}"
                    self.fetch_partition(date_query(lo, hi), "month")
                    if self._at_limit():
                        return
            else:
                start = query.rsplit("[", 1)[-1].split(" TO ", 1)[0]
                year, month = int(start[:4]), int(start[5:7])
                last = calendar.monthrange(year, month)[1]
                for day in range(1, last + 1):
                    value = f"{year:04d}-{month:02d}-{day:02d}"
                    self.fetch_partition(date_query(value, value), "day")
                    if self._at_limit():
                        return
            return

        offset, page = 0, first
        while not self._at_limit():
            items = page.get("recordings") or []
            if not items:
                break
            self._process_page(items)
            offset += len(items)
            if offset >= count or len(items) < PAGE_SIZE:
                break
            try:
                page = self.client.get("recording", {"query": query, "limit": PAGE_SIZE, "offset": offset})
            except Exception as exc:
                print(f"WARN page unavailable ({query}, offset={offset}): {exc}")
                break

    def run(self, start_year: int, end_year: int) -> dict[str, int]:
        for year in range(start_year, end_year + 1):
            lo, hi = f"{year:04d}-01-01", f"{year:04d}-12-31"
            self.fetch_partition(date_query(lo, hi), "year")
            if self._at_limit():
                break
        return {"scanned_search_results": self.scanned, "new_recordings": self.created,
                "pages": self.pages, "partitions": self.partitions}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--max-recordings", type=int, default=0, help="Optional positive safety limit; 0 (default) imports all paginated results")
    parser.add_argument("--start-year", type=int, default=1900)
    parser.add_argument("--end-year", type=int, default=date.today().year + 1)
    parser.add_argument("--pause", type=float, default=1.1)
    parser.add_argument("--max-retries", type=int, default=5)
    args = parser.parse_args()
    if args.max_recordings < 0:
        raise SystemExit("--max-recordings must be zero (unlimited) or a positive integer")
    if args.start_year > args.end_year:
        raise SystemExit("--start-year must not exceed --end-year")
    path = Path(args.db)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        register_source(db)
        importer = JazzTagImporter(db, MusicBrainzClient(args.pause, args.max_retries), args.max_recordings)
        result = importer.run(args.start_year, args.end_year)
    print(json.dumps({"source": SOURCE_ID, **result}, sort_keys=True))


if __name__ == "__main__":
    main()
