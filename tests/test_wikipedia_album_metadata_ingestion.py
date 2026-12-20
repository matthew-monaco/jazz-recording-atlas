"""Tests attaching Wikipedia album research to existing release records as reviewable evidence."""

import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_wikipedia_album_metadata import duration_to_ms, ensure_wikipedia_source, ingest_record

ROOT = Path(__file__).resolve().parents[1]


class WikipediaAlbumEvidenceIngestionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        ensure_wikipedia_source(self.db)

    def tearDown(self):
        self.db.close()

    def test_duration_parser(self):
        self.assertEqual(duration_to_ms("4:12"), 252000)
        self.assertEqual(duration_to_ms("1:02:03"), 3723000)
        self.assertIsNone(duration_to_ms("about four minutes"))

    def test_unmatched_wikipedia_page_does_not_create_release_or_recording(self):
        result = ingest_record(self.db, {
            "page_title": "Unmatched Jazz Album",
            "page_id": 123,
            "revision_id": 456,
            "source_url": "https://en.wikipedia.org/wiki/Unmatched_Jazz_Album",
            "album_fields": {"name": "Unmatched Jazz Album", "artist": "Unknown Artist", "released": "1959"},
            "section_citations": {"Lead": ["https://example.org/source"]},
            "tracks": [{
                "track_number": 1, "tracklist_index": 1, "tracklist_template": "track listing",
                "template_index": 1, "title": "Unmatched Tune", "length": "4:12",
            }],
        })
        self.db.commit()
        self.assertEqual(result["matchStatus"], "unmatched")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM source_assertion").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM wikipedia_album_evidence").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM wikipedia_track_evidence").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
