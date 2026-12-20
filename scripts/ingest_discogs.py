#!/usr/bin/env python3
"""Conservatively match Discogs track-level credits to MusicBrainz recordings."""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sqlite3
import sys
import unicodedata
import uuid
from collections import defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, BinaryIO, Iterator

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.parse_discogs import iter_jazz_releases
SOURCE_ID = "discogs-data-dump"
SOURCE_URL = "https://www.discogs.com/"
NAMESPACE = uuid.UUID("4a8d3d7d-14c8-4bb8-9f3b-40c71a12c8e7")
DURATION_TOLERANCE_MS = 3000


def stable_id(kind: str, value: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{value}"))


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


def build_recording_index(db: sqlite3.Connection) -> tuple[dict[str, list[dict]], dict[str, set[str]]]:
    credits: dict[str, set[str]] = defaultdict(set)
    for recording_id, credited_name in db.execute(
        "SELECT recording_id, credited_name FROM recording_artist_credit"
    ):
        key = normalize_name(credited_name)
        if key:
            credits[recording_id].add(key)
    index: dict[str, list[dict]] = defaultdict(list)
    for recording_id, title, duration in db.execute(
        "SELECT id, canonical_title, duration_ms FROM recording WHERE duration_ms IS NOT NULL"
    ):
        key = normalize_name(title)
        if key:
            index[key].append({
                "id": recording_id,
                "duration_ms": int(duration),
                "artist_names": credits.get(recording_id, set()),
            })
    return index, credits


def match_recording(
    track: dict, release_artists: list[dict], index: dict[str, list[dict]]
) -> str | None:
    title_key = normalize_name(track.get("title"))
    if not title_key or track.get("duration_ms") is None:
        return None
    artist_credits = track.get("artists") or release_artists
    artist_keys = {
        normalize_name(credit.get("anv") or credit.get("name"))
        for credit in artist_credits
    }
    artist_keys.discard("")
    if not artist_keys:
        return None
    candidates = [
        candidate for candidate in index.get(title_key, [])
        if abs(candidate["duration_ms"] - int(track["duration_ms"])) <= DURATION_TOLERANCE_MS
        and artist_keys.intersection(candidate["artist_names"])
    ]
    return candidates[0]["id"] if len(candidates) == 1 else None


def register_source(db: sqlite3.Connection) -> None:
    db.execute(
        """INSERT OR IGNORE INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,?,?,?,?)""",
        (
            SOURCE_ID, "Discogs monthly data dump", "database", SOURCE_URL,
            "CC0 1.0", "https://support.discogs.com/hc/en-us/articles/360009334333-Terms-of-Service",
            "Discogs monthly release data dump; no artwork, marketplace, or user data imported.",
            "Credits are imported as candidates only after an exact title, close duration, and artist-credit match.",
        ),
    )
    db.commit()


def build_person_index(db: sqlite3.Connection) -> dict[str, set[str]]:
    result: dict[str, set[str]] = defaultdict(set)
    for person_id, name in db.execute("SELECT id, canonical_name FROM person"):
        key = normalize_name(name)
        if key:
            result[key].add(person_id)
    for person_id, alias in db.execute("SELECT person_id, alias FROM person_alias"):
        key = normalize_name(alias)
        if key:
            result[key].add(person_id)
    return result


def resolve_person(
    db: sqlite3.Connection, credit: dict, person_index: dict[str, set[str]]
) -> str | None:
    name = (credit.get("anv") or credit.get("name") or "").strip()
    if not name:
        return None
    artist_id = str(credit.get("discogs_artist_id") or "").strip()
    mapped = None
    if artist_id:
        mapped = db.execute(
            "SELECT entity_id FROM external_identifier WHERE entity_type='person' AND namespace='discogs-artist' AND external_id=?",
            (artist_id,),
        ).fetchone()
    if mapped:
        person_id = mapped[0]
    elif artist_id:
        # Do not equate two Discogs artist IDs merely because their display
        # names match. Preserve a possible duplicate for later review rather
        # than silently conflating homonymous musicians.
        person_id = stable_id("discogs-person", artist_id)
        db.execute(
            "INSERT OR IGNORE INTO person(id,canonical_name) VALUES(?,?)",
            (person_id, name),
        )
        person_index[normalize_name(name)].add(person_id)
    else:
        existing = person_index.get(normalize_name(name), set())
        if len(existing) == 1:
            person_id = next(iter(existing))
        elif len(existing) > 1:
            return None
        else:
            person_id = stable_id("discogs-person-name", normalize_name(name))
            db.execute(
                "INSERT OR IGNORE INTO person(id,canonical_name) VALUES(?,?)",
                (person_id, name),
            )
            person_index[normalize_name(name)].add(person_id)
    if artist_id:
        db.execute(
            "INSERT OR IGNORE INTO external_identifier (id,entity_type,entity_id,namespace,external_id,source_id) VALUES(?,?,?,?,?,?)",
            (stable_id("discogs-artist-xid", artist_id), "person", person_id, "discogs-artist", artist_id, SOURCE_ID),
        )
    db.execute("INSERT OR IGNORE INTO person_alias(person_id,alias,source_id) VALUES(?,?,?)", (person_id, name, SOURCE_ID))
    return person_id
def import_credit(
    db: sqlite3.Connection,
    recording_id: str,
    release: dict,
    track: dict,
    credit: dict,
    person_index: dict[str, set[str]],
) -> int:
    role = (credit.get("role") or "").strip()
    instruments = instrument_names(role)
    if not instruments:
        return 0
    person_id = resolve_person(db, credit, person_index)
    if not person_id:
        return 0
    credited_as = (credit.get("anv") or credit.get("name") or "").strip()
    artist_id = str(credit.get("discogs_artist_id") or "")
    credit_id = stable_id(
        "discogs-recording-credit",
        f"{recording_id}:{artist_id or normalize_name(credited_as)}:{normalize_name(role)}",
    )
    db.execute(
        """INSERT OR IGNORE INTO recording_credit
        (id,recording_id,person_id,credit_type,credited_as,role_note,source_status)
        VALUES(?,?,?,'performer',?,?,'candidate')""",
        (credit_id, recording_id, person_id, credited_as, role),
    )
    existing_credit = db.execute(
        """SELECT id FROM recording_credit
        WHERE recording_id=? AND person_id=? AND credit_type='performer' AND credited_as=?""",
        (recording_id, person_id, credited_as),
    ).fetchone()
    if not existing_credit:
        return 0
    credit_id = existing_credit[0]
    for instrument in instruments:
        instrument_id = stable_id("instrument", instrument.casefold())
        db.execute(
            "INSERT OR IGNORE INTO instrument(id,name,family) VALUES(?,?,?)",
            (instrument_id, instrument, "voice" if instrument == "Vocals" else None),
        )
        # The schema's unique instrument name may predate this importer's UUID.
        # Resolve the canonical row after INSERT OR IGNORE instead of assuming
        # our deterministic ID won the uniqueness race.
        instrument_row = db.execute(
            "SELECT id FROM instrument WHERE name=?", (instrument,)
        ).fetchone()
        if not instrument_row:
            continue
        db.execute(
            "INSERT OR IGNORE INTO recording_credit_instrument(credit_id,instrument_id) VALUES(?,?)",
            (credit_id, instrument_row[0]),
        )
    assertion = {
        "person": credited_as,
        "person_id": person_id,
        "discogs_artist_id": artist_id or None,
        "instrument": instruments,
        "role": role,
        "release_id": release.get("discogs_release_id"),
        "track_position": track.get("position"),
        "track_title": track.get("title"),
    }
    assertion_id = stable_id(
        "discogs-performer-assertion",
        f"{recording_id}:{release.get('discogs_release_id')}:{track.get('position')}:{artist_id}:{normalize_name(role)}",
    )
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
         source_locator,confidence,assertion_status,notes)
        VALUES(?, 'recording', ?, 'performer_credit', ?, ?, ?, ?, 'medium', 'candidate', ?)""",
        (assertion_id, recording_id, json.dumps(assertion, ensure_ascii=False),
         SOURCE_ID, release.get("source_url"),
         f"Release {release.get('discogs_release_id')}; track {track.get('position') or 'unspecified'}",
         "Matched by exact normalized title, duration within 3 seconds, and artist credit."),
    )
    return 1


def import_releases(db: sqlite3.Connection, releases: Iterator[dict]) -> tuple[int, int, int]:
    register_source(db)
    recording_index, _ = build_recording_index(db)
    person_index = build_person_index(db)
    matched_tracks = credits_added = releases_seen = 0
    for release in releases:
        releases_seen += 1
        positions = [str(track.get("position") or "").strip().upper() for track in release["tracks"]]
        release_credits = release.get("credits") or []
        for track in release["tracks"]:
            recording_id = match_recording(track, release.get("artists") or [], recording_index)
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
    parser.add_argument("--input", default=None, help="Optional local Discogs releases XML.GZ dump; otherwise stream the latest monthly dump")
    parser.add_argument("--dump-date", default=None, help="Optional exact dump date (YYYYMMDD) when downloading")
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--limit", type=int, default=None, help="Optional Jazz release limit for smoke tests")
    args = parser.parse_args()
    with open_discogs_dump(args.input, args.dump_date) as source, sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        releases = iter_jazz_releases(source, args.limit)
        scanned, matched, credits = import_releases(db, releases)
    print(f"Discogs scanned {scanned} Jazz releases; matched {matched} tracks; added {credits} performer credits.")


if __name__ == "__main__":
    main()
