import json,sqlite3,tempfile,unittest
from pathlib import Path
from scripts.ingest_musicbrainz_entity_dumps import ingest
from scripts.enrich_musicbrainz_album_bundles import run

class AlbumEnrichmentTests(unittest.TestCase):
 def test_work_and_personnel_links_attach_to_album_tracks_not_global_roster(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); rec="rec-1"; work="work-1"; artist="artist-1"
   release=p/"release.jsonl"; release.write_text(json.dumps({"review_unit":"album","release_mbid":"rel-1","release_group_mbid":"rg-1",
    "media":[{"position":1,"tracks":[{"recording_mbid":rec,"title":"Tune"}]}]})+"\n")
   workfile=p/"work.jsonl"; workfile.write_text(json.dumps({"id":work,"title":"Tune","relations":[
    {"type":"composer","target-type":"artist","direction":"backward","artist":{"id":artist,"name":"Composer"}},
    {"type":"performance","target-type":"recording","direction":"forward","recording":{"id":rec,"title":"Tune"}}]})+"\n")
   artistfile=p/"artist.jsonl"; artistfile.write_text(json.dumps({"id":artist,"name":"Composer","relations":[
    {"type":"composer","target-type":"work","direction":"forward","work":{"id":work,"title":"Tune"}},
    {"type":"instrument","target-type":"instrument","direction":"forward","instrument":{"id":"piano","name":"Piano"}}]})+"\n")
   db=p/"entities.sqlite"; ingest([("work",workfile),("artist",artistfile)],db)
   out=p/"enriched.jsonl"; stats=run(release,db,out)
   album=json.loads(out.read_text().splitlines()[0]); track=album["media"][0]["tracks"][0]
   self.assertEqual(stats["albums_enriched"],1); self.assertEqual(len(track["work_candidates"]),1)
   self.assertEqual(track["work_candidates"][0]["work_mbid"],work)
   self.assertEqual(len(track["recording_personnel_relationship_claims"]),1)
   self.assertEqual(track["recording_personnel_relationship_claims"][0]["target_mbid"],"performer-1")
   self.assertEqual(track["recording_personnel_relationship_claims"][0]["source"],"embedded_release_dump_recording")
   self.assertEqual(track["personnel_relationship_status"],"direct_recording_relationships_found")
if __name__=="__main__":unittest.main()
