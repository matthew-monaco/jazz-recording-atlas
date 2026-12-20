#!/usr/bin/env python3
"""Import Wikipedia album infoboxes and track listings as release-scoped evidence."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = "wikipedia-album-metadata"
SOURCE_URL = "https://en.wikipedia.org/"
LICENSE = "CC BY-SA 4.0"


def stable_id(kind: str, value: str) -> str:
    import uuid
    namespace = uuid.UUID("8cbf6d7d-6c6a-4d9d-b0a9-f17b2e3a40c2")
    return str(uuid.uuid5(namespace, f"{kind}:{value}"))


def parse_duration(value: Any) -> int | None:
    if value is None:
        return None
    match = re.fullmatch(r"\s*(\d{1,2}):([0-5]\d)(?::([0-5]\d))?\s*", str(value))
    if not match:
        return None
    first, second, third = match.groups()
    if third is None:
        return (int(first) * 60 + int(second)) * 1000
    return (int(first) * 3600 + int(second) * 60 + int(third)) * 1000


def parse_date(value: Any) -> tuple[str | None, str]:
    if value is None:
        return None, "unknown"
    raw = str(value).strip()
    if re.fullmatch(r"\d{4}", raw):
        return raw, "year"
    if re.fullmatch(r"\d{4}-\d{2}", raw):
        return raw, "month"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw, "day"
    for fmt, precision in (
        ("%B %d, %Y", "day"), ("%b %d, %Y", "day"),
        ("%B %Y", "month"), ("%b %Y", "month"),
    ):
        try:
            parsed = datetime.strptime(raw, fmt)
            return (parsed.strftime("%Y-%m-%d") if precision == "day"
                    else parsed.strftime("%Y-%m")), precision
        except ValueError:
            pass
    return None, "unknown"


def register_source(db: sqlite3.Connection) -> None:
    db.execute(
        """INSERT OR IGNORE INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,?,?,?,?)""",
        (
            SOURCE_ID, "Wikipedia jazz album pages", "other", SOURCE_URL,
            LICENSE, "https://creativecommons.org/licenses/by-sa/4.0/",
            "Wikipedia contributors; article title, revision ID, and page URL are preserved per record.",
            "Secondary-source candidate evidence. Track listings are release-specific; album-wide personnel is not assigned to every track.",
        ),
    )


def add_assertion(db, entity_type: str, entity_id: str, field: str, value: Any,
                  page_url: str, locator: str, revision_id: Any, notes: str = "") -> None:
    if value is None or value == "" or value == []:
        return
    asserted = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    key = f"{entity_id}:{revision_id}:{locator}:{field}:{asserted}"
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
         source_locator,confidence,assertion_status,notes)
        VALUES(?,?,?,?,?,?,?,?,'medium','candidate',?)""",
        (stable_id("wikipedia-assertion", key), entity_type, entity_id, field,
         asserted, SOURCE_ID, page_url, locator, notes or None),
    )


