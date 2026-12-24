#!/usr/bin/env python3
"""Orchestrate a resumable, snapshot-aware MusicBrainz album ingestion pipeline."""
from __future__ import annotations
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.build_musicbrainz_canonical_index import build as build_canonical
from scripts.ingest_musicbrainz_entity_dumps import ingest as ingest_entities
from scripts.ingest_musicbrainz_release_dumps import ingest as ingest_releases
from scripts.enrich_musicbrainz_album_bundles import run as enrich_albums
from scripts.ingest_musicbrainz_postgres_exports import ingest as ingest_postgres
from scripts.audit_musicbrainz_postgres_parity import run as audit_postgres
from scripts.build_musicbrainz_album_families import build as build_album_families
from scripts.audit_musicbrainz_album_tracklists import run as audit_tracklists

def sha(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()

def stage_cache(path):
 try:return json.loads(path.read_text(encoding="utf-8"))
 except (FileNotFoundError,json.JSONDecodeError):return {}

def cached_stage(cache_path,cache,name,inputs,outputs,operation,parameters=None,implementation_files=None):
 fingerprints=[{"path":str(p),"sha256":sha(p)} for p in inputs]
 implementation=[{"path":str(p),"sha256":sha(p)} for p in (implementation_files or [])]
 parameters=parameters or {}
 prior=cache.get(name,{})
 if prior.get("inputs")==fingerprints and prior.get("parameters")==parameters and prior.get("implementation")==implementation and len(outputs)==len(prior.get("outputs",[])):
  valid=True
  for output,record in zip(outputs,prior["outputs"]):
   if not output.is_file() or str(output)!=record.get("path") or sha(output)!=record.get("sha256"):
    valid=False;break
  if valid:return prior["result"],"reused"
 result=operation()
 missing=[str(p) for p in outputs if not p.is_file()]
 if missing:raise RuntimeError(f"{name} did not produce expected outputs: {missing}")
 cache[name]={"inputs":fingerprints,"parameters":parameters,"implementation":implementation,"outputs":[{"path":str(p),"sha256":sha(p)} for p in outputs],"result":result}
 cache_path.write_text(json.dumps(cache,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 return result,"rebuilt"

def verify_preflight(report_path,args):
 report=json.loads(report_path.read_text(encoding="utf-8"))
 if report.get("status")!="ready_for_ingestion":raise ValueError("preflight report is not marked ready_for_ingestion")
 actual={
  "canonical_metadata":args.canonical_metadata,"canonical_release_map":args.canonical_release_map,
  "canonical_recording_map":args.canonical_recording_map,"release_jsonl":args.release_jsonl,
  **{"entity:"+kind:path for kind,path in args.entity_inputs}}
 if args.postgres_release_csv and args.postgres_track_csv:
  actual["postgres_release"]=args.postgres_release_csv;actual["postgres_track"]=args.postgres_track_csv
 expected={x["name"]:x for x in report.get("sources",[])}
 if set(actual)!=set(expected):
  raise ValueError(f"preflight source set mismatch; missing={sorted(set(expected)-set(actual))}, extra={sorted(set(actual)-set(expected))}")
 changed=[name for name,path in actual.items() if expected[name].get("sha256")!=sha(path)]
 if changed:raise ValueError(f"preflight SHA-256 mismatch for sources: {sorted(changed)}")
 if getattr(args,"snapshot_label",None) and report.get("snapshot_label")!=args.snapshot_label:
  raise ValueError("orchestrator snapshot label does not match preflight report")
 return {"path":str(report_path),"sha256":sha(report_path),"snapshot_label":report.get("snapshot_label")}

def run(args):
 preflight_path=getattr(args,"preflight_report",None)\n preflight=verify_preflight(preflight_path,args) if preflight_path else None
 work=args.work_dir;work.mkdir(parents=True,exist_ok=True)
 cache_path=work/"stage-cache.json";cache=stage_cache(cache_path)
 canonical_db=work/"canonical.sqlite";entity_db=work/"entities.sqlite";pgdb=work/"postgres.sqlite"
 release_bundles=work/"release-bundles.jsonl";enriched=work/"album-review-enriched.jsonl"
 audited=work/"album-review-postgres-audited.jsonl"
 family_file=work/"album-families-review.jsonl";family_index=work/"album-families.sqlite"
 tracklist_file=work/"album-families-tracklist-audited.jsonl"
 canonical,canonical_state=cached_stage(cache_path,cache,"canonical-index",
  [args.canonical_metadata,args.canonical_release_map,args.canonical_recording_map],[canonical_db],
  lambda:build_canonical(args.canonical_metadata,args.canonical_release_map,args.canonical_recording_map,canonical_db),
  implementation_files=[ROOT/"scripts/build_musicbrainz_canonical_index.py"])
 entities,entity_state=cached_stage(cache_path,cache,"entity-graph",
  [p for _,p in args.entity_inputs],[entity_db],lambda:ingest_entities(args.entity_inputs,entity_db),parameters={"entity_types":[kind for kind,_ in args.entity_inputs]},
  implementation_files=[ROOT/"scripts/ingest_musicbrainz_entity_dumps.py"])
 releases,release_state=cached_stage(cache_path,cache,"release-bundles",
  [args.release_jsonl,canonical_db],[release_bundles],
  lambda:ingest_releases(args.release_jsonl,None,None,release_bundles,canonical_index=canonical_db),
  implementation_files=[ROOT/"scripts/ingest_musicbrainz_release_dumps.py"])
 enrichment,enrichment_state=cached_stage(cache_path,cache,"album-enrichment",
  [release_bundles,entity_db,canonical_db],[enriched],
  lambda:enrich_albums(release_bundles,entity_db,enriched,canonical_db),
  implementation_files=[ROOT/"scripts/enrich_musicbrainz_album_bundles.py"])
 manifest={"pipeline":"musicbrainz-three-source-album-ingestion","snapshot_cache_version":1,\n  "snapshot_label":getattr(args,"snapshot_label",None) or (preflight or {}).get("snapshot_label"),"preflight_report":preflight,
  "stages":{"canonical_index":canonical_state,"entity_graph":entity_state,"release_bundles":release_state,"album_enrichment":enrichment_state},
  "canonical":canonical,"entities":entities,"releases":releases,"enrichment":enrichment,
  "inputs":{"canonical_metadata":{"path":str(args.canonical_metadata),"sha256":sha(args.canonical_metadata)},
   "canonical_release_map":{"path":str(args.canonical_release_map),"sha256":sha(args.canonical_release_map)},
   "canonical_recording_map":{"path":str(args.canonical_recording_map),"sha256":sha(args.canonical_recording_map)},
   "release_jsonl":{"path":str(args.release_jsonl),"sha256":sha(args.release_jsonl)},
   "entity_dumps":[{"type":kind,"path":str(path),"sha256":sha(path)} for kind,path in args.entity_inputs]}}
 if args.postgres_release_csv and args.postgres_track_csv:
  postgres,postgres_state=cached_stage(cache_path,cache,"postgresql-stage",
   [args.postgres_release_csv,args.postgres_track_csv],[pgdb],
   lambda:ingest_postgres(args.postgres_release_csv,args.postgres_track_csv,pgdb),
   implementation_files=[ROOT/"scripts/ingest_musicbrainz_postgres_exports.py"])
  audit,audit_state=cached_stage(cache_path,cache,"postgresql-parity-audit",
   [enriched,pgdb],[audited],lambda:audit_postgres(enriched,pgdb,audited),
   implementation_files=[ROOT/"scripts/audit_musicbrainz_postgres_parity.py"])
  manifest["postgresql"]=postgres;manifest["postgresql_audit"]=audit
  manifest["stages"]["postgresql_stage"]=postgres_state;manifest["stages"]["postgresql_parity_audit"]=audit_state
  family_input=audited
 elif args.postgres_release_csv or args.postgres_track_csv:raise ValueError("provide both --postgres-release-csv and --postgres-track-csv")
 else:family_input=enriched
 families,family_state=cached_stage(cache_path,cache,"album-families",[family_input],[family_file,family_index],
  lambda:build_album_families(family_input,family_file,family_index),
  implementation_files=[ROOT/"scripts/build_musicbrainz_album_families.py"])
 manifest["album_families"]=families;manifest["stages"]["album_families"]=family_state
 tracklist_audit,tracklist_state=cached_stage(cache_path,cache,"tracklist-audit",[family_file],[tracklist_file],
  lambda:audit_tracklists(family_file,tracklist_file),
  implementation_files=[ROOT/"scripts/audit_musicbrainz_album_tracklists.py"])
 manifest["tracklist_audit"]=tracklist_audit;manifest["stages"]["tracklist_audit"]=tracklist_state
 manifest["release_level_review_file"]=str(family_input)
 manifest["final_album_review_file"]=str(tracklist_file)
 manifest_path=work/"ingestion-manifest.json"
 manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 return {"manifest":str(manifest_path),"final_album_review_file":manifest["final_album_review_file"],
  "release_count":releases["release_entities_processed"],"entity_count":entities["entity_count"],
  "canonical_recording_map_count":canonical["rows_loaded"]["recording_redirects"],"stages":manifest["stages"],
  "postgresql_crosscheck":manifest.get("postgresql_audit")}

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--canonical-metadata",type=Path,required=True);p.add_argument("--canonical-release-map",type=Path,required=True)
 p.add_argument("--canonical-recording-map",type=Path,required=True);p.add_argument("--release-jsonl",type=Path,required=True)
 p.add_argument("--entity-input",action="append",required=True,metavar="TYPE=PATH")
 p.add_argument("--postgres-release-csv",type=Path);p.add_argument("--postgres-track-csv",type=Path);p.add_argument("--work-dir",type=Path,required=True)\n p.add_argument("--snapshot-label");p.add_argument("--preflight-report",type=Path,help="Require exact source files and SHA-256 hashes from a ready preflight report")
 a=p.parse_args();inputs=[]
 for item in a.entity_input:
  if "=" not in item:p.error("--entity-input must be TYPE=PATH")
  kind,path=item.split("=",1);inputs.append((kind,Path(path)))
 a.entity_inputs=inputs;print(json.dumps(run(a),indent=2))
if __name__=="__main__":main()
