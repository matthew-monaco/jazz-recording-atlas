import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.discover_musicbrainz_jazz_albums import discover, main
from scripts.ingest_musicbrainz_catalog_api import load_seeds


class DiscoveryTests(unittest.TestCase):
    def test_discovers_only_groups_with_official_release_and_persists_cursor(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            responses = [
                {"count": 3, "release-groups": [
                    {"id": "rg-1", "title": "Album One", "artist-credit-phrase": "Artist One", "first-release-date": "1960"},
                    {"id": "rg-2", "title": "Album Two", "artist-credit-phrase": "Artist Two", "first-release-date": "1961"},
                    {"id": "rg-3", "title": "Album Three", "artist-credit-phrase": "Artist Three", "first-release-date": "1962"},
                ]},
                {"id": "rg-1", "releases": [
                    {"id": "release-later", "status": "Official", "date": "1960-05", "country": "GB"},
                    {"id": "release-first", "status": "Official", "date": "1960-01", "country": "US"},
                ]},
                {"id": "rg-2", "releases": [
                    {"id": "bootleg", "status": "Bootleg", "date": "1961"},
                ]},
                {"id": "rg-3", "releases": [
                    {"id": "release-three", "status": "Official", "date": "1962", "country": "US"},
                ]},
            ]
            with patch("scripts.discover_musicbrainz_jazz_albums.request_json", side_effect=responses):
                result = discover(output, groups_per_run=3, interval=1.1)
            self.assertEqual(result["candidates_added"], 2)
            queue = json.loads((output / "discovery-queue.json").read_text())
            self.assertEqual([x["release_mbid"] for x in queue["candidates"]], ["release-first", "release-three"])
            self.assertEqual(queue["candidates"][0]["candidate_status"], "unreviewed")
            state = json.loads((output / "discovery-state.json").read_text())
            self.assertEqual(state["offset"], 0)
            self.assertEqual(state["query"], "tag:jazz AND primarytype:album")
            self.assertEqual(state["year"], 1921)
            self.assertIn("firstreleasedate:1920", result["query"])

    def test_migrates_legacy_broad_query_offset_before_year_partitioning(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            (output / "discovery-state.json").write_text(json.dumps({
                "query": "tag:jazz AND primarytype:album",
                "offset": 500,
                "result_count_at_last_search": 116892,
                "completed_search_cycles": 0,
            }))
            captured = {}

            def fake_request(url, interval=1.1):
                captured["url"] = url
                return {"count": 2, "release-groups": []}

            with patch("scripts.discover_musicbrainz_jazz_albums.request_json", side_effect=fake_request):
                result = discover(output, groups_per_run=25, interval=1.1)

            from urllib.parse import parse_qs, urlparse
            params = parse_qs(urlparse(captured["url"]).query)
            self.assertEqual(params["offset"], ["0"])
            self.assertIn("firstreleasedate:1920", params["query"][0])
            self.assertEqual(result["year_searched"], 1920)
            state = json.loads((output / "discovery-state.json").read_text())
            self.assertEqual(state["year"], 1921)
            self.assertEqual(state["offset"], 0)

    def test_main_clears_stale_failure_after_successful_discovery(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            failure = output / "discovery-last-failure.json"
            failure.write_text(json.dumps({"error": "old failure"}), encoding="utf-8")
            with patch("sys.argv", ["discover", "--output-dir", str(output)]):
                with patch("scripts.discover_musicbrainz_jazz_albums.discover", return_value={"candidates_added": 0}):
                    self.assertEqual(main(), 0)
            self.assertFalse(failure.exists())

    def test_discovery_queue_is_loaded_as_unreviewed_seeds(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest_dir = root / "album-pipeline"
            manifest_dir.mkdir()
            (root / "musicbrainz-catalog").mkdir()
            (root / "musicbrainz-catalog" / "discovery-queue.json").write_text(json.dumps({
                "candidates": [{
                    "release_mbid": "00000000-0000-0000-0000-000000000001",
                    "release_group_mbid": "00000000-0000-0000-0000-000000000002",
                    "title": "Candidate Album", "artist": "Candidate Artist",
                    "first_release_date": "1959",
                    "candidate_status": "unreviewed",
                }]
            }))
            seeds = load_seeds(manifest_dir)
            self.assertEqual(len(seeds), 1)
            self.assertEqual(seeds[0]["album_title"], "Candidate Album")
            self.assertIsNone(seeds[0]["original_release_assertion"])
            self.assertEqual(seeds[0]["discovery"]["candidate_status"], "unreviewed")


if __name__ == "__main__":
    unittest.main()
