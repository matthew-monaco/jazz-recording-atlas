import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.ingest_musicbrainz_catalog_api import load_seeds, run

class MusicBrainzCatalogApiTests(unittest.TestCase):
    def test_seed_manifests_are_deduplicated_and_provenance_is_combined(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            album = {"album":"Test Album","artist":"Test Artist","musicbrainz_release_id":"12345678-1234-1234-1234-123456789abc","tracks":["One"]}
            for name in ("batch-0001.json","batch-0002.json"):
                (root/name).write_text(json.dumps({"albums":[album]}),encoding="utf-8")
            seeds=load_seeds(root)
            self.assertEqual(len(seeds),1)
            self.assertEqual(seeds[0]["source_batches"],["batch-0001.json","batch-0002.json"])

    def test_failed_release_is_logged_and_later_releases_continue(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); manifests=root/"seeds"; output=root/"out"; manifests.mkdir()
            ids=["12345678-1234-1234-1234-123456789abc","22345678-1234-1234-1234-123456789abc"]
            albums=[{"album":f"Album {i}","artist":"Test Artist","musicbrainz_release_id":mbid,"tracks":[]} for i,mbid in enumerate(ids)]
            (manifests/"batch-0001.json").write_text(json.dumps({"albums":albums}),encoding="utf-8")
            payload={"id":ids[1],"title":"Album 1","media":[]}
            def side_effect(mbid):
                if mbid==ids[0]:
                    raise RuntimeError("HTTP 503: busy")
                return json.dumps(payload).encode()
            with patch("scripts.ingest_musicbrainz_catalog_api.fetch_release",side_effect=side_effect):
                result=run(manifests,output,request_interval=1.0)
            self.assertEqual(result["fetched_count"],1)
            self.assertEqual(result["failed_skipped_count"],1)
            manifest=json.loads((output/"manifest.json").read_text())
            failed=[r for r in manifest["releases"] if r["fetch_state"]=="failed_skipped"]
            self.assertEqual(len(failed),1)
            self.assertIn("503",failed[0]["failure"]["error"])

    def test_fetch_persists_response_and_second_run_reuses_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); manifests=root/"seeds"; output=root/"out"; manifests.mkdir()
            mbid="12345678-1234-1234-1234-123456789abc"
            album={"album":"Test Album","artist":"Test Artist","musicbrainz_release_id":mbid,"tracks":["One"]}
            (manifests/"batch-0001.json").write_text(json.dumps({"albums":[album]}),encoding="utf-8")
            payload={"id":mbid,"title":"Test Album","media":[{"track-count":1,"tracks":[{"title":"One"}]}]}
            with patch("scripts.ingest_musicbrainz_catalog_api.fetch_release",return_value=json.dumps(payload).encode()) as fetch:
                first=run(manifests,output,request_interval=1.0)
                second=run(manifests,output,request_interval=1.0)
            self.assertEqual(first["fetched_count"],1)
            self.assertEqual(second["reused_count"],1)
            self.assertEqual(fetch.call_count,1)
            stored=json.loads((output/"releases"/(mbid+".json")).read_text())
            self.assertEqual(stored["id"],mbid)
            manifest=json.loads((output/"manifest.json").read_text())
            self.assertEqual(manifest["releases"][0]["observed_track_count"],1)

if __name__=="__main__":
    unittest.main()
