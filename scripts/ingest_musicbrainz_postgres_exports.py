#!/usr/bin/env python3
"""Import PostgreSQL MusicBrainz release and track CSV exports into SQLite staging."""
from __future__ import annotations
import argparse,csv,hashlib,json,sqlite3
from pathlib import Path

def digest(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()

def load_csv(con,path,table,columns,batch_size=10000):
 count=0; batch=[]; names=",".join(columns); marks=",".join("?" for _ in columns)
 with path.open(encoding="utf-8-sig",newline="") as f:
  reader=csv.DictReader(f)
  missing=set(columns)-set(reader.fieldnames or [])
  if missing: raise ValueError(f"{path}: missing columns {sorted(missing)}")
  for row in reader:
   batch.append(tuple(row.get(k) or None for k in columns))
   if len(batch)>=batch_size:
    con.executemany(f"INSERT OR REPLACE INTO {table} ({names}) VALUES ({marks})",batch);count+=len(batch);batch.clear()
 if batch:con.executemany(f"INSERT OR REPLACE INTO {table} ({names}) VALUES ({marks})",batch);count+=len(batch)
 return count

def ingest(release_csv,track_csv,database,batch_size=10000):
 database.parent.mkdir(parents=True,exist_ok=True);con=sqlite3.connect(database)
 try:
  con.execute("PRAGMA journal_mode=WAL");con.execute("PRAGMA synchronous=NORMAL")
  con.executescript("""
  CREATE TABLE IF NOT EXISTS pg_release(release_mbid TEXT PRIMARY KEY,title TEXT,release_group_mbid TEXT,date TEXT,country_id TEXT,status_id TEXT,barcode TEXT,track_count INTEGER,source_sha256 TEXT);
  CREATE TABLE IF NOT EXISTS pg_track(release_mbid TEXT NOT NULL,medium_position INTEGER,format_id TEXT,medium_title TEXT,medium_track_count INTEGER,track_position INTEGER,printed_track_number TEXT,track_title TEXT,track_mbid TEXT,recording_mbid TEXT,recording_title TEXT,recording_length_ms INTEGER,source_sha256 TEXT,PRIMARY KEY(release_mbid,medium_position,track_position,track_mbid));
  CREATE INDEX IF NOT EXISTS idx_pg_track_release ON pg_track(release_mbid,medium_position,track_position);
  """)
  # Stage replacement tables so an interrupted load never exposes half a snapshot.
  con.executescript("""
  DROP TABLE IF EXISTS pg_release_stage; DROP TABLE IF EXISTS pg_track_stage;
  CREATE TABLE pg_release_stage(release_mbid TEXT PRIMARY KEY,title TEXT,release_group_mbid TEXT,date TEXT,country_id TEXT,status_id TEXT,barcode TEXT,track_count INTEGER,source_sha256 TEXT);
  CREATE TABLE pg_track_stage(release_mbid TEXT NOT NULL,medium_position INTEGER,format_id TEXT,medium_title TEXT,medium_track_count INTEGER,track_position INTEGER,printed_track_number TEXT,track_title TEXT,track_mbid TEXT,recording_mbid TEXT,recording_title TEXT,recording_length_ms INTEGER,source_sha256 TEXT,PRIMARY KEY(release_mbid,medium_position,track_position,track_mbid));
  """)
  rd,td=digest(release_csv),digest(track_csv)
  nr=load_csv(con,release_csv,"pg_release_stage",["release_mbid","title","release_group_mbid","date","country_id","status_id","barcode","track_count"],batch_size)
  # Add source fingerprint to staged rows.
  con.execute("UPDATE pg_release_stage SET source_sha256=?",(rd,))
  nt=load_csv(con,track_csv,"pg_track_stage",["release_mbid","medium_position","format_id","medium_title","medium_track_count","track_position","printed_track_number","track_title","track_mbid","recording_mbid","recording_title","recording_length_ms"],batch_size)
  con.execute("UPDATE pg_track_stage SET source_sha256=?",(td,));con.commit()
  con.executescript("""
  BEGIN IMMEDIATE;
  DROP TABLE IF EXISTS pg_release_old; DROP TABLE IF EXISTS pg_track_old;
  ALTER TABLE pg_release RENAME TO pg_release_old;
  ALTER TABLE pg_track RENAME TO pg_track_old;
  ALTER TABLE pg_release_stage RENAME TO pg_release;
  ALTER TABLE pg_track_stage RENAME TO pg_track;
  DROP TABLE pg_release_old; DROP TABLE pg_track_old;
  CREATE INDEX idx_pg_track_release ON pg_track(release_mbid,medium_position,track_position);
  COMMIT;
  """)
  return {"releases":nr,"release_tracks":nt,"database":str(database),"source_sha256":{"release_export":rd,"track_export":td}}
 finally:con.close()

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--release-csv",type=Path,required=True)
 p.add_argument("--track-csv",type=Path,required=True);p.add_argument("--database",type=Path,required=True)
 a=p.parse_args();print(json.dumps(ingest(a.release_csv,a.track_csv,a.database),indent=2))
if __name__=="__main__":main()
