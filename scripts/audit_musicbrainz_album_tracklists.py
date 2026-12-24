#!/usr/bin/env python3
"""Audit edition track counts and numbering without claiming historical completeness."""
from __future__ import annotations
import argparse,json
from pathlib import Path

def position(value):
 try:
  if value is None or str(value).strip()=="":return None
  return int(value)
 except (TypeError,ValueError):return None

def audit_edition(edition):
 media_results=[];issues=[]
 for medium_index,medium in enumerate(edition.get("media") or [],1):
  tracks=medium.get("tracks") or [];reported=position(medium.get("track_count_reported"))
  observed=len(tracks);positions=[position(t.get("position")) for t in tracks]
  missing_position=sum(x is None for x in positions)
  known=[x for x in positions if x is not None]
  duplicates=sorted({x for x in known if known.count(x)>1})
  expected=set(range(1,reported+1)) if reported is not None and reported>=0 else set()
  missing=sorted(expected-set(known)) if reported is not None else []
  outside=sorted(x for x in known if reported is not None and (x<1 or x>reported))
  if reported is None:status="expected_count_unknown"
  elif observed!=reported:status="reported_count_mismatch"
  elif missing_position or duplicates or missing or outside:status="position_anomalies"
  else:status="source_count_and_positions_consistent"
  item={"medium_position":medium.get("position",medium_index),"reported_track_count":reported,
   "observed_track_count":observed,"positions_missing":missing_position,"duplicate_positions":duplicates,
   "missing_positions_within_reported_range":missing,"positions_outside_reported_range":outside,
   "status":status,"publication_implication":"not_publishable_from_this_check_alone"}
  media_results.append(item)
  if status!="source_count_and_positions_consistent":issues.append({"medium_position":item["medium_position"],"status":status})
 known_expected=all(x["reported_track_count"] is not None for x in media_results)
 return {"media":media_results,"reported_track_count_total":sum(x["reported_track_count"] for x in media_results if x["reported_track_count"] is not None) if known_expected else None,
  "observed_track_count_total":sum(x["observed_track_count"] for x in media_results),
  "status":"no_media_records" if not media_results else ("source_count_and_positions_consistent" if not issues else ("expected_count_unknown" if not known_expected else "tracklist_anomalies")),
  "issues":issues,"publication_status":"requires_human_historical_tracklist_verification"}

def run(input_path:Path,output_path:Path):
 output_path.parent.mkdir(parents=True,exist_ok=True)
 families=editions=consistent=anomalous=unknown=0
 with input_path.open(encoding="utf-8") as src,output_path.open("w",encoding="utf-8") as dst:
  for line_no,line in enumerate(src,1):
   if not line.strip():continue
   try:family=json.loads(line)
   except json.JSONDecodeError as e:raise ValueError(f"{input_path}:{line_no}: {e}") from e
   results=[]
   for edition in family.get("editions") or []:
    result=audit_edition(edition);edition["tracklist_audit"]=result;results.append(result);editions+=1
    if result["status"]=="source_count_and_positions_consistent":consistent+=1
    elif result["status"]=="expected_count_unknown":unknown+=1
    else:anomalous+=1
   family["tracklist_audit"]={"edition_count":len(results),
    "editions_source_consistent":sum(x["status"]=="source_count_and_positions_consistent" for x in results),
    "editions_with_anomalies":sum(x["status"] not in {"source_count_and_positions_consistent","expected_count_unknown"} for x in results),
    "editions_with_unknown_expected_count":sum(x["status"]=="expected_count_unknown" for x in results),
    "editions_without_media":sum(x["status"]=="no_media_records" for x in results),
    "publication_status":"requires_human_historical_tracklist_verification"}
   dst.write(json.dumps(family,ensure_ascii=False,separators=(",",":"))+"\n");families+=1
 return {"album_families":families,"release_editions":editions,"editions_source_consistent":consistent,
  "editions_with_anomalies":anomalous,"editions_with_unknown_expected_count":unknown,"output":str(output_path),
  "policy":"reported_count_and_position_diagnostics_not_a_completeness_or_publication_claim"}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--families",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
 a=p.parse_args();print(json.dumps(run(a.families,a.output),indent=2))
if __name__=="__main__":main()
