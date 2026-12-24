import json
import tempfile
import unittest
from pathlib import Path

from scripts.build_musicbrainz_api_album_families import build


class ApiAlbumFamilyTests(unittest.TestCase):
    def test_preserves_editions_and_extracts_track_specific_relationships(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            releases = root / "releases"
            releases.mkdir()
            for mbid, date, catalog in [
                ("release-b", "1962", "REISSUE"),
                ("release-a", "1961", "ORIGINAL"),
            ]:
                payload = {
                    "id": mbid, "title": "Example Album", "date": date,
                    "country": "US", "status": "Official",
                    "release-group": {"id": "group-1", "title": "Example Album"},
                    "artist-credit": [{"name": "Example Trio"}],
                    "media": [{
                        "position": 1, "format": "12 inch Vinyl", "track-count": 1,
                        "tracks": [{
                            "position": 1, "number": "A1", "title": "Example Tune",
                            "length": 180000,
                            "recording": {
                                "id": "recording-1", "title": "Example Tune",
                                "first-release-date": "1961",
                                "relations": [
                                    {"type": "instrument", "artist": {
                                        "id": "artist-1", "name": "Pianist"
                                    }, "attributes": ["piano"]},
                                    {"type": "performance", "target-type": "work", "work": {
                                        "id": "work-1", "title": "Example Tune",
                                        "relations": [{"type": "composer", "artist": {
                                            "id": "artist-2", "name": "Composer"
                                        }}],
                                    }},
                                ],
                            },
                        }],
                    }],
                }
                (releases / f"{mbid}.json").write_text(json.dumps(payload))
            output = root / "families.jsonl"
            result = build(root, output)
            self.assertEqual(result["release_records_processed"], 2)
            self.assertEqual(result["album_families"], 1)
            family = json.loads(output.read_text().strip())
            self.assertEqual([x["release_mbid"] for x in family["editions"]], ["release-a", "release-b"])
            track = family["editions"][0]["media"][0]["tracks"][0]
            self.assertEqual(track["composers"][0]["name"], "Composer")
            self.assertEqual(track["track_specific_personnel"][0]["instruments"], ["piano"])
            self.assertEqual(track["lyricist_status"], "not_recorded_in_musicbrainz")


if __name__ == "__main__":
    unittest.main()
