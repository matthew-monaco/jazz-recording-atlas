#!/usr/bin/env python3
"""Orchestrate the three-source MusicBrainz dump pipeline into album review bundles."""
from __future__ import annotations
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.build_musicbrainz_canonical_index import build as build_canonical
from scripts.ingest_musicbrainz_entity_dumps import ingest as ingest_entities
from scripts.ingest_musicbrainz_release_dumps import ingest as ingest_releases
from scripts.enrich_musicbrainz_album_bundles import run as enrich_albums
from scripts.ingest_musicbrainz_postgres_exports import ingest as ingest_postgres
from scripts.audit_musicbrainz_postgres_parity import run as audit_postgres

def sha(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()

def run(args):
 work=args.work_dir;work.mkdir(parents=True,exist_ok=True)
 canonical_db=work/"canonical.sqlite";entity_db=work/"entities.sqlite"
 release_bundles=work/"release-bundles.jsonl";enriched=work/"album-review-enriched.jsonl"
 canonical=build_canonical(args.canonical_metadata,args.canonical_release_map,args.canonical_recording_map,canonical_db)
 entities=ingest_entities(args.entity_inputs,entity_db)
 releases=ingest_releases(args.release_jsonl,None,None,release_bundles,canonical_index=canonical_db)
 enrichment=enrich_albums(release_bundles,entity_db,enriched,canonical_db)
 manifest={"pipeline":"musicbrainz-three-source-album-ingestion","canonical":canonical,"entities":entities,
           "releases":releases,"enrichment":enrichment,"inputs":{
             "canonical_metadata":{"path":str(args.canonical_metadata),"sha256":sha(args.canonical_metadata)},
             "canonical_release_map":{"path":str(args.canonical_release_map),"sha256":sha(args.canonical_release_map)},
             "canonical_recording_map":{"path":str(args.canonical_recording_map),"sha256":sha(args.canonical_recording_map)},
             "release_jsonl":{"path":str(args.release_jsonl),"sha256":sha(args.release_jsonl)},
             "entity_dumps":[{"type":kind,"path":str(path),"sha256":sha(path)} for kind,path in args.entity_inputs]}}
 if args.postgres_release_csv and args.postgres_track_csv:
  pgdb=work/"postgres.sqlite";pgout=work/"album-review-postgres-audited.jsonl"
  manifest["postgresql"]=ingest_postgres(args.postgres_release_csv,args.postgres_track_csv,pgdb)
  manifest["postgresql_audit"]=audit_postgres(enriched,pgdb,pgout)
  manifest["final_album_review_file"]=str(pgout)
 elif args.postgres_release_csv or args.postgres_track_csv:
  raise ValueError("provide both --postgres-release-csv and --postgres-track-csv")
 else:manifest["final_album_review_file"]=str(enriched)
 manifest_path=work/"ingestion-manifest.json"
 manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 return {"manifest":str(manifest_path),"final_album_review_file":manifest["final_album_review_file"],
         "release_count":releases["release_entities_processed"],"entity_count":entities["entity_count"],
         "canonical_recording_map_count":canonical["rows_loaded"]["recording_redirects"],
         "postgresql_crosscheck":manifest.get("postgresql_audit")}

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--canonical-metadata",type=Path,required=True)
 p.add_argument("--canonical-release-map",type=Path,required=True)
 p.add_argument("--canonical-recording-map",type=Path,required=True)
 p.add_argument("--release-jsonl",type=Path,required=True)
 p.add_argument("--entity-input",action="append",required=True,metavar="TYPE=PATH")
 p.add_argument("--postgres-release-csv",type=Path);p.add_argument("--postgres-track-csv",type=Path)
 p.add_argument("--work-dir",type=Path,required=True)
 a=p.parse_args();inputs=[]
 for item in a.entity_input:
  if "=" not in item:p.error("--entity-input must be TYPE=PATH")
  kind,path=item.split("=",1);inputs.append((kind,Path(path)))
 a.entity_inputs=inputs
 print(json.dumps(run(a),indent=2))
if __name__=="__main__":main()
