#!/usr/bin/env python3
"""Expand the jazz recording inventory from MusicBrainz jazz and subgenre tags.

Only recordings explicitly returned by the community-tag search are added.
They remain candidate records; no session dates or personnel are inferred.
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
    import_recording_spotify_links,
    register_source, stable_id,
)

ROOT = Path(__file__).resolve().parents[1]
PAGE_SIZE = 100
SPLIT_THRESHOLD = 950

# Broad but jazz-specific community tags. Keep the search query itself in
# provenance; these tags are discovery signals, not reviewed genre assignments.
GENRE_TAGS = (
    "jazz", "swing", "big band", "dixieland", "trad jazz", "bebop",
    "hard bop", "post-bop", "cool jazz", "modal jazz", "free jazz",
    "avant-garde jazz", "spiritual jazz", "vocal jazz", "latin jazz",
    "afro-cuban jazz", "gypsy jazz", "jazz manouche", "jazz fusion",
    "jazz funk", "acid jazz", "nu jazz", "smooth jazz", "contemporary jazz",
    "chamber jazz", "third stream", "ethio-jazz", "stride", "ragtime",
    "bossa nova",
)


def genre_tag_query() -> str:
    clauses = []
    for tag in GENRE_TAGS:
        escaped = tag.replace('"', '\\"')
        clauses.append(f'tag:"{escaped}"' if " " in tag or "-" in tag else f"tag:{escaped}")
    return "(" + " OR ".join(clauses) + ")"


def date_query(start: str, end: str) -> str:
    return f"{genre_tag_query()} AND firstreleasedate:[{start} TO {end}]"


def undated_query() -> str:
    # MusicBrainz documents -field:* as the Lucene syntax for missing/null fields.
    return f"{genre_tag_query()} AND -firstreleasedate:*"


def add_recording_items(db: sqlite3.Connection, items: list[dict[str, Any]], discovery_query: str | None = None) -> dict[str, int]:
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
        precision_value = precision if first_release else None
        db.execute(
            """INSERT OR IGNORE INTO recording
            (id,canonical_title,duration_ms,earliest_release_date,
             earliest_release_precision,review_status)
            VALUES(?,?,?,?,?,'candidate')""",
            (recording_id, title, duration_ms, first_release, precision_value),
        )
        db.execute(
            """INSERT OR IGNORE INTO external_identifier
            (id,entity_type,entity_id,namespace,external_id,source_id)
            VALUES(?,?,?,?,?,?)""",
            (stable_id("recording-xid", mbid), "recording", recording_id,
             "musicbrainz-recording", mbid, SOURCE_ID),
        )
        # Fill gaps on existing recordings without overwriting established values.
        db.execute(
            """UPDATE recording SET
               canonical_title=CASE WHEN canonical_title IS NULL OR canonical_title='' THEN ? ELSE canonical_title END,
               duration_ms=COALESCE(duration_ms, ?),
               earliest_release_date=COALESCE(earliest_release_date, ?),
               earliest_release_precision=CASE
                   WHEN earliest_release_precision IS NOT NULL AND earliest_release_precision!='unknown' THEN earliest_release_precision
                   WHEN ? IS NOT NULL AND (earliest_release_date IS NULL OR earliest_release_date=?) THEN ?
                   ELSE earliest_release_precision END
               WHERE id=?""",
            (title, duration_ms, first_release, precision_value, first_release, precision_value, recording_id),
        )
        credits += import_recording_artist_credits(
            db, recording_id, artist_credit_entries(item.get("artist-credit"), {})
        )
        identifiers += import_recording_identifiers(db, recording_id, mbid, item.get("isrcs") or [])
        # Search responses do not normally include relationships, but preserve any
        # recording-level Spotify URL relations if supplied by an enriched result.
        identifiers += import_recording_spotify_links(db, recording_id, mbid, item)
        source_url = f"https://musicbrainz.org/recording/{mbid}"
        fields = [("title", title), ("musicbrainz_discovery_query", discovery_query or genre_tag_query())]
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
                VALUES(?,?,?,?,?,?,?,'recording-search:jazz-subgenre-tags','medium','candidate',?)""",
                (stable_id(f"assertion:{field}", f"{mbid}:{value}"), "recording", recording_id,
                 field, value, SOURCE_ID, source_url,
                 "MusicBrainz recording search result for the configured jazz and related-subgenre community tags; tags are discovery evidence, not reviewed genre classifications."),
            )
            assertions += int(db.total_changes > before)
        created += int(exists is None)
    return {"created": created, "credits": credits, "identifiers": identifiers, "assertions": assertions}


