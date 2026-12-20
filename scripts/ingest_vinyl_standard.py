#!/usr/bin/env python3
"""Import Vinyl Standard's public album JSON as release/session evidence.

Tracks remain release-track appearances until matched to recording identities.
Album-wide personnel stays session-scoped; no roster is copied onto every track.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
BULK_URL = "https://vinylstandard.com/data/albums.json"
SOURCE_ID = "vinyl-standard-open-data"
SOURCE_URL = "https://vinylstandard.com/open-data.html"
NAMESPACE = uuid.UUID("bdbf2c8d-cba1-4b36-a82a-c63e56b37f34")
USER_AGENT = "JazzRecordingAtlas/0.1 (metadata research; https://github.com/matthew-monaco/jazz-recording-atlas)"


def stable_id(kind: str, value: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{value}"))


def text_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("name") or value.get("value") or value.get("@id")
    if isinstance(value, list):
        return "; ".join(filter(None, (text_value(item) for item in value))) or None
    result = re.sub(r"\s+", " ", str(value)).strip()
    return result or None


def names(value: Any) -> list[str]:
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    return list(dict.fromkeys(name for item in values if (name := text_value(item))))


def precision(value: str | None) -> str:
    if not value:
        return "unknown"
    value = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return "day"
    if re.fullmatch(r"\d{4}-\d{2}", value):
        return "month"
    if re.fullmatch(r"\d{4}", value):
        return "year"
    return "unknown"


def source_url_for(item: dict[str, Any]) -> str:
    reviews = item.get("reviews") or []
    for review in reviews:
        if review.get("url"):
            return str(review["url"])
    return SOURCE_URL


def fetch_dataset(url: str = BULK_URL, session: requests.Session | None = None) -> dict[str, Any]:
    client = session or requests.Session()
    response = client.get(url, timeout=(20, 120))
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("albums"), list):
        raise ValueError("Vinyl Standard bulk response did not contain an albums array.")
    return payload


def register_source(db: sqlite3.Connection) -> None:
    db.execute(
        """INSERT OR IGNORE INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,?,?,?,?)""",
        (
            SOURCE_ID, "Vinyl Standard open-data JSON", "database", SOURCE_URL,
            "Unspecified; public static JSON", SOURCE_URL,
            "Vinyl Standard, https://vinylstandard.com/open-data.html",
            "Curated reviewed-album dataset. Preserve attribution and source URLs; no unrestricted redistribution license is asserted. Track rows are release appearances, not automatically unique recordings. Personnel is session-scoped unless track-specific scope is explicitly supplied.",
        ),
    )


def add_assertion(
    db: sqlite3.Connection, entity_id: str, field: str, value: Any,
    url: str, locator: str, notes: str = "",
) -> None:
    if value is None or value == "" or value == []:
        return
    asserted = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
         source_locator,confidence,assertion_status,notes)
        VALUES(?,?,?,?,?,?,?,?, 'medium','candidate',?)""",
        (stable_id(f"assertion:{field}", f"{entity_id}:{locator}:{asserted}"),
         "release", entity_id, field, asserted, SOURCE_ID, url, locator, notes or None),
    )


