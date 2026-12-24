import subprocess,sys,tempfile,unittest
from pathlib import Path\nfrom scripts.run_musicbrainz_dump_ingestion import cached_stage,stage_cache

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
\nif __name__=="__main__":unittest.main()