class JazzTagImporter:
    """Page-wise importer whose queue can be resumed from a JSON checkpoint."""

    CHECKPOINT_VERSION = 2

    def __init__(self, db: sqlite3.Connection, client: MusicBrainzClient, max_recordings: int,
                 checkpoint_path: Path | None = None, max_pages: int = 0):
        self.db = db
        self.client = client
        self.max_recordings = max_recordings if max_recordings > 0 else None
        self.checkpoint_path = checkpoint_path or (ROOT / "data" / "musicbrainz-jazz-tag-checkpoint.json")
        self.max_pages = max_pages
        self.scanned = self.created = self.pages = self.partitions = 0
        self.pending: list[dict[str, Any]] = []
        self.undated_complete = False

    def _at_limit(self) -> bool:
        return ((self.max_recordings is not None and self.scanned >= self.max_recordings)
                or (self.max_pages > 0 and self.pages >= self.max_pages))

    def _save_checkpoint(self, start_year: int, end_year: int) -> None:
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": self.CHECKPOINT_VERSION, "start_year": start_year,
                   "end_year": end_year, "pending": self.pending,
                   "undated_complete": self.undated_complete}
        temporary = self.checkpoint_path.with_suffix(self.checkpoint_path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.checkpoint_path)

    def _load_checkpoint(self, start_year: int, end_year: int) -> bool:
        if not self.checkpoint_path.exists():
            self.pending = [
                {"query": date_query(f"{year:04d}-01-01", f"{year:04d}-12-31"),
                 "depth": "year", "offset": 0, "count": None}
                for year in range(start_year, end_year + 1)
            ]
            self.pending.append({"query": undated_query(), "depth": "undated",
                                 "offset": 0, "count": None, "scope": "undated"})
            return False
        payload = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        if payload.get("version") not in {1, self.CHECKPOINT_VERSION}:
            raise ValueError("Unsupported MusicBrainz checkpoint version; move the checkpoint aside to start a fresh scan.")
        saved_start, saved_end = payload.get("start_year"), payload.get("end_year")
        if saved_start != start_year or not isinstance(saved_end, int) or saved_end > end_year:
            raise ValueError("Checkpoint year range is incompatible; use the original range or a new checkpoint file.")
        if not isinstance(payload.get("pending"), list):
            raise ValueError("Checkpoint has no valid pending-task list.")
        self.pending = payload["pending"]
        self.undated_complete = bool(payload.get("undated_complete", False))
        if not self.undated_complete and not any(task.get("scope") == "undated" for task in self.pending):
            self.pending.append({"query": undated_query(), "depth": "undated",
                                 "offset": 0, "count": None, "scope": "undated"})
        # The default end year advances over time; append newly eligible years.
        self.pending.extend(
            {"query": date_query(f"{year:04d}-01-01", f"{year:04d}-12-31"),
             "depth": "year", "offset": 0, "count": None}
            for year in range(saved_end + 1, end_year + 1)
        )
        return True

    @staticmethod
    def _split_tasks(query: str, depth: str) -> list[dict[str, Any]]:
        if depth == "year":
            start = query.rsplit("[", 1)[-1].split(" TO ", 1)[0]
            year = int(start[:4])
            return [
                {"query": date_query(f"{year:04d}-{month:02d}-01",
                                     f"{year:04d}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}"),
                 "depth": "month", "offset": 0, "count": None}
                for month in range(1, 13)
            ]
        start = query.rsplit("[", 1)[-1].split(" TO ", 1)[0]
        year, month = int(start[:4]), int(start[5:7])
        return [
            {"query": date_query(f"{year:04d}-{month:02d}-{day:02d}",
                                 f"{year:04d}-{month:02d}-{day:02d}"),
             "depth": "day", "offset": 0, "count": None}
            for day in range(1, calendar.monthrange(year, month)[1] + 1)
        ]

    def run(self, start_year: int, end_year: int) -> dict[str, Any]:
        resumed = self._load_checkpoint(start_year, end_year)
        print(f"Resuming MusicBrainz scan with {len(self.pending)} queued partitions." if resumed
              else f"Starting MusicBrainz scan for {start_year}-{end_year}.")
        paused_reason = None

        while self.pending and not self._at_limit():
            task = self.pending[0]
            query, depth = task["query"], task["depth"]
            offset, count = int(task.get("offset") or 0), task.get("count")
            try:
                page = self.client.get("recording", {"query": query, "limit": PAGE_SIZE, "offset": offset})
            except Exception as exc:
                paused_reason = f"MusicBrainz request failed; task retained for retry: {exc}"
                print(f"WARN {paused_reason} ({query}, offset={offset})")
                break

            self.partitions += int(offset == 0)
            if count is None:
                count = int(page.get("count") or len(page.get("recordings") or []))
                task["count"] = count
                if count > SPLIT_THRESHOLD and depth in {"year", "month"}:
                    self.pending[:1] = self._split_tasks(query, depth)
                    self._save_checkpoint(start_year, end_year)
                    continue

            items = page.get("recordings") or []
            if not items:
                completed_task = self.pending.pop(0)
                if completed_task.get("scope") == "undated":
                    self.undated_complete = True
                self._save_checkpoint(start_year, end_year)
                continue
            if self.max_recordings is not None:
                items = items[:max(0, self.max_recordings - self.scanned)]
                if not items:
                    break

            result = add_recording_items(self.db, items, task["query"])
            self.db.commit()
            self.scanned += len(items)
            self.created += result["created"]
            self.pages += 1
            next_offset = offset + len(items)
            print(f"PAGE {self.pages}: {len(items)} results, {result['created']} new; total {self.created} new / {self.scanned} scanned")
            recording_budget_reached = (self.max_recordings is not None
                                         and self.scanned >= self.max_recordings)
            if recording_budget_reached:
                # Keep this page's original cursor; a later unbounded run can safely
                # replay it because recording identifiers are imported idempotently.
                pass
            elif next_offset < int(count) and len(items) == PAGE_SIZE:
                task["offset"] = next_offset
                task["count"] = count
            else:
                completed_task = self.pending.pop(0)
                if completed_task.get("scope") == "undated":
                    self.undated_complete = True
            # Persist only after the matching SQLite page transaction commits.
            self._save_checkpoint(start_year, end_year)
            if recording_budget_reached:
                break

        complete = not self.pending
        if self._at_limit() and self.pending:
            paused_reason = "Run page/recording budget reached; remaining work checkpointed."
        if complete:
            paused_reason = None
        return {"scanned_search_results": self.scanned, "new_recordings": self.created,
                "pages": self.pages, "partitions": self.partitions,
                "remaining_partitions": len(self.pending), "complete": complete,
                "paused_reason": paused_reason, "resumed": resumed}

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--max-recordings", type=int, default=0, help="Optional positive safety limit; 0 (default) imports all paginated results")
    parser.add_argument("--start-year", type=int, default=1900)
    parser.add_argument("--end-year", type=int, default=date.today().year + 1)
    parser.add_argument("--pause", type=float, default=1.1)
    parser.add_argument("--max-retries", type=int, default=5)
    parser.add_argument("--checkpoint", default=str(ROOT / "data" / "musicbrainz-jazz-tag-checkpoint.json"))
    parser.add_argument("--max-pages", type=int, default=500, help="Pages to process per run; 0 means no page budget")
    args = parser.parse_args()
    if args.max_recordings < 0:
        raise SystemExit("--max-recordings must be zero (unlimited) or a positive integer")
    if args.max_pages < 0:
        raise SystemExit("--max-pages must be zero (unlimited) or a positive integer")
    if args.start_year > args.end_year:
        raise SystemExit("--start-year must not exceed --end-year")
    path = Path(args.db)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        register_source(db)
        importer = JazzTagImporter(db, MusicBrainzClient(args.pause, args.max_retries), args.max_recordings, Path(args.checkpoint), args.max_pages)
        result = importer.run(args.start_year, args.end_year)
    print(json.dumps({"source": SOURCE_ID, **result}, sort_keys=True))
    if not result["complete"]:
        print("MusicBrainz jazz-tag scan is checkpointed and will resume on the next refresh.")


if __name__ == "__main__":
    main()
