#!/usr/bin/env python3
"""Import MIT-licensed Jazz Trio Database metadata (no audio) by MusicBrainz ID."""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
import unicodedata
import zipfile
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingest_musicbrainz import stable_id
JTD_ARCHIVE_URL = (
    "https://github.com/HuwCheston/Jazz-Trio-Database/releases/download/"
    "v02-zenodo/jazz-trio-database-v02.zip"
)
SOURCE_ID = "jazz-trio-database"
SOURCE_URL = "https://github.com/HuwCheston/Jazz-Trio-Database"
PAPER_URL = "https://doi.org/10.5334/tismir.186"
MUSICIAN_ROLES = {
    "pianist": ("Piano", "keys"),
    "bassist": ("Double Bass", "strings"),
    "drummer": ("Drums", "percussion"),
}


def normalize_name(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value.strip())
    value = "".join(char for char in value if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


@contextmanager
def open_jtd_archive(input_path: str | None = None):
    """Open the public annotation/metadata ZIP; the separate audio archive is never fetched."""
    if input_path:
        with zipfile.ZipFile(input_path) as archive:
            yield archive
        return

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix="jtd-", suffix=".zip", delete=False) as handle:
            temp_path = handle.name
            with requests.get(
                JTD_ARCHIVE_URL,
                stream=True,
                timeout=(20, 300),
                headers={"User-Agent": "JazzRecordingAtlas/0.1 (+https://github.com/matthew-monaco/jazz-recording-atlas)"},
            ) as response:
                response.raise_for_status()
                total = 0
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        handle.write(chunk)
                        total += len(chunk)
                print(f"Downloaded {total:,} bytes of JTD annotations and metadata.")
        with zipfile.ZipFile(temp_path) as archive:
            yield archive
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def iter_jtd_records(archive: zipfile.ZipFile, limit: int | None = None) -> Iterator[tuple[str, dict]]:
    count = 0
    for member in archive.namelist():
        if Path(member).name != "metadata.json":
            continue
        with archive.open(member) as handle:
            metadata = json.load(handle)
        mtrack_id = Path(member).parent.name
        yield mtrack_id, metadata
        count += 1
        if limit is not None and count >= limit:
            return


def register_source(db: sqlite3.Connection) -> None:
    db.execute(
        """INSERT OR IGNORE INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,?,?,?,?)""",
        (
            SOURCE_ID,
            "Jazz Trio Database",
            "database",
            SOURCE_URL,
            "MIT",
            "https://github.com/HuwCheston/Jazz-Trio-Database/blob/main/LICENSE",
            "Jazz Trio Database by Huw Cheston, Joshua L. Schlichting, Ian Cross, and Peter M. C. Harrison (2024), DOI 10.5334/tismir.186.",
            "MIT-licensed metadata and annotations only. Restricted audio files and YouTube links are not imported.",
        ),
    )
    db.commit()


def build_person_index(db: sqlite3.Connection) -> dict[str, set[str]]:
    index: dict[str, set[str]] = defaultdict(set)
    for person_id, name in db.execute("SELECT id,canonical_name FROM person"):
        key = normalize_name(name)
        if key:
            index[key].add(person_id)
    for person_id, alias in db.execute("SELECT person_id,alias FROM person_alias"):
        key = normalize_name(alias)
        if key:
            index[key].add(person_id)
    return index


def resolve_person(
    db: sqlite3.Connection, name: str, person_index: dict[str, set[str]]
) -> str | None:
    name = name.strip()
    key = normalize_name(name)
    if not key:
        return None
    matches = person_index.get(key, set())
    if len(matches) > 1:
        return None
    if len(matches) == 1:
        person_id = next(iter(matches))
    else:
        person_id = stable_id("jtd-person", key)
        db.execute(
            "INSERT OR IGNORE INTO person(id,canonical_name) VALUES(?,?)",
            (person_id, name),
        )
        person_index[key].add(person_id)
    db.execute(
        "INSERT OR IGNORE INTO person_alias(person_id,alias,source_id) VALUES(?,?,?)",
        (person_id, name, SOURCE_ID),
    )
    return person_id


def find_or_create_recording(
    db: sqlite3.Connection, mbid: str, title: str, year: str | None
) -> tuple[str, bool]:
    existing = db.execute(
        """SELECT entity_id FROM external_identifier
        WHERE entity_type='recording' AND namespace='musicbrainz-recording' AND external_id=?""",
        (mbid,),
    ).fetchone()
    recording_id = existing[0] if existing else stable_id("recording", mbid)
    created = existing is None
    if created:
        if year:
            db.execute(
                """INSERT OR IGNORE INTO recording
                (id,canonical_title,recording_date,recording_date_precision,
                 recording_date_confidence,review_status)
                VALUES(?,?,?,'year','medium','candidate')""",
                (recording_id, title or "Untitled recording", year),
            )
        else:
            db.execute(
                """INSERT OR IGNORE INTO recording(id,canonical_title,review_status)
                VALUES(?,?,'candidate')""",
                (recording_id, title or "Untitled recording"),
            )
        db.execute(
            """INSERT OR IGNORE INTO external_identifier
            (id,entity_type,entity_id,namespace,external_id,source_id)
            VALUES(?,?,?,?,?,?)""",
            (stable_id("recording-xid", mbid), "recording", recording_id,
             "musicbrainz-recording", mbid, SOURCE_ID),
        )
    elif year:
        current = db.execute(
            "SELECT recording_date FROM recording WHERE id=?", (recording_id,)
        ).fetchone()[0]
        if not current:
            db.execute(
                """UPDATE recording SET recording_date=?,recording_date_precision='year',
                recording_date_confidence='medium' WHERE id=? AND recording_date IS NULL""",
                (year, recording_id),
            )
    return recording_id, created


