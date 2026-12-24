#!/usr/bin/env python3
"""Preflight MusicBrainz dump inputs before expensive ingestion begins."""
from __future__ import annotations
import argparse,csv,gzip,hashlib,json,shutil,subprocess
from pathlib import Path

CANONICAL={
 "canonical_metadata":{"id","artist_credit_id","artist_mbids","artist_credit_name","release_mbid","release_name","recording_mbid","recording_name","combined_lookup","score"},
 "canonical_release_map":{"release_mbid","canonical_release_mbid","release_group_mbid"},
 "canonical_recording_map":{"recording_mbid","canonical_recording_mbid","canonical_release_mbid"},
}
POSTGRES={
 "postgres_release":{"release_mbid","title","release_group_mbid","date","track_count"},
 "postgres_track":{"release_mbid","medium_position","track_position","track_title","track_mbid","recording_mbid","recording_title","recording_length_ms"},
}
REQUIRED_ENTITY_TYPES={"release-group","work","artist","recording","instrument"}

def digest(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()

def open_text(path):
 suffix="".join(path.suffixes[-2:]) if path.name.endswith((".jsonl.xz",".jsonl.zst",".jsonl.gz")) else path.suffix
 if suffix.endswith(".xz"):
  if not shutil.which("xz"):raise RuntimeError("xz executable required")
  p=subprocess.Popen(["xz","-dc",str(path)],stdout=subprocess.PIPE)
  import io
  return io.TextIOWrapper(p.stdout,encoding="utf-8"),p
 if suffix.endswith(".zst"):
  if not shutil.which("zstd"):raise RuntimeError("zstd executable required")
  p=subprocess.Popen(["zstd","-dc",str(path)],stdout=subprocess.PIPE)
  import io
  return io.TextIOWrapper(p.stdout,encoding="utf-8"),p
 if suffix.endswith(".gz"):return gzip.open(path,"rt",encoding="utf-8"),None
 return path.open(encoding="utf-8"),None

def check_jsonl(path,sample_records):
 stream,proc=open_text(path);count=0;sampled=0
 try:
  for line_no,line in enumerate(stream,1):
   if not line.strip():continue
   count+=1
   if sampled<sample_records:
    try:value=json.loads(line)
    except json.JSONDecodeError as e:raise ValueError(f"{path}:{line_no}: invalid JSON: {e}") from e
    if not isinstance(value,dict):raise ValueError(f"{path}:{line_no}: expected JSON object")
    if not value.get("id"):raise ValueError(f"{path}:{line_no}: missing entity id")
    sampled+=1
 finally:
  stream.close()
  if proc:
   code=proc.wait()
   if code:raise RuntimeError(f"decompression failed for {path}: exit {code}")
 return count,sampled

def check_csv(path,required):
 with path.open(encoding="utf-8-sig",newline="") as f:
  reader=csv.DictReader(f)
  headers=set(reader.fieldnames or [])
  missing=sorted(required-headers)
  if missing:raise ValueError(f"{path}: missing required CSV columns: {missing}")
  rows=0
  for _ in reader:rows+=1
 return rows,sorted(headers)

def validate(args):
 sources=[]
 csv_inputs=[
  ("canonical_metadata",args.canonical_metadata,CANONICAL["canonical_metadata"]),
  ("canonical_release_map",args.canonical_release_map,CANONICAL["canonical_release_map"]),
  ("canonical_recording_map",args.canonical_recording_map,CANONICAL["canonical_recording_map"]),
 ]
 for name,path,required in csv_inputs:
  rows,headers=check_csv(path,required)
  sources.append({"name":name,"path":str(path),"bytes":path.stat().st_size,"sha256":digest(path),"rows":rows,"headers":headers})
 release_count,sample=check_jsonl(args.release_jsonl,args.sample_records)
 sources.append({"name":"release_jsonl","path":str(args.release_jsonl),"bytes":args.release_jsonl.stat().st_size,"sha256":digest(args.release_jsonl),"records":release_count,"json_records_validated":sample})
 seen=set()
 for kind,path in args.entity_inputs:
  if kind in seen:raise ValueError(f"duplicate entity input type: {kind}")
  seen.add(kind);count,sample=check_jsonl(path,args.sample_records)
  sources.append({"name":"entity:"+kind,"path":str(path),"bytes":path.stat().st_size,"sha256":digest(path),"records":count,"json_records_validated":sample})
 missing=sorted(REQUIRED_ENTITY_TYPES-seen)
 if missing:raise ValueError(f"missing required entity dumps: {missing}")
 if (args.postgres_release_csv is None)!=(args.postgres_track_csv is None):
  raise ValueError("both PostgreSQL export CSVs must be provided together")
 postgres_rows=None
 if args.postgres_release_csv:
  pr,ph=check_csv(args.postgres_release_csv,POSTGRES["postgres_release"])
  tr,th=check_csv(args.postgres_track_csv,POSTGRES["postgres_track"])
  sources.extend([
   {"name":"postgres_release","path":str(args.postgres_release_csv),"bytes":args.postgres_release_csv.stat().st_size,"sha256":digest(args.postgres_release_csv),"rows":pr,"headers":ph},
   {"name":"postgres_track","path":str(args.postgres_track_csv),"bytes":args.postgres_track_csv.stat().st_size,"sha256":digest(args.postgres_track_csv),"rows":tr,"headers":th},
  ])
  postgres_rows={"releases":pr,"tracks":tr}
 if release_count==0:raise ValueError("release dump contains no records")
 for item in sources:
  if item["bytes"]==0:raise ValueError(f"empty input file: {item['path']}")
 if getattr(args,"expected_lockfile",None):
  expected=json.loads(args.expected_lockfile.read_text(encoding="utf-8"))
  expected_map={x["name"]:x["sha256"] for x in expected.get("sources",[])}
  actual_map={x["name"]:x["sha256"] for x in sources}
  if expected_map!=actual_map:
   missing=sorted(set(expected_map)-set(actual_map));extra=sorted(set(actual_map)-set(expected_map))
   changed=sorted(k for k in set(expected_map)&set(actual_map) if expected_map[k]!=actual_map[k])
   raise ValueError(f"input lockfile mismatch; missing={missing}, extra={extra}, changed={changed}")
 report={"status":"ready_for_ingestion","snapshot_label":args.snapshot_label,"sources":sources,
  "entity_types":sorted(seen),"postgresql_export_rows":postgres_rows,
  "checks":{"required_entity_dumps_present":True,"release_dump_nonempty":True,"compressed_streams_read_to_eof":True,
   "csv_headers_validated":True,"sha256_recorded":True,
   "json_validation":"first N non-empty records per JSONL source; all compressed streams consumed to EOF"},
  "limitations":["Preflight cannot prove that separate files came from the same upstream snapshot unless their provenance is independently supplied.",
   "Sampled JSON validation is not a full semantic validation of every entity record.",
   "Presence of a PostgreSQL export does not prove that its source database import was complete."]}
 if args.report:
  args.report.parent.mkdir(parents=True,exist_ok=True)
  args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 return report

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--canonical-metadata",type=Path,required=True);p.add_argument("--canonical-release-map",type=Path,required=True)
 p.add_argument("--canonical-recording-map",type=Path,required=True);p.add_argument("--release-jsonl",type=Path,required=True)
 p.add_argument("--entity-input",action="append",required=True,metavar="TYPE=PATH")
 p.add_argument("--postgres-release-csv",type=Path);p.add_argument("--postgres-track-csv",type=Path)
 p.add_argument("--snapshot-label",default=None);p.add_argument("--sample-records",type=int,default=100)
 p.add_argument("--report",type=Path);p.add_argument("--expected-lockfile",type=Path,
  help="Previously generated preflight report; all source names and SHA-256 values must match")
 a=p.parse_args()
 if a.sample_records<1:p.error("--sample-records must be at least 1")
 a.entity_inputs=[]
 for value in a.entity_input:
  if "=" not in value:p.error("--entity-input must be TYPE=PATH")
  kind,path=value.split("=",1);a.entity_inputs.append((kind,Path(path)))
 print(json.dumps(validate(a),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
