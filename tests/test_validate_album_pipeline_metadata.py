import unittest

from scripts.validate_album_pipeline_metadata import validate_metadata


class ValidateAlbumPipelineMetadataTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {"pilot_id": "test-batch", "expected_track_count": 1}
        self.row = {
            "title": "Test Track",
            "durationSeconds": 180,
            "credits": [{"creditType": "performer", "sourceStatus": "verified"}],
            "works": [{"credits": [
                {"role": "composer", "name": "A Composer", "sourceStatus": "verified"}
            ]}],
        }

    def test_missing_composer_blocks_publication(self):
        row = {**self.row, "works": []}
        report = validate_metadata(self.manifest, [row])
        self.assertEqual(report["composerCreditsMissing"], ["Test Track"])
        self.assertTrue(any("Missing verified composer credits" in item for item in report["blockers"]))

    def test_verified_composer_is_allowed(self):
        row = {**self.row, "works": [{"credits": [
            {"role": "composer", "name": "A Composer", "sourceStatus": "verified"}
        ]}]}
        self.assertEqual(validate_metadata(self.manifest, [row])["blockers"], [])

    def test_unverified_composer_blocks_publication(self):
        row = {**self.row, "works": [{"credits": [
            {"role": "composer", "name": "A Composer", "sourceStatus": "candidate"}
        ]}]}
        report = validate_metadata(self.manifest, [row])
        self.assertTrue(report["blockers"])
        self.assertEqual(report["unverifiedComposerCredits"][0]["status"], "candidate")

    def test_duration_and_personnel_remain_hard_requirements(self):
        row = {**self.row, "durationSeconds": None, "credits": []}
        report = validate_metadata(self.manifest, [row])
        self.assertEqual(len(report["blockers"]), 2)

    def test_duration_must_be_positive_integer_seconds(self):
        for invalid in (None, 0, -1, "0", "180", 180.5, True, ""):
            with self.subTest(durationSeconds=invalid):
                row = {**self.row, "durationSeconds": invalid}
                report = validate_metadata(self.manifest, [row])
                self.assertIn("Test Track", report["missing"]["duration"])
                self.assertTrue(any("Missing durations" in item for item in report["blockers"]))

    def test_coverage_counts_never_exceed_rows_and_missing_titles_are_reported(self):
        manifest = {
            "pilot_id": "two-track-batch",
            "expected_track_count": 2,
            "albums": [{"tracks": ["Track A", "Track B"]}],
        }
        row = {**self.row, "title": "Track A"}
        report = validate_metadata(manifest, [row])
        self.assertEqual(report["tracks"], 1)
        self.assertEqual(report["durationComplete"], 1)
        self.assertEqual(report["personnelComplete"], 1)
        self.assertEqual(report["composerCreditsPresent"], 1)
        self.assertEqual(report["composerCreditsMissing"], ["Track B"])
        self.assertEqual(report["trackTitlesMissing"], ["Track B"])
        self.assertTrue(any("Missing expected tracks" in item for item in report["blockers"]))

    def test_track_count_remains_a_hard_requirement(self):
        report = validate_metadata(self.manifest, [])
        self.assertTrue(any("Expected 1 tracks" in item for item in report["blockers"]))


if __name__ == "__main__":
    unittest.main()
