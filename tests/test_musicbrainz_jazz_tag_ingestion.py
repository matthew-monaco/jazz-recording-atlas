import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.ingest_musicbrainz import register_source
from scripts.ingest_musicbrainz_jazz_tag import JazzTagImporter, add_recording_items, date_query, genre_tag_query, undated_query

ROOT = Path(__file__).resolve().parents[1]


class MusicBrainzJazzTagIngestionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        register_source(self.db)

    def tearDown(self):
        self.db.close()

    def test_genre_query_includes_jazz_and_related_subgenres(self):
        query = genre_tag_query()
        for tag in ("jazz", "bebop", "hard bop", "free jazz", "latin jazz", "jazz fusion"):
            self.assertIn((f'tag:"{tag}"' if " " in tag or "-" in tag else f"tag:{tag}"), query)

    def test_undated_partition_targets_missing_first_release_dates(self):
        self.assertEqual(undated_query(), f"{genre_tag_query()} AND -firstreleasedate:*")

    def test_year_partition_query_uses_tag_and_date_bounds(self):
        self.assertEqual(
            date_query("1950-01-01", "1950-12-31"),
            f"{genre_tag_query()} AND firstreleasedate:[1950-01-01 TO 1950-12-31]",
        )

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


    def test_checkpoint_saves_next_offset_after_committed_page_and_resumes(self):
        class FakeClient:
            def __init__(self):
                self.calls = []

            def get(self, entity, params):
                self.calls.append(params["offset"])
                if "-firstreleasedate" in params["query"]:
                    return {"count": 0, "recordings": []}
                if params["offset"] == 0:
                    return {"count": 150, "recordings": [
                        {"id": f"mb-{i}", "title": f"Track {i}"} for i in range(100)
                    ]}
                return {"count": 150, "recordings": [
                    {"id": f"mb-{i}", "title": f"Track {i}"} for i in range(100, 150)
                ]}

        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "checkpoint.json"
            importer = JazzTagImporter(self.db, FakeClient(), 0, checkpoint, 1)
            first = importer.run(1950, 1950)
            self.assertFalse(first["complete"])
            self.assertEqual(json.loads(checkpoint.read_text())["pending"][0]["offset"], 100)
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 100)

            resumed_client = FakeClient()
            resumed = JazzTagImporter(self.db, resumed_client, 0, checkpoint, 10).run(1950, 1950)
            self.assertTrue(resumed["complete"])
            self.assertTrue(resumed["resumed"])
            self.assertEqual(resumed_client.calls, [100, 0])
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 150)
            self.assertTrue(json.loads(checkpoint.read_text())["undated_complete"])

    def test_legacy_checkpoint_migrates_and_adds_undated_partition(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "checkpoint.json"
            checkpoint.write_text(json.dumps({
                "version": 1, "start_year": 1950, "end_year": 1950, "pending": []
            }))
            importer = JazzTagImporter(self.db, client=None, max_recordings=0,
                                       checkpoint_path=checkpoint, max_pages=10)
            self.assertTrue(importer._load_checkpoint(1950, 1950))
            self.assertEqual(len(importer.pending), 1)
            self.assertEqual(importer.pending[0]["query"], undated_query())
            self.assertFalse(importer.undated_complete)

    def test_checkpoint_rejects_a_different_year_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "checkpoint.json"
            checkpoint.write_text(json.dumps({
                "version": 1, "start_year": 1950, "end_year": 1950, "pending": []
            }))
            importer = JazzTagImporter(self.db, client=None, max_recordings=0,
                                       checkpoint_path=checkpoint, max_pages=10)
            with self.assertRaisesRegex(ValueError, "year range"):
                importer.run(1951, 1951)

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
