import json,tempfile,unittest
from pathlib import Path
from scripts.build_musicbrainz_album_families import build

class AlbumFamilyTests(unittest.TestCase):
 def test_groups_only_exact_release_group_ids_and_keeps_editions_nested(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);src=p/"albums.jsonl";out=p/"families.jsonl"
   rows=[
    {"release_mbid":"r1","release_group_mbid":"g1","title":"Album","release_artist_credit":"Artist","edition_date":"1959","media":[{"tracks":[{"title":"A"}]}]},
    {"release_mbid":"r2","release_group_mbid":"g1","title":"Album Deluxe","release_artist_credit":"Artist","edition_date":"2002","media":[{"tracks":[{"title":"A"},{"title":"Bonus"}]}]},
    {"release_mbid":"r3","release_group_mbid":"g2","title":"Album","release_artist_credit":"Artist","edition_date":"1960","media":[]},
    {"release_mbid":"r4","title":"Unlinked Album","release_artist_credit":"Artist","edition_date":None,"media":[]}
   ]
   src.write_text("".join(json.dumps(x)+"\\n" for x in rows))
   stats=build(src,out)
   families=[json.loads(x) for x in out.read_text().splitlines()]
   self.assertEqual(stats["release_editions_grouped"],4);self.assertEqual(stats["album_families"],3)
   first=next(x for x in families if x["release_group_mbid"]=="g1")
   self.assertEqual([x["release_mbid"] for x in first["editions"]],["r1","r2"])
   self.assertEqual(len(first["editions"][1]["media"][0]["tracks"]),2)
   self.assertEqual(first["canonical_representative_candidate_status"],"not_available")
   self.assertEqual(next(x for x in families if x["release_group_mbid"]=="g2")["edition_count"],1)
   self.assertEqual(next(x for x in families if x["release_group_mbid"] is None)["editions"][0]["release_mbid"],"r4")
if __name__=="__main__":unittest.main()
