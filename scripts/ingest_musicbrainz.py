#!/usr/bin/env python3
"""Build a conservative, provenance-tracked starter catalog from MusicBrainz.

MusicBrainz recording search provides recording-level artist credits and first
release dates, but those credits are NOT complete session personnel. Everything
imported here remains a candidate until independently reviewed.
"""
from __future__ import annotations

import argparse
import random
import sqlite3
import time
import uuid
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
API = "https://musicbrainz.org/ws/2"
SOURCE_ID = "musicbrainz-core"
SOURCE_URL = "https://musicbrainz.org/"
NAMESPACE = uuid.UUID("4a8d3d7d-14c8-4bb8-9f3b-40c71a12c8e7")
# Broad starter coverage across early jazz, swing, bebop, hard bop,
# cool/West Coast, modal, free, Latin, fusion, vocal, and modern scenes.
# Stable MusicBrainz IDs deduplicate recordings appearing under multiple leaders.
SEED_ARTISTS = [
    "Louis Armstrong", "Duke Ellington", "Count Basie", "Billie Holiday",
    "Charlie Parker", "Dizzy Gillespie", "Thelonious Monk", "Miles Davis",
    "John Coltrane", "Art Blakey", "Charles Mingus", "Ella Fitzgerald",
    "Sarah Vaughan", "Sonny Rollins", "Ornette Coleman", "Herbie Hancock",
    "Wayne Shorter", "Bud Powell", "Coleman Hawkins", "Django Reinhardt",
    "Benny Goodman", "Fletcher Henderson", "Jelly Roll Morton", "King Oliver",
    "Bix Beiderbecke", "Sidney Bechet", "Fats Waller", "Earl Hines",
    "Lester Young", "Ben Webster", "Roy Eldridge", "Mary Lou Williams",
    "Teddy Wilson", "Art Tatum", "Lionel Hampton", "Woody Herman",
    "Stan Kenton", "Woody Shaw", "Clifford Brown", "Max Roach",
    "Kenny Clarke", "Oscar Peterson", "Ray Brown", "Milt Jackson",
    "Cannonball Adderley", "Hank Mobley", "Lee Morgan", "Freddie Hubbard",
    "Horace Silver", "Kenny Dorham", "Jackie McLean", "Dexter Gordon",
    "Sonny Stitt", "Tadd Dameron", "Gerry Mulligan", "Chet Baker",
    "Stan Getz", "Shorty Rogers", "Shelly Manne", "Dave Brubeck",
    "Paul Desmond", "Ahmad Jamal", "Bill Evans", "Wes Montgomery",
    "Grant Green", "Jimmy Smith", "Kenny Burrell", "Tal Farlow",
    "Joe Henderson", "McCoy Tyner", "Elvin Jones", "Pharoah Sanders",
    "Alice Coltrane", "Cecil Taylor", "Sun Ra", "Albert Ayler",
    "Eric Dolphy", "Anthony Braxton", "Sam Rivers", "Andrew Hill",
    "Chick Corea", "Keith Jarrett", "Pat Metheny", "John McLaughlin",
    "Weather Report", "Mahavishnu Orchestra", "Return to Forever",
    "Charles Lloyd", "Bobby Hutcherson", "Roy Haynes", "Paul Chambers",
    "Jimmy Garrison", "Ron Carter", "Tony Williams", "Jack DeJohnette",
    "Jaco Pastorius", "Nina Simone", "Dinah Washington", "Betty Carter",
    "Carmen McRae", "Abbey Lincoln", "Shirley Horn", "Mel Torme",
    "Bobby McFerrin", "Dianne Reeves", "Wynton Marsalis", "Branford Marsalis",
    "Joshua Redman", "Brad Mehldau", "Jason Moran", "Esperanza Spalding",
    "Kamasi Washington", "Robert Glasper", "Christian McBride",
    "Arturo Sandoval", "Dizzy Gillespie", "Machito", "Tito Puente",
    "Chico O'Farrill", "Cal Tjader", "Mongo Santamaria", "Chucho Valdes",
    "Paquito D'Rivera", "Baden Powell", "Hermeto Pascoal", "Naná Vasconcelos",
]


