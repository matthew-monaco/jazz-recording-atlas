import json
import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_vinyl_standard import import_albums

ROOT = Path(__file__).resolve().parents[1]


class VinylStandardIngestionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def test_album_tracks_and_personnel_are_kept_at_correct_scope(self):
        payload = [{
            "album_id": "album-2-guitars-kenny-burrell-jimmy-raney",
            "discogs_master": "537513",
            "reviews": [{"url": "https://vinylstandard.com/kenny-burrell-prestige.html#two-guitars"}],
            "album": {
                "@type": "MusicAlbum",
                "name": "2 Guitars",
                "byArtist": [
                    {"@type": "Person", "name": "Kenny Burrell"},
                    {"@type": "Person", "name": "Jimmy Raney"},
                ],
                "datePublished": "1957",
                "dateCreated": "1957-03-05",
                "genre": ["Hard Bop", "Cool Jazz"],
                "locationCreated": {"@type": "Place", "name": "Van Gelder Studio, Hackensack"},
                "producer": [{"@type": "Person", "name": "Teddy Charles"}],
                "contributor": [
                    {"@type": "Role", "roleName": "guitar", "contributor": {"@type": "Person", "name": "Kenny Burrell"}},
                    {"@type": "Role", "roleName": "drums", "contributor": {"@type": "Person", "name": "Art Taylor"}},
                ],
                "track": [
                    {"@type": "MusicRecording", "name": "Blue Duke", "position": 1},
                    {"@type": "MusicRecording", "name": "Dead Heat", "position": 2},
                ],
                "albumRelease": {
                    "@type": "MusicRelease",
                    "datePublished": "1957",
                    "recordLabel": {"@type": "Organization", "name": "Prestige"},
                    "catalogNumber": "PRLP 7119",
                },
            },
        }]
        result = import_albums(self.db, payload)
        self.assertEqual(result["releases"], 1)
        self.assertEqual(result["release_tracks"], 2)
        self.assertEqual(result["sessions"], 1)
        self.assertEqual(result["session_tracks"], 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_track").fetchone()[0], 2)
        session = self.db.execute(
            "SELECT session_date,location,personnel_raw FROM recording_session"
        ).fetchone()
        self.assertEqual(session[0], "1957-03-05")
        self.assertEqual(session[1], "Van Gelder Studio, Hackensack")
        self.assertIn("Kenny Burrell", session[2])
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM recording_session_track WHERE match_status='unmatched'"
        ).fetchone()[0], 2)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM source_assertion WHERE field_name='recording_date'"
        ).fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM release_identifier WHERE identifier_type='discogs_master'"
        ).fetchone()[0], 1)

    def test_missing_recording_date_does_not_invent_a_session_date(self):
        item = {
            "album_id": "album-no-date",
            "album": {
                "name": "Undated Live Set",
                "byArtist": {"name": "A Jazz Group"},
                "track": [{"name": "Untitled", "position": "A1"}],
            },
        }
        import_albums(self.db, [item])
        date = self.db.execute("SELECT session_date FROM recording_session").fetchone()[0]
        self.assertIsNone(date)
