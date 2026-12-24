import csv,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from scripts.validate_musicbrainz_dump_inputs import validate

class PreflightTests(unittest.TestCase):
 def test_validates_required_sources_hashes_and_entity_set(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   def write_csv(name,headers,rows):
    path=p/name
    with path.open("w",newline="") as f:
     w=csv.DictWriter(f,fieldnames=headers);w.writeheader();w.writerows(rows)
    return path
   meta=write_csv("meta.csv",["id","artist_credit_id","artist_mbids","artist_credit_name","release_mbid","release_name","recording_mbid","recording_name","combined_lookup","score"],[])
   relmap=write_csv("rel.csv",["release_mbid","canonical_release_mbid","release_group_mbid"],[])
   recmap=write_csv("rec.csv",["recording_mbid","canonical_recording_mbid","canonical_release_mbid"],[])
   release=p/"release.jsonl";release.write_text(json.dumps({"id":"release-1"})+"\n")
   entities=[]
   for kind in ["release-group","work","artist","recording","instrument"]:
    path=p/(kind+".jsonl");path.write_text(json.dumps({"id":kind+"-1"})+"\n");entities.append((kind,path))
   args=SimpleNamespace(canonical_metadata=meta,canonical_release_map=relmap,canonical_recording_map=recmap,
    release_jsonl=release,entity_inputs=entities,postgres_release_csv=None,postgres_track_csv=None,
    snapshot_label="fixture",sample_records=1,report=p/"preflight.json")
   report=validate(args)
   self.assertEqual(report["status"],"ready_for_ingestion")
   self.assertEqual(len(report["sources"]),9)
   self.assertTrue(args.report.exists())
   self.assertEqual(len(report["sources"][0]["sha256"]),64)
   args.expected_lockfile=args.report
   self.assertEqual(validate(args)["status"],"ready_for_ingestion")
   with meta.open("a") as stream:stream.write("\n")
   with self.assertRaisesRegex(ValueError,"input lockfile mismatch"):validate(args)
 def test_rejects_missing_required_entity_dump(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   def csvfile(name,headers):
    path=p/name
    with path.open("w") as f:f.write(",".join(headers)+"\n")
    return path
   meta=csvfile("m",sorted(__import__("scripts.validate_musicbrainz_dump_inputs",fromlist=["CANONICAL"]).CANONICAL["canonical_metadata"]))
   rel=csvfile("r",sorted(__import__("scripts.validate_musicbrainz_dump_inputs",fromlist=["CANONICAL"]).CANONICAL["canonical_release_map"]))
   rec=csvfile("c",sorted(__import__("scripts.validate_musicbrainz_dump_inputs",fromlist=["CANONICAL"]).CANONICAL["canonical_recording_map"]))
   release=p/"release.jsonl";release.write_text(json.dumps({"id":"r"})+"\n")
   args=SimpleNamespace(canonical_metadata=meta,canonical_release_map=rel,canonical_recording_map=rec,
    release_jsonl=release,entity_inputs=[("artist",release)],postgres_release_csv=None,postgres_track_csv=None,
    snapshot_label=None,sample_records=1,report=None)
   with self.assertRaisesRegex(ValueError,"missing required entity dumps"):validate(args)
if __name__=="__main__":unittest.main()