def stable_id(kind: str, value: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{value}"))


def artist_credit_entries(credit: Any) -> list[dict[str, str]]:
    """Normalize MusicBrainz artist-credit arrays; ignore join-phrase entries."""
    result: list[dict[str, str]] = []
    if not isinstance(credit, list):
        return result
    for item in credit:
        if not isinstance(item, dict):
            continue
        artist = item.get("artist") or {}
        mbid = artist.get("id")
        name = item.get("name") or artist.get("name")
        if mbid and name:
            result.append({"id": str(mbid), "name": str(name)})
    return result


def person_life_span(artist: dict[str, Any]) -> tuple[str | None, str | None]:
    """Return MusicBrainz birth/death dates when the search result supplies them."""
    span = artist.get("life-span") or {}
    begin = span.get("begin") or None
    end = span.get("end") or None
    return (str(begin) if begin else None, str(end) if end else None)


def choose_exact_artist(results: list[dict[str, Any]], requested: str) -> dict[str, Any] | None:
    wanted = " ".join(requested.casefold().split())
    exact = [a for a in results if " ".join(str(a.get("name", "")).casefold().split()) == wanted]
    if not exact:
        return None
    exact.sort(key=lambda a: (
        0 if a.get("type") == "Person" else 1,
        0 if "jazz" in str(a.get("disambiguation", "")).casefold() else 1,
        str(a.get("id", "")),
    ))
    return exact[0]


class MusicBrainzClient:
    def __init__(self, pause: float = 1.1, max_retries: int = 5) -> None:
        self.pause = max(1.05, pause)
        self.max_retries = max(0, min(8, max_retries))
        self.last_request = 0.0
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "JazzRecordingAtlas/0.1 (https://github.com/matthew-monaco/jazz-recording-atlas)"
        })

    @staticmethod
    def _retry_after(response: requests.Response | None) -> float | None:
        if response is None:
            return None
        value = response.headers.get("Retry-After")
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                return max(0.0, (parsedate_to_datetime(value).timestamp() - time.time()))
            except (TypeError, ValueError, OverflowError):
                return None

    def get(self, entity: str, params: dict[str, Any]) -> dict[str, Any]:
        url = f"{API}/{entity}"
        request_params = {**params, "fmt": "json"}
        for attempt in range(self.max_retries + 1):
            wait = self.pause - (time.monotonic() - self.last_request)
            if wait > 0:
                time.sleep(wait)
            response = None
            try:
                response = self.session.get(url, params=request_params, timeout=45)
                self.last_request = time.monotonic()
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt >= self.max_retries:
                        response.raise_for_status()
                    retry_after = self._retry_after(response)
                    delay = retry_after if retry_after is not None else min(60.0, 2.0 ** attempt)
                    time.sleep(max(self.pause, delay) + random.uniform(0, 0.25))
                    continue
                response.raise_for_status()
                return response.json()
            except (requests.ConnectionError, requests.Timeout):
                self.last_request = time.monotonic()
                if attempt >= self.max_retries:
                    raise
                time.sleep(max(self.pause, min(60.0, 2.0 ** attempt)) + random.uniform(0, 0.25))
        raise RuntimeError("MusicBrainz request retry loop exited unexpectedly")


def register_source(db: sqlite3.Connection) -> None:
    db.execute("""INSERT OR IGNORE INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,?,?,?,?)""", (
        SOURCE_ID, "MusicBrainz Core", "database", SOURCE_URL, "CC0 1.0",
        "https://musicbrainz.org/doc/About/Data_License",
        "Data from MusicBrainz; core database data is made available under CC0.",
        "Starter ingestion via the public web service. Verify source-specific terms before combining datasets.",
    ))
    # Keep the source row durable if a later per-artist transaction rolls back.
    db.commit()


