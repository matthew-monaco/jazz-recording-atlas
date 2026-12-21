import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_musicbrainz import (
    import_recording_personnel_relationships,
    recording_personnel_relationship_entries,
)


class TestMusicBrainzRecordingPersonnel(unittest.TestCase):
    def test_only_explicit_recording_level_personnel_are_imported(self):
        payload = {
            "id": "recording-mbid-1",
            "relations": [
                {
                    "type": "performer",
                    "target-type": "artist",
                    "artist": {
                        "id": "artist-mbid-1",
                        "name": "Bill Evans",
                        "type": "Person",
                    },
                    "attributes": ["piano"],
                },
                {
                    "type": "composer",
                    "target-type": "artist",
                    "artist": {
                        "id": "artist-mbid-2",
                        "name": "Miles Davis",
                        "type": "Person",
                    },
                },
                {
                    "type": "performer",
                    "target-type": "artist",
                    "artist": {
                        "id": "artist-mbid-3",
                        "name": "The Jazz Trio",
                        "type": "Group",
                    },
                },
            ],
        }
        entries = recording_personnel_relationship_entries(payload)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["name"], "Bill Evans")
        self.assertEqual(entries[0]["instruments"], ["piano"])

        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys=ON")
        schema = Path("data/schema.sql").read_text(encoding="utf-8")
        db.executescript(schema)
        db.execute(
            """INSERT INTO source(id,name,source_type,url)
               VALUES('musicbrainz-core','MusicBrainz','database','https://musicbrainz.org/')"""
        )
        db.execute(
            """INSERT INTO recording(id,canonical_title)
               VALUES('recording-local-1','Waltz for Debby')"""
        )
        count = import_recording_personnel_relationships(
            db, "recording-local-1", payload
        )
        self.assertEqual(count, 1)
        credits = db.execute(
            "SELECT credit_type,role_note FROM recording_credit"
        ).fetchall()
        self.assertEqual(len(credits), 1)
        self.assertEqual(credits[0][0], "performer")
        self.assertIn("piano", credits[0][1])
        self.assertEqual(
            db.execute("SELECT name FROM instrument").fetchall(),
            [("piano",)],
        )
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM recording_artist_credit").fetchone()[0],
            0,
        )


if __name__ == "__main__":
    unittest.main()
