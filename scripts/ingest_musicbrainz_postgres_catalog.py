#!/usr/bin/env python3
"""Load MusicBrainz PostgreSQL exports into the shared recording-centric Atlas SQLite catalog."""
from __future__ import annotations
import argparse, csv, json, sqlite3
from collections import defaultdict
from pathlib import Path

from scripts.ingest_musicbrainz import (
    SOURCE_ID, SOURCE_URL, artist_credit_entries, import_recording_artist_credits,
    import_recording_personnel_relationships, import_recording_session_relationships, import_work_relationships,
    register_source, stable_id,
)

def rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)

def json_value(value):
    if not value: return []
    try:
        parsed=json.loads(value)
        return parsed if isinstance(parsed,list) else []
    except (TypeError,json.JSONDecodeError):
        return []

def precision(value):
    value=str(value or "").strip()
    if len(value)==10: return value,"day"
    if len(value)==7: return value,"month"
    if len(value)==4: return value,"year"
    return None,"unknown"

def xid(db, entity_type, entity_id, namespace, external_id):
    db.execute("""INSERT OR IGNORE INTO external_identifier
      (id,entity_type,entity_id,namespace,external_id,source_id) VALUES(?,?,?,?,?,?)""",
      (stable_id(f"{entity_type}-xid",external_id),entity_type,entity_id,namespace,external_id,SOURCE_ID))

def normalized_credit_entries(credits):
    api_shape=[{"name":x.get("name"),"artist":{"id":x.get("id"),"name":x.get("name"),"type":x.get("type")}}
               for x in (credits or []) if x.get("id") and x.get("name")]
    return artist_credit_entries(api_shape)

def import_credit_people(db, recording_id, credits):
    entries=normalized_credit_entries(credits)
    imported=import_recording_artist_credits(db,recording_id,entries)
    for credit in credits or []:
        mbid=str(credit.get("id") or "")
        if not mbid: continue
        kind=str(credit.get("type") or "").casefold()
        if kind=="person":
            pid=stable_id("person",mbid)
            db.execute("UPDATE person SET birth_date=COALESCE(birth_date,?),death_date=COALESCE(death_date,?) WHERE id=?",
                       (credit.get("begin_date"),credit.get("end_date"),pid))
        elif kind in {"group","orchestra","choir"}:
            gid=stable_id("group",mbid)
            db.execute("UPDATE musical_group SET start_date=COALESCE(start_date,?),end_date=COALESCE(end_date,?) WHERE id=?",
                       (credit.get("begin_date"),credit.get("end_date"),gid))
    return imported

def import_release_credit(db, release_id, credits):
    imported=0
    for order,credit in enumerate(normalized_credit_entries(credits),1):
        kind=credit["entityType"]; mbid=credit["id"]; name=credit["name"]
        person_id=group_id=None
        if kind=="person":
            person_id=stable_id("person",mbid)
            db.execute("INSERT OR IGNORE INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,?)",(person_id,name,mbid))
            xid(db,"person",person_id,"musicbrainz-artist",mbid)
        elif kind=="group":
            group_id=stable_id("group",mbid)
            db.execute("INSERT OR IGNORE INTO musical_group(id,name) VALUES(?,?)",(group_id,name))
            xid(db,"group",group_id,"musicbrainz-artist",mbid)
        db.execute("""INSERT OR IGNORE INTO release_artist_credit
          (id,release_id,artist_mbid,credited_name,artist_type,person_id,group_id,source_status,display_order)
          VALUES(?,?,?,?,?,?,?,'candidate',?)""",
          (stable_id("release-artist-credit",f"{release_id}:{mbid}"),release_id,mbid,name,kind,person_id,group_id,order))
        imported+=1
    return imported

