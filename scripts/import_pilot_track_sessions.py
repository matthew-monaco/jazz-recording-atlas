#!/usr/bin/env python3
"""Import reviewed, track-specific session mappings from the pilot research ledger."""
from __future__ import annotations
import argparse, json, re, sqlite3, unicodedata
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.ingest_musicbrainz import stable_id

def norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()

def resolve_person(db: sqlite3.Connection, name: str) -> str:
    candidates = db.execute("SELECT id,canonical_name FROM person").fetchall()
    match = next((p["id"] for p in candidates if norm(p["canonical_name"]) == norm(name)), None)
    if match:
        return match
    alias = db.execute(
        "SELECT person_id FROM person_alias WHERE lower(alias)=lower(?) LIMIT 1", (name,)
    ).fetchone()
    if alias:
        return alias["person_id"]
    person_id = stable_id("person-name", norm(name))
    db.execute(
        "INSERT OR IGNORE INTO person(id,canonical_name) VALUES(?,?)",
        (person_id, name.strip())
    )
    return person_id

def person_applies_to_track(person: dict, title: str) -> bool:
    if "applies_to_tracks" not in person:
        return True
    return norm(title) in {norm(item) for item in person.get("applies_to_tracks", [])}

def split_instruments(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"\s*(?:,|;|/|\band\b)\s*", str(value or ""), flags=re.I) if part.strip()]

