import json
import tempfile
import unittest
from pathlib import Path

from scripts.publish_validated_rebuild_reports import publication_blockers, promote

def complete_report():
    fields = ["title", "artist", "primary_release_title", "earliest_release_year", "duration_ms", "composer", "lyricist", "personnel"]
    return {
        "publication_ready": True,
        "album": {
            "id": "test-album", "title": "Test Album", "artist": "Test Artist",
            "expected_original_tracks": 1, "expected_total_tracks": 1,
            "original_release": {"release_year": 1958, "country": "US", "label": "Test Label", "catalog_number": "LP-1", "format": "12-inch vinyl"},
            "source_urls": ["https://musicbrainz.org/release/test", "https://label.example.org/catalog/test"],
        },
        "original_release": {"id": "release-id", "title": "Test Album", "date": "1958", "release_group_id": "release-group-id"},
        "original_track_count": 1,
        "release_history": {"duplicate_candidates": [], "bonus_track_candidates": []},
        "tracks": [{
            "title": "Test Track", "artist": "Test Artist", "primary_release_title": "Test Album",
            "earliest_release_year": "1958", "recording_mbid": "recording-id", "duration_ms": 180000,
            "composer": [{"name": "Composer", "mbid": "composer-id", "life_dates": "1900-1980"}],
            "lyricist": [], "lyricist_status": "instrumental",
            "personnel": [{"name": "Player", "mbid": "player-id", "life_dates": "1920-2000", "instruments": ["piano"]}],
            "sources": [{"field": field, "url": "https://example.org/source"} for field in fields],
        }],
    }

class PublicationGateTests(unittest.TestCase):
    def test_complete_report_passes(self):
        self.assertEqual(publication_blockers(complete_report()), [])

    def test_documented_no_lyricist_status_can_replace_lyricist_credit_source(self):
        report = complete_report()
        report["album"]["lyricist_status_source_url"] = "https://example.org/liner-notes"
        report["tracks"][0]["lyricist_status"] = "instrumental"
        report["tracks"][0]["sources"] = [item for item in report["tracks"][0]["sources"] if item["field"] != "lyricist"]
        self.assertEqual(publication_blockers(report), [])

    def test_incomplete_report_is_held(self):
        report = complete_report()
        report["tracks"][0]["personnel"] = []
        self.assertTrue(any("personnel" in item.lower() for item in publication_blockers(report)))

    def test_promotion_writes_catalog_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            research = root / "research"
            research.mkdir()
            (research / "test-album.json").write_text(json.dumps(complete_report()))
            site = root / "src" / "atlas-catalog.json"
            site.parent.mkdir()
            site.write_text(json.dumps({"schemaVersion": 1, "albums": [], "recordings": []}))
            archive, audit = root / "published" / "catalog.json", root / "publication-gate.json"
            result = promote(research, site, archive, audit)
            self.assertEqual(result["new_albums_published"], 1)
            self.assertEqual(json.loads(site.read_text())["albums"][0]["id"], "test-album")
            self.assertTrue(archive.exists() and audit.exists())

if __name__ == "__main__":
    unittest.main()
