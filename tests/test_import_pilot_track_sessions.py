import sqlite3
import unittest

from scripts.import_pilot_track_sessions import person_applies_to_track, resolve_person, split_instruments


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
        """)

    def tearDown(self):
        self.db.close()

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