def resolve_original_release(db: sqlite3.Connection, album: dict):
    musicbrainz_id = album.get("musicbrainz_release_id")
    is_original = album.get("musicbrainz_release_is_original", True)
    if musicbrainz_id and is_original:
        release_id = stable_id("release", str(musicbrainz_id))
        release = db.execute("SELECT id FROM release WHERE id=?", (release_id,)).fetchone()
        if release:
            return release
        release = db.execute(
            "SELECT id FROM release WHERE musicbrainz_release_id=?",
            (musicbrainz_id,)
        ).fetchone()
        if release:
            return release
    original = album.get("original_release")
    if original:
        release_id = stable_id(
            "pilot-original-release",
            f"{album['album']}:{original['release_year']}:{original.get('catalog_number') or ''}"
        )
        release = db.execute("SELECT id FROM release WHERE id=?", (release_id,)).fetchone()
        if release:
            return release
    if musicbrainz_id:
        release_id = stable_id("release", str(musicbrainz_id))
        release = db.execute("SELECT id FROM release WHERE id=?", (release_id,)).fetchone()
        if release:
            return release
        return db.execute(
            "SELECT id FROM release WHERE musicbrainz_release_id=?",
            (musicbrainz_id,)
        ).fetchone()
    return None

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--manifest",default=str(ROOT/"data/pilot-albums.json"))
    parser.add_argument("--research",default=str(ROOT/"data/pilot-track-sessions.json"))
    parser.add_argument("--db",default=str(ROOT/"data/pilot.sqlite3"))
    args=parser.parse_args()
    manifest=json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    research=json.loads(Path(args.research).read_text(encoding="utf-8"))
    db=sqlite3.connect(args.db); db.row_factory=sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        album_map={a["album"]:a for a in manifest["albums"]}
        # The hierarchical importer already has better source-specific mappings
        # for albums with a curated track_session_map or specialist session_source.
        # This ledger fills the remaining multi-session gap (currently Giant Steps)
        # without duplicating those independently sourced sessions.
        target_albums=[a for a in manifest["albums"]
                       if not a.get("track_session_map") and not a.get("session_source")]
        target_names={a["album"] for a in target_albums}
        pilot_recording_ids=set()
        for album in target_albums:
            rel=resolve_original_release(db,album)
            if not rel:
                raise RuntimeError(f"{album['album']}: exact pilot release not found in isolated database")
            tracks=db.execute("SELECT id,recording_id,track_title,track_number FROM release_track WHERE release_id=? ORDER BY disc_number,track_number",(rel["id"],)).fetchall()
            expected=album["tracks"]
            for i,title in enumerate(expected,1):
                found=next((t for t in tracks if norm(t["track_title"])==norm(title)),None)
                if not found:
                    aliases=album.get("track_title_aliases",{}).get(title,[])
                    found=next((t for t in tracks if norm(t["track_title"]) in {norm(x) for x in aliases}),None)
                if not found:
                    found=next((t for t in tracks if t["track_number"]==i),None)
                if not found or not found["recording_id"]:
                    raise RuntimeError(f"{album['album']} / {title}: no safe original-program release-track identity")
                pilot_recording_ids.add(found["recording_id"])
        # The Wikipedia article's album-level date range/roster is retained as evidence,
        # but its earlier broad track links are replaced by track-specific sourced mappings.
        placeholders=",".join("?" for _ in pilot_recording_ids)
        if pilot_recording_ids:
            ids=tuple(pilot_recording_ids)
            # Replace any incomplete/album-level Giant Steps mappings with the explicit
            # track/date/line-up groups from the official Warner booklet source.
            db.execute(f"DELETE FROM recording_session_track WHERE recording_id IN ({placeholders})",ids)
            db.execute(f"""DELETE FROM source_assertion
                           WHERE entity_type='recording' AND entity_id IN ({placeholders})
                             AND field_name IN ('session_inherited_performer','recording_date')""",ids)
            db.execute(f"""DELETE FROM recording_credit
                           WHERE recording_id IN ({placeholders})
                             AND role_note LIKE 'Session-inherited:%'""",ids)
        # Replace the article's broad/candidate session groups only when a verified
        # official edition provides the track-specific session mapping.
        for researched in research["albums"]:
            if researched["album"] not in target_names or researched.get("reviewStatus")!="verified":
                continue
            page_url=album_map[researched["album"]]["source_page"]
            db.execute("""DELETE FROM recording_session
                          WHERE source_id='wikipedia' AND source_url=?""",(page_url,))
        for rid in pilot_recording_ids:
            db.execute("""UPDATE recording SET recording_date=NULL,recording_date_precision='unknown',
                          recording_date_confidence='unknown' WHERE id=?""",(rid,))
        source_cache={}
        for album_data in research["albums"]:
            if album_data["album"] not in target_names:
                continue
            album=album_map[album_data["album"]]
            source_name=album_data["source"]
            source_id=stable_id("pilot-source",source_name)
            review_status=album_data.get("reviewStatus","candidate")
            source_cache[source_name]=source_id
            db.execute("""INSERT INTO source(id,name,source_type,url,notes)
                           VALUES(?,?,?,?,?)
                           ON CONFLICT(id) DO UPDATE SET name=excluded.name,source_type=excluded.source_type,
                             url=excluded.url,notes=excluded.notes""",
                        (source_id,source_name,album_data["sourceType"],album_data["url"],
                         "Field-specific source used for track-level session mapping in the four-album pilot."))
            original=album.get("original_release")
            if original:
                release_id=stable_id("pilot-original-release",f"{album['album']}:{original['release_year']}:{original.get('catalog_number') or ''}")
            else:
                release_id=db.execute("SELECT id FROM release WHERE musicbrainz_release_id=?",(album["musicbrainz_release_id"],)).fetchone()["id"]
            release_tracks=db.execute("""SELECT id,recording_id,track_title,track_number FROM release_track
                                         WHERE release_id=? ORDER BY disc_number,track_number""",(release_id,)).fetchall()
            for session in album_data["sessions"]:
                locator=session["locator"]
                session_id=stable_id("curated-session",f"{source_id}:{album['album']}:{session['date']}:{locator}")
                roster=session["personnel"]
                db.execute("""INSERT INTO recording_session
                    (id,source_id,source_url,source_locator,leader,session_date,session_date_precision,
                     location,venue,label,personnel_raw,notes_raw,report_metadata,confidence,review_status)
                    VALUES(?,?,?,?,?,?,?, ?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET session_date=excluded.session_date,
                     session_date_precision=excluded.session_date_precision,
                     location=excluded.location,venue=excluded.venue,personnel_raw=excluded.personnel_raw,
                     notes_raw=excluded.notes_raw,confidence=excluded.confidence,review_status=excluded.review_status""",
                    (session_id,source_id,album_data["url"],locator,session["leader"],session["date"],
                     session.get("datePrecision","day"),session.get("location"),session.get("venue"),None,
                     json.dumps(roster,ensure_ascii=False),
                     json.dumps([{"source":album_data["source"],"locator":locator,
                                  "corroboratingUrl":album_data.get("corroboratingUrl"),
                                  "notes":session.get("notes")}],ensure_ascii=False),
                     json.dumps({"researchVersion":research["version"],"album":album["album"]},ensure_ascii=False),
                     "high",review_status))
                for order,person in enumerate(roster,1):
                    pname=person["name"]
                    pid=resolve_person(db,pname)
                    applicability=person.get("applicability")
                    if not applicability and person.get("applies_to_tracks"):
                        applicability="Tracks: "+", ".join(person["applies_to_tracks"])
                    db.execute("""INSERT INTO recording_session_personnel
                        (id,session_id,person_id,person_name,instrument,applicability_text,source_status,display_order)
                        VALUES(?,?,?,?,?,?,?,?)
                        ON CONFLICT(id) DO UPDATE SET person_id=excluded.person_id,
                          applicability_text=excluded.applicability_text,source_status=excluded.source_status""",
                        (stable_id("curated-session-person",f"{session_id}:{norm(pname)}:{norm(person['instrument'])}"),
                         session_id,pid,pname,person["instrument"],applicability,review_status,order))
                for title in session["tracks"]:
                    found=next((t for t in release_tracks if norm(t["track_title"])==norm(title)),None)
                    if not found:
                        aliases=album.get("track_title_aliases",{}).get(title,[])
                        found=next((t for t in release_tracks if norm(t["track_title"]) in {norm(x) for x in aliases}),None)
                    if not found:
                        position=album["tracks"].index(title)+1
                        found=next((t for t in release_tracks if t["track_number"]==position),None)
                    if not found or not found["recording_id"]:
                        raise RuntimeError(f"{album['album']} / {title}: could not map researched session to recording")
                    recording_id=found["recording_id"]
                    track_pos=str(found["track_number"])
                    db.execute("""INSERT INTO recording_session_track
                        (id,session_id,recording_id,source_track_title,track_position,source_locator,
                         match_status,match_rationale)
                        VALUES(?,?,?,?,?,?,?,?)
                        ON CONFLICT(id) DO UPDATE SET recording_id=excluded.recording_id,
                         source_track_title=excluded.source_track_title,match_status=excluded.match_status,
                         match_rationale=excluded.match_rationale""",
                        (stable_id("curated-session-track",f"{session_id}:{recording_id}"),session_id,
                         recording_id,title,track_pos,locator,review_status,
                         session.get("matchRationale","Track-to-session mapping is supported by the cited source.")))
                    date_precision=session.get("datePrecision","day")
                    db.execute("""UPDATE recording SET recording_date=?,recording_date_precision=?,
                                  recording_date_confidence='high' WHERE id=?""",
                               (session["date"],date_precision,recording_id))
                    date_assertion_id=stable_id("track-session-date",f"{recording_id}:{session['date']}:{source_id}")
                    db.execute("""INSERT OR IGNORE INTO source_assertion
                        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                         source_locator,confidence,assertion_status,notes)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (date_assertion_id,"recording",recording_id,"recording_date",session["date"],source_id,
                         album_data["url"],locator,"high",
                         "accepted" if review_status=="verified" else "candidate",
                         session.get("matchRationale","Track-to-session mapping is supported by the cited source; distinct from album release date.")))
                    if review_status=="verified":
                        db.execute("UPDATE source_assertion SET assertion_status='accepted' WHERE id=? AND assertion_status='candidate'",
                                   (date_assertion_id,))
                    for person in roster:
                        if not person_applies_to_track(person,title):
                            continue
                        pname=person["name"]
                        pid=resolve_person(db,pname)
                        person_row=db.execute("SELECT musicbrainz_id FROM person WHERE id=?",(pid,)).fetchone()
                        identity_key=person_row["musicbrainz_id"] if person_row and person_row["musicbrainz_id"] else pid
                        credit_id=stable_id("recording-credit",f"{recording_id}:{identity_key}:performer")
                        db.execute("""INSERT OR IGNORE INTO recording_credit
                            (id,recording_id,person_id,credit_type,credited_as,role_note,source_status,display_order)
                            VALUES(?,?,?,'performer',?,?,?,100)""",
                            (credit_id,recording_id,pid,pname,f"Session-inherited: {person['instrument']}",review_status))
                        if review_status=="verified":
                            db.execute("""UPDATE recording_credit SET source_status='verified'
                                WHERE recording_id=? AND person_id=? AND credit_type='performer' AND source_status='candidate'""",
                                (recording_id,pid))
                        instrument_names=split_instruments(person["instrument"])
                        for instrument_name in instrument_names:
                            instrument_row=db.execute("SELECT id FROM instrument WHERE lower(name)=lower(?)",(instrument_name,)).fetchone()
                            instrument_id=instrument_row["id"] if instrument_row else stable_id("instrument",norm(instrument_name))
                            if not instrument_row:
                                db.execute("INSERT OR IGNORE INTO instrument(id,name) VALUES(?,?)",(instrument_id,instrument_name))
                            db.execute("INSERT OR IGNORE INTO recording_credit_instrument(credit_id,instrument_id) VALUES(?,?)",
                                       (credit_id,instrument_id))
                        performer_assertion_id=stable_id("session-inherited-performer",f"{recording_id}:{pid}:{person['instrument']}:{session_id}")
                        db.execute("""INSERT OR IGNORE INTO source_assertion
                            (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                             source_locator,confidence,assertion_status,notes)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                            (performer_assertion_id,"recording",recording_id,"session_inherited_performer",
                             json.dumps({"name":pname,"instrument":person["instrument"]},ensure_ascii=False),
                             source_id,album_data["url"],locator,"high",
                             "accepted" if review_status=="verified" else "candidate",
                             (session.get("matchRationale","Track-level personnel supported by the cited source.") + " Applicability: " + person.get("applicability","applies to the mapped track(s)"))))
                        if review_status=="verified":
                            db.execute("UPDATE source_assertion SET assertion_status='accepted' WHERE id=? AND assertion_status='candidate'",
                                       (performer_assertion_id,))
        db.commit()
        imported_sessions=sum(len(a["sessions"]) for a in research["albums"] if a["album"] in target_names)
        imported_links=sum(len(s["tracks"]) for a in research["albums"] if a["album"] in target_names for s in a["sessions"])
        print(json.dumps({"pilotRecordings":len(pilot_recording_ids),
                          "targetAlbums":sorted(target_names),
                          "curatedSessions":imported_sessions,
                          "trackSessionLinks":imported_links,
                          "recordingDatesAssigned":len(pilot_recording_ids)},ensure_ascii=False))
    finally:
        db.close()

if __name__=="__main__":
    main()
