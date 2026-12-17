#!/usr/bin/env python3
"""Enrich known MusicBrainz people with Wikidata identity and life-date claims."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://query-next.wikidata.org/sparql"
SOURCE_ID = "wikidata-structured-data"
SOURCE_URL = "https://www.wikidata.org/"
NAMESPACE = uuid.UUID("4a8d3d7d-14c8-4bb8-9f3b-40c71a12c8e7")


def stable_id(kind: str, value: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{value}"))


def precision_name(value: Any) -> str:
    try:
        precision = int(value)
    except (TypeError, ValueError):
        return "unknown"
    return {9: "day", 10: "month", 11: "year"}.get(precision, "unknown")


def normalize_wikidata_date(value: str | None, precision: Any = None) -> str | None:
    if not value:
        return None
    raw = value.lstrip("+")
    level = precision_name(precision)
    if level == "year" and len(raw) >= 4:
        return raw[:4]
    if level == "month" and len(raw) >= 7:
        return raw[:7]
    if level == "day" and len(raw) >= 10:
        return raw[:10]
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-" and raw[5:7] != "00" and raw[8:10] != "00":
        return raw[:10]
    if len(raw) >= 7 and raw[4] == "-" and raw[5:7] != "00":
        return raw[:7]
    if len(raw) >= 4 and raw[:4].isdigit():
        return raw[:4]
    return None


def build_query(mbids: list[str]) -> str:
    values = " ".join('"' + mbid.replace('"', '') + '"' for mbid in mbids)
    return f"""
SELECT DISTINCT ?mbid ?item ?birth ?birthPrecision ?death ?deathPrecision
WHERE {{
  VALUES ?mbid {{ {values} }}
  ?item wdt:P434 ?mbid .
  OPTIONAL {{
    ?item p:P569/psv:P569 ?birthNode .
    ?birthNode wikibase:timeValue ?birth ;
               wikibase:timePrecision ?birthPrecision .
  }}
  OPTIONAL {{
    ?item p:P570/psv:P570 ?deathNode .
    ?deathNode wikibase:timeValue ?death ;
               wikibase:timePrecision ?deathPrecision .
  }}
}}
"""

def build_spotify_query(mbids: list[str]) -> str:
    values = " ".join('"' + mbid.replace('"', '') + '"' for mbid in mbids)
    return f"""
