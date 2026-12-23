#!/usr/bin/env python3
"""Import MusicBrainz release appearances for known recording candidates."""
from __future__ import annotations
import argparse
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

try:
    # Running as "python scripts/ingest_release_history.py" puts scripts/
    # on sys.path; the fallback supports unittest imports from the repo root.
    from ingest_musicbrainz import MusicBrainzClient, SOURCE_ID, stable_id
except ModuleNotFoundError:
    from scripts.ingest_musicbrainz import MusicBrainzClient, SOURCE_ID, stable_id

def date_precision(value: str | None) -> str:
    if not value:
        return "unknown"
    return "day" if len(value) >= 10 else "month" if len(value) >= 7 else "year" if len(value) >= 4 else "unknown"

def is_clearly_earlier(candidate: str | None, current: str | None) -> bool:
    if not candidate:
        return False
    if not current:
        return True
    candidate_parts = candidate.split("-")
    current_parts = current.split("-")
    try:
        candidate_year, current_year = int(candidate_parts[0]), int(current_parts[0])
        if candidate_year != current_year:
            return candidate_year < current_year
        # Within the same year, require comparable precision before moving
        # the canonical date; a year-only date cannot displace a known month.
        if len(candidate_parts) < 2 or len(current_parts) < 2:
            return False
        candidate_month, current_month = int(candidate_parts[1]), int(current_parts[1])
        if candidate_month != current_month:
            return candidate_month < current_month
        if len(candidate_parts) < 3 or len(current_parts) < 3:
            return False
        return int(candidate_parts[2]) < int(current_parts[2])
    except (ValueError, IndexError):
        return False

def recording_id_for_mbid(db: sqlite3.Connection, mbid: str | None) -> str | None:
    if not mbid:
        return None
    row = db.execute(
        """SELECT entity_id FROM external_identifier
           WHERE entity_type='recording' AND namespace='musicbrainz-recording' AND external_id=?""",
        (mbid,),
    ).fetchone()
    return row[0] if row else None

def release_track_entries(release: dict[str, Any]) -> list[dict[str, Any]]:
    entries = []
    for medium in release.get("media", []) or []:
        try:
            disc_number = int(medium.get("position") or 1)
        except (TypeError, ValueError):
            disc_number = 1
        for index, track in enumerate(medium.get("tracks", []) or [], start=1):
            try:
                track_number = int(track.get("position") or index)
            except (TypeError, ValueError):
                match = re.match(r"\s*(\d+)", str(track.get("number") or ""))
                track_number = int(match.group(1)) if match else index
            recording = track.get("recording") or {}
            length = track.get("length") or recording.get("length")
            try:
                duration_ms = int(length) if length is not None and int(length) > 0 else None
            except (TypeError, ValueError):
                duration_ms = None
            title = (track.get("title") or recording.get("title") or "").strip()
            entries.append({
                "discNumber": disc_number,
                "trackNumber": track_number,
                "trackTitle": title or "Untitled track",
                "durationMs": duration_ms,
                "recordingMbid": recording.get("id"),
            })
    return entries

