import json
import tempfile
import unittest
from pathlib import Path

from scripts.research_checkpoint import ResearchCheckpoint, album_fingerprint


class ResearchCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.album = {
            "id": "sample-album",
            "title": "Sample Album",
            "artist": "Sample Artist",
            "musicbrainz_release_id": "release-id",
            "musicbrainz_release_group_id": "group-id",
            "expected_original_tracks": 3,
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_saves_report_and_people_cache_atomically(self):
        checkpoint = ResearchCheckpoint(self.album, self.root)
        report = {"tracks": [{"recording_mbid": "recording-1"}]}
        checkpoint.save(report, "recording_metadata", {"mb:person-1": {"name": "Musician"}})

        self.assertEqual(checkpoint.load_report(), report)
        self.assertEqual(checkpoint.completed_recording_ids(), {"recording-1"})
        cache = json.loads((self.root / "data/rebuild/people.json").read_text(encoding="utf-8"))
        self.assertIn("mb:person-1", cache["people"])
        self.assertEqual(checkpoint.data["stage"], "recording_metadata")

    def test_reuses_only_matching_album_configuration(self):
        checkpoint = ResearchCheckpoint(self.album, self.root)
        checkpoint.save({"tracks": [{"recording_mbid": "recording-1"}]}, "recording_metadata")

        resumed = ResearchCheckpoint(dict(self.album), self.root)
        self.assertEqual(resumed.completed_recording_ids(), {"recording-1"})

        changed = dict(self.album, expected_original_tracks=4)
        fresh = ResearchCheckpoint(changed, self.root)
        self.assertEqual(fresh.completed_recording_ids(), set())
        self.assertNotEqual(album_fingerprint(self.album), album_fingerprint(changed))

    def test_incomplete_stage_can_be_reopened_after_failed_attempt(self):
        checkpoint = ResearchCheckpoint(self.album, self.root)
        report = {"tracks": [{"recording_mbid": "recording-1"}]}
        checkpoint.save(report, "spotify_matching", stage_complete=True)
        self.assertTrue(checkpoint.is_stage_complete("spotify_matching"))
        checkpoint.save(report, "spotify_matching", stage_complete=False)
        self.assertFalse(checkpoint.is_stage_complete("spotify_matching"))

    def test_marks_stage_and_status_without_claiming_publication(self):
        checkpoint = ResearchCheckpoint(self.album, self.root)
        report = {"tracks": [{"recording_mbid": "recording-1"}], "publication_ready": False}
        checkpoint.mark_complete(report, {})
        stored = json.loads(checkpoint.path.read_text(encoding="utf-8"))
        self.assertEqual(stored["status"], "research_complete")
        self.assertIn("research_complete", stored["completed_stages"])
        self.assertFalse(stored["report"]["publication_ready"])


if __name__ == "__main__":
    unittest.main()
