#!/usr/bin/env python3
"""Stream MusicBrainz JSON entity dumps into a provenance-preserving SQLite graph."""
from __future__ import annotations
import argparse, hashlib, json, shutil, sqlite3, subprocess
from pathlib import Path
from typing import Any, Iterable

def source_stream(path: Path):
    if path.suffix == ".xz":
        if not shutil.which("xz"): raise RuntimeError("xz executable required for .xz input")
        proc=subprocess.Popen(["xz","-dc",str(path)],stdout=subprocess.PIPE,text=True,encoding="utf-8")
        assert proc.stdout is not None
        return proc.stdout,proc
    if path.suffix == ".zst":
        if not shutil.which("zstd"): raise RuntimeError("zstd executable required for .zst input")
        proc=subprocess.Popen(["zstd","-dc",str(path)],stdout=subprocess.PIPE,text=True,encoding="utf-8")
        assert proc.stdout is not None
        return proc.stdout,proc
    if path.suffix == ".gz":
        import gzip
        return gzip.open(path,"rt",encoding="utf-8"),None
    return path.open(encoding="utf-8"),None

def sha256(path: Path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def iter_entities(path: Path) -> Iterable[dict[str,Any]]:
    stream,proc=source_stream(path)
    try:
        for line_no,line in enumerate(stream,1):
            if not line.strip(): continue
            try: obj=json.loads(line)
            except json.JSONDecodeError as e: raise ValueError(f"{path}:{line_no}: {e}") from e
            if not isinstance(obj,dict): raise ValueError(f"{path}:{line_no}: expected JSON object")
            yield obj
    finally:
        stream.close()
        if proc:
            code=proc.wait()
            if code: raise RuntimeError(f"decompression failed for {path}: {code}")

def relationship_rows(entity_type: str, entity: dict[str,Any]):
    source_id=entity.get("id")
    for rel in entity.get("relations") or []:
        if not isinstance(rel,dict): continue
        target=rel.get("artist") or rel.get("work") or rel.get("recording") or rel.get("release") or rel.get("release-group") or rel.get("instrument") or rel.get("label") or rel.get("place") or rel.get("event") or rel.get("series") or {}
        target_type=rel.get("target-type")
        if not target_type and isinstance(target,dict):
            for k in ("artist","work","recording","release","release-group","instrument","label","place","event","series"):
                if k in rel: target_type=k
        yield (entity_type,str(source_id or ""),str(rel.get("type") or ""),str(target_type or ""),
               str(target.get("id") or "") if isinstance(target,dict) else "",
               str(rel.get("direction") or ""),json.dumps(rel.get("attributes") or [],ensure_ascii=False),
               rel.get("begin"),rel.get("end"),int(bool(rel.get("ended"))),json.dumps(rel,ensure_ascii=False))

def ingest(inputs: list[tuple[str,Path]], database: Path, batch_size: int=2000):
    database.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(database)
    summary={}
    try:
        con.execute("PRAGMA journal_mode=WAL"); con.execute("PRAGMA synchronous=NORMAL")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS mb_entity(entity_type TEXT NOT NULL,mbid TEXT NOT NULL,payload_json TEXT NOT NULL,source_file TEXT NOT NULL,source_sha256 TEXT NOT NULL,PRIMARY KEY(entity_type,mbid));
        CREATE TABLE IF NOT EXISTS mb_relationship(source_type TEXT NOT NULL,source_mbid TEXT NOT NULL,relationship_type TEXT NOT NULL,target_type TEXT NOT NULL,target_mbid TEXT NOT NULL,direction TEXT NOT NULL,attributes_json TEXT NOT NULL,begin_date TEXT,end_date TEXT,ended INTEGER NOT NULL,relationship_json TEXT NOT NULL,source_file TEXT NOT NULL,source_sha256 TEXT NOT NULL,PRIMARY KEY(source_type,source_mbid,relationship_type,target_type,target_mbid,direction,attributes_json,begin_date,end_date,source_file));
        DROP TABLE IF EXISTS mb_entity_stage;
        DROP TABLE IF EXISTS mb_relationship_stage;
        CREATE TABLE mb_entity_stage(entity_type TEXT NOT NULL,mbid TEXT NOT NULL,payload_json TEXT NOT NULL,source_file TEXT NOT NULL,source_sha256 TEXT NOT NULL,PRIMARY KEY(entity_type,mbid));
        CREATE TABLE mb_relationship_stage(source_type TEXT NOT NULL,source_mbid TEXT NOT NULL,relationship_type TEXT NOT NULL,target_type TEXT NOT NULL,target_mbid TEXT NOT NULL,direction TEXT NOT NULL,attributes_json TEXT NOT NULL,begin_date TEXT,end_date TEXT,ended INTEGER NOT NULL,relationship_json TEXT NOT NULL,source_file TEXT NOT NULL,source_sha256 TEXT NOT NULL,PRIMARY KEY(source_type,source_mbid,relationship_type,target_type,target_mbid,direction,attributes_json,begin_date,end_date,source_file));
        """)
        for entity_type,path in inputs:
            digest=sha256(path); entities=[]; relations=[]; count=0; rel_count=0
            for obj in iter_entities(path):
                mbid=str(obj.get("id") or "")
                if not mbid: continue
                entities.append((entity_type,mbid,json.dumps(obj,ensure_ascii=False,separators=(",",":")),str(path),digest))
                count+=1
                for rel in relationship_rows(entity_type,obj):
                    relations.append((*rel,str(path),digest)); rel_count+=1
                if len(entities)>=batch_size:
                    con.executemany("INSERT OR REPLACE INTO mb_entity_stage VALUES(?,?,?,?,?)",entities); entities.clear()
                if len(relations)>=batch_size:
                    con.executemany("INSERT OR REPLACE INTO mb_relationship_stage VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",relations); relations.clear()
            if entities: con.executemany("INSERT OR REPLACE INTO mb_entity_stage VALUES(?,?,?,?,?)",entities)
            if relations: con.executemany("INSERT OR REPLACE INTO mb_relationship_stage VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",relations)
            con.commit()
            summary[entity_type]={"entities":count,"relationships":rel_count,"source":str(path),"sha256":digest}
        con.executescript("""
        BEGIN IMMEDIATE;
        DROP TABLE IF EXISTS mb_entity_old;
        DROP TABLE IF EXISTS mb_relationship_old;
        ALTER TABLE mb_entity RENAME TO mb_entity_old;
        ALTER TABLE mb_relationship RENAME TO mb_relationship_old;
        ALTER TABLE mb_entity_stage RENAME TO mb_entity;
        ALTER TABLE mb_relationship_stage RENAME TO mb_relationship;
        DROP TABLE mb_entity_old;
        DROP TABLE mb_relationship_old;
        CREATE INDEX idx_mb_entity_mbid ON mb_entity(mbid);
        CREATE INDEX idx_mb_relationship_target ON mb_relationship(target_type,target_mbid);
        CREATE INDEX idx_mb_relationship_source ON mb_relationship(source_type,source_mbid);
        COMMIT;
        """)
        return {"database":str(database),"sources":summary,"entity_count":con.execute("SELECT COUNT(*) FROM mb_entity").fetchone()[0],
                "relationship_count":con.execute("SELECT COUNT(*) FROM mb_relationship").fetchone()[0],
                "policy":"original_mbids_and_relationship_assertions_preserved_no_inferred_credits"}
    finally: con.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",type=Path,required=True)
    p.add_argument("--input",action="append",required=True,metavar="ENTITY=PATH",help="repeat for release-group, work, artist, recording, instrument, label, etc.")
    p.add_argument("--batch-size",type=int,default=2000)
    a=p.parse_args(); inputs=[]
    for spec in a.input:
        if "=" not in spec: p.error("--input must be ENTITY=PATH")
        entity,path=spec.split("=",1); inputs.append((entity,Path(path)))
    print(json.dumps(ingest(inputs,a.database,a.batch_size),indent=2))
if __name__=="__main__":main()