def import_release_artist_credits(
    db: sqlite3.Connection, release_id: str, release_mbid: str,
    artist_credits: list[dict[str, Any]],
) -> int:
    """Persist the artist credit attached to this exact album release."""
    inserted = 0
    for display_order, item in enumerate(artist_credits or [], start=1):
        if not isinstance(item, dict):
            continue
        artist = item.get("artist") or {}
        artist_mbid = artist.get("id")
        if not artist_mbid:
            continue
        credited_name = (item.get("name") or artist.get("name") or "").strip()
        if not credited_name:
            continue
        artist_type = str(artist.get("type") or "").casefold()
        entity_type = "person" if artist_type == "person" else "group" if artist_type == "group" else "unknown"
        person_id = group_id = None
        if entity_type == "person":
            row = db.execute(
                """SELECT entity_id FROM external_identifier
                   WHERE entity_type='person' AND namespace='musicbrainz-artist' AND external_id=?""",
                (str(artist_mbid),),
            ).fetchone()
            person_id = row[0] if row else None
            if not person_id:
                entity_type = "unknown"
        elif entity_type == "group":
            row = db.execute(
                """SELECT entity_id FROM external_identifier
                   WHERE entity_type='group' AND namespace='musicbrainz-artist' AND external_id=?""",
                (str(artist_mbid),),
            ).fetchone()
            group_id = row[0] if row else None
            if not group_id:
                entity_type = "unknown"
        status = "verified" if person_id or group_id else "candidate"
        credit_id = stable_id(
            "release-artist-credit", f"{release_mbid}:{artist_mbid}:{display_order}"
        )
        db.execute(
            """INSERT INTO release_artist_credit
               (id,release_id,artist_mbid,credited_name,artist_type,person_id,group_id,source_status,display_order)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                 credited_name=excluded.credited_name,artist_type=excluded.artist_type,
                 person_id=excluded.person_id,group_id=excluded.group_id,
                 source_status=excluded.source_status,display_order=excluded.display_order""",
            (credit_id, release_id, str(artist_mbid), credited_name, entity_type,
             person_id, group_id, status, display_order),
        )
        db.execute(
            """INSERT OR IGNORE INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                source_locator,confidence,assertion_status,notes)
               VALUES(?, 'release', ?, 'artist_credit', ?, ?, ?, ?, 'high', 'candidate', ?)""",
            (stable_id("musicbrainz-release-artist-assertion", f"{release_mbid}:{artist_mbid}:{display_order}"),
             release_id, json.dumps({
                 "artistMbid": str(artist_mbid), "creditedName": credited_name,
                 "artistType": artist.get("type"), "displayOrder": display_order,
             }, ensure_ascii=False), SOURCE_ID, f"https://musicbrainz.org/release/{release_mbid}",
             f"Release artist credit {display_order}",
             "Release-specific artist credit from the MusicBrainz release record."),
        )
        inserted += 1
    return inserted


