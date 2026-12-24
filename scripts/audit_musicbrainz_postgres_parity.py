#!/usr/bin/env python3
"""Compare JSON album editions and tracklists with an independent PostgreSQL export."""
from __future__ import annotations
import argparse,json,sqlite3
from pathlib import Path
from typing import Any,Iterable

def jsonl(path):
 with path.open(encoding="utf-8") as f:
  for n,line in enumerate(f,1):
   if line.strip():
    try:o=json.loads(line)
    except json.JSONDecodeError as e:raise ValueError(f"{path}:{n}: {e}") from e
    if not isinstance(o,dict):raise ValueError(f"{path}:{n}: expected object")
    yield o

def audit_album(con,album):
 rid=album.get("release_mbid")
 if not rid:return {"status":"no_release_mbid"}
 release=con.execute("SELECT title,release_group_mbid,date,track_count,source_sha256 FROM pg_release WHERE release_mbid=?",(rid,)).fetchone()
 if not release:return {"status":"not_found_in_postgresql_export","release_mbid":rid}
 pgtracks=con.execute("SELECT medium_position,track_position,track_mbid,recording_mbid,track_title,recording_length_ms FROM pg_track WHERE release_mbid=? ORDER BY medium_position,track_position",(rid,)).fetchall()
 jsontracks=[]
 for medium in album.get("media") or []:
  for track in medium.get("tracks") or []:
   jsontracks.append((medium.get("position"),track.get("position"),track.get("track_mbid"),track.get("recording_mbid"),track.get("title"),track.get("recording_length_ms")))
 diffs=[]
 if album.get("title") and release[0] and album["title"]!=release[0]:diffs.append({"field":"title","json":album["title"],"postgres":release[0]})
 if album.get("release_group_mbid") and release[1] and album["release_group_mbid"]!=release[1]:diffs.append({"field":"release_group_mbid","json":album["release_group_mbid"],"postgres":release[1]})
 if album.get("edition_date") and release[2] and album["edition_date"]!=release[2]:diffs.append({"field":"edition_date","json":album["edition_date"],"postgres":release[2]})
 if len(jsontracks)!=len(pgtracks):diffs.append({"field":"track_count","json":len(jsontracks),"postgres":len(pgtracks)})
 for i,(jt,pt) in enumerate(zip(jsontracks,pgtracks)):
  for field,jv,pv in [("medium_position",jt[0],pt[0]),("track_position",jt[1],pt[1]),("track_mbid",jt[2],pt[2]),("recording_mbid",jt[3],pt[3]),("track_title",jt[4],pt[4]),("recording_length_ms",jt[5],pt[5])]:
   if jv is not None and pv is not None and str(jv)!=str(pv):
    diffs.append({"track_index":i,"field":field,"json":jv,"postgres":pv})
 return {"status":"matched" if not diffs else "mismatch","release_mbid":rid,"postgres_track_count":len(pgtracks),
         "json_track_count":len(jsontracks),"postgres_release_group_mbid":release[1],
         "postgres_edition_date":release[2],"postgres_source_sha256":release[4],"differences":diffs}

def run(albums,database,output):
 con=sqlite3.connect(database);count=matched=mismatch=missing=0
 try:
  output.parent.mkdir(parents=True,exist_ok=True)
  with output.open("w",encoding="utf-8") as out:
   for album in jsonl(albums):
    result=audit_album(con,album);album["postgresql_crosscheck"]=result;count+=1
    matched+=result["status"]=="matched";mismatch+=result["status"]=="mismatch";missing+=result["status"]=="not_found_in_postgresql_export"
    out.write(json.dumps(album,ensure_ascii=False,separators=(",",":"))+"\n")
  return {"albums_checked":count,"matched":matched,"mismatched":mismatch,"not_found":missing,"output":str(output)}
 finally:con.close()

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--albums",type=Path,required=True)
 p.add_argument("--postgres-database",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
 a=p.parse_args();print(json.dumps(run(a.albums,a.postgres_database,a.output),indent=2))
if __name__=="__main__":main()
