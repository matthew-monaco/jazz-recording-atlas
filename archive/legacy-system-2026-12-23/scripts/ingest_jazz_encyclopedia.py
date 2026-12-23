#!/usr/bin/env python3
"""Import the cleaned Dig That Lick Jazz Encyclopedia CSV as candidate performances.

The upstream RDF builder groups consecutive rows by CD, recording date, area,
and band. This importer preserves that grouping, the original row locator,
raw personnel/composer strings, and track-specific uncertainty. Each source
track becomes a candidate recording keyed to its source row; it is not merged
with other source rows or existing MusicBrainz recordings.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
REPO = "ppquadrat/DigThatLick"
REVISION = "982eaf61bf262a3e30f39b5ab161e87e8d8518a6"
CSV_PATH = "DATA/JECompleteIndex_cleaned.csv"
CSV_URL = f"https://raw.githubusercontent.com/{REPO}/{REVISION}/{CSV_PATH}"
REPO_URL = f"https://github.com/{REPO}"
OSF_URL = "https://osf.io/6jes7/"
PAPER_URL = "https://www.eecs.qmul.ac.uk/~simond/pub/2022/ProutskovaEtAl-JWS2022-JazzOntology.pdf"
SOURCE_ID = "dig-that-lick-jazz-encyclopedia"
COLLECTION_TITLE = "The Encyclopedia of Jazz: The World's Greatest Jazz Collection"
RELEASE_DATE = "2008-10-24"
PART_TITLES = [
    "The Encyclopedia of Jazz, Part 1: Classic Jazz - From New Orleans to Harlem",
    "The Encyclopedia of Jazz, Part 2: Swing Time - The Heyday of Jazz",
    "The Encyclopedia of Jazz, Part 3: Big Bands - The Giants of the Swing Big Band Era",
    "The Encyclopedia of Jazz, Part 4: Bebop Story - A Musical Revolution That Radically Changed the Road of Jazz",
    "The Encyclopedia of Jazz, Part 5: Modern Jazz - Cool Jazz",
]
NAMESPACE = uuid.UUID("4c7e9424-9b74-47f0-99e6-9b7a4f2dd3f1")
MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
UNCERTAINTY = re.compile(r"\?|\bor\b|\bposs\.?|\bprob\.?|\bunknown\b|\banother\b", re.I)


def stable_id(kind: str, value: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{value}"))


def parse_recording_date(value: Any) -> tuple[str | None, str, str]:
    """Return normalized date, precision, and confidence; leave ranges unnormalized."""
    raw = str(value or "").strip()
    if not raw:
        return None, "unknown", "unknown"
    try:
        return datetime.strptime(raw, "%d/%m/%Y").strftime("%Y-%m-%d"), "day", "medium"
    except ValueError:
        pass
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d"), "day", "medium"
        except ValueError:
            pass
    approximate = bool(re.match(
        r"^(?:ca\.?|about|approximately|early|mid|late|end|poss\.?|prob\.?)\s+",
        raw, re.I,
    ))
    cleaned = re.sub(
        r"^(?:ca\.?|about|approximately|early|mid|late|end|poss\.?|prob\.?)\s+",
        "", raw, flags=re.I,
    ).strip()
    month_match = re.fullmatch(r"([A-Za-z]+),?\s+(\d{4})", cleaned)
    if month_match and month_match.group(1).casefold() in MONTHS:
        month = MONTHS[month_match.group(1).casefold()]
        return f"{month_match.group(2)}-{month:02d}", "month", "low" if approximate else "medium"
    year_match = re.fullmatch(r"(\d{4})", cleaned)
    if year_match:
        return year_match.group(1), "year", "low" if approximate else "medium"
    return None, "unknown", "low" if approximate else "unknown"


def parse_personnel(raw: Any) -> list[dict[str, str]]:
    """Conservative structured candidates; retain the original roster string separately."""
    text = str(raw or "").strip()
    if not text:
        return []
    text = re.sub(r"^Live[^:]*:\s*", "", text, flags=re.I)
    parsed: list[dict[str, str]] = []
    for segment in re.split(r"\),\s*", text):
        if "(" not in segment:
            continue
        names_text, instruments_text = segment.rsplit("(", 1)
        instruments_text = instruments_text.rstrip("). ;")
        names_text = names_text.strip(" ,;.")
        if not names_text or not instruments_text:
            continue
        name_uncertain = bool(UNCERTAINTY.search(names_text))
        instrument_uncertain = bool(UNCERTAINTY.search(instruments_text))
        if " or " in names_text:
            person_names = re.split(r"\s+or\s+", names_text, flags=re.I)
        elif " & " in names_text:
            person_names = re.split(r"\s*&\s*", names_text)
        elif ", " in names_text:
            person_names = [part.strip() for part in names_text.split(", ") if part.strip()]
        else:
            person_names = [names_text]
        if " or " in instruments_text:
            instruments = re.split(r"\s+or\s+", instruments_text, flags=re.I)
        else:
            instruments = [part.strip() for part in instruments_text.split(",") if part.strip()]
        for person_name in person_names:
            clean_name = person_name.strip(" ?")
            if not clean_name or clean_name.casefold() in {"unknown", "another", "one or two"}:
                continue
            for instrument in instruments:
                clean_instrument = instrument.strip(" ?")
                if not clean_instrument:
                    continue
                uncertain = name_uncertain or instrument_uncertain or clean_name != person_name.strip()
                parsed.append({
                    "name": clean_name,
                    "instrument_abbreviation": clean_instrument,
                    "confidence": "low" if uncertain else "medium",
                })
    return parsed


def fetch_csv(url: str = CSV_URL, session: requests.Session | None = None) -> str:
    client = session or requests.Session()
    response = client.get(url, timeout=(20, 120))
    response.raise_for_status()
    response.encoding = "utf-8"
    return response.text


def register_source(db: sqlite3.Connection, permission_reference: str) -> None:
    if not permission_reference or not permission_reference.strip():
        raise PermissionError('A written reuse-permission reference is required before importing the Jazz Encyclopedia dataset.')
    db.execute(
        """INSERT INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET license_name=excluded.license_name,
          terms_url=excluded.terms_url,attribution_text=excluded.attribution_text,
          notes=excluded.notes""",
        (
            SOURCE_ID, "Dig That Lick - Jazz Encyclopedia cleaned metadata", "database",
            REPO_URL, "Reuse permission confirmed by explicit reference", OSF_URL,
            "Dig That Lick / The Jazz Ontology; Proutskova et al., Web Semantics 74 (2022), 100735.",
            f"Cleaned Jazz Encyclopedia CSV mirror pinned to repository revision. Reuse permission reference: {permission_reference}. Attribution, source URLs, and raw text are retained. Personnel alternatives and approximate dates remain uncertain candidate evidence.",
        ),
    )


def add_assertion(db: sqlite3.Connection, entity_type: str, entity_id: str,
                  field: str, value: Any, locator: str, notes: str = "",
                  source_url: str = CSV_URL) -> None:
    if value is None or value == "":
        return
    asserted = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
         source_locator,confidence,assertion_status,notes)
        VALUES(?,?,?,?,?,?,?,?,?,'candidate',?)""",
        (stable_id(f"assertion:{field}", f"{entity_id}:{locator}:{asserted}"),
         entity_type, entity_id, field, asserted, SOURCE_ID, CSV_URL, locator,
         "low" if field.endswith("_raw") else "medium", notes or None),
    )


