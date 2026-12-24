import csv,sqlite3,tempfile,unittest
from pathlib import Path
from scripts.build_musicbrainz_canonical_index import build

class CanonicalIndexTests(unittest.TestCase):
 def test_streams_metadata_and_keeps_release_recording_redirects_separate(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   def write(name,fields,rows):
    path=p/name
    with path.open("w",newline="",encoding="utf-8") as f:
     w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    return path
   meta=write("metadata.csv",["id","artist_credit_id","artist_mbids","artist_credit_name","release_mbid","release_name","recording_mbid","recording_name","combined_lookup","score"],[
    {"id":"1","artist_credit_name":"Miles Davis","release_mbid":"r1","release_name":"Kind of Blue","recording_mbid":"t1","recording_name":"So What","combined_lookup":"miles davis so what","score":"99"}])
   rel=write("rel.csv",["release_mbid","canonical_release_mbid","release_group_mbid"],[{"release_mbid":"r2","canonical_release_mbid":"r1","release_group_mbid":"g1"}])
   rec=write("rec.csv",["recording_mbid","canonical_recording_mbid","canonical_release_mbid"],[{"recording_mbid":"t2","canonical_recording_mbid":"t1","canonical_release_mbid":"r1"}])
   db=p/"index.sqlite"; result=build(meta,rel,rec,db,batch_size=1)
   self.assertEqual(result["rows_loaded"]["metadata"],1)
   con=sqlite3.connect(db)
   self.assertEqual(con.execute("select canonical_release_mbid from canonical_release_redirect where release_mbid='r2'").fetchone()[0],"r1")
   self.assertEqual(con.execute("select canonical_recording_mbid from canonical_recording_redirect where recording_mbid='t2'").fetchone()[0],"t1")
   self.assertEqual(con.execute("select release_name from canonical_metadata where recording_mbid='t1'").fetchone()[0],"Kind of Blue")
   con.close()
if __name__=="__main__":unittest.main()
