#!/usr/bin/env python3
"""Propagate documented session rosters only to tracks explicitly assigned to that session.

This is deliberately session-scoped: album credits are never consulted, and a roster
is not copied across sessions. Track-level exclusion/substitution notes suppress the
affected musician for that track. Every created credit remains a candidate with a
source assertion pointing back to the session evidence.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import unicodedata
from pathlib import Path

from scripts.ingest_musicbrainz import stable_id

ROOT = Path(__file__).resolve().parents[1]
EXCEPTION_WORDS = re.compile(
    r"\b(?:not on|does not play on|doesn't play on|absent from|not present on|"
    r"replaced by|substituted by|instead of)\b",
    re.IGNORECASE,
)


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def parse_roster(raw: str | None) -> list[dict[str, str]]:
    """Read structured JSON roster data or conservative one-musician-per-line text."""
    if not raw:
        return []
    try:
        decoded = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        decoded = None
    if isinstance(decoded, dict):
        decoded = decoded.get("personnel") or decoded.get("musicians") or []
    if isinstance(decoded, list):
        result = []
        for item in decoded:
            if isinstance(item, str):
                match = re.match(r"^\s*(.+?)\s*(?:[-–—:]|\()\s*([^()]+?)\)?\s*$", item)
                if match:
                    result.append({"name": match.group(1).strip(), "instrument": match.group(2).strip()})
            elif isinstance(item, dict) and item.get("name"):
                result.append({"name": str(item["name"]).strip(), "instrument": str(item.get("instrument") or "").strip()})
        return [item for item in result if item["name"]]
    result = []
    for line in re.split(r"[\n;]+", raw):
        line = line.strip(" ,")
        if not line:
            continue
        match = re.match(r"^(.+?)\s*(?:[-–—:]|\()\s*([^()]+?)\)?$", line)
        if match:
            result.append({"name": match.group(1).strip(), "instrument": match.group(2).strip()})
    return result


def excluded_for_track(musician: str, notes: str | None) -> bool:
    """Only suppress the explicitly absent/replaced musician, not their substitute."""
    if not notes:
        return False
    key = normalize(musician)
    substitution = re.search(r"\\s+(?:replaced by|substituted by)\\s+", notes, re.IGNORECASE)
    if substitution:
        return key in normalize(notes[:substitution.start()])
    instead = re.search(r"\\s+instead of\\s+", notes, re.IGNORECASE)
    if instead:
        return key in normalize(notes[instead.end():])
    if not EXCEPTION_WORDS.search(notes):
        return False
    return key in normalize(notes)


def resolve_person(db: sqlite3.Connection, name: str) -> str:
    key = normalize(name)
    rows = db.execute("SELECT id,canonical_name FROM person").fetchall()
    matches = {row[0] for row in rows if normalize(row[1]) == key}
    matches.update(
        row[0] for row in db.execute("SELECT person_id,alias FROM person_alias")
        if normalize(row[1]) == key
    )
    if len(matches) == 1:
        return next(iter(matches))
    if len(matches) > 1:
        raise ValueError(f"Ambiguous person identity for session musician: {name}")
    person_id = stable_id("session-person", key)
    db.execute("INSERT OR IGNORE INTO person(id,canonical_name) VALUES(?,?)", (person_id, name))
    db.execute(
        "INSERT OR IGNORE INTO person_alias(person_id,alias,source_id) VALUES(?,?,?)",
        (person_id, name, "session-personnel-inference"),
    )
    return person_id


def infer_session_personnel(db: sqlite3.Connection) -> dict[str, int]:
    """Create candidate performer credits for matched tracks within each source session."""
    db.row_factory = sqlite3.Row
    db.execute(
        """INSERT OR IGNORE INTO source
           (id,name,source_type,url,notes) VALUES(?,?,?,?,?)""",
        ("session-personnel-inference", "Session personnel inference", "other",
         "https://github.com/matthew-monaco/jazz-recording-atlas",
         "Derived candidate credits from source-backed session roster and explicit track-to-session assignments."),
    )
    stats = {"sessions": 0, "assigned_tracks": 0, "credits_added": 0, "exceptions_skipped": 0, "unmatched_tracks": 0}
    sessions = db.execute(
        """SELECT s.* FROM recording_session s
           WHERE s.personnel_raw IS NOT NULL AND TRIM(s.personnel_raw) <> ''"""
    ).fetchall()
    for session in sessions:
        roster = parse_roster(session["personnel_raw"])
        if not roster:
            continue
        stats["sessions"] += 1
        tracks = db.execute(
            """SELECT * FROM recording_session_track
               WHERE session_id=? ORDER BY track_position, source_track_title""",
            (session["id"],),
        ).fetchall()
        for track in tracks:
            recording_id = track["recording_id"]
            if not recording_id or track["match_status"] not in {"candidate", "verified"}:
                stats["unmatched_tracks"] += 1
                continue
            stats["assigned_tracks"] += 1
            notes = track["performance_notes"] or ""
            for musician in roster:
                name, instrument = musician["name"], musician["instrument"]
                if excluded_for_track(name, notes):
                    stats["exceptions_skipped"] += 1
                    continue
                person_id = resolve_person(db, name)
                credit_id = stable_id(
                    "session-performer-credit",
                    f"{session['id']}:{track['id']}:{person_id}:{normalize(instrument)}",
                )
                db.execute(
                    """INSERT OR IGNORE INTO recording_credit
                       (id,recording_id,person_id,credit_type,credited_as,role_note,source_status)
                       VALUES(?,?,?,'performer',?,?,'candidate')""",
                    (credit_id, recording_id, person_id, name, f"Session-inherited: {instrument}" if instrument else "Session-inherited"),
                )
                exists = db.execute("SELECT 1 FROM recording_credit WHERE id=?", (credit_id,)).fetchone()
                if not exists:
                    continue
                if instrument:
                    instrument_id = stable_id("instrument", instrument.casefold())
                    db.execute(
                        "INSERT OR IGNORE INTO instrument(id,name,family) VALUES(?,?,NULL)",
                        (instrument_id, instrument),
                    )
                    db.execute(
                        "INSERT OR IGNORE INTO recording_credit_instrument(credit_id,instrument_id) VALUES(?,?)",
                        (credit_id, instrument_id),
                    )
                assertion_id = stable_id("session-credit-assertion", f"{credit_id}:{session['source_url']}:{session['source_locator']}")
                notes_json = json.dumps({
                    "scope": "recording_session_track",
                    "sessionId": session["id"],
                    "sessionTrackId": track["id"],
                    "trackTitle": track["source_track_title"],
                    "trackPosition": track["track_position"],
                    "inheritance": "The source assigns this track to this session; personnel are inherited only within this session.",
                    "sessionConfidence": session["confidence"],
                    "sessionReviewStatus": session["review_status"],
                    "trackMatchStatus": track["match_status"],
                    "trackMatchRationale": track["match_rationale"],
                }, ensure_ascii=False)
                db.execute(
                    """INSERT OR IGNORE INTO source_assertion
                       (id,entity_type,entity_id,field_name,asserted_value,source_id,
                        source_url,source_locator,confidence,assertion_status,notes)
                       VALUES(?, 'recording', ?, 'session_inherited_performer', ?, ?, ?, ?, ?, 'candidate', ?)""",
                    (assertion_id, recording_id, json.dumps(musician, ensure_ascii=False),
                     session["source_id"], session["source_url"],
                     f"{session['source_locator']} / {track['source_locator'] or track['source_track_title']}",
                     session["confidence"], notes_json),
                )
                stats["credits_added"] += 1
    db.commit()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    args = parser.parse_args()
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        stats = infer_session_personnel(db)
    print("Session personnel inference: " + json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    main()
