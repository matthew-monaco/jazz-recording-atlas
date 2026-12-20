"""Regression tests for catalog-level quality checks, required fields, and export invariants."""

import unittest
from scripts.audit_catalog import audit


class CatalogAuditTests(unittest.TestCase):
    def test_reports_coverage_and_possible_duplicate_titles(self):
        records = [
            {
                "id": "r1", "title": "'Round Midnight",
                "credits": [{"creditType": "performer", "personId": "p1"}],
                "works": [{"credits": [{"role": "composer"}, {"role": "lyricist"}]}],
                "artistCredits": [{"entityType": "group", "name": "Miles Davis Quintet"}],
                "recordingDate": {"value": "1956", "precision": "year"},
                "earliestReleaseDate": {"value": None, "precision": "unknown"},
                "spotify": {"status": "pending"}, "reviewStatus": "candidate",
                "provenance": ["MusicBrainz"],
            },
            {
                "id": "r2", "title": "Round Midnight",
                "credits": [], "works": [],
                "artistCredits": [],
                "recordingDate": {"value": None, "precision": "unknown"},
                "earliestReleaseDate": {"value": None, "precision": "unknown"},
                "spotify": {"status": "pending"}, "reviewStatus": "candidate",
                "provenance": [],
            },
        ]
        report = audit(records)
        self.assertEqual(report["recordings"], 2)
        self.assertEqual(report["performerCredits"], 1)
        self.assertEqual(report["composerCredits"], 1)
        self.assertEqual(report["lyricistCredits"], 1)
        self.assertEqual(report["recordingsWithoutPerformerCredits"], 1)
        self.assertEqual(report["possibleDuplicateTitleGroups"], 1)
        self.assertEqual(report["creditedGroups"], 1)

    def test_unique_people_count_includes_composers_and_lyricists(self):
        records = [{
            "id": "r1", "title": "Blue Bossa",
            "credits": [{"creditType": "performer", "personId": "performer-1"}],
            "works": [{"credits": [
                {"role": "composer", "personId": "composer-1"},
                {"role": "lyricist", "personId": "lyricist-1"},
            ]}],
            "artistCredits": [],
        }]
        report = audit(records)
        self.assertEqual(report["uniquePeopleReferenced"], 3)
        self.assertEqual(report["uniqueComposers"], 1)
        self.assertEqual(report["uniqueLyricists"], 1)

    def test_rejects_empty_catalog(self):
        with self.assertRaises(ValueError):
            audit([])

    def test_rejects_malformed_record(self):
        with self.assertRaises(ValueError):
            audit([{"title": "Missing ID"}])


if __name__ == "__main__":
    unittest.main()
