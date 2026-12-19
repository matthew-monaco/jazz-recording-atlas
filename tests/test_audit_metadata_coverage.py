import unittest

from scripts.audit_metadata_coverage import audit


class MetadataCoverageTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            {
                "id": "r1", "title": "Blue Train",
                "recordingDate": {"value": "1957-09-15", "precision": "day"},
                "earliestReleaseDate": {"value": "1958", "precision": "year"},
                "durationSeconds": 640,
                "credits": [{"creditType": "performer", "name": "John Coltrane"}],
                "works": [{"credits": [{"role": "composer", "name": "John Coltrane"}]}],
                "releaseAppearances": [{"label": "Blue Note", "catalogNumber": "BLP 1577", "format": "LP", "country": "US"}],
                "genres": ["hard bop"], "provenance": ["MusicBrainz", "Discogs"],
                "spotify": {"status": "matched", "trackId": "abc"},
            },
            {
                "id": "r2", "title": "Naima",
                "recordingDate": {"value": None, "precision": "unknown"},
                "earliestReleaseDate": {"value": None, "precision": "unknown"},
                "durationSeconds": None, "credits": [], "works": [],
                "releaseAppearances": [], "genres": [], "provenance": ["MusicBrainz"],
                "spotify": {"status": "pending"},
            },
        ]

    def test_field_coverage_and_release_metadata(self):
        report = audit(self.records)
        fields = report["fieldCoverage"]
        self.assertEqual(fields["recordingDate"]["present"], 1)
        self.assertEqual(fields["recordingDate"]["missing"], 1)
        self.assertEqual(fields["performerCredits"]["coveragePercent"], 50.0)
        self.assertEqual(fields["label"]["present"], 1)
        self.assertEqual(fields["catalogNumber"]["present"], 1)
        self.assertEqual(fields["format"]["present"], 1)
        self.assertEqual(fields["country"]["present"], 1)
        self.assertEqual(fields["spotifyMatch"]["present"], 1)

    def test_largest_gaps_are_sorted_by_missing_count(self):
        report = audit(self.records)
        gaps = report["largestGaps"]
        self.assertEqual(gaps, sorted(gaps, key=lambda item: (-item["missing"], item["field"])))

    def test_source_coverage_counts_each_source_once_per_record(self):
        report = audit(self.records)
        self.assertEqual(report["sourceRecordCoverage"]["MusicBrainz"], 2)
        self.assertEqual(report["sourceRecordCoverage"]["Discogs"], 1)

    def test_empty_or_malformed_catalog_is_rejected(self):
        with self.assertRaises(ValueError):
            audit([])
        with self.assertRaises(ValueError):
            audit([{"title": "Missing ID"}])


if __name__ == "__main__":
    unittest.main()
