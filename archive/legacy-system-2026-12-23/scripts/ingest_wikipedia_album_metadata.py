#!/usr/bin/env python3
"""Match Wikipedia album/track research to existing releases as candidate evidence only."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from scripts.ingest_musicbrainz import stable_id

ROOT = Path(__file__).resolve().parents[1]
WIKIPEDIA_SOURCE_ID = "wikipedia"
WIKIPEDIA_LICENSE = "CC BY-SA 4.0"
WIKIPEDIA_LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"


def normalize(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def album_title_for(record: dict) -> str:
    fields = record.get("album_fields") or {}
    title = fields.get("name") or record.get("page_title") or ""
    title = re.sub(r"\s+\([^)]*\balbum\b[^)]*\)\s*$", "", title, flags=re.I)
    return title.strip()


def year_from_text(value: str | None) -> str | None:
    match = re.search(r"\b(?:18|19|20)\d{2}\b", value or "")
    return match.group(0) if match else None


def duration_to_ms(value: str | None) -> int | None:
    if not value:
        return None
    text = value.strip()
    if not re.fullmatch(r"\d{1,3}:\d{2}(?::\d{2})?", text):
        return None
    parts = [int(part) for part in text.split(":")]
    if len(parts) == 2:
        minutes, seconds = parts
        if seconds >= 60:
            return None
        return (minutes * 60 + seconds) * 1000
    hours, minutes, seconds = parts
    if minutes >= 60 or seconds >= 60:
        return None
    return (hours * 3600 + minutes * 60 + seconds) * 1000


def fill_missing_release_track_duration(
    db: sqlite3.Connection, release_track_id: str, duration_ms: int | None
) -> bool:
    """Fill a matched release-track duration without overwriting existing source data."""
    if not release_track_id or not duration_ms or duration_ms <= 0:
        return False
    cursor = db.execute(
        "UPDATE release_track SET duration_ms=? WHERE id=? AND duration_ms IS NULL",
        (int(duration_ms), release_track_id),
    )
    return cursor.rowcount == 1


def ensure_wikipedia_source(db: sqlite3.Connection) -> None:
    db.execute(
        """INSERT INTO source
           (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
           VALUES(?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
             name=excluded.name,url=excluded.url,license_name=excluded.license_name,
             terms_url=excluded.terms_url,attribution_text=excluded.attribution_text,
             notes=excluded.notes""",
        (
            WIKIPEDIA_SOURCE_ID,
            "Wikipedia album articles",
            "publication",
            "https://en.wikipedia.org/",
            WIKIPEDIA_LICENSE,
            WIKIPEDIA_LICENSE_URL,
            "Wikipedia contributors; article title and revision ID retained; CC BY-SA 4.0.",
            "Secondary-source research only. Album-level fields remain release-scoped; tracklist duration is release-track scoped; no automatic performer/work credit promotion.",
        ),
    )


def match_release(db: sqlite3.Connection, title: str, artist: str | None, release_year: str | None) -> tuple[str | None, str, str]:
    title_key = normalize(title)
    title_rows = db.execute(
        "SELECT id,title,release_date FROM release WHERE title IS NOT NULL"
    ).fetchall()
    title_matches = [row for row in title_rows if normalize(row["title"]) == title_key]
    if not title_matches:
        return None, "unmatched", "No exact normalized release-title match."

    if not artist:
        return None, "needs_review", "Release title matches, but the Wikipedia artist field is absent."
    artist_key = normalize(artist)
    artist_matches = []
    for row in title_matches:
        credits = db.execute(
            "SELECT credited_name FROM release_artist_credit WHERE release_id=? AND source_status IN ('verified','candidate')",
            (row["id"],),
        ).fetchall()
        if any(normalize(credit["credited_name"]) == artist_key for credit in credits):
            artist_matches.append(row)
    if not artist_matches:
        return None, "needs_review", "Release title matches, but no exact normalized artist-credit match exists."

    if release_year:
        year_matches = [row for row in artist_matches if (row["release_date"] or "")[:4] == release_year]
        if year_matches:
            artist_matches = year_matches
        elif any(row["release_date"] for row in artist_matches):
            return None, "needs_review", "Title and artist match, but known release dates conflict with the Wikipedia release year."

    if len(artist_matches) == 1:
        return artist_matches[0]["id"], "candidate", "Unique exact title and artist-credit match; release year used as a discriminator where available."
    return None, "needs_review", f"{len(artist_matches)} releases share the exact title and artist; edition identity is ambiguous."


def match_release_track(db: sqlite3.Connection, release_id: str | None, track: dict) -> tuple[str | None, str, str]:
    if not release_id:
        return None, "unmatched", "No release match; track cannot be assigned to an edition."
    title_key = normalize(track.get("title"))
    rows = db.execute(
        "SELECT id,disc_number,track_number,track_title FROM release_track WHERE release_id=?",
        (release_id,),
    ).fetchall()
    title_matches = [row for row in rows if normalize(row["track_title"]) == title_key]
    number = track.get("track_number")
    position_matches = [
        row for row in title_matches
        if number is not None and row["disc_number"] == 1 and row["track_number"] == int(number)
    ]
    if len(position_matches) == 1:
        return position_matches[0]["id"], "candidate", "Exact normalized track title and track number match on the matched release."
    if len(position_matches) > 1:
        return None, "ambiguous", "Multiple release tracks share this title and position."
    if len(title_matches) == 1:
        return None, "needs_review", "Track title matches uniquely, but track number does not."
    if len(title_matches) > 1:
        return None, "ambiguous", "Repeated track title occurs more than once on the release."
    return None, "unmatched", "No exact normalized title match on the selected release."


def citation_notes(citations: dict, section: str) -> list[str]:
    values = citations.get(section) or []
    return [str(value) for value in values if value]


def insert_assertion(
    db: sqlite3.Connection,
    entity_type: str,
    entity_id: str,
    field_name: str,
    value: str | int | None,
    source_url: str,
    locator: str,
    page_id: int,
    revision_id: int,
    citations: list[str],
) -> None:
    if value is None or str(value).strip() == "":
        return
    value_text = str(value).strip()
    assertion_id = stable_id(
        "wikipedia-assertion",
        f"{entity_type}:{entity_id}:{field_name}:{value_text}:{page_id}:{revision_id}",
    )
    notes = {
        "pageId": page_id,
        "revisionId": revision_id,
        "license": WIKIPEDIA_LICENSE,
        "citationsInSection": citations,
        "policy": "Candidate only; verify cited source and scope before acceptance.",
    }
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
           (id,entity_type,entity_id,field_name,asserted_value,source_id,
            source_url,source_locator,confidence,assertion_status,notes)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            assertion_id, entity_type, entity_id, field_name, value_text,
            WIKIPEDIA_SOURCE_ID, source_url, locator, "low", "candidate",
            json.dumps(notes, ensure_ascii=False),
        ),
    )


def ingest_record(db: sqlite3.Connection, record: dict) -> dict:
    page_id = record.get("page_id")
    revision_id = record.get("revision_id")
    source_url = record.get("source_url")
    page_title = record.get("page_title") or ""
    if not page_id or not revision_id or not source_url:
        return {"pageTitle": page_title, "status": "error", "error": "Missing page ID, revision ID, or source URL."}

    fields = record.get("album_fields") or {}
    citations = record.get("section_citations") or {}
    album_title = album_title_for(record)
    artist_text = fields.get("artist")
    release_year = year_from_text(fields.get("released"))
    release_id, match_status, match_rationale = match_release(db, album_title, artist_text, release_year)
    evidence_id = stable_id("wikipedia-album", f"{page_id}:{revision_id}")
    album_fields_json = json.dumps(fields, ensure_ascii=False, sort_keys=True)
    citations_json = json.dumps(citations, ensure_ascii=False, sort_keys=True)

    db.execute(
        """INSERT INTO wikipedia_album_evidence
           (id,source_id,page_id,revision_id,revision_timestamp,retrieved_at,source_url,
            page_title,album_title,artist_text,released_text,recorded_text,studio_text,
            venue_text,genre_text,label_text,producer_text,album_fields_json,
            section_citations_json,release_id,match_status,match_rationale)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(page_id,revision_id) DO UPDATE SET
             retrieved_at=excluded.retrieved_at,source_url=excluded.source_url,
             album_fields_json=excluded.album_fields_json,
             section_citations_json=excluded.section_citations_json,
             release_id=excluded.release_id,match_status=excluded.match_status,
             match_rationale=excluded.match_rationale""",
        (
            evidence_id, WIKIPEDIA_SOURCE_ID, int(page_id), int(revision_id),
            record.get("revision_timestamp"), record.get("retrieved_at") or datetime.now(timezone.utc).isoformat(),
            source_url, page_title, album_title, artist_text, fields.get("released"),
            fields.get("recorded"), fields.get("studio"), fields.get("venue"),
            fields.get("genre"), fields.get("label"), fields.get("producer"),
            album_fields_json, citations_json, release_id, match_status, match_rationale,
        ),
    )

    album_assertions = 0
    if release_id and match_status == "candidate":
        for field, assertion_field in (
            ("released", "release_date_text"),
            ("recorded", "album_recorded_period_text"),
            ("studio", "album_studio_text"),
            ("venue", "album_venue_text"),
            ("genre", "genre_text"),
            ("label", "label_text"),
            ("producer", "producer_text"),
            ("recorded_by", "recorded_by_text"),
            ("recorded_by", "recorded_by_text"),
            ("length", "album_length_text"),
        ):
            value = fields.get(field)
            if value:
                insert_assertion(
                    db, "release", release_id, assertion_field, value, source_url,
                    f"Infobox:{field}", int(page_id), int(revision_id), citation_notes(citations, "Lead"),
                )
                album_assertions += 1

    track_results = []
    track_rows = record.get("tracks") or []
    tracklist_indices = {int(track.get("tracklist_index") or 1) for track in track_rows}
    multiple_tracklists = len(tracklist_indices) > 1
    for track in track_rows:
        if multiple_tracklists:
            track_id, track_status, track_rationale = (
                None, "needs_review",
                "This Wikipedia page contains multiple tracklist templates; edition-to-tracklist mapping is not explicit.",
            )
        else:
            track_id, track_status, track_rationale = match_release_track(db, release_id if match_status == "candidate" else None, track)
        track_number = int(track["track_number"]) if track.get("track_number") is not None else None
        tracklist_index = int(track.get("tracklist_index") or 1)
        track_title = track.get("title") or ""
        duration_ms = duration_to_ms(track.get("length"))
        locator = f"Track listing template {tracklist_index}, track {track_number or '?'}"
        track_evidence_id = stable_id(
            "wikipedia-track",
            f"{evidence_id}:{tracklist_index}:{track_number}:{normalize(track_title)}",
        )
        track_citations = citation_notes(citations, "Track listing")
        db.execute(
            """INSERT INTO wikipedia_track_evidence
               (id,album_evidence_id,release_track_id,track_number,tracklist_index,
                tracklist_template,template_index,track_title,length_text,duration_ms,
                writer_text,lyrics_text,music_text,arranger_text,extra_text,note_text,
                section_citations_json,match_status,match_rationale)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                 release_track_id=excluded.release_track_id,duration_ms=excluded.duration_ms,
                 section_citations_json=excluded.section_citations_json,
                 match_status=excluded.match_status,match_rationale=excluded.match_rationale""",
            (
                track_evidence_id, evidence_id, track_id, track_number, tracklist_index,
                track.get("tracklist_template"), track.get("template_index"), track_title,
                track.get("length"), duration_ms, track.get("writer"), track.get("lyrics"),
                track.get("music"), track.get("arranger"), track.get("extra"), track.get("note"),
                json.dumps(track_citations, ensure_ascii=False), track_status, track_rationale,
            ),
        )

        track_assertions = 0
        if track_id and track_status == "candidate":
            if duration_ms:
                insert_assertion(
                    db, "release_track", track_id, "duration_ms", duration_ms, source_url,
                    locator + ":length", int(page_id), int(revision_id), track_citations,
                )
                # The exact title+position match ties this Wikipedia length to a
                # specific release track. Preserve existing MusicBrainz/other
                # durations, but fill a missing value so the site can display it.
                fill_missing_release_track_duration(db, track_id, duration_ms)
                track_assertions += 1
            for field, assertion_field in (
                ("writer", "writer_text"),
                ("writers", "writer_text"),
                ("composer", "composer_text"),
                ("music", "composer_text"),
                ("lyricist", "lyricist_text"),
                ("lyrics", "lyricist_text"),
                ("arranger", "arranger_text"),
            ):
                if track.get(field):
                    insert_assertion(
                        db, "release_track", track_id, assertion_field, track[field], source_url,
                        locator + ":" + field, int(page_id), int(revision_id), track_citations,
                    )
                    track_assertions += 1
        track_results.append({
            "trackNumber": track_number,
            "trackTitle": track_title,
            "matchStatus": track_status,
            "releaseTrackId": track_id,
            "matchRationale": track_rationale,
            "candidateAssertions": track_assertions,
        })

    return {
        "pageTitle": page_title,
        "pageId": int(page_id),
        "revisionId": int(revision_id),
        "sourceUrl": source_url,
        "albumTitle": album_title,
        "artist": artist_text,
        "releaseId": release_id,
        "matchStatus": match_status,
        "matchRationale": match_rationale,
        "candidateAlbumAssertions": album_assertions,
        "trackCount": len(track_results),
        "candidateTrackCount": sum(1 for item in track_results if item["matchStatus"] == "candidate"),
        "tracks": track_results,
        "license": WIKIPEDIA_LICENSE,
    }


def ingest_jsonl(db: sqlite3.Connection, input_path: str) -> dict:
    db.row_factory = sqlite3.Row
    ensure_wikipedia_source(db)
    results = []
    for line_number, line in enumerate(Path(input_path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            results.append({"line": line_number, "status": "error", "error": str(exc)})
            continue
        if record.get("error"):
            results.append({"pageTitle": record.get("page_title"), "status": "source_unavailable", "error": record["error"]})
            continue
        results.append(ingest_record(db, record))
    db.commit()
    track_results = [track for item in results for track in item.get("tracks", [])]
    return {
        "source": "Wikipedia",
        "license": WIKIPEDIA_LICENSE,
        "pagesProcessed": len(results),
        "matchedAlbums": sum(1 for item in results if item.get("matchStatus") == "candidate"),
        "albumsNeedingReview": sum(1 for item in results if item.get("matchStatus") == "needs_review"),
        "unmatchedAlbums": sum(1 for item in results if item.get("matchStatus") == "unmatched"),
        "sourceErrors": sum(1 for item in results if item.get("status") in {"error", "source_unavailable"}),
        "tracksProcessed": len(track_results),
        "matchedTracks": sum(1 for item in track_results if item.get("matchStatus") == "candidate"),
        "tracksNeedingReview": sum(1 for item in track_results if item.get("matchStatus") == "needs_review"),
        "ambiguousTracks": sum(1 for item in track_results if item.get("matchStatus") == "ambiguous"),
        "unmatchedTracks": sum(1 for item in track_results if item.get("matchStatus") == "unmatched"),
        "candidateAssertions": sum(item.get("candidateAlbumAssertions", 0) for item in results) + sum(item.get("candidateAssertions", 0) for item in track_results),
        "results": results,
        "policy": [
            "Wikipedia facts are low-confidence candidate assertions, never automatically accepted.",
            "Album release dates, studio, producer, label, and genre remain release-scoped.",
            "Album recording-period text is not promoted to recording/session dates.",
            "Track durations attach to release_track, never canonical recording duration.",
            "Writer, music, lyrics, and arranger text remain track-scoped candidates; no person/work credits are created.",
            "Only exact title+artist release matches and exact title+position track matches are linked. Ambiguous editions and repeated tracks remain for review.",
            "Wikipedia text attribution and revision IDs are retained under CC BY-SA 4.0.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="wikipedia-album-metadata.jsonl")
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--output", default="wikipedia-metadata-review.json")
    args = parser.parse_args()
    with sqlite3.connect(args.db) as db:
        db.row_factory = sqlite3.Row
        report = ingest_jsonl(db, args.input)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wikipedia metadata: {report['matchedAlbums']} matched releases, "
        f"{report['albumsNeedingReview']} need review, {report['unmatchedAlbums']} unmatched."
    )


if __name__ == "__main__":
    main()
