#!/usr/bin/env python3
"""Build a disk-backed SQLite lookup index from MusicBrainz canonical CSV dumps.

Accepts plain CSV or .zst/.xz files when the corresponding command-line decoder
(zstd/xz) is installed. Bulk inserts are batched; the 20M+ row metadata file is
never loaded into memory.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, shutil, sqlite3, subprocess
from pathlib import Path
from typing import Iterator, TextIO

def open_text(path: Path) -> tuple[TextIO, subprocess.Popen | None]:
    if path.suffix == ".zst":
        if not shutil.which("zstd"): raise RuntimeError("zstd executable is required for .zst input")
        proc=subprocess.Popen(["zstd","-dc",str(path)],stdout=subprocess.PIPE)
        assert proc.stdout is not None
        import io
        return io.TextIOWrapper(proc.stdout,encoding="utf-8",newline=""),proc
    if path.suffix == ".xz":
        if not shutil.which("xz"): raise RuntimeError("xz executable is required for .xz input")
        proc=subprocess.Popen(["xz","-dc",str(path)],stdout=subprocess.PIPE)
        assert proc.stdout is not None
        import io
        return io.TextIOWrapper(proc.stdout,encoding="utf-8",newline=""),proc
    return path.open(encoding="utf-8-sig",newline=""),None

def rows(path: Path) -> Iterator[dict[str,str]]:
    stream,proc=open_text(path)
    try:
        yield from csv.DictReader(stream)
    finally:
        stream.close()
        if proc:
            code=proc.wait()
            if code: raise RuntimeError(f"decoder failed for {path}: exit {code}")

def digest(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def build(metadata: Path, release_map: Path, recording_map: Path, db_path: Path, batch_size: int=10000):
    db_path.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute("PRAGMA temp_store=FILE")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS canonical_metadata(
          id TEXT PRIMARY KEY, artist_credit_id TEXT, artist_mbids TEXT,
          artist_credit_name TEXT, release_mbid TEXT, release_name TEXT,
          recording_mbid TEXT, recording_name TEXT, combined_lookup TEXT, score REAL);
        CREATE TABLE IF NOT EXISTS canonical_release_redirect(
          release_mbid TEXT PRIMARY KEY, canonical_release_mbid TEXT NOT NULL, release_group_mbid TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS canonical_recording_redirect(
          recording_mbid TEXT PRIMARY KEY, canonical_recording_mbid TEXT NOT NULL, canonical_release_mbid TEXT);
        """)
        # Rebuild atomically into staging tables so readers never see a half-loaded index.
        con.executescript("""
        DROP TABLE IF EXISTS canonical_metadata_stage;
        CREATE TABLE canonical_metadata_stage(
          id TEXT PRIMARY KEY, artist_credit_id TEXT, artist_mbids TEXT,
          artist_credit_name TEXT, release_mbid TEXT, release_name TEXT,
          recording_mbid TEXT, recording_name TEXT, combined_lookup TEXT, score REAL);
        DROP TABLE IF EXISTS canonical_release_stage;
        CREATE TABLE canonical_release_stage(release_mbid TEXT PRIMARY KEY,canonical_release_mbid TEXT NOT NULL,release_group_mbid TEXT NOT NULL);
        DROP TABLE IF EXISTS canonical_recording_stage;
        CREATE TABLE canonical_recording_stage(recording_mbid TEXT PRIMARY KEY,canonical_recording_mbid TEXT NOT NULL,canonical_release_mbid TEXT);
        """)
        counts={"metadata":0,"release_redirects":0,"recording_redirects":0}
        batch=[]
        for r in rows(metadata):
            if not r.get("recording_mbid"): continue
            batch.append((r.get("id"),r.get("artist_credit_id"),r.get("artist_mbids"),r.get("artist_credit_name"),
              r.get("release_mbid"),r.get("release_name"),r.get("recording_mbid"),r.get("recording_name"),
              r.get("combined_lookup"),float(r["score"]) if r.get("score") else None))
            if len(batch)>=batch_size:
                con.executemany("INSERT OR REPLACE INTO canonical_metadata_stage VALUES(?,?,?,?,?,?,?,?,?,?)",batch); counts["metadata"]+=len(batch); batch.clear()
        if batch: con.executemany("INSERT OR REPLACE INTO canonical_metadata_stage VALUES(?,?,?,?,?,?,?,?,?,?)",batch); counts["metadata"]+=len(batch)
        batch=[]
        for r in rows(release_map):
            if r.get("release_mbid") and r.get("canonical_release_mbid") and r.get("release_group_mbid"):
                batch.append((r["release_mbid"],r["canonical_release_mbid"],r["release_group_mbid"]))
            if len(batch)>=batch_size:
                con.executemany("INSERT OR REPLACE INTO canonical_release_stage VALUES(?,?,?)",batch); counts["release_redirects"]+=len(batch); batch.clear()
        if batch: con.executemany("INSERT OR REPLACE INTO canonical_release_stage VALUES(?,?,?)",batch); counts["release_redirects"]+=len(batch)
        batch=[]
        for r in rows(recording_map):
            if r.get("recording_mbid") and r.get("canonical_recording_mbid"):
                batch.append((r["recording_mbid"],r["canonical_recording_mbid"],r.get("canonical_release_mbid") or None))
            if len(batch)>=batch_size:
                con.executemany("INSERT OR REPLACE INTO canonical_recording_stage VALUES(?,?,?)",batch); counts["recording_redirects"]+=len(batch); batch.clear()
        if batch: con.executemany("INSERT OR REPLACE INTO canonical_recording_stage VALUES(?,?,?)",batch); counts["recording_redirects"]+=len(batch)
        con.commit()
        # Build indexes after the bulk load, then atomically swap staged tables into place.
        con.executescript("""
        CREATE INDEX idx_canonical_metadata_stage_recording ON canonical_metadata_stage(recording_mbid);
        CREATE INDEX idx_canonical_metadata_stage_release ON canonical_metadata_stage(release_mbid);
        CREATE INDEX idx_canonical_metadata_stage_lookup ON canonical_metadata_stage(combined_lookup);
        CREATE INDEX idx_canonical_release_stage_group ON canonical_release_stage(release_group_mbid);
        CREATE INDEX idx_canonical_recording_stage_target ON canonical_recording_stage(canonical_recording_mbid);
        BEGIN IMMEDIATE;
        DROP TABLE IF EXISTS canonical_metadata_old;
        DROP TABLE IF EXISTS canonical_release_old;
        DROP TABLE IF EXISTS canonical_recording_old;
        ALTER TABLE canonical_metadata RENAME TO canonical_metadata_old;
        ALTER TABLE canonical_release_redirect RENAME TO canonical_release_old;
        ALTER TABLE canonical_recording_redirect RENAME TO canonical_recording_old;
        ALTER TABLE canonical_metadata_stage RENAME TO canonical_metadata;
        ALTER TABLE canonical_release_stage RENAME TO canonical_release_redirect;
        ALTER TABLE canonical_recording_stage RENAME TO canonical_recording_redirect;
        DROP TABLE canonical_metadata_old;
        DROP TABLE canonical_release_old;
        DROP TABLE canonical_recording_old;
        COMMIT;
        """)
        return {"rows_loaded":counts,"database":str(db_path),"source_sha256":{
          "canonical_metadata":digest(metadata),"canonical_release_redirect":digest(release_map),
          "canonical_recording_redirect":digest(recording_map)},
          "lookup_policy":"disk_backed_canonical_candidates_not_identity_merges"}
    finally: con.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--metadata",type=Path,required=True); p.add_argument("--release-map",type=Path,required=True)
    p.add_argument("--recording-map",type=Path,required=True); p.add_argument("--database",type=Path,required=True)
    p.add_argument("--batch-size",type=int,default=10000); a=p.parse_args()
    print(json.dumps(build(a.metadata,a.release_map,a.recording_map,a.database,a.batch_size),indent=2))
if __name__=="__main__": main()
