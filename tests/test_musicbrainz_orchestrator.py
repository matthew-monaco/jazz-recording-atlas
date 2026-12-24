import subprocess,sys,unittest
from pathlib import Path

class OrchestratorCliTests(unittest.TestCase):
 def test_script_entrypoint_loads_all_pipeline_modules(self):
  root=Path(__file__).resolve().parents[1]
  result=subprocess.run([sys.executable,str(root/"scripts/run_musicbrainz_dump_ingestion.py"),"--help"],
   cwd=root,text=True,capture_output=True,check=False)
  self.assertEqual(result.returncode,0,result.stderr)
  self.assertIn("--canonical-metadata",result.stdout)
  self.assertIn("--postgres-track-csv",result.stdout)
if __name__=="__main__":unittest.main()