def import_release_appearance(db: sqlite3.Connection, release: dict[str, Any]) -> tuple[int, int]:
    mbid = release.get("id")
    title = (release.get("title") or "").strip()
    if not mbid or not title:
        return (0, 0)
    release_id = stable_id("release", str(mbid))
    release_date = release.get("date") or None
    label_info = release.get("label-info") or []
    first_label = next((item for item in label_info if (item.get("label") or {}).get("name")), {})
    label = (first_label.get("label") or {}).get("name")
    catalog_number = first_label.get("catalog-number")
    formats = [medium.get("format") for medium in release.get("media", []) or [] if medium.get("format")]
    db.execute(
        """INSERT INTO release
           (id,title,release_date,release_date_precision,country,label,catalog_number,format,musicbrainz_release_id)
           VALUES(?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
             title=excluded.title,
             release_date=COALESCE(release.release_date,excluded.release_date),
             release_date_precision=CASE WHEN release.release_date IS NULL THEN excluded.release_date_precision ELSE release.release_date_precision END,
             country=COALESCE(release.country,excluded.country),
             label=COALESCE(release.label,excluded.label),
             catalog_number=COALESCE(release.catalog_number,excluded.catalog_number),
             format=COALESCE(release.format,excluded.format)""",
        (release_id, title, release_date, date_precision(release_date),
         release.get("country"), label, catalog_number, " / ".join(dict.fromkeys(formats)) or None, mbid),
    )
    import_release_artist_credits(db, release_id, str(mbid), release.get("artist-credit") or [])
    db.execute(
        """INSERT OR IGNORE INTO external_identifier
           (id,entity_type,entity_id,namespace,external_id,source_id)
           VALUES(?,?,?,?,?,?)""",
        (stable_id("release-xid", str(mbid)), "release", release_id,
         "musicbrainz-release", str(mbid), SOURCE_ID),
    )
    release_fields = {
        "title": title,
        "release_date": release_date,
        "country": release.get("country"),
        "label": label,
        "catalog_number": catalog_number,
        "format": " / ".join(dict.fromkeys(formats)) or None,
    }
    for field, value in release_fields.items():
        if value is None or not str(value).strip():
            continue
        db.execute(
            """INSERT OR IGNORE INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                confidence,assertion_status,notes)
               VALUES(?, 'release', ?, ?, ?, ?, ?, 'medium', 'candidate', ?)""",
            (stable_id(f"musicbrainz-release-assertion:{field}", f"{mbid}:{value}"),
             release_id, field, str(value), SOURCE_ID,
             f"https://musicbrainz.org/release/{mbid}",
             "Exact release metadata from MusicBrainz."),
        )
    inserted = 0
    for entry in release_track_entries(release):
        recording_id = recording_id_for_mbid(db, entry["recordingMbid"])
        track_id = stable_id(
            "release-track",
            f"{mbid}:{entry['discNumber']}:{entry['trackNumber']}",
        )
        db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,disc_number,track_number,track_title,duration_ms)
               VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                 recording_id=COALESCE(excluded.recording_id,release_track.recording_id),
                 track_title=excluded.track_title,
                 duration_ms=COALESCE(excluded.duration_ms,release_track.duration_ms)""",
            (track_id, release_id, recording_id, entry["discNumber"], entry["trackNumber"],
             entry["trackTitle"], entry["durationMs"]),
        )
        inserted += 1
        if recording_id:
            db.execute(
                """INSERT OR IGNORE INTO source_assertion
                   (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                    source_locator,confidence,assertion_status,notes)
                   VALUES(?, 'recording', ?, 'release_appearance', ?, ?, ?, ?, 'medium', 'candidate', ?)""",
                (stable_id("musicbrainz-release-appearance", f"{mbid}:{entry['discNumber']}:{entry['trackNumber']}"),
                 recording_id, f"{release_id}:{entry['discNumber']}:{entry['trackNumber']}",
                 SOURCE_ID, f"https://musicbrainz.org/release/{mbid}",
                 f"Disc {entry['discNumber']}; track {entry['trackNumber']}",
                 "Recording linked to a MusicBrainz release track."),
            )
        if recording_id and release_date:
            current = db.execute(
                "SELECT earliest_release_date FROM recording WHERE id=?",
                (recording_id,),
            ).fetchone()
            current_date = current[0] if current else None
            if is_clearly_earlier(release_date, current_date):
                db.execute(
                    """UPDATE recording SET earliest_release_date=?,earliest_release_precision=?
                       WHERE id=?""",
                    (release_date, date_precision(release_date), recording_id),
                )
                db.execute(
                    """INSERT OR IGNORE INTO source_assertion
                       (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                        source_locator,confidence,assertion_status,notes)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (stable_id("assertion:earliest-release", f"{recording_id}:{mbid}"),
                     "recording", recording_id, "earliest_release_date", release_date,
                     SOURCE_ID, f"https://musicbrainz.org/release/{mbid}",
                     f"release-track:{entry['discNumber']}:{entry['trackNumber']}",
                     "medium", "candidate", "Earlier release appearance found in MusicBrainz release tracklist."),
                )
    return (1, inserted)

def browse_artist_releases(client: MusicBrainzClient, artist_mbid: str, release_limit: int = 100) -> list[dict[str, Any]]:
    """Legacy broad artist browse retained for compatibility; not used by the pilot."""
    releases: dict[str, dict[str, Any]] = {}
    for relation in ("artist", "track_artist"):
        result = client.get("release", {
            relation: artist_mbid,
            "limit": release_limit,
            "inc": "recordings+media+labels+artist-credits",
        })
        for release in result.get("releases", []) or []:
            if release.get("id"):
                releases[str(release["id"])] = release
    return list(releases.values())


