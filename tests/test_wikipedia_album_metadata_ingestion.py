import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_wikipedia_album_metadata import import_records, parse_duration

ROOT = Path(__file__).resolve().parents[1]


class WikipediaAlbumMetadataIngestionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def test_duration_parser(self):
        self.assertEqual(parse_duration("4:12"), 252000)
        self.assertEqual(parse_duration("1:02:03"), 3723000)
        self.assertIsNone(parse_duration("about four minutes"))

    def test_multiple_tracklists_keep_repeated_positions_distinct(self):
        result = import_records(self.db, [{
            "page_title": "Example Jazz Album",
            "page_id": 123,
            "revision_id": 456,
            "source_url": "https://en.wikipedia.org/wiki/Example_Jazz_Album",
            "album_fields": {
                "name": "Example Jazz Album", "artist": "Example Quartet",
                "released": "1959", "recorded": "March 2 and April 22, 1959",
                "studio": "Columbia 30th Street Studio", "label": "Columbia",
                "genre": "Hard bop", "producer": "Example Producer",
            },
            "tracks": [
                {"track_number": 1, "tracklist_index": 1, "tracklist_template": "track listing",
                 "template_index": 4, "title": "First Tune", "length": "4:12", "writer": "A. Composer"},
                {"track_number": 2, "tracklist_index": 1, "tracklist_template": "track listing",
                 "template_index": 4, "title": "Second Tune", "length": "5:01"},
                {"track_number": 1, "tracklist_index": 2, "tracklist_template": "track listing",
                 "template_index": 9, "title": "Alternate First Tune", "length": "4:20",
                 "note": "alternate take"},
            ],
        }])
        self.db.commit()
        self.assertEqual(result, {
            "pages": 1, "release_candidates": 1, "tracklist_entries": 3, "error_pages": 0,
        })
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_track").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_session").fetchone()[0], 0)
        rows = self.db.execute(
            """SELECT asserted_value,source_locator FROM source_assertion
               WHERE field_name='tracklist_entry' ORDER BY source_locator"""
        ).fetchall()
        self.assertEqual(len(rows), 3)
        parsed = [__import__("json").loads(row[0]) for row in rows]
        self.assertEqual({x["tracklist_index"] for x in parsed}, {1, 2})
        self.assertEqual({x["track_number"] for x in parsed}, {1, 2})
        self.assertEqual(
            {x["title"] for x in parsed},
            {"First Tune", "Second Tune", "Alternate First Tune"},
        )
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM source_assertion WHERE field_name='track_note'"
        ).fetchone()[0], 1)

    def test_missing_revision_and_tracklist_index_are_handled_deterministically(self):
        record = {
            "page_title": "Single List",
            "page_id": 55,
            "album_fields": {"name": "Single List"},
            "tracks": [
                {"track_number": 1, "title": "One"},
                {"track_number": 2, "title": "Two"},
            ],
        }
        first = import_records(self.db, [record])
        second = import_records(self.db, [record])
        self.assertEqual(first["tracklist_entries"], 2)
        self.assertEqual(second["tracklist_entries"], 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release").fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM source_assertion WHERE field_name='tracklist_entry'"
        ).fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
