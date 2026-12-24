import csv, json, sqlite3, tempfile, unittest
from pathlib import Path
from scripts.ingest_musicbrainz_release_dumps import ingest
from scripts.build_musicbrainz_canonical_index import build

class MusicBrainzDumpTests(unittest.TestCase):
    def test_album_bundle_keeps_original_ids_and_canonical_suggestions_separate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); rid="11111111-1111-4111-8111-111111111111"; rg="22222222-2222-4222-8222-222222222222"
            rec="33333333-3333-4333-8333-333333333333"; canon="44444444-4444-4444-8444-444444444444"
            (p/"releases").write_text(json.dumps({"id":rid,"title":"Album","release-group":{"id":rg},
              "artist-credit":[{"name":"Artist"}],"media":[{"position":1,"track-count":1,"tracks":[
              {"id":"track-id","position":1,"number":"1","title":"Tune","recording":{"id":rec,"length":123000}}]}]})+"\n")
            with (p/"cr.csv").open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=["release_mbid","canonical_release_mbid","release_group_mbid"]); w.writeheader()
                w.writerow({"release_mbid":rid,"canonical_release_mbid":rid,"release_group_mbid":rg})
            with (p/"ct.csv").open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=["recording_mbid","canonical_recording_mbid","canonical_release_mbid"]); w.writeheader()
                w.writerow({"recording_mbid":rec,"canonical_recording_mbid":canon,"canonical_release_mbid":rid})
            out=p/"out.jsonl"; summary=ingest(p/"releases",p/"cr.csv",p/"ct.csv",out)
            album=json.loads(out.read_text().splitlines()[0])
            self.assertEqual(summary["release_entities_processed"],1)
            self.assertEqual(album["review_unit"],"album"); self.assertEqual(album["release_group_mbid"],rg)
            track=album["media"][0]["tracks"][0]
            self.assertEqual(track["recording_mbid"],rec); self.assertEqual(track["canonical_recording_mbid_candidate"],canon)
            self.assertEqual(album["tracklist_status"],"candidate"); self.assertEqual(album["expected_track_count"],1)
            self.assertEqual(album["canonicalization_policy"],"suggestion_only_no_automatic_merges")

    def test_ingestion_uses_disk_backed_canonical_index(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); rid="11111111-1111-4111-8111-111111111111"; rg="22222222-2222-4222-8222-222222222222"
            rec="33333333-3333-4333-8333-333333333333"; canon="44444444-4444-4444-8444-444444444444"
            (p/"release.jsonl").write_text(json.dumps({"id":rid,"title":"Album","release-group":{"id":rg},
              "media":[{"position":1,"track-count":1,"tracks":[{"id":"trk","position":1,"number":"1","title":"Tune",
              "recording":{"id":rec,"length":100000}}]}]})+"\\n")
            def write(name,fields,rows):
                path=p/name
                with path.open("w",newline="") as f:
                    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
                return path
            meta=write("meta.csv",["id","artist_credit_id","artist_mbids","artist_credit_name","release_mbid","release_name","recording_mbid","recording_name","combined_lookup","score"],[])
            rel=write("rel.csv",["release_mbid","canonical_release_mbid","release_group_mbid"],[{"release_mbid":rid,"canonical_release_mbid":rid,"release_group_mbid":rg}])
            cr=write("cr.csv",["recording_mbid","canonical_recording_mbid","canonical_release_mbid"],[{"recording_mbid":rec,"canonical_recording_mbid":canon,"canonical_release_mbid":rid}])
            db=p/"canonical.sqlite"; build(meta,rel,cr,db)
            out=p/"album.jsonl"; ingest(p/"release.jsonl",None,None,out,canonical_index=db)
            album=json.loads(out.read_text().splitlines()[0])
            self.assertEqual(album["release_group_mbid"],rg)
            self.assertEqual(album["media"][0]["tracks"][0]["canonical_recording_mbid_candidate"],canon)

if __name__=="__main__": unittest.main()
