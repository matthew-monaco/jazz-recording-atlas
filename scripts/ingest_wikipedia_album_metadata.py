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
    pages = releases = entries = errors = 0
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
        canonical_page_url = str(record.get("source_url") or (
            f"https://en.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
        ))
        page_url = (f"https://en.wikipedia.org/w/index.php?oldid={revision_id}"
                    if revision_id else canonical_page_url)
        revision_timestamp = record.get("revision_timestamp")
        fields = record.get("album_fields") or {}
        title = str(fields.get("name") or page_title).strip()
        release_date, release_precision = parse_date(fields.get("released"))
        label = str(fields.get("label") or "").strip() or None
        release_id = stable_id("wikipedia-release-candidate", identity)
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
             f"Wikipedia article-level album candidate: {page_title}; page_id={page_id or 'unknown'}; revision_id={revision_id or 'unknown'}; revision_timestamp={revision_timestamp or 'unknown'}; canonical_url={canonical_page_url}; citation_inventory={json.dumps(record.get('section_citations') or {}, ensure_ascii=False, sort_keys=True)}. Multiple tracklist templates may describe different editions; no edition linkage is assumed."),
        )
        releases += 1

        def assertion(field: str, value: Any, locator: str, notes: str = "") -> None:
            add_assertion(
                db, "release", release_id, field, value, page_url,
                locator, revision_id, notes,
            )

        for field in ("artist", "released", "recorded", "studio", "venue",
                      "genre", "label", "producer", "length", "recorded_by"):
            assertion(
                f"album_{field}", fields.get(field), f"Infobox album {field}",
                "Article-level album claim; recording/session dates and studio are not assigned to individual tracks or sessions.",
            )
        genres = fields.get("genre") or []
        genres = genres if isinstance(genres, list) else [genres]
        for genre in genres:
            if genre:
                db.execute(
                    "INSERT OR IGNORE INTO release_tag(release_id,tag,tag_type,source_id) VALUES(?,?,'genre',?)",
                    (release_id, str(genre), SOURCE_ID),
                )

        page_tracks = record.get("tracks") or []
        for track in page_tracks:
            try:
                number = int(track.get("track_number"))
            except (TypeError, ValueError):
                continue
            track_title = str(track.get("title") or "").strip()
            if not track_title:
                continue
            try:
                tracklist_index = int(track.get("tracklist_index") or 1)
            except (TypeError, ValueError):
                tracklist_index = 1
            template_index = track.get("template_index")
            template_name = track.get("tracklist_template") or "unknown"
            locator = (
                f"tracklist[{tracklist_index}]/template[{template_index}]/track[{number}]"
                if template_index else
                f"tracklist[{tracklist_index}]/{template_name}/track[{number}]"
            )
            duration_ms = parse_duration(track.get("length"))
            entry = {
                "tracklist_index": tracklist_index,
                "template_index": template_index,
                "template": template_name,
                "track_number": number,
                "title": track_title,
                "duration_ms": duration_ms,
                "writer": track.get("writer"),
                "lyrics": track.get("lyrics"),
                "music": track.get("music"),
                "arranger": track.get("arranger"),
                "note": track.get("note"),
                "extra": track.get("extra"),
            }
            assertion(
                "tracklist_entry", entry, locator,
                "Source tracklist observation only. It is not yet matched to a specific release edition or canonical recording.",
            )
            for field in ("writer", "lyrics", "music", "arranger", "note", "extra"):
                assertion(
                    f"track_{field}", track.get(field), locator,
                    "Tracklist text retained as a claim; not promoted to canonical work or personnel credit.",
                )
            entries += 1
        pages += 1
    return {
        "pages": pages,
        "release_candidates": releases,
        "tracklist_entries": entries,
        "error_pages": errors,
    }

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
