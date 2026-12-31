#!/usr/bin/env python3
"""Conservatively match Discogs track-level credits to MusicBrainz recordings."""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sqlite3
import sys
import time
import unicodedata
import uuid
from collections import defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, BinaryIO, Iterator

import requests
from urllib3.exceptions import HTTPError as Urllib3HTTPError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.parse_discogs import iter_jazz_releases
from scripts.recording_matcher import match_recording_sqlite
SOURCE_ID = "discogs-data-dump"
SOURCE_URL = "https://www.discogs.com/"
NAMESPACE = uuid.UUID("4a8d3d7d-14c8-4bb8-9f3b-40c71a12c8e7")
DURATION_TOLERANCE_MS = 3000


def stable_id(kind: str, value: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{value}"))


def ensure_release_source_identifier_table(db: sqlite3.Connection) -> None:
    """Create the many-to-many source-ID table and migrate legacy master links."""
    db.execute(
        """CREATE TABLE IF NOT EXISTS release_source_identifier (
             id TEXT PRIMARY KEY,
             release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,
             source_id TEXT NOT NULL REFERENCES source(id),
             namespace TEXT NOT NULL,
             external_id TEXT NOT NULL,
             source_url TEXT,
             source_locator TEXT,
             UNIQUE(release_id,source_id,namespace,external_id)
           )"""
    )
    db.execute(
        """CREATE INDEX IF NOT EXISTS idx_release_source_identifier_lookup
           ON release_source_identifier(namespace,external_id)"""
    )
    # Older imports stored a Discogs master as if it uniquely identified one
    # release. Preserve that surviving assertion while new imports fan the same
    # master ID out to every edition that Discogs associates with it.
    legacy = db.execute(
        """SELECT entity_id,external_id,source_id FROM external_identifier
           WHERE entity_type='release' AND namespace='discogs-master'"""
    ).fetchall()
    for release_id, master_id, source_id in legacy:
        db.execute(
            """INSERT OR IGNORE INTO release_source_identifier
               (id,release_id,source_id,namespace,external_id,source_url,source_locator)
               VALUES(?,?,?,?,?,?,?)""",
            (stable_id("discogs-master-source-id", f"{release_id}:{master_id}"),
             release_id, source_id or SOURCE_ID, "discogs-master", master_id,
             f"https://www.discogs.com/master/{master_id}", "Legacy release master_id field"),
        )




def normalize_name(value: str | None) -> str:
    if not value:
        return ""
    value = re.sub(r"\s*\(\d+\)\s*$", "", value.strip())
    value = unicodedata.normalize("NFKD", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def instrument_names(role: str | None) -> list[str]:
    """Return conservative instrument labels; non-performance roles are ignored."""
    if not role:
        return []
    found: list[str] = []
    text = role.casefold()
    patterns = [
        (r"\b(alto|tenor|baritone|soprano)\s+sax(?:ophone)?\b", None),
        (r"\bsax(?:ophone)?\b", "Saxophone"),
        (r"\btrumpet\b|\bcornet\b|\bflugelhorn\b", "Trumpet"),
        (r"\btrombone\b", "Trombone"),
        (r"\btuba\b", "Tuba"),
        (r"\bclarinet\b", "Clarinet"),
        (r"\bflute\b|\bp piccolo\b|\bpicol(o|le)\b", "Flute"),
        (r"\bpiano\b", "Piano"),
        (r"\borgan\b", "Organ"),
        (r"\b(keyboard|synthesizer|synth)\b", "Keyboards"),
        (r"\bguitar\b", "Guitar"),
        (r"\b(double|upright|acoustic) bass\b", "Double Bass"),
        (r"\bbass\b", "Bass"),
        (r"\bdrums?\b", "Drums"),
        (r"\bpercussion\b", "Percussion"),
        (r"\b(vibraphone|vibes)\b", "Vibraphone"),
        (r"\bmarimba\b", "Marimba"),
        (r"\bviolin\b", "Violin"),
        (r"\bviola\b", "Viola"),
        (r"\bcello\b", "Cello"),
        (r"\bharmonica\b", "Harmonica"),
        (r"\b(banjo|ukulele)\b", "Banjo"),
        (r"\baccordion\b", "Accordion"),
        (r"\b(congas?|bongos?|timbales?)\b", "Latin Percussion"),
        (r"\b(vocals?|voice|singer|singing)\b", "Vocals"),
    ]
    for pattern, label in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        value = label or (match.group(1).title() + " Saxophone")
        if value == "Saxophone" and any(item.endswith("Saxophone") for item in found):
            continue
        if value == "Bass" and "Double Bass" in found:
            continue
        if value not in found:
            found.append(value)
    return found


def credit_applies_to_position(track_credit: dict, position: str | None, positions: list[str]) -> bool:
    """Release-level credits only apply when Discogs explicitly supplies track positions."""
    expression = (track_credit.get("tracks") or "").strip().upper()
    position = (position or "").strip().upper()
    if not expression or not position:
        return False
    tokens = [token.strip() for token in re.split(r"[,;]", expression) if token.strip()]
    for token in tokens:
        if token == position:
            return True
        match = re.fullmatch(r"(.+?)\s+TO\s+(.+)", token)
        if match and position in positions:
            start, end = match.group(1).strip(), match.group(2).strip()
            if start in positions and end in positions:
                index = positions.index(position)
                if positions.index(start) <= index <= positions.index(end):
                    return True
    return False



def discogs_dump_url(dump_date: date) -> str:
    stamp = dump_date.strftime("%Y%m%d")
    from urllib.parse import quote
    object_path = f"data/{dump_date.year}/discogs_{stamp}_releases.xml.gz"
    return f"https://data.discogs.com/?download={quote(object_path, safe='')}"


def discogs_dump_url_candidates(dump_date: date) -> list[str]:
    """Try Discogs' public front door, then its documented public S3 bucket."""
    stamp = dump_date.strftime("%Y%m%d")
    object_path = f"data/{dump_date.year}/discogs_{stamp}_releases.xml.gz"
    from urllib.parse import quote
    return [
        discogs_dump_url(dump_date),
        f"https://discogs-data-dumps.s3.us-west-2.amazonaws.com/{quote(object_path, safe='/')}",
    ]


def dump_date_candidates(today: date | None = None) -> list[date]:
    today = today or datetime.now(timezone.utc).date()
    current = today.replace(day=1)
    previous_day = current - timedelta(days=1)
    previous = previous_day.replace(day=1)
    return [current, previous]


@contextmanager
def open_discogs_dump(input_path: str | None = None, dump_date: str | None = None):
    """Open a local dump or stream the newest available official monthly dump."""
    if input_path:
        opener = gzip.open if input_path.lower().endswith(".gz") else open
        with opener(input_path, "rb") as stream:
            yield stream
        return

    if dump_date:
        try:
            requested = datetime.strptime(dump_date, "%Y%m%d").date()
        except ValueError as exc:
            raise SystemExit("--dump-date must use YYYYMMDD") from exc
        candidates = [requested]
    else:
        candidates = dump_date_candidates()

    session = requests.Session()
    session.headers.update({
        "User-Agent": "JazzRecordingAtlas/0.1 (https://github.com/matthew-monaco/jazz-recording-atlas)"
    })
    last_error = None
    for candidate in candidates:
        for url in discogs_dump_url_candidates(candidate):
            response = None
            try:
                response = session.get(url, stream=True, timeout=(20, 300))
                if response.status_code in {403, 404}:
                    last_error = f"HTTP {response.status_code} for {url}"
                    response.close()
                    continue
                response.raise_for_status()
            except requests.RequestException as exc:
                last_error = str(exc)
                if response is not None:
                    response.close()
                continue

            try:
                response.raw.decode_content = False
                size = response.headers.get("Content-Length", "unknown")
                print(f"Streaming Discogs release dump {candidate.isoformat()} ({size} compressed bytes) from {url}")
                with gzip.GzipFile(fileobj=response.raw, mode="rb") as stream:
                    yield stream
                return
            finally:
                response.close()
    raise RuntimeError(f"Could not open a Discogs monthly releases dump: {last_error}")


def ensure_recording_search_index(db: sqlite3.Connection) -> int:
    """Build a persistent FTS5 index on disk; the full MB catalog stays out of RAM."""
    db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS recording_fts
        USING fts5(recording_id UNINDEXED,title,tokenize='unicode61 remove_diacritics 2')""")
    db.execute("DELETE FROM recording_fts")
    db.execute("INSERT INTO recording_fts(recording_id,title) SELECT id,canonical_title FROM recording")
    return db.execute("SELECT COUNT(*) FROM recording_fts").fetchone()[0]


def import_releases(db: sqlite3.Connection, releases: Iterator[dict]) -> tuple[int, int, int]:
    register_source(db)
    ensure_release_source_identifier_table(db)
    ensure_recording_search_index(db)
    person_index = build_person_index(db)
    matched_tracks = credits_added = releases_seen = 0
    for release in releases:
        releases_seen += 1
        release_id = import_release_metadata(db, release)
        positions = [str(track.get("position") or "").strip().upper() for track in release["tracks"]]
        release_credits = release.get("credits") or []
        for track in release["tracks"]:
            recording_id = match_recording_sqlite(db, track, release.get("artists") or [])
            if release_id:
                link_release_track(db, release_id, track, recording_id)
            if not recording_id:
                continue
            matched_tracks += 1
            applicable = list(track.get("credits") or [])
            applicable.extend(
                credit for credit in release_credits
                if credit_applies_to_position(credit, track.get("position"), positions)
            )
            for credit in applicable:
                credits_added += import_credit(
                    db, recording_id, release, track, credit, person_index
                )
        if releases_seen % 1000 == 0:
            db.commit()
            print(f"Discogs: scanned {releases_seen} Jazz releases; matched {matched_tracks} tracks")
    db.commit()
    return releases_seen, matched_tracks, credits_added


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=None, help="Optional local Discogs releases XML.GZ or staged JSONL file; otherwise stream the latest monthly dump")
    parser.add_argument("--input-format", choices=("auto", "xml", "jsonl"), default="auto",
                        help="Input parser; auto selects JSONL for .jsonl files and XML otherwise")
    parser.add_argument("--dump-date", default=None, help="Optional exact dump date (YYYYMMDD) when downloading")
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--limit", type=int, default=None, help="Optional Jazz release limit for smoke tests")
    args = parser.parse_args()
    input_format = args.input_format
    if input_format == "auto":
        input_format = "jsonl" if args.input and Path(args.input).suffix.casefold() == ".jsonl" else "xml"
    if input_format == "jsonl" and not args.input:
        parser.error("--input is required when --input-format=jsonl")
    # A monthly dump is streamed over one long-lived HTTP connection. If that
    # connection drops mid-gzip stream, restart the scan: imports use stable IDs
    # and INSERT OR IGNORE, so already committed batches are safe to replay.
    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        try:
            with open_discogs_dump(args.input, args.dump_date) as source, sqlite3.connect(args.db) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
                releases = (
                    iter_staged_discogs_releases(source)
                    if input_format == "jsonl"
                    else iter_jazz_releases(source, args.limit)
                )
                if input_format == "jsonl" and args.limit is not None:
                    import itertools
                    releases = itertools.islice(releases, args.limit)
                scanned, matched, credits = import_releases(db, releases)
            print(f"Discogs scanned {scanned} Jazz releases; matched {matched} tracks; added {credits} performer credits.")
            return
        except (requests.RequestException, Urllib3HTTPError, OSError) as exc:
            if args.input or attempt == max_attempts:
                raise
            delay = 15 * attempt
            print(
                f"Discogs dump stream interrupted on attempt {attempt}/{max_attempts}: "
                f"{exc}. Restarting from the beginning in {delay}s; committed rows are idempotent.",
                file=sys.stderr,
            )
            time.sleep(delay)


if __name__ == "__main__":
    main()