def import_catalog(db, release_csv, track_csv, recording_csv):
    register_source(db)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("DROP TABLE IF EXISTS temp.mb_release_stage")
    db.execute("""CREATE TEMP TABLE mb_release_stage(
      release_mbid TEXT PRIMARY KEY, release_id TEXT NOT NULL,
      release_group_mbid TEXT, release_group_title TEXT, release_date TEXT)""")
    release_count=track_count=recording_count=recording_credits=personnel=work_links=session_links=release_credits=0

    for row in rows(release_csv):
        mbid=str(row.get("release_mbid") or "").strip()
        if not mbid: continue
        rid=stable_id("release",mbid)
        release_date,date_precision=precision(row.get("date"))
        title=str(row.get("title") or "Untitled release")
        labels=json_value(row.get("labels_json"))
        primary_label=next((item for item in labels if item.get("name")),{})
        label_name=primary_label.get("name")
        catalog_number=primary_label.get("catalog_number")
        db.execute("""INSERT OR IGNORE INTO release
          (id,title,release_date,release_date_precision,country,label,catalog_number,musicbrainz_release_id)
          VALUES(?,?,?,?,?,?,?,?)""",(rid,title,release_date,date_precision,row.get("country") or None,label_name,catalog_number,mbid))
        db.execute("""UPDATE release SET title=COALESCE(NULLIF(title,''),?),
          release_date=COALESCE(release_date,?),release_date_precision=CASE WHEN release_date IS NULL THEN ? ELSE release_date_precision END,
          country=COALESCE(country,?),label=COALESCE(label,?),catalog_number=COALESCE(catalog_number,?) WHERE id=?""",
          (title,release_date,date_precision,row.get("country") or None,label_name,catalog_number,rid))
        xid(db,"release",rid,"musicbrainz-release",mbid)
        db.execute("INSERT OR REPLACE INTO mb_release_stage VALUES(?,?,?,?,?)",
                   (mbid,rid,row.get("release_group_mbid") or None,row.get("release_group_title") or title,release_date))
        if row.get("release_artist_credit"):
            db.execute("""INSERT OR IGNORE INTO release_source_artist_credit
              (id,release_id,source_id,source_artist_id,credited_name,display_order)
              VALUES(?,?,?,?,?,1)""",
              (stable_id("mb-release-credit",mbid),rid,SOURCE_ID,row.get("release_artist_credit_id") or None,row["release_artist_credit"]))
        release_credits += import_release_credit(db,rid,json_value(row.get("release_artist_credits_json")))
        for label in labels:
            if not label.get("name"): continue
            db.execute("""INSERT OR IGNORE INTO release_label
              (id,release_id,name,catalog_number,source_id)
              VALUES(?,?,?,?,?)""",
              (stable_id("mb-release-label",f"{mbid}:{label.get('label_mbid')}:{label.get('catalog_number')}"),
               rid,label["name"],label.get("catalog_number"),SOURCE_ID))
        for field,value in (("title",title),("release_date",release_date),("release_group_mbid",row.get("release_group_mbid"))):
            if value:
                db.execute("""INSERT OR IGNORE INTO source_assertion
                  (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,confidence,assertion_status)
                  VALUES(?,?,?,?,?,?,?,'high','candidate')""",
                  (stable_id(f"mb-release-{field}",mbid), "release",rid,field,str(value),SOURCE_ID,
                   f"https://musicbrainz.org/release/{mbid}"))
        release_count+=1

    for row in rows(recording_csv):
        recording_mbid=str(row.get("recording_mbid") or "").strip()
        if not recording_mbid: continue
        recording_id=stable_id("recording",recording_mbid)
        title=str(row.get("recording_title") or "Untitled recording")
        duration=int(row["recording_length_ms"]) if str(row.get("recording_length_ms") or "").isdigit() and int(row["recording_length_ms"])>0 else None
        db.execute("""INSERT OR IGNORE INTO recording(id,canonical_title,duration_ms,review_status)
          VALUES(?,?,?,'candidate')""",(recording_id,title,duration))
        db.execute("UPDATE recording SET duration_ms=COALESCE(duration_ms,?) WHERE id=?",(duration,recording_id))
        xid(db,"recording",recording_id,"musicbrainz-recording",recording_mbid)
        recording_credits+=import_credit_people(db,recording_id,json_value(row.get("recording_artist_credits_json")))
        relations=(json_value(row.get("recording_artist_relations_json"))+
                   json_value(row.get("recording_work_relations_json"))+
                   json_value(row.get("recording_session_relations_json")))
        recording_data={"id":recording_mbid,"relations":relations}
        personnel+=import_recording_personnel_relationships(db,recording_id,recording_data)
        work_links+=import_work_relationships(db,recording_id,recording_data)
        session_links+=import_recording_session_relationships(db,recording_id,recording_data)
        for field,value in (("title",title),("duration_ms",duration)):
            if value is not None:
                db.execute("""INSERT OR IGNORE INTO source_assertion
                  (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,confidence,assertion_status)
                  VALUES(?,?,?,?,?,?,?,'high','candidate')""",
                  (stable_id(f"mb-recording-{field}",recording_mbid),"recording",recording_id,field,str(value),
                   SOURCE_ID,f"https://musicbrainz.org/recording/{recording_mbid}"))
        recording_count+=1

    track_positions=defaultdict(int)
    for row in rows(track_csv):
        release_mbid=str(row.get("release_mbid") or "").strip()
        if not release_mbid: continue
        recording_mbid=str(row.get("recording_mbid") or "").strip()
        recording_id=stable_id("recording",recording_mbid) if recording_mbid else None
        medium=int(row.get("medium_position") or 1)
        try: position=int(row.get("track_position") or 0)
        except (TypeError,ValueError): position=0
        key=(release_mbid,medium)
        track_positions[key]+=1
        if position<1: position=track_positions[key]
        track_mbid=str(row.get("track_mbid") or f"{medium}:{position}")
        release_id=stable_id("release",release_mbid)
        track_id=stable_id("release-track",f"{release_mbid}:{track_mbid}")
        track_title=str(row.get("track_title") or row.get("recording_title") or "Untitled track")
        duration=int(row["recording_length_ms"]) if str(row.get("recording_length_ms") or "").isdigit() and int(row["recording_length_ms"])>0 else None
        db.execute("""INSERT OR IGNORE INTO release_track
          (id,release_id,recording_id,disc_number,track_number,position,track_title,duration_ms)
          VALUES(?,?,?,?,?,?,?,?)""",(track_id,release_id,recording_id,medium,position,str(row.get("printed_track_number") or position),track_title,duration))
        track_credit=str(row.get("track_artist_credit") or "").strip()
        if track_credit:
            db.execute("""INSERT OR IGNORE INTO release_track_artist_credit
              (id,release_track_id,credited_name,source_id,display_order)
              VALUES(?,?,?,?,1)""",(stable_id("mb-track-credit",f"{track_id}:{track_credit}"),track_id,track_credit,SOURCE_ID))
        track_count+=1

    # Exact MusicBrainz release-group IDs define album families. Keep the
    # release index on disk so millions of editions never live in Python RAM.
    family_count=0
    groups=db.execute("""SELECT release_group_mbid,MIN(release_group_title)
      FROM mb_release_stage WHERE release_group_mbid IS NOT NULL
      GROUP BY release_group_mbid ORDER BY release_group_mbid""")
    for group_mbid,family_title in groups:
        original=db.execute("""SELECT release_id FROM mb_release_stage
          WHERE release_group_mbid=?
          ORDER BY CASE WHEN release_date IS NULL OR release_date='' THEN 1 ELSE 0 END,
                   release_date,release_mbid LIMIT 1""",(group_mbid,)).fetchone()
        if not original: continue
        original_id=original[0]
        family_id=stable_id("release-family",group_mbid)
        db.execute("""INSERT OR IGNORE INTO release_family
          (id,title,original_release_id,review_status,original_tracklist_status,notes)
          VALUES(?,?,?,'candidate','candidate',?)""",
          (family_id,family_title or "Untitled release group",original_id,
           "MusicBrainz release-group family; earliest supplied release date is a candidate original, not historically verified."))
        db.execute("""INSERT OR IGNORE INTO release_family_member
          (family_id,release_id,edition_type,review_status,tracklist_status,source_id,source_url,source_locator,notes)
          SELECT ?,release_id,CASE WHEN release_id=? THEN 'original' ELSE 'reissue' END,
                 'candidate','candidate',?,?,?,?
          FROM mb_release_stage WHERE release_group_mbid=?""",
          (family_id,original_id,SOURCE_ID,f"https://musicbrainz.org/release-group/{group_mbid}",
           group_mbid,"Exact MusicBrainz release-group membership; edition role remains a candidate.",group_mbid))
        family_count+=1
    db.execute("DROP TABLE mb_release_stage")

    db.execute("""UPDATE recording SET earliest_release_date=(
      SELECT MIN(r.release_date) FROM release_track rt JOIN release r ON r.id=rt.release_id
      WHERE rt.recording_id=recording.id AND r.release_date IS NOT NULL)
      WHERE EXISTS (SELECT 1 FROM release_track rt WHERE rt.recording_id=recording.id)""")
    db.commit()
    return {"releases_imported":release_count,"release_tracks_imported":track_count,
            "recordings_imported":recording_count,"recording_artist_credits_imported":recording_credits,
            "release_artist_credits_imported":release_credits,"recording_personnel_relationships_imported":personnel,
            "recording_work_links_imported":work_links,"recording_session_relationships_imported":session_links,"release_group_families_imported":family_count,
            "policy":"preserve source MBIDs and credits; release-group membership is exact; earliest edition and all inferred cross-source links remain candidates"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",type=Path,required=True)
    p.add_argument("--release-csv",type=Path,required=True)
    p.add_argument("--track-csv",type=Path,required=True)
    p.add_argument("--recording-csv",type=Path,required=True)
    a=p.parse_args()
    with sqlite3.connect(a.database) as db:
        db.executescript((Path(__file__).resolve().parents[1]/"data"/"schema.sql").read_text(encoding="utf-8"))
        print(json.dumps(import_catalog(db,a.release_csv,a.track_csv,a.recording_csv),ensure_ascii=False,indent=2))
if __name__=="__main__": main()