def add_assertion(
    db: sqlite3.Connection,
    mbid: str,
    recording_id: str,
    field: str,
    value: str,
    notes: str,
) -> None:
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
         confidence,assertion_status,notes)
        VALUES(?, 'recording', ?, ?, ?, ?, ?, 'medium', 'candidate', ?)""",
        (
            stable_id(f"jtd-assertion:{field}", f"{mbid}:{value}"),
            recording_id,
            field,
            value,
            SOURCE_ID,
            PAPER_URL,
            notes,
        ),
    )


def add_credit(
    db: sqlite3.Connection,
    mbid: str,
    recording_id: str,
    name: str,
    role: str,
    instrument: str | None,
    family: str | None,
    person_index: dict[str, set[str]],
    credit_type: str = "performer",
) -> bool:
    person_id = resolve_person(db, name, person_index)
    if not person_id:
        return False
    credit_id = stable_id(
        f"jtd-{credit_type}-credit", f"{mbid}:{person_id}:{normalize_name(name)}"
    )
    cursor = db.execute(
        """INSERT OR IGNORE INTO recording_credit
        (id,recording_id,person_id,credit_type,credited_as,role_note,source_status)
        VALUES(?,?,?,?,?,?,'candidate')""",
        (credit_id, recording_id, person_id, credit_type, name, role),
    )
    existing = db.execute(
        """SELECT id FROM recording_credit
        WHERE recording_id=? AND person_id=? AND credit_type=? AND credited_as=?""",
        (recording_id, person_id, credit_type, name),
    ).fetchone()
    if not existing:
        return False
    credit_id = existing[0]
    if instrument:
        instrument_id = stable_id("instrument", instrument.casefold())
        db.execute(
            "INSERT OR IGNORE INTO instrument(id,name,family) VALUES(?,?,?)",
            (instrument_id, instrument, family),
        )
        db.execute(
            """INSERT OR IGNORE INTO recording_credit_instrument
            (credit_id,instrument_id) VALUES(?,?)""",
            (credit_id, instrument_id),
        )
    assertion_value = json.dumps(
        {"name": name, "role": role, "instrument": instrument, "musicbrainz_recording_id": mbid},
        ensure_ascii=False,
    )
    add_assertion(
        db, mbid, recording_id,
        "leader_credit" if credit_type == "leader" else "performer_credit",
        assertion_value,
        "Jazz Trio Database metadata; audio files are not imported.",
    )
    return cursor.rowcount == 1


def import_records(
    db: sqlite3.Connection, records: Iterator[tuple[str, dict]]
) -> tuple[int, int, int, int]:
    register_source(db)
    person_index = build_person_index(db)
    seen = created = performer_credits = leader_credits = 0
    for mtrack_id, metadata in records:
        mbid = str(metadata.get("mbz_id") or "").strip()
        title = str(metadata.get("track_name") or "").strip()
        if not mbid or not title:
            continue
        year_value = metadata.get("recording_year")
        year = str(year_value).strip() if year_value is not None else None
        if year and not re.fullmatch(r"\d{4}", year):
            year = None
        recording_id, is_new = find_or_create_recording(db, mbid, title, year)
        created += int(is_new)
        seen += 1

        if year:
            add_assertion(
                db, mbid, recording_id, "recording_date", year,
                "JTD recording-year metadata; year precision only.",
            )

        musicians = metadata.get("musicians") or {}
        for role, (instrument, family) in MUSICIAN_ROLES.items():
            name = str(musicians.get(role) or "").strip()
            if not name or normalize_name(name) in {"unknown", "n a", "various"}:
                continue
            performer_credits += int(
                add_credit(
                    db, mbid, recording_id, name, role, instrument, family,
                    person_index, "performer",
                )
            )

        bandleader = str(metadata.get("bandleader") or "").strip()
        if bandleader:
            leader_credits += int(
                add_credit(
                    db, mbid, recording_id, bandleader, "bandleader", None, None,
                    person_index, "leader",
                )
            )
        if seen % 250 == 0:
            db.commit()
            print(f"JTD: processed {seen} recordings; added {performer_credits} performer and {leader_credits} leader credits.")
    db.commit()
    return seen, created, performer_credits, leader_credits


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=None, help="Optional local JTD annotation ZIP")
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--limit", type=int, default=None, help="Optional record limit for smoke tests")
    args = parser.parse_args()
    with open_jtd_archive(args.input) as archive, sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        records = iter_jtd_records(archive, args.limit)
        seen, created, performers, leaders = import_records(db, records)
    print(
        f"JTD processed {seen} recordings; created {created}; "
        f"added {performers} performer and {leaders} leader credits."
    )


if __name__ == "__main__":
    main()
