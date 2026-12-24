#!/usr/bin/env python3
"""Group release-edition records into reviewable album families using exact release-group IDs."""
from __future__ import annotations
import argparse,json,sqlite3
from pathlib import Path
from typing import Iterable

def albums(path:Path)->Iterable[dict]:
 with path.open(encoding="utf-8") as f:
  for n,line in enumerate(f,1):
   if not line.strip():continue
   try:item=json.loads(line)
   except json.JSONDecodeError as e:raise ValueError(f"{path}:{n}: {e}") from e
   if not isinstance(item,dict):raise ValueError(f"{path}:{n}: expected object")
   yield item

def build(input_path:Path,output_path:Path,index_path:Path|None=None):
 index_path=index_path or output_path.with_suffix(".families.sqlite")
 index_path.parent.mkdir(parents=True,exist_ok=True);output_path.parent.mkdir(parents=True,exist_ok=True)
 db=sqlite3.connect(index_path)
 try:
  db.execute("PRAGMA journal_mode=WAL");db.execute("PRAGMA synchronous=NORMAL")
  db.executescript("""
  DROP TABLE IF EXISTS album_edition_stage;
  CREATE TABLE album_edition_stage(family_key TEXT NOT NULL,release_mbid TEXT NOT NULL,edition_date TEXT,payload_json TEXT NOT NULL,PRIMARY KEY(family_key,release_mbid));
  CREATE INDEX idx_album_edition_stage_family ON album_edition_stage(family_key);
  """)
  count=0
  batch=[]
  for album in albums(input_path):
   rid=str(album.get("release_mbid") or "")
   if not rid:continue
   rgid=str(album.get("release_group_mbid") or "")
   family_key="rg:"+rgid if rgid else "release:"+rid
   batch.append((family_key,rid,album.get("edition_date") or "",json.dumps(album,ensure_ascii=False,separators=(",",":"))))
   count+=1
   if len(batch)>=2000:
    db.executemany("INSERT OR REPLACE INTO album_edition_stage VALUES(?,?,?,?)",batch);db.commit();batch.clear()
  if batch:db.executemany("INSERT OR REPLACE INTO album_edition_stage VALUES(?,?,?,?)",batch);db.commit()
  # Emit one JSON object per family. Only the current family's editions are held in memory.
  families=editions=0
  with output_path.open("w",encoding="utf-8") as out:
   cursor=db.execute("SELECT family_key,release_mbid,edition_date,payload_json FROM album_edition_stage ORDER BY family_key,CASE WHEN edition_date='' THEN 1 ELSE 0 END,edition_date,release_mbid")
   current=None;items=[]
   def flush(key,rows):
    nonlocal families,editions
    if not rows:return
    parsed=[json.loads(row[3]) for row in rows]
    group_id=parsed[0].get("release_group_mbid")
    titles=sorted({x.get("release_group_title") or x.get("title") or "" for x in parsed if x.get("release_group_title") or x.get("title")})
    artists=sorted({x.get("release_artist_credit") or "" for x in parsed if x.get("release_artist_credit")})
    canonical=sorted({x.get("canonical_release_mbid_candidate") for x in parsed if x.get("canonical_release_mbid_candidate")})
    family={"review_unit":"album_family","album_family_key":key,"release_group_mbid":group_id,
      "title_candidates":titles,"artist_credit_candidates":artists,"edition_count":len(parsed),
      "canonical_representative_release_mbid_candidate":canonical[0] if len(canonical)==1 else None,
      "canonical_representative_candidate_status":"single_candidate" if len(canonical)==1 else ("conflicting_candidates" if canonical else "not_available"),
      "editions":parsed,
      "family_policy":"exact_release_group_mbid_only_no_fuzzy_title_artist_merges",
      "publication_status":"not_assessed_by_family_grouping"}
    out.write(json.dumps(family,ensure_ascii=False,separators=(",",":"))+"\\n")
    families+=1;editions+=len(parsed)
   for row in cursor:
    if current is not None and row[0]!=current:
     flush(current,items);items=[]
    current=row[0];items.append(row)
   flush(current,items)
  return {"release_editions_grouped":count,"album_families":families,"editions_in_output":editions,
    "output":str(output_path),"index":str(index_path),
    "policy":"exact_release_group_ids_preserve_each_edition_and_tracklist"}
 finally:db.close()

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--albums",type=Path,required=True)
 p.add_argument("--output",type=Path,required=True);p.add_argument("--index",type=Path)
 a=p.parse_args();print(json.dumps(build(a.albums,a.output,a.index),indent=2))
if __name__=="__main__":main()
