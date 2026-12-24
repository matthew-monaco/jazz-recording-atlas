import csv,hashlib,json,subprocess,sys,tempfile,unittest
from types import SimpleNamespace
from pathlib import Path
from scripts.run_musicbrainz_dump_ingestion import cached_stage,stage_cache,run,verify_preflight

class OrchestratorCliTests(unittest.TestCase):
 def test_script_entrypoint_loads_all_pipeline_modules(self):
  root=Path(__file__).resolve().parents[1]
  result=subprocess.run([sys.executable,str(root/"scripts/run_musicbrainz_dump_ingestion.py"),"--help"],
   cwd=root,text=True,capture_output=True,check=False)
  self.assertEqual(result.returncode,0,result.stderr)
  self.assertIn("--canonical-metadata",result.stdout)
  self.assertIn("--postgres-track-csv",result.stdout)

 def test_unchanged_stages_are_reused_and_output_tampering_invalidates_cache(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); source=p/"source"; output=p/"derived"; cachefile=p/"cache.json"
   source.write_text("source-v1"); cache={}
   calls=[]
   def build(): calls.append(1); output.write_text(source.read_text()+"-derived"); return {"ok":True}
   _,state=cached_stage(cachefile,cache,"stage",[source],[output],build)
   self.assertEqual(state,"rebuilt")
   cache=stage_cache(cachefile)
   _,state=cached_stage(cachefile,cache,"stage",[source],[output],build)
   self.assertEqual(state,"reused"); self.assertEqual(len(calls),1)
   output.write_text("tampered")
   _,state=cached_stage(cachefile,cache,"stage",[source],[output],build)
   self.assertEqual(state,"rebuilt"); self.assertEqual(len(calls),2)
   cache=stage_cache(cachefile); source.write_text("source-v2")
   _,state=cached_stage(cachefile,cache,"stage",[source],[output],build)
   self.assertEqual(state,"rebuilt"); self.assertEqual(len(calls),3)


 def test_end_to_end_album_pipeline_resumes_and_invalidates_only_downstream_stages(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); work=p/"work"
   def csvfile(name,fields,rows):
    path=p/name
    with path.open("w",newline="") as f:
     w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    return path
   rid="11111111-1111-4111-8111-111111111111"; rg="22222222-2222-4222-8222-222222222222"
   rec="33333333-3333-4333-8333-333333333333"; canon="44444444-4444-4444-8444-444444444444"
   meta=csvfile("meta.csv",["id","artist_credit_id","artist_mbids","artist_credit_name","release_mbid","release_name","recording_mbid","recording_name","combined_lookup","score"],[])
   relmap=csvfile("relmap.csv",["release_mbid","canonical_release_mbid","release_group_mbid"],[{"release_mbid":rid,"canonical_release_mbid":rid,"release_group_mbid":rg}])
   recmap=csvfile("recmap.csv",["recording_mbid","canonical_recording_mbid","canonical_release_mbid"],[{"recording_mbid":rec,"canonical_recording_mbid":canon,"canonical_release_mbid":rid}])
   release=p/"release.jsonl"
   release.write_text(json.dumps({"id":rid,"title":"Album","release-group":{"id":rg,"title":"Album"},
    "media":[{"position":1,"track-count":1,"tracks":[{"id":"track-1","position":1,"title":"Tune","recording":{"id":rec,"title":"Tune","length":120000}}]}]})+"\n")
   workdump=p/"work.jsonl"; artistdump=p/"artist.jsonl"
   workdump.write_text(json.dumps({"id":"work-1","title":"Tune","relations":[{"type":"composer","target-type":"artist","direction":"backward","artist":{"id":"artist-1","name":"Composer"}}]})+"\n")
   artistdump.write_text(json.dumps({"id":"artist-1","name":"Composer"})+"\n")
   pgrel=csvfile("pgrel.csv",["release_mbid","title","release_group_mbid","date","country_id","status_id","barcode","track_count"],
    [{"release_mbid":rid,"title":"Album","release_group_mbid":rg,"date":"1959","track_count":1}])
   pgtrk=csvfile("pgtrk.csv",["release_mbid","medium_position","format_id","medium_title","medium_track_count","track_position","printed_track_number","track_title","track_mbid","recording_mbid","recording_title","recording_length_ms"],
    [{"release_mbid":rid,"medium_position":1,"track_position":1,"track_mbid":"track-1","recording_mbid":rec,"track_title":"Tune","recording_length_ms":120000}])
   args=SimpleNamespace(canonical_metadata=meta,canonical_release_map=relmap,canonical_recording_map=recmap,
    release_jsonl=release,entity_inputs=[("work",workdump),("artist",artistdump)],
    postgres_release_csv=pgrel,postgres_track_csv=pgtrk,work_dir=work,snapshot_label="fixture")
   source_paths={"canonical_metadata":meta,"canonical_release_map":relmap,"canonical_recording_map":recmap,
    "release_jsonl":release,"entity:work":workdump,"entity:artist":artistdump,
    "postgres_release":pgrel,"postgres_track":pgtrk}
   preflight=p/"preflight.json"
   preflight.write_text(json.dumps({"status":"ready_for_ingestion","snapshot_label":"fixture",
    "sources":[{"name":name,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()} for name,path in source_paths.items()]}))
   args.preflight_report=preflight
   self.assertEqual(verify_preflight(preflight,args)["snapshot_label"],"fixture")
   first=run(args)
   self.assertEqual(first["stages"]["canonical_index"],"rebuilt")
   self.assertEqual(first["postgresql_crosscheck"]["matched"],1)
   album=json.loads(Path(first["final_album_review_file"]).read_text().splitlines()[0])
   self.assertEqual(album["review_unit"],"album_family")
   self.assertEqual(album["edition_count"],1)
   self.assertEqual(album["editions"][0]["release_mbid"],rid)
   self.assertEqual(album["editions"][0]["tracklist_audit"]["status"],"source_count_and_positions_consistent")
   self.assertEqual(album["editions"][0]["postgresql_crosscheck"]["status"],"matched")
   second=run(args)
   self.assertTrue(all(v=="reused" for v in second["stages"].values()))
   artistdump.write_text(json.dumps({"id":"artist-1","name":"Composer Revised"})+"\n")
   args.preflight_report=None\n   third=run(args)
   self.assertEqual(third["stages"]["canonical_index"],"reused")
   self.assertEqual(third["stages"]["entity_graph"],"rebuilt")
   self.assertEqual(third["stages"]["release_bundles"],"reused")
   self.assertEqual(third["stages"]["album_enrichment"],"rebuilt")
   self.assertEqual(third["stages"]["postgresql_stage"],"reused")
   self.assertEqual(third["stages"]["postgresql_parity_audit"],"reused")
   self.assertEqual(third["stages"]["album_families"],"reused")

if __name__=="__main__":unittest.main()
