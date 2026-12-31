#!/usr/bin/env python3
"""Build a provenance-tracked starter catalog from MusicBrainz.

Recording artist credits are kept separate from session personnel. Explicit,
typed MusicBrainz recording-level performer/instrument relationships are
accepted as sourced personnel credits; their presence does not imply that a
recording's personnel list is necessarily exhaustive.
"""
from __future__ import annotations

import argparse
import json
import random
import re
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
RECORDING_BROWSE_INCLUDES = "artist-credits+work-rels+work-level-rels+artist-rels+isrcs+url-rels"
NAMESPACE = uuid.UUID("4a8d3d7d-14c8-4bb8-9f3b-40c71a12c8e7")
# Broad starter coverage across early jazz, swing, bebop, hard bop,
# cool/West Coast, modal, free, Latin, fusion, vocal, and modern scenes.
# Stable MusicBrainz IDs deduplicate recordings appearing under multiple leaders.
SEED_ARTISTS = [
    "Louis Armstrong", "Duke Ellington", "Count Basie", "Billie Holiday",
    "Charlie Parker", "Thelonious Monk", "Miles Davis",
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


def select_artist_batch(names: list[str], offset: int = 0, batch_size: int = 0) -> list[str]:
    """Select a deterministic, non-overlapping seed-artist batch."""
    if offset < 0 or batch_size < 0:
        raise ValueError("artist offset and batch size must be zero or greater")
    return names[offset:] if batch_size == 0 else names[offset:offset + batch_size]


def stable_id(kind: str, value: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{value}"))


def normalize_artist_type(value: Any) -> str:
    """Map MusicBrainz artist entity types without treating ensembles as people."""
    kind = str(value or "").strip().casefold()
    if kind == "person":
        return "person"
    if kind in {"group", "orchestra", "choir"}:
        return "group"
    return "unknown"


def artist_credit_entries(credit: Any, known_types: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Preserve credited artists as typed people, groups, or unresolved entities."""
    result: list[dict[str, str]] = []
    known_types = known_types or {}
    if not isinstance(credit, list):
        return result
    for item in credit:
        if not isinstance(item, dict):
            continue
        artist = item.get("artist") or {}
        mbid = artist.get("id")
        name = item.get("name") or artist.get("name")
        if mbid and name:
            raw_type = artist.get("type") or known_types.get(str(mbid))
            result.append({"id": str(mbid), "name": str(name), "entityType": normalize_artist_type(raw_type)})
    return result


def import_recording_artist_credits(db: sqlite3.Connection, recording_id: str, credits: list[dict[str, str]]) -> int:
    """Store credited artists separately from individual performance personnel."""
    imported = 0
    for order, credit in enumerate(credits, start=1):
        artist_type = credit["entityType"]
        person_id = group_id = None
        if artist_type == "person":
            person_id = stable_id("person", credit["id"])
            db.execute("INSERT OR IGNORE INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,?)",
                       (person_id, credit["name"], credit["id"]))
            db.execute("""INSERT OR IGNORE INTO external_identifier
                (id,entity_type,entity_id,namespace,external_id,source_id) VALUES(?,?,?,?,?,?)""",
                (stable_id("person-xid", credit["id"]), "person", person_id, "musicbrainz-artist", credit["id"], SOURCE_ID))
        elif artist_type == "group":
            group_id = stable_id("group", credit["id"])
            db.execute("INSERT OR IGNORE INTO musical_group(id,name) VALUES(?,?)", (group_id, credit["name"]))
            db.execute("""INSERT OR IGNORE INTO external_identifier
                (id,entity_type,entity_id,namespace,external_id,source_id) VALUES(?,?,?,?,?,?)""",
                (stable_id("group-xid", credit["id"]), "group", group_id, "musicbrainz-artist", credit["id"], SOURCE_ID))
            db.execute("UPDATE recording SET group_id=COALESCE(group_id,?) WHERE id=?", (group_id, recording_id))
        db.execute("""INSERT OR IGNORE INTO recording_artist_credit
            (id,recording_id,artist_mbid,credited_name,artist_type,person_id,group_id,source_status,display_order)
            VALUES(?,?,?,?,?,?,?,'candidate',?)""",
            (stable_id("recording-artist-credit", f"{recording_id}:{credit['id']}"),
             recording_id, credit["id"], credit["name"], artist_type, person_id, group_id, order))
        imported += 1
    return imported



def recording_personnel_relationship_entries(recording: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract explicit performer and instrument relationships from MusicBrainz recording entities."""
    entries=[]
    generic_roles={"performer","vocal","instrument","instrumental","guest performer","vocals","singing"}
    instrument_tokens=(
        "saxophone","trumpet","trombone","cornet","flugelhorn","tuba","horn","french horn",
        "piano","organ","keyboard","synthesizer","guitar","bass","contrabass","double bass",
        "drum","percussion","vibraphone","marimba","xylophone","celesta","clarinet","flute",
        "piccolo","oboe","bassoon","recorder","violin","viola","cello","string","harp",
        "harmonica","accordion","banjo","mandolin","oud","sitar","koto","shamisen","voice",
        "vocal","singing","steel guitar","slide guitar","ukulele","timpani","conga","bongo",
        "tambourine","triangle","melodica","lute","fiddle","bagpipe","accordion",
    )
    for relation in recording.get("relations",[]) or []:
        if relation.get("target-type")!="artist":
            continue
        artist=relation.get("artist") or {}
        if not artist.get("id") or not artist.get("name"):
            continue
        role=str(relation.get("type") or "").casefold().strip()
        is_instrument_role=any(token in role for token in instrument_tokens)
        if role not in generic_roles and not is_instrument_role:
            continue
        attributes=relation.get("attributes") or []
        if isinstance(attributes,dict):
            attributes=list(attributes.values())
        instruments=[]
        if is_instrument_role:
            instruments.append(role)
        if role in {"vocal","vocals","singing"}:
            instruments.append("voice")
        for attribute in attributes:
            if isinstance(attribute,str):
                instruments.append(attribute)
            elif isinstance(attribute,dict):
                name=attribute.get("type") or attribute.get("name") or attribute.get("value")
                if name: instruments.append(str(name))
        for key in ("attribute-values","attribute-credits"):
            values=relation.get(key) or {}
            if isinstance(values,dict):
                for value in values.values():
                    if isinstance(value,str): instruments.append(value)
                    elif isinstance(value,list): instruments.extend(str(v) for v in value if isinstance(v,str))
        entries.append({
            "artist_mbid":str(artist["id"]),
            "name":str(artist["name"]),
            "artist_type":str(artist.get("type") or "").casefold(),
            "role":role,
            "instruments":list(dict.fromkeys(x.strip() for x in instruments if x and x.strip())),
            "credited_as":relation.get("credited-as"),
        })
    return entries


def recording_session_relationship_entries(recording: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract explicit MusicBrainz recording-date and venue relationships."""
    entries=[]
    accepted={"recorded at","recorded in","recorded during"}
    for relation in recording.get("relations",[]) or []:
        role=str(relation.get("type") or "").casefold().strip()
        if role not in accepted:
            continue
        date_text=str(relation.get("begin") or relation.get("date") or "").strip()
        if not date_text:
            continue
        match=re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?",date_text)
        if not match:
            continue
        precision="day" if match.group(3) else "month" if match.group(2) else "year"
        target_type=relation.get("target-type")
        target=relation.get("place") if target_type=="place" else relation.get("event") if target_type=="event" else {}
        target=target or {}
        area=target.get("area") or {}
        if isinstance(area,dict):
            area_name=area.get("name")
        else:
            area_name=str(area) if area else None
        entries.append({
            "date":date_text,"date_precision":precision,"relationship":role,
            "target_type":target_type,"venue":target.get("name"),
            "location":area_name,"target_id":target.get("id"),
        })
    return entries


def import_recording_session_relationships(db: sqlite3.Connection, recording_id: str,
                                           recording_data: dict[str, Any]) -> int:
    """Store explicit MusicBrainz recording dates and venue assertions as candidates."""
    imported=0
    for order,entry in enumerate(recording_session_relationship_entries(recording_data),start=1):
        existing=db.execute("SELECT recording_date,recording_date_precision FROM recording WHERE id=?",
                            (recording_id,)).fetchone()
        current_date=existing[0] if existing else None
        current_precision=existing[1] if existing else "unknown"
        precision_rank={"unknown":0,"year":1,"month":2,"day":3}
        if not current_date or precision_rank.get(entry["date_precision"],0)>precision_rank.get(current_precision,0):
            db.execute("""UPDATE recording SET recording_date=?,recording_date_precision=?,
                recording_date_confidence='medium' WHERE id=?""",
                (entry["date"],entry["date_precision"],recording_id))
        assertion_value={"date":entry["date"],"venue":entry["venue"],"location":entry["location"],
                         "relationship":entry["relationship"],"targetId":entry["target_id"]}
        db.execute("""INSERT OR IGNORE INTO source_assertion
            (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
             source_locator,confidence,assertion_status,notes)
            VALUES(?,?,?,'recording_date',?,?,?,?, 'medium','candidate',?)""",
            (stable_id("musicbrainz-recording-date",f"{recording_id}:{order}:{entry['date']}"),
             "recording",recording_id,json.dumps(assertion_value,ensure_ascii=False),SOURCE_ID,
             f"https://musicbrainz.org/recording/{recording_data.get('id','')}",
             f"Recording-level relationship: {entry['relationship']}",
             "Explicit MusicBrainz recording relationship; candidate until corroborated by sessionography or release documentation."))
        if entry["venue"] or entry["location"]:
            db.execute("""INSERT OR IGNORE INTO source_assertion
                (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                 source_locator,confidence,assertion_status,notes)
                VALUES(?,?,?,'recording_location',?,?,?,?, 'medium','candidate',?)""",
                (stable_id("musicbrainz-recording-location",f"{recording_id}:{order}"),
                 "recording",recording_id,json.dumps({"venue":entry["venue"],"location":entry["location"]},ensure_ascii=False),
                 SOURCE_ID,f"https://musicbrainz.org/recording/{recording_data.get('id','')}",
                 f"Recording-level relationship: {entry['relationship']}",
                 "Explicit MusicBrainz venue/place relationship; candidate pending independent review."))
        imported+=1
    return imported


def import_recording_personnel_relationships(db: sqlite3.Connection, recording_id: str,
                                             recording_data: dict[str, Any]) -> int:
    """Accept explicit MusicBrainz recording-level performer/instrument relationships as sourced credits."""
    imported=0
    for order,entry in enumerate(recording_personnel_relationship_entries(recording_data),start=1):
        if entry["artist_type"]!="person":
            continue
        person_id=stable_id("person",entry["artist_mbid"])
        db.execute("""INSERT OR IGNORE INTO person(id,canonical_name,musicbrainz_id)
                      VALUES(?,?,?)""",(person_id,entry["name"],entry["artist_mbid"]))
        db.execute("""INSERT OR IGNORE INTO external_identifier
                      (id,entity_type,entity_id,namespace,external_id,source_id)
                      VALUES(?,?,?,?,?,?)""",
                   (stable_id("person-xid",entry["artist_mbid"]),"person",person_id,
                    "musicbrainz-artist",entry["artist_mbid"],SOURCE_ID))
        role_note="MusicBrainz recording-level relationship: "+entry["role"]
        if entry["instruments"]:
            role_note+="; attributes: "+", ".join(entry["instruments"])
        credit_id=stable_id("recording-credit",f"{recording_id}:{entry['artist_mbid']}:performer")
        db.execute("""INSERT OR IGNORE INTO recording_credit
                      (id,recording_id,person_id,credit_type,credited_as,role_note,source_status,display_order)
                      VALUES(?,?,?,'performer',?,?,'verified',?)""",
                   (credit_id,recording_id,person_id,entry.get("credited_as"),role_note,order))
        for instrument_name in entry["instruments"]:
            instrument_id=stable_id("instrument",norm_instrument(instrument_name))
            db.execute("""INSERT OR IGNORE INTO instrument(id,name,family) VALUES(?,?,NULL)""",
                       (instrument_id,instrument_name))
            db.execute("""INSERT OR IGNORE INTO recording_credit_instrument(credit_id,instrument_id)
                          VALUES(?,?)""",(credit_id,instrument_id))
        db.execute("""INSERT OR IGNORE INTO source_assertion
                      (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                       source_locator,confidence,assertion_status,notes)
                      VALUES(?,?,?,?,?,?,?,?, 'high','accepted',?)""",
                   (stable_id("musicbrainz-personnel-assertion",f"{recording_id}:{entry['artist_mbid']}:{order}"),
                    "recording",recording_id,"personnel",
                    json.dumps(entry,ensure_ascii=False),SOURCE_ID,
                    f"https://musicbrainz.org/recording/{recording_data.get('id','')}",
                    f"Recording-level relationship {order}",
                    "Explicit MusicBrainz recording-level performer/instrument relationship; accepted as a sourced credit. This does not assert that the source lists every session participant."))
        imported+=1
    return imported


def norm_instrument(value: str) -> str:
    return re.sub(r"[^a-z0-9]+"," ",value.casefold()).strip()


def work_relationship_entries(recording: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract linked compositions and their writer relationships from a recording browse result."""
    entries: list[dict[str, Any]] = []
    for relation in recording.get("relations", []):
        if relation.get("target-type") != "work":
            continue
        work = relation.get("work") or {}
        work_mbid = work.get("id")
        title = (work.get("title") or "").strip()
        if not work_mbid or not title:
            continue
        credits = []
        for writer in work.get("relations", []):
            artist = writer.get("artist") or {}
            role = str(writer.get("type") or "").casefold()
            if writer.get("target-type") != "artist" or not artist.get("id") or not artist.get("name"):
                continue
            if role not in {"composer", "lyricist", "arranger", "librettist", "translator"}:
                continue
            credits.append({"id": str(artist["id"]), "name": str(artist["name"]), "role": role})
        entries.append({
            "id": str(work_mbid), "title": title,
            "relationship": str(relation.get("type") or "performance"),
            "credits": credits,
        })
    return entries


def import_work_relationships(
    db: sqlite3.Connection, recording_id: str, recording_data: dict[str, Any]
) -> int:
    """Persist MusicBrainz work links; explicit composer relationships are accepted credits."""
    imported = 0
    for work in work_relationship_entries(recording_data):
        work_id = stable_id("work", work["id"])
        db.execute(
            """INSERT OR IGNORE INTO musical_work(id,canonical_title,musicbrainz_id)
               VALUES(?,?,?)""", (work_id, work["title"], work["id"])
        )
        db.execute(
            """INSERT OR IGNORE INTO external_identifier
               (id,entity_type,entity_id,namespace,external_id,source_id)
               VALUES(?,?,?,?,?,?)""",
            (stable_id("work-xid", work["id"]), "work", work_id, "musicbrainz-work", work["id"], SOURCE_ID),
        )
        db.execute(
            """INSERT OR IGNORE INTO recording_work(recording_id,work_id,work_order,relationship)
               VALUES(?,?,?,?)""",
            (recording_id, work_id, imported + 1, work["relationship"]),
        )
        db.execute(
            """INSERT OR IGNORE INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,confidence,assertion_status)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (stable_id("assertion:work-title", work["id"]), "work", work_id, "title",
             work["title"], SOURCE_ID, f"https://musicbrainz.org/work/{work['id']}", "medium", "candidate"),
        )
        for credit in work["credits"]:
            person_id = stable_id("person", credit["id"])
            db.execute(
                "INSERT OR IGNORE INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,?)",
                (person_id, credit["name"], credit["id"]),
            )
            db.execute(
                """INSERT OR IGNORE INTO external_identifier
                   (id,entity_type,entity_id,namespace,external_id,source_id)
                   VALUES(?,?,?,?,?,?)""",
                (stable_id("person-xid", credit["id"]), "person", person_id,
                 "musicbrainz-artist", credit["id"], SOURCE_ID),
            )
            # MusicBrainz explicitly types this relationship. Preserve that
            # assertion as the source's composer credit rather than demoting it
            # to an unverified candidate. Other relationship roles retain the
            # existing cautious status policy.
            credit_status = "verified" if credit["role"] == "composer" else "candidate"
            assertion_status = "accepted" if credit["role"] == "composer" else "candidate"
            db.execute(
                """INSERT OR IGNORE INTO work_credit(id,work_id,person_id,role,source_status)
                   VALUES(?,?,?,?,?)""",
                (stable_id("work-credit", f"{work['id']}:{credit['id']}:{credit['role']}"),
                 work_id, person_id, credit["role"], credit_status),
            )
            db.execute(
                """INSERT OR IGNORE INTO source_assertion
                   (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,confidence,assertion_status)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (stable_id(f"assertion:work-credit:{credit['role']}", f"{work['id']}:{credit['id']}"),
                 "work", work_id, credit["role"], credit["name"], SOURCE_ID,
                 f"https://musicbrainz.org/work/{work['id']}", "high" if credit["role"] == "composer" else "medium",
                 assertion_status),
            )
        imported += 1
    return imported



def import_artist_work_relationships(
    db: sqlite3.Connection, client: "MusicBrainzClient", artist_mbid: str,
    max_works: int = 200,
) -> tuple[int, int]:
    """Browse an artist's works and link writer credits to already-known recordings.

    This is deliberately a work browse rather than relying on work-level relations
    embedded in a recording browse response. MusicBrainz exposes composer/lyricist
    relationships on the Work entity; the browse returns both recording links and
    artist relationships so one request can enrich multiple catalog recordings.
    """
    offset = work_count = linked_count = 0
    if max_works <= 0:
        return 0, 0
    while offset < max_works:
        page_limit = min(100, max_works - offset)
        result = client.get("work", {
            "artist": artist_mbid,
            "limit": page_limit,
            "offset": offset,
            "inc": "artist-rels+recording-rels",
        })
        works = result.get("works", []) or []
        if not works:
            break
        for work in works:
            recording_mbids = {
                str((relation.get("recording") or {}).get("id"))
                for relation in work.get("relations", []) or []
                if relation.get("target-type") == "recording"
                and (relation.get("recording") or {}).get("id")
            }
            for recording_mbid in recording_mbids:
                match = db.execute(
                    """SELECT entity_id FROM external_identifier
                       WHERE entity_type='recording'
                         AND namespace='musicbrainz-recording' AND external_id=?""",
                    (recording_mbid,),
                ).fetchone()
                if not match:
                    continue
                synthetic_recording = {
                    "relations": [{
                        "type": "performance",
                        "target-type": "work",
                        "work": work,
                    }]
                }
                linked_count += import_work_relationships(db, match[0], synthetic_recording)
        work_count += len(works)
        offset += len(works)
        total = result.get("work-count")
        try:
            if total is not None and offset >= int(total):
                break
        except (TypeError, ValueError):
            pass
        if offset >= max_works or len(works) < page_limit:
            break
    return work_count, linked_count



def import_recording_identifiers(db: sqlite3.Connection, recording_id: str, recording_mbid: str, isrcs: list[str]) -> int:
    """Preserve per-recording ISRC assertions, including source reuse across recordings."""
    imported = 0
    for raw in isrcs or []:
        value = str(raw).strip().upper()
        if not value:
            continue
        db.execute(
            """INSERT OR IGNORE INTO recording_identifier_observation
               (id,recording_id,namespace,external_id,source_id,source_url)
               VALUES(?,?,?,?,?,?)""",
            (stable_id("recording-isrc", f"{recording_mbid}:{value}"), recording_id,
             "isrc", value, SOURCE_ID, f"https://musicbrainz.org/recording/{recording_mbid}"),
        )
        imported += 1
    return imported



def spotify_track_ids_from_recording(recording: dict[str, Any]) -> list[str]:
    """Extract explicit Spotify track URLs linked to a MusicBrainz recording."""
    pattern = re.compile(
        r"(?:https?://open\.spotify\.com/(?:intl-[a-z]{2}/)?track/|spotify:track:)"
        r"([A-Za-z0-9]{22})(?:[/?#]|$)",
        re.IGNORECASE,
    )
    found: list[str] = []
    for relation in recording.get("relations", []) or []:
        if relation.get("target-type") != "url":
            continue
        if relation.get("type") not in {"free streaming", "streaming"}:
            continue
        url = relation.get("url") or {}
        resource = str(url.get("resource") or "")
        match = pattern.search(resource)
        if match and match.group(1) not in found:
            found.append(match.group(1))
    return found


def import_recording_spotify_links(
    db: sqlite3.Connection, recording_id: str, recording_mbid: str,
    recording_data: dict[str, Any],
) -> int:
    """Store MusicBrainz-curated Spotify track links without calling Spotify Search."""
    imported = 0
    for track_id in spotify_track_ids_from_recording(recording_data):
        db.execute(
            """INSERT OR IGNORE INTO recording_identifier_observation
               (id,recording_id,namespace,external_id,source_id,source_url)
               VALUES(?,?,?,?,?,?)""",
            (
                stable_id("recording-spotify-track", f"{recording_mbid}:{track_id}"),
                recording_id, "spotify-track", track_id, SOURCE_ID,
                f"https://musicbrainz.org/recording/{recording_mbid}",
            ),
        )
        imported += 1
    return imported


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
        "Core MusicBrainz data imported from the local PostgreSQL database dump through read-only exports; recording, release, work, and artist assertions retain MusicBrainz identifiers.",
    ))
    # Keep the source row durable if a later per-artist transaction rolls back.
    db.commit()


def ingest(db: sqlite3.Connection, client: MusicBrainzClient, names: list[str], per_artist_limit: int, work_limit: int = 200) -> tuple[int, int]:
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
            # Browse the same artist's recordings once to obtain linked works and
            # their composer/lyricist relationships without one request per track.
            recording_relations: dict[str, dict[str, Any]] = {}
            try:
                related = client.get("recording", {
                    "artist": mbid,
                    "limit": per_artist_limit,
                    "inc": RECORDING_BROWSE_INCLUDES,
                })
                recording_relations = {
                    str(recording.get("id")): recording
                    for recording in related.get("recordings", [])
                    if recording.get("id")
                }
            except requests.RequestException as exc:
                print(f"WARN {requested}: work-credit browse unavailable: {exc}")
            # Union search results (which carry first-release dates) with browse
            # results (which carry linked works and writer relationships).
            recording_items = {
                str(item.get("id")): item
                for item in found_recordings.get("recordings", [])
                if item.get("id")
            }
            for recording_mbid, related_recording in recording_relations.items():
                merged = {**related_recording, **recording_items.get(recording_mbid, {})}
                merged["relations"] = related_recording.get("relations", [])
                if not merged.get("artist-credit"):
                    merged["artist-credit"] = related_recording.get("artist-credit", [])
                recording_items[recording_mbid] = merged
            for item in recording_items.values():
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
                import_recording_identifiers(db, rid, str(recording_mbid), item.get("isrcs", []))
                related_recording = recording_relations.get(str(recording_mbid))
                if related_recording:
                    import_recording_spotify_links(db, rid, str(recording_mbid), related_recording)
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

                credits = artist_credit_entries(item.get("artist-credit"), {mbid: artist.get("type")})
                import_recording_artist_credits(db, rid, credits)
                related_recording = recording_relations.get(str(recording_mbid))
                if related_recording:
                    import_recording_personnel_relationships(db, rid, related_recording)
                    import_work_relationships(db, rid, related_recording)
                recording_count += 1
            # MusicBrainz stores writer credits on Work entities. Browse works
            # for this artist and link those credits back to every known recording.
            try:
                works_seen, work_links = import_artist_work_relationships(db, client, mbid, work_limit)
                print(f"WORKS {requested}: {works_seen} works browsed, {work_links} recording links enriched")
            except requests.RequestException as exc:
                print(f"WARN {requested}: work-credit browse unavailable: {exc}")
            db.commit()
            print(f"OK {requested}: {len(found_recordings.get('recordings', []))} recording candidates")
        except requests.RequestException as exc:
            db.rollback()
            print(f"ERROR {requested}: {exc}")
    return artist_count, recording_count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--per-artist-limit", type=int, default=100)
    parser.add_argument("--work-limit", type=int, default=200,
                        help="Maximum MusicBrainz works browsed per seed artist (0 disables work browsing).")
    parser.add_argument("--artists", nargs="*", default=SEED_ARTISTS)
    parser.add_argument("--artist-offset", type=int, default=0,
                        help="Zero-based offset into the seed artist list.")
    parser.add_argument("--artist-batch-size", type=int, default=0,
                        help="Number of seed artists to process; 0 processes the remainder.")
    parser.add_argument("--pause", type=float, default=1.1)
    parser.add_argument("--max-retries", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.per_artist_limit <= 100:
        raise SystemExit("--per-artist-limit must be between 1 and 100")
    if args.work_limit < 0:
        raise SystemExit("--work-limit must be zero or greater")
    if args.artist_offset < 0 or args.artist_batch_size < 0:
        raise SystemExit("--artist-offset and --artist-batch-size must be zero or greater")
    selected_artists = select_artist_batch(args.artists, args.artist_offset, args.artist_batch_size)
    if not selected_artists:
        raise SystemExit("The requested seed-artist batch is empty.")
    path = Path(args.db)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        artists, recordings = ingest(db, MusicBrainzClient(args.pause, args.max_retries), selected_artists, args.per_artist_limit, args.work_limit)
    print(f"Resolved {artists} seed artists; imported {recordings} recording candidates.")


if __name__ == "__main__":
    main()

# Catalog refresh remains manual-only; see .github/workflows/data-refresh.yml.