def ingest(db: sqlite3.Connection, client: MusicBrainzClient, names: list[str], per_artist_limit: int) -> tuple[int, int]:
    register_source(db)
    artist_count = recording_count = 0
    for requested in names:
        try:
            found = client.get("artist", {"query": f'artist:"{requested}"', "limit": 10})
            artist = choose_exact_artist(found.get("artists", []), requested)
            if not artist:
                print(f"SKIP artist not resolved exactly: {requested}")
                continue
            artist_count += 1
            mbid = artist["id"]
            person_id = stable_id("person", mbid)
            birth_date, death_date = person_life_span(artist)
            db.execute("""INSERT OR IGNORE INTO person
                (id,canonical_name,musicbrainz_id,birth_date,death_date)
                VALUES(?,?,?,?,?)""",
                (person_id, artist.get("name", requested), mbid, birth_date, death_date))
            # A person may first appear as a recording credit and only later be
            # resolved as a seed artist; fill biographical dates without overwriting
            # any existing values.
            db.execute("""UPDATE person SET
                birth_date=COALESCE(birth_date,?),
                death_date=COALESCE(death_date,?)
                WHERE id=?""", (birth_date, death_date, person_id))
            db.execute("""INSERT OR IGNORE INTO external_identifier
                (id,entity_type,entity_id,namespace,external_id,source_id)
                VALUES(?,?,?,?,?,?)""",
                (stable_id("person-xid", mbid), "person", person_id, "musicbrainz-artist", mbid, SOURCE_ID))

            found_recordings = client.get("recording", {
                "query": f"arid:{mbid}", "limit": per_artist_limit,
            })
            for item in found_recordings.get("recordings", []):
                recording_mbid = item.get("id")
                title = (item.get("title") or "").strip()
                if not recording_mbid or not title:
                    continue
                rid = stable_id("recording", recording_mbid)
                length = item.get("length")
                try:
                    duration_ms = int(length) if length is not None and int(length) > 0 else None
                except (TypeError, ValueError):
                    duration_ms = None
                first_release = item.get("first-release-date") or None
                precision = "day" if first_release and len(first_release) >= 10 else (
                    "month" if first_release and len(first_release) >= 7 else (
                    "year" if first_release and len(first_release) >= 4 else "unknown"))
                db.execute("""INSERT OR IGNORE INTO recording
                    (id,canonical_title,duration_ms,earliest_release_date,earliest_release_precision,review_status)
                    VALUES(?,?,?,?,?,'candidate')""", (rid, title, duration_ms, first_release, precision))
                db.execute("""INSERT OR IGNORE INTO external_identifier
                    (id,entity_type,entity_id,namespace,external_id,source_id)
                    VALUES(?,?,?,?,?,?)""",
                    (stable_id("recording-xid", recording_mbid), "recording", rid, "musicbrainz-recording", recording_mbid, SOURCE_ID))
                assertions = [("title", title)]
                if duration_ms is not None:
                    assertions.append(("duration_ms", str(duration_ms)))
                if first_release:
                    assertions.append(("earliest_release_date", first_release))
                for field, value in assertions:
                    db.execute("""INSERT OR IGNORE INTO source_assertion
                        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,confidence,assertion_status)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                        (stable_id(f"assertion:{field}", recording_mbid), "recording", rid, field,
                         value, SOURCE_ID, f"https://musicbrainz.org/recording/{recording_mbid}",
                         "medium", "candidate"))

                credits = artist_credit_entries(item.get("artist-credit"))
                for order, credit in enumerate(credits, start=1):
                    person_id = stable_id("person", credit["id"])
                    db.execute("INSERT OR IGNORE INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,?)",
                               (person_id, credit["name"], credit["id"]))
                    db.execute("""INSERT OR IGNORE INTO external_identifier
                        (id,entity_type,entity_id,namespace,external_id,source_id)
                        VALUES(?,?,?,?,?,?)""",
                        (stable_id("person-xid", credit["id"]), "person", person_id, "musicbrainz-artist", credit["id"], SOURCE_ID))
                    credit_id = stable_id("recording-credit", f"{recording_mbid}:{credit['id']}")
                    db.execute("""INSERT OR IGNORE INTO recording_credit
                        (id,recording_id,person_id,credit_type,credited_as,source_status,display_order)
                        VALUES(?,?,?,'performer',?,'candidate',?)""",
                        (credit_id, rid, person_id, credit["name"], order))
                recording_count += 1
            db.commit()
            print(f"OK {requested}: {len(found_recordings.get('recordings', []))} recording candidates")
        except requests.RequestException as exc:
            db.rollback()
            print(f"ERROR {requested}: {exc}")
    return artist_count, recording_count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--per-artist-limit", type=int, default=30)
    parser.add_argument("--artists", nargs="*", default=SEED_ARTISTS)
    parser.add_argument("--pause", type=float, default=1.1)
    parser.add_argument("--max-retries", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.per_artist_limit <= 100:
        raise SystemExit("--per-artist-limit must be between 1 and 100")
    path = Path(args.db)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        artists, recordings = ingest(db, MusicBrainzClient(args.pause, args.max_retries), args.artists, args.per_artist_limit)
    print(f"Resolved {artists} seed artists; imported {recordings} recording candidates.")


if __name__ == "__main__":
    main()