SELECT DISTINCT ?mbid ?item ?spotifyId
WHERE {
  VALUES ?mbid { {values} }
  ?item wdt:P4404 ?mbid ;
        wdt:P2207 ?spotifyId .
}
"""

class WikidataClient:
    def __init__(self, pause: float = 1.0, max_retries: int = 3) -> None:
        self.pause = max(0.5, pause)
        self.max_retries = max(0, max_retries)
        self.last_request = 0.0
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "JazzRecordingAtlas/0.1 (https://github.com/matthew-monaco/jazz-recording-atlas)",
            "Accept": "application/sparql-results+json",
        })

    @staticmethod
    def _retry_after(response: requests.Response) -> float | None:
        value = response.headers.get("Retry-After")
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
            except (TypeError, ValueError, OverflowError):
                return None

    def lookup(self, mbids: list[str]) -> list[dict[str, Any]]:
        if not mbids:
            return []
        query = build_query(mbids)
        for attempt in range(self.max_retries + 1):
            wait = self.pause - (time.monotonic() - self.last_request)
            if wait > 0:
                time.sleep(wait)
            try:
                response = self.session.post(
                    ENDPOINT,
                    params={"timeout": "50s"},
                    data=query,
                    headers={"Content-Type": "application/sparql-query"},
                    timeout=60,
                )
                self.last_request = time.monotonic()
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt >= self.max_retries:
                        response.raise_for_status()
                    retry_after = self._retry_after(response)
                    time.sleep(retry_after if retry_after is not None else min(30, 2 ** attempt))
                    continue
                response.raise_for_status()
                return response.json().get("results", {}).get("bindings", [])
            except (requests.ConnectionError, requests.Timeout):
                self.last_request = time.monotonic()
                if attempt >= self.max_retries:
                    raise
                time.sleep(min(30, 2 ** attempt))
        return []

    def lookup_spotify(self, mbids: list[str]) -> list[dict[str, Any]]:
        if not mbids:
            return []
        query = build_spotify_query(mbids)
        for attempt in range(self.max_retries + 1):
            wait = self.pause - (time.monotonic() - self.last_request)
            if wait > 0:
                time.sleep(wait)
            try:
                response = self.session.post(
                    ENDPOINT,
                    params={"timeout": "50s"},
                    data=query,
                    headers={"Content-Type": "application/sparql-query"},
                    timeout=60,
                )
                self.last_request = time.monotonic()
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt >= self.max_retries:
                        response.raise_for_status()
                    retry_after = self._retry_after(response)
                    time.sleep(retry_after if retry_after is not None else min(30, 2 ** attempt))
                    continue
                response.raise_for_status()
                return response.json().get("results", {}).get("bindings", [])
            except (requests.ConnectionError, requests.Timeout):
                self.last_request = time.monotonic()
                if attempt >= self.max_retries:
                    raise
                time.sleep(min(30, 2 ** attempt))
        return []


def register_source(db: sqlite3.Connection) -> None:
    db.execute(
        """INSERT OR IGNORE INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,?,?,?,?)""",
        (
            SOURCE_ID, "Wikidata structured data", "database", SOURCE_URL,
            "CC0 1.0", "https://www.wikidata.org/wiki/Wikidata:Licensing",
            "Structured data from Wikidata (CC0); retain item identifiers and claim references.",
            "Targeted lookup by MusicBrainz artist ID using the current WDQS v2 endpoint.",
        ),
    )
    db.commit()


def enrich(db: sqlite3.Connection, client: WikidataClient, batch_size: int = 80) -> tuple[int, int]:
    register_source(db)
    people = db.execute(
        "SELECT id, canonical_name, musicbrainz_id, birth_date, death_date "
        "FROM person WHERE musicbrainz_id IS NOT NULL AND musicbrainz_id != '' "
        "ORDER BY musicbrainz_id"
    ).fetchall()
    unique = {row[2]: row for row in people}
    mbids = list(unique)
    matched = updated = 0
    for start in range(0, len(mbids), batch_size):
        bindings = client.lookup(mbids[start:start + batch_size])
        for binding in bindings:
            mbid = binding.get("mbid", {}).get("value", "").rsplit("/", 1)[-1]
            row = unique.get(mbid)
            if not row:
                continue
            person_id, _name, _mbid, old_birth, old_death = row
            qid = binding.get("item", {}).get("value", "").rsplit("/", 1)[-1]
            if not qid.startswith("Q"):
                continue
            matched += 1
            birth_precision_raw = binding.get("birthPrecision", {}).get("value")
            death_precision_raw = binding.get("deathPrecision", {}).get("value")
            birth_precision = precision_name(birth_precision_raw)
            death_precision = precision_name(death_precision_raw)
            birth = normalize_wikidata_date(binding.get("birth", {}).get("value"), birth_precision_raw)
            death = normalize_wikidata_date(binding.get("death", {}).get("value"), death_precision_raw)
            db.execute(
                "UPDATE person SET wikidata_id=COALESCE(wikidata_id, ?) WHERE id=?",
                (qid, person_id),
            )
            db.execute(
                """INSERT OR IGNORE INTO external_identifier
                (id,entity_type,entity_id,namespace,external_id,source_id)
                VALUES(?,?,?,?,?,?)""",
                (stable_id("person-wikidata", qid), "person", person_id,
                 "wikidata-item", qid, SOURCE_ID),
            )
            for field, value, precision in (
                ("birth_date", birth, birth_precision),
                ("death_date", death, death_precision),
            ):
                if not value:
                    continue
                existing = db.execute(
                    f"SELECT {field} FROM person WHERE id=?", (person_id,)
                ).fetchone()[0]
                conflict = bool(existing and existing != value)
                db.execute(
                    """INSERT OR IGNORE INTO source_assertion
                    (id,entity_type,entity_id,field_name,asserted_value,source_id,
                     source_url,confidence,assertion_status,notes)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (stable_id(f"wikidata-assertion:{field}", f"{qid}:{value}"),
                     "person", person_id, field, value, SOURCE_ID,
                     f"https://www.wikidata.org/wiki/{qid}", "medium", "candidate",
                     "Conflicts with an existing value; review required." if conflict
                     else f"Wikidata date precision: {precision}."),
                )
                if not existing:
                    precision_column = "birth_precision" if field == "birth_date" else "death_precision"
                    cursor = db.execute(
                        f"UPDATE person SET {field}=?, {precision_column}=? WHERE id=? AND {field} IS NULL",
                        (value, precision, person_id),
                    )
                    updated += cursor.rowcount
        db.commit()
        print(f"Wikidata batch {start // batch_size + 1}: matched {len(bindings)} result rows")
    return matched, updated


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--batch-size", type=int, default=80)
    parser.add_argument("--pause", type=float, default=1.0)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 100:
        raise SystemExit("--batch-size must be between 1 and 100")
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        matched, updated = enrich(db, WikidataClient(args.pause), args.batch_size)
    print(f"Wikidata matched {matched} people; filled {updated} missing life-date fields.")


if __name__ == "__main__":
    main()