def import_records(db: sqlite3.Connection, records: list[dict[str, Any]]) -> dict[str, int]:
    register_source(db)
    pages = releases = tracks = sessions = session_tracks = errors = 0
    for record in records:
        if record.get("error"):
            errors += 1
            continue
        page_id = str(record.get("page_id") or "").strip()
        page_title = str(record.get("page_title") or "").strip()
        if not page_title:
            continue
        identity = page_id or page_title.casefold()
        revision_id = record.get("revision_id")
        page_url = str(record.get("source_url") or (
            f"https://en.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
        ))
        fields = record.get("album_fields") or {}
        title = str(fields.get("name") or page_title).strip()
        artist = str(fields.get("artist") or "").strip() or None
        release_date, release_precision = parse_date(fields.get("released"))
        label = str(fields.get("label") or "").strip() or None
        release_id = stable_id("wikipedia-release", identity)
        db.execute(
            """INSERT INTO release
            (id,title,release_date,release_date_precision,label,notes)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
              title=excluded.title,
              release_date=COALESCE(excluded.release_date,release.release_date),
              release_date_precision=CASE WHEN excluded.release_date IS NOT NULL THEN excluded.release_date_precision ELSE release.release_date_precision END,
              label=COALESCE(excluded.label,release.label),
              notes=excluded.notes""",
            (release_id, title, release_date, release_precision, label,
             f"Wikipedia page {page_title}; page_id={page_id or 'unknown'}; revision_id={revision_id or 'unknown'}"),
        )
        releases += 1
        add_assertion(db, "release", release_id, "album_artist", artist, page_url,
                      "Infobox album artist", revision_id, "Article-level artist credit; not necessarily full personnel.")
        add_assertion(db, "release", release_id, "release_date_text", fields.get("released"),
                      page_url, "Infobox album released", revision_id,
                      "Release date text; not a recording/session date.")
        for field in ("genre", "producer", "label", "length", "chronology"):
            add_assertion(db, "release", release_id, f"album_{field}", fields.get(field),
                          page_url, f"Infobox album {field}", revision_id)
        genres = fields.get("genre") or []
        genres = genres if isinstance(genres, list) else [genres]
        for genre in genres:
            if genre:
                db.execute(
                    "INSERT OR IGNORE INTO release_tag(release_id,tag,tag_type,source_id) VALUES(?,?,'genre',?)",
                    (release_id, str(genre), SOURCE_ID),
                )

        recorded_text = fields.get("recorded")
        session_date, session_precision = parse_date(recorded_text)
        studio = fields.get("studio")
        venue = fields.get("venue")
        session_id = stable_id("wikipedia-session", identity)
        metadata = {
            "page_title": page_title, "page_id": page_id, "revision_id": revision_id,
            "recorded_text": recorded_text, "studio_text": studio, "venue_text": venue,
            "recorded_by": fields.get("recorded_by"), "section_citations": record.get("section_citations") or {},
            "templates": record.get("templates") or [],
        }
        db.execute(
            """INSERT INTO recording_session
            (id,source_id,source_url,source_locator,leader,session_date,
             session_date_precision,location,venue,label,personnel_raw,notes_raw,
             report_metadata,confidence,review_status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'medium','candidate')
            ON CONFLICT(id) DO UPDATE SET
              session_date=COALESCE(excluded.session_date,recording_session.session_date),
              session_date_precision=CASE WHEN excluded.session_date IS NOT NULL THEN excluded.session_date_precision ELSE recording_session.session_date_precision END,
              location=COALESCE(excluded.location,recording_session.location),
              venue=COALESCE(excluded.venue,recording_session.venue),
              label=COALESCE(excluded.label,recording_session.label),
              notes_raw=excluded.notes_raw,report_metadata=excluded.report_metadata""",
            (session_id, SOURCE_ID, page_url, identity, artist, session_date, session_precision,
             studio, venue, label, None, json.dumps({"recorded_text": recorded_text}, ensure_ascii=False),
             json.dumps(metadata, ensure_ascii=False, sort_keys=True)),
        )
        sessions += 1
        for field, value in (("recorded_date_text", recorded_text), ("studio", studio),
                             ("venue", venue), ("recorded_by", fields.get("recorded_by"))):
            add_assertion(db, "session", session_id, field, value, page_url,
                          f"Infobox album {field}", revision_id,
                          "Session-scoped candidate evidence; exact dates only are normalized.")

        page_tracks = record.get("tracks") or []
        for track in page_tracks:
            number = track.get("track_number")
            try:
                number = int(number)
            except (TypeError, ValueError):
                continue
            track_title = str(track.get("title") or "").strip()
            if not track_title:
                continue
            duration_ms = parse_duration(track.get("length"))
            release_track_id = stable_id("wikipedia-release-track", f"{identity}:{number}")
            db.execute(
                """INSERT INTO release_track
                (id,release_id,disc_number,track_number,position,track_title,duration_ms)
                VALUES(?,?,1,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                  track_title=excluded.track_title,
                  duration_ms=COALESCE(excluded.duration_ms,release_track.duration_ms)""",
                (release_track_id, release_id, number, str(number), track_title, duration_ms),
            )
            locator = f"Track listing template, track {number}"
            detail = {k: v for k, v in track.items() if k not in {"track_number", "title", "length"}}
            db.execute(
                """INSERT INTO recording_session_track
                (id,session_id,source_track_title,track_position,source_locator,
                 source_duration_ms,composer_text,performance_notes,match_status)
                VALUES(?,?,?,?,?,?,?,?, 'unmatched')
                ON CONFLICT(id) DO UPDATE SET
                  source_track_title=excluded.source_track_title,
                  source_duration_ms=COALESCE(excluded.source_duration_ms,recording_session_track.source_duration_ms),
                  composer_text=COALESCE(excluded.composer_text,recording_session_track.composer_text),
                  performance_notes=excluded.performance_notes""",
                (stable_id("wikipedia-session-track", f"{identity}:{number}"),
                 session_id, track_title, str(number), locator, duration_ms,
                 track.get("writer") or track.get("music"),
                 json.dumps(detail, ensure_ascii=False, sort_keys=True)),
            )
            tracks += 1
            session_tracks += 1
            add_assertion(db, "release", release_id, "tracklist_entry",
                          {"position": number, "title": track_title}, page_url,
                          locator, revision_id,
                          "Release-specific track listing; no recording identity asserted.")
            if duration_ms is not None:
                add_assertion(db, "release", release_id, "track_duration_ms",
                              duration_ms, page_url, locator, revision_id,
                              "Track duration from this release's Wikipedia listing.")
            for field in ("writer", "lyrics", "music", "arranger", "note", "extra"):
                add_assertion(db, "release", release_id, f"track_{field}",
                              track.get(field), page_url, locator, revision_id,
                              "Track-listing text retained as a claim; not promoted to canonical work or personnel credit.")
        pages += 1
    return {"pages": pages, "releases": releases, "release_tracks": tracks,
            "sessions": sessions, "session_tracks": session_tracks, "error_pages": errors}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--input", required=True)
    args = parser.parse_args()
    records = [json.loads(line) for line in Path(args.input).read_text(encoding="utf-8").splitlines() if line.strip()]
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        result = import_records(db, records)
        db.commit()
    print(json.dumps({"source": SOURCE_ID, **result}, sort_keys=True))


if __name__ == "__main__":
    main()
