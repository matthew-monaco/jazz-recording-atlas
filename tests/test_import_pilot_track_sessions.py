import sqlite3
import unittest

from scripts.import_pilot_track_sessions import merge_recording_date, person_applies_to_track, resolve_original_release, resolve_person, split_instruments
from scripts.ingest_musicbrainz import stable_id


class TestPilotTrackSessionHelpers(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE person (
                id TEXT PRIMARY KEY,
                canonical_name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE person_alias (
                person_id TEXT NOT NULL,
                alias TEXT NOT NULL
            );
            CREATE TABLE release (
                id TEXT PRIMARY KEY,
                musicbrainz_release_id TEXT
            );
            CREATE TABLE recording (
                id TEXT PRIMARY KEY,
                recording_date TEXT,
                recording_date_precision TEXT,
                recording_date_confidence TEXT
            );
        """)

    def tearDown(self):
        self.db.close()

    def test_resolve_original_release_uses_musicbrainz_id_for_original_release(self):
        release_id = stable_id("release", "mbid-1")
        self.db.execute("INSERT INTO release(id,musicbrainz_release_id) VALUES(?,NULL)", (release_id,))
        album = {
            "album": "Time Will Tell",
            "musicbrainz_release_is_original": True,
            "musicbrainz_release_id": "mbid-1",
            "original_release": {"release_year": 1995, "catalog_number": "ECM 1537"},
        }
        self.assertEqual(resolve_original_release(self.db, album)["id"], release_id)

    def test_resolve_original_release_uses_source_backed_release_for_reference_only(self):
        release_id = stable_id("pilot-original-release", "Calling Berlin, Vol. 1:1995:ARCD 19137")
        self.db.execute("INSERT INTO release(id,musicbrainz_release_id) VALUES(?,NULL)", (release_id,))
        album = {
            "album": "Calling Berlin, Vol. 1",
            "musicbrainz_release_is_original": False,
            "musicbrainz_release_id": "mbid-reference",
            "original_release": {"release_year": 1995, "catalog_number": "ARCD 19137"},
        }
        self.assertEqual(resolve_original_release(self.db, album)["id"], release_id)

    def test_merge_recording_date_preserves_more_precise_existing_date(self):
        self.db.execute("INSERT INTO recording(id,recording_date,recording_date_precision) VALUES('r1','1994-01-15','day')")
        status = merge_recording_date(self.db, "r1", "1994-01", "month", "high", "verified")
        row = self.db.execute("SELECT recording_date,recording_date_precision FROM recording WHERE id='r1'").fetchone()
        self.assertEqual(status, "accepted")
        self.assertEqual((row["recording_date"], row["recording_date_precision"]), ("1994-01-15", "day"))

    def test_merge_recording_date_upgrades_precision_when_consistent(self):
        self.db.execute("INSERT INTO recording(id,recording_date,recording_date_precision) VALUES('r2','1994','year')")
        status = merge_recording_date(self.db, "r2", "1994-01-15", "day", "high", "verified")
        row = self.db.execute("SELECT recording_date,recording_date_precision FROM recording WHERE id='r2'").fetchone()
        self.assertEqual(status, "accepted")
        self.assertEqual((row["recording_date"], row["recording_date_precision"]), ("1994-01-15", "day"))

    def test_merge_recording_date_marks_conflicts_disputed_without_overwrite(self):
        self.db.execute("INSERT INTO recording(id,recording_date,recording_date_precision) VALUES('r3','1993-01','month')")
        status = merge_recording_date(self.db, "r3", "1994-01", "month", "high", "verified")
        row = self.db.execute("SELECT recording_date,recording_date_precision FROM recording WHERE id='r3'").fetchone()
        self.assertEqual(status, "disputed")
        self.assertEqual((row["recording_date"], row["recording_date_precision"]), ("1993-01", "month"))

    def test_merge_recording_date_does_not_promote_candidate_source(self):
        self.db.execute("INSERT INTO recording(id) VALUES('r4')")
        status = merge_recording_date(self.db, "r4", "1983", "year", "medium", "candidate")
        row = self.db.execute("SELECT recording_date FROM recording WHERE id='r4'").fetchone()
        self.assertEqual(status, "candidate")
        self.assertIsNone(row["recording_date"])

    def test_resolve_person_reuses_existing_and_creates_missing(self):
        self.db.execute("INSERT INTO person(id,canonical_name) VALUES('p1','Gary Burton')")
        self.assertEqual(resolve_person(self.db, "Gary Burton"), "p1")
        created = resolve_person(self.db, "Bucky Pizzarelli")
        self.assertTrue(created)
        self.assertEqual(resolve_person(self.db, "Bucky Pizzarelli"), created)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM person WHERE canonical_name='Bucky Pizzarelli'").fetchone()[0],
            1,
        )

    def test_resolve_person_honors_alias(self):
        self.db.execute("INSERT INTO person(id,canonical_name) VALUES('p2','Harry Edison')")
        self.db.execute("INSERT INTO person_alias(person_id,alias) VALUES('p2','Sweets Edison')")
        self.assertEqual(resolve_person(self.db, "Sweets Edison"), "p2")

    def test_split_instruments_creates_individual_instrument_names(self):
        self.assertEqual(
            split_instruments("vibraphone, organ, marimba"),
            ["vibraphone", "organ", "marimba"],
        )
        self.assertEqual(
            split_instruments("tenor saxophone and flute"),
            ["tenor saxophone", "flute"],
        )

    def test_track_scoped_personnel_only_applies_to_named_tracks(self):
        person = {"name": "Bucky Pizzarelli", "applies_to_tracks": ["It's a Lovely Day Today", "Russian Lullaby"]}
        self.assertTrue(person_applies_to_track(person, "It's a Lovely Day Today"))
        self.assertTrue(person_applies_to_track(person, "Russian Lullaby"))
        self.assertFalse(person_applies_to_track(person, "Blue Skies"))
        self.assertTrue(person_applies_to_track({"name": "Ruby Braff"}, "Blue Skies"))
        self.assertFalse(person_applies_to_track({"name": "ensemble member", "applies_to_tracks": []}, "Part 3"))


if __name__ == "__main__":
    unittest.main()
