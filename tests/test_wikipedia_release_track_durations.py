import sqlite3
import unittest

from scripts.ingest_wikipedia_album_metadata import fill_missing_release_track_duration


class WikipediaReleaseTrackDurationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute(
            "CREATE TABLE release_track (id TEXT PRIMARY KEY, duration_ms INTEGER)"
        )
        self.db.executemany(
            "INSERT INTO release_track(id, duration_ms) VALUES(?, ?)",
            [("missing", None), ("existing", 312000)],
        )

    def tearDown(self):
        self.db.close()

    def test_wikipedia_duration_fills_missing_exactly_matched_release_track(self):
        self.assertTrue(fill_missing_release_track_duration(self.db, "missing", 287000))
        self.assertEqual(
            self.db.execute(
                "SELECT duration_ms FROM release_track WHERE id='missing'"
            ).fetchone()[0],
            287000,
        )

    def test_existing_duration_is_never_overwritten(self):
        self.assertFalse(fill_missing_release_track_duration(self.db, "existing", 299000))
        self.assertEqual(
            self.db.execute(
                "SELECT duration_ms FROM release_track WHERE id='existing'"
            ).fetchone()[0],
            312000,
        )

    def test_invalid_duration_is_ignored(self):
        self.assertFalse(fill_missing_release_track_duration(self.db, "missing", None))
        self.assertFalse(fill_missing_release_track_duration(self.db, "missing", 0))


if __name__ == "__main__":
    unittest.main()
