"""Tests the resumable MusicBrainz jazz-tag and subgenre discovery workflow, including CLI invocation."""

import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.ingest_musicbrainz import SOURCE_ID, register_source, stable_id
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

    def test_refresh_module_invocation_resolves_shared_imports(self):
        result = subprocess.run(
            [sys.executable, "-m", "scripts.ingest_musicbrainz_jazz_tag", "--help"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("--max-pages", result.stdout)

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


    def test_recording_budget_resumes_at_exact_next_result(self):
        class FakeClient:
            def __init__(self):
                self.offsets = []

            def get(self, entity, params):
                self.assert_entity = entity
                offset = params["offset"]
                self.offsets.append(offset)
                return {
                    "count": 120,
                    "recordings": [
                        {"id": f"mb-recording-{index}", "title": f"Track {index}",
                         "artist-credit": []}
                        for index in range(offset, min(offset + 100, 120))
                    ],
                }

        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / "checkpoint.json"
            client = FakeClient()
            first = JazzTagImporter(self.db, client, max_recordings=50, checkpoint_path=checkpoint)
            result1 = first.run(2000, 2000)
            self.assertEqual(result1["scanned_search_results"], 50)
            self.assertEqual(client.offsets, [0])
            self.assertEqual(first.pending[0]["offset"], 50)
            self.db.commit()

            second = JazzTagImporter(self.db, client, max_recordings=50, checkpoint_path=checkpoint)
            result2 = second.run(2000, 2000)
            self.assertEqual(result2["scanned_search_results"], 50)
            self.assertEqual(client.offsets, [0, 50])
            self.assertEqual(second.pending[0]["offset"], 100)
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 100)

    def test_existing_recording_is_enriched_only_where_fields_are_missing(self):
        mbid = "mb-recording-existing"
        recording_id = stable_id("recording", mbid)
        self.db.execute(
            "INSERT INTO recording(id,canonical_title,review_status) VALUES(?,?, 'candidate')",
            (recording_id, "Existing title"),
        )
        self.db.execute(
            """INSERT INTO external_identifier(id,entity_type,entity_id,namespace,external_id,source_id)
               VALUES(?,?,?,?,?,?)""",
            (stable_id("recording-xid", mbid), "recording", recording_id,
             "musicbrainz-recording", mbid, SOURCE_ID),
        )
        item = {"id": mbid, "title": "New source title", "length": 240000,
                "first-release-date": "1961-02-03", "artist-credit": []}
        result = add_recording_items(self.db, [item], "tag:jazz AND firstreleasedate:[1961-01-01 TO 1961-12-31]")
        self.db.commit()
        self.assertEqual(result["created"], 0)
        row = self.db.execute(
            "SELECT canonical_title,duration_ms,earliest_release_date,earliest_release_precision FROM recording WHERE id=?",
            (recording_id,),
        ).fetchone()
        self.assertEqual(row, ("Existing title", 240000, "1961-02-03", "day"))
        queries = [r[0] for r in self.db.execute(
            "SELECT asserted_value FROM source_assertion WHERE field_name='musicbrainz_discovery_query'"
        )]
        self.assertIn("tag:jazz AND firstreleasedate:[1961-01-01 TO 1961-12-31]", queries)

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
