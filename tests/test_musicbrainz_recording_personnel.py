import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_musicbrainz import (
    import_recording_personnel_relationships,
    recording_personnel_relationship_entries,
    import_work_relationships,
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
        # Explicit MusicBrainz performer relationships are accepted as sourced
        # credits; they are not held in a manual-review candidate state.
        self.assertEqual(
            db.execute("SELECT source_status FROM recording_credit").fetchall(),
            [("verified",)],
        )
        self.assertEqual(
            db.execute("SELECT assertion_status FROM source_assertion WHERE field_name='personnel'").fetchall(),
            [("accepted",)],
        )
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


    def test_explicit_musicbrainz_composer_relationship_is_accepted(self):
        payload = {
            "id": "recording-without-mbid",
            "relations": [{
                "type": "performance",
                "target-type": "work",
                "work": {
                    "id": "work-mbid-1",
                    "title": "Example Tune",
                    "relations": [{
                        "type": "composer",
                        "target-type": "artist",
                        "artist": {
                            "id": "composer-mbid-1",
                            "name": "Example Composer",
                        },
                    }],
                },
            }],
        }
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(Path("data/schema.sql").read_text(encoding="utf-8"))
        db.execute(
            """INSERT INTO source(id,name,source_type,url)
               VALUES('musicbrainz-core','MusicBrainz','database','https://musicbrainz.org/')"""
        )
        db.execute(
            "INSERT INTO recording(id,canonical_title) VALUES(?,?)",
            ("local-provisional-recording", "Example Tune"),
        )

        count = import_work_relationships(db, "local-provisional-recording", payload)

        self.assertEqual(count, 1)
        self.assertEqual(
            db.execute(
                """SELECT p.canonical_name,wc.role,wc.source_status
                   FROM work_credit wc
                   JOIN person p ON p.id=wc.person_id"""
            ).fetchall(),
            [("Example Composer", "composer", "verified")],
        )
        self.assertEqual(
            db.execute(
                "SELECT assertion_status FROM source_assertion WHERE field_name='composer'"
            ).fetchall(),
            [("accepted",)],
        )

    def test_exact_release_track_duration_is_promoted_to_recording(self):
        from scripts.build_pilot_catalog import promote_release_track_duration

        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(Path("data/schema.sql").read_text(encoding="utf-8"))
        db.execute(
            "INSERT INTO recording(id,canonical_title) VALUES(?,?)",
            ("recording-local-duration", "Take Five"),
        )
        db.execute(
            "INSERT INTO release(id,title) VALUES(?,?)",
            ("release-local-original", "Time Out"),
        )
        db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,disc_number,track_number,track_title,duration_ms)
               VALUES(?,?,?,1,5,?,?)""",
            ("track-local-take-five", "release-local-original",
             "recording-local-duration", "Take Five", 326533),
        )

        duration = promote_release_track_duration(
            db, "recording-local-duration", "release-local-original"
        )
        self.assertEqual(duration, 326533)
        self.assertEqual(
            db.execute(
                "SELECT duration_ms FROM recording WHERE id='recording-local-duration'"
            ).fetchone()[0],
            326533,
        )

    def test_embedded_work_relationships_survive_missing_recording_mbid(self):
        from scripts.build_pilot_catalog import release_track_duration_ms, release_tracks

        release = {"media": [{"position": 1, "tracks": [{
            "position": 1,
            "title": "Example Tune",
            "length": 213000,
            "recording": {
                "title": "Example Tune",
                "relations": [{
                    "type": "performance",
                    "target-type": "work",
                    "work": {
                        "id": "work-mbid-2",
                        "title": "Example Tune",
                        "relations": [{
                            "type": "composer",
                            "target-type": "artist",
                            "artist": {"id": "composer-mbid-2", "name": "Another Composer"},
                        }],
                    },
                }],
            },
        }]}]}
        row = release_tracks(release)[0]
        self.assertNotIn("id", row["recording"])
        self.assertEqual(row["recording"]["relations"][0]["work"]["title"], "Example Tune")
        self.assertEqual(release_track_duration_ms(row), 213000)

        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(Path("data/schema.sql").read_text(encoding="utf-8"))
        db.execute(
            """INSERT INTO source(id,name,source_type,url)
               VALUES('musicbrainz-core','MusicBrainz','database','https://musicbrainz.org/')"""
        )
        db.execute(
            "INSERT INTO recording(id,canonical_title,duration_ms) VALUES(?,?,?)",
            ("local-provisional-recording", "Example Tune", release_track_duration_ms(row)),
        )
        import_work_relationships(db, "local-provisional-recording", row["recording"])
        self.assertEqual(
            db.execute("SELECT duration_ms FROM recording WHERE id='local-provisional-recording'").fetchone()[0],
            213000,
        )
        self.assertEqual(
            db.execute("SELECT canonical_name FROM person WHERE musicbrainz_id='composer-mbid-2'").fetchone()[0],
            "Another Composer",
        )


if __name__ == "__main__":
    unittest.main()