def valid_track_row(row: dict[str, str]) -> bool:
    return bool(re.fullmatch(r"\d+", (row.get("Track") or "").strip())
                and (row.get("Boxnumber") or "").strip()
                and (row.get("CD") or "").strip()
                and (row.get("Title") or "").strip())


def import_csv_text(db: sqlite3.Connection, csv_text: str, permission_reference: str) -> dict[str, int]:
    register_source(db, permission_reference)
    reader = csv.DictReader(io.StringIO(csv_text))
    rows = [row for row in reader if valid_track_row(row)]
    box_numbers = sorted({row["Boxnumber"].strip() for row in rows})
    box_titles = {
        box: PART_TITLES[index] if index < len(PART_TITLES)
        else f"{COLLECTION_TITLE} - box {box}"
        for index, box in enumerate(box_numbers)
    }
    for box, title in box_titles.items():
        release_id = stable_id("je-release", box)
        db.execute(
            """INSERT OR IGNORE INTO release
            (id,title,release_date,release_date_precision,notes)
            VALUES(?,?,?,'day',?)""",
            (release_id, title, RELEASE_DATE,
             f"Part of {COLLECTION_TITLE}; box number {box}; Dig That Lick cleaned CSV."),
        )
        db.execute(
            """INSERT OR IGNORE INTO release_identifier
            (id,release_id,identifier_type,value,description,source_id)
            VALUES(?,?,?,?,?,?)""",
            (stable_id("je-box-id", box), release_id, "box_number", box,
             "Box number in the cleaned Jazz Encyclopedia CSV", SOURCE_ID),
        )
        add_assertion(db, "release", release_id, "collection_title", title,
                      f"box={box}", "Part title mapping follows the Dig That Lick project source.",
                      source_url=f"{REPO_URL}/blob/{REVISION}/dtlutil.py")
        add_assertion(db, "release", release_id, "release_date", RELEASE_DATE,
                      "dtlutil.py:RELEASE_DATE", "Project metadata constant for the compilation release.",
                      source_url=f"{REPO_URL}/blob/{REVISION}/dtlutil.py")

    recordings = sessions = release_tracks = session_tracks = parsed_personnel = 0
    current_cd: tuple[str, str] | None = None
    current_session_key: tuple[str, str, str] | None = None
    session_number = 0
    session_id: str | None = None
    session_values: tuple[str, str, str] | None = None

    for row_number, row in enumerate(rows, start=2):
        track_number = int(row["Track"].strip())
        cd_number = int(row["CD"].strip())
        box = row["Boxnumber"].strip()
        title = row["Title"].strip()
        composer = (row.get("Composer") or "").strip() or None
        artist = (row.get("Artist") or "").strip()
        location = (row.get("Aufnahmeort") or "").strip()
        date_text = (row.get("Aufnahmedatum") or "").strip()
        personnel_raw = (row.get("Besetzung") or "").strip()
        normalized_date, date_precision, date_confidence = parse_recording_date(date_text)
        cd_key = (box, str(cd_number))
        session_key = (artist, date_text, location)
        if cd_key != current_cd:
            current_cd = cd_key
            current_session_key = None
            session_number = 0
        if session_key != current_session_key:
            session_number += 1
            current_session_key = session_key
            session_values = session_key
            session_locator = f"box={box};cd={cd_number};session={session_number}"
            session_id = stable_id("je-session", session_locator)
            db.execute(
                """INSERT OR IGNORE INTO recording_session
                (id,source_id,source_url,source_locator,leader,session_date,
                 session_date_precision,location,personnel_raw,notes_raw,
                 report_metadata,confidence,review_status)
                VALUES(?,?,?,?,?,?,?,?,?,?,? ,?,'candidate')""",
                (session_id, SOURCE_ID, CSV_URL, session_locator, artist or None,
                 normalized_date, date_precision, location or None, None,
                 json.dumps({"date_text": date_text}, ensure_ascii=False),
                 json.dumps({"box_number": box, "cd_number": cd_number,
                             "artist": artist, "date_text": date_text,
                             "location": location}, ensure_ascii=False, sort_keys=True),
                 date_confidence if date_confidence in {"low", "medium"} else "unknown"),
            )
            sessions += 1
            add_assertion(db, "session", session_id, "recording_date_text", date_text,
                          session_locator, "Raw source date; ranges and ambiguous strings are not forced into a single day.")
            add_assertion(db, "session", session_id, "location_text", location,
                          session_locator, "Source field Aufnahmeort.")
            add_assertion(db, "session", session_id, "artist_band_text", artist,
                          session_locator, "Source field Artist; may identify a band or leader.")

        row_locator = f"CSV row {row_number}; box={box}; cd={cd_number}; track={track_number}"
        recording_id = stable_id("je-recording", f"{box}:{cd_number}:{track_number}:{row_number}")
        notes = f"Dig That Lick Jazz Encyclopedia candidate performance; {row_locator}."
        db.execute(
            """INSERT OR IGNORE INTO recording
            (id,canonical_title,recording_date,recording_date_precision,
             recording_date_confidence,review_status,notes)
            VALUES(?,?,?,?,?,'candidate',?)""",
            (recording_id, title, normalized_date, date_precision,
             date_confidence, notes),
        )
        external_id = f"{box}:{cd_number}:{track_number}:{row_number}"
        db.execute(
            """INSERT OR IGNORE INTO external_identifier
            (id,entity_type,entity_id,namespace,external_id,source_id)
            VALUES(?,?,?,?,?,?)""",
            (stable_id("je-recording-xid", external_id), "recording", recording_id,
             "jazz-encyclopedia-performance", external_id, SOURCE_ID),
        )
        release_id = stable_id("je-release", box)
        position = f"{cd_number}-{track_number}"
        release_track_id = stable_id("je-release-track", external_id)
        db.execute(
            """INSERT OR IGNORE INTO release_track
            (id,release_id,recording_id,disc_number,track_number,position,track_title)
            VALUES(?,?,?,?,?,?,?)""",
            (release_track_id, release_id, recording_id, cd_number,
             track_number, position, title),
        )
        release_tracks += 1

        parsed = parse_personnel(personnel_raw)
        parsed_personnel += len(parsed)
        performance_notes = {
            "personnel_raw": personnel_raw,
            "personnel_parsed": parsed,
            "artist": artist,
            "recording_date_text": date_text,
            "recording_location_text": location,
            "box_number": box,
            "cd_number": cd_number,
            "track_number": track_number,
            "csv_row": row_number,
            "personnel_parse_note": "Conservative name/instrument-abbreviation candidates only; no canonical person or performer credit is created.",
        }
        session_track_id = stable_id("je-session-track", external_id)
        db.execute(
            """INSERT OR IGNORE INTO recording_session_track
            (id,session_id,recording_id,source_track_title,track_position,
             source_locator,composer_text,performance_notes,match_status,match_rationale)
            VALUES(?,?,?,?,?,?,?,?, 'candidate',?)""",
            (session_track_id, session_id, recording_id, title, position,
             row_locator, composer, json.dumps(performance_notes, ensure_ascii=False, sort_keys=True),
             "This source row itself defines the candidate performance; it is not yet reconciled to other catalog recordings."),
        )
        session_tracks += 1
        recordings += 1

        add_assertion(db, "recording", recording_id, "title", title, row_locator)
        add_assertion(db, "recording", recording_id, "recording_date_text", date_text,
                      row_locator, "Exact dates are normalized; approximate/range text remains preserved.")
        if normalized_date:
            add_assertion(db, "recording", recording_id, "recording_date", normalized_date,
                          row_locator, f"Precision={date_precision}; confidence={date_confidence}.")
        add_assertion(db, "recording", recording_id, "recording_location_text", location, row_locator)
        add_assertion(db, "recording", recording_id, "artist_band_text", artist, row_locator)
        add_assertion(db, "recording", recording_id, "composer_text", composer, row_locator,
                      "Raw composer string; not promoted to a canonical musical-work credit.")
        add_assertion(db, "recording", recording_id, "personnel_raw", personnel_raw, row_locator,
                      "Raw per-track roster; uncertainty markers and alternatives retained.")
        add_assertion(db, "recording", recording_id, "personnel_parsed", parsed, row_locator,
                      "Conservative structured name/instrument candidates; no canonical credits.")
        add_assertion(db, "recording", recording_id, "genre", "Jazz", row_locator,
                      "Collection-level jazz classification; candidate evidence.")
    return {
        "source_rows": len(rows), "recordings": recordings, "sessions": sessions,
        "release_tracks": release_tracks, "session_tracks": session_tracks,
        "parsed_personnel_entries": parsed_personnel, "box_releases": len(box_numbers),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--input", help="Optional local CSV file; use only with documented reuse permission.")
    parser.add_argument("--url", default=CSV_URL)
    parser.add_argument("--allow-network", action="store_true", help="Explicitly authorize downloading the pinned CSV.")
    parser.add_argument("--reuse-permission-confirmed", action="store_true", help="Confirm that written permission or an applicable license covers this dataset.")
    parser.add_argument("--permission-reference", help="URL or internal reference to the applicable license/permission.")
    args = parser.parse_args()
    if not args.reuse_permission_confirmed or not args.permission_reference:
        print("Jazz Encyclopedia import disabled: no explicit reuse permission reference was supplied. No network request or catalog write was made.")
        return
    if args.input:
        csv_text = Path(args.input).read_text(encoding="utf-8-sig")
    elif args.allow_network:
        session = requests.Session()
        session.headers.update({"User-Agent": "JazzRecordingAtlas/0.1 (+https://github.com/matthew-monaco/jazz-recording-atlas)"})
        csv_text = fetch_csv(args.url, session)
    else:
        print("Jazz Encyclopedia import disabled: supply --input or explicitly pass --allow-network.")
        return
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        result = import_csv_text(db, csv_text, args.permission_reference)
        db.commit()
    print(json.dumps({"source": SOURCE_ID, "revision": REVISION, **result}, sort_keys=True))

if __name__ == "__main__":
    main()
