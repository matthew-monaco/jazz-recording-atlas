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
    # Release-level credits are not proof of who is credited on an individual
    # track (especially compilations and leader-led albums). Keep them as weaker
    # evidence in the review-only fuzzy audit; never use them for an automatic link.
    artist_credits = track.get("artists") or []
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
            "Automatic recording links require an exact title, close duration, and track-level artist-credit match; album-level credits remain separate.",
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
    source_url = release.get("source_url") or f"https://www.discogs.com/release/{release.get('discogs_release_id')}"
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
         SOURCE_ID, source_url,
         f"Release {release.get('discogs_release_id')}; track {track.get('position') or 'unspecified'}",
         "Matched by exact normalized title, duration within 3 seconds, and artist credit."),
    )
    return 1




def discogs_release_date(release: dict) -> tuple[str | None, str]:
    """Return a conservative ISO release date and its actual precision."""
    value = str(release.get("released") or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            datetime.strptime(value, "%Y-%m-%d")
            return value, "day"
        except ValueError:
            pass
    if re.fullmatch(r"\d{4}-\d{2}", value):
        try:
            datetime.strptime(value, "%Y-%m")
            return value, "month"
        except ValueError:
            pass
    year = str(release.get("year") or value[:4]).strip()
    if re.fullmatch(r"\d{4}", year) and 1000 <= int(year) <= 2100:
        return year, "year"
    return None, "unknown"


def discogs_format_text(release: dict) -> str | None:
    parts = []
    for item in release.get("formats") or []:
        name = str(item.get("name") or "").strip()
        descriptions = [str(value).strip() for value in item.get("descriptions") or [] if str(value).strip()]
        combined = ", ".join([name, *descriptions]).strip(", ")
        quantity = str(item.get("quantity") or "").strip()
        if combined and quantity and quantity != "1":
            combined = f"{quantity} x {combined}"
        if combined and combined not in parts:
            parts.append(combined)
    return " / ".join(parts) or None


def import_release_metadata(db: sqlite3.Connection, release: dict) -> str | None:
    """Persist Discogs release facts separately from recording-level facts."""
    discogs_id = str(release.get("discogs_release_id") or "").strip()
    title = str(release.get("title") or "").strip()
    if not discogs_id or not title:
        return None
    release_date, precision = discogs_release_date(release)
    labels = release.get("labels") or []
    label = next((str(item.get("name")).strip() for item in labels if item.get("name")), None)
    catalog_number = next((str(item.get("catalog_number")).strip() for item in labels if item.get("catalog_number")), None)
    format_text = discogs_format_text(release)
    country = str(release.get("country") or "").strip() or None
    existing_map = db.execute(
        "SELECT entity_id FROM external_identifier WHERE entity_type='release' AND namespace='discogs-release' AND external_id=?",
        (discogs_id,),
    ).fetchone()
    source_url = release.get("source_url") or f"https://www.discogs.com/release/{discogs_id}"
    release_id = existing_map[0] if existing_map else None
    if not release_id and catalog_number and label:
        possible = db.execute(
            """SELECT id,title,label,country FROM release
               WHERE catalog_number=? AND discogs_release_id IS NULL""",
            (catalog_number,),
        ).fetchall()
        matches = [
            row for row in possible
            if normalize_name(row[1]) == normalize_name(title)
            and normalize_name(row[2]) == normalize_name(label)
            and (not country or not row[3] or row[3].casefold() == country.casefold())
        ]
        # Only coalesce cross-source release identities on a unique title +
        # catalog number + label match. Otherwise preserve a separate release.
        if len(matches) == 1:
            release_id = matches[0][0]
    if not release_id:
        release_id = stable_id("discogs-release", discogs_id)
    is_musicbrainz_release = db.execute(
        "SELECT musicbrainz_release_id FROM release WHERE id=?", (release_id,)
    ).fetchone()
    is_musicbrainz_release = bool(is_musicbrainz_release and is_musicbrainz_release[0])
    db.execute(
        """INSERT OR IGNORE INTO release
           (id,title,release_date,release_date_precision,country,label,catalog_number,format,discogs_release_id)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (release_id, title, release_date, precision, country, label, catalog_number, format_text, discogs_id),
    )
    # Fill blanks only; the importer never overwrites a previously curated value.
    db.execute(
        """UPDATE release SET
             release_date=COALESCE(release_date,?),
             release_date_precision=CASE WHEN release_date IS NULL THEN ? ELSE release_date_precision END,
             country=COALESCE(country,?), label=COALESCE(label,?),
             catalog_number=COALESCE(catalog_number,?), format=COALESCE(format,?),
             discogs_release_id=COALESCE(discogs_release_id,?)
           WHERE id=?""",
        (release_date, precision, country, label, catalog_number, format_text, discogs_id, release_id),
    )
    db.execute(
        """INSERT OR IGNORE INTO external_identifier
           (id,entity_type,entity_id,namespace,external_id,source_id)
           VALUES(?, 'release', ?, 'discogs-release', ?, ?)""",
        (stable_id("discogs-release-xid", discogs_id), release_id, discogs_id, SOURCE_ID),
    )
    for index, artist in enumerate(release.get("artists") or [], start=1):
        credited_name = str(artist.get("anv") or artist.get("name") or "").strip()
        if not credited_name:
            continue
        artist_id = str(artist.get("discogs_artist_id") or "").strip() or None
        db.execute(
            """INSERT OR IGNORE INTO release_source_artist_credit
               (id,release_id,source_id,source_artist_id,credited_name,join_text,display_order)
               VALUES(?,?,?,?,?,?,?)""",
            (stable_id("discogs-release-artist-credit",
                       f"{discogs_id}:{artist_id or credited_name}:{index}"),
             release_id, SOURCE_ID, artist_id, credited_name, artist.get("join"), index),
        )
    master_id = str(release.get("discogs_master_id") or "").strip()
    if master_id:
        db.execute(
            """INSERT OR IGNORE INTO release_source_identifier
               (id,release_id,source_id,namespace,external_id,source_url,source_locator)
               VALUES(?,?,?,?,?,?,?)""",
            (stable_id("discogs-master-source-id", f"{release_id}:{master_id}"),
             release_id, SOURCE_ID, "discogs-master",
             master_id, f"https://www.discogs.com/master/{master_id}",
             f"Discogs release {discogs_id} master_id"),
        )
    assertions = {
        "title": title, "release_date": release_date, "country": country,
        "label": label, "catalog_number": catalog_number, "format": format_text,
    }
    for field, value in assertions.items():
        if value is None:
            continue
        db.execute(
            """INSERT OR IGNORE INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                confidence,assertion_status,notes)
               VALUES(?, 'release', ?, ?, ?, ?, ?, 'medium', 'candidate', ?)""",
            (stable_id(f"discogs-release-assertion:{field}", f"{discogs_id}:{value}"),
             release_id, field, value, SOURCE_ID, source_url,
             "Release-level metadata from the official Discogs monthly data dump."),
        )
    for tag_type, tags in (("genre", release.get("genres") or []), ("style", release.get("styles") or [])):
        for tag in tags:
            db.execute("INSERT OR IGNORE INTO release_tag(release_id,tag,tag_type,source_id) VALUES(?,?,?,?)",
                       (release_id, tag, tag_type, SOURCE_ID))
            db.execute(
                """INSERT OR IGNORE INTO source_assertion
                   (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                    confidence,assertion_status,notes)
                   VALUES(?, 'release', ?, ?, ?, ?, ?, 'medium', 'candidate', ?)""",
                (stable_id(f"discogs-release-assertion:{tag_type}", f"{discogs_id}:{tag}"),
                 release_id, tag_type, tag, SOURCE_ID, source_url,
                 "Release-level genre/style classification from the Discogs monthly dump."),
            )
    for index, item in enumerate(labels, start=1):
        name = str(item.get("name") or "").strip()
        label_id = str(item.get("discogs_label_id") or "").strip() or None
        item_catalog = str(item.get("catalog_number") or "").strip() or None
        if not name:
            continue
        db.execute(
            """INSERT OR IGNORE INTO release_label
               (id,release_id,discogs_label_id,name,catalog_number,source_id)
               VALUES(?,?,?,?,?,?)""",
            (stable_id("discogs-release-label", f"{discogs_id}:{label_id or index}:{name}:{item_catalog or ''}"),
             release_id, label_id, name, item_catalog, SOURCE_ID),
        )
    for item in release.get("identifiers") or []:
        identifier_type = str(item.get("type") or "").strip()
        value = str(item.get("value") or "").strip()
        description = str(item.get("description") or "").strip() or None
        if not identifier_type or not value:
            continue
        db.execute(
            """INSERT OR IGNORE INTO release_identifier
               (id,release_id,identifier_type,value,description,source_id)
               VALUES(?,?,?,?,?,?)""",
            (stable_id("discogs-release-identifier", f"{discogs_id}:{identifier_type}:{value}:{description or ''}"),
             release_id, identifier_type, value, description, SOURCE_ID),
        )
    for track in release.get("tracks") or []:
        order = int(track.get("order") or 0)
        if order <= 0:
            continue
        position = str(track.get("position") or "").strip() or None
        track_id = stable_id("discogs-release-track", f"{discogs_id}:{order}")
        if not is_musicbrainz_release:
            db.execute(
                """INSERT OR IGNORE INTO release_track
                   (id,release_id,disc_number,track_number,position,track_title,duration_ms)
                   VALUES(?,?,1,?,?,?,?)""",
                (track_id, release_id, order, position,
                 str(track.get("title") or "Untitled"), track.get("duration_ms")),
            )
        else:
            # When a Discogs edition was uniquely coalesced with a MusicBrainz
            # release, attach track artist credits only to a uniquely matching
            # release track. Never guess between repeated titles/alternate takes.
            candidates = []
            for row in db.execute(
                "SELECT id,track_title,duration_ms FROM release_track WHERE release_id=?",
                (release_id,),
            ):
                if normalize_name(row[1]) != normalize_name(str(track.get("title") or "")):
                    continue
                source_duration, target_duration = track.get("duration_ms"), row[2]
                if source_duration and target_duration and abs(int(source_duration) - int(target_duration)) > DURATION_TOLERANCE_MS:
                    continue
                candidates.append(row)
            if len(candidates) != 1:
                continue
            track_id = candidates[0][0]
        for index, artist in enumerate(track.get("artists") or [], start=1):
            credited_name = str(artist.get("anv") or artist.get("name") or "").strip()
            if not credited_name:
                continue
            artist_id = str(artist.get("discogs_artist_id") or "").strip() or None
            db.execute(
                """INSERT OR IGNORE INTO release_track_artist_credit
                   (id,release_track_id,discogs_artist_id,credited_name,join_text,source_id,display_order)
                   VALUES(?,?,?,?,?,?,?)""",
                (stable_id("discogs-track-artist-credit",
                           f"{discogs_id}:{order}:{artist_id or credited_name}:{index}"),
                 track_id, artist_id, credited_name, artist.get("join"), SOURCE_ID, index),
            )
    return release_id


def link_release_track(
    db: sqlite3.Connection, release_id: str, track: dict, recording_id: str | None
) -> None:
    order = int(track.get("order") or 0)
    if not order:
        return
    if recording_id:
        release_row = db.execute(
            "SELECT musicbrainz_release_id FROM release WHERE id=?", (release_id,)
        ).fetchone()
        if release_row and release_row[0]:
            candidates = []
            for row in db.execute(
                "SELECT id,track_title,duration_ms FROM release_track WHERE release_id=?",
                (release_id,),
            ):
                if normalize_name(row[1]) != normalize_name(str(track.get("title") or "")):
                    continue
                source_duration, target_duration = track.get("duration_ms"), row[2]
                if source_duration and target_duration and abs(int(source_duration) - int(target_duration)) > DURATION_TOLERANCE_MS:
                    continue
                candidates.append(row)
            target_track = candidates[0] if len(candidates) == 1 else None
            if target_track:
                db.execute(
                    """UPDATE release_track SET recording_id=COALESCE(recording_id,?),
                       position=COALESCE(position,?),duration_ms=COALESCE(duration_ms,?)
                       WHERE id=?""",
                    (recording_id, track.get("position"), track.get("duration_ms"), target_track[0]),
                )
        else:
            db.execute(
                """UPDATE release_track SET recording_id=COALESCE(recording_id,?)
                   WHERE release_id=? AND disc_number=1 AND track_number=?""",
                (recording_id, release_id, order),
            )
        duration = track.get("duration_ms")
        if duration:
            db.execute(
                "UPDATE recording SET duration_ms=COALESCE(duration_ms,?) WHERE id=?",
                (duration, recording_id),
            )
            db.execute(
                """INSERT OR IGNORE INTO source_assertion
                   (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                    source_locator,confidence,assertion_status,notes)
                   VALUES(?, 'recording', ?, 'duration_ms', ?, ?, ?, ?, 'medium', 'candidate', ?)""",
                (stable_id("discogs-duration", f"{recording_id}:{release_id}:{order}:{duration}"),
                 recording_id, str(duration), SOURCE_ID,
                 f"https://www.discogs.com/release/{db.execute('SELECT discogs_release_id FROM release WHERE id=?',(release_id,)).fetchone()[0]}",
                 f"Track {track.get('position') or order}",
                 "Discogs track duration; stored as a candidate source assertion."),
            )
        release_row = db.execute(
            "SELECT release_date,release_date_precision,discogs_release_id FROM release WHERE id=?",
            (release_id,),
        ).fetchone()
        release_date = release_row[0]
        db.execute(
            """INSERT OR IGNORE INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                source_locator,confidence,assertion_status,notes)
               VALUES(?, 'recording', ?, 'release_appearance', ?, ?, ?, ?, 'medium', 'candidate', ?)""",
            (stable_id("discogs-release-appearance", f"{recording_id}:{release_id}:{order}"),
             recording_id, f"{release_id}:1:{order}", SOURCE_ID,
             f"https://www.discogs.com/release/{release_row[2]}",
             f"Track {track.get('position') or order}",
             "Recording matched to a Discogs Jazz release track by exact title, duration and artist credit."),
        )
        if release_date:
            # A Discogs edition date is not proof of the recording date or first release.
            # Keep it attached to the release appearance; do not promote it to the recording.
            db.execute(
                """INSERT OR IGNORE INTO source_assertion
                   (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                    source_locator,confidence,assertion_status,notes)
                   VALUES(?, 'recording', ?, 'release_appearance_date', ?, ?, ?, ?, 'medium', 'candidate', ?)""",
                (stable_id("discogs-release-appearance", f"{recording_id}:{release_id}:{release_date}"),
                 recording_id, release_date, SOURCE_ID,
                 f"https://www.discogs.com/release/{release_row[2]}",
                 f"Track {track.get('position') or order}",
                 "Date belongs to this release edition; it is not asserted as the recording date or earliest release date."),
            )


def iter_staged_discogs_releases(stream: BinaryIO) -> Iterator[dict]:
    """Read the losslessly staged Jazz-release JSONL without reparsing the XML dump."""
    for line_number, raw_line in enumerate(stream, start=1):
        if not raw_line.strip():
            continue
        try:
            record = json.loads(raw_line)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError(f"invalid staged Discogs JSONL at line {line_number}: {error}") from error
        if not isinstance(record, dict):
            raise ValueError(f"staged Discogs JSONL line {line_number} must be an object")
        if not record.get("discogs_release_id") or not isinstance(record.get("tracks"), list):
            raise ValueError(f"staged Discogs JSONL line {line_number} lacks a release ID or track list")
        yield record


def import_releases(db: sqlite3.Connection, releases: Iterator[dict]) -> tuple[int, int, int]:
    ensure_release_source_identifier_table(db)
    register_source(db)
    recording_index, _ = build_recording_index(db)
    person_index = build_person_index(db)
    matched_tracks = credits_added = releases_seen = 0
    for release in releases:
        releases_seen += 1
        release_id = import_release_metadata(db, release)
        positions = [str(track.get("position") or "").strip().upper() for track in release["tracks"]]
        release_credits = release.get("credits") or []
        for track in release["tracks"]:
            recording_id = match_recording(track, release.get("artists") or [], recording_index)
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