def import_albums(db: sqlite3.Connection, items: list[dict[str, Any]]) -> dict[str, int]:
    register_source(db)
    releases = tracks = sessions = session_tracks = assertions = 0
    for item in items:
        album_id = str(item.get("album_id") or "").strip()
        album = item.get("album") or {}
        title = text_value(album.get("name"))
        if not album_id or not title:
            continue

        source_url = source_url_for(item)
        release_id = stable_id("vinyl-standard-release", album_id)
        album_release = album.get("albumRelease") or {}
        release_date = text_value(album_release.get("datePublished") or album.get("datePublished"))
        release_date_precision = precision(release_date)
        labels = names(album_release.get("recordLabel"))
        label = "; ".join(labels) if labels else None
        catalog_number = text_value(album_release.get("catalogNumber"))
        release_format = text_value(album_release.get("musicReleaseFormat"))
        discogs_master = text_value(item.get("discogs_master"))
        db.execute(
            """INSERT OR IGNORE INTO release
            (id,title,release_date,release_date_precision,label,catalog_number,format,notes)
            VALUES(?,?,?,?,?,?,?,?)""",
            (release_id, title, release_date, release_date_precision, label,
             catalog_number, release_format,
             f"Vinyl Standard album_id={album_id}; source URL={source_url}"),
        )
        for label_name in labels:
            db.execute(
                """INSERT OR IGNORE INTO release_label
                (id,release_id,name,catalog_number,source_id)
                VALUES(?,?,?,?,?)""",
                (stable_id("release-label", f"{album_id}:{label_name}:{catalog_number or ''}"),
                 release_id, label_name, catalog_number, SOURCE_ID),
            )
        if discogs_master:
            db.execute(
                """INSERT OR IGNORE INTO release_identifier
                (id,release_id,identifier_type,value,description,source_id)
                VALUES(?,?,?,?,?,?)""",
                (stable_id("release-identifier", f"{album_id}:discogs-master:{discogs_master}"),
                 release_id, "discogs_master", discogs_master,
                 "Discogs master identifier supplied by Vinyl Standard", SOURCE_ID),
            )
        genres = names(album.get("genre"))
        for genre in genres:
            db.execute(
                "INSERT OR IGNORE INTO release_tag(release_id,tag,tag_type,source_id) VALUES(?,?,'genre',?)",
                (release_id, genre, SOURCE_ID),
            )

        album_artists = names(album.get("byArtist"))
        recording_date = text_value(album.get("dateCreated"))
        location = text_value(album.get("locationCreated"))
        contributors = album.get("contributor") or []
        if isinstance(contributors, dict):
            contributors = [contributors]
        session_id = stable_id("vinyl-standard-session", album_id)
        personnel = []
        for entry in contributors:
            if not isinstance(entry, dict):
                continue
            contributor = entry.get("contributor") or {}
            personnel.append({
                "name": text_value(contributor),
                "role": text_value(entry.get("roleName")),
                "url": contributor.get("url") if isinstance(contributor, dict) else None,
            })
        session_metadata = {
            "album_id": album_id,
            "album_title": title,
            "artists": album_artists,
            "producer": names(album.get("producer")),
            "discogs_master": discogs_master,
            "reviews": item.get("reviews") or [],
            "schema_type": album.get("@type"),
        }
        db.execute(
            """INSERT OR IGNORE INTO recording_session
            (id,source_id,source_url,source_locator,leader,session_date,
             session_date_precision,location,venue,label,personnel_raw,notes_raw,
             report_metadata,confidence,review_status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'medium','candidate')""",
            (session_id, SOURCE_ID, source_url, album_id,
             "; ".join(album_artists) or None, recording_date, precision(recording_date),
             location, location, label, json.dumps(personnel, ensure_ascii=False),
             json.dumps([], ensure_ascii=False),
             json.dumps(session_metadata, ensure_ascii=False, sort_keys=True)),
        )
        sessions += 1

        field_values = {
            "title": title,
            "release_date": release_date,
            "recording_date": recording_date,
            "studio_or_location": location,
            "label": labels,
            "catalog_number": catalog_number,
            "genre": genres,
            "album_artist": album_artists,
            "producer": names(album.get("producer")),
            "personnel": personnel,
            "discogs_master": discogs_master,
        }
        for field, value in field_values.items():
            before = db.total_changes
            add_assertion(
                db, release_id, field, value, source_url, album_id,
                "Vinyl Standard curated album data; candidate evidence, not an independently corroborated primary source.",
            )
            assertions += int(db.total_changes > before)

        track_list = album.get("track") or []
        if isinstance(track_list, dict):
            track_list = [track_list]
        for index, track in enumerate(track_list, start=1):
            if not isinstance(track, dict):
                continue
            track_title = text_value(track.get("name") or track.get("title"))
            if not track_title:
                continue
            raw_position = text_value(track.get("position"))
            try:
                track_number = int(raw_position) if raw_position else index
            except ValueError:
                match = re.search(r"\d+", raw_position or "")
                track_number = int(match.group()) if match else index
            track_id = stable_id("vinyl-standard-track", f"{album_id}:{raw_position or track_number}:{track_title}")
            db.execute(
                """INSERT OR IGNORE INTO release_track
                (id,release_id,disc_number,track_number,position,track_title,duration_ms)
                VALUES(?,?,1,?,?,?,NULL)""",
                (track_id, release_id, track_number, raw_position, track_title),
            )
            locator = f"track[{raw_position or track_number}]"
            db.execute(
                """INSERT OR IGNORE INTO recording_session_track
                (id,session_id,source_track_title,track_position,source_locator,
                 composer_text,performance_notes,match_status)
                VALUES(?,?,?,?,?,?,?,'unmatched')""",
                (stable_id("vinyl-standard-session-track", f"{album_id}:{locator}:{track_title}"),
                 session_id, track_title, raw_position or str(track_number), locator,
                 text_value(track.get("composer")), json.dumps(track, ensure_ascii=False, sort_keys=True)),
            )
            tracks += 1
            session_tracks += 1
            add_assertion(
                db, release_id, "tracklist_entry",
                {"position": raw_position or str(track_number), "title": track_title},
                source_url, locator,
                "Track title is a release-track appearance; recording identity has not yet been resolved.",
            )
            assertions += 1

        releases += 1

    return {
        "releases": releases,
        "release_tracks": tracks,
        "sessions": sessions,
        "session_tracks": session_tracks,
        "assertions": assertions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--input", help="Optional local Vinyl Standard albums.json file for reproducible runs.")
    parser.add_argument("--url", default=BULK_URL)
    args = parser.parse_args()
    if args.input:
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    else:
        client = requests.Session()
        client.headers.update({"User-Agent": USER_AGENT})
        payload = fetch_dataset(args.url, client)
    if not isinstance(payload, dict) or not isinstance(payload.get("albums"), list):
        raise SystemExit("Invalid Vinyl Standard albums payload.")
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        result = import_albums(db, payload["albums"])
        db.commit()
    print(json.dumps({
        "source": SOURCE_ID,
        "published_count": payload.get("count"),
        "processed": result,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
