import json,sqlite3,tempfile,unittest
from pathlib import Path
from scripts.ingest_musicbrainz_entity_dumps import ingest

class EntityDumpTests(unittest.TestCase):
 def test_work_and_artist_relationships_are_preserved_as_assertions(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); work=p/"work.jsonl"; artist=p/"artist.jsonl"
   work.write_text(json.dumps({"id":"work-1","title":"Tune","relations":[{"type":"composer","target-type":"artist","direction":"backward","artist":{"id":"artist-1","name":"Composer"},"attributes":[]} ]})+"\n")
   artist.write_text(json.dumps({"id":"artist-1","name":"Composer","relations":[{"type":"instrument","target-type":"instrument","direction":"forward","instrument":{"id":"inst-1","name":"Piano"},"attributes":[]} ]})+"\n")
   db=p/"stage.sqlite"; result=ingest([("work",work),("artist",artist)],db,batch_size=1)
   self.assertEqual(result["entity_count"],2); self.assertEqual(result["relationship_count"],2)
   con=sqlite3.connect(db)
   row=con.execute("select relationship_type,target_type,target_mbid,direction from mb_relationship where source_type='work'").fetchone()
   self.assertEqual(row,("composer","artist","artist-1","backward"))
   con.close()

 def test_new_snapshot_replaces_old_entities_instead_of_accumulating_stale_rows(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); first=p/"first.jsonl"; second=p/"second.jsonl"; db=p/"stage.sqlite"
   first.write_text(json.dumps({"id":"artist-old","name":"Old"})+"\\n")
   second.write_text(json.dumps({"id":"artist-new","name":"New"})+"\\n")
   ingest([("artist",first)],db)
   ingest([("artist",second)],db)
   con=sqlite3.connect(db)
   ids=[r[0] for r in con.execute("select mbid from mb_entity order by mbid")]
   con.close()
   self.assertEqual(ids,["artist-new"])
\nif __name__=="__main__":unittest.main()
