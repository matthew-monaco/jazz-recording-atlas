#!/usr/bin/env python3
"""Join album bundles to staged MusicBrainz entity relationships without inventing credits."""
from __future__ import annotations
import argparse,json,sqlite3
from pathlib import Path
from typing import Any,Iterable

def jsonl(path:Path)->Iterable[dict[str,Any]]:
 with path.open(encoding="utf-8") as f:
  for n,line in enumerate(f,1):
   if line.strip():
    try: obj=json.loads(line)
    except json.JSONDecodeError as e: raise ValueError(f"{path}:{n}: {e}") from e
    if not isinstance(obj,dict): raise ValueError(f"{path}:{n}: expected object")
    yield obj

def entity(db,kind,mbid):
 row=db.execute("SELECT payload_json,source_file,source_sha256 FROM mb_entity WHERE entity_type=? AND mbid=?",(kind,mbid)).fetchone()
 if not row:return None
 return {"data":json.loads(row[0]),"source_file":row[1],"source_sha256":row[2]}

def relations(db,where,params):
 return [{"source_type":r[0],"source_mbid":r[1],"relationship_type":r[2],"target_type":r[3],
          "target_mbid":r[4],"direction":r[5],"attributes":json.loads(r[6]),"begin":r[7],"end":r[8],
          "ended":bool(r[9]),"relationship":json.loads(r[10]),"source_file":r[11],"source_sha256":r[12]}
         for r in db.execute("SELECT source_type,source_mbid,relationship_type,target_type,target_mbid,direction,attributes_json,begin_date,end_date,ended,relationship_json,source_file,source_sha256 FROM mb_relationship WHERE "+where,params)]

def attach_artist_metadata(db, claims):
    """Attach artist identity and life dates without inferring a track credit."""
    enriched = []
    for claim in claims:
        item = dict(claim)
        artist_mbid = item.get("target_mbid")
        artist = entity(db, "artist", artist_mbid) if item.get("target_type") == "artist" and artist_mbid else None
        if artist:
            data = artist["data"]
            life_span = data.get("life-span") or {}
            item["artist_entity"] = {
                "mbid": artist_mbid,
                "name": data.get("name"),
                "sort_name": data.get("sort-name"),
                "type": data.get("type"),
                "life_span": {
                    "begin": life_span.get("begin"),
                    "end": life_span.get("end"),
                    "ended": life_span.get("ended"),
                },
                "source_file": artist["source_file"],
                "source_sha256": artist["source_sha256"],
            }
        enriched.append(item)
    return enriched


def instrument_name_index(db):
    """Build exact-name instrument lookups from the staged MusicBrainz instrument dump."""
    index = {}
    for mbid, payload_json, source_file, source_sha256 in db.execute(
        "SELECT mbid,payload_json,source_file,source_sha256 FROM mb_entity WHERE entity_type='instrument'"
    ):
        data = json.loads(payload_json)
        names = [data.get("name")] + [alias.get("name") for alias in data.get("aliases") or [] if isinstance(alias, dict)]
        record = {
            "instrument_mbid": mbid,
            "name": data.get("name"),
            "source_file": source_file,
            "source_sha256": source_sha256,
        }
        for name in names:
            if name:
                index.setdefault(str(name).strip().casefold(), record)
    return index


def embedded_recording_relationships(recording_mbid, raw_relations, source='embedded_release_dump_recording'):
    """Normalize relationships embedded directly on a release-dump recording."""
    targets = ("artist", "work", "recording", "release", "release-group", "instrument", "label", "place", "event", "series")
    result = []
    for rel in raw_relations or []:
        if not isinstance(rel, dict):
            continue
        target_type = rel.get("target-type")
        target = None
        for candidate in targets:
            if isinstance(rel.get(candidate), dict):
                target_type = target_type or candidate
                target = rel[candidate]
                break
        target_value = target.get("id") if isinstance(target, dict) else None
        if not target_value and isinstance(rel.get("target"), str):
            target_value = rel.get("target")
        if not target_type or not target_value:
            continue
        result.append({
            "source_type": "recording",
            "source_mbid": recording_mbid,
            "relationship_type": rel.get("type") or "",
            "target_type": target_type,
            "target_mbid": str(target_value),
            "direction": rel.get("direction") or "",
            "attributes": rel.get("attributes") or [],
            "begin": rel.get("begin"),
            "end": rel.get("end"),
            "ended": bool(rel.get("ended")),
            "relationship": rel,
            "source": source,
        })
    return result