def browse_recording_releases(
    client: MusicBrainzClient,
    recording_mbid: str,
    release_limit: int = 100,
) -> list[dict[str, Any]]:
    """Fetch releases containing one known recording MBID (no artist-wide crawl)."""
    releases: dict[str, dict[str, Any]] = {}
    offset = 0
    while True:
        page = client.get("release", {
            "recording": recording_mbid,
            "limit": release_limit,
            "offset": offset,
            "inc": "recordings+media+labels+artist-credits",
        })
        rows = page.get("releases", []) or []
        for release in rows:
            if release.get("id"):
                releases[str(release["id"])] = release
        offset += len(rows)
        total = page.get("release-count")
        if not rows or len(rows) < release_limit or (total is not None and offset >= int(total)):
            break
    return list(releases.values())


def import_catalog_release_history(
    db: sqlite3.Connection,
    client: MusicBrainzClient,
    recording_limit: int = 100,
    release_limit: int = 100,
) -> tuple[int, int, int]:
    """Import only release appearances for recording identities already in the catalogue.

    The former artist-wide browse expanded each credited performer into as many
    as 200 full release payloads, most of which were irrelevant to the pilot.
    Browsing releases by the known recording MBID is a direct relationship
    lookup and imports only the appearances that can attach to our recordings.
    """
    recordings = db.execute(
        """SELECT DISTINCT ei.external_id,r.canonical_title
           FROM recording r
           JOIN external_identifier ei
             ON ei.entity_id=r.id
            AND ei.entity_type='recording'
            AND ei.namespace='musicbrainz-recording'
           ORDER BY r.canonical_title COLLATE NOCASE
           LIMIT ?""",
        (recording_limit,),
    ).fetchall()
    recording_count = release_count = track_count = 0
    imported_release_ids: set[str] = set()
    for recording_mbid, recording_title in recordings:
        try:
            releases = browse_recording_releases(client, str(recording_mbid), release_limit)
            local_releases = local_tracks = 0
            for release in releases:
                release_mbid = str(release.get("id") or "")
                if release_mbid and release_mbid not in imported_release_ids:
                    added_releases, added_tracks = import_release_appearance(db, release)
                    local_releases += added_releases
                    local_tracks += added_tracks
                    imported_release_ids.add(release_mbid)
            db.commit()
            recording_count += 1
            release_count += local_releases
            track_count += local_tracks
            print(f"OK {recording_title} ({recording_mbid}): {len(releases)} linked releases; {local_releases} new releases, {local_tracks} catalogue appearances")
        except Exception as exc:
            db.rollback()
            print(f"WARN {recording_title} ({recording_mbid}): release-history import failed: {exc}")
    return recording_count, release_count, track_count

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/atlas.sqlite3")
    parser.add_argument("--recording-limit", "--artist-limit", dest="recording_limit", type=int, default=100,
                        help="Maximum known MusicBrainz recording IDs to enrich (legacy --artist-limit alias retained).")
    parser.add_argument("--release-limit", type=int, default=100)
    parser.add_argument("--pause", type=float, default=1.1)
    parser.add_argument("--max-retries", type=int, default=5)
    args = parser.parse_args()
    if args.recording_limit < 1 or not 1 <= args.release_limit <= 100:
        raise SystemExit("--recording-limit must be positive and --release-limit must be 1..100")
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((Path(__file__).resolve().parents[1] / "data" / "schema.sql").read_text(encoding="utf-8"))
        recordings, releases, tracks = import_catalog_release_history(
            db, MusicBrainzClient(args.pause, args.max_retries),
            args.recording_limit, args.release_limit,
        )
    print(f"Imported release history for {recordings} recordings: {releases} releases, {tracks} catalogue appearances.")

if __name__ == "__main__":
    main()
