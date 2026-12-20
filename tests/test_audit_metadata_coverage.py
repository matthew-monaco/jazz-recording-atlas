"""Tests field-level metadata coverage reports and database-backed coverage calculations."""

import sqlite3
import unittest
from pathlib import Path

from scripts.audit_metadata_coverage import audit, audit_database


class MetadataCoverageTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            {
                "id": "r1", "title": "Blue Train",
                "artistCredits": [{"name": "John Coltrane", "entityType": "person"}],
                "recordingDate": {"value": "1957-09-15", "precision": "day"},
                "earliestReleaseDate": {"value": "1958", "precision": "year"},
                "durationSeconds": 640,
                "credits": [{"creditType": "performer", "name": "John Coltrane", "instruments": ["Tenor Saxophone"], "sourceEvidence": [{"source": "Jazz Discography Project"}]}],
                "works": [{"credits": [{"role": "composer", "name": "John Coltrane"}]}],
                "releaseAppearances": [{"title": "Blue Train", "date": "1958", "artistCredits": [{"name": "John Coltrane"}], "label": "Blue Note", "catalogNumber": "BLP 1577", "format": "LP", "country": "US", "fieldEvidence": [{"field": "label", "source": "Discogs"}]}],
                "genres": ["hard bop"], "provenance": ["MusicBrainz", "Discogs"],
                "spotify": {"status": "matched", "trackId": "abc"},
                "fieldEvidence": [{"field": "performer_credit", "source": "Jazz Discography Project"}],
            },
            {
                "id": "r2", "title": "Naima",
                "artistCredits": [],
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
        self.assertEqual(fields["artist"]["present"], 1)
        self.assertEqual(fields["album"]["present"], 1)
        self.assertEqual(fields["year"]["present"], 1)
        self.assertEqual(fields["track"]["present"], 2)
        self.assertEqual(fields["duration"]["present"], 1)
        self.assertEqual(report["coreArtistAttribution"].get("recordingArtist", 0), 1)
        self.assertEqual(report["coreArtistAttribution"].get("releaseArtistFallback", 0), 0)
        self.assertEqual(report["coreArtistAttribution"]["missing"], 1)
        self.assertEqual(fields["recordingDate"]["present"], 1)
        self.assertEqual(fields["recordingDate"]["missing"], 1)
        self.assertEqual(fields["performerCredits"]["coveragePercent"], 50.0)
        self.assertEqual(fields["evidencedPerformerCredits"]["present"], 1)
        self.assertEqual(fields["instrumentCredits"]["present"], 1)
        self.assertEqual(fields["recordingLocation"]["missing"], 2)
        self.assertEqual(fields["recordingVenueOrStudio"]["missing"], 2)
        self.assertEqual(fields["recordingDate"]["sourcePriority"][0]["sourceId"], "sessionography")
        self.assertEqual(fields["recordingDate"]["sourcePriority"][0]["status"], "planned")
        self.assertEqual(fields["recordingDate"]["sourcePriority"][2]["sourceId"], "jazz-trio-database")
        self.assertEqual(fields["recordingDate"]["sourcePriority"][2]["status"], "integrated")
        self.assertNotIn("discogs-data-dump", [s["sourceId"] for s in fields["recordingDate"]["sourcePriority"]])
        self.assertEqual(fields["label"]["sourcePriority"][0]["sourceId"], "musicbrainz-core")
        self.assertEqual(fields["label"]["present"], 1)
        self.assertEqual(fields["catalogNumber"]["present"], 1)
        self.assertEqual(fields["format"]["present"], 1)
        self.assertEqual(fields["country"]["present"], 1)
        self.assertEqual(fields["spotifyMatch"]["present"], 1)

    def test_artist_fallback_is_counted_separately_from_recording_artist(self):
        record = {
            "id": "fallback", "title": "Autumn Leaves",
            "artistCredits": [],
            "releaseAppearances": [{
                "title": "Jazz Impressions", "date": "1963",
                "artistCredits": [{"name": "Wes Montgomery"}],
            }],
        }
        report = audit([record])
        self.assertEqual(report["fieldCoverage"]["artist"]["present"], 1)
        self.assertEqual(report["coreArtistAttribution"].get("recordingArtist", 0), 0)
        self.assertEqual(report["coreArtistAttribution"].get("releaseArtistFallback", 0), 1)
        self.assertEqual(report["coreArtistAttribution"].get("missing", 0), 0)

    def test_largest_gaps_are_sorted_by_missing_count(self):
        report = audit(self.records)
        gaps = report["largestGaps"]
        self.assertEqual(gaps, sorted(gaps, key=lambda item: (-item["missing"], item["field"])))

    def test_source_coverage_counts_each_source_once_per_record(self):
        report = audit(self.records)
        self.assertEqual(report["sourceRecordCoverage"]["MusicBrainz"], 2)
        self.assertEqual(report["sourceRecordCoverage"]["Discogs"], 1)
        self.assertEqual(report["fieldSourceRecordCoverage"]["performer_credit"]["Jazz Discography Project"], 1)
        self.assertEqual(report["fieldSourceRecordCoverage"]["label"]["Discogs"], 1)



    def test_database_audit_reports_field_values_and_source_assertions(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute("INSERT INTO source(id,name,source_type) VALUES('mb','MusicBrainz','database')")
        db.execute("INSERT INTO source(id,name,source_type) VALUES('dg','Discogs','database')")
        db.execute("INSERT INTO recording(id,canonical_title,recording_date,duration_ms) VALUES('r1','Blue Train','1957-09-15',640000)")
        db.execute("INSERT INTO recording(id,canonical_title) VALUES('r2','Naima')")
        db.execute(
            """INSERT INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id)
               VALUES('a1','recording','r1','duration_ms','640000','mb')"""
        )
        db.execute(
            """INSERT INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id)
               VALUES('a2','recording','r1','recording_date','1957-09-15','dg')"""
        )
        report = audit_database(db)
        self.assertEqual(report["recordingDate"]["populatedEntities"], 1)
        self.assertEqual(report["recordingDate"]["assertionsBySource"]["Discogs"], 1)
        self.assertEqual(report["duration"]["populatedWithoutFieldAssertion"], 0)
        self.assertEqual(report["performerCredits"]["missingEntities"], 2)
        db.execute(
            """INSERT INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id)
               VALUES('a3','recording','r2','performer_credit','candidate credit','dg')"""
        )
        report = audit_database(db)
        self.assertEqual(report["performerCredits"]["assertedButNotPopulated"], 1)
        self.assertEqual(report["recordingDate"]["preferredSources"][0]["sourceId"], "sessionography")
        db.close()

    def test_empty_or_malformed_catalog_is_rejected(self):
        with self.assertRaises(ValueError):
            audit([])
        with self.assertRaises(ValueError):
            audit([{"title": "Missing ID"}])


if __name__ == "__main__":
    unittest.main()
