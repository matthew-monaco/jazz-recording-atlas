import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_wikipedia_album_metadata import import_records, parse_date, parse_duration

ROOT = Path(__file__).resolve().parents[1]


class WikipediaAlbumMetadataIngestionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def test_dates_and_durations_keep_precision(self):
        self.assertEqual(parse_date("1959"), ("1959", "year"))
        self.assertEqual(parse_date("March 2, 1959"), ("1959-03-02", "day"))
        self.assertEqual(parse_date("March 2–3, 1959"), (None, "unknown"))
        self.assertEqual(parse_duration("4:12"), 252000)
        self.assertIsNone(parse_duration("about four minutes"))

    def test_tracklist_import_is_release_scoped_and_does_not_create_recordings(self):
        result = import_records(self.db, [{
            "page_title": "Example Jazz Album",
            "page_id": 123,
            "revision_id": 456,
            "source_url": "https://en.wikipedia.org/?curid=123",
            "album_fields": {
                "name": "Example Jazz Album", "artist": "Example Quartet",
                "released": "1959", "recorded": "March 2, 1959",
                "studio": "Van Gelder Studio", "label": "Blue Note",
                "genre": "Hard bop", "producer": "Alfred Lion",
            },
            "section_citations": {"Track listing": ["https://example.org/source"]},
            "templates": [{"template": "track listing"}],
            "tracks": [
                {"track_number": 1, "title": "First Tune", "length": "4:12", "writer": "A. Composer"},
                {"track_number": 2, "title": "Second Tune", "length": "5:01", "note": "alternate take"},
            ],
        }])
        self.db.commit()
        self.assertEqual(result["release_tracks"], 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_track").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT release_date FROM release").fetchone()[0], "1959")
        self.assertEqual(self.db.execute("SELECT session_date FROM recording_session").fetchone()[0], "1959-03-02")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_session_track WHERE match_status='unmatched'").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM source_assertion WHERE field_name='track_writer'").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_tag WHERE tag='Hard bop'").fetchone()[0], 1)