def enrich(album_db,canonical_db,album,instruments=None):
 rgid=album.get("release_group_mbid")
 if rgid:
  group=entity(album_db,"release-group",rgid)
  if group:
   g=group["data"]
   album["release_group_entity"]={"mbid":rgid,"title":g.get("title"),"primary_type":g.get("primary-type"),
      "secondary_types":g.get("secondary-types") or [],"source_file":group["source_file"],"source_sha256":group["source_sha256"]}
  if canonical_db:
   row=canonical_db.execute("SELECT canonical_release_mbid FROM canonical_release_redirect WHERE release_group_mbid=? LIMIT 1",(rgid,)).fetchone()
   album["canonical_representative_release_mbid"]=row[0] if row else None
 for medium in album.get("media") or []:
  for track in medium.get("tracks") or []:
   recid=track.get("recording_mbid")
   if not recid: continue
   # Track-specific personnel claims must link directly to this recording.
   embedded=embedded_recording_relationships(recid,track.get("recording_relationships"))
   recording_entity=entity(album_db,"recording",recid)
   if recording_entity:
    recording_data=recording_entity["data"]
    track["recording_entity"]={"mbid":recid,"title":recording_data.get("title"),
      "length_ms":recording_data.get("length"),"artist_credit":recording_data.get("artist-credit"),
      "source_file":recording_entity["source_file"],"source_sha256":recording_entity["source_sha256"]}
    if not track.get("recording_length_ms") and recording_data.get("length"):
     track["recording_length_ms"]=recording_data.get("length")
    embedded+=embedded_recording_relationships(recid,recording_data.get("relations"),"recording_entity_dump")
   reverse_personnel=relations(album_db,"source_type='artist' AND target_type='recording' AND target_mbid=?",(recid,))
   for claim in reverse_personnel:
    artist_mbid=claim["source_mbid"]
    claim["original_source_type"]="artist"
    claim["original_source_mbid"]=artist_mbid
    claim["source_type"]="recording"
    claim["source_mbid"]=recid
    claim["target_type"]="artist"
    claim["target_mbid"]=artist_mbid
    claim["source"]="artist_entity_reverse_relationship"
   embedded_personnel=[r for r in embedded if r["target_type"]=="artist"]
   personnel_claims=embedded_personnel+reverse_personnel
   unique_personnel={}
   for claim in personnel_claims:
    key=(claim.get("target_mbid"),claim.get("relationship_type"),tuple(claim.get("attributes") or []),claim.get("begin"),claim.get("end"))
    if key not in unique_personnel:
     claim["corroborating_sources"]=[]
     unique_personnel[key]=claim
    unique_personnel[key]["corroborating_sources"].append({
     "source":claim.get("source") or "entity_relationship_graph",
     "source_file":claim.get("source_file"),
     "source_sha256":claim.get("source_sha256")})
   track["recording_personnel_relationship_claims"]=attach_artist_metadata(album_db,list(unique_personnel.values()))
   for claim in track["recording_personnel_relationship_claims"]:
    claim["instrument_attribute_matches"]=[instruments[a.strip().casefold()] for a in claim.get("attributes") or [] if instruments and isinstance(a,str) and a.strip().casefold() in instruments]
   # Prefer recording-level relationships embedded in the release dump, then supplement
   # with the explicit reverse-side relationship graph from artist/work entity dumps.
   raw_work_links=[r for r in embedded if r["target_type"]=="work"]
   raw_work_links+=relations(album_db,"source_type='work' AND target_type='recording' AND target_mbid=?",(recid,))
   unique_work_links={}
   for link in raw_work_links:
    claim=dict(link)
    if claim["source_type"]=="work" and claim["target_type"]=="recording":
     claim["original_source_type"]="work"
     claim["original_source_mbid"]=claim["source_mbid"]
     claim["source_type"]="recording"
     claim["source_mbid"]=recid
     claim["target_type"]="work"
     claim["target_mbid"]=claim["original_source_mbid"]
     claim["source"]="work_entity_reverse_relationship"
    elif claim["source_type"]=="recording" and claim["target_type"]=="work":
     claim["source"]="recording_entity_relationship"
    else:
     continue
    key=(claim["target_mbid"],claim.get("relationship_type"),tuple(claim.get("attributes") or []),
         claim.get("begin"),claim.get("end"))
    if key not in unique_work_links:
     claim["corroborating_sources"]=[]
     unique_work_links[key]=claim
    unique_work_links[key]["corroborating_sources"].append({
     "source":claim.get("source") or "entity_relationship_graph",
     "source_file":claim.get("source_file"),
     "source_sha256":claim.get("source_sha256")})
   work_links=list(unique_work_links.values())
   work_ids=sorted({link["target_mbid"] for link in work_links})
   work_candidates=[]
   for wid in work_ids:
    w=entity(album_db,"work",wid)
    if not w: continue
    wd=w["data"]
    credits=attach_artist_metadata(album_db,relations(album_db,"source_type='work' AND source_mbid=? AND target_type='artist'",(wid,)))
    lyricist_claims=[r for r in credits if "lyricist" in str(r.get("relationship_type") or "").casefold()]
    composer_claims=[r for r in credits if "composer" in str(r.get("relationship_type") or "").casefold()]
    work_candidates.append({"work_mbid":wid,"title":wd.get("title"),"work_type":wd.get("type"),
      "artist_relationship_claims":credits,
      "composer_credit_status":"relationship_claim_found" if composer_claims else "no_composer_relationship_found_in_staged_entities",
      "lyricist_credit_status":"relationship_claim_found" if lyricist_claims else "no_lyricist_relationship_found_in_staged_entities",
      "recording_work_relationship_claims":[r for r in work_links if r["source_mbid"]==wid or r["target_mbid"]==wid],
      "source_file":w["source_file"],"source_sha256":w["source_sha256"]})
   track["work_candidates"]=work_candidates
   track["work_link_status"]="linked" if work_candidates else "no_work_link_found_in_staged_entities"
   track["personnel_relationship_status"]="direct_recording_relationships_found" if personnel_claims else "no_direct_recording_personnel_relationship_found"
 return album

