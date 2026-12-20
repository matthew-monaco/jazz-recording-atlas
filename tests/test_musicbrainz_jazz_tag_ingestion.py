import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_musicbrainz import register_source
from scripts.ingest_musicbrainz_jazz_tag import JazzTagImporter, add_recording_items, date_query, genre_tag_query

ROOT = Path(__file__).resolve().parents[1]


class MusicBrainzJazzTagIngestionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        register_source(self.db)

    def tearDown(self):
        self.db.close()

    def test_year_partition_query_uses_tag_and_date_bounds(self):
        query = date_query("1950-01-01", "1950-12-31")
        self.assertIn("tag:jazz", query)
        self.assertIn('tag:"big band"', query)
        self.assertIn("firstreleasedate:[1950-01-01 TO 1950-12-31]", query)

    def test_zero_limit_means_unbounded_pagination(self):
        importer = JazzTagImporter(self.db, client=None, max_recordings=0)
        self.assertIsNone(importer.max_recordings)
        self.assertFalse(importer._at_limit())

    def test_positive_limit_remains_an_explicit_safety_option(self):
        importer = JazzTagImporter(self.db, client=None, max_recordings=25)
        self.assertEqual(importer.max_recordings, 25)
        self.assertFalse(importer._at_limit())
        importer.scanned = 25
        self.assertTrue(importer._at_limit())

    def test_import_is_idempotent_and_does_not_infer_session_personnel(self):
        item = {
            "id": "mb-recording-1", "title": "Blue in Green",
            "length": 330000, "first-release-date": "1959-08-17",
            "isrcs": ["USSM15900520"],
            "artist-credit": [{
                "name": "Miles Davis",
                "artist": {"id": "mb-artist-1", "name": "Miles Davis", "type": "Person"},
            }],
        }
        first = add_recording_items(self.db, [item])
        second = add_recording_items(self.db, [item])
        self.db.commit()
        self.assertEqual(first["created"], 1)
        self.assertEqual(second["created"], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT earliest_release_date FROM recording").fetchone()[0], "1959-08-17")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_artist_credit").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_identifier_observation").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_session").fetchone()[0], 0)
        self.assertEqual(
            self.db.execute("SELECT asserted_value FROM source_assertion WHERE field_name='musicbrainz_discovery_query'").fetchone()[0],
            genre_tag_query(),
        )
