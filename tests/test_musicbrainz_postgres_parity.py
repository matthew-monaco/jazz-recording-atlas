import csv,json,sqlite3,tempfile,unittest
from pathlib import Path
from scripts.ingest_musicbrainz_postgres_exports import ingest
from scripts.audit_musicbrainz_postgres_parity import run

class PostgresParityTests(unittest.TestCase):
 def test_release_and_track_exports_are_independent_album_crosschecks(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   def write(name,fields,rows):
    path=p/name
    with path.open("w",newline="") as f:
     w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    return path
   rel=write("rel.csv",["release_mbid","title","release_group_mbid","date","country_id","status_id","barcode","track_count"],[
    {"release_mbid":"r1","title":"Album","release_group_mbid":"g1","date":"1959","track_count":"1"}])
   trk=write("trk.csv",["release_mbid","release_group_mbid","medium_position","format_id","medium_title","medium_track_count","track_position","printed_track_number","track_title","track_mbid","recording_mbid","recording_title","recording_length_ms"],[
    {"release_mbid":"r1","release_group_mbid":"g1","medium_position":"1","track_position":"1","track_mbid":"t1","recording_mbid":"rec1","track_title":"Tune","recording_length_ms":"120000"}])
   db=p/"pg.sqlite";ingest(rel,trk,db)
   album={"release_mbid":"r1","release_group_mbid":"g1","title":"Album","edition_date":"1959","media":[{"position":1,"tracks":[
    {"position":1,"track_mbid":"t1","recording_mbid":"rec1","title":"Tune","recording_length_ms":120000}]}]}
   src=p/"albums.jsonl";src.write_text(json.dumps(album)+"\n");out=p/"out.jsonl"
   result=run(src,db,out);self.assertEqual(result["matched"],1)
   enriched=json.loads(out.read_text().splitlines()[0]);self.assertEqual(enriched["postgresql_crosscheck"]["status"],"matched")
if __name__=="__main__":unittest.main()