def run(albums:Path,entity_db:Path,output:Path,canonical_index:Path|None=None):
 db=sqlite3.connect(entity_db); cdb=sqlite3.connect(canonical_index) if canonical_index else None
 output.parent.mkdir(parents=True,exist_ok=True); count=tracks=worklinks=personnel=instrument_matches=0
 instruments=instrument_name_index(db)
 try:
  with output.open("w",encoding="utf-8") as out:
   for album in jsonl(albums):
    enrich(db,cdb,album,instruments); count+=1
    for m in album.get("media") or []:
     for t in m.get("tracks") or []:
      tracks+=1; worklinks+=bool(t.get("work_candidates")); personnel+=bool(t.get("recording_personnel_relationship_claims"))
      instrument_matches+=sum(len(r.get("instrument_attribute_matches") or []) for r in t.get("recording_personnel_relationship_claims") or [])
      out.write("") if False else None
    out.write(json.dumps(album,ensure_ascii=False,separators=(",",":"))+"\n")
  return {"albums_enriched":count,"tracks_enriched":tracks,"tracks_with_work_candidates":worklinks,
          "tracks_with_direct_personnel_relationships":personnel,"instrument_attribute_matches":instrument_matches,"output":str(output),
          "policy":"relationship_claims_only_no_credit_inference_or_roster_propagation"}
 finally:
  db.close()
  if cdb:cdb.close()

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--albums",type=Path,required=True)
 p.add_argument("--entity-database",type=Path,required=True);p.add_argument("--canonical-index",type=Path)
 p.add_argument("--output",type=Path,required=True);a=p.parse_args()
 print(json.dumps(run(a.albums,a.entity_database,a.output,a.canonical_index),indent=2))
if __name__=="__main__":main()
